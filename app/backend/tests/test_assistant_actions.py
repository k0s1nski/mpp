"""Assistant actions (ADR 0028, phase 2): proposals change nothing; the user's confirmation runs the route."""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage
from sqlalchemy import func, select

import api.settings as settings_api
from auth.dependency import AccountScope
from auth_helpers import ORIGIN, login, make_user
from models.auth import AppUser
from models.schema import (Account, AssetGroup, AssistantAction, CashMovement, Category, FundNav, HoldingRule,
                           Instrument, Transaction)
from services.assistant import agent, store
from services.assistant.actions import action_tools
from services.assistant.registry import run_tool, tools_for
from services.assistant.tools import ToolContext, ToolError
from services.groups import default_group_id
from test_assistant import FakeModel, call

TODAY = date.today()


@pytest.fixture
def book(app_db):
    with app_db() as db:
        cto = Account(name="CTO", kind="cto", broker="TR", asset_group_id=default_group_id(db, "cto"))
        pee = Account(name="PEE", kind="employee_savings", plan="pee", broker="Amundi",
                      asset_group_id=default_group_id(db, "employee_savings", "pee"))
        bank = Account(name="Courant", kind="current", broker="BNP", balance_source="manual",
                       manual_balance=Decimal("1500"), asset_group_id=default_group_id(db, "current"))
        sop = Instrument(symbol="SOP.PA", name="Sopra Steria", kind="share")
        fund = Instrument(symbol="FCPE-SOP", name="FCPE Sopra", kind="fund")
        db.add_all([cto, pee, bank, sop, fund])
        db.flush()
        fund.tracks_instrument_id = sop.id
        db.add_all([
            Transaction(account_id=cto.id, instrument_id=sop.id, kind="buy", date=date(2026, 3, 2),
                        quantity=Decimal("4"), unit_price=Decimal("180")),
            Transaction(account_id=pee.id, instrument_id=fund.id, kind="buy", date=date(2026, 3, 2),
                        quantity=Decimal("10"), unit_price=Decimal("30")),
            CashMovement(account_id=bank.id, booking_date=date(2026, 11, 4), amount=Decimal("-42.10"), label="CB RESTO",
                         label_hash="r" * 64, kind="card", source="manual", external_id="m1"),
        ])
        db.commit()
        return {"cto": cto.id, "pee": pee.id, "bank": bank.id, "sop": sop.id, "fund": fund.id}


@pytest.fixture
def conversation(app_db):
    make_user(app_db, "owner")
    with app_db() as db:
        user = db.scalar(select(AppUser).where(AppUser.username == "owner"))
        found = store.create(db, user.id, "test")
        db.commit()
        return user.id, found.id


def _ctx(db, user_id, conversation_id, role="admin", readable=None):
    user = db.get(AppUser, user_id)
    user.role = role
    return ToolContext(db, AccountScope(user, readable, readable), TODAY, conversation_id=conversation_id)


def _count(db, model) -> int:
    return db.scalar(select(func.count()).select_from(model))


def test_viewers_get_no_action_tool_and_members_no_target(app_db, conversation):
    user_id, _ = conversation
    with app_db() as db:
        user = db.get(AppUser, user_id)
        names = lambda role: {tool.name for tool in action_tools(AccountScope(  # noqa: E731
            AppUser(id=user.id, role=role, username="x", display_name="x"), set(), set()))}
        assert names("viewer") == set()
        assert "cible_regroupement" not in names("member") and "ajouter_transaction" in names("member")
        assert "cible_regroupement" in names("admin")


def test_proposing_a_buy_writes_no_transaction(app_db, book, conversation):
    user_id, conversation_id = conversation
    with app_db() as db:
        ctx = _ctx(db, user_id, conversation_id)
        before = _count(db, Transaction)
        result = run_tool(ctx, "ajouter_transaction", {"compte": "CTO", "type": "buy", "valeur": "SOP.PA",
                                                       "date": "2026-12-01", "quantite": 2, "prix_unitaire": 172.5,
                                                       "frais": 1})
        assert _count(db, Transaction) == before
        action = db.get(AssistantAction, result["action_id"])
    assert action.status == "proposed" and ctx.proposals == [action.id]
    assert action.summary == "Achat de 2 Sopra Steria à 172.50 € le 01/12/2026 sur CTO (frais 1.00 €)"
    assert json.loads(action.payload)["unit_price"] == "172.5"


def test_proposals_are_checked_like_the_route(app_db, book, conversation):
    user_id, conversation_id = conversation
    with app_db() as db:
        ctx = _ctx(db, user_id, conversation_id)
        future = (TODAY + timedelta(days=3)).isoformat()
        with pytest.raises(ToolError, match="futur"):
            run_tool(ctx, "ajouter_transaction", {"compte": "CTO", "type": "buy", "valeur": "SOP.PA",
                                                  "date": future, "quantite": 1, "prix_unitaire": 1})
        with pytest.raises(ToolError, match="pas un compte titres"):
            run_tool(ctx, "ajouter_transaction", {"compte": "Courant", "type": "deposit", "date": "2026-12-01",
                                                  "montant": 10})
        with pytest.raises(ToolError, match="pas un fonds"):
            run_tool(ctx, "saisir_vl", {"fonds": "SOP.PA", "date": "2026-12-01", "vl": 10})
        member = _ctx(db, user_id, conversation_id, role="member", readable={book["pee"]})
        with pytest.raises(ToolError, match="Aucun compte"):
            run_tool(member, "ajouter_transaction", {"compte": "CTO", "type": "deposit", "date": "2026-12-01",
                                                     "montant": 10})
        with pytest.raises(ToolError, match="Outil inconnu"):
            run_tool(member, "cible_regroupement", {"regroupement": "Bourse", "cible_pct": 50})
        assert _count(db, AssistantAction) == 0


def test_the_other_proposals_describe_what_will_change(app_db, book, conversation):
    user_id, conversation_id = conversation
    with app_db() as db:
        ctx = _ctx(db, user_id, conversation_id)
        movement = db.scalar(select(CashMovement.id))
        summaries = [db.get(AssistantAction, run_tool(ctx, name, args)["action_id"]).summary for name, args in (
            ("classer_mouvements", {"mouvements": [movement], "categorie": "restaurants"}),
            ("saisir_vl", {"fonds": "FCPE Sopra", "date": "2026-12-01", "vl": 31.42}),
            ("regler_niveaux", {"valeur": "Sopra Steria", "acheter_sous": 150}),
            ("cible_regroupement", {"regroupement": "Liquidités", "cible_pct": 20}),
            ("lancer_collecte", {}),
        )]
    assert summaries[0] == "Classer 1 mouvement (04/11 -42.10 €) en Restaurants et cafés"
    assert summaries[1] == "Enregistrer la valeur liquidative de FCPE Sopra : 31.42 € au 01/12/2026"
    assert summaries[2] == "Régler Sopra Steria : achat sous 150 €"
    assert summaries[3] == "Fixer la cible de Liquidités à 20 % du patrimoine net"
    assert summaries[4].startswith("Lancer maintenant la collecte")


def test_turn_with_a_proposal_attaches_a_card(app_db, book, conversation):
    user_id, conversation_id = conversation
    model = FakeModel(call("lancer_collecte"), AIMessage(content="J'ai préparé la collecte : confirme sur la carte."))
    with app_db() as db:
        ctx = _ctx(db, user_id, conversation_id)
        events = list(agent.run_turn(ctx, [], "Rafraîchis les cours", llm=model))
    assert events[0] == {"type": "step", "tool": "lancer_collecte", "label": "la collecte", "writes": True}
    assert events[-1]["turn"].outcome == "ok" and len(ctx.proposals) == 1
    assert "confirme" in model.calls[0][0].content.lower()  # the action rules are in the prompt


# --- confirmation through the API ------------------------------------------------------------------------------

@pytest.fixture
def api(app_db, book, monkeypatch):
    import main

    monkeypatch.setattr(settings_api, "TRUSTED_SETTINGS_ORIGINS", (ORIGIN,))
    monkeypatch.setattr(store, "enabled", lambda: True)
    secrets = {"owner": make_user(app_db, "owner"), "viewer": make_user(app_db, "viewer", "viewer")}

    def client(username):
        session = TestClient(main.app, headers={"Origin": ORIGIN})
        login(session, username, secrets[username])
        return session

    return client


def _propose(api_client, monkeypatch, tool, args):
    model = FakeModel(call(tool, args), AIMessage(content="La carte attend ta confirmation."))
    monkeypatch.setattr(agent, "get_llm", lambda usage=None: model)
    conversation_id = api_client.post("/api/assistant/conversations", json={"question": "Fais-le"}).json()["id"]
    response = api_client.post(f"/api/assistant/conversations/{conversation_id}/messages", json={"question": "Fais-le"})
    answer = [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")][-1]
    return conversation_id, answer["message"]


def test_confirming_runs_the_route_once(api, app_db, book, monkeypatch):
    owner = api("owner")
    conversation_id, message = _propose(owner, monkeypatch, "ajouter_transaction", {
        "compte": "CTO", "type": "buy", "valeur": "SOP.PA", "date": "2026-12-01", "quantite": 2, "prix_unitaire": 172.5})
    [card] = message["actions"]
    assert card["status"] == "proposed" and card["summary"].startswith("Achat de 2 Sopra Steria")

    confirmed = owner.post(f"/api/assistant/actions/{card['id']}/confirm")
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["action"]["status"] == "confirmed"
    assert confirmed.json()["message"]["content"].startswith("C'est fait : Achat de 2 Sopra Steria")
    assert owner.post(f"/api/assistant/actions/{card['id']}/confirm").status_code == 409
    with app_db() as db:
        assert db.scalar(select(func.count()).select_from(Transaction).where(Transaction.date == date(2026, 12, 1))) == 1

    detail = owner.get(f"/api/assistant/conversations/{conversation_id}").json()
    assert detail["messages"][1]["actions"][0]["status"] == "confirmed"


def test_a_refused_confirmation_is_recorded_and_nothing_written(api, app_db, book, monkeypatch):
    owner = api("owner")
    _cid, message = _propose(owner, monkeypatch, "ajouter_transaction", {
        "compte": "CTO", "type": "sell", "valeur": "SOP.PA", "date": "2026-12-01", "quantite": 10, "prix_unitaire": 200})
    response = owner.post(f"/api/assistant/actions/{message['actions'][0]['id']}/confirm")
    assert response.status_code == 200 and response.json()["action"]["status"] == "failed"
    assert response.json()["message"]["content"].startswith("Action refusée")
    with app_db() as db:
        assert db.scalar(select(func.count()).select_from(Transaction).where(Transaction.kind == "sell")) == 0


def test_confirming_the_other_actions(api, app_db, book, monkeypatch, background_jobs):
    owner = api("owner")
    with app_db() as db:
        movement = db.scalar(select(CashMovement.id))
    started = []
    import api.collection as collection_api
    monkeypatch.setattr(collection_api, "_start", lambda *args, **kwargs: started.append(args) or {"task_id": "t"})
    for tool, args in (
        ("classer_mouvements", {"mouvements": [movement], "categorie": "Restaurants"}),
        ("saisir_vl", {"fonds": "FCPE-SOP", "date": "2026-12-01", "vl": 31.42}),
        ("regler_niveaux", {"valeur": "SOP.PA", "vendre_au_dessus": 250}),
        ("cible_regroupement", {"regroupement": "Liquidités", "cible_pct": 15}),
        ("lancer_collecte", {}),
    ):
        _cid, message = _propose(owner, monkeypatch, tool, args)
        response = owner.post(f"/api/assistant/actions/{message['actions'][0]['id']}/confirm")
        assert response.json()["action"]["status"] == "confirmed", (tool, response.text)
    with app_db() as db:
        category = db.scalar(select(CashMovement.category_id))
        assert db.get(Category, category).name.startswith("Restaurants")
        assert db.scalar(select(FundNav.nav).where(FundNav.instrument_id == book["fund"])) == Decimal("31.42")
        assert db.scalar(select(HoldingRule.sell_above)) == 250
        assert db.scalar(select(AssetGroup.target_pct).where(AssetGroup.name == "Liquidités")) == Decimal("15")
    assert started == [(None,)]


def test_cancel_expiry_privacy_and_viewers(api, app_db, book, monkeypatch):
    owner, viewer = api("owner"), api("viewer")
    _cid, message = _propose(owner, monkeypatch, "lancer_collecte", {})
    action_id = message["actions"][0]["id"]
    assert viewer.post(f"/api/assistant/actions/{action_id}/confirm").status_code == 403
    cancelled = owner.post(f"/api/assistant/actions/{action_id}/cancel")
    assert cancelled.json()["action"]["status"] == "cancelled"
    assert owner.post(f"/api/assistant/actions/{action_id}/confirm").status_code == 409

    _cid, message = _propose(owner, monkeypatch, "lancer_collecte", {})
    action_id = message["actions"][0]["id"]
    with app_db() as db:
        db.get(AssistantAction, action_id).expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
        db.commit()
    expired = owner.post(f"/api/assistant/actions/{action_id}/confirm")
    assert expired.status_code == 409 and "expiré" in expired.json()["detail"]
    other = owner.post("/api/assistant/actions/999/confirm")
    assert other.status_code == 404


def test_deleting_a_conversation_drops_its_actions(api, app_db, book, monkeypatch):
    owner = api("owner")
    conversation_id, _message = _propose(owner, monkeypatch, "lancer_collecte", {})
    deleted = owner.delete(f"/api/assistant/conversations/{conversation_id}")
    assert deleted.status_code == 204
    with app_db() as db:
        assert _count(db, AssistantAction) == 0


def test_viewer_turns_offer_no_action_tools(app_db, conversation):
    user_id, conversation_id = conversation
    with app_db() as db:
        ctx = _ctx(db, user_id, conversation_id, role="viewer", readable=set())
        assert not any(tool.writes for tool in tools_for(ctx.scope))

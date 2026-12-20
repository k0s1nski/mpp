"""Conversational assistant (ADR 0028): read tools under the caller's scope, the agent loop, the number guard,
the conversation API, retention and the model chosen per usage."""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage
from sqlalchemy import select, text

import api.settings as settings_api
from auth.dependency import AccountScope
from auth_helpers import ORIGIN, login, make_user
from models.auth import AppUser
from models.schema import (Account, AssistantConversation, AssistantMessage, CashMovement, Instrument, Transaction)
from services.assistant import agent, store
from services.assistant.registry import run_tool
from services.assistant.tools import READ_TOOLS, ToolContext, ToolError, tool_schema
from services.groups import default_group_id

TODAY = date(2026, 12, 19)


class FakeModel:
    """A chat model that replays scripted replies and records what it was sent."""

    def __init__(self, *replies):
        self.replies = list(replies)
        self.calls: list[list] = []
        self.tools = None

    def bind_tools(self, tools):
        self.tools = tools
        return self

    def invoke(self, messages):
        self.calls.append(list(messages))
        return self.replies.pop(0)


def call(name, args=None, call_id="c1"):
    return AIMessage(content="", tool_calls=[{"name": name, "args": args or {}, "id": call_id}])


@pytest.fixture
def book(app_db):
    """An admin's CTO with Sopra Steria and a bank account; a member's own PEA."""
    with app_db() as db:
        cto = Account(name="CTO", kind="cto", broker="TR", asset_group_id=default_group_id(db, "cto"))
        bank = Account(name="Courant", kind="current", broker="BNP", balance_source="manual",
                       manual_balance=Decimal("1500"), asset_group_id=default_group_id(db, "current"))
        pea = Account(name="PEA de Bob", kind="pea", broker="TR", asset_group_id=default_group_id(db, "pea"))
        sop = Instrument(symbol="SOP.PA", name="Sopra Steria", kind="share")
        db.add_all([cto, bank, pea, sop])
        db.flush()
        db.add_all([
            Transaction(account_id=cto.id, instrument_id=sop.id, kind="buy", date=date(2026, 3, 2),
                        quantity=Decimal("4"), unit_price=Decimal("180")),
            CashMovement(account_id=bank.id, booking_date=date(2026, 11, 4), amount=Decimal("-42.10"),
                         label="CB RESTO DU COIN", label_hash="r" * 64, counterparty="Resto du coin", kind="card",
                         source="manual", external_id="m1"),
        ])
        db.commit()
        return {"cto": cto.id, "bank": bank.id, "pea": pea.id, "sop": sop.id}


def _ctx(db, readable=None):
    owner = AppUser(username="owner", display_name="Owner", role="admin" if readable is None else "member")
    return ToolContext(db, AccountScope(owner, readable, readable), TODAY)


# --- tools -------------------------------------------------------------------------------------------------------

def test_every_tool_has_a_valid_schema():
    for tool in READ_TOOLS:
        schema = tool_schema(tool)
        assert schema["function"]["name"] == tool.name
        assert schema["function"]["parameters"]["type"] == "object"
        assert tool.description and tool.label


def test_accounts_tool_follows_the_callers_scope(app_db, book):
    with app_db() as db:
        everyone = run_tool(_ctx(db), "comptes", {})
        member = run_tool(_ctx(db, {book["pea"]}), "comptes", {})
    assert {row["name"] for row in everyone["accounts"]} == {"CTO", "Courant", "PEA de Bob"}
    assert [row["name"] for row in member["accounts"]] == ["PEA de Bob"]
    assert next(row for row in everyone["accounts"] if row["name"] == "Courant")["amount"] == "1500.00"


def test_movements_never_carry_labels_or_counterparties(app_db, book):
    with app_db() as db:
        ctx = _ctx(db)
        result = run_tool(ctx, "mouvements", {"compte": "Courant"})
    dumped = json.dumps(result, ensure_ascii=False)
    assert result["movements"] == [{"id": result["movements"][0]["id"], "date": "2026-11-04", "amount": "-42.10", "kind": "card", "category": None,
                                    "account": "Courant"}]
    assert "RESTO" not in dumped and "Resto" not in dumped
    assert ctx.links == [("Mouvements", "#/cashflow")]


def test_holding_tool_finds_a_value_by_name_and_hides_others(app_db, book):
    with app_db() as db:
        detail = run_tool(_ctx(db), "valeur", {"valeur": "sopra"})
        with pytest.raises(ToolError, match="n'est détenu"):
            run_tool(_ctx(db, {book["pea"]}), "valeur", {"valeur": "SOP.PA"})
    assert detail["instrument"]["symbol"] == "SOP.PA" and "prices" not in detail
    assert detail["positions"][0]["account"] == "CTO"


def test_tools_explain_unknown_names_and_bad_arguments(app_db, book):
    with app_db() as db:
        with pytest.raises(ToolError, match="Aucun compte"):
            run_tool(_ctx(db), "performance", {"compte": "Livret"})
        with pytest.raises(ToolError, match="Paramètres invalides"):
            run_tool(_ctx(db), "depenses_mois", {"mois": "2026-13"})
        with pytest.raises(ToolError, match="Outil inconnu"):
            run_tool(_ctx(db), "supprimer_tout", {})


def test_spending_defaults_to_the_previous_month(app_db, book):
    with app_db() as db:
        result = run_tool(_ctx(db), "depenses_mois", {})
    assert result["month"] == "2026-11" and result["spending"] == "-42.10"


# --- agent loop and number guard --------------------------------------------------------------------------------

def _turn(db, model, question="Combien ai-je sur le compte courant ?", history=()):
    events = list(agent.run_turn(_ctx(db), list(history), question, llm=model))
    return events[:-1], events[-1]["turn"]


def test_answer_citing_tool_figures_passes(app_db, book):
    model = FakeModel(call("comptes"), AIMessage(content="Ton compte Courant affiche 1 500,00 €."))
    with app_db() as db:
        steps, turn = _turn(db, model)
    assert steps == [{"type": "step", "tool": "comptes", "label": "les comptes", "writes": False}]
    assert (turn.outcome, turn.text, turn.tools) == ("ok", "Ton compte Courant affiche 1 500,00 €.", ["comptes"])
    assert turn.links == [{"label": "Comptes", "href": "#/accounts"}]
    assert {tool.name for tool in READ_TOOLS} < {tool["function"]["name"] for tool in model.tools}
    assert "1500.00" in model.calls[1][-1].content  # the tool result went back to the model


def test_invented_number_is_retried_then_discarded(app_db, book):
    model = FakeModel(call("comptes"), AIMessage(content="Tu as 2 000 € de côté."),
                      AIMessage(content="Tu as environ 1 800 €."))
    with app_db() as db:
        _steps, turn = _turn(db, model)
    assert turn.outcome == "fallback" and turn.text == agent.FALLBACK
    assert "2000" in model.calls[-1][-1].content  # the retry named the invented figure


def test_retry_that_fixes_the_figures_is_kept(app_db, book):
    model = FakeModel(call("comptes"), AIMessage(content="Environ 1 600 €."), AIMessage(content="Exactement 1500 €."))
    with app_db() as db:
        _steps, turn = _turn(db, model)
    assert (turn.outcome, turn.text) == ("ok", "Exactement 1500 €.")


def test_numbers_from_the_question_and_earlier_turns_are_allowed(app_db, book):
    model = FakeModel(AIMessage(content="Pour 250 € par mois pendant 12 mois, ouvre l'écran Allocation."))
    with app_db() as db:
        _steps, turn = _turn(db, model, "Je veux placer 250 € par mois", history=[("assistant", "Voici 12 mois.")])
    assert turn.outcome == "ok"


def test_tool_errors_go_back_to_the_model(app_db, book):
    model = FakeModel(call("performance", {"compte": "Livret"}), AIMessage(content="Quel compte veux-tu dire ?"))
    with app_db() as db:
        _steps, turn = _turn(db, model)
    assert turn.outcome == "ok"
    assert "Aucun compte" in model.calls[1][-1].content


def test_tool_calls_stop_at_the_limit(app_db, book):
    replies = [call("signaux", call_id=str(index)) for index in range(agent.MAX_TOOL_CALLS)]
    model = FakeModel(*replies, AIMessage(content="Voici ce que j'ai trouvé."))
    with app_db() as db:
        _steps, turn = _turn(db, model)
    assert len(turn.tools) == agent.MAX_TOOL_CALLS and turn.text == "Voici ce que j'ai trouvé."


def test_provider_failure_is_a_plain_message(app_db, book):
    class Broken(FakeModel):
        def invoke(self, messages):
            raise RuntimeError("https://api.example/v1?key=sk-secret")

    with app_db() as db:
        _steps, turn = _turn(db, Broken())
    assert turn.outcome == "error" and "sk-secret" not in turn.text


# --- API ---------------------------------------------------------------------------------------------------------

@pytest.fixture
def api(app_db, book, monkeypatch):
    import main

    monkeypatch.setattr(settings_api, "TRUSTED_SETTINGS_ORIGINS", (ORIGIN,))
    monkeypatch.setattr(store, "enabled", lambda: True)
    secrets = {"owner": make_user(app_db, "owner"), "viewer": make_user(app_db, "viewer", "viewer"),
               "bob": make_user(app_db, "bob", "member")}

    def client(username):
        session = TestClient(main.app, headers={"Origin": ORIGIN})
        login(session, username, secrets[username])
        return session

    return client


def _ask(client, conversation_id, question):
    response = client.post(f"/api/assistant/conversations/{conversation_id}/messages", json={"question": question})
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("text/event-stream")
    return [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]


def test_conversation_round_trip(api, app_db, monkeypatch):
    model = FakeModel(call("comptes"), AIMessage(content="Ton compte Courant affiche 1500 €."))
    monkeypatch.setattr(agent, "get_llm", lambda usage=None: model)
    owner = api("owner")
    created = owner.post("/api/assistant/conversations", json={"question": "Combien sur le Courant ?"})
    assert created.status_code == 201 and created.json()["title"] == "Combien sur le Courant ?"
    conversation_id = created.json()["id"]

    events = _ask(owner, conversation_id, "Combien sur le Courant ?")
    assert [event["type"] for event in events] == ["step", "answer"]
    assert events[1]["message"]["content"] == "Ton compte Courant affiche 1500 €."
    assert events[1]["message"]["links"] == [{"label": "Comptes", "href": "#/accounts"}]

    detail = owner.get(f"/api/assistant/conversations/{conversation_id}").json()
    assert [(item["role"], item["outcome"]) for item in detail["messages"]] == [("user", None), ("assistant", "ok")]
    assert [item["id"] for item in owner.get("/api/assistant/conversations").json()] == [conversation_id]
    with app_db() as db:  # stored encrypted
        assert "Courant" not in db.execute(text("SELECT content FROM assistant_message")).scalars().first()

    deleted = owner.delete(f"/api/assistant/conversations/{conversation_id}")
    assert deleted.status_code == 204
    assert owner.get(f"/api/assistant/conversations/{conversation_id}").status_code == 404


def test_conversations_are_private_and_viewers_may_ask(api, monkeypatch):
    monkeypatch.setattr(agent, "get_llm", lambda usage=None: FakeModel(AIMessage(content="Bonjour.")))
    owner, viewer = api("owner"), api("viewer")
    mine = owner.post("/api/assistant/conversations", json={"question": "Bonjour"}).json()["id"]
    assert viewer.get(f"/api/assistant/conversations/{mine}").status_code == 404
    refused = viewer.post(f"/api/assistant/conversations/{mine}/messages", json={"question": "x"})
    assert refused.status_code == 404

    theirs = viewer.post("/api/assistant/conversations", json={"question": "Bonjour"})
    assert theirs.status_code == 201
    assert _ask(viewer, theirs.json()["id"], "Bonjour")[-1]["message"]["content"] == "Bonjour."


def test_member_tools_see_only_their_accounts(api, app_db, book, monkeypatch):
    with app_db() as db:
        db.get(Account, book["pea"]).owner_user_id = db.scalar(select(AppUser.id).where(AppUser.username == "bob"))
        db.commit()
    model = FakeModel(call("comptes"), AIMessage(content="Tu as un compte."))
    monkeypatch.setattr(agent, "get_llm", lambda usage=None: model)
    bob = api("bob")
    conversation_id = bob.post("/api/assistant/conversations", json={"question": "Mes comptes ?"}).json()["id"]
    _ask(bob, conversation_id, "Mes comptes ?")
    tool_result = json.loads(model.calls[1][-1].content)
    assert [row["name"] for row in tool_result["accounts"]] == ["PEA de Bob"]


def test_disabled_rate_limited_and_cross_origin(api, monkeypatch):
    owner = api("owner")
    conversation_id = owner.post("/api/assistant/conversations", json={"question": "Bonjour"}).json()["id"]
    url = f"/api/assistant/conversations/{conversation_id}/messages"
    cross_origin = owner.post(url, json={"question": "x"}, headers={"Origin": "https://attacker.invalid"})
    assert cross_origin.status_code == 403
    empty = owner.post(url, json={"question": ""})
    assert empty.status_code == 422

    monkeypatch.setattr(store, "questions_last_hour", lambda db, user_id: store.MESSAGES_PER_HOUR)
    limited = owner.post(url, json={"question": "x"})
    assert limited.status_code == 429 and limited.json()["detail"]["code"] == "assistant_rate_limited"

    monkeypatch.setattr(store, "enabled", lambda: False)
    disabled = owner.post(url, json={"question": "x"})
    assert disabled.status_code == 503 and disabled.json()["detail"]["code"] == "assistant_disabled"
    assert owner.get("/api/assistant/status").json()["enabled"] is False


def test_questions_last_hour_counts_only_recent_questions(app_db, book):
    make_user(app_db, "owner")
    now = datetime(2026, 12, 19, 12, tzinfo=timezone.utc)
    with app_db() as db:
        user_id = db.scalar(select(AppUser.id))
        found = store.create(db, user_id, "Bonjour")
        for minutes in (5, 30, 90):
            db.add(AssistantMessage(conversation_id=found.id, role="user", content="q",
                                    created_at=now - timedelta(minutes=minutes)))
        db.add(AssistantMessage(conversation_id=found.id, role="assistant", content="r", created_at=now))
        db.commit()
        assert store.questions_last_hour(db, user_id, now) == 2


# --- retention and settings --------------------------------------------------------------------------------------

def test_purge_drops_conversations_idle_past_the_retention(app_db, book, monkeypatch):
    from jobs.daily_collection import purge_conversations

    make_user(app_db, "owner")
    monkeypatch.setattr(store, "retention_days", lambda: 30)
    with app_db() as db:
        user_id = db.scalar(select(AppUser.id))
        old, recent = store.create(db, user_id, "ancienne"), store.create(db, user_id, "récente")
        store.add_message(db, old, "user", "q")
        old.updated_at = datetime(2026, 11, 1, tzinfo=timezone.utc)
        recent.updated_at = datetime(2026, 12, 1, tzinfo=timezone.utc)
        db.commit()
        assert purge_conversations(db, TODAY) == 1
        db.commit()
        assert [item.title for item in db.scalars(select(AssistantConversation))] == ["récente"]
        assert db.scalar(select(AssistantMessage.id)) is None


def test_retention_days_is_bounded(monkeypatch):
    for stored, expected in ((None, 30), ("abc", 30), (0, 1), (90, 90), (1000, 365)):
        monkeypatch.setattr(store, "get_setting", lambda key, default, value=stored: default if value is None else value)
        assert store.retention_days() == expected


def test_each_usage_may_name_its_own_model(monkeypatch):
    from utils import llm

    stored = {"LLM_PROVIDER": "ollama", "OLLAMA_MODEL": "llama-base", "LLM_MODEL_ASSISTANT": " qwen-tools "}
    monkeypatch.setattr(llm, "get_setting", lambda key, default: stored.get(key, default))
    monkeypatch.setattr(llm, "ChatOllama", lambda **kwargs: kwargs)
    assert llm.get_llm_details("assistant")[2] == "qwen-tools"
    assert llm.get_llm_details("news")[2] == "llama-base"
    assert llm.get_llm_details()[2] == "llama-base"
    with pytest.raises(ValueError):
        llm.get_llm_details("other")


def test_settings_accept_an_empty_usage_model_and_bound_the_retention():
    assert settings_api._coerce_value("LLM_MODEL_ASSISTANT", "  ") == ""
    assert settings_api._coerce_value("ASSISTANT_RETENTION_DAYS", "45") == 45
    assert settings_api._coerce_value("ASSISTANT_ENABLED", "false") is False
    from fastapi import HTTPException

    with pytest.raises(HTTPException):
        settings_api._coerce_value("ASSISTANT_RETENTION_DAYS", 400)
    with pytest.raises(HTTPException):
        settings_api._coerce_value("OPENAI_MODEL", "")

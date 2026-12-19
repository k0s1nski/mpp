"""Owner-defined account groupings and manual pockets (ADR 0020, database.md asset_group)."""

from datetime import date
from decimal import Decimal

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import api.settings as settings_api
from api.accounts import router as accounts_router
from api.groups import router as groups_router
from api.portfolio import router as portfolio_router
from auth_helpers import as_owner
from models.schema import Account, AssetGroup
from services.groups import totals_by_group

TODAY = date(2026, 12, 19)
D = Decimal


@pytest.fixture
def client(app_db, monkeypatch):
    monkeypatch.setattr(settings_api, "TRUSTED_SETTINGS_ORIGINS", ("http://testserver",))
    app = as_owner(FastAPI())
    for router in (accounts_router, groups_router, portfolio_router):
        app.include_router(router)
    return TestClient(app, headers={"Origin": "http://testserver"})


def _group(app_db, name):
    with app_db() as db:
        return db.query(AssetGroup).filter_by(name=name).one().id


def _create(client, **body):
    response = client.post("/api/accounts", json={"broker": "Banque", **body})
    assert response.status_code == 201, response.text
    return response.json()


def test_seeded_groups(client):
    groups = client.get("/api/groups").json()
    assert [(g["name"], g["role"]) for g in groups] == [
        ("Liquidités", "cash"), ("Épargne", "savings"), ("Bourse", "investment"),
        ("Épargne salariale", "investment"), ("Retraite", "retirement"),
    ]
    assert all(g["in_net_worth"] for g in groups)


def test_default_group_from_kind(client, app_db):
    current = _create(client, name="Courant", kind="current")
    pereco = _create(client, name="Retraite Amundi", kind="employee_savings", plan="pereco")
    pee = _create(client, name="PEE", kind="employee_savings", plan="pee")
    pea = _create(client, name="PEA", kind="pea")
    assert current["asset_group_id"] == _group(app_db, "Liquidités")
    assert pereco["asset_group_id"] == _group(app_db, "Retraite")
    assert pee["asset_group_id"] == _group(app_db, "Épargne salariale")
    assert pea["asset_group_id"] == _group(app_db, "Bourse")


def test_default_group_survives_a_rename(client, app_db):
    cash = _group(app_db, "Liquidités")
    assert client.patch(f"/api/groups/{cash}", json={"name": "Trésorerie"}).status_code == 200
    assert _create(client, name="Courant", kind="current")["asset_group_id"] == cash


def test_pocket_not_double_counted(client, app_db):
    parent = _create(client, name="Revolut", kind="current", manual_balance="1000")
    projets = client.post("/api/groups", json={"name": "Projets", "role": "savings"}).json()
    pocket = _create(client, name="Voyage", kind="pocket", parent_account_id=parent["id"],
                     manual_balance="300", asset_group_id=projets["id"])
    assert pocket["balance_source"] == "manual" and pocket["parent_account_id"] == parent["id"]

    with app_db() as db:
        totals = {t.name: t for t in totals_by_group(db, TODAY)}
    assert totals["Liquidités"].amount == D("700") and totals["Liquidités"].accounts == [parent["id"]]
    assert totals["Projets"].amount == D("300") and totals["Projets"].accounts == [pocket["id"]]

    portfolio = client.get("/api/portfolio", params={"as_of": TODAY.isoformat()}).json()
    assert portfolio["net_worth"] == "1000.00"
    by_name = {g["name"]: g for g in portfolio["groups"]}
    assert by_name["Liquidités"]["amount"] == "700.00" and by_name["Projets"]["amount"] == "300.00"


def test_pocket_needs_a_parent_account(client):
    assert client.post("/api/accounts", json={"name": "P", "kind": "pocket", "broker": "b",
                                              "manual_balance": "1"}).status_code == 422
    other_pocket_parent = _create(client, name="Parent", kind="current")
    pocket = _create(client, name="P1", kind="pocket", parent_account_id=other_pocket_parent["id"], manual_balance="1")
    nested = client.post("/api/accounts", json={"name": "P2", "kind": "pocket", "broker": "b",
                                                 "parent_account_id": pocket["id"], "manual_balance": "1"})
    assert nested.status_code == 422


def test_group_excluded_from_net_worth(client, app_db):
    _create(client, name="Courant", kind="current", manual_balance="500")
    held = client.post("/api/groups", json={"name": "Pour Léa", "role": "other", "in_net_worth": False}).json()
    _create(client, name="Livret Léa", kind="savings", manual_balance="200", asset_group_id=held["id"])
    portfolio = client.get("/api/portfolio", params={"as_of": TODAY.isoformat()}).json()
    by_name = {g["name"]: g for g in portfolio["groups"]}
    assert by_name["Pour Léa"]["amount"] == "200.00"
    assert portfolio["net_worth"] == "500.00"


def test_delete_used_group_refused(client, app_db):
    cash = _group(app_db, "Liquidités")
    _create(client, name="Courant", kind="current")
    assert client.delete(f"/api/groups/{cash}").status_code == 409
    spare = client.post("/api/groups", json={"name": "Vide", "role": "other"}).json()
    assert client.delete(f"/api/groups/{spare['id']}").status_code == 204


def test_move_account_to_another_group(client, app_db):
    account = _create(client, name="Courant", kind="current", manual_balance="10")
    savings = _group(app_db, "Épargne")
    moved = client.patch(f"/api/accounts/{account['id']}", json={"asset_group_id": savings, "manual_balance": "20"})
    assert moved.status_code == 200 and moved.json()["asset_group_id"] == savings
    assert moved.json()["manual_balance"] == "20.00"
    with app_db() as db:
        assert db.get(Account, account["id"]).asset_group_id == savings

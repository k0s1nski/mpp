"""Import journal, detail and revert (ADR 0024). Fixture rows are invented."""

from datetime import date
from decimal import Decimal

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import func, select

import api.settings as settings_api
from api.accounts import router as accounts_router
from api.history import imports_router as history_router
from api.imports import router as imports_router
from auth.dependency import AccountScope, account_scope, require_recent_totp
from auth_helpers import as_owner
from models.auth import AppUser
from models.schema import EmployeeSavingsPosition, ImportBatch, Transaction
from test_imports_api import OPERATIONS, POSITIONS, TR, _account, _confirm, _preview

D = Decimal


@pytest.fixture
def client(app_db, monkeypatch):
    monkeypatch.setattr(settings_api, "TRUSTED_SETTINGS_ORIGINS", ("http://testserver",))
    app = as_owner(FastAPI())
    app.dependency_overrides[require_recent_totp] = lambda: None  # covered by the auth tests
    for router in (accounts_router, history_router, imports_router):
        app.include_router(router)
    test_client = TestClient(app, headers={"Origin": "http://testserver"})
    test_client.db = app_db
    test_client.app_under_test = app
    return test_client


def _import_tr(client, cto, pea, name="export.csv"):
    batch_id = _preview(client, TR, name=name).json()["batch_id"]
    assert _confirm(client, batch_id, TR, {"cto": cto, "pea": pea}, name=name).status_code == 200
    return batch_id


def _import_positions(client, pee):
    batch_id = _preview(client, POSITIONS, source="amundi_positions", name="avoirs.xlsx", as_of="2026-12-18").json()[
        "batch_id"]
    response = _confirm(client, batch_id, POSITIONS, {"pee": pee}, name="avoirs.xlsx", opening_costs={"0": "480"})
    assert response.status_code == 200, response.text
    return batch_id


def _rows(client, model, batch_id):
    with client.db() as db:
        return db.scalar(select(func.count()).select_from(model).where(model.import_batch_id == batch_id))


def test_every_imported_row_has_batch_id(client):
    cto, pea = _account(client, "cto"), _account(client, "pea")
    pee = _account(client, "employee_savings", plan="pee")
    tr = _import_tr(client, cto, pea)
    positions = _import_positions(client, pee)
    ops = _preview(client, OPERATIONS, source="amundi_operations", name="ops.xlsx").json()["batch_id"]
    assert _confirm(client, ops, OPERATIONS, {"pee": pee}, name="ops.xlsx",
                    opening_costs={"0": "800"}).status_code == 200
    with client.db() as db:
        imported = db.scalars(select(Transaction).where(Transaction.source != "manual")).all()
        assert imported and all(row.import_batch_id is not None for row in imported)
        assert {row.import_batch_id for row in imported if row.source == "trade_republic_csv"} == {tr}
        assert {row.import_batch_id for row in imported if row.source == "amundi_operations"} == {ops}
        assert {row.import_batch_id for row in db.scalars(select(EmployeeSavingsPosition))} == {positions}


def test_history_lists_imports_with_counts_and_filters(client):
    cto, pea = _account(client, "cto"), _account(client, "pea")
    pee = _account(client, "employee_savings", plan="pee")
    tr = _import_tr(client, cto, pea)
    _import_positions(client, pee)
    _preview(client, TR, name="again.csv")  # left previewed

    listed = client.get("/api/imports").json()
    assert [item["source"] for item in listed] == ["trade_republic_csv", "amundi_positions", "trade_republic_csv"]
    first = next(item for item in listed if item["id"] == tr)
    assert first["status"] == "confirmed" and first["counts"] == {
        "total": 11, "created": 4, "duplicate": 0, "ignored": 3, "to_review": 2, "error": 0}
    assert first["file_name"] == "export.csv" and first["period_start"] == "2026-03-02"
    assert [item["id"] for item in client.get("/api/imports", params={"status": "previewed"}).json()] == [
        listed[0]["id"]]
    assert {item["source"] for item in client.get("/api/imports", params={"source": "amundi_positions"}).json()} == {
        "amundi_positions"}
    assert client.get("/api/imports", params={"status": "nope"}).status_code == 422


def test_issue_messages_contain_no_values(client):
    cto, pea = _account(client, "cto"), _account(client, "pea")
    batch_id = _import_tr(client, cto, pea)
    response = client.get(f"/api/imports/{batch_id}")
    assert response.status_code == 200
    body = response.json()
    assert [(i["row_number"], i["code"], i["severity"]) for i in body["issues"]] == [
        (11, "unknown_type", "warning"), (12, "unpaired_delivery", "warning")]
    assert all(set(issue) == {"row_number", "code", "severity", "resolved"} for issue in body["issues"])
    for value in ("Jean Exemple", "Nouveau type", "Gamma Coin", "Boulangerie", "ACME", "FR76"):
        assert value not in response.text
    assert body["revertable"] is True


def test_revert_removes_only_that_batch(client):
    cto, pea = _account(client, "cto"), _account(client, "pea")
    pee = _account(client, "employee_savings", plan="pee")
    tr = _import_tr(client, cto, pea)
    positions = _import_positions(client, pee)
    with client.db() as db:
        manual = Transaction(account_id=pea, kind="deposit", date=date(2026, 8, 1), amount=D("100"), source="manual")
        db.add(manual)
        db.commit()
        manual_id = manual.id

    response = client.post(f"/api/imports/{tr}/revert")
    assert response.status_code == 204, response.text
    assert _rows(client, Transaction, tr) == 0
    assert _rows(client, Transaction, positions) == 1 and _rows(client, EmployeeSavingsPosition, positions) == 1
    with client.db() as db:
        assert db.get(Transaction, manual_id) is not None
        batch = db.get(ImportBatch, tr)
        assert batch.status == "reverted" and batch.reverted_at is not None
    again = client.post(f"/api/imports/{tr}/revert")
    assert again.status_code == 409 and again.json()["detail"]["code"] == "import_not_revertable"
    # The same file can be imported again once reverted.
    assert _confirm(client, _preview(client, TR, name="back.csv").json()["batch_id"], TR, {"cto": cto, "pea": pea},
                    name="back.csv").json()["created"] == 4


def test_revert_blocked_by_later_sale(client):
    cto, pea = _account(client, "cto"), _account(client, "pea")
    tr = _import_tr(client, cto, pea)
    with client.db() as db:
        acme = db.scalar(select(Transaction.instrument_id).where(Transaction.import_batch_id == tr,
                                                                  Transaction.kind == "buy",
                                                                  Transaction.account_id == cto))
        sale = Transaction(account_id=cto, instrument_id=acme, kind="sell", date=date(2026, 9, 1), quantity=D("5"),
                           unit_price=D("7"), amount=D("35"), source="manual")
        db.add(sale)
        db.commit()
        sale_id = sale.id

    response = client.post(f"/api/imports/{tr}/revert")
    assert response.status_code == 409
    detail = response.json()["detail"]
    assert detail["code"] == "revert_blocked"
    assert detail["blocking"] == [{"transaction_id": sale_id, "account_id": cto, "date": "2026-09-01",
                                   "kind": "sell", "import_batch_id": None}]
    assert _rows(client, Transaction, tr) == 4
    with client.db() as db:
        assert db.get(ImportBatch, tr).status == "confirmed"
    assert client.get(f"/api/imports/{tr}").json()["status"] == "confirmed"


def test_history_hides_other_users_accounts(client):
    cto, pea = _account(client, "cto"), _account(client, "pea")
    pee = _account(client, "employee_savings", plan="pee")
    tr = _import_tr(client, cto, pea)
    positions = _import_positions(client, pee)
    member = AppUser(id=4242, username="member", display_name="Member", role="member")
    client.app_under_test.dependency_overrides[account_scope] = lambda: AccountScope(member, {pee}, {pee})

    assert [item["id"] for item in client.get("/api/imports").json()] == [positions]
    assert client.get(f"/api/imports/{tr}").status_code == 404
    assert client.post(f"/api/imports/{tr}/revert").status_code == 404

    # Read access without write access cannot revert.
    client.app_under_test.dependency_overrides[account_scope] = lambda: AccountScope(member, {pee}, set())
    assert client.post(f"/api/imports/{positions}/revert").status_code == 403
    assert _rows(client, EmployeeSavingsPosition, positions) == 1


def test_revert_needs_a_fresh_code(client):
    cto, pea = _account(client, "cto"), _account(client, "pea")
    tr = _import_tr(client, cto, pea)
    del client.app_under_test.dependency_overrides[require_recent_totp]
    response = client.post(f"/api/imports/{tr}/revert")
    assert response.status_code == 403 and response.json()["detail"]["code"] == "totp_required"
    assert _rows(client, Transaction, tr) == 4
    assert client.post(f"/api/imports/{tr}/revert", headers={"Origin": "http://evil"}).status_code == 403


def test_revert_refused_when_it_would_lose_an_earlier_opening(client):
    pee = _account(client, "employee_savings", plan="pee")
    _import_positions(client, pee)  # opening position, cost 480
    ops = _preview(client, OPERATIONS, source="amundi_operations", name="ops.xlsx").json()["batch_id"]
    assert _confirm(client, ops, OPERATIONS, {"pee": pee}, name="ops.xlsx",
                    opening_costs={"0": "800"}).status_code == 200  # replaces the opening
    response = client.post(f"/api/imports/{ops}/revert")
    assert response.status_code == 409 and response.json()["detail"]["code"] == "opening_replaced"
    assert _rows(client, Transaction, ops) == 3

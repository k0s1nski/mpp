"""Statement import flow (ADR 0020, 0024): preview, confirm, discard. Fixture rows are invented."""

from datetime import date
from decimal import Decimal
from io import BytesIO
from pathlib import Path
import json
import os
import tempfile

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from openpyxl import Workbook
from sqlalchemy import inspect, func, select

import api.settings as settings_api
from api.accounts import router as accounts_router
from api.imports import router as imports_router
from auth_helpers import as_owner
from models.schema import EmployeeSavingsPosition, ImportBatch, ImportIssue, Instrument, Transaction

FIXTURES = Path(__file__).parent / "fixtures"
TR = (FIXTURES / "trade_republic_sample.csv").read_bytes()
D = Decimal


@pytest.fixture
def client(app_db, monkeypatch):
    monkeypatch.setattr(settings_api, "TRUSTED_SETTINGS_ORIGINS", ("http://testserver",))
    app = as_owner(FastAPI())
    for router in (accounts_router, imports_router):
        app.include_router(router)
    test_client = TestClient(app, headers={"Origin": "http://testserver"})
    test_client.db = app_db
    return test_client


def _account(client, kind, name=None, **extra):
    response = client.post("/api/accounts", json={"name": name or kind, "kind": kind, "broker": "Broker", **extra})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _preview(client, data, source="trade_republic_csv", name="export.csv", **form):
    return client.post("/api/imports/preview", files={"file": (name, data)}, data={"source": source, **form})


def _confirm(client, batch_id, data, mapping, name="export.csv", **extra):
    form = {"mapping": json.dumps(mapping), **{k: json.dumps(v) for k, v in extra.items()}}
    return client.post(f"/api/imports/{batch_id}/confirm", files={"file": (name, data)}, data=form)


def _count(client, model):
    with client.db() as db:
        return db.scalar(select(func.count()).select_from(model))


def test_preview_writes_nothing(client):
    cto = _account(client, "cto")
    response = _preview(client, TR)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["new"] == 4 and body["duplicates"] == 0 and body["ignored"] == 3
    assert {t["key"]: t["suggested_account_id"] for t in body["targets"]} == {"cto": cto, "pea": None}
    assert [w["code"] for w in body["warnings"]] == ["unknown_type", "unpaired_delivery"]
    assert "Achat ACME" not in response.text and "Jean Exemple" not in response.text  # no labels, no counterparty
    assert _count(client, Transaction) == 0 and _count(client, Instrument) == 0
    with client.db() as db:
        batch = db.get(ImportBatch, body["batch_id"])
        assert batch.status == "previewed" and batch.file_size == len(TR) and batch.rows_total == 11
        assert batch.file_name == "export.csv"
        assert db.scalar(select(func.count()).select_from(ImportIssue)) == 2


def test_confirm_creates_rows_and_journal(client):
    cto, pea = _account(client, "cto"), _account(client, "pea")
    batch_id = _preview(client, TR).json()["batch_id"]
    response = _confirm(client, batch_id, TR, {"cto": cto, "pea": pea})
    assert response.status_code == 200, response.text
    assert response.json() == {"batch_id": batch_id, "created": 4, "duplicates": 0, "ignored": 3, "refreshing": True}
    with client.db() as db:
        rows = db.scalars(select(Transaction).order_by(Transaction.date)).all()
        assert [(r.account_id, r.kind, r.source) for r in rows] == [
            (cto, "buy", "trade_republic_csv"), (cto, "sell", "trade_republic_csv"),
            (cto, "dividend", "trade_republic_csv"), (pea, "buy", "trade_republic_csv")]
        assert rows[0].tax == D("0.15") and rows[0].fees == D("1") and rows[0].import_batch_id == batch_id
        assert db.scalar(select(Instrument.isin).where(Instrument.id == rows[0].instrument_id)) == "FR0000000001"
        batch = db.get(ImportBatch, batch_id)
        assert batch.status == "confirmed" and batch.rows_created == 4 and sorted(batch.account_ids) == sorted([cto, pea])


def test_second_import_creates_nothing(client):
    cto, pea = _account(client, "cto"), _account(client, "pea")
    first = _preview(client, TR).json()["batch_id"]
    assert _confirm(client, first, TR, {"cto": cto, "pea": pea}).status_code == 200
    again = _preview(client, TR, name="export-2.csv").json()
    assert again["new"] == 0 and again["duplicates"] == 4
    response = _confirm(client, again["batch_id"], TR, {"cto": cto, "pea": pea}, name="export-2.csv")
    assert response.json()["created"] == 0 and response.json()["duplicates"] == 4
    assert _count(client, Transaction) == 4


def test_confirm_is_atomic(client):
    cto, pea = _account(client, "cto"), _account(client, "pea")
    # Selling more than the file buys: the whole import is refused, nothing is saved.
    data = TR.replace(b'"-4.0000000000","6.0000000000"', b'"-40.0000000000","6.0000000000"')
    batch_id = _preview(client, data).json()["batch_id"]
    response = _confirm(client, batch_id, data, {"cto": cto, "pea": pea})
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "negative_holdings"
    assert _count(client, Transaction) == 0 and _count(client, Instrument) == 0
    with client.db() as db:
        assert db.get(ImportBatch, batch_id).status == "failed"


def test_confirm_checks_the_file_and_mapping(client):
    cto = _account(client, "cto")
    batch_id = _preview(client, TR).json()["batch_id"]
    assert _confirm(client, batch_id, TR + b"\n", {"cto": cto, "pea": cto}).json()["detail"]["code"] == "file_changed"
    response = _confirm(client, batch_id, TR, {"cto": cto, "pea": cto})  # a CTO is not a PEA
    assert response.status_code == 422 and response.json()["detail"]["code"] == "account_kind_mismatch"
    assert _confirm(client, batch_id, TR, {"cto": cto}).json()["detail"]["code"] == "account_missing"


def test_file_not_stored(client):
    columns = {table: {c["name"] for c in inspect(client.db.kw["bind"]).get_columns(table)}
               for table in ("import_batch", "import_issue")}
    assert not any("content" in c or "blob" in c or "data" == c for cols in columns.values() for c in cols)
    before = set(os.listdir(tempfile.gettempdir()))
    cto, pea = _account(client, "cto"), _account(client, "pea")
    batch_id = _preview(client, TR).json()["batch_id"]
    _confirm(client, batch_id, TR, {"cto": cto, "pea": pea})
    assert set(os.listdir(tempfile.gettempdir())) - before == set()


def test_discard_keeps_the_journal(client):
    batch_id = _preview(client, TR).json()["batch_id"]
    assert client.delete(f"/api/imports/{batch_id}").status_code == 204
    with client.db() as db:
        assert db.get(ImportBatch, batch_id).status == "discarded"
    assert client.delete(f"/api/imports/{batch_id}").status_code == 409


def test_refused_file_is_a_clean_error(client):
    response = _preview(client, b"hello", source="amundi_operations", name="x.xlsb")
    assert response.status_code == 422 and response.json()["detail"]["code"] == "not_a_workbook"
    assert _count(client, ImportBatch) == 0


def _xlsx(rows):
    book = Workbook()
    for row in rows:
        book.active.append(list(row))
    buffer = BytesIO()
    book.save(buffer)
    return buffer.getvalue()


OPERATIONS = _xlsx([
    ["Date de comptabilisation de l'opération", "Libellé du mouvement", "Entreprise", "Dispositif d'épargne",
     "Nature* d'épargne", "Support de placement", "Prix unitaire / Valeur liquidative", "Quantité",
     "Montant net (2)", "Date de disponibilité"],
    ["01/02/2026", "SOUS/VVP", "Exemple SA", "PEE", "", "FCPE A", 40, 50, 2000, "01/12/2030"],
    ["01/03/2026", "Remboursement", "Exemple SA", "PEE", "", "FCPE A", 41, -60, -2460, "01/12/2030"],
])
POSITIONS = _xlsx([
    ["Libellé dispositif", None, "Libellé FCPE", "Échéance", "nombre de parts", "VL", "Montant évalué", "Total"],
    ["PEE", None, "FCPE A", "01/12/2030", 12.5, 42, 525, 525],
])


def test_amundi_history_shorter_than_holdings_gets_openings(client):
    pee = _account(client, "employee_savings", plan="pee")
    # The journal sells more than it buys and no holdings are known yet: refused.
    ops = _preview(client, OPERATIONS, source="amundi_operations", name="ops.xlsx").json()
    assert {t["key"]: t["suggested_account_id"] for t in ops["targets"]} == {"pee": pee}
    assert ops["openings"] == []
    refused = _confirm(client, ops["batch_id"], OPERATIONS, {"pee": pee}, name="ops.xlsx")
    assert refused.status_code == 422 and refused.json()["detail"]["code"] == "negative_holdings"

    # "Mes avoirs" first: with no history, the whole holding is the opening position.
    snapshot = _preview(client, POSITIONS, source="amundi_positions", name="avoirs.xlsx", as_of="2026-12-18").json()
    assert snapshot["openings"] == [{"index": 0, "key": "pee", "name": "FCPE A", "unlock_date": "2030-12-01",
                                     "units": "12.5", "nav": "42"}]
    assert _confirm(client, snapshot["batch_id"], POSITIONS, {"pee": pee}, name="avoirs.xlsx",
                    opening_costs={}).status_code == 422  # every opening needs its cost
    assert _confirm(client, snapshot["batch_id"], POSITIONS, {"pee": pee}, name="avoirs.xlsx",
                    opening_costs={"0": "480"}).status_code == 200

    # Then the journal: the opening grows to what the journal does not explain, dated before it.
    ops = _preview(client, OPERATIONS, source="amundi_operations", name="ops.xlsx").json()
    assert [(o["units"], o["nav"]) for o in ops["openings"]] == [("22.5", "42")]
    response = _confirm(client, ops["batch_id"], OPERATIONS, {"pee": pee}, name="ops.xlsx", opening_costs={"0": "800"})
    assert response.status_code == 200, response.text
    with client.db() as db:
        opening = db.scalars(select(Transaction).where(Transaction.kind == "transfer_in")).one()
        assert (opening.quantity, opening.amount, opening.date) == (D("22.5"), D("800"), date(2026, 1, 31))
        assert opening.source == "amundi_opening" and opening.unlock_date == date(2030, 12, 1)
        assert db.scalar(select(func.count()).select_from(EmployeeSavingsPosition)) == 1
        assert db.scalar(select(func.count()).select_from(Transaction)) == 3


def test_amundi_imports_record_fund_navs(client):
    """Funds are valued from their NAV: an import stores the NAVs its file gives, never over a manual one."""
    from models.schema import FundNav
    pee = _account(client, "employee_savings", plan="pee")
    snapshot = _preview(client, POSITIONS, source="amundi_positions", name="avoirs.xlsx", as_of="2026-12-18").json()
    assert _confirm(client, snapshot["batch_id"], POSITIONS, {"pee": pee}, name="avoirs.xlsx",
                    opening_costs={"0": "480"}).status_code == 200
    with client.db() as db:
        fund = db.scalars(select(Instrument).where(Instrument.name == "FCPE A")).one()
        db.add(FundNav(instrument_id=fund.id, date=date(2026, 3, 1), nav=D("41.5"), source="manual"))
        db.commit()
    ops = _preview(client, OPERATIONS, source="amundi_operations", name="ops.xlsx").json()
    assert _confirm(client, ops["batch_id"], OPERATIONS, {"pee": pee}, name="ops.xlsx",
                    opening_costs={"0": "800"}).status_code == 200
    with client.db() as db:
        navs = {(row.date, row.nav, row.source) for row in db.scalars(select(FundNav))}
    assert navs == {(date(2026, 12, 18), D("42"), "import"), (date(2026, 2, 1), D("40"), "import"),
                    (date(2026, 3, 1), D("41.5"), "manual")}


def test_source_is_detected_and_positions_dated_today(client):
    """ADR 0025: dropping the file is enough; "Mes avoirs" without a date is dated today."""
    pee = _account(client, "employee_savings", plan="pee")
    for data, name, source in ((TR, "export.csv", "trade_republic_csv"), (OPERATIONS, "ops.xlsx", "amundi_operations"),
                               (POSITIONS, "avoirs.xlsx", "amundi_positions")):
        response = client.post("/api/imports/preview", files={"file": (name, data)})
        assert response.status_code == 200, response.text
        body = response.json()
        assert (body["source"], body["detected"]) == (source, True)
    assert body["as_of"] == date.today().isoformat() and body["period_start"] == date.today().isoformat()
    assert {t["key"]: t["suggested_account_id"] for t in body["targets"]} == {"pee": pee}
    unknown = client.post("/api/imports/preview", files={"file": ("x.xlsx", _xlsx([["a", "b"], [1, 2]]))})
    assert unknown.status_code == 422 and unknown.json()["detail"]["code"] == "unknown_format"


def test_last_mapping_is_remembered_and_refresh_queued(client, background_jobs):
    first, second = _account(client, "cto", "CTO 1"), _account(client, "cto", "CTO 2")
    pea = _account(client, "pea")
    preview = _preview(client, TR).json()
    assert {t["key"]: t["suggested_account_id"] for t in preview["targets"]} == {"cto": None, "pea": pea}
    assert preview["ready"] is False  # two securities accounts: the owner chooses once
    assert _confirm(client, preview["batch_id"], TR, {"cto": second, "pea": pea}).status_code == 200
    assert [key for key in background_jobs if key.startswith("refresh:")]  # prices and signals follow at once
    with client.db() as db:
        assert db.get(ImportBatch, preview["batch_id"]).mapping == {"cto": second, "pea": pea}
    again = _preview(client, TR).json()
    assert {t["key"]: t["suggested_account_id"] for t in again["targets"]} == {"cto": second, "pea": pea}
    assert again["ready"] is True
    assert first != second

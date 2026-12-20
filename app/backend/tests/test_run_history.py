"""Run history and its 24-month retention (ADR 0024)."""

from datetime import date, datetime, timezone

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select

from api.history import runs_router
from auth.dependency import require_user
from auth_helpers import as_owner
from models.auth import AppUser
from models.schema import BankConnection, BankSyncRun, Institution, JobExecution, JobRun

TODAY = date(2026, 12, 19)


def _at(year, month, day=1):
    return datetime(year, month, day, 2, 0, tzinfo=timezone.utc)


def _execution(session, started, *, status="success", with_bank=False):
    execution = JobExecution(job="daily_collection", trigger="schedule", started_at=started, finished_at=started,
                             status=status, summary={"stages": {"banks": "failed" if status != "success" else
                                                                "succeeded", "prices": "succeeded"}})
    session.add(execution)
    session.flush()
    session.add(JobRun(job="daily", stage="banks", started_at=started, finished_at=started, execution_id=execution.id,
                       status="failed" if status != "success" else "succeeded", detail={}, items_failed=1,
                       error_code="consent_expired" if status != "success" else None))
    session.add(JobRun(job="daily", stage="prices", started_at=started, finished_at=started,
                       execution_id=execution.id, status="succeeded", detail={}, items_ok=3))
    if with_bank:
        institution = session.scalars(select(Institution).order_by(Institution.id)).first()
        connection = BankConnection(institution_id=institution.id, status="expired", session_id="secret-session")
        session.add(connection)
        session.flush()
        session.add(BankSyncRun(execution_id=execution.id, bank_connection_id=connection.id, status="consent_expired",
                                http_status=401, error_code="consent_expired", consent_days_left=0,
                                started_at=started, finished_at=started))
    return execution


def test_purge_keeps_24_months_of_runs(app_db):
    from jobs.daily_collection import STAGES, purge_stage

    assert STAGES[-1] == "purge"
    with app_db.begin() as session:
        old = _execution(session, _at(2024, 12, 18), with_bank=True).id
        kept = _execution(session, _at(2024, 12, 20), with_bank=True).id
        loose = JobRun(job="daily", stage="prices", started_at=_at(2023, 1, 1), status="succeeded", detail={})
        session.add(loose)
    with app_db() as session:
        detail = purge_stage(session, None, None, TODAY)
        session.commit()
    assert detail == {"executions": 1, "job_runs": 3, "bank_sync_runs": 1, "conversations": 0}
    with app_db() as session:
        assert session.get(JobExecution, old) is None and session.get(JobExecution, kept) is not None
        assert {run.execution_id for run in session.scalars(select(JobRun))} == {kept}
        assert {sync.execution_id for sync in session.scalars(select(BankSyncRun))} == {kept}


@pytest.fixture
def client(app_db):
    app = as_owner(FastAPI())
    app.include_router(runs_router)
    test_client = TestClient(app)
    test_client.app_under_test = app
    return test_client


def test_runs_list_and_detail(client, app_db):
    with app_db.begin() as session:
        ok = _execution(session, _at(2026, 12, 18)).id
        failed = _execution(session, _at(2026, 12, 19), status="partial", with_bank=True).id

    listed = client.get("/api/runs").json()
    assert [run["id"] for run in listed] == [failed, ok]
    assert listed[0]["status"] == "partial" and listed[0]["stages"] == {"banks": "failed", "prices": "succeeded"}

    response = client.get(f"/api/runs/{failed}")
    assert response.status_code == 200
    body = response.json()
    assert [(s["stage"], s["status"], s["error_code"]) for s in body["stages"]] == [
        ("banks", "failed", "consent_expired"), ("prices", "succeeded", None)]
    assert body["bank_syncs"][0] | {"institution": None} == {
        "institution": None, "status": "consent_expired", "accounts_updated": 0, "movements_new": 0,
        "movements_duplicate": 0, "balance_date": None, "http_status": 401, "error_code": "consent_expired",
        "consent_days_left": 0}
    assert body["bank_syncs"][0]["institution"]
    assert "secret-session" not in response.text
    assert client.get("/api/runs/999").status_code == 404


def test_runs_are_for_admins(client):
    client.app_under_test.dependency_overrides[require_user] = lambda: AppUser(id=7, username="m", display_name="M",
                                                                               role="member")
    assert client.get("/api/runs").status_code == 403

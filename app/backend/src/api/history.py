"""Import journal with revert, and run history (ADR 0024).

Responses carry counts, codes, row numbers and dates: never labels,
counterparties, IBANs, bank session ids or provider response bodies.
"""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from api.settings import require_same_origin
from auth.dependency import AccountScope, account_scope, require_recent_totp, require_role
from database.init_db import get_session
from models.schema import (
    IMPORT_SOURCES,
    BankConnection,
    BankSyncRun,
    ImportBatch,
    ImportIssue,
    Institution,
    JobExecution,
    JobRun,
)
from services import import_history

imports_router = APIRouter(prefix="/api/imports", tags=["imports"])
runs_router = APIRouter(prefix="/api/runs", tags=["runs"])
require_admin = require_role("admin")

ImportSource = Literal[IMPORT_SOURCES]  # type: ignore[valid-type]
ImportStatus = Literal["previewed", "confirmed", "discarded", "failed", "reverted"]


def _iso(value) -> str | None:
    return value.isoformat() if value is not None else None


def _not_found() -> HTTPException:
    return HTTPException(status_code=404, detail={"code": "import_not_found", "row_number": None})


def _summary(batch: ImportBatch) -> dict:
    return {
        "id": batch.id, "source": batch.source, "status": batch.status, "file_name": batch.file_name,
        "file_size": batch.file_size, "period_start": _iso(batch.period_start), "period_end": _iso(batch.period_end),
        "account_ids": sorted(batch.account_ids or []), "counts": import_history.counts(batch),
        "error_code": batch.error_code, "created_at": _iso(batch.created_at), "confirmed_at": _iso(batch.confirmed_at),
        "reverted_at": _iso(batch.reverted_at), "duration_ms": batch.duration_ms,
    }


def _visible_batch(db: Session, batch_id: int, scope: AccountScope) -> ImportBatch:
    batch = db.get(ImportBatch, batch_id)
    if batch is None or not import_history.can_see(batch, scope.user.id, scope.readable):
        raise _not_found()
    return batch


@imports_router.get("")
def list_imports(source: ImportSource | None = None, status_filter: ImportStatus | None = Query(None, alias="status"),
                 limit: int = Query(100, ge=1, le=500), db: Session = Depends(get_session),
                 scope: AccountScope = Depends(account_scope)) -> list[dict]:
    query = select(ImportBatch).order_by(ImportBatch.created_at.desc(), ImportBatch.id.desc())
    if source is not None:
        query = query.where(ImportBatch.source == source)
    if status_filter is not None:
        query = query.where(ImportBatch.status == status_filter)
    batches = [batch for batch in db.scalars(query)
               if import_history.can_see(batch, scope.user.id, scope.readable)]
    return [_summary(batch) for batch in batches[:limit]]


@imports_router.get("/{batch_id}")
def import_detail(batch_id: int, db: Session = Depends(get_session),
                  scope: AccountScope = Depends(account_scope)) -> dict:
    batch = _visible_batch(db, batch_id, scope)
    issues = db.scalars(select(ImportIssue).where(ImportIssue.import_batch_id == batch.id)
                        .order_by(ImportIssue.row_number, ImportIssue.id))
    return {
        **_summary(batch),
        "issues": [{"row_number": issue.row_number, "code": issue.code, "severity": issue.severity,
                    "resolved": issue.resolved_at is not None} for issue in issues],
        "revertable": batch.status == import_history.REVERTABLE,
    }


@imports_router.post("/{batch_id}/revert", status_code=status.HTTP_204_NO_CONTENT,
                     dependencies=[Depends(require_same_origin)])
def revert_import(batch_id: int, db: Session = Depends(get_session), scope: AccountScope = Depends(account_scope),
                  _fresh=Depends(require_recent_totp)) -> Response:
    batch = _visible_batch(db, batch_id, scope)
    for account_id in batch.account_ids or []:
        scope.check_write(account_id)
    if batch.status != import_history.REVERTABLE:
        raise HTTPException(status_code=409, detail={"code": "import_not_revertable", "row_number": None})
    result = import_history.revert(db, batch, scope.user.id)
    if not result.reverted:
        db.rollback()
        raise HTTPException(status_code=409, detail={"code": "revert_blocked", "row_number": None,
                                                     "blocking": result.blocking})
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def _execution(execution: JobExecution) -> dict:
    return {
        "id": execution.id, "job": execution.job, "trigger": execution.trigger, "status": execution.status,
        "started_at": _iso(execution.started_at), "finished_at": _iso(execution.finished_at),
        "stages": (execution.summary or {}).get("stages", {}),
    }


@runs_router.get("", dependencies=[Depends(require_admin)])
def list_runs(limit: int = Query(50, ge=1, le=500), db: Session = Depends(get_session)) -> list[dict]:
    executions = db.scalars(select(JobExecution).order_by(JobExecution.started_at.desc(), JobExecution.id.desc())
                            .limit(limit))
    return [_execution(execution) for execution in executions]


@runs_router.get("/{execution_id}", dependencies=[Depends(require_admin)])
def run_detail(execution_id: int, db: Session = Depends(get_session)) -> dict:
    execution = db.get(JobExecution, execution_id)
    if execution is None:
        raise HTTPException(status_code=404, detail={"code": "run_not_found", "row_number": None})
    stages = db.scalars(select(JobRun).where(JobRun.execution_id == execution.id).order_by(JobRun.id))
    syncs = db.execute(
        select(BankSyncRun, Institution.name)
        .join(BankConnection, BankConnection.id == BankSyncRun.bank_connection_id)
        .join(Institution, Institution.id == BankConnection.institution_id)
        .where(BankSyncRun.execution_id == execution.id).order_by(BankSyncRun.id))
    return {
        **_execution(execution),
        "stages": [{"stage": run.stage, "status": run.status, "started_at": _iso(run.started_at),
                    "finished_at": _iso(run.finished_at), "items_ok": run.items_ok, "items_failed": run.items_failed,
                    "error_code": run.error_code} for run in stages],
        "bank_syncs": [{"institution": name, "status": sync.status, "accounts_updated": sync.accounts_updated,
                        "movements_new": sync.movements_new, "movements_duplicate": sync.movements_duplicate,
                        "balance_date": _iso(sync.balance_date), "http_status": sync.http_status,
                        "error_code": sync.error_code, "consent_days_left": sync.consent_days_left}
                       for sync, name in syncs],
    }

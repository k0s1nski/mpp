"""Start the collection job in the background and report its progress (ADR 0011/0016 pattern)."""

from __future__ import annotations

from threading import Lock
from time import monotonic
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from api.settings import require_same_origin
from database.init_db import get_session
from jobs.background import executor as _executor
from jobs.daily_collection import run_collection
from models.schema import JobRun
from utils.logger import get_logger

router = APIRouter(prefix="/api/collection", tags=["collection"])
logger = get_logger("collection_api")

_tasks: dict[str, dict] = {}
_lock = Lock()
_RETENTION_SECONDS = 60 * 60


class CollectionRequest(BaseModel):
    instrument_id: int | None = None


# Regenerating the AI texts recomputes today's signals first (the digest reads them), without new prices.
EXPLANATION_STAGES = ("signals", "explanations")


def _run(task_id: str, instrument_id: int | None, **options) -> None:
    with _lock:
        _tasks[task_id].update(status="running", updated_at=monotonic())
    try:
        result = run_collection(instrument_id=instrument_id, trigger="manual", **options)
        state = {"status": "succeeded" if result["success"] else "failed", "result": result,
                 "error": None if result["success"] else "Certaines étapes ont échoué. Consultez les journaux du serveur."}
    except Exception:
        logger.exception("Collection task %s failed", task_id)
        state = {"status": "failed", "result": None, "error": "L'exécution a échoué. Consultez les journaux du serveur."}
    with _lock:
        _tasks[task_id].update(state, updated_at=monotonic())


def _prune(now: float) -> None:
    for task_id in [key for key, task in _tasks.items()
                    if task["status"] in {"succeeded", "failed"} and now - task["updated_at"] > _RETENTION_SECONDS]:
        del _tasks[task_id]


def _start(instrument_id: int | None, **options) -> dict:
    task_id = uuid4().hex
    with _lock:
        _prune(monotonic())
        _tasks[task_id] = {"status": "queued", "result": None, "error": None, "updated_at": monotonic()}
    _executor.submit(_run, task_id, instrument_id, **options)
    return {"task_id": task_id}


@router.post("/run", status_code=status.HTTP_202_ACCEPTED, dependencies=[Depends(require_same_origin)])
def start_collection(payload: CollectionRequest | None = None) -> dict:
    return _start(payload.instrument_id if payload else None)


@router.post("/banks", status_code=status.HTTP_202_ACCEPTED, dependencies=[Depends(require_same_origin)])
def start_bank_sync() -> dict:
    """Fetch the linked banks' balances and movements now (Comptes › Synchroniser)."""
    return _start(None, stages=("banks",), job="bank_sync")


@router.post("/explanations", status_code=status.HTTP_202_ACCEPTED, dependencies=[Depends(require_same_origin)])
def regenerate_explanations(payload: CollectionRequest | None = None) -> dict:
    """Rewrite the AI texts now, even when their inputs have not changed.

    With `instrument_id`, only that holding's explanation; otherwise every holding and the weekly digest.
    Poll `/api/collection/run/{task_id}` for the result. A text that fails the checks keeps the previous one.
    """
    return _start(payload.instrument_id if payload else None, stages=EXPLANATION_STAGES, force_explanations=True)


@router.get("/run/{task_id}")
def collection_status(task_id: str) -> dict:
    with _lock:
        task = _tasks.get(task_id)
        if task is None:
            raise HTTPException(status_code=404, detail="Le suivi de cette tâche est perdu (le serveur a peut-être redémarré). Relancez-la.")
        return {key: task[key] for key in ("status", "result", "error")}


@router.get("/runs")
def latest_runs(limit: int = Query(20, ge=1, le=200), db: Session = Depends(get_session)) -> list[dict]:
    runs = db.scalars(select(JobRun).order_by(JobRun.started_at.desc(), JobRun.id.desc()).limit(limit))
    return [{"id": run.id, "job": run.job, "stage": run.stage, "status": run.status,
             "started_at": run.started_at, "finished_at": run.finished_at, "detail": run.detail} for run in runs]

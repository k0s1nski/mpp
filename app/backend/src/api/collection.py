"""HTTP API for starting and observing manual collection runs."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from threading import Lock
from time import monotonic
from uuid import uuid4

from fastapi import APIRouter, Body, Depends, HTTPException, status
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from database.init_db import get_session
from jobs.daily_collection import run_collection
from models.stocks import PurchaseLot, Stock
from utils.logger import get_logger

router = APIRouter(prefix="/api/collection", tags=["collection"])

_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="manual-collection")
_tasks: dict[str, dict] = {}
_tasks_lock = Lock()
_TASK_RETENTION_SECONDS = 60 * 60
_MAX_RETAINED_TASKS = 100
logger = get_logger("collection_api")


class CollectionRunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    stock_id: int | None = Field(default=None, gt=0, strict=True)


def _run_task(task_id: str, stock_id: int | None) -> None:
    with _tasks_lock:
        _tasks[task_id]["status"] = "running"

    try:
        result = jsonable_encoder(run_collection(stock_id))
        succeeded = bool(result.get("success"))
        with _tasks_lock:
            _tasks[task_id].update(
                status="succeeded" if succeeded else "failed",
                result=result if succeeded else None,
                error=None
                if succeeded
                else f"Collection failed. Check server logs for task {task_id}.",
                updated_at=monotonic(),
            )
        if not succeeded:
            logger.error("Manual collection task failed task_id=%s", task_id)
    except Exception:
        logger.exception("Manual collection task raised an exception task_id=%s", task_id)
        with _tasks_lock:
            _tasks[task_id].update(
                status="failed",
                result=None,
                error=f"Collection failed. Check server logs for task {task_id}.",
                updated_at=monotonic(),
            )


def _prune_tasks(now: float) -> None:
    completed = [
        (task_id, task)
        for task_id, task in _tasks.items()
        if task["status"] in {"succeeded", "failed"}
    ]
    for task_id, task in completed:
        if now - task["updated_at"] > _TASK_RETENTION_SECONDS:
            _tasks.pop(task_id, None)

    completed = sorted(
        (
            (task_id, task)
            for task_id, task in _tasks.items()
            if task["status"] in {"succeeded", "failed"}
        ),
        key=lambda item: item[1]["updated_at"],
    )
    for task_id, _task in completed[:-_MAX_RETAINED_TASKS]:
        _tasks.pop(task_id, None)


@router.post("/run", status_code=status.HTTP_202_ACCEPTED)
def start_collection(
    payload: CollectionRunRequest | None = Body(default=None),
    db: Session = Depends(get_session),
):
    stock_id = payload.stock_id if payload is not None else None
    if stock_id is not None:
        exists = db.query(Stock.id).filter(Stock.id == stock_id).one_or_none()
        if exists is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Stock id {stock_id} not found",
            )
        eligible = (
            db.query(Stock.id)
            .join(PurchaseLot, PurchaseLot.stock_id == Stock.id)
            .filter(
                Stock.id == stock_id,
                Stock.is_active.is_(True),
            )
            .first()
        )
        if eligible is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Select an active holding with purchase history to collect.",
            )

    task_id = str(uuid4())
    with _tasks_lock:
        _prune_tasks(monotonic())
        if any(task["status"] in {"queued", "running"} for task in _tasks.values()):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="A collection task is already queued or running.",
            )
        _tasks[task_id] = {
            "task_id": task_id,
            "status": "queued",
            "result": None,
            "error": None,
            "updated_at": monotonic(),
        }
    try:
        _executor.submit(_run_task, task_id, stock_id)
    except Exception:
        with _tasks_lock:
            _tasks.pop(task_id, None)
        raise
    return {"task_id": task_id, "status": "queued"}


@router.get("/run/{task_id}")
def get_collection_task(task_id: str):
    with _tasks_lock:
        _prune_tasks(monotonic())
        task = _tasks.get(task_id)
        if task is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Collection task not found",
            )
        return {
            "task_id": task["task_id"],
            "status": task["status"],
            "result": task["result"],
            "error": task["error"],
        }

"""Start and observe the manual stock update workflow in the background.

The workflow synchronizes news and fetches a price per stock, which can take
minutes because of provider rate limits, so it never runs inside the request.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from threading import Lock
from time import monotonic
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, status

from api.settings import require_same_origin

from services.price_sync import update_stocks_workflow
from utils.logger import get_logger

router = APIRouter(tags=["agent"])

_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="agent-run")
_tasks: dict[str, dict] = {}
_tasks_lock = Lock()
_TASK_RETENTION_SECONDS = 60 * 60
_MAX_RETAINED_TASKS = 100
_FINISHED = {"succeeded", "failed"}
logger = get_logger("agent_runs")


def _run_task(task_id: str) -> None:
    with _tasks_lock:
        _tasks[task_id].update(status="running", updated_at=monotonic())
    try:
        succeeded = bool(update_stocks_workflow())
        error = None if succeeded else f"Agent workflow failed. Check server logs for task {task_id}."
        if not succeeded:
            logger.error("Agent workflow reported failure task_id=%s", task_id)
    except Exception:
        logger.exception("Agent workflow raised an exception task_id=%s", task_id)
        succeeded = False
        error = f"Agent workflow failed. Check server logs for task {task_id}."
    with _tasks_lock:
        _tasks[task_id].update(
            status="succeeded" if succeeded else "failed",
            error=error,
            updated_at=monotonic(),
        )


def _prune_tasks(now: float) -> None:
    finished = sorted(
        ((task_id, task) for task_id, task in _tasks.items() if task["status"] in _FINISHED),
        key=lambda item: item[1]["updated_at"],
    )
    for index, (task_id, task) in enumerate(finished):
        expired = now - task["updated_at"] > _TASK_RETENTION_SECONDS
        over_limit = index < len(finished) - _MAX_RETAINED_TASKS
        if expired or over_limit:
            _tasks.pop(task_id, None)


def _public(task: dict) -> dict:
    return {"task_id": task["task_id"], "status": task["status"], "error": task["error"]}


# Same-origin guard: a body-less POST is a CORS "simple request", so without it
# any page open in the operator's browser could start (quota-consuming) runs.
@router.post(
    "/api/run-agent",
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[Depends(require_same_origin)],
)
def start_agent_run():
    """Queue the stock update workflow; poll GET /api/run-agent/{task_id}."""
    task_id = str(uuid4())
    with _tasks_lock:
        _prune_tasks(monotonic())
        if any(task["status"] not in _FINISHED for task in _tasks.values()):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An agent run is already queued or running.",
            )
        _tasks[task_id] = {
            "task_id": task_id,
            "status": "queued",
            "error": None,
            "updated_at": monotonic(),
        }
    try:
        _executor.submit(_run_task, task_id)
    except Exception:
        with _tasks_lock:
            _tasks.pop(task_id, None)
        raise
    return {"task_id": task_id, "status": "queued"}


# Legacy unprefixed path kept for existing callers.
router.add_api_route(
    "/run-agent",
    start_agent_run,
    methods=["POST"],
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[Depends(require_same_origin)],
    deprecated=True,
)


@router.get("/api/run-agent/{task_id}")
def get_agent_run(task_id: str):
    with _tasks_lock:
        _prune_tasks(monotonic())
        task = _tasks.get(task_id)
        if task is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent run not found")
        return _public(task)

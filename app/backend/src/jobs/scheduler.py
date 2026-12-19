"""Built-in scheduler of the API process (ADR 0025).

Nobody has to start the collector: the API runs the daily collection after the
Paris close and syncs the banks a few times a day. Each check reads the run
history, so a slot missed while the server was off is caught up at the next
start, and a run made elsewhere (the Compose collector, a Kubernetes CronJob,
the "Actualiser" button) counts for its slot.

Settings (environment): ``SCHEDULER_ENABLED`` (default true),
``COLLECTION_TIME`` (default 18:45), ``BANK_SYNC_TIMES`` (default 07:00,13:00;
PSD2 allows four unattended bank reads a day), ``SCHEDULER_TIMEZONE`` (default
Europe/Paris).
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime, time, timedelta, timezone
from threading import Event, Thread
from zoneinfo import ZoneInfo

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from jobs import background
from models.schema import JobExecution
from utils.logger import get_logger

logger = get_logger("scheduler")

DAILY_JOB = "daily_collection"
BANK_JOB = "bank_sync"
CHECK_SECONDS = 60
# A run still marked running after this long died with its process.
STALE_RUN = timedelta(hours=6)


def _parse_time(text: str) -> time:
    hours, minutes = text.strip().split(":")
    return time(int(hours), int(minutes))


@dataclass(frozen=True)
class Plan:
    collection: time
    banks: tuple[time, ...]
    zone: ZoneInfo

    @classmethod
    def from_environment(cls) -> "Plan":
        banks = tuple(_parse_time(item) for item in os.getenv("BANK_SYNC_TIMES", "07:00,13:00").split(",") if item.strip())
        return cls(collection=_parse_time(os.getenv("COLLECTION_TIME", "18:45")), banks=banks,
                   zone=ZoneInfo(os.getenv("SCHEDULER_TIMEZONE", "Europe/Paris")))


def enabled() -> bool:
    return os.getenv("SCHEDULER_ENABLED", "true").strip().lower() not in {"0", "false", "no", "off"}


def _aware(moment: datetime | None) -> datetime | None:
    if moment is not None and moment.tzinfo is None:
        return moment.replace(tzinfo=timezone.utc)
    return moment


def latest_slot(now: datetime, times: tuple[time, ...], zone: ZoneInfo) -> datetime | None:
    """The most recent planned moment at or before ``now`` (today's or yesterday's)."""
    local = now.astimezone(zone)
    candidates = [datetime.combine(local.date() - timedelta(days=back), moment, tzinfo=zone)
                  for back in (0, 1) for moment in times]
    passed = [slot for slot in candidates if slot <= local]
    return max(passed).astimezone(timezone.utc) if passed else None


def _started_since(session: Session, jobs: tuple[str, ...], since: datetime) -> bool:
    latest = session.scalar(select(JobExecution.started_at).where(JobExecution.job.in_(jobs))
                            .order_by(JobExecution.started_at.desc()).limit(1))
    return latest is not None and _aware(latest) >= since


def due_jobs(session: Session, now: datetime, plan: Plan) -> list[str]:
    """Which planned runs have not happened since their latest slot (also after downtime)."""
    due: list[str] = []
    daily = latest_slot(now, (plan.collection,), plan.zone)
    if daily is not None and not _started_since(session, (DAILY_JOB,), daily):
        due.append(DAILY_JOB)
    banks = latest_slot(now, plan.banks + (plan.collection,), plan.zone) if plan.banks else None
    if DAILY_JOB not in due and banks is not None and not _started_since(session, (DAILY_JOB, BANK_JOB), banks):
        due.append(BANK_JOB)  # the daily collection starts with the banks stage anyway
    return due


def close_stale_runs(session: Session, now: datetime) -> int:
    """Mark as failed the runs a stopped process left "running"; they would hide a due slot forever."""
    result = session.execute(update(JobExecution).where(
        JobExecution.status == "running", JobExecution.started_at < now - STALE_RUN,
    ).values(status="failed", finished_at=now))
    session.commit()
    return result.rowcount or 0


def _run(job: str) -> None:
    from jobs.daily_collection import run_collection
    from services.notifications import after_collection

    if job == DAILY_JOB:
        outcome = run_collection(trigger="schedule")
    else:
        outcome = run_collection(stages=("banks",), trigger="schedule", job=BANK_JOB)
    after_collection(outcome.get("execution_id"))


def tick(now: datetime | None = None, plan: Plan | None = None) -> list[str]:
    """Queue what is due; returns the job names queued."""
    from database.init_db import SessionLocal

    now = now or datetime.now(timezone.utc)
    plan = plan or Plan.from_environment()
    with SessionLocal() as session:
        due = due_jobs(session, now, plan)
    return [job for job in due if background.submit(f"schedule:{job}", lambda job=job: _run(job))]


class Scheduler:
    def __init__(self, plan: Plan | None = None, interval: float = CHECK_SECONDS):
        self.plan = plan or Plan.from_environment()
        self.interval = interval
        self._stop = Event()
        self._thread: Thread | None = None

    def start(self) -> None:
        from database.init_db import SessionLocal

        with SessionLocal() as session:
            closed = close_stale_runs(session, datetime.now(timezone.utc))
        if closed:
            logger.info("Marked %s interrupted runs as failed", closed)
        self._thread = Thread(target=self._loop, name="scheduler", daemon=True)
        self._thread.start()
        logger.info("Scheduler started: collection at %s, banks at %s (%s)", self.plan.collection,
                    ", ".join(str(item) for item in self.plan.banks), self.plan.zone.key)

    def _loop(self) -> None:
        while not self._stop.is_set():  # the first check runs at once: catch-up after downtime
            try:
                queued = tick(plan=self.plan)
                if queued:
                    logger.info("Scheduled runs queued: %s", ", ".join(queued))
            except Exception:
                logger.exception("Scheduler check failed")
            self._stop.wait(self.interval)

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=5)


__all__ = ["Plan", "Scheduler", "close_stale_runs", "due_jobs", "enabled", "latest_slot", "tick"]

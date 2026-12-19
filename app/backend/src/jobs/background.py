"""One queue for every background run of the API process (ADR 0025).

The manual "Actualiser" button, the automatic refresh after an import, a new
transaction or a bank consent, and the built-in scheduler all go through the
same single worker, so two collections never run at the same time in the API.
A job with the same key that is waiting or running is not queued twice.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from threading import Lock
from typing import Callable, Iterable

from utils.logger import get_logger

logger = get_logger("background")

executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="collection")
_waiting: set[str] = set()
_lock = Lock()

# Light refresh after a change of holdings: new closes, the benchmark and today's signals.
REFRESH_STAGES = ("prices", "benchmark", "signals")


def _submit(key: str, function: Callable[[], object]) -> bool:
    """Queue ``function`` unless a job with the same key is waiting or running; True when queued."""
    with _lock:
        if key in _waiting:
            return False
        _waiting.add(key)

    def run() -> None:
        try:
            function()
        except Exception:  # a background failure is logged and recorded in its job_run rows
            logger.exception("Background job %s failed", key)
        finally:
            with _lock:
                _waiting.discard(key)

    executor.submit(run)
    return True


def submit(key: str, function: Callable[[], object]) -> bool:
    return _submit(key, function)


def _has_prices(instrument_id: int) -> bool:
    from sqlalchemy import func, select

    from database.init_db import SessionLocal
    from models.schema import Instrument, PriceDaily

    with SessionLocal() as session:
        instrument = session.get(Instrument, instrument_id)
        if instrument is None:
            return True
        target = instrument.tracks_instrument_id if instrument.kind == "fund" else instrument.id
        if target is None:  # a fund that follows no share has nothing to collect
            return True
        return session.scalar(select(func.count()).where(PriceDaily.instrument_id == target)) > 0


def _refresh(instrument_ids: tuple[int, ...], user_id: int | None) -> None:
    from jobs.daily_collection import run_collection

    fresh = [item for item in instrument_ids if not _has_prices(item)]
    for instrument_id in fresh:  # never collected: full history, news and explanation
        run_collection(instrument_id=instrument_id, trigger="api", user_id=user_id)
    known = tuple(item for item in instrument_ids if item not in fresh)
    if known:
        run_collection(instrument_ids=known, stages=REFRESH_STAGES, trigger="api", user_id=user_id)


def refresh_instruments(instrument_ids: Iterable[int | None], user_id: int | None = None) -> bool:
    """Bring prices and signals up to date after holdings changed (import, transaction, rule)."""
    ids = tuple(sorted({item for item in instrument_ids if item is not None}))
    if not ids:
        return False
    return submit("refresh:" + ",".join(map(str, ids)), lambda: _refresh(ids, user_id))


def recompute_signals(user_id: int | None = None) -> bool:
    from jobs.daily_collection import run_collection

    return submit("signals", lambda: run_collection(instrument_ids=(), stages=("signals",), trigger="api",
                                                    user_id=user_id, job="signals"))


def sync_banks(user_id: int | None = None) -> bool:
    """Fetch balances and movements now (right after a bank consent) instead of at the next run."""
    from jobs.daily_collection import run_collection

    return submit("banks", lambda: run_collection(stages=("banks",), trigger="api", user_id=user_id, job="bank_sync"))


__all__ = ["executor", "recompute_signals", "refresh_instruments", "submit", "sync_banks"]

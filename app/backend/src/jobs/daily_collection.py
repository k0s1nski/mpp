"""Daily collection job: each stage records a JobRun; one failing stage never stops the next."""

from __future__ import annotations

import os
import sys
from datetime import date, datetime, timedelta, timezone
from typing import Callable

from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import Session

from database.init_db import SessionLocal, init_database
from models.schema import (
    BankSyncRun,
    CorporateEvent,
    FundamentalSnapshot,
    Instrument,
    JobExecution,
    JobRun,
    PriceDaily,
    Transaction,
)
from services.market_data import MarketDataProvider, ProviderError, get_market_data_provider
from utils.logger import get_logger

logger = get_logger("daily_collection")

STAGES = ("banks", "prices", "benchmark", "news", "signals", "explanations", "purge")
# Stages about the whole household, skipped when a run targets one instrument.
GLOBAL_STAGES = {"banks", "purge"}
RUN_HISTORY_MONTHS = 24  # ADR 0024: job_execution, job_run and bank_sync_run
BENCHMARK_SYMBOL = "^FCHI"
BENCHMARK_NAME = "CAC 40"
HISTORY_BEFORE_FIRST_TRANSACTION = timedelta(days=365)
HISTORY_WITHOUT_TRANSACTIONS = timedelta(days=400)
BACKFILL_TOLERANCE = timedelta(days=7)  # weekends and holidays at the start of the window

StageHandler = Callable[[Session, MarketDataProvider, "int | None", date], dict]


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _first_transaction_date(session: Session, instrument: Instrument) -> date | None:
    if instrument.kind == "index":  # the benchmark must cover the whole portfolio's history
        return session.scalar(select(func.min(Transaction.date)))
    # A share's history must also cover purchases of funds that track it.
    tracked_by = select(Instrument.id).where(Instrument.tracks_instrument_id == instrument.id)
    return session.scalar(
        select(func.min(Transaction.date)).where(
            (Transaction.instrument_id == instrument.id) | Transaction.instrument_id.in_(tracked_by)
        )
    )


def _history_start(session: Session, instrument: Instrument, today: date) -> date:
    earliest, last = session.execute(select(func.min(PriceDaily.date), func.max(PriceDaily.date))
                                     .where(PriceDaily.instrument_id == instrument.id)).one()
    first = _first_transaction_date(session, instrument)
    needed = first - HISTORY_BEFORE_FIRST_TRANSACTION if first else today - HISTORY_WITHOUT_TRANSACTIONS
    if last is None:
        return needed
    # A purchase dated before the stored history (entered after the first collection) needs a backfill.
    if first is not None and earliest > needed + BACKFILL_TOLERANCE:
        return needed
    # Re-request the last stored day: a bar fetched during market hours is replaced by the real close.
    return last


def _save_prices(session: Session, instrument: Instrument, bars) -> int:
    """Insert new bars and overwrite existing ones (a stored intraday bar becomes the real close)."""
    start = min((bar.date for bar in bars), default=None)
    existing = {row.date: row for row in session.scalars(select(PriceDaily).where(
        PriceDaily.instrument_id == instrument.id, PriceDaily.date >= start))} if start else {}
    saved = 0
    for bar in bars:
        row = existing.get(bar.date)
        if row is None:
            row = PriceDaily(instrument_id=instrument.id, date=bar.date)
            session.add(row)
            existing[bar.date] = row
            saved += 1
        row.open, row.high, row.low, row.close = bar.open, bar.high, bar.low, bar.close
        row.adjusted_close, row.volume = bar.adjusted_close, bar.volume
    return saved


def _save_fundamentals(session: Session, instrument: Instrument, provider: MarketDataProvider, today: date) -> None:
    data = provider.fundamentals(instrument.symbol)
    snapshot = session.scalar(select(FundamentalSnapshot).filter_by(instrument_id=instrument.id, date=today))
    if snapshot is None:
        snapshot = FundamentalSnapshot(instrument_id=instrument.id, date=today)
        session.add(snapshot)
    snapshot.pe, snapshot.dividend_yield = data.pe, data.dividend_yield
    snapshot.high_52w, snapshot.low_52w, snapshot.market_cap = data.high_52w, data.low_52w, data.market_cap
    if instrument.name == instrument.symbol and data.name:  # auto-created (e.g. a fund's tracked share)
        instrument.name = data.name
    instrument.sector = instrument.sector or data.sector
    instrument.industry = instrument.industry or data.industry
    instrument.isin = instrument.isin or data.isin


def _save_events(session: Session, instrument: Instrument, provider: MarketDataProvider) -> None:
    for event in provider.events(instrument.symbol):
        row = session.scalar(select(CorporateEvent).filter_by(
            instrument_id=instrument.id, kind=event.kind, date=event.date))
        if row is None:
            session.add(CorporateEvent(instrument_id=instrument.id, kind=event.kind, date=event.date,
                                       amount=event.amount))
        elif event.amount is not None:
            row.amount = event.amount


def collect_instrument(session: Session, provider: MarketDataProvider, instrument: Instrument,
                       today: date | None = None) -> dict:
    """Prices (incremental), today's fundamentals snapshot and events for one instrument."""
    today = today or date.today()
    result: dict = {"prices_saved": 0, "warnings": [], "error": None}
    has_history = session.scalar(select(func.count()).where(PriceDaily.instrument_id == instrument.id)) > 0
    start = _history_start(session, instrument, today)
    if start <= today:
        try:
            bars = provider.history(instrument.symbol, start)
        except ProviderError as error:
            bars, result["error"] = [], str(error)
        if not bars and not has_history and result["error"] is None:
            result["error"] = f"Yahoo returned no history for {instrument.symbol}."
        # An empty incremental answer (weekend, holiday, before the open) just means nothing new.
        result["prices_saved"] = _save_prices(session, instrument, bars)
    if instrument.kind == "share":  # independent of the price history call
        for label, step in (("fundamentals", lambda: _save_fundamentals(session, instrument, provider, today)),
                            ("events", lambda: _save_events(session, instrument, provider))):
            try:
                step()
            except ProviderError as error:
                result["warnings"].append(f"{label}: {error}")
    return result


def _price_target(session: Session, instrument_id: int) -> Instrument | None:
    instrument = session.get(Instrument, instrument_id)
    if instrument is None or instrument.kind == "index":
        return None
    if instrument.kind == "fund":
        return session.get(Instrument, instrument.tracks_instrument_id) if instrument.tracks_instrument_id else None
    return instrument


def _price_targets(session: Session, instrument_id: "int | tuple[int, ...] | None") -> list[Instrument]:
    if instrument_id is None:
        return list(session.scalars(select(Instrument).where(Instrument.kind == "share").order_by(Instrument.symbol)))
    ids = instrument_id if isinstance(instrument_id, tuple) else (instrument_id,)
    targets: dict[int, Instrument] = {}
    for item in ids:
        target = _price_target(session, item)
        if target is not None:
            targets.setdefault(target.id, target)
    return sorted(targets.values(), key=lambda instrument: instrument.symbol)


def _collect_many(session: Session, provider: MarketDataProvider, instruments: list[Instrument],
                  today: date) -> dict:
    detail: dict = {"prices_saved": 0, "errors": {}, "warnings": {}}
    for instrument in instruments:
        try:
            with session.begin_nested():
                result = collect_instrument(session, provider, instrument, today)
        except ProviderError as error:
            detail["errors"][instrument.symbol] = str(error)
            continue
        if result["error"]:
            detail["errors"][instrument.symbol] = result["error"]
        detail["prices_saved"] += result["prices_saved"]
        if result["warnings"]:
            detail["warnings"][instrument.symbol] = result["warnings"]
    return detail


def _prices_stage(session, provider, instrument_id, today):
    return _collect_many(session, provider, _price_targets(session, instrument_id), today)


def _benchmark_stage(session, provider, _instrument_id, today):
    index = session.scalar(select(Instrument).filter_by(symbol=BENCHMARK_SYMBOL))
    if index is None:
        index = Instrument(symbol=BENCHMARK_SYMBOL, name=BENCHMARK_NAME, kind="index")
        session.add(index)
        session.flush()
    return _collect_many(session, provider, [index], today)


def _news_stage(session, provider, instrument_id, today):
    from services.news import collect_news

    return collect_news(session, provider, instrument_id, today)


def _signals_stage(session, _provider, _instrument_id, today):
    from services.signals import compute_signals

    return {"signals": compute_signals(session, today)}


def _explanations_stage(session, _provider, _instrument_id, today):
    from services.explanations import explanations_stage

    # A daily or new-instrument run explains every holding; only a forced regeneration is scoped.
    return explanations_stage(session, today)


def _forced_explanations_stage(session, _provider, instrument_id, today):
    from services.explanations import explanations_stage

    return explanations_stage(session, today, instrument_id=instrument_id, force=True)


def _banks_stage(session, provider, instrument_id, today, execution_id=None):
    from services.banking.sync import banks_stage

    return banks_stage(session, provider, instrument_id, today, execution_id=execution_id)


def _months_before(day: date, months: int) -> date:
    month = day.month - 1 - months
    year, month = day.year + month // 12, month % 12 + 1
    return date(year, month, min(day.day, 28 if month == 2 else 30 if month in (4, 6, 9, 11) else 31))


def purge_stage(session, _provider, _instrument_id, today):
    """Drop run history older than 24 months (ADR 0024); returns how many rows went.

    Also ends old pairings and phone tokens, and forgets refused attempts after a year (ADR 0031).
    """
    from auth import devices
    from services import intrusion

    cutoff = datetime.combine(_months_before(today, RUN_HISTORY_MONTHS), datetime.min.time(), tzinfo=timezone.utc)
    old = select(JobExecution.id).where(JobExecution.started_at < cutoff)
    syncs = session.execute(delete(BankSyncRun).where(or_(
        BankSyncRun.execution_id.in_(old), BankSyncRun.started_at < cutoff))).rowcount
    runs = session.execute(delete(JobRun).where(or_(JobRun.execution_id.in_(old), JobRun.started_at < cutoff))).rowcount
    executions = session.execute(delete(JobExecution).where(JobExecution.started_at < cutoff)).rowcount
    conversations = purge_conversations(session, today)
    now = datetime.now(timezone.utc)
    devices.purge(session, now)
    intrusion.purge(session, now)
    return {"executions": executions, "job_runs": runs, "bank_sync_runs": syncs, "conversations": conversations}


def purge_conversations(session, today) -> int:
    """Drop assistant conversations idle for more than ASSISTANT_RETENTION_DAYS (ADR 0028)."""
    from models.schema import AssistantAction, AssistantConversation, AssistantMessage
    from services.assistant.store import retention_days

    cutoff = datetime.combine(today - timedelta(days=retention_days()), datetime.min.time(), tzinfo=timezone.utc)
    old = select(AssistantConversation.id).where(AssistantConversation.updated_at < cutoff)
    session.execute(delete(AssistantAction).where(AssistantAction.conversation_id.in_(old)))
    session.execute(delete(AssistantMessage).where(AssistantMessage.conversation_id.in_(old)))
    return session.execute(delete(AssistantConversation).where(AssistantConversation.updated_at < cutoff)).rowcount


# Stages that accept several instruments at once (a refresh after an import or a new transaction).
MULTI_INSTRUMENT_STAGES = ("prices", "benchmark", "signals")

STAGE_HANDLERS: dict[str, StageHandler] = {
    "banks": _banks_stage,
    "prices": _prices_stage,
    "benchmark": _benchmark_stage,
    "news": _news_stage,
    "signals": _signals_stage,
    "explanations": _explanations_stage,
    "purge": purge_stage,
}


def _execution_status(statuses: list[str]) -> str:
    if not statuses or all(status == "succeeded" for status in statuses):
        return "success"
    return "failed" if all(status == "failed" for status in statuses) else "partial"


def run_collection(instrument_id: int | None = None, *, provider: MarketDataProvider | None = None,
                   stages: tuple[str, ...] = STAGES, today: date | None = None,
                   force_explanations: bool = False, trigger: str = "schedule", user_id: int | None = None,
                   instrument_ids: tuple[int, ...] | None = None, job: str | None = None) -> dict:
    """Run the stages in order. `force_explanations` rewrites the AI texts even when their inputs are unchanged.

    One ``job_execution`` groups the stage runs (ADR 0024); its summary holds statuses and counts only.
    ``instrument_ids`` refreshes several instruments in one execution (only ``MULTI_INSTRUMENT_STAGES``).
    """
    if instrument_ids is not None:
        if set(stages) - set(MULTI_INSTRUMENT_STAGES):
            raise ValueError("Only prices, benchmark and signals refresh several instruments at once.")
        instrument_id = tuple(instrument_ids)
    provider = provider or get_market_data_provider()
    today = today or date.today()
    outcome: dict = {"success": True, "stages": {}}
    with SessionLocal() as session:
        job = job or ("daily_collection" if instrument_id is None else "instrument_collection")
        execution = JobExecution(job=job,
                                 trigger=trigger, user_id=user_id, started_at=_now(), status="running", summary={})
        session.add(execution)
        session.commit()
        execution_id = execution.id
    for stage in stages:
        if stage in GLOBAL_STAGES and instrument_id is not None:
            continue
        handler = _forced_explanations_stage if stage == "explanations" and force_explanations else STAGE_HANDLERS.get(stage)
        if handler is None:
            continue
        with SessionLocal() as session:
            run = JobRun(job="daily", stage=stage, started_at=_now(), status="running", detail={},
                         execution_id=execution_id)
            session.add(run)
            session.commit()
            try:
                if stage == "banks":
                    detail = handler(session, provider, instrument_id, today, execution_id=execution_id)
                else:
                    detail = handler(session, provider, instrument_id, today)
                failed = bool(detail.get("errors"))
                session.commit()
            except Exception as error:  # a failed stage is recorded; later stages still run
                session.rollback()
                logger.exception("Collection stage %s failed", stage)
                detail, failed = {"error": f"{type(error).__name__}: {error}"}, True
                run.error_code = type(error).__name__[:48]
            stage_status = "failed" if failed else "succeeded"
            errors = detail.get("errors")
            run.items_failed = len(errors) if isinstance(errors, dict) else None
            run.status, run.detail, run.finished_at = stage_status, detail, _now()
            session.commit()
        outcome["stages"][stage] = {"status": stage_status, "detail": detail}
        outcome["success"] = outcome["success"] and not failed
    with SessionLocal() as session:
        execution = session.get(JobExecution, execution_id)
        statuses = {stage: result["status"] for stage, result in outcome["stages"].items()}
        execution.status = _execution_status(list(statuses.values()))
        execution.summary = {"stages": statuses}
        execution.finished_at = _now()
        session.commit()
    outcome["execution_id"] = execution_id
    return outcome


def main() -> int:
    os.environ.setdefault("TRADING_PROCESS_ROLE", "collector")
    init_database()
    result = run_collection()
    logger.info("Daily collection finished: %s", {k: v["status"] for k, v in result["stages"].items()})
    return 0 if result["success"] else 1


if __name__ == "__main__":
    sys.exit(main())

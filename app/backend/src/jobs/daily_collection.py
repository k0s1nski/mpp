"""Daily market-data and news collection entry point."""

from __future__ import annotations

import os
from datetime import date, datetime, timezone

from sqlalchemy import func
from sqlalchemy.exc import SQLAlchemyError

from services.news_sync import run_daily_news_sync
from database.init_db import SchemaNotCurrentError, SessionLocal, init_database
from models.stocks import NewsSyncRun, PurchaseLot, Stock, StockDailyPrice, StockValue
from services.daily_stock_summary import generate_daily_stock_summaries, summarize_stock
from services.market_data import get_market_data_provider
from services.mcp_remote import MCPToolRequestError
from utils.logger import get_logger

logger = get_logger("daily_collection")


def _save_price_history(
    stock_id: int,
    currency: str,
    start_date: date,
    history: dict[str, dict],
) -> int:
    session = SessionLocal()
    saved_count = 0
    # Also keep the latest close before the first purchase, so a purchase made today
    # (or on a weekend) has a current price before the next market close.
    earlier_days = [day for day in history if date.fromisoformat(day) < start_date]
    baseline_day = max(earlier_days) if earlier_days else None
    try:
        for date_string, values in history.items():
            price = StockDailyPrice.model_validate(values)
            price_date = date.fromisoformat(date_string)
            if price.date != price_date:
                raise ValueError(f"Price date mismatch for {date_string}")
            if price_date < start_date and date_string != baseline_day:
                continue

            record = session.query(StockValue).filter_by(
                stock_id=stock_id,
                date=price_date,
                provider="mcp",
            ).first()
            if record is None:
                record = StockValue(
                    stock_id=stock_id,
                    date=price_date,
                    provider="mcp",
                )
                session.add(record)
            record.open = price.open
            record.high = price.high
            record.low = price.low
            record.close = price.close
            record.volume = price.volume
            record.currency = currency or "USD"
            record.ingested_at = datetime.now(timezone.utc)
            saved_count += 1

        session.commit()
        return saved_count
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def collect_historical_stock_prices(stock_id: int | None = None) -> dict[str, int | bool]:
    """Fetch and upsert prices for active holdings, optionally limiting to one stock."""
    session = SessionLocal()
    try:
        query = (
            session.query(
                Stock.id,
                Stock.ticker,
                Stock.currency,
                func.min(PurchaseLot.purchase_date),
            )
            .join(PurchaseLot, PurchaseLot.stock_id == Stock.id)
            .filter(Stock.is_active.is_(True))
        )
        if stock_id is not None:
            query = query.filter(Stock.id == stock_id)
        stocks = [
            (selected_stock_id, ticker, currency, first_purchase_date)
            for selected_stock_id, ticker, currency, first_purchase_date in (
                query.group_by(Stock.id, Stock.ticker, Stock.currency).all()
            )
        ]
    finally:
        session.close()

    if stock_id is not None and not stocks:
        raise ValueError(
            f"Stock id {stock_id} has no active purchase history to collect"
        )

    service = get_market_data_provider()
    rows_saved = 0
    errors = 0
    alternate_notices: list[str] = []
    for stock_id, ticker, currency, first_purchase_date in stocks:
        normalized_ticker = (ticker or "").strip().upper()
        if not normalized_ticker:
            logger.warning("Skipping active stock id=%s without a ticker", stock_id)
            errors += 1
            continue
        try:
            history = service.get_historical_stock_data(normalized_ticker)
            if history is None:
                errors += 1
                logger.error("No historical prices returned for ticker=%s", normalized_ticker)
                continue
            rows_saved += _save_price_history(
                stock_id,
                currency or "USD",
                first_purchase_date,
                history,
            )
        except Exception as error:
            errors += 1
            if isinstance(error, MCPToolRequestError):
                detail = str(error)[:450]
                alternate_notices.append(detail)
                logger.error("Historical price collection failed: %s", detail)
            else:
                logger.error(
                    "Historical price collection failed for ticker=%s (%s)",
                    normalized_ticker,
                    type(error).__name__,
                )

    result = {
        "stocks_processed": len(stocks),
        "rows_saved": rows_saved,
        "errors": errors,
        "success": errors == 0,
    }
    if alternate_notices:
        result["alternate_notices"] = list(dict.fromkeys(alternate_notices))
    return result


def run_collection(stock_id: int | None = None) -> dict:
    """Run the existing daily pipeline, scoped to one stock when requested."""
    if os.getenv("TRADING_PROCESS_ROLE") == "collector":
        init_database()
    sync_date = datetime.now(timezone.utc).date()
    price_result = (
        collect_historical_stock_prices()
        if stock_id is None
        else collect_historical_stock_prices(stock_id)
    )
    news_succeeded = run_daily_news_sync(sync_date)
    if not price_result["success"] or not news_succeeded:
        alternate_notices: list[str] = []
        if not news_succeeded:
            session = SessionLocal()
            try:
                try:
                    sync_run = session.query(NewsSyncRun).filter_by(sync_date=sync_date).one_or_none()
                    if sync_run and sync_run.error_summary:
                        alternate_notices = [
                            item.removeprefix("MCP_ROLE_FAILURE:")
                            for item in sync_run.error_summary.split("; ")
                            if item.startswith("MCP_ROLE_FAILURE:")
                        ]
                except SQLAlchemyError:
                    logger.warning("Unable to read news failure details for collection task")
            finally:
                session.close()
        error = (
            f"Price collection failed for {price_result['errors']} "
            f"of {price_result['stocks_processed']} stock(s)"
            if not price_result["success"]
            else "Daily news collection failed"
        )
        if price_result.get("alternate_notices"):
            error += "; " + " | ".join(price_result["alternate_notices"])
        if alternate_notices:
            error += "; " + " | ".join(alternate_notices)
        logger.error("Skipping summaries because daily market-data collection was incomplete: %s", error)
        return {
            "success": False,
            "prices": price_result,
            "news_sync": news_succeeded,
            "summaries": None,
            "error": error,
        }

    if stock_id is None:
        summary_result = generate_daily_stock_summaries(sync_date)
    else:
        try:
            summarize_stock(stock_id, sync_date)
            summary_result = {
                "stocks_processed": 1,
                "generated": 1,
                "errors": 0,
                "success": True,
            }
        except Exception as error:
            logger.error(
                "Daily summary failed for stock_id=%s (%s)",
                stock_id,
                type(error).__name__,
            )
            summary_result = {
                "stocks_processed": 1,
                "generated": 0,
                "errors": 1,
                "success": False,
                "error": f"Summary generation failed: {error}",
            }

    succeeded = bool(summary_result["success"])
    logger.info(
        "Daily collection finished: price_rows=%s price_errors=%s news_success=%s summaries=%s summary_errors=%s",
        price_result["rows_saved"],
        price_result["errors"],
        news_succeeded,
        summary_result["generated"],
        summary_result["errors"],
    )
    result = {
        "success": succeeded,
        "prices": price_result,
        "news_sync": news_succeeded,
        "summaries": summary_result,
    }
    if not succeeded:
        result["error"] = summary_result.get(
            "error",
            f"Summary generation failed for {summary_result['errors']} stock(s)",
        )
    return result


def run_daily_collection() -> bool:
    """Initialize persistence and run the daily prices and news collectors."""
    return bool(run_collection()["success"])


def main() -> int:
    # This executable is the independent environment-configured scheduled
    # collector; dashboard settings do not hot-apply to its process.
    os.environ["TRADING_PROCESS_ROLE"] = "collector"
    try:
        return 0 if run_daily_collection() else 1
    except SchemaNotCurrentError as error:
        # Safe to log in full: it names only revision IDs (ADR 0015).
        logger.error("Daily collection job failed: %s", error)
        return 1
    except Exception as error:
        logger.error("Daily collection job failed (%s)", type(error).__name__)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
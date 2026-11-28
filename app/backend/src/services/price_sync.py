"""Manual stock update workflow: news sync plus a current price per stock."""

from datetime import date

from database.init_db import SessionLocal
from models.stocks import (
    Stock,
    StockValue,
    StockDailyPrice,
)
from utils.logger import get_logger
from services.market_data import get_market_data_provider
from services.news_sync import run_daily_news_sync

logger = get_logger("price_sync")


def _save_stock_value_history(stock_id: int, value: StockDailyPrice | dict, record_date: date) -> dict:
    """Save a stock value entry to history."""
    session = SessionLocal()
    try:
        if isinstance(value, dict):
            open_price = float(value["open"])
            high_price = float(value["high"])
            low_price = float(value["low"])
            close_price = float(value["close"])
            volume_value = int(value["volume"])
        else:
            open_price = value.open
            high_price = value.high
            low_price = value.low
            close_price = value.close
            volume_value = value.volume
        # Avoid duplicate inserts for the same stock/date
        existing = session.query(StockValue).filter_by(stock_id=stock_id, date=record_date).first()
        if existing:
            logger.debug(f"StockValue already exists for stock_id={stock_id} date={record_date}, skipping insert")
            return {
                "stock_value_id": existing.id,
                "stock_id": stock_id,
                "date": record_date.isoformat(),
                "open": existing.open,
                "high": existing.high,
                "low": existing.low,
                "close": existing.close,
                "volume": existing.volume,
                "skipped": True,
            }

        stock_value = StockValue(
            stock_id=stock_id,
            date=record_date,
            open=open_price,
            high=high_price,
            low=low_price,
            close=close_price,
            volume=volume_value,
        )
        session.add(stock_value)
        session.commit()
        session.refresh(stock_value)
        return {
            "stock_value_id": stock_value.id,
            "stock_id": stock_id,
            "date": record_date.isoformat(),
            "open": open_price,
            "high": high_price,
            "low": low_price,
            "close": close_price,
            "volume": volume_value,
        }
    except Exception as e:
        session.rollback()
        logger.error(f"Error saving stock value history for stock_id={stock_id}: {str(e)}", exc_info=True)
        return {"error": str(e)}
    finally:
        session.close()


def update_stocks_workflow():
    """Synchronize daily stock/industry news and update stock prices."""
    session = SessionLocal()
    stock_service = get_market_data_provider()
    try:
        stocks = session.query(Stock).all()
        stock_list = [{
            "id": stock.id,
            "name": stock.name,
            "ticker": stock.ticker,
            "country": stock.country,
        } for stock in stocks]
        if not stock_list:
            logger.warning("No stocks found in database")
            return False
    except Exception:
        logger.exception("Error fetching stocks for update workflow")
        return False
    finally:
        session.close()

    news_sync_succeeded = run_daily_news_sync()
    for stock in stock_list:
        symbol = (stock.get("ticker") or "").strip()
        if not symbol:
            logger.warning("No ticker configured for %s; skipping stock price fetch", stock["name"])
            continue
        try:
            stock_price = stock_service.get_stock_price(symbol)
            if stock_price is not None:
                price_result = _save_stock_value_history(stock["id"], stock_price, date.today())
                logger.info("Saved stock value history for %s: %s", stock["name"], price_result)
            else:
                logger.warning("No stock price returned for %s (%s)", stock["name"], symbol)
        except Exception:
            logger.exception("Error fetching or saving stock price for %s (%s)", stock["name"], symbol)

    logger.info("Stock update workflow completed; news sync success=%s", news_sync_succeeded)
    return news_sync_succeeded

from datetime import date

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import jobs.daily_collection as collection
from models.stocks import Base, PurchaseLot, Stock, StockValue


def test_collect_historical_stock_prices_upserts_provider_dates(monkeypatch):
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    testing_session = sessionmaker(bind=engine, expire_on_commit=False)
    monkeypatch.setattr(collection, "SessionLocal", testing_session)

    with testing_session() as session:
        stock = Stock(
            name="Test Company",
            ticker="TEST",
            exchange="NASDAQ",
            currency="USD",
            is_active=True,
        )
        watch_only_stock = Stock(
            name="Watch-only Company",
            ticker="WATCH",
            exchange="NYSE",
            currency="USD",
            is_active=True,
        )
        session.add_all([stock, watch_only_stock])
        session.commit()
        session.add(
            PurchaseLot(
                stock_id=stock.id,
                purchase_date=date(2026, 10, 2),
                purchase_price=10,
                quantity=1,
            )
        )
        session.commit()
        stock_id = stock.id

    price = {
        "date": date(2026, 10, 2),
        "open": 10.0,
        "high": 12.0,
        "low": 9.5,
        "close": 11.0,
        "volume": 1000,
    }

    class FakeStockValueService:
        def get_historical_stock_data(self, symbol):
            assert symbol == "TEST"
            return {
                "2026-09-30": {**price, "date": date(2026, 9, 30), "close": 9.0},
                "2026-10-01": {
                    **price,
                    "date": date(2026, 10, 1),
                },
                "2026-10-02": price,
            }

    monkeypatch.setattr(collection, "get_market_data_provider", FakeStockValueService)

    first_result = collection.collect_historical_stock_prices()
    price["close"] = 11.5
    second_result = collection.collect_historical_stock_prices()

    with testing_session() as session:
        rows = session.query(StockValue).filter_by(stock_id=stock_id).order_by(StockValue.date).all()

    # Prices from the first purchase on, plus the latest close before it (1 Oct) as the
    # starting price; older history (30 Sep) is not stored.
    assert first_result == {
        "stocks_processed": 1,
        "rows_saved": 2,
        "errors": 0,
        "success": True,
    }
    assert second_result["success"] is True
    assert [row.date for row in rows] == [date(2026, 10, 1), date(2026, 10, 2)]
    assert rows[1].provider == "mcp"
    assert rows[1].close == 11.5
    assert rows[1].ingested_at is not None

    engine.dispose()


def test_collect_historical_stock_prices_can_be_limited_to_one_stock(monkeypatch):
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    testing_session = sessionmaker(bind=engine, expire_on_commit=False)
    monkeypatch.setattr(collection, "SessionLocal", testing_session)

    with testing_session() as session:
        stocks = [
            Stock(name=ticker, ticker=ticker, exchange="NYSE", currency="USD", is_active=True)
            for ticker in ("ONE", "TWO")
        ]
        session.add_all(stocks)
        session.commit()
        stock_ids = {stock.ticker: stock.id for stock in stocks}
        session.add_all(
            [
                PurchaseLot(
                    stock_id=stock.id,
                    purchase_date=date(2026, 10, 2),
                    purchase_price=10,
                    quantity=1,
                )
                for stock in stocks
            ]
        )
        session.commit()

    requested_tickers = []

    class FakeStockValueService:
        def get_historical_stock_data(self, symbol):
            requested_tickers.append(symbol)
            return {
                "2026-10-02": {
                    "date": date(2026, 10, 2),
                    "open": 10.0,
                    "high": 12.0,
                    "low": 9.5,
                    "close": 11.0,
                    "volume": 1000,
                }
            }

    monkeypatch.setattr(collection, "get_market_data_provider", FakeStockValueService)

    result = collection.collect_historical_stock_prices(stock_ids["TWO"])

    with testing_session() as session:
        saved = session.query(StockValue).all()

    assert result == {
        "stocks_processed": 1,
        "rows_saved": 1,
        "errors": 0,
        "success": True,
    }
    assert requested_tickers == ["TWO"]
    assert len(saved) == 1
    assert saved[0].stock_id == stock_ids["TWO"]
    engine.dispose()


def test_collect_historical_stock_prices_reports_stock_without_purchase_history(monkeypatch):
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    testing_session = sessionmaker(bind=engine, expire_on_commit=False)
    monkeypatch.setattr(collection, "SessionLocal", testing_session)
    with testing_session() as session:
        stock = Stock(name="Watch-only", ticker="WATCH", exchange="NYSE", currency="USD")
        session.add(stock)
        session.commit()
        stock_id = stock.id

    with pytest.raises(ValueError, match="no active purchase history"):
        collection.collect_historical_stock_prices(stock_id)
    engine.dispose()


def test_daily_collection_generates_summaries_only_after_successful_ingestion(monkeypatch):
    calls = []
    monkeypatch.setattr(collection, "init_database", lambda: None)
    monkeypatch.setattr(
        collection,
        "collect_historical_stock_prices",
        lambda: {"stocks_processed": 1, "rows_saved": 14, "errors": 0, "success": True},
    )
    monkeypatch.setattr(collection, "run_daily_news_sync", lambda _date: True)
    monkeypatch.setattr(
        collection,
        "generate_daily_stock_summaries",
        lambda sync_date: calls.append(sync_date) or {"generated": 1, "errors": 0, "success": True},
    )

    assert collection.run_daily_collection() is True
    assert len(calls) == 1

    monkeypatch.setattr(collection, "run_daily_news_sync", lambda _date: False)
    assert collection.run_daily_collection() is False
    assert len(calls) == 1


def test_scoped_collection_runs_only_the_selected_summary(monkeypatch):
    calls = []
    monkeypatch.setattr(collection, "init_database", lambda: None)
    monkeypatch.setattr(
        collection,
        "collect_historical_stock_prices",
        lambda stock_id: calls.append(("prices", stock_id))
        or {"stocks_processed": 1, "rows_saved": 3, "errors": 0, "success": True},
    )
    monkeypatch.setattr(
        collection,
        "run_daily_news_sync",
        lambda _date: calls.append(("news", None)) or True,
    )
    monkeypatch.setattr(
        collection,
        "summarize_stock",
        lambda stock_id, _date: calls.append(("summary", stock_id)),
    )
    monkeypatch.setattr(
        collection,
        "generate_daily_stock_summaries",
        lambda _date: (_ for _ in ()).throw(AssertionError("must use scoped summary")),
    )

    result = collection.run_collection(stock_id=42)

    assert result["success"] is True
    assert calls == [("prices", 42), ("news", None), ("summary", 42)]


@pytest.mark.parametrize(("process_role", "expected_initializations"), [(None, 0), ("collector", 1)])
def test_collection_initializes_database_only_for_standalone_collector(
    monkeypatch, process_role, expected_initializations
):
    initialization_calls = []
    monkeypatch.setattr(collection, "init_database", lambda: initialization_calls.append(True))
    monkeypatch.setattr(
        collection,
        "collect_historical_stock_prices",
        lambda: {"stocks_processed": 1, "rows_saved": 1, "errors": 0, "success": True},
    )
    monkeypatch.setattr(collection, "run_daily_news_sync", lambda _date: True)
    monkeypatch.setattr(
        collection,
        "generate_daily_stock_summaries",
        lambda _date: {"generated": 1, "errors": 0, "success": True},
    )
    if process_role is None:
        monkeypatch.delenv("TRADING_PROCESS_ROLE", raising=False)
    else:
        monkeypatch.setenv("TRADING_PROCESS_ROLE", process_role)

    assert collection.run_collection()["success"] is True
    assert len(initialization_calls) == expected_initializations


def test_daily_collection_still_runs_news_when_price_collection_fails(monkeypatch):
    calls = []
    monkeypatch.setattr(collection, "init_database", lambda: None)
    monkeypatch.setattr(
        collection,
        "collect_historical_stock_prices",
        lambda: {"stocks_processed": 1, "rows_saved": 0, "errors": 1, "success": False},
    )
    monkeypatch.setattr(
        collection, "run_daily_news_sync", lambda _date: calls.append("news") or True
    )
    monkeypatch.setattr(
        collection,
        "generate_daily_stock_summaries",
        lambda _date: (_ for _ in ()).throw(AssertionError("summaries must be skipped")),
    )

    assert collection.run_daily_collection() is False
    assert calls == ["news"]

def test_collector_logs_actionable_message_when_schema_is_behind(monkeypatch):
    import jobs.daily_collection as daily_collection
    from database.init_db import SchemaNotCurrentError

    def behind():
        raise SchemaNotCurrentError("schema behind (current=None, expected=x). Start the backend API first.")

    messages = []
    # main() sets TRADING_PROCESS_ROLE; let monkeypatch restore it afterwards.
    monkeypatch.setenv("TRADING_PROCESS_ROLE", "test")
    monkeypatch.setattr(daily_collection, "run_daily_collection", behind)
    monkeypatch.setattr(daily_collection.logger, "error", lambda message, *args: messages.append(message % args))

    assert daily_collection.main() == 1
    assert any("Start the backend API" in message for message in messages)

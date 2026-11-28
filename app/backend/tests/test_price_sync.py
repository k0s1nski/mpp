from datetime import date
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import services.price_sync as price_sync
from models.stocks import Base, Stock, StockDailyPrice, StockValue


def test_update_stocks_workflow_fetches_price_with_ticker(monkeypatch):
    stock = SimpleNamespace(id=1, name="Test Company", ticker="TEST", country=None)

    class WorkflowSession:
        def query(self, _model):
            return SimpleNamespace(all=lambda: [stock])

        def close(self):
            return None

    requested_symbols = []
    monkeypatch.setattr(price_sync, "SessionLocal", WorkflowSession)
    monkeypatch.setattr(price_sync, "run_daily_news_sync", lambda: True)
    monkeypatch.setattr(price_sync, "_save_stock_value_history", lambda *_args: {})

    class FakeMarketDataProvider:
        def get_stock_price(self, symbol):
            requested_symbols.append(symbol)
            return None

    monkeypatch.setattr(price_sync, "get_market_data_provider", FakeMarketDataProvider)

    assert price_sync.update_stocks_workflow() is True
    assert requested_symbols == ["TEST"]


@pytest.fixture
def db_factory(monkeypatch):
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    monkeypatch.setattr(price_sync, "SessionLocal", factory)
    yield factory
    engine.dispose()


def _price(close=10.0):
    return StockDailyPrice(date=date(2026, 11, 27), open=9.0, high=11.0, low=8.5, close=close, volume=100)


def test_save_stock_value_history_inserts_once_per_stock_and_date(db_factory):
    with db_factory() as session:
        stock = Stock(name="Alpha", ticker="AAA", exchange="NYSE")
        session.add(stock)
        session.commit()
        stock_id = stock.id

    first = price_sync._save_stock_value_history(stock_id, _price(10.0), date(2026, 11, 27))
    second = price_sync._save_stock_value_history(stock_id, {"open": 1, "high": 1, "low": 1, "close": 99, "volume": 1}, date(2026, 11, 27))

    assert "error" not in first and first["close"] == 10.0
    assert second["skipped"] is True and second["close"] == 10.0
    with db_factory() as session:
        assert session.query(StockValue).filter_by(stock_id=stock_id).count() == 1


def test_workflow_reports_failure_when_there_are_no_stocks(db_factory, monkeypatch):
    monkeypatch.setattr(price_sync, "run_daily_news_sync", lambda: pytest.fail("no sync without stocks"))
    monkeypatch.setattr(price_sync, "get_market_data_provider", lambda: object())

    assert price_sync.update_stocks_workflow() is False


def test_workflow_skips_missing_tickers_and_survives_provider_errors(db_factory, monkeypatch):
    with db_factory() as session:
        session.add_all([
            Stock(name="No Ticker", ticker="", exchange="UNKNOWN"),
            Stock(name="Broken", ticker="BRK", exchange="NYSE"),
            Stock(name="Good", ticker="GOOD", exchange="NYSE"),
        ])
        session.commit()

    requested = []

    class Provider:
        def get_stock_price(self, symbol):
            requested.append(symbol)
            if symbol == "BRK":
                raise RuntimeError("provider down")
            return _price()

    monkeypatch.setattr(price_sync, "get_market_data_provider", Provider)
    monkeypatch.setattr(price_sync, "run_daily_news_sync", lambda: True)

    assert price_sync.update_stocks_workflow() is True
    assert requested == ["BRK", "GOOD"]
    with db_factory() as session:
        assert session.query(StockValue).count() == 1

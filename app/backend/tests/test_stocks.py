import pytest
from datetime import date
from sqlalchemy import create_engine
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.schema import CreateTable
from sqlalchemy.orm import sessionmaker

from api.crud import (
    create_stock,
    get_stock,
    create_stock_value,
    get_stock_values,
    create_analysis_run,
    create_stock_resume,
    get_stock_resumes_list,
)
from models.stocks import Base, Stock
from utils.stockService import StockValueService


@pytest.fixture
def test_db():
    engine = create_engine('sqlite:///:memory:')
    Base.metadata.create_all(engine)
    TestingSessionLocal = sessionmaker(bind=engine)
    db = TestingSessionLocal()
    yield db
    db.close()
    engine.dispose()


def test_create_stock(test_db):
    stock = create_stock(
        db=test_db,
        name="AAPL",
        description="Apple Inc.",
        volume=1000.5,
        advice="Buy"
    )
    
    assert stock.id is not None
    assert stock.name == "AAPL"
    assert stock.description == "Apple Inc."
    assert stock.volume == 1000.5
    assert stock.advice == "Buy"
    assert stock.created_at is not None


def test_create_stock_minimal(test_db):
    stock = create_stock(
        db=test_db,
        name="GOOGL"
    )
    
    assert stock.id is not None
    assert stock.name == "GOOGL"
    assert stock.description is None
    assert stock.volume is None
    assert stock.advice is None
    assert stock.industries == []


def test_create_stock_normalizes_and_deduplicates_industries(test_db):
    stock = create_stock(
        db=test_db,
        name="AAPL",
        industries=[" technology ", "Technology", "Healthcare"],
    )

    assert stock.industries == ["Technology", "Healthcare"]


@pytest.mark.parametrize(
    "industries",
    [
        ["Technology", "Healthcare", "Energy", "Utilities"],
        ["Not a MarketAux industry"],
    ],
)
def test_create_stock_rejects_invalid_industries(test_db, industries):
    with pytest.raises(ValueError):
        create_stock(db=test_db, name="AAPL", industries=industries)


def test_get_stock(test_db):
    stock = create_stock(
        db=test_db,
        name="MSFT",
        description="Microsoft Corp.",
        volume=500.0,
        advice="Hold"
    )
    
    retrieved = get_stock(test_db, stock.id)
    
    assert retrieved.id == stock.id
    assert retrieved.name == "MSFT"
    assert retrieved.description == "Microsoft Corp."
    assert retrieved.volume == 500.0
    assert retrieved.advice == "Hold"


def test_create_stock_value(test_db):
    stock = create_stock(db=test_db, name="TSLA")
    
    stock_value = create_stock_value(
        db=test_db,
        stock_id=stock.id,
        date="2026-05-27",
        open=150.0,
        high=155.0,
        low=149.0,
        close=152.5,
        volume=1000000
    )
    
    assert stock_value.id is not None
    assert stock_value.stock_id == stock.id
    assert stock_value.date == date(2026, 5, 27)
    assert stock_value.open == 150.0
    assert stock_value.high == 155.0
    assert stock_value.low == 149.0
    assert stock_value.close == 152.5
    assert stock_value.volume == 1000000


def test_get_stock_values(test_db):
    stock = create_stock(db=test_db, name="META")
    
    # Create multiple stock values
    create_stock_value(
        db=test_db,
        stock_id=stock.id,
        date="2026-05-25",
        open=140.0,
        high=145.0,
        low=139.0,
        close=143.0,
        volume=2000000
    )
    
    create_stock_value(
        db=test_db,
        stock_id=stock.id,
        date="2026-05-26",
        open=143.0,
        high=148.0,
        low=142.0,
        close=147.0,
        volume=2500000
    )
    
    values = get_stock_values(test_db, stock.id)
    
    assert len(values) == 2
    assert values[0].open == 140.0
    assert values[1].close == 147.0


def test_stock_identity_requires_unique_ticker_exchange_currency(test_db):
    create_stock(
        db=test_db,
        name="Apple Inc.",
        ticker="AAPL",
        exchange="NASDAQ",
        currency="USD",
        company_name="Apple Inc."
    )

    with pytest.raises(Exception):
        create_stock(
            db=test_db,
            name="Apple Inc.",
            ticker="AAPL",
            exchange="NASDAQ",
            currency="USD",
            company_name="Apple Inc."
        )

    other = create_stock(
        db=test_db,
        name="Apple Inc. NYSE",
        ticker="AAPL",
        exchange="NYSE",
        currency="USD",
        company_name="Apple Inc."
    )

    assert other.exchange == "NYSE"


def test_stock_country_constraint_compiles_for_sqlite_and_postgresql():
    sqlite_ddl = str(CreateTable(Stock.__table__).compile(dialect=sqlite.dialect()))
    postgresql_ddl = str(CreateTable(Stock.__table__).compile(dialect=postgresql.dialect()))

    assert "GLOB" in sqlite_ddl
    assert "GLOB" not in postgresql_ddl
    assert "~ '^[A-Z]{2}$'" in postgresql_ddl


def test_create_stock_value_supports_provider_and_adjusted_close(test_db):
    stock = create_stock(db=test_db, name="MSFT", ticker="MSFT", exchange="NASDAQ", currency="USD")

    stock_value = create_stock_value(
        db=test_db,
        stock_id=stock.id,
        date="2026-05-27",
        open=150.0,
        high=155.0,
        low=149.0,
        close=152.5,
        adjusted_close=151.75,
        volume=1000000,
        currency="USD",
        provider="alpha_vantage",
    )

    assert stock_value.id is not None
    assert stock_value.provider == "alpha_vantage"
    assert stock_value.adjusted_close == 151.75
    assert stock_value.currency == "USD"


def test_analysis_result_tracks_snapshot_and_signal(test_db):
    stock = create_stock(db=test_db, name="NVDA", ticker="NVDA", exchange="NASDAQ", currency="USD")

    analysis_run = create_analysis_run(
        db=test_db,
        stock_id=stock.id,
        analysis_as_of="2026-05-27",
        window_start="2026-05-01",
        window_end="2026-05-27",
        signal="BUY",
        confidence=0.67,
        uncertainty=0.22,
        status="completed",
        input_snapshot_hash="abc123",
        report_version="v1",
        explanation="Momentum remains positive with limited data quality issues.",
        risk_factors="Potential volatility risk",
        missing_data_warnings="No major gaps",
    )

    assert analysis_run.id is not None
    assert analysis_run.stock_id == stock.id
    assert analysis_run.signal == "BUY"
    assert analysis_run.confidence == 0.67
    assert analysis_run.analysis_as_of == date(2026, 5, 27)
    assert analysis_run.input_snapshot_hash == "abc123"


def test_search_symbols_returns_market_matches(monkeypatch):
    service = StockValueService(api_key="demo")

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "bestMatches": [
                    {
                        "1. symbol": "AAPL",
                        "2. name": "Apple Inc.",
                        "3. type": "Equity",
                        "4. region": "United States",
                        "8. currency": "USD",
                        "10. exchange": "NASDAQ"
                    }
                ]
            }

    monkeypatch.setattr("utils.stockService.requests.get", lambda *args, **kwargs: FakeResponse())

    results = service.search_symbols("apple")

    assert results[0]["symbol"] == "AAPL"
    assert results[0]["name"] == "Apple Inc."
    assert results[0]["exchange"] == "NASDAQ"
    assert results[0]["currency"] == "USD"


def test_create_stock_resume(test_db):
    stock = create_stock(db=test_db, name="NVDA")
    
    resume = create_stock_resume(
        db=test_db,
        stock_id=stock.id,
        resume="NVDA showed strong gains today due to AI sector momentum.",
        date="2026-05-27"
    )
    
    assert resume.id is not None
    assert resume.stock_id == stock.id
    assert resume.resume == "NVDA showed strong gains today due to AI sector momentum."
    assert resume.date == date(2026, 5, 27)


def test_get_stock_resumes(test_db):
    stock = create_stock(db=test_db, name="AMD")
    
    create_stock_resume(
        db=test_db,
        stock_id=stock.id,
        resume="First day summary",
        date="2026-05-25"
    )
    
    create_stock_resume(
        db=test_db,
        stock_id=stock.id,
        resume="Second day summary",
        date="2026-05-26"
    )
    
    resumes = get_stock_resumes_list(test_db, stock.id)
    
    assert len(resumes) == 2
    assert resumes[0].resume == "First day summary"
    assert resumes[1].resume == "Second day summary"


def test_failed_update_rolls_back_partial_changes():
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from api.crud import create_stock, get_stock, update_stock
    from database.init_db import Base

    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    stock = create_stock(db, name="Alpha", ticker="AAA", exchange="NYSE")

    with pytest.raises(ValueError):
        update_stock(db, stock.id, name="Renamed", country="not-a-country")

    assert get_stock(db, stock.id).name == "Alpha"
    db.close()
    engine.dispose()

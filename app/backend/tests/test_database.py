import pytest
from datetime import date
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import sessionmaker

import services.news_sync as news_sync
from api.crud import create_stock
import database.init_db as database
from models.stocks import Base, StockNews


@pytest.fixture
def test_db():
    engine = create_engine('sqlite:///:memory:')
    Base.metadata.create_all(engine)
    TestingSessionLocal = sessionmaker(bind=engine)
    db = TestingSessionLocal()
    yield db
    db.close()
    engine.dispose()


def test_save_news_batch_to_db_skips_duplicate_stock_date(test_db, monkeypatch):
    """Ensure duplicate news for the same stock/date is skipped without integrity errors."""
    TestingSessionLocal = sessionmaker(bind=test_db.bind)
    monkeypatch.setattr(news_sync, 'SessionLocal', lambda: TestingSessionLocal())

    stock = create_stock(db=test_db, name="AAPL", description="Apple Inc.")
    articles = [
        {"title": "Duplicate headline", "description": "Desc1", "source": {"name": "CNBC"}},
        {"title": "Duplicate headline", "description": "Desc2", "source": {"name": "CNBC"}},
    ]

    result = news_sync._save_news_batch_to_db(articles, [{"id": stock.id, "name": stock.name, "description": stock.description}])

    assert result["saved"] == 1
    assert result["skipped"] == 1
    assert result["errors"] == 0
    stored = test_db.query(StockNews).filter_by(stock_id=stock.id).all()
    assert len(stored) == 1
    assert stored[0].date == date.today()


def test_init_database_adds_industries_to_existing_stocks_table(monkeypatch):
    engine = create_engine("sqlite:///:memory:")
    with engine.begin() as connection:
        connection.execute(text(
            "CREATE TABLE stocks (id INTEGER PRIMARY KEY, name VARCHAR NOT NULL, "
            "ticker VARCHAR NOT NULL, exchange VARCHAR NOT NULL, currency VARCHAR NOT NULL)"
        ))
        connection.execute(text(
            "INSERT INTO stocks (id, name, ticker, exchange, currency) "
            "VALUES (1, 'Alpha', 'AAA', 'NYSE', 'USD')"
        ))
    monkeypatch.setattr(database, "engine", engine)
    monkeypatch.setattr(database, "initialize_configuration_database", lambda: None)
    monkeypatch.setattr(database, "delete_settings", lambda _keys: None)
    monkeypatch.setattr(database, "seed_settings", lambda _settings: None)
    monkeypatch.setattr(database, "load_all_settings", lambda: {})

    database.init_database()
    database.init_database()

    assert "industries" in {column["name"] for column in inspect(engine).get_columns("stocks")}
    with engine.connect() as connection:
        assert connection.execute(text("SELECT industries FROM stocks WHERE id = 1")).scalar_one() == "[]"
        assert connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == "20261128_0002"
    engine.dispose()


def test_init_database_removes_retired_settings(monkeypatch):
    engine = create_engine("sqlite:///:memory:")
    deleted = []
    monkeypatch.setattr(database, "engine", engine)
    monkeypatch.setattr(database, "initialize_configuration_database", lambda: None)
    monkeypatch.setattr(database, "delete_settings", deleted.append)
    monkeypatch.setattr(database, "seed_settings", lambda _settings: None)
    monkeypatch.setattr(database, "load_all_settings", lambda: {})

    database.init_database()

    assert deleted == [set(database.RETIRED_SETTING_KEYS)]
    assert {"AZURE_OPENAI_API_KEY", "USE_OLLAMA"} <= deleted[0]
    engine.dispose()

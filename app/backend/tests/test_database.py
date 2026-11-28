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


def _stub_settings(monkeypatch, engine, **overrides):
    monkeypatch.setattr(database, "engine", engine)
    monkeypatch.setattr(database, "initialize_configuration_database", lambda: None)
    monkeypatch.setattr(database, "delete_settings", overrides.get("delete_settings", lambda _keys: None))
    monkeypatch.setattr(database, "seed_settings", overrides.get("seed_settings", lambda _settings: None))
    monkeypatch.setattr(database, "load_all_settings", lambda: {})


def _version(engine):
    with engine.connect() as connection:
        return connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one()


def _head():
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    return ScriptDirectory.from_config(Config(str(database._find_alembic_ini()))).get_current_head()


def test_fresh_database_is_created_and_stamped_at_head(monkeypatch):
    engine = create_engine("sqlite:///:memory:")
    _stub_settings(monkeypatch, engine)

    database.init_database()

    tables = set(inspect(engine).get_table_names())
    assert {"stocks", "purchase_lots", "alembic_version"} <= tables
    assert "industries" in {column["name"] for column in inspect(engine).get_columns("stocks")}
    assert _version(engine) == _head()
    engine.dispose()


def test_stamped_but_empty_database_still_gets_tables(monkeypatch):
    """e.g. `alembic upgrade head` run by hand before the API ever started."""
    engine = create_engine("sqlite:///:memory:")
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE alembic_version (version_num VARCHAR(32) PRIMARY KEY)"))
        connection.execute(text("INSERT INTO alembic_version VALUES ('20261128_0002')"))
    _stub_settings(monkeypatch, engine)

    database.init_database()

    assert inspect(engine).has_table("stocks")
    assert _version(engine) == _head()
    engine.dispose()


def test_tracked_database_only_applies_pending_revisions(monkeypatch):
    engine = create_engine("sqlite:///:memory:")
    with engine.begin() as connection:
        connection.execute(text(
            "CREATE TABLE stocks (id INTEGER PRIMARY KEY, name VARCHAR NOT NULL, "
            "ticker VARCHAR NOT NULL, exchange VARCHAR NOT NULL, currency VARCHAR NOT NULL)"
        ))
        connection.execute(text("CREATE TABLE alembic_version (version_num VARCHAR(32) PRIMARY KEY)"))
        connection.execute(text("INSERT INTO alembic_version VALUES ('20261031_0001')"))
    _stub_settings(monkeypatch, engine)

    database.init_database()

    assert "industries" in {column["name"] for column in inspect(engine).get_columns("stocks")}
    # Tracked databases are upgraded only; create_all does not run for them.
    assert not inspect(engine).has_table("news_articles")
    assert _version(engine) == _head()
    engine.dispose()


def test_schema_is_prepared_once_per_process(monkeypatch):
    engine = create_engine("sqlite:///:memory:")
    _stub_settings(monkeypatch, engine)
    calls = []
    monkeypatch.setattr(database, "run_migrations", calls.append)

    database.init_database()
    database.init_database()

    assert calls == [engine]
    engine.dispose()


def test_collector_does_not_migrate_or_touch_settings(monkeypatch):
    engine = create_engine("sqlite:///:memory:")
    _stub_settings(
        monkeypatch,
        engine,
        delete_settings=lambda _keys: pytest.fail("collector must not purge settings"),
        seed_settings=lambda _settings: pytest.fail("collector must not seed settings"),
    )
    monkeypatch.setenv("TRADING_PROCESS_ROLE", "collector")

    with pytest.raises(database.SchemaNotCurrentError, match="Start the backend API"):
        database.init_database()
    assert not inspect(engine).has_table("stocks")

    monkeypatch.delenv("TRADING_PROCESS_ROLE")
    _stub_settings(monkeypatch, engine)
    database.init_database()  # API migrates
    database._SCHEMA_READY_URL = None
    monkeypatch.setenv("TRADING_PROCESS_ROLE", "collector")
    database.init_database()  # collector now accepts the current schema
    engine.dispose()


def test_find_alembic_ini_prefers_source_checkout_then_repository_paths(monkeypatch, tmp_path):
    import config

    assert database._find_alembic_ini().name == "alembic.ini"

    real_path = database.Path
    monkeypatch.setattr(config, "REPOSITORY_ROOT", tmp_path)

    class MissingSourcePath(type(real_path())):
        def resolve(self):
            return real_path(tmp_path / "venv" / "lib" / "site-packages" / "database" / "init_db.py")

    monkeypatch.setattr(database, "Path", MissingSourcePath)
    with pytest.raises(RuntimeError, match="alembic.ini not found"):
        database._find_alembic_ini()

    (tmp_path / "alembic.ini").write_text("[alembic]\n", encoding="utf-8")
    assert database._find_alembic_ini() == tmp_path / "alembic.ini"

    (tmp_path / "app" / "backend").mkdir(parents=True)
    (tmp_path / "app" / "backend" / "alembic.ini").write_text("[alembic]\n", encoding="utf-8")
    assert database._find_alembic_ini() == tmp_path / "app" / "backend" / "alembic.ini"


def test_retired_settings_are_purged_from_a_real_settings_database(monkeypatch):
    from cryptography.fernet import Fernet
    from sqlalchemy.pool import StaticPool

    import database.configuration as configuration

    settings_engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    configuration.ConfigurationBase.metadata.create_all(settings_engine)
    original_bind = configuration.ConfigurationSession.kw["bind"]
    configuration.ConfigurationSession.configure(bind=settings_engine)
    monkeypatch.setattr(configuration, "configuration_database_ready", True)
    monkeypatch.setattr(configuration, "SETTINGS_ENCRYPTION_KEY", Fernet.generate_key().decode("ascii"))
    try:
        configuration.write_settings({
            "AZURE_OPENAI_API_KEY": "retired-secret",
            "USE_OLLAMA": True,
            "HTTP_MAX_ATTEMPTS": 5,
            "OPENAI_MODEL": "kept-model",
        })
        app_engine = create_engine("sqlite:///:memory:")
        monkeypatch.setattr(database, "engine", app_engine)
        monkeypatch.setattr(database, "initialize_configuration_database", lambda: None)

        database.init_database()

        stored = configuration.load_all_settings()
        assert "AZURE_OPENAI_API_KEY" not in stored
        assert "USE_OLLAMA" not in stored
        assert "HTTP_MAX_ATTEMPTS" not in stored
        assert stored["OPENAI_MODEL"] == "kept-model"
        app_engine.dispose()
    finally:
        configuration.ConfigurationSession.configure(bind=original_bind)
        settings_engine.dispose()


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

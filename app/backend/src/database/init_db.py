from pathlib import Path
from typing import Generator
import os

from sqlalchemy import inspect
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.orm import declarative_base, sessionmaker, Session

from config import DATABASE_URL
from database.configuration import _create_database_engine
from database.configuration import (
    delete_settings,
    initialize_configuration_database,
    load_all_settings,
    seed_settings,
)

Base = declarative_base()
engine = _create_database_engine(DATABASE_URL)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)
ACTIVE_DATABASE_URL = DATABASE_URL
ACTIVE_WEBSOCKET_HOST = None
ACTIVE_WEBSOCKET_PORT = None
# URL whose schema this process already prepared; init_database can run twice
# (python -m main, then the lifespan handler) without repeating migrations.
_SCHEMA_READY_URL = None
# Settings no longer defined by the application (ADR 0013); removed from the
# settings database on backend startup so stale credentials are not retained.
RETIRED_SETTING_KEYS = frozenset({
    "AZURE_OPENAI_API_KEY",
    "AZURE_OPENAI_ENDPOINT",
    "AZURE_OPENAI_DEPLOYMENT",
    "AZURE_OPENAI_API_VERSION",
    "USE_OLLAMA",
    # HTTP retry settings lost their only consumer with the direct provider clients.
    "HTTP_MAX_ATTEMPTS",
    "HTTP_BACKOFF_SECONDS",
})


def _find_alembic_ini() -> Path:
    from config import REPOSITORY_ROOT

    candidates = (
        Path(__file__).resolve().parents[2] / "alembic.ini",  # source checkout
        REPOSITORY_ROOT / "app" / "backend" / "alembic.ini",  # repository root
        REPOSITORY_ROOT / "alembic.ini",  # container: TRADING_REPOSITORY_ROOT=/app/backend
    )
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    raise RuntimeError("alembic.ini not found; cannot apply database migrations.")


def get_engine() -> Engine:
    """Return the active application engine.

    ``init_database`` may replace the engine with one for the persisted
    DATABASE_URL, so callers must not hold on to an engine imported earlier.
    """
    return engine


class SchemaNotCurrentError(RuntimeError):
    """The schema is behind the latest migration. The message holds only revision IDs."""


def _alembic_config(connection: Connection):
    from alembic.config import Config

    alembic_config = Config(str(_find_alembic_ini()))
    # Logging is configured by the application; don't let alembic.ini override it.
    alembic_config.attributes["configure_logger"] = False
    alembic_config.attributes["connection"] = connection
    return alembic_config


def _head_revision(alembic_config) -> str:
    from alembic.script import ScriptDirectory

    return ScriptDirectory.from_config(alembic_config).get_current_head()


def _current_revision(connection: Connection) -> str | None:
    from alembic.runtime.migration import MigrationContext

    return MigrationContext.configure(connection).get_current_revision()


def run_migrations(target_engine: Engine) -> None:
    """Bring the application schema to the Alembic head (API role only; ADR 0015).

    - No application tables yet: build the current schema with create_all and
      stamp it at head, so revisions never replay over freshly created tables.
    - Already tracked by Alembic: apply pending revisions only.
    - Legacy database created before Alembic tracking: create missing tables,
      then apply the (idempotent) revisions once to start tracking it.
    """
    from alembic import command

    import models.stocks  # noqa: F401  (register every model on Base.metadata)

    with target_engine.begin() as connection:
        alembic_config = _alembic_config(connection)
        inspector = inspect(connection)
        has_application_tables = inspector.has_table("stocks")
        if not has_application_tables:
            Base.metadata.create_all(connection)
            command.stamp(alembic_config, "head")
        elif _current_revision(connection) is not None:
            command.upgrade(alembic_config, "head")
        else:
            Base.metadata.create_all(connection)
            command.upgrade(alembic_config, "head")


def verify_schema_is_current(target_engine: Engine) -> None:
    """Fail clearly when a non-migrating process (the collector) sees an old schema."""
    with target_engine.connect() as connection:
        alembic_config = _alembic_config(connection)
        current = _current_revision(connection)
        head = _head_revision(alembic_config)
    if current != head:
        raise SchemaNotCurrentError(
            "The application database schema is not at the latest migration "
            f"(current={current}, expected={head}). Start the backend API, which "
            "applies migrations, before running the collector."
        )


def init_database() -> None:
    global engine, ACTIVE_DATABASE_URL, ACTIVE_WEBSOCKET_HOST, ACTIVE_WEBSOCKET_PORT, _SCHEMA_READY_URL
    from config import WEBSOCKET_HOST, WEBSOCKET_PORT

    is_collector = os.getenv("TRADING_PROCESS_ROLE") == "collector"
    initialize_configuration_database()
    if not is_collector:
        from api.settings import SETTING_DEFINITIONS
        delete_settings(set(RETIRED_SETTING_KEYS))
        seed_settings(
            {definition["key"]: definition["default"] for definition in SETTING_DEFINITIONS}
        )
    persisted_settings = load_all_settings()
    target_database_url = persisted_settings.get("DATABASE_URL", DATABASE_URL)
    ACTIVE_WEBSOCKET_HOST = persisted_settings.get("WEBSOCKET_HOST", WEBSOCKET_HOST)
    ACTIVE_WEBSOCKET_PORT = persisted_settings.get("WEBSOCKET_PORT", WEBSOCKET_PORT)
    if not isinstance(target_database_url, str) or not target_database_url.strip():
        raise RuntimeError("The configured application database URL is invalid.")
    if target_database_url != ACTIVE_DATABASE_URL:
        engine.dispose()
        engine = _create_database_engine(target_database_url)
        SessionLocal.configure(bind=engine)
        ACTIVE_DATABASE_URL = target_database_url
    if _SCHEMA_READY_URL == ACTIVE_DATABASE_URL:
        return
    # Only the API migrates; the collector must not race it (ADR 0015).
    if is_collector:
        verify_schema_is_current(engine)
    else:
        run_migrations(engine)
    _SCHEMA_READY_URL = ACTIVE_DATABASE_URL


def get_session() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

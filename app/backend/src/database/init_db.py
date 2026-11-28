from pathlib import Path
from typing import Generator
import os

from sqlalchemy.engine import Engine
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
# Settings no longer defined by the application (ADR 0013); removed from the
# settings database on backend startup so stale credentials are not retained.
RETIRED_SETTING_KEYS = frozenset({
    "AZURE_OPENAI_API_KEY",
    "AZURE_OPENAI_ENDPOINT",
    "AZURE_OPENAI_DEPLOYMENT",
    "AZURE_OPENAI_API_VERSION",
    "USE_OLLAMA",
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


def run_migrations(target_engine: Engine) -> None:
    """Apply Alembic migrations to ``target_engine``."""
    from alembic import command
    from alembic.config import Config

    alembic_config = Config(str(_find_alembic_ini()))
    # Logging is configured by the application; don't let alembic.ini override it.
    alembic_config.attributes["configure_logger"] = False
    with target_engine.begin() as connection:
        alembic_config.attributes["connection"] = connection
        command.upgrade(alembic_config, "head")


def init_database() -> None:
    global engine, ACTIVE_DATABASE_URL, ACTIVE_WEBSOCKET_HOST, ACTIVE_WEBSOCKET_PORT
    from config import WEBSOCKET_HOST, WEBSOCKET_PORT

    initialize_configuration_database()
    if os.getenv("TRADING_PROCESS_ROLE") != "collector":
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
    import models.stocks  # noqa: F401  (register every model on Base.metadata)

    # create_all builds tables missing from a fresh database; migrations then
    # evolve existing tables and record the schema version.
    Base.metadata.create_all(engine)
    run_migrations(engine)


def get_session() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

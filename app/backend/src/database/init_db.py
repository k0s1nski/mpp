from pathlib import Path
from typing import Generator
import os

from sqlalchemy.engine import Connection, Engine, make_url
from sqlalchemy.orm import declarative_base, sessionmaker, Session

from config import DATABASE_URL
from database.configuration import _create_database_engine
from database.configuration import initialize_configuration_database, seed_settings

Base = declarative_base()
engine = _create_database_engine(DATABASE_URL)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)
# URL whose schema this process already prepared; init_database can run twice
# (python -m main, then the lifespan handler) without repeating migrations.
_SCHEMA_READY_URL = None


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
    """Return the application engine (tests may replace it)."""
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

    - Not tracked by Alembic yet: build the schema with create_all and stamp head.
    - Already tracked: apply pending revisions only.
    """
    from alembic import command

    import models.schema  # noqa: F401  (register every model on Base.metadata)

    with target_engine.begin() as connection:
        alembic_config = _alembic_config(connection)
        if _current_revision(connection) is None:
            Base.metadata.create_all(connection)
            # Seed rows that revisions insert, which create_all alone would leave out.
            from services.categories import seed_categories
            from services.groups import seed_groups
            from services.institutions import seed_institutions

            seed_groups(connection)
            seed_institutions(connection)
            seed_categories(connection)
            command.stamp(alembic_config, "head")
        else:
            command.upgrade(alembic_config, "head")


def describe_database(url) -> str:
    """Which database a URL points at, for messages: never the user or the password."""
    parsed = make_url(str(url)) if not hasattr(url, "get_backend_name") else url
    if parsed.get_backend_name() == "sqlite":
        return f"SQLite {os.path.abspath(parsed.database) if parsed.database else ':memory:'}"
    port = f":{parsed.port}" if parsed.port else ""
    return f"PostgreSQL {parsed.database} on {parsed.host}{port}"


def verify_schema_is_current(target_engine: Engine, command: str = "the collector") -> None:
    """Fail clearly when a non-migrating process (the collector, setup-admin) sees an old schema."""
    with target_engine.connect() as connection:
        alembic_config = _alembic_config(connection)
        current = _current_revision(connection)
        head = _head_revision(alembic_config)
    if current != head:
        raise SchemaNotCurrentError(
            "The application database schema is not at the latest migration "
            f"(current={current}, expected={head}, database={describe_database(target_engine.url)}). "
            f"Start the backend API on this database, which applies migrations, before running {command}."
        )


def init_database() -> None:
    global _SCHEMA_READY_URL

    is_collector = os.getenv("TRADING_PROCESS_ROLE") == "collector"
    if _SCHEMA_READY_URL != DATABASE_URL:
        # Only the API migrates; the collector must not race it (ADR 0015).
        if is_collector:
            verify_schema_is_current(engine)
        else:
            run_migrations(engine)
        _SCHEMA_READY_URL = DATABASE_URL
    initialize_configuration_database()
    if not is_collector:
        from api.settings import SETTING_DEFINITIONS

        seed_settings({definition["key"]: definition["default"] for definition in SETTING_DEFINITIONS})


def get_session() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

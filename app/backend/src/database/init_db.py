from typing import Generator
import os

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import declarative_base, sessionmaker, Session

from config import DATABASE_URL, LLM_PROVIDER
from database.configuration import _create_database_engine
from database.configuration import (
    delete_settings,
    initialize_configuration_database,
    load_all_settings,
    seed_settings,
    write_settings,
)

Base = declarative_base()
engine = _create_database_engine(DATABASE_URL)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)
ACTIVE_DATABASE_URL = DATABASE_URL
ACTIVE_WEBSOCKET_HOST = None
ACTIVE_WEBSOCKET_PORT = None


def init_database() -> None:
    global engine, ACTIVE_DATABASE_URL, ACTIVE_WEBSOCKET_HOST, ACTIVE_WEBSOCKET_PORT
    from config import WEBSOCKET_HOST, WEBSOCKET_PORT

    initialize_configuration_database()
    if os.getenv("TRADING_PROCESS_ROLE") != "collector":
        from api.settings import SETTING_DEFINITIONS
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
    Base.metadata.create_all(engine)
    if inspect(engine).has_table("stocks") and "industries" not in {
        column["name"] for column in inspect(engine).get_columns("stocks")
    }:
        with engine.begin() as connection:
            connection.execute(text("ALTER TABLE stocks ADD COLUMN industries JSON NOT NULL DEFAULT '[]'"))


def get_session() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

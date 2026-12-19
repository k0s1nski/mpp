"""Application settings stored in the application database (secrets encrypted)."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import JSON, String, create_engine, select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

from config import DATABASE_URL

SECRET_SETTING_KEYS = {"OPENAI_API_KEY", "MISTRAL_API_KEY", "ENABLE_BANKING_PRIVATE_KEY", "WEB_PUSH_VAPID_PRIVATE_KEY"}


def secret_context(key: str) -> str:
    """Associated data binding a saved secret to its row (ADR 0021, ADR 0023)."""
    return f"application_settings.{key}"


def encrypt_setting(key: str, value: Any, *, set_at: datetime | None = None) -> Any:
    """Secrets are stored as ``{"token": AES-GCM token, "set_at": ISO time}`` under the data key."""
    if key not in SECRET_SETTING_KEYS:
        return value
    from security.crypto import encrypt

    when = (set_at or datetime.now(timezone.utc)).isoformat()
    return {"token": encrypt(str(value), context=secret_context(key)), "set_at": when}


def _decrypt_setting(key: str, value: Any) -> Any:
    if key not in SECRET_SETTING_KEYS:
        return value
    if not isinstance(value, dict) or "token" not in value:
        raise RuntimeError(
            "A saved credential is not in the current encrypted format. Run the API once to "
            "migrate it, or clear and re-enter it through the settings page."
        )
    from security.crypto import decrypt

    try:
        return decrypt(value["token"], context=secret_context(key))
    except Exception:
        # Never continue with a lost key or corrupted ciphertext; credentials must
        # not silently fall back to another source.
        raise RuntimeError(
            "A saved encrypted setting cannot be decrypted. Restore the data key "
            "(DATA_ENCRYPTION_KEY_FILE) or clear and re-enter the saved credential."
        ) from None


def secret_set_at(key: str) -> str | None:
    """When a saved secret was set, without decrypting it; None when absent."""
    if not configuration_database_ready:
        return None
    with ConfigurationSession() as session:
        row = session.get(StoredSetting, key)
    if row is None or not isinstance(row.value, dict):
        return None
    return row.value.get("set_at")


class ConfigurationBase(DeclarativeBase):
    pass


class StoredSetting(ConfigurationBase):
    __tablename__ = "application_settings"

    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    value: Mapped[Any] = mapped_column(JSON, nullable=False)


def _create_database_engine(url: str):
    parsed_url = make_url(url)
    if parsed_url.get_backend_name() in {"postgres", "postgresql"}:
        if parsed_url.drivername == "postgresql":
            # The project installs psycopg v3, while SQLAlchemy's bare
            # `postgresql://` alias historically selects the absent psycopg2.
            url = parsed_url.set(drivername="postgresql+psycopg").render_as_string(
                hide_password=False
            )
        return create_engine(
            url,
            echo=False,
            future=True,
            pool_timeout=5,
            connect_args={"connect_timeout": 5},
        )
    return create_engine(url, echo=False, future=True)


configuration_engine = _create_database_engine(DATABASE_URL)
ConfigurationSession = sessionmaker(
    bind=configuration_engine, autoflush=False, autocommit=False, future=True
)
configuration_database_ready = False


def initialize_configuration_database() -> None:
    global configuration_database_ready
    ConfigurationBase.metadata.create_all(configuration_engine)
    configuration_database_ready = True


def load_all_settings() -> dict[str, Any]:
    with ConfigurationSession() as session:
        rows = session.scalars(select(StoredSetting)).all()
        return {row.key: _decrypt_setting(row.key, row.value) for row in rows}


def read_setting(key: str, default: Any = None) -> Any:
    if not configuration_database_ready:
        return default
    with ConfigurationSession() as session:
        row = session.get(StoredSetting, key)
    return default if row is None else _decrypt_setting(key, row.value)


def write_settings(values: dict[str, Any]) -> None:
    with ConfigurationSession.begin() as session:
        for key, value in values.items():
            saved_value = encrypt_setting(key, value)
            row = session.get(StoredSetting, key)
            if row is None:
                session.add(StoredSetting(key=key, value=json.loads(json.dumps(saved_value))))
            else:
                row.value = json.loads(json.dumps(saved_value))


def seed_settings(values: dict[str, Any]) -> None:
    """Persist startup defaults once without replacing settings already managed by users."""
    with ConfigurationSession.begin() as session:
        for key, value in values.items():
            if session.get(StoredSetting, key) is None:
                if key in SECRET_SETTING_KEYS:
                    # Server-provided secrets are read from their file or variable, never copied.
                    continue
                saved_value = encrypt_setting(key, value)
                session.add(StoredSetting(key=key, value=json.loads(json.dumps(saved_value))))


def delete_settings(keys: set[str]) -> None:
    with ConfigurationSession.begin() as session:
        for key in keys:
            row = session.get(StoredSetting, key)
            if row is not None:
                session.delete(row)


__all__ = [
    "ConfigurationSession",
    "configuration_engine",
    "delete_settings",
    "encrypt_setting",
    "initialize_configuration_database",
    "load_all_settings",
    "read_setting",
    "secret_context",
    "secret_set_at",
    "seed_settings",
    "write_settings",
]

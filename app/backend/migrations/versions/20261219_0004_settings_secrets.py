"""Settings secrets under the data key, and audited secret changes (ADR 0023).

Saved AI keys move from Fernet (SETTINGS_ENCRYPTION_KEY) to AES-GCM tokens under
the data key, bound to ``application_settings.<KEY>``. ``auth_event`` gains a
``detail`` column (the changed setting's key name, never its value) and the
``setting_secret_changed`` kind.

Revision ID: 20261219_0004
Revises: 20261219_0003
Create Date: 2026-12-19
"""

import json
from datetime import datetime, timezone

from alembic import op
import sqlalchemy as sa

revision = "20261219_0004"
down_revision = "20261219_0003"
branch_labels = None
depends_on = None

_SECRET_KEYS = ("OPENAI_API_KEY", "MISTRAL_API_KEY")
_BASE_EVENTS = (
    "login_ok", "login_failed", "totp_failed", "token_refresh", "token_reuse", "revoke",
    "sensitive_action", "user_created", "user_disabled", "role_changed", "totp_reset",
    "access_granted", "access_revoked",
)


def _events(*extra: str) -> str:
    return "kind IN ({})".format(", ".join(repr(kind) for kind in (*_BASE_EVENTS, *extra)))


def _fernet():
    import config
    from cryptography.fernet import Fernet

    if not config.SETTINGS_ENCRYPTION_KEY:
        raise RuntimeError(
            "Saved AI keys are still encrypted with SETTINGS_ENCRYPTION_KEY: keep it set for this "
            "upgrade (or clear the keys first), then it is no longer needed."
        )
    try:
        return Fernet(config.SETTINGS_ENCRYPTION_KEY.encode("ascii"))
    except (ValueError, UnicodeEncodeError):
        raise RuntimeError("SETTINGS_ENCRYPTION_KEY is invalid.") from None


def _rewrite(convert) -> None:
    bind = op.get_bind()
    if "application_settings" not in sa.inspect(bind).get_table_names():
        return
    table = sa.table("application_settings", sa.column("key", sa.String), sa.column("value", sa.JSON))
    rows = bind.execute(sa.select(table.c.key, table.c.value).where(table.c.key.in_(_SECRET_KEYS))).all()
    for key, value in rows:
        if isinstance(value, str):
            value = json.loads(value)
        new_value = convert(key, value)
        if new_value is not value:
            bind.execute(table.update().where(table.c.key == key).values(value=new_value))


def _to_data_key(key, value):
    from security.crypto import encrypt

    if isinstance(value, dict) and "token" in value:
        return value
    if not isinstance(value, dict) or "encrypted" not in value:
        raise RuntimeError(f"Saved setting {key} is not encrypted; clear it and enter it again.")
    try:
        plain = json.loads(_fernet().decrypt(value["encrypted"].encode("ascii")).decode("utf-8"))
    except RuntimeError:
        raise
    except Exception:
        raise RuntimeError(f"Saved setting {key} cannot be decrypted with SETTINGS_ENCRYPTION_KEY.") from None
    return {
        "token": encrypt(str(plain), context=f"application_settings.{key}"),
        "set_at": datetime.now(timezone.utc).isoformat(),
    }


def _to_fernet(key, value):
    from security.crypto import decrypt

    if not isinstance(value, dict) or "token" not in value:
        return value
    plain = decrypt(value["token"], context=f"application_settings.{key}")
    raw = json.dumps(plain, separators=(",", ":")).encode("utf-8")
    return {"encrypted": _fernet().encrypt(raw).decode("ascii")}


def upgrade() -> None:
    _rewrite(_to_data_key)
    with op.batch_alter_table("auth_event") as batch:
        batch.add_column(sa.Column("detail", sa.String(64), nullable=True))
        batch.drop_constraint("ck_auth_event_kind", type_="check")
        batch.create_check_constraint("ck_auth_event_kind", _events("setting_secret_changed"))


def downgrade() -> None:
    op.execute("DELETE FROM auth_event WHERE kind = 'setting_secret_changed'")
    with op.batch_alter_table("auth_event") as batch:
        batch.drop_constraint("ck_auth_event_kind", type_="check")
        batch.create_check_constraint("ck_auth_event_kind", _events())
        batch.drop_column("detail")
    _rewrite(_to_fernet)

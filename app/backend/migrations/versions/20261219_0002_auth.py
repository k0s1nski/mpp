"""Authentication tables; encrypt transaction notes (ADR 0021).

Revision ID: 20261219_0002
Revises: 20261129_0001
Create Date: 2026-12-19
"""

from alembic import op
import sqlalchemy as sa

from security.crypto import DecryptionError, decrypt, encrypt

revision = "20261219_0002"
down_revision = "20261129_0001"
branch_labels = None
depends_on = None

_NOTE_CONTEXT = "transaction.note"
_ROLES = "role IN ('admin', 'member', 'viewer')"
_THEMES = "theme IN ('system', 'light', 'dark')"
_EVENTS = "kind IN ({})".format(", ".join(repr(kind) for kind in (
    "login_ok", "login_failed", "totp_failed", "token_refresh", "token_reuse", "revoke",
    "sensitive_action", "user_created", "user_disabled", "role_changed", "totp_reset",
    "access_granted", "access_revoked",
)))


def _ts(name: str, nullable: bool = True) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable)


def _is_token(value: str) -> bool:
    try:
        decrypt(value, context=_NOTE_CONTEXT)
    except DecryptionError:
        return False
    return True


def _rewrite_notes(transform) -> None:
    connection = op.get_bind()
    table = sa.table("transaction", sa.column("id", sa.Integer), sa.column("note", sa.Text))
    rows = connection.execute(sa.select(table.c.id, table.c.note).where(table.c.note.isnot(None))).all()
    for row_id, note in rows:
        new_value = transform(note)
        if new_value != note:
            connection.execute(table.update().where(table.c.id == row_id).values(note=new_value))


def upgrade() -> None:
    op.create_table(
        "app_user",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("username", sa.String(64), nullable=False, unique=True),
        sa.Column("display_name", sa.String(128), nullable=False),
        sa.Column("email", sa.Text(), nullable=True),
        sa.Column("role", sa.String(16), nullable=False),
        sa.Column("password_hash", sa.Text(), nullable=True),
        sa.Column("totp_secret", sa.Text(), nullable=True),
        _ts("totp_enrolled_at"),
        sa.Column("recovery_codes", sa.Text(), nullable=True),
        sa.Column("failed_logins", sa.Integer(), nullable=False, server_default="0"),
        _ts("locked_until"),
        _ts("disabled_at"),
        sa.Column("theme", sa.String(8), nullable=False, server_default="system"),
        _ts("created_at", nullable=False),
        _ts("last_login_at"),
        sa.CheckConstraint(_ROLES, name="ck_app_user_role"),
        sa.CheckConstraint(_THEMES, name="ck_app_user_theme"),
    )
    op.create_table(
        "invitation",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("app_user.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("created_by", sa.Integer(), sa.ForeignKey("app_user.id"), nullable=True),
        _ts("created_at", nullable=False),
        _ts("expires_at", nullable=False),
        _ts("used_at"),
    )
    op.create_table(
        "web_session",
        sa.Column("id_hash", sa.String(64), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("app_user.id", ondelete="CASCADE"), nullable=False, index=True),
        _ts("created_at", nullable=False),
        _ts("last_seen_at", nullable=False),
        _ts("expires_at", nullable=False),
        _ts("totp_verified_at"),
        sa.Column("user_agent", sa.String(256), nullable=True),
        _ts("revoked_at"),
    )
    op.create_table(
        "device",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("app_user.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("name", sa.String(128), nullable=False),
        _ts("created_at", nullable=False),
        _ts("last_seen_at"),
        _ts("revoked_at"),
    )
    op.create_table(
        "refresh_token",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("device_id", sa.Integer(), sa.ForeignKey("device.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("access_token_hash", sa.String(64), nullable=True, unique=True),
        _ts("access_expires_at"),
        sa.Column("family_id", sa.String(36), nullable=False, index=True),
        _ts("issued_at", nullable=False),
        _ts("expires_at", nullable=False),
        _ts("used_at"),
        _ts("revoked_at"),
    )
    op.create_table(
        "auth_event",
        sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("app_user.id", ondelete="SET NULL"), nullable=True, index=True),
        sa.Column("kind", sa.String(24), nullable=False),
        sa.Column("actor_id", sa.Integer(), sa.ForeignKey("app_user.id", ondelete="SET NULL"), nullable=True),
        sa.Column("ip", sa.String(45), nullable=True),
        sa.Column("device_id", sa.Integer(), sa.ForeignKey("device.id", ondelete="SET NULL"), nullable=True),
        _ts("created_at", nullable=False),
        sa.CheckConstraint(_EVENTS, name="ck_auth_event_kind"),
    )
    op.create_index("ix_auth_event_created_at", "auth_event", ["created_at"])
    _rewrite_notes(lambda note: note if _is_token(note) else encrypt(note, context=_NOTE_CONTEXT))


def downgrade() -> None:
    _rewrite_notes(lambda note: decrypt(note, context=_NOTE_CONTEXT) if _is_token(note) else note)
    op.drop_index("ix_auth_event_created_at", table_name="auth_event")
    for table in ("auth_event", "refresh_token", "device", "web_session", "invitation", "app_user"):
        op.drop_table(table)

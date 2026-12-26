"""Accepted phones, pairings, refused attempts and bans (ADR 0031).

The password-to-token login of phones is removed: a phone created by it has no
hardware key, so it is revoked here and must be linked again.

Revision ID: 20261226_0016
Revises: 20261226_0015
Create Date: 2026-12-26
"""

import sqlalchemy as sa
from alembic import op

revision = "20261226_0016"
down_revision = "20261226_0015"
branch_labels = None
depends_on = None

_EVENTS = (
    "login_ok", "login_failed", "totp_failed", "token_refresh", "token_reuse", "revoke", "sensitive_action",
    "user_created", "user_disabled", "role_changed", "totp_reset", "access_granted", "access_revoked",
    "setting_secret_changed",
)
_NEW_EVENTS = ("pairing_opened", "pairing_refused", "device_paired", "device_unlocked")
_STATES = ("open", "enrolled", "accepted", "refused", "closed")
_KINDS = ("no_certificate", "bad_certificate", "revoked_device", "bad_pairing_proof", "bad_unlock",
          "forbidden_route", "console_refused", "login_failed")


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(value) for value in values)})"


def _ts(name: str, nullable: bool = True) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable)


def _event_kinds(values: tuple[str, ...]) -> None:
    with op.batch_alter_table("auth_event") as batch:
        batch.drop_constraint("ck_auth_event_kind", type_="check")
        batch.create_check_constraint("ck_auth_event_kind", _in("kind", values))


def upgrade() -> None:
    _event_kinds(_EVENTS + _NEW_EVENTS)
    op.add_column("app_user", sa.Column("last_totp_step", sa.BigInteger(), nullable=True))
    op.execute("UPDATE device SET revoked_at = CURRENT_TIMESTAMP WHERE revoked_at IS NULL")
    with op.batch_alter_table("device") as batch:
        batch.add_column(sa.Column("accepted_by", sa.Integer(), nullable=True))
        batch.create_foreign_key("fk_device_accepted_by", "app_user", ["accepted_by"], ["id"], ondelete="SET NULL")
        batch.add_column(sa.Column("transport_key_hash", sa.String(64), nullable=True))
        batch.create_unique_constraint("uq_device_transport_key_hash", ["transport_key_hash"])
        batch.add_column(sa.Column("unlock_key", sa.Text(), nullable=True))
        batch.add_column(_ts("certificate_expires_at"))
        batch.add_column(sa.Column("challenge_hash", sa.String(64), nullable=True))
        batch.add_column(_ts("challenge_expires_at"))
        batch.add_column(sa.Column("last_address", sa.String(45), nullable=True))
    op.drop_table("refresh_token")
    op.create_table(
        "device_session",
        sa.Column("token_hash", sa.String(64), primary_key=True),
        sa.Column("device_id", sa.Integer(), sa.ForeignKey("device.id", ondelete="CASCADE"), nullable=False, index=True),
        _ts("created_at", nullable=False),
        _ts("expires_at", nullable=False),
    )
    op.create_table(
        "device_pairing",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("created_by", sa.Integer(), sa.ForeignKey("app_user.id", ondelete="CASCADE"), nullable=False,
                  index=True),
        sa.Column("state", sa.String(12), nullable=False),
        sa.Column("secret", sa.Text(), nullable=True),
        _ts("created_at", nullable=False),
        _ts("expires_at", nullable=False),
        sa.Column("failures", sa.Integer(), nullable=False),
        sa.Column("device_name", sa.String(128), nullable=True),
        sa.Column("transport_key", sa.Text(), nullable=True),
        sa.Column("unlock_key", sa.Text(), nullable=True),
        sa.Column("address", sa.String(45), nullable=True),
        sa.Column("certificate", sa.Text(), nullable=True),
        sa.Column("device_id", sa.Integer(), sa.ForeignKey("device.id", ondelete="SET NULL"), nullable=True),
        sa.CheckConstraint(_in("state", _STATES), name="ck_device_pairing_state"),
    )
    op.create_table(
        "intrusion",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("address", sa.String(45), nullable=False),
        sa.Column("kind", sa.String(24), nullable=False),
        sa.Column("zone", sa.String(8), nullable=False),
        _ts("hour", nullable=False),
        _ts("first_at", nullable=False),
        sa.Column("last_at", sa.DateTime(timezone=True), nullable=False, index=True),
        sa.Column("count", sa.Integer(), nullable=False),
        sa.CheckConstraint(_in("kind", _KINDS), name="ck_intrusion_kind"),
        sa.UniqueConstraint("address", "kind", "zone", "hour", name="uq_intrusion_address_kind_zone_hour"),
    )
    op.create_table(
        "address_watch",
        sa.Column("address", sa.String(45), primary_key=True),
        _ts("window_start", nullable=False),
        sa.Column("failures", sa.Integer(), nullable=False),
        sa.Column("bans", sa.Integer(), nullable=False),
        sa.Column("banned_until", sa.DateTime(timezone=True), nullable=True, index=True),
        _ts("updated_at", nullable=False),
    )


def downgrade() -> None:
    for table in ("address_watch", "intrusion", "device_pairing", "device_session"):
        op.drop_table(table)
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
    # A phone linked by certificate has no meaning for the older version: revoke it rather than guess.
    op.execute("UPDATE device SET revoked_at = CURRENT_TIMESTAMP WHERE revoked_at IS NULL")
    with op.batch_alter_table("device") as batch:
        batch.drop_constraint("uq_device_transport_key_hash", type_="unique")
        batch.drop_constraint("fk_device_accepted_by", type_="foreignkey")
        for column in ("last_address", "challenge_expires_at", "challenge_hash", "certificate_expires_at", "unlock_key",
                       "transport_key_hash", "accepted_by"):
            batch.drop_column(column)
    op.drop_column("app_user", "last_totp_step")
    op.execute(f"DELETE FROM auth_event WHERE {_in('kind', _NEW_EVENTS)}")  # nosec B608  # constants above
    _event_kinds(_EVENTS)

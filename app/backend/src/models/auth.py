"""Authentication tables (ADR 0021, docs/architecture/database.md).

Secrets are never stored in clear: passwords and tokens as hashes, the TOTP
secret, recovery codes and e-mail as AES-GCM ciphertext (``EncryptedText``).
"""

from __future__ import annotations

import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
)

from sqlalchemy.orm import relationship

from database.init_db import Base
from security.columns import EncryptedText

USER_ROLES = ("admin", "member", "viewer")
USER_THEMES = ("system", "light", "dark")
AUTH_EVENT_KINDS = (
    "login_ok",
    "login_failed",
    "totp_failed",
    "token_refresh",
    "token_reuse",
    "revoke",
    "sensitive_action",
    "user_created",
    "user_disabled",
    "role_changed",
    "totp_reset",
    "access_granted",
    "access_revoked",
    "setting_secret_changed",
)


def _now() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc)


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(value) for value in values)})"


class AppUser(Base):
    __tablename__ = "app_user"
    __table_args__ = (
        CheckConstraint(_in("role", USER_ROLES), name="ck_app_user_role"),
        CheckConstraint(_in("theme", USER_THEMES), name="ck_app_user_theme"),
    )

    id = Column(Integer, primary_key=True)
    username = Column(String(64), nullable=False, unique=True)
    display_name = Column(String(128), nullable=False)
    email = Column(EncryptedText("app_user.email"), nullable=True)
    role = Column(String(16), nullable=False)
    password_hash = Column(Text, nullable=True)
    totp_secret = Column(EncryptedText("app_user.totp_secret"), nullable=True)
    totp_enrolled_at = Column(DateTime(timezone=True), nullable=True)
    recovery_codes = Column(EncryptedText("app_user.recovery_codes"), nullable=True)
    failed_logins = Column(Integer, nullable=False, default=0)
    locked_until = Column(DateTime(timezone=True), nullable=True)
    disabled_at = Column(DateTime(timezone=True), nullable=True)
    theme = Column(String(8), nullable=False, default="system")
    created_at = Column(DateTime(timezone=True), nullable=False, default=_now)
    last_login_at = Column(DateTime(timezone=True), nullable=True)


class Invitation(Base):
    __tablename__ = "invitation"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("app_user.id", ondelete="CASCADE"), nullable=False, index=True)
    token_hash = Column(String(64), nullable=False, unique=True)
    created_by = Column(Integer, ForeignKey("app_user.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_now)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    used_at = Column(DateTime(timezone=True), nullable=True)


class WebSession(Base):
    __tablename__ = "web_session"

    id_hash = Column(String(64), primary_key=True)
    user_id = Column(Integer, ForeignKey("app_user.id", ondelete="CASCADE"), nullable=False, index=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_now)
    last_seen_at = Column(DateTime(timezone=True), nullable=False, default=_now)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    totp_verified_at = Column(DateTime(timezone=True), nullable=True)
    user_agent = Column(String(256), nullable=True)
    revoked_at = Column(DateTime(timezone=True), nullable=True)

    user = relationship(AppUser)


class Device(Base):
    __tablename__ = "device"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("app_user.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String(128), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_now)
    last_seen_at = Column(DateTime(timezone=True), nullable=True)
    revoked_at = Column(DateTime(timezone=True), nullable=True)


class AccountAccess(Base):
    __tablename__ = "account_access"
    __table_args__ = (CheckConstraint("permission IN ('read', 'write')", name="ck_account_access_permission"),)

    account_id = Column(Integer, ForeignKey("account.id", ondelete="CASCADE"), primary_key=True)
    user_id = Column(Integer, ForeignKey("app_user.id", ondelete="CASCADE"), primary_key=True)
    permission = Column(String(8), nullable=False)
    granted_by = Column(Integer, ForeignKey("app_user.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_now)


class RefreshToken(Base):
    __tablename__ = "refresh_token"

    id = Column(Integer, primary_key=True)
    device_id = Column(Integer, ForeignKey("device.id", ondelete="CASCADE"), nullable=False, index=True)
    token_hash = Column(String(64), nullable=False, unique=True)
    # The 15-minute opaque access token issued with this refresh token (hash only).
    access_token_hash = Column(String(64), nullable=True, unique=True)
    access_expires_at = Column(DateTime(timezone=True), nullable=True)
    family_id = Column(String(36), nullable=False, index=True)
    issued_at = Column(DateTime(timezone=True), nullable=False, default=_now)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    used_at = Column(DateTime(timezone=True), nullable=True)
    revoked_at = Column(DateTime(timezone=True), nullable=True)


class AuthEvent(Base):
    __tablename__ = "auth_event"
    __table_args__ = (CheckConstraint(_in("kind", AUTH_EVENT_KINDS), name="ck_auth_event_kind"),)

    id = Column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True)
    user_id = Column(Integer, ForeignKey("app_user.id", ondelete="SET NULL"), nullable=True, index=True)
    kind = Column(String(24), nullable=False)
    actor_id = Column(Integer, ForeignKey("app_user.id", ondelete="SET NULL"), nullable=True)
    ip = Column(String(45), nullable=True)
    device_id = Column(Integer, ForeignKey("device.id", ondelete="SET NULL"), nullable=True)
    # What changed (a setting key), never a value.
    detail = Column(String(64), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_now, index=True)

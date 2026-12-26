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
    UniqueConstraint,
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
    "pairing_opened",
    "pairing_refused",
    "device_paired",
    "device_unlocked",
)
PAIRING_STATES = ("open", "enrolled", "accepted", "refused", "closed")
INTRUSION_KINDS = (
    "no_certificate",  # reached the phones' door without an accepted certificate
    "bad_certificate",  # a certificate from another authority, expired or altered
    "revoked_device",
    "bad_pairing_proof",
    "bad_unlock",
    "forbidden_route",  # an accepted phone asked for something the app never asks
    "console_refused",  # pairing attempted from outside the internal address
    "login_failed",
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
    # Last TOTP step used, so a code that already served cannot accept a phone (ADR 0031).
    last_totp_step = Column(BigInteger, nullable=True)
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
    """An accepted phone (ADR 0031). Only public keys are here: the private ones never leave the phone."""

    __tablename__ = "device"
    __table_args__ = (UniqueConstraint("transport_key_hash", name="uq_device_transport_key_hash"),)

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("app_user.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String(128), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_now)
    last_seen_at = Column(DateTime(timezone=True), nullable=True)
    revoked_at = Column(DateTime(timezone=True), nullable=True)
    accepted_by = Column(Integer, ForeignKey("app_user.id", ondelete="SET NULL", name="fk_device_accepted_by"),
                         nullable=True)
    # SHA-256 of the connection key (SubjectPublicKeyInfo): what a certificate is matched on.
    transport_key_hash = Column(String(64), nullable=True)
    # Base64 SubjectPublicKeyInfo of the key that asks for the owner's fingerprint or face.
    unlock_key = Column(Text, nullable=True)
    certificate_expires_at = Column(DateTime(timezone=True), nullable=True)
    challenge_hash = Column(String(64), nullable=True)
    challenge_expires_at = Column(DateTime(timezone=True), nullable=True)
    last_address = Column(String(45), nullable=True)


class DeviceSession(Base):
    """A 15-minute access token given to a phone after an unlock (hash only)."""

    __tablename__ = "device_session"

    token_hash = Column(String(64), primary_key=True)
    device_id = Column(Integer, ForeignKey("device.id", ondelete="CASCADE"), nullable=False, index=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_now)
    expires_at = Column(DateTime(timezone=True), nullable=False)


class DevicePairing(Base):
    """One attempt to link a phone, opened from the internal address (ADR 0031)."""

    __tablename__ = "device_pairing"
    __table_args__ = (CheckConstraint(_in("state", PAIRING_STATES), name="ck_device_pairing_state"),)

    id = Column(String(32), primary_key=True)
    created_by = Column(Integer, ForeignKey("app_user.id", ondelete="CASCADE"), nullable=False, index=True)
    state = Column(String(12), nullable=False, default="open")
    secret = Column(EncryptedText("device_pairing.secret"), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_now)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    failures = Column(Integer, nullable=False, default=0)
    device_name = Column(String(128), nullable=True)
    transport_key = Column(Text, nullable=True)
    unlock_key = Column(Text, nullable=True)
    address = Column(String(45), nullable=True)
    certificate = Column(Text, nullable=True)
    device_id = Column(Integer, ForeignKey("device.id", ondelete="SET NULL"), nullable=True)


class Intrusion(Base):
    """Refused attempts, one row per address, kind and hour so a flood cannot fill the table."""

    __tablename__ = "intrusion"
    __table_args__ = (
        CheckConstraint(_in("kind", INTRUSION_KINDS), name="ck_intrusion_kind"),
        UniqueConstraint("address", "kind", "zone", "hour", name="uq_intrusion_address_kind_zone_hour"),
    )

    id = Column(Integer, primary_key=True)
    address = Column(String(45), nullable=False)
    kind = Column(String(24), nullable=False)
    zone = Column(String(8), nullable=False)
    hour = Column(DateTime(timezone=True), nullable=False)
    first_at = Column(DateTime(timezone=True), nullable=False)
    last_at = Column(DateTime(timezone=True), nullable=False, index=True)
    count = Column(Integer, nullable=False, default=1)


class AddressWatch(Base):
    """Failures and ban of one address (an IPv6 address counts with its /64)."""

    __tablename__ = "address_watch"

    address = Column(String(45), primary_key=True)
    window_start = Column(DateTime(timezone=True), nullable=False)
    failures = Column(Integer, nullable=False, default=0)
    bans = Column(Integer, nullable=False, default=0)
    banned_until = Column(DateTime(timezone=True), nullable=True, index=True)
    updated_at = Column(DateTime(timezone=True), nullable=False)


class AccountAccess(Base):
    __tablename__ = "account_access"
    __table_args__ = (CheckConstraint("permission IN ('read', 'write')", name="ck_account_access_permission"),)

    account_id = Column(Integer, ForeignKey("account.id", ondelete="CASCADE"), primary_key=True)
    user_id = Column(Integer, ForeignKey("app_user.id", ondelete="CASCADE"), primary_key=True)
    permission = Column(String(8), nullable=False)
    granted_by = Column(Integer, ForeignKey("app_user.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_now)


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

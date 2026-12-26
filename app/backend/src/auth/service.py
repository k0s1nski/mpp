"""Login, invitations, TOTP enrolment and user management (ADR 0021).

Every function commits its own unit of work so that audit events and lockout
counters survive the ``AuthError`` raised to the caller. Error codes are the
only detail returned: messages never say whether a username exists.
"""

from __future__ import annotations

import datetime
import hashlib
import secrets

from sqlalchemy import delete, select, update

from auth import clock, passwords, totp
from models.schema import Account
from models.auth import USER_ROLES, AppUser, AuthEvent, Device, DeviceSession, Invitation, WebSession

INVITATION_LIFETIME = datetime.timedelta(hours=48)
LOCKOUT_FAILURES = 5
LOCKOUT_WINDOW = datetime.timedelta(minutes=15)
LOCKOUT_DURATION = datetime.timedelta(minutes=15)
SENSITIVE_TOTP_WINDOW = datetime.timedelta(minutes=5)
_FAILURE_KINDS = ("login_failed", "totp_failed")


class AuthError(Exception):
    """An authentication or user-management refusal, identified by ``code`` only."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def _utcnow() -> datetime.datetime:
    return clock.now()


def _aware(value: datetime.datetime | None) -> datetime.datetime | None:
    """SQLite returns naive datetimes; every stored time is UTC."""
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=datetime.timezone.utc)
    return value


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def record_event(session, kind: str, *, user_id=None, actor_id=None, ip=None, device_id=None, detail=None,
                 now=None) -> None:
    """``detail`` names what changed (a setting key), never a value."""
    session.add(AuthEvent(kind=kind, user_id=user_id, actor_id=actor_id, ip=ip, device_id=device_id,
                          detail=detail, created_at=now or _utcnow()))


def _require_admin(actor: AppUser) -> None:
    if actor.role != "admin" or actor.disabled_at is not None:
        raise AuthError("forbidden")


def _check_password(password: str) -> None:
    if not passwords.is_strong_enough(password):
        raise AuthError("weak_password")


def _is_last_active_admin(session, user: AppUser) -> bool:
    if user.role != "admin" or user.disabled_at is not None:
        return False
    others = session.scalars(
        select(AppUser.id).where(AppUser.role == "admin", AppUser.disabled_at.is_(None), AppUser.id != user.id)
    ).first()
    return others is None


def active_admin_exists(session) -> bool:
    return session.scalars(
        select(AppUser.id).where(AppUser.role == "admin", AppUser.disabled_at.is_(None))
    ).first() is not None


def revoke_everything(session, user: AppUser, now: datetime.datetime) -> None:
    """Revoke every web session and phone of ``user``, and end the phones' access tokens."""
    session.execute(update(WebSession).where(WebSession.user_id == user.id, WebSession.revoked_at.is_(None))
                    .values(revoked_at=now))
    device_ids = select(Device.id).where(Device.user_id == user.id).scalar_subquery()
    session.execute(delete(DeviceSession).where(DeviceSession.device_id.in_(device_ids)))
    session.execute(update(Device).where(Device.user_id == user.id, Device.revoked_at.is_(None)).values(revoked_at=now))


def _enrol_now(user: AppUser, now: datetime.datetime) -> list[str]:
    codes, stored = totp.new_recovery_codes()
    user.recovery_codes = stored
    user.totp_enrolled_at = now
    return codes


def create_admin(session, username: str, password: str, *, now=None) -> tuple[str, list[str]]:
    """First owner account. Returns the otpauth URI and 10 recovery codes, shown once."""
    now = now or _utcnow()
    if active_admin_exists(session):
        raise AuthError("admin_exists")
    _check_password(password)
    if session.scalars(select(AppUser.id).where(AppUser.username == username)).first() is not None:
        raise AuthError("username_taken")
    secret = totp.new_secret()
    user = AppUser(username=username, display_name=username, role="admin",
                   password_hash=passwords.hash_password(password), totp_secret=secret, created_at=now)
    codes = _enrol_now(user, now)
    session.add(user)
    session.flush()
    # Accounts created before authentication existed belong to the first admin.
    session.execute(update(Account).where(Account.owner_user_id.is_(None)).values(owner_user_id=user.id))
    record_event(session, "user_created", user_id=user.id, now=now)
    session.commit()
    return totp.provisioning_uri(secret, username), codes


def setup_needed(session) -> bool:
    """First start: the web setup screen is open only while the app has no user at all."""
    return session.scalars(select(AppUser.id).limit(1)).first() is None


def create_first_admin(session, username: str, display_name: str, password: str, *, now=None) -> str:
    """First start from the web: the owner account with a pending TOTP; returns the otpauth URI.

    Enrolment ends with ``confirm_totp`` (the recovery codes come from there). Refused as soon as
    any user exists, so the screen cannot be used again, even while that first owner is enrolling.
    """
    now = now or _utcnow()
    if not setup_needed(session):
        raise AuthError("admin_exists")
    _check_password(password)
    secret = totp.new_secret()
    user = AppUser(username=username, display_name=display_name, role="admin",
                   password_hash=passwords.hash_password(password), totp_secret=secret, created_at=now)
    session.add(user)
    session.flush()
    session.execute(update(Account).where(Account.owner_user_id.is_(None)).values(owner_user_id=user.id))
    record_event(session, "user_created", user_id=user.id, now=now)
    session.commit()
    return totp.provisioning_uri(secret, username)


def reset_admin(session, username: str, password: str, *, now=None) -> tuple[str, list[str]]:
    """Recovery from the host: new password, new TOTP and codes, every session revoked."""
    now = now or _utcnow()
    user = session.scalars(select(AppUser).where(AppUser.username == username, AppUser.role == "admin")).first()
    if user is None:
        raise AuthError("unknown_admin")
    _check_password(password)
    secret = totp.new_secret()
    user.password_hash = passwords.hash_password(password)
    user.totp_secret = secret
    user.disabled_at = None
    user.locked_until = None
    user.failed_logins = 0
    codes = _enrol_now(user, now)
    revoke_everything(session, user, now)
    record_event(session, "totp_reset", user_id=user.id, now=now)
    session.commit()
    return totp.provisioning_uri(secret, username), codes


def invite_user(session, actor: AppUser, username: str, display_name: str, role: str, *, now=None) -> str:
    """Create a pending user; returns the one-time invitation token (valid 48 h)."""
    now = now or _utcnow()
    _require_admin(actor)
    if role not in USER_ROLES:
        raise AuthError("invalid_role")
    if session.scalars(select(AppUser.id).where(AppUser.username == username)).first() is not None:
        raise AuthError("username_taken")
    user = AppUser(username=username, display_name=display_name, role=role, created_at=now)
    session.add(user)
    session.flush()
    token = secrets.token_urlsafe(32)
    session.add(Invitation(user_id=user.id, token_hash=hash_token(token), created_by=actor.id,
                           created_at=now, expires_at=now + INVITATION_LIFETIME))
    record_event(session, "user_created", user_id=user.id, actor_id=actor.id, now=now)
    session.commit()
    return token


def accept_invitation(session, token: str, password: str, *, now=None) -> str:
    """Set the password and start TOTP enrolment; returns the otpauth URI."""
    now = now or _utcnow()
    invitation = session.scalars(select(Invitation).where(Invitation.token_hash == hash_token(token))).first()
    if invitation is None or invitation.used_at is not None or _aware(invitation.expires_at) <= now:
        raise AuthError("invalid")
    user = session.get(AppUser, invitation.user_id)
    if user is None or user.disabled_at is not None:
        raise AuthError("invalid")
    _check_password(password)
    user.password_hash = passwords.hash_password(password)
    invitation.used_at = now
    secret = totp.new_secret()
    user.totp_secret = secret
    user.totp_enrolled_at = None
    session.commit()
    return totp.provisioning_uri(secret, user.username)


def start_totp_enrolment(session, user: AppUser) -> str:
    """New pending TOTP secret for a user who has none confirmed; returns the otpauth URI.

    Callers must have checked the password first (``check_password_only``).
    """
    if user.totp_enrolled_at is not None:
        raise AuthError("already_enrolled")
    secret = totp.new_secret()
    user.totp_secret = secret
    session.commit()
    return totp.provisioning_uri(secret, user.username)


def confirm_totp(session, user: AppUser, code: str, *, now=None) -> list[str]:
    """Confirm the pending secret with a first code; returns 10 recovery codes, shown once."""
    now = now or _utcnow()
    if user.totp_enrolled_at is not None:
        raise AuthError("already_enrolled")
    if not totp.verify_code(user.totp_secret, code, now):
        raise AuthError("invalid")
    codes = _enrol_now(user, now)
    session.commit()
    return codes


def _recent_failures_lock(session, user: AppUser, now: datetime.datetime) -> bool:
    times = session.scalars(
        select(AuthEvent.created_at).where(AuthEvent.user_id == user.id, AuthEvent.kind.in_(_FAILURE_KINDS))
        .order_by(AuthEvent.id.desc()).limit(LOCKOUT_FAILURES)
    ).all()
    return len(times) == LOCKOUT_FAILURES and _aware(times[-1]) > now - LOCKOUT_WINDOW


def _fail(session, user: AppUser | None, kind: str, ip: str | None, now: datetime.datetime) -> AuthError:
    record_event(session, kind, user_id=user.id if user else None, ip=ip, now=now)
    if user is not None:
        session.flush()
        user.failed_logins = (user.failed_logins or 0) + 1
        if _recent_failures_lock(session, user, now):
            user.locked_until = now + LOCKOUT_DURATION
            user.failed_logins = 0
    session.commit()
    return AuthError("invalid")


def check_password_only(session, username: str, password: str, ip: str | None, *, now=None) -> AppUser:
    """First login factor; the same lockout and events as ``authenticate``."""
    now = now or _utcnow()
    user = session.scalars(select(AppUser).where(AppUser.username == username)).first()
    if user is not None and user.locked_until is not None and _aware(user.locked_until) > now:
        raise AuthError("locked")
    if user is None or not passwords.verify_password(user.password_hash, password):
        if user is None:
            passwords.verify_password(None, password)
        raise _fail(session, user, "login_failed", ip, now)
    if user.disabled_at is not None:
        raise AuthError("disabled")
    return user


def authenticate(session, username: str, password: str, code: str, ip: str | None, *, now=None) -> AppUser:
    """Password then TOTP (or one recovery code). Raises ``AuthError``."""
    now = now or _utcnow()
    user = check_password_only(session, username, password, ip, now=now)
    if user.totp_enrolled_at is None:
        raise AuthError("totp_not_enrolled")
    step = totp.matching_step(user.totp_secret, code, now)
    if step is not None:
        user.last_totp_step = max(step, user.last_totp_step or 0)
    else:
        remaining = totp.use_recovery_code(user.recovery_codes, code)
        if remaining is None:
            raise _fail(session, user, "totp_failed", ip, now)
        user.recovery_codes = remaining
    if passwords.needs_rehash(user.password_hash):
        user.password_hash = passwords.hash_password(password)
    user.failed_logins = 0
    user.locked_until = None
    user.last_login_at = now
    record_event(session, "login_ok", user_id=user.id, ip=ip, now=now)
    session.commit()
    return user


def spend_totp(session, user: AppUser, code: str | None, ip: str | None, *, now=None) -> None:
    """A code typed for one action (accepting a phone): required every time and never accepted twice.

    A code already used to sign in is refused too; failures count towards the login lockout.
    """
    now = now or _utcnow()
    if user.locked_until is not None and _aware(user.locked_until) > now:
        raise AuthError("locked")
    if not code:
        raise AuthError("totp_required")
    step = totp.matching_step(user.totp_secret, code, now)
    if step is None:
        _fail(session, user, "totp_failed", ip, now)
        raise AuthError("totp_required")
    # The condition in SQL lets one of two simultaneous requests win.
    spent = session.execute(update(AppUser).where(
        AppUser.id == user.id, (AppUser.last_totp_step.is_(None)) | (AppUser.last_totp_step < step),
    ).values(last_totp_step=step).execution_options(synchronize_session=False))
    if spent.rowcount != 1:
        session.rollback()
        raise AuthError("totp_reused")
    session.commit()


def disable_user(session, actor: AppUser, user: AppUser, *, now=None) -> None:
    now = now or _utcnow()
    _require_admin(actor)
    if _is_last_active_admin(session, user):
        raise AuthError("last_admin")
    user.disabled_at = now
    revoke_everything(session, user, now)
    record_event(session, "user_disabled", user_id=user.id, actor_id=actor.id, now=now)
    session.commit()


def reset_totp(session, actor: AppUser, user: AppUser, *, now=None) -> None:
    """Forget the user's TOTP and recovery codes; they enrol again at next login."""
    now = now or _utcnow()
    _require_admin(actor)
    user.totp_secret = None
    user.totp_enrolled_at = None
    user.recovery_codes = None
    revoke_everything(session, user, now)
    record_event(session, "totp_reset", user_id=user.id, actor_id=actor.id, now=now)
    session.commit()


def set_role(session, actor: AppUser, user: AppUser, role: str, *, now=None) -> None:
    now = now or _utcnow()
    _require_admin(actor)
    if role not in USER_ROLES:
        raise AuthError("invalid_role")
    if role != "admin" and _is_last_active_admin(session, user):
        raise AuthError("last_admin")
    user.role = role
    record_event(session, "role_changed", user_id=user.id, actor_id=actor.id, now=now)
    session.commit()


def verify_recent_totp(web_session: WebSession, code: str | None, *, now=None) -> None:
    """Sensitive actions need a TOTP check in the last 5 minutes, or a fresh code now."""
    now = now or _utcnow()
    verified = _aware(web_session.totp_verified_at)
    if verified is not None and now - verified <= SENSITIVE_TOTP_WINDOW:
        return
    if code and totp.verify_code(web_session.user.totp_secret, code, now):
        web_session.totp_verified_at = now
        return
    raise AuthError("totp_required")

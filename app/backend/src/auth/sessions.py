"""Browser sessions: an opaque cookie, stored as its SHA-256 (ADR 0021)."""

from __future__ import annotations

import datetime
import secrets

from sqlalchemy import select

from auth import clock
from auth.service import _aware, hash_token
from models.auth import AppUser, WebSession

COOKIE_NAME = "mpp_session"
IDLE_TIMEOUT = datetime.timedelta(minutes=30)
ABSOLUTE_TIMEOUT = datetime.timedelta(hours=12)


def create(session, user: AppUser, user_agent: str | None) -> str:
    """Open a session for a user who just passed password and TOTP; returns the cookie value."""
    now = clock.now()
    value = secrets.token_urlsafe(32)
    session.add(WebSession(id_hash=hash_token(value), user_id=user.id, created_at=now, last_seen_at=now,
                           expires_at=now + ABSOLUTE_TIMEOUT, totp_verified_at=now,
                           user_agent=(user_agent or "")[:256] or None))
    session.commit()
    return value


def load(session, value: str | None) -> WebSession | None:
    """The live session for ``value``, touched; None when unknown, revoked, idle or too old."""
    if not value:
        return None
    now = clock.now()
    web_session = session.get(WebSession, hash_token(value))
    if web_session is None or web_session.revoked_at is not None:
        return None
    if _aware(web_session.expires_at) <= now or _aware(web_session.last_seen_at) + IDLE_TIMEOUT <= now:
        return None
    if web_session.user.disabled_at is not None:
        return None
    web_session.last_seen_at = now
    session.commit()
    return web_session


def revoke(session, web_session: WebSession) -> None:
    web_session.revoked_at = clock.now()
    session.commit()


def live_sessions(session, user: AppUser) -> list[WebSession]:
    now = clock.now()
    rows = session.scalars(select(WebSession).where(WebSession.user_id == user.id, WebSession.revoked_at.is_(None)))
    return [row for row in rows
            if _aware(row.expires_at) > now and _aware(row.last_seen_at) + IDLE_TIMEOUT > now]

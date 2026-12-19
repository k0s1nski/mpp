"""Mobile tokens: opaque 15-minute access tokens and single-use refresh tokens (ADR 0021, 0022).

Only SHA-256 hashes are stored. A refresh token is used once; presenting a used
one again revokes its whole family (every token descended from the same login).
"""

from __future__ import annotations

import datetime
import secrets
import uuid

from sqlalchemy import select, update

from auth import clock
from auth.service import AuthError, _aware, hash_token, record_event
from models.auth import AppUser, Device, RefreshToken

ACCESS_LIFETIME = datetime.timedelta(minutes=15)
REFRESH_INACTIVITY = datetime.timedelta(days=90)


def _pair(session, device: Device, family_id: str, now: datetime.datetime) -> dict:
    access, refresh = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    session.add(RefreshToken(device_id=device.id, token_hash=hash_token(refresh), family_id=family_id,
                             access_token_hash=hash_token(access), access_expires_at=now + ACCESS_LIFETIME,
                             issued_at=now, expires_at=now + REFRESH_INACTIVITY))
    return {"access_token": access, "refresh_token": refresh, "token_type": "bearer",  # nosec B105  # OAuth token type
            "expires_in": int(ACCESS_LIFETIME.total_seconds())}


def issue(session, user: AppUser, device_name: str, ip: str | None) -> dict:
    now = clock.now()
    device = Device(user_id=user.id, name=device_name[:128] or "Appareil", created_at=now, last_seen_at=now)
    session.add(device)
    session.flush()
    tokens = _pair(session, device, str(uuid.uuid4()), now)
    session.commit()
    return tokens


def _revoke_family(session, family_id: str, now: datetime.datetime) -> None:
    session.execute(update(RefreshToken).where(RefreshToken.family_id == family_id, RefreshToken.revoked_at.is_(None))
                    .values(revoked_at=now))


def refresh(session, raw: str, ip: str | None) -> dict:
    now = clock.now()
    row = session.scalars(select(RefreshToken).where(RefreshToken.token_hash == hash_token(raw))).first()
    if row is None:
        raise AuthError("invalid")
    device = session.get(Device, row.device_id)
    if row.used_at is not None:
        _revoke_family(session, row.family_id, now)
        record_event(session, "token_reuse", user_id=device.user_id, device_id=device.id, ip=ip, now=now)
        session.commit()
        raise AuthError("invalid")
    user = session.get(AppUser, device.user_id)
    if (row.revoked_at is not None or device.revoked_at is not None or user.disabled_at is not None
            or _aware(row.expires_at) <= now):
        raise AuthError("invalid")
    row.used_at = now
    row.access_expires_at = now  # the access token issued with it ends too
    device.last_seen_at = now
    tokens = _pair(session, device, row.family_id, now)
    record_event(session, "token_refresh", user_id=user.id, device_id=device.id, ip=ip, now=now)
    session.commit()
    return tokens


def load_access(session, raw: str) -> tuple[AppUser, Device] | None:
    now = clock.now()
    row = session.scalars(select(RefreshToken).where(RefreshToken.access_token_hash == hash_token(raw))).first()
    if row is None or row.revoked_at is not None or row.access_expires_at is None:
        return None
    if _aware(row.access_expires_at) <= now:
        return None
    device = session.get(Device, row.device_id)
    user = session.get(AppUser, device.user_id)
    if device.revoked_at is not None or user.disabled_at is not None:
        return None
    return user, device


def revoke_device(session, device: Device, actor: AppUser, ip: str | None) -> None:
    now = clock.now()
    device.revoked_at = now
    session.execute(update(RefreshToken).where(RefreshToken.device_id == device.id, RefreshToken.revoked_at.is_(None))
                    .values(revoked_at=now))
    record_event(session, "revoke", user_id=device.user_id, actor_id=actor.id, device_id=device.id, ip=ip, now=now)
    session.commit()

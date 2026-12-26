"""Linking a phone and unlocking it (ADR 0031).

A phone holds two hardware keys: one for the connection (its certificate is
signed here once an admin accepted it) and one that asks for a fingerprint or a
face. The secret in the QR code proves that the phone was in front of the
internal page; it never travels, only HMACs made with it do.
"""

from __future__ import annotations

import base64
import binascii
import datetime
import hashlib
import hmac
import secrets

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from sqlalchemy import delete, select, update

from auth import authority, clock
from auth.gateway import decode_key, key_hash_of
from auth.service import AuthError, _aware, hash_token, record_event
from models.auth import AppUser, Device, DevicePairing, DeviceSession

PAIRING_LIFETIME = datetime.timedelta(minutes=10)
PAIRING_FAILURES = 3
ACCESS_LIFETIME = datetime.timedelta(minutes=15)
CHALLENGE_LIFETIME = datetime.timedelta(seconds=90)
LIVE_STATES = ("open", "enrolled", "accepted")


def _message(label: str, *parts: bytes) -> bytes:
    """Length-prefixed parts under a label, so no two different inputs give the same bytes."""
    return b"".join(len(part).to_bytes(4, "big") + part for part in (label.encode("ascii"), *parts))


def _mac(secret: str, message: bytes) -> bytes:
    return hmac.new(base64.urlsafe_b64decode(secret), message, hashlib.sha256).digest()


def _signed_by(spki: bytes, signature: str, message: bytes) -> bool:
    try:
        key = serialization.load_der_public_key(spki)
        key.verify(base64.b64decode(signature, validate=True), message, ec.ECDSA(hashes.SHA256()))
    except (InvalidSignature, ValueError, binascii.Error):
        return False
    return True


def open_pairing(session, actor: AppUser) -> tuple[DevicePairing, str]:
    """A new pairing and its secret, shown once as a QR code. Earlier ones of this admin are closed."""
    now = clock.now()
    authority.check()
    session.execute(update(DevicePairing).where(DevicePairing.created_by == actor.id,
                                                DevicePairing.state.in_(LIVE_STATES)).values(state="closed", secret=None))
    secret = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode("ascii")
    pairing = DevicePairing(id=secrets.token_hex(16), created_by=actor.id, state="open", secret=secret,
                            created_at=now, expires_at=now + PAIRING_LIFETIME, failures=0)
    session.add(pairing)
    record_event(session, "pairing_opened", user_id=actor.id, now=now)
    session.commit()
    return pairing, secret


def live_pairing(session, pairing_id: str, *, lock: bool = False) -> DevicePairing | None:
    statement = select(DevicePairing).where(DevicePairing.id == pairing_id)
    if lock:
        statement = statement.with_for_update().execution_options(populate_existing=True)
    pairing = session.scalars(statement).first()
    if pairing is None or pairing.state not in LIVE_STATES or _aware(pairing.expires_at) <= clock.now():
        return None
    return pairing


def any_live_pairing(session) -> bool:
    return session.scalars(select(DevicePairing.id).where(
        DevicePairing.state.in_(LIVE_STATES), DevicePairing.expires_at > clock.now()).limit(1)).first() is not None


def _wrong_proof(session, pairing: DevicePairing) -> AuthError:
    pairing.failures += 1
    if pairing.failures >= PAIRING_FAILURES:
        pairing.state, pairing.secret = "closed", None
    session.commit()
    return AuthError("invalid_proof")


def transcript(pairing_id: str, name: str, transport_key: bytes, unlock_key: bytes) -> bytes:
    return _message("mpp-enrol-v1", pairing_id.encode(), name.encode("utf-8"), transport_key, unlock_key)


def comparison_code(pairing: DevicePairing) -> str | None:
    """Six digits shown on the phone and on the page: the same phone, the same keys."""
    if pairing.secret is None or pairing.transport_key is None:
        return None
    seen = transcript(pairing.id, pairing.device_name, base64.b64decode(pairing.transport_key),
                      base64.b64decode(pairing.unlock_key))
    digest = _mac(pairing.secret, _message("mpp-compare-v1", seen))
    return f"{int.from_bytes(digest[:8], 'big') % 1_000_000:06d}"


def enrol(session, pairing_id: str, name: str, transport_key: str, unlock_key: str, proof: str,
          transport_signature: str, unlock_signature: str, address: str | None) -> None:
    """The phone sends its public keys, proof of the QR code and proof that it holds both private keys."""
    pairing = live_pairing(session, pairing_id, lock=True)
    if pairing is None:
        raise AuthError("invalid_proof")
    try:
        transport, unlock = decode_key(transport_key), decode_key(unlock_key)
        given = base64.b64decode(proof, validate=True)
    except (ValueError, binascii.Error):
        raise _wrong_proof(session, pairing) from None
    message = transcript(pairing_id, name, transport, unlock)
    if (not hmac.compare_digest(_mac(pairing.secret, message), given) or transport == unlock
            or not _signed_by(transport, transport_signature, message)
            or not _signed_by(unlock, unlock_signature, message)):
        raise _wrong_proof(session, pairing)
    if pairing.state != "open":
        raise AuthError("pairing_used")
    if session.scalars(select(Device.id).where(Device.transport_key_hash == key_hash_of(transport))).first():
        raise AuthError("pairing_used")
    pairing.device_name, pairing.address = name, address
    pairing.transport_key, pairing.unlock_key = transport_key, unlock_key
    pairing.state = "enrolled"
    session.commit()


def collect(session, pairing_id: str, proof: str) -> DevicePairing:
    """The phone asks whether it was accepted; the certificate comes with the answer."""
    pairing = live_pairing(session, pairing_id, lock=True)
    if pairing is None:
        raise AuthError("pairing_closed")
    try:
        given = base64.b64decode(proof, validate=True)
    except (ValueError, binascii.Error):
        raise _wrong_proof(session, pairing) from None
    if not hmac.compare_digest(_mac(pairing.secret, _message("mpp-collect-v1", pairing_id.encode())), given):
        raise _wrong_proof(session, pairing)
    session.commit()
    return pairing


def accept(session, actor: AppUser, pairing_id: str, code: str, address: str | None) -> Device:
    """Sign the phone's certificate. ``code`` is the number the admin read on the page they accept."""
    pairing = live_pairing(session, pairing_id, lock=True)
    if pairing is None or pairing.created_by != actor.id or pairing.state != "enrolled":
        session.rollback()
        raise AuthError("pairing_closed")
    if not hmac.compare_digest((comparison_code(pairing) or "").encode(), code.encode()):
        session.rollback()
        raise AuthError("pairing_changed")
    now = clock.now()
    transport = base64.b64decode(pairing.transport_key)
    device = Device(user_id=actor.id, name=pairing.device_name, created_at=now, last_seen_at=None,
                    accepted_by=actor.id, transport_key_hash=key_hash_of(transport), unlock_key=pairing.unlock_key)
    session.add(device)
    session.flush()
    pairing.certificate, device.certificate_expires_at = authority.sign(transport, device.id, now)
    pairing.device_id, pairing.state = device.id, "accepted"
    record_event(session, "device_paired", user_id=actor.id, actor_id=actor.id, device_id=device.id, ip=address, now=now)
    session.commit()
    return device


def refuse(session, actor: AppUser, pairing_id: str, address: str | None) -> None:
    pairing = live_pairing(session, pairing_id, lock=True)
    if pairing is None or pairing.created_by != actor.id or pairing.state == "accepted":
        session.rollback()
        raise AuthError("pairing_closed")
    pairing.state, pairing.secret = "refused", None
    record_event(session, "pairing_refused", user_id=actor.id, actor_id=actor.id, ip=address)
    session.commit()


def known_device(session, key_hash: str | None) -> tuple[Device | None, bool]:
    """The phone holding ``key_hash``, and whether it may still talk to the server."""
    if not key_hash:
        return None, False
    device = session.scalars(select(Device).where(Device.transport_key_hash == key_hash)).first()
    if device is None:
        return None, False
    user = session.get(AppUser, device.user_id)
    return device, device.revoked_at is None and user is not None and user.disabled_at is None


def new_challenge(session, device: Device) -> str:
    challenge = secrets.token_urlsafe(32)
    device.challenge_hash, device.challenge_expires_at = hash_token(challenge), clock.now() + CHALLENGE_LIFETIME
    session.commit()
    return challenge


def unlock_message(device_id: int, challenge: str) -> bytes:
    return _message("mpp-unlock-v1", str(device_id).encode(), challenge.encode())


def unlock(session, device: Device, challenge: str, signature: str, address: str | None) -> dict:
    """One challenge, one signature by the biometric key, one 15-minute token."""
    now = clock.now()
    expires = _aware(device.challenge_expires_at)
    # Spent before the check, and by one request only: a challenge never serves twice, even after a failure.
    spent = session.execute(update(Device).where(Device.id == device.id, Device.revoked_at.is_(None),
                                                 Device.challenge_hash == hash_token(challenge))
                            .values(challenge_hash=None).execution_options(synchronize_session=False))
    session.commit()
    if spent.rowcount != 1 or expires is None or expires <= now:
        raise AuthError("challenge_expired")
    if not _signed_by(base64.b64decode(device.unlock_key), signature, unlock_message(device.id, challenge)):
        raise AuthError("invalid_proof")
    token = secrets.token_urlsafe(32)
    session.execute(delete(DeviceSession).where(DeviceSession.device_id == device.id))
    session.add(DeviceSession(token_hash=hash_token(token), device_id=device.id, created_at=now,
                              expires_at=now + ACCESS_LIFETIME))
    device.last_seen_at, device.last_address = now, address
    record_event(session, "device_unlocked", user_id=device.user_id, device_id=device.id, ip=address, now=now)
    session.commit()
    return {"access_token": token, "expires_in": int(ACCESS_LIFETIME.total_seconds())}


def lock(session, device: Device) -> None:
    session.execute(delete(DeviceSession).where(DeviceSession.device_id == device.id))
    session.commit()


def load_access(session, raw: str, key_hash: str | None) -> tuple[AppUser, Device] | None:
    """The user of a token, only over the connection of the phone it was given to."""
    device, allowed = known_device(session, key_hash)
    if not allowed:
        return None
    row = session.get(DeviceSession, hash_token(raw))
    if row is None or row.device_id != device.id or _aware(row.expires_at) <= clock.now():
        return None
    return session.get(AppUser, device.user_id), device


def renew(session, device: Device, transport_key: str) -> tuple[str, datetime.datetime]:
    """A new certificate for the same key, near the end of the current one."""
    try:
        raw = decode_key(transport_key)
    except (ValueError, binascii.Error):
        raise AuthError("invalid_proof") from None
    if not hmac.compare_digest(key_hash_of(raw), device.transport_key_hash):
        raise AuthError("invalid_proof")
    now = clock.now()
    if _aware(device.certificate_expires_at) - now > authority.RENEW_BEFORE:
        raise AuthError("too_early")
    certificate, device.certificate_expires_at = authority.sign(raw, device.id, now)
    session.commit()
    return certificate, _aware(device.certificate_expires_at)


def revoke_device(session, device: Device, actor: AppUser, address: str | None) -> None:
    now = clock.now()
    device.revoked_at, device.challenge_hash = now, None
    session.execute(delete(DeviceSession).where(DeviceSession.device_id == device.id))
    record_event(session, "revoke", user_id=device.user_id, actor_id=actor.id, device_id=device.id, ip=address, now=now)
    session.commit()


def purge(session, now: datetime.datetime) -> int:
    """Drop ended access tokens and pairings older than a day (their secret first)."""
    session.execute(delete(DeviceSession).where(DeviceSession.expires_at < now))
    return session.execute(delete(DevicePairing).where(
        DevicePairing.expires_at < now - datetime.timedelta(days=1))).rowcount

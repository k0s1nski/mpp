"""Web Push without a third-party service (ADR 0025): VAPID (RFC 8292) and aes128gcm (RFC 8188, RFC 8291).

The server's VAPID key pair is created on first use and its private half kept
like the other write-only secrets (encrypted with the data key). The payload is
encrypted for the browser, so the push service (Google, Mozilla, Apple) only
carries ciphertext.
"""

from __future__ import annotations

import base64
import logging
import os
import time
from dataclasses import dataclass
from urllib.parse import urlsplit

import httpx
import jwt
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from utils.logger import get_logger

logger = get_logger(__name__)
# httpx logs every request URL at INFO, and a push endpoint identifies a device.
for _name in ("httpx", "httpcore"):
    logging.getLogger(_name).setLevel(logging.WARNING)

VAPID_KEY = "WEB_PUSH_VAPID_PRIVATE_KEY"
RECORD_SIZE = 4096
TTL_SECONDS = 24 * 60 * 60
TIMEOUT_SECONDS = 10


def b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def b64url_decode(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _public_bytes(key: ec.EllipticCurvePrivateKey | ec.EllipticCurvePublicKey) -> bytes:
    public = key.public_key() if isinstance(key, ec.EllipticCurvePrivateKey) else key
    return public.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)


def _load_or_create_key() -> ec.EllipticCurvePrivateKey:
    from database.configuration import read_setting, write_settings

    saved = read_setting(VAPID_KEY)
    if saved:
        return serialization.load_pem_private_key(saved.encode("ascii"), password=None)
    key = ec.generate_private_key(ec.SECP256R1())
    pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                            serialization.NoEncryption()).decode("ascii")
    write_settings({VAPID_KEY: pem})
    logger.info("Created the Web Push VAPID key")
    return key


def application_server_key() -> str:
    """The public key the browser subscribes with (base64url, uncompressed point)."""
    return b64url(_public_bytes(_load_or_create_key()))


def _hkdf(salt: bytes, ikm: bytes, info: bytes, length: int) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=length, salt=salt, info=info).derive(ikm)


def encrypt(payload: bytes, p256dh: str, auth: str, *, salt: bytes | None = None,
            server_key: ec.EllipticCurvePrivateKey | None = None) -> bytes:
    """One aes128gcm record for the subscription's keys (RFC 8291 §3.4)."""
    receiver = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), b64url_decode(p256dh))
    secret = b64url_decode(auth)
    server_key = server_key or ec.generate_private_key(ec.SECP256R1())
    salt = salt or os.urandom(16)
    shared = server_key.exchange(ec.ECDH(), receiver)
    server_public = _public_bytes(server_key)
    ikm = _hkdf(secret, shared, b"WebPush: info\x00" + _public_bytes(receiver) + server_public, 32)
    cek = _hkdf(salt, ikm, b"Content-Encoding: aes128gcm\x00", 16)
    nonce = _hkdf(salt, ikm, b"Content-Encoding: nonce\x00", 12)
    if len(payload) + 1 + 16 > RECORD_SIZE:
        raise ValueError("payload too large for one record")
    body = AESGCM(cek).encrypt(nonce, payload + b"\x02", None)
    header = salt + RECORD_SIZE.to_bytes(4, "big") + bytes([len(server_public)]) + server_public
    return header + body


def _subject() -> str:
    import config

    base = (config.PUBLIC_BASE_URL or "").strip()
    return base if base.startswith("https://") else "https://localhost"


def vapid_header(endpoint: str, key: ec.EllipticCurvePrivateKey, now: float | None = None) -> str:
    parts = urlsplit(endpoint)
    claims = {"aud": f"{parts.scheme}://{parts.netloc}", "exp": int((now or time.time()) + 12 * 3600),
              "sub": _subject()}
    token = jwt.encode(claims, key, algorithm="ES256")
    return f"vapid t={token}, k={b64url(_public_bytes(key))}"


@dataclass
class Delivery:
    ok: bool
    gone: bool  # the browser unsubscribed: forget the subscription
    status: int | None


def send(endpoint: str, p256dh: str, auth: str, payload: bytes, client: httpx.Client | None = None) -> Delivery:
    key = _load_or_create_key()
    headers = {"Authorization": vapid_header(endpoint, key), "Content-Encoding": "aes128gcm",
               "Content-Type": "application/octet-stream", "TTL": str(TTL_SECONDS), "Urgency": "normal"}
    body = encrypt(payload, p256dh, auth)
    own = client is None
    client = client or httpx.Client(timeout=TIMEOUT_SECONDS)
    try:
        response = client.post(endpoint, content=body, headers=headers)
    except httpx.HTTPError as error:
        logger.warning("Web Push delivery failed: %s", type(error).__name__)
        return Delivery(False, False, None)
    finally:
        if own:
            client.close()
    if response.status_code >= 300:
        logger.info("Web Push refused with HTTP %s", response.status_code)  # never the endpoint: it identifies a device
    return Delivery(response.status_code < 300, response.status_code in (404, 410), response.status_code)


__all__ = ["Delivery", "application_server_key", "b64url", "b64url_decode", "encrypt", "send", "vapid_header"]

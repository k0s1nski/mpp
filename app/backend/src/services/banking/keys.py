"""The Enable Banking private key: normalised PEM and its fingerprint (ADR 0023)."""

from __future__ import annotations

import base64
import binascii
import hashlib
import re

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

_PEM = re.compile(r"-----BEGIN ([A-Z ]+)-----(.*?)-----END \1-----", re.S)


def normalise_pem(text: str) -> str:
    """Rebuild a PEM private key pasted into a one-line field (line breaks lost); ValueError if it is not one.

    The error never contains the text.
    """
    match = _PEM.search(text or "")
    if not match or "PRIVATE KEY" not in match.group(1):
        raise ValueError("not a PEM private key")
    label, body = match.group(1), re.sub(r"\s+", "", match.group(2))
    try:
        base64.b64decode(body, validate=True)
    except (binascii.Error, ValueError):
        raise ValueError("not a PEM private key") from None
    lines = [body[i:i + 64] for i in range(0, len(body), 64)]
    pem = "\n".join([f"-----BEGIN {label}-----", *lines, f"-----END {label}-----", ""])
    try:
        key = serialization.load_pem_private_key(pem.encode(), password=None)
    except (ValueError, TypeError):
        raise ValueError("not a PEM private key") from None
    if not isinstance(key, rsa.RSAPrivateKey):
        raise ValueError("not an RSA key")
    return pem


def fingerprint(pem: str) -> str | None:
    """SHA-256 of the public key (as Enable Banking shows it once uploaded), first 16 hex digits."""
    try:
        key = serialization.load_pem_private_key(normalise_pem(pem).encode(), password=None)
    except ValueError:
        return None
    public = key.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    digest = hashlib.sha256(public).hexdigest()
    return ":".join(digest[i:i + 2] for i in range(0, 16, 2))

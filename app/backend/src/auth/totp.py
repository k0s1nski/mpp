"""TOTP secrets and single-use recovery codes."""

from __future__ import annotations

import datetime
import hashlib
import json
import secrets

import pyotp

ISSUER = "Mon Pti'Pécule"
RECOVERY_CODE_COUNT = 10
_RECOVERY_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"


def new_secret() -> str:
    return pyotp.random_base32()


def provisioning_uri(secret: str, username: str) -> str:
    return pyotp.TOTP(secret).provisioning_uri(name=username, issuer_name=ISSUER)


def verify_code(secret: str | None, code: str, now: datetime.datetime) -> bool:
    """Accept the current 30-second step and one step either side."""
    if not secret or not code or not code.strip().isdigit():
        return False
    return pyotp.TOTP(secret).verify(code.strip(), for_time=now, valid_window=1)


def _normalise_recovery(code: str) -> str:
    return "".join(character for character in code.lower() if character.isalnum())


def _hash_recovery(code: str) -> str:
    return hashlib.sha256(_normalise_recovery(code).encode("utf-8")).hexdigest()


def new_recovery_codes() -> tuple[list[str], str]:
    """Return the codes to show once, and the stored form (JSON list of SHA-256 hashes)."""
    codes = []
    for _ in range(RECOVERY_CODE_COUNT):
        raw = "".join(secrets.choice(_RECOVERY_ALPHABET) for _ in range(10))
        codes.append(f"{raw[:5]}-{raw[5:]}")
    return codes, json.dumps([_hash_recovery(code) for code in codes])


def use_recovery_code(stored: str | None, code: str) -> str | None:
    """Return the stored list without ``code`` when it matches one, else None."""
    if not stored or not code:
        return None
    hashes = json.loads(stored)
    candidate = _hash_recovery(code)
    for index, known in enumerate(hashes):
        if secrets.compare_digest(known, candidate):
            return json.dumps(hashes[:index] + hashes[index + 1:])
    return None

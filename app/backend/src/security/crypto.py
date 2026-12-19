"""AES-256-GCM encryption of single values and HMAC blind indexes (ADR 0021).

Keys come only from files. A data key file holds one ``key_id:base64(32 bytes)``
per line; the last line is the current key, earlier lines still decrypt old
values during a rotation. The index key file uses the same format (last line).
Values are stored as ``v1:<key_id>:<b64 nonce>:<b64 ciphertext>`` and the
caller's ``context`` (``table.column``) is bound as associated data, so a value
cannot be moved to another column.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import os
import re
import secrets
import unicodedata
from dataclasses import dataclass
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

TOKEN_VERSION = "v1"  # nosec B105  # format version tag
_NONCE_BYTES = 12
_KEY_BYTES = 32
_KEY_ID = re.compile(r"^[A-Za-z0-9_-]{1,32}$")


class KeyConfigurationError(RuntimeError):
    """A key file is missing, unreadable or malformed. Never contains key material."""


class DecryptionError(ValueError):
    """A value cannot be decrypted: wrong context, unknown key or tampering."""


@dataclass(frozen=True)
class KeyRing:
    keys: dict[str, bytes]
    current_id: str

    @property
    def current(self) -> bytes:
        return self.keys[self.current_id]


def _resolve(path: str) -> Path:
    resolved = Path(path)
    if not resolved.is_absolute():
        from config import REPOSITORY_ROOT

        resolved = REPOSITORY_ROOT / resolved
    return resolved


def load_data_keys(path: str | None) -> KeyRing:
    """Read a key file; fail closed when it is missing or malformed."""
    if not path:
        raise KeyConfigurationError("A key file is required (DATA_ENCRYPTION_KEY_FILE / DATA_INDEX_KEY_FILE).")
    try:
        lines = _resolve(path).read_text(encoding="utf-8").splitlines()
    except OSError:
        raise KeyConfigurationError("The configured key file cannot be read.") from None
    keys: dict[str, bytes] = {}
    current_id = None
    for number, line in enumerate((line.strip() for line in lines), start=1):
        if not line or line.startswith("#"):
            continue
        key_id, separator, encoded = line.partition(":")
        if not separator or not _KEY_ID.match(key_id):
            raise KeyConfigurationError(f"Key file line {number} must be 'key_id:base64'.")
        try:
            key = base64.b64decode(encoded, validate=True)
        except (binascii.Error, ValueError):
            raise KeyConfigurationError(f"Key file line {number} is not valid base64.") from None
        if len(key) != _KEY_BYTES:
            raise KeyConfigurationError(f"Key file line {number} must decode to {_KEY_BYTES} bytes.")
        keys[key_id] = key
        current_id = key_id
    if current_id is None:
        raise KeyConfigurationError("The configured key file holds no key.")
    return KeyRing(keys=keys, current_id=current_id)


_data_keys: KeyRing | None = None
_index_keys: KeyRing | None = None


def reset_keys() -> None:
    """Forget cached keys (tests, and after a rotation of the key files)."""
    global _data_keys, _index_keys
    _data_keys = None
    _index_keys = None


def data_keys() -> KeyRing:
    global _data_keys
    if _data_keys is None:
        _data_keys = load_data_keys(os.getenv("DATA_ENCRYPTION_KEY_FILE"))
    return _data_keys


def index_keys() -> KeyRing:
    global _index_keys
    if _index_keys is None:
        _index_keys = load_data_keys(os.getenv("DATA_INDEX_KEY_FILE"))
    return _index_keys


def _b64(raw: bytes) -> str:
    return base64.b64encode(raw).decode("ascii")


def encrypt(plaintext: str, *, context: str) -> str:
    ring = data_keys()
    nonce = secrets.token_bytes(_NONCE_BYTES)
    ciphertext = AESGCM(ring.current).encrypt(nonce, plaintext.encode("utf-8"), context.encode("utf-8"))
    return f"{TOKEN_VERSION}:{ring.current_id}:{_b64(nonce)}:{_b64(ciphertext)}"


def token_key_id(token: str) -> str:
    parts = token.split(":")
    if len(parts) != 4 or parts[0] != TOKEN_VERSION:
        raise DecryptionError("Unsupported encrypted value format.")
    return parts[1]


def decrypt(token: str, *, context: str) -> str:
    key_id = token_key_id(token)
    _, _, nonce, ciphertext = token.split(":")
    key = data_keys().keys.get(key_id)
    if key is None:
        raise DecryptionError("The key that encrypted this value is not configured.")
    try:
        plaintext = AESGCM(key).decrypt(
            base64.b64decode(nonce, validate=True),
            base64.b64decode(ciphertext, validate=True),
            context.encode("utf-8"),
        )
    except (InvalidTag, binascii.Error, ValueError):
        raise DecryptionError("The value cannot be decrypted in this context.") from None
    return plaintext.decode("utf-8")


def normalise(value: str) -> str:
    """NFKC, casefold and collapse whitespace, so equivalent labels index alike."""
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def blind_index(value: str) -> str:
    """HMAC-SHA256 of the normalised value with the index key: 64 hex characters."""
    return hmac.new(index_keys().current, normalise(value).encode("utf-8"), hashlib.sha256).hexdigest()

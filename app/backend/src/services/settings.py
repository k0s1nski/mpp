"""Write-only secrets of the administration settings screen (ADR 0023).

A secret comes from the server (its ``*_FILE`` or environment variable) when one
is configured; that source wins and locks the field. Otherwise it comes from the
value an admin saved, encrypted with the data key. The value itself is only ever
handed to the code that calls the provider; the API sees ``secret_status``.
"""

from __future__ import annotations

from typing import Any

import config
from database.configuration import (
    SECRET_SETTING_KEYS,
    delete_settings,
    read_setting,
    secret_set_at,
    write_settings,
)

# Below this length the last characters say too much about the key.
_HINT_MIN_LENGTH = 16
_HINT_LENGTH = 4


class SecretLocked(RuntimeError):
    """The secret is provided by the server and cannot be changed in the app."""


def server_secret(key: str) -> str | None:
    """The value from ``<KEY>_FILE`` or ``<KEY>`` (read at start-up by ``config``)."""
    value = getattr(config, key, None)
    return value or None


def read_secret(key: str) -> str | None:
    if key not in SECRET_SETTING_KEYS:
        raise KeyError(key)
    return server_secret(key) or read_setting(key) or None


def _hint(value: str) -> str | None:
    if "-----BEGIN" in value:  # a PEM key: its fingerprint, since its last characters are the footer
        from services.banking.keys import fingerprint

        return fingerprint(value)
    return value[-_HINT_LENGTH:] if len(value) >= _HINT_MIN_LENGTH else None


def secret_status(key: str) -> dict[str, Any]:
    from_server = server_secret(key)
    if from_server:
        return {"set": True, "set_at": None, "hint": _hint(from_server), "source": "file"}
    saved = read_setting(key)
    if not saved:
        return {"set": False, "set_at": None, "hint": None, "source": "app"}
    return {"set": True, "set_at": secret_set_at(key), "hint": _hint(saved), "source": "app"}


def save_secret(key: str, value: str | None) -> None:
    """Store a new value, or clear the saved one when ``value`` is empty."""
    if key not in SECRET_SETTING_KEYS:
        raise KeyError(key)
    if server_secret(key):
        raise SecretLocked(key)
    value = (value or "").strip()
    if value and key == "ENABLE_BANKING_PRIVATE_KEY":
        from services.banking.keys import normalise_pem

        value = normalise_pem(value)  # raises ValueError for anything but an RSA private key
    if value:
        write_settings({key: value})
    else:
        delete_settings({key})


__all__ = ["SecretLocked", "read_secret", "save_secret", "secret_status", "server_secret"]

"""Re-encrypt saved credentials after an explicit key rotation."""

from __future__ import annotations

import json

from cryptography.fernet import Fernet

from config import SETTINGS_ENCRYPTION_KEY, _read_secret
from database.configuration import (
    ConfigurationSession,
    SECRET_SETTING_KEYS,
    StoredSetting,
)


def rotate_key() -> None:
    new_key = _read_secret(
        "NEW_SETTINGS_ENCRYPTION_KEY", "NEW_SETTINGS_ENCRYPTION_KEY_FILE"
    )
    if not SETTINGS_ENCRYPTION_KEY or not new_key:
        raise RuntimeError(
            "Set SETTINGS_ENCRYPTION_KEY to the current key and "
            "NEW_SETTINGS_ENCRYPTION_KEY or NEW_SETTINGS_ENCRYPTION_KEY_FILE "
            "to the replacement key."
        )
    try:
        old_cipher = Fernet(SETTINGS_ENCRYPTION_KEY.encode("ascii"))
        new_cipher = Fernet(new_key.encode("ascii"))
    except (ValueError, UnicodeEncodeError):
        raise RuntimeError("The supplied encryption key is invalid.") from None

    with ConfigurationSession.begin() as session:
        for key in SECRET_SETTING_KEYS:
            row = session.get(StoredSetting, key)
            if row is None:
                continue
            if not isinstance(row.value, dict) or "encrypted" not in row.value:
                raise RuntimeError("A saved credential is not encrypted; refusing key rotation.")
            try:
                plaintext = old_cipher.decrypt(row.value["encrypted"].encode("ascii"))
                decoded_value = json.loads(plaintext.decode("utf-8"))
                row.value = {
                    "encrypted": new_cipher.encrypt(
                        json.dumps(decoded_value, separators=(",", ":")).encode("utf-8")
                    ).decode("ascii")
                }
            except Exception:
                raise RuntimeError(
                    "A saved credential could not be re-encrypted; no changes were committed."
                ) from None


if __name__ == "__main__":
    rotate_key()
    print("Saved credentials re-encrypted with the replacement key.")

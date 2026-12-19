"""Re-encrypt saved credentials under the current data key (ADR 0021, ADR 0023).

After adding a new last line to the data key file, run
``python -m database.rotate_settings_key`` from ``app/backend/src``. Older key
lines must stay in the file until this has run.
"""

from __future__ import annotations

from database.configuration import (
    ConfigurationSession,
    SECRET_SETTING_KEYS,
    StoredSetting,
    secret_context,
)


def rotate_key() -> int:
    """Return how many saved credentials were re-encrypted; commits nothing on error."""
    from security.crypto import data_keys, decrypt, encrypt, token_key_id

    current_id = data_keys().current_id
    rotated = 0
    with ConfigurationSession.begin() as session:
        for key in SECRET_SETTING_KEYS:
            row = session.get(StoredSetting, key)
            if row is None:
                continue
            if not isinstance(row.value, dict) or "token" not in row.value:
                raise RuntimeError("A saved credential is not in the current format; start the API once first.")
            token = row.value["token"]
            if token_key_id(token) == current_id:
                continue
            plain = decrypt(token, context=secret_context(key))
            row.value = {**row.value, "token": encrypt(plain, context=secret_context(key))}
            rotated += 1
    return rotated


if __name__ == "__main__":
    print(f"Saved credentials re-encrypted under the current data key: {rotate_key()}.")

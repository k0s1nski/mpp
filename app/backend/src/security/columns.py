"""SQLAlchemy column type that encrypts on write and decrypts on read."""

from __future__ import annotations

from sqlalchemy import Text, select
from sqlalchemy.types import TypeDecorator

from security.crypto import data_keys, decrypt, encrypt, token_key_id


class EncryptedText(TypeDecorator):
    """Text stored as an AES-GCM token bound to ``context`` (``table.column``)."""

    impl = Text
    cache_ok = True

    def __init__(self, context: str, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.context = context

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        return encrypt(str(value), context=self.context)

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        return decrypt(value, context=self.context)


def rotate_rows(session, model, column) -> int:
    """Re-encrypt every value of ``column`` not under the current key; returns the count.

    Reads the raw tokens (no decryption in SQL), re-encrypts in Python, and
    leaves the commit to the caller.
    """
    current_id = data_keys().current_id
    encrypted_type = column.type
    raw = column.expression.cast(Text) if hasattr(column, "expression") else column
    primary_key = model.__mapper__.primary_key[0]
    rows = session.execute(select(primary_key, raw).where(column.isnot(None))).all()
    rotated = 0
    for row_id, token in rows:
        if token_key_id(token) == current_id:
            continue
        plaintext = decrypt(token, context=encrypted_type.context)
        session.execute(
            model.__table__.update()
            .where(primary_key == row_id)
            .values({column.key: plaintext})
        )
        rotated += 1
    return rotated

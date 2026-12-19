"""AES-GCM column encryption and blind index (ADR 0021)."""

import base64
import os

import pytest
from sqlalchemy import Column, Integer, create_engine, select, text
from sqlalchemy.orm import DeclarativeBase, Session

from security import crypto
from security.columns import EncryptedText, rotate_rows
from security.crypto import (
    DecryptionError,
    KeyConfigurationError,
    blind_index,
    decrypt,
    encrypt,
    load_data_keys,
)


def _key_line(key_id: str) -> str:
    return f"{key_id}:{base64.b64encode(os.urandom(32)).decode()}"


@pytest.fixture
def key_file_with_two_keys(tmp_path, monkeypatch):
    """Encrypt with k1 only, then add k2 as the current key; yields the old token."""
    k1 = _key_line("k1")
    path = tmp_path / "data_keys"
    path.write_text(k1 + "\n", encoding="utf-8")
    monkeypatch.setenv("DATA_ENCRYPTION_KEY_FILE", str(path))
    crypto.reset_keys()
    old_token = encrypt("secret", context="t.c")
    path.write_text(f"{k1}\n{_key_line('k2')}\n", encoding="utf-8")
    crypto.reset_keys()
    yield old_token
    crypto.reset_keys()


def test_round_trip_and_random_nonce():
    a = encrypt("FR7612345", context="account.iban")
    assert decrypt(a, context="account.iban") == "FR7612345"
    assert a != encrypt("FR7612345", context="account.iban")
    assert a.startswith("v1:") and "FR7612345" not in a


def test_wrong_context_fails():
    token = encrypt("x", context="account.iban")
    with pytest.raises(DecryptionError):
        decrypt(token, context="cash_movement.label")


def test_tampered_token_fails():
    version, key_id, nonce, ciphertext = encrypt("x", context="t.c").split(":")
    raw = bytearray(base64.b64decode(ciphertext))
    raw[0] ^= 1
    with pytest.raises(DecryptionError):
        decrypt(":".join([version, key_id, nonce, base64.b64encode(bytes(raw)).decode()]), context="t.c")


def test_old_key_still_decrypts(key_file_with_two_keys):
    assert key_file_with_two_keys.startswith("v1:k1:")
    assert decrypt(key_file_with_two_keys, context="t.c") == "secret"
    assert encrypt("y", context="t.c").startswith("v1:k2:")


def test_blind_index_normalises():
    assert blind_index("  Carrefour  MARKET ") == blind_index("carrefour market")
    assert blind_index("ﬁnance") == blind_index("FINANCE")
    assert blind_index("a") != blind_index("b")
    assert len(blind_index("a")) == 64


def test_missing_key_file_fails_closed():
    with pytest.raises(KeyConfigurationError):
        load_data_keys(path=None)


def test_bad_key_length_fails_closed(tmp_path):
    path = tmp_path / "keys"
    path.write_text(f"k1:{base64.b64encode(b'short').decode()}\n", encoding="utf-8")
    with pytest.raises(KeyConfigurationError):
        load_data_keys(path=str(path))


class _Base(DeclarativeBase):
    pass


class _Secretive(_Base):
    __tablename__ = "secretive"
    id = Column(Integer, primary_key=True)
    label = Column(EncryptedText(context="secretive.label"), nullable=True)


def test_encrypted_text_column_stores_ciphertext():
    engine = create_engine("sqlite://")
    _Base.metadata.create_all(engine)
    with Session(engine) as session:
        session.add_all([_Secretive(id=1, label="Carrefour"), _Secretive(id=2, label=None)])
        session.commit()
        raw = session.execute(text("select label from secretive where id = 1")).scalar_one()
        assert raw.startswith("v1:") and "Carrefour" not in raw
        assert session.execute(text("select label from secretive where id = 2")).scalar_one() is None
        session.expire_all()
        assert session.get(_Secretive, 1).label == "Carrefour"


def test_rotate_rows_moves_old_rows_to_current_key(key_file_with_two_keys, tmp_path, monkeypatch):
    path = tmp_path / "data_keys"
    lines = path.read_text(encoding="utf-8").splitlines()
    engine = create_engine("sqlite://")
    _Base.metadata.create_all(engine)
    path.write_text(lines[0] + "\n", encoding="utf-8")  # only k1
    crypto.reset_keys()
    with Session(engine) as session:
        session.add(_Secretive(id=1, label="old"))
        session.commit()
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")  # k1, k2 current
    crypto.reset_keys()
    with Session(engine) as session:
        session.add(_Secretive(id=2, label="new"))
        session.commit()
        assert rotate_rows(session, _Secretive, _Secretive.label) == 1
        session.commit()
        raws = session.execute(select(text("label")).select_from(text("secretive"))).scalars().all()
        assert all(raw.startswith("v1:k2:") for raw in raws)
        session.expire_all()
        assert session.get(_Secretive, 1).label == "old"

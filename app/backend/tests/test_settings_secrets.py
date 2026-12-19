"""Write-only secrets on the administration settings screen (ADR 0023)."""

import json
import logging
from datetime import datetime, timedelta, timezone

import pyotp
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

import api.settings as settings_api
import auth.clock as clock
import database.configuration as configuration
from auth_helpers import ORIGIN, login, make_user

NOW = datetime(2026, 12, 19, 9, 0, tzinfo=timezone.utc)
FAKE_KEY = "sk-test-not-a-real-key-7Qa9"


@pytest.fixture
def frozen(monkeypatch):
    state = {"now": NOW}
    monkeypatch.setattr(clock, "now", lambda: state["now"])
    return state


@pytest.fixture
def app(app_db, monkeypatch):
    import config
    import main

    engine = app_db.kw["bind"]
    configuration.ConfigurationBase.metadata.create_all(engine)
    original = configuration.ConfigurationSession.kw["bind"]
    configuration.ConfigurationSession.configure(bind=engine)
    monkeypatch.setattr(configuration, "configuration_database_ready", True)
    monkeypatch.setattr(settings_api, "TRUSTED_SETTINGS_ORIGINS", (ORIGIN,))
    monkeypatch.setattr(config, "OPENAI_API_KEY", None)
    monkeypatch.setattr(config, "MISTRAL_API_KEY", None)
    yield main.app
    configuration.ConfigurationSession.configure(bind=original)


def _owner(app, app_db, frozen=None):
    secret = make_user(app_db, "owner", now=frozen["now"] if frozen else None)
    client = TestClient(app, headers={"Origin": ORIGIN})
    login(client, "owner", secret, at=frozen["now"] if frozen else None)
    return client, secret


def _setting(payload, key):
    return next(item for item in payload["settings"] if item["key"] == key)


def _stored(app_db, key):
    with app_db() as db:
        return db.execute(text("SELECT value FROM application_settings WHERE key = :k"), {"k": key}).scalar_one()


def test_settings_secret_is_write_only(app, app_db, caplog):
    from services.settings import read_secret

    caplog.set_level(logging.DEBUG)
    client, _ = _owner(app, app_db)

    saved = client.put("/api/settings/OPENAI_API_KEY", json={"value": FAKE_KEY})
    assert saved.status_code == 204 and saved.content == b""

    payload = client.get("/api/settings").json()
    item = _setting(payload, "OPENAI_API_KEY")
    assert item["set"] is True and item["source"] == "app"
    assert item["hint"] == "7Qa9" and item["set_at"]
    assert "value" not in item and FAKE_KEY not in json.dumps(payload)
    assert FAKE_KEY not in json.dumps(_stored(app_db, "OPENAI_API_KEY"))
    assert read_secret("OPENAI_API_KEY") == FAKE_KEY

    bulk = client.put("/api/settings", json={"values": {"OPENAI_API_KEY": "sk-other-value-123456"}})
    assert bulk.status_code == 422 and "sk-other" not in bulk.text
    assert FAKE_KEY not in caplog.text

    cleared = client.put("/api/settings/OPENAI_API_KEY", json={"value": None})
    assert cleared.status_code == 204
    item = _setting(client.get("/api/settings").json(), "OPENAI_API_KEY")
    assert item == {**item, "set": False, "set_at": None, "hint": None, "source": "app"}


def test_short_secret_gets_no_hint(app, app_db):
    client, _ = _owner(app, app_db)
    assert client.put("/api/settings/MISTRAL_API_KEY", json={"value": "short-key"}).status_code == 204
    assert _setting(client.get("/api/settings").json(), "MISTRAL_API_KEY")["hint"] is None


def test_file_secret_overrides_and_locks(app, app_db, monkeypatch):
    import config
    from services.settings import read_secret

    client, _ = _owner(app, app_db)
    assert client.put("/api/settings/OPENAI_API_KEY", json={"value": FAKE_KEY}).status_code == 204
    monkeypatch.setattr(config, "OPENAI_API_KEY", "sk-from-the-server-file-Zz12")

    item = _setting(client.get("/api/settings").json(), "OPENAI_API_KEY")
    assert item["source"] == "file" and item["set"] is True and item["set_at"] is None
    assert read_secret("OPENAI_API_KEY") == "sk-from-the-server-file-Zz12"
    locked = client.put("/api/settings/OPENAI_API_KEY", json={"value": "sk-another-value-0000"})
    assert locked.status_code == 409


def test_unknown_or_plain_setting_cannot_be_put_as_secret(app, app_db):
    client, _ = _owner(app, app_db)
    assert client.put("/api/settings/OPENAI_MODEL", json={"value": "x"}).status_code == 404
    assert client.put("/api/settings/NOPE", json={"value": "x"}).status_code == 404
    too_long = "sk-" + "y" * 20_001
    rejected = client.put("/api/settings/OPENAI_API_KEY", json={"value": too_long})
    assert rejected.status_code == 422 and "yyyy" not in rejected.text
    assert client.put("/api/settings/OPENAI_API_KEY", json={"value": 12345678}).status_code == 422


def test_secret_change_requires_recent_totp(app, app_db, frozen):
    client, secret = _owner(app, app_db, frozen)
    frozen["now"] = NOW + timedelta(minutes=6)
    stale = client.put("/api/settings/OPENAI_API_KEY", json={"value": FAKE_KEY})
    assert stale.status_code == 403 and stale.json()["detail"]["code"] == "totp_required"
    fresh = client.put("/api/settings/OPENAI_API_KEY", json={"value": FAKE_KEY},
                       headers={"X-TOTP-Code": pyotp.TOTP(secret).at(frozen["now"])})
    assert fresh.status_code == 204


def test_secret_change_is_audited(app, app_db):
    client, _ = _owner(app, app_db)
    assert client.put("/api/settings/OPENAI_API_KEY", json={"value": FAKE_KEY}).status_code == 204
    with app_db() as db:
        rows = db.execute(text(
            "SELECT e.detail, u.username FROM auth_event e JOIN app_user u ON u.id = e.user_id "
            "WHERE e.kind = 'setting_secret_changed'"
        )).all()
    assert [tuple(row) for row in rows] == [("OPENAI_API_KEY", "owner")]


def test_member_cannot_read_settings(app, app_db):
    make_user(app_db, "owner")
    member_secret = make_user(app_db, "bob", "member")
    client = TestClient(app, headers={"Origin": ORIGIN})
    login(client, "bob", member_secret)
    assert client.get("/api/settings").status_code == 403
    assert client.put("/api/settings/OPENAI_API_KEY", json={"value": FAKE_KEY}).status_code == 403


def test_upgrade_reencrypts_fernet_secrets(tmp_path, monkeypatch):
    from alembic import command

    import config
    from database.init_db import _alembic_config
    from security.crypto import decrypt

    fernet_key = Fernet.generate_key().decode("ascii")
    monkeypatch.setattr(config, "SETTINGS_ENCRYPTION_KEY", fernet_key)
    legacy = Fernet(fernet_key.encode()).encrypt(json.dumps(FAKE_KEY).encode()).decode()
    engine = create_engine(f"sqlite:///{tmp_path / 'legacy.db'}")
    with engine.begin() as connection:
        command.upgrade(_alembic_config(connection), "20261219_0003")
        configuration.ConfigurationBase.metadata.create_all(connection)
        connection.execute(text("INSERT INTO application_settings (key, value) VALUES ('OPENAI_API_KEY', :v)"),
                           {"v": json.dumps({"encrypted": legacy})})
        connection.execute(text("INSERT INTO application_settings (key, value) VALUES ('OPENAI_MODEL', '\"gpt\"')"))
    with engine.begin() as connection:
        command.upgrade(_alembic_config(connection), "head")
    with engine.connect() as connection:
        stored = json.loads(connection.execute(text(
            "SELECT value FROM application_settings WHERE key = 'OPENAI_API_KEY'")).scalar_one())
        model = connection.execute(text("SELECT value FROM application_settings WHERE key = 'OPENAI_MODEL'")).scalar_one()
    assert set(stored) == {"token", "set_at"}
    assert decrypt(stored["token"], context="application_settings.OPENAI_API_KEY") == FAKE_KEY
    assert json.loads(model) == "gpt"
    with engine.begin() as connection:
        command.downgrade(_alembic_config(connection), "20261219_0003")
        restored = json.loads(connection.execute(text(
            "SELECT value FROM application_settings WHERE key = 'OPENAI_API_KEY'")).scalar_one())
    assert json.loads(Fernet(fernet_key.encode()).decrypt(restored["encrypted"].encode())) == FAKE_KEY
    engine.dispose()


def test_rotation_reencrypts_saved_secrets_under_the_newest_key(app, app_db, tmp_path, monkeypatch):
    import base64
    import os

    from database.rotate_settings_key import rotate_key
    from security import crypto
    from services.settings import read_secret

    configuration.write_settings({"OPENAI_API_KEY": FAKE_KEY})
    old_lines = open(os.environ["DATA_ENCRYPTION_KEY_FILE"], encoding="utf-8").read()
    rotated_file = tmp_path / "rotated_key"
    rotated_file.write_text(old_lines + "next:" + base64.b64encode(os.urandom(32)).decode() + "\n", encoding="utf-8")
    monkeypatch.setenv("DATA_ENCRYPTION_KEY_FILE", str(rotated_file))
    crypto.reset_keys()

    assert read_secret("OPENAI_API_KEY") == FAKE_KEY
    assert rotate_key() == 1
    assert crypto.token_key_id(json.loads(_stored(app_db, "OPENAI_API_KEY"))["token"]) == "next"
    assert read_secret("OPENAI_API_KEY") == FAKE_KEY
    assert rotate_key() == 0

import json

import pytest
from cryptography.fernet import Fernet
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

import api.settings as settings_api
import database.configuration as configuration
import database.init_db as application_database
from runtime_settings import get_setting


@pytest.fixture
def settings_client(monkeypatch):
    test_engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    configuration.ConfigurationBase.metadata.create_all(test_engine)
    original_session_factory = configuration.ConfigurationSession
    original_engine = original_session_factory.kw["bind"]
    configuration.ConfigurationSession.configure(bind=test_engine)
    monkeypatch.setattr(configuration, "configuration_database_ready", True)
    monkeypatch.setattr(configuration, "SETTINGS_ENCRYPTION_KEY", Fernet.generate_key().decode("ascii"))
    monkeypatch.setattr(application_database, "engine", test_engine)
    monkeypatch.setattr(application_database, "ACTIVE_DATABASE_URL", "sqlite://")
    monkeypatch.setattr(settings_api, "TRUSTED_SETTINGS_ORIGINS", ("http://testserver",))

    app = FastAPI()
    app.include_router(settings_api.router)
    with TestClient(app, headers={"Origin": "http://testserver"}) as client:
        yield client, test_engine
    original_session_factory.configure(bind=original_engine)
    test_engine.dispose()


def _setting(payload, key):
    return next(setting for setting in payload["settings"] if setting["key"] == key)


def _stored_value(engine, key):
    with engine.connect() as connection:
        return connection.exec_driver_sql(
            "SELECT value FROM application_settings WHERE key = ?", (key,)
        ).scalar_one()


def test_secret_values_are_encrypted_and_never_returned(settings_client, monkeypatch):
    client, test_engine = settings_client
    monkeypatch.setattr(settings_api, "OPENAI_API_KEY", None)
    monkeypatch.setitem(settings_api.DEFINITIONS_BY_KEY["OPENAI_API_KEY"], "default", None)
    fake_credential = "not-a-real-provider-credential"

    saved = client.put("/api/settings", json={"values": {"OPENAI_API_KEY": fake_credential}})
    assert saved.status_code == 200
    result = _setting(saved.json(), "OPENAI_API_KEY")
    assert result["configured"] is True
    assert "value" not in result
    assert "masked_value" not in result
    assert fake_credential not in json.dumps(saved.json())

    row = _stored_value(test_engine, "OPENAI_API_KEY")
    assert fake_credential not in row
    encrypted_value = row

    preserved = client.put("/api/settings", json={"values": {"OPENAI_API_KEY": ""}})
    assert preserved.status_code == 200
    assert _setting(preserved.json(), "OPENAI_API_KEY")["configured"] is True
    assert _stored_value(test_engine, "OPENAI_API_KEY") == encrypted_value

    cleared = client.put("/api/settings", json={"values": {}, "clear_secrets": ["OPENAI_API_KEY"]})
    assert cleared.status_code == 200
    assert _setting(cleared.json(), "OPENAI_API_KEY")["configured"] is False


def test_nonsecret_settings_apply_live_and_candidate_checks_do_not_save(settings_client, monkeypatch):
    client, test_engine = settings_client
    changed = client.put("/api/settings", json={"values": {"OPENAI_MODEL": "test-live-model"}})
    assert changed.status_code == 200
    assert get_setting("OPENAI_MODEL") == "test-live-model"

    monkeypatch.setattr(settings_api, "_test_connection", lambda provider: (True, "check passed"))
    checked = client.post("/api/settings/test", json={"provider": "llm"})
    assert checked.status_code == 200
    assert checked.json()["success"] is True
    with test_engine.connect() as connection:
        assert connection.exec_driver_sql(
            "SELECT COUNT(*) FROM application_settings"
        ).scalar_one() == 1


def test_settings_mutations_reject_cross_origin_and_validate_custom_urls(settings_client):
    client, _ = settings_client
    blocked = client.put(
        "/api/settings",
        headers={"Origin": "https://attacker.invalid"},
        json={"values": {"OPENAI_MODEL": "unsafe"}},
    )
    assert blocked.status_code == 403

    rejected = client.put("/api/settings", json={"values": {"MARKETAUX_BASE_URL": "http://127.0.0.1:8000"}})
    assert rejected.status_code == 422


def test_settings_mutations_require_a_configured_origin(settings_client):
    client, _ = settings_client
    response = client.put(
        "/api/settings",
        headers={"Origin": "http://attacker.example", "Host": "attacker.example"},
        json={"values": {"OPENAI_MODEL": "unsafe"}},
    )
    assert response.status_code == 403

    missing_origin = client.post(
        "/api/settings/test",
        headers={"Origin": ""},
        json={"provider": "database"},
    )
    assert missing_origin.status_code == 403


def test_settings_database_read_errors_do_not_fall_back(settings_client, monkeypatch):
    from runtime_settings import get_setting

    class UnavailableSession:
        def __enter__(self):
            raise RuntimeError("configuration database is offline")

        def __exit__(self, *_args):
            return None

    monkeypatch.setattr(configuration, "ConfigurationSession", UnavailableSession)
    with pytest.raises(RuntimeError, match="offline"):
        get_setting("OPENAI_MODEL", "environment-fallback")


def test_secret_api_fields_expose_only_configured_state(settings_client):
    client, _ = settings_client
    response = client.get("/api/settings")
    assert response.status_code == 200
    for key in ("DATABASE_URL", "OPENAI_API_KEY"):
        setting = _setting(response.json(), key)
        assert "value" not in setting
        assert "masked_value" not in setting
        assert isinstance(setting["configured"], bool)


def test_startup_persists_compose_environment_settings(settings_client, monkeypatch):
    client, test_engine = settings_client
    environment_settings = (
        {
            "key": "OPENAI_MODEL",
            "label": "OpenAI model",
            "group": "Language model",
            "kind": "string",
            "default": "compose-model",
            "restart": False,
        },
        {
            "key": "OPENAI_API_KEY",
            "label": "OpenAI API key",
            "group": "Language model",
            "kind": "secret",
            "default": "compose-secret",
            "restart": False,
        },
    )
    monkeypatch.setattr(settings_api, "SETTING_DEFINITIONS", environment_settings)
    monkeypatch.setattr(configuration, "configuration_engine", test_engine)
    monkeypatch.setattr(
        application_database, "ACTIVE_DATABASE_URL", application_database.DATABASE_URL
    )
    monkeypatch.delenv("TRADING_PROCESS_ROLE", raising=False)

    application_database.init_database()

    response = client.get("/api/settings")
    assert _setting(response.json(), "OPENAI_MODEL")["value"] == "compose-model"
    secret = _setting(response.json(), "OPENAI_API_KEY")
    assert secret["configured"] is True
    assert "value" not in secret
    assert "compose-secret" not in _stored_value(test_engine, "OPENAI_API_KEY")

    configuration.write_settings({"OPENAI_MODEL": "saved-in-settings"})
    monkeypatch.setattr(
        settings_api,
        "SETTING_DEFINITIONS",
        ({**environment_settings[0], "default": "changed-compose-model"}, environment_settings[1]),
    )
    application_database.init_database()

    assert get_setting("OPENAI_MODEL") == "saved-in-settings"


def test_database_url_is_saved_as_pending_restart_only(settings_client, monkeypatch):
    client, test_engine = settings_client
    requested_urls = []
    create_engine = application_database._create_database_engine
    monkeypatch.setattr(
        application_database,
        "_create_database_engine",
        lambda url: requested_urls.append(url) or create_engine(url),
    )
    response = client.put(
        "/api/settings",
        json={"values": {"DATABASE_URL": "sqlite:///:memory:"}},
    )
    assert response.status_code == 200
    setting = _setting(response.json(), "DATABASE_URL")
    assert setting["pending_restart"] is True
    assert application_database.engine is test_engine

    connection_test = client.post("/api/settings/test", json={"provider": "database"})
    assert connection_test.status_code == 200
    assert connection_test.json()["success"] is True
    assert requested_urls == ["sqlite:///:memory:"]
    assert application_database.engine is test_engine

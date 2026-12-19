import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

import api.settings as settings_api
import database.configuration as configuration
import database.init_db as application_database
from runtime_settings import get_setting
from auth_helpers import as_owner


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
    import config

    monkeypatch.setattr(config, "OPENAI_API_KEY", None)
    monkeypatch.setattr(config, "MISTRAL_API_KEY", None)
    monkeypatch.setattr(application_database, "engine", test_engine)
    monkeypatch.setattr(settings_api, "TRUSTED_SETTINGS_ORIGINS", ("http://testserver",))

    app = as_owner(FastAPI())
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


@pytest.mark.parametrize("secret_key", ("OPENAI_API_KEY", "MISTRAL_API_KEY"))
def test_secret_values_are_encrypted_and_never_returned(settings_client, secret_key):
    client, test_engine = settings_client
    fake_credential = "not-a-real-provider-credential"

    # Secrets are saved one by one (PUT /api/settings/{key}, ADR 0023), never in bulk.
    rejected = client.put("/api/settings", json={"values": {secret_key: fake_credential}})
    assert rejected.status_code == 422 and fake_credential not in rejected.text
    assert client.put("/api/settings", json={"values": {}, "clear_secrets": [secret_key]}).status_code == 422

    configuration.write_settings({secret_key: fake_credential})
    row = _stored_value(test_engine, secret_key)
    assert fake_credential not in row and json.loads(row)["token"].startswith("v1:")

    preserved = client.put("/api/settings", json={"values": {secret_key: ""}})
    assert preserved.status_code == 200
    result = _setting(preserved.json(), secret_key)
    assert result["configured"] is True and result["set"] is True
    assert "value" not in result and fake_credential not in json.dumps(preserved.json())
    assert _stored_value(test_engine, secret_key) == row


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


def test_mistral_provider_and_model_can_be_selected(settings_client):
    client, _ = settings_client
    response = client.put(
        "/api/settings",
        json={"values": {"LLM_PROVIDER": "mistral", "MISTRAL_MODEL": "mistral-test"}},
    )

    assert response.status_code == 200
    assert _setting(response.json(), "LLM_PROVIDER")["value"] == "mistral"
    assert _setting(response.json(), "MISTRAL_MODEL")["value"] == "mistral-test"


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
        json={"provider": "llm"},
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
    for key in ("OPENAI_API_KEY", "MISTRAL_API_KEY"):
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
    import config

    monkeypatch.setattr(config, "OPENAI_API_KEY", "compose-secret")
    monkeypatch.setattr(settings_api, "SETTING_DEFINITIONS", environment_settings)
    monkeypatch.setattr(configuration, "configuration_engine", test_engine)
    monkeypatch.delenv("TRADING_PROCESS_ROLE", raising=False)

    application_database.init_database()

    response = client.get("/api/settings")
    assert _setting(response.json(), "OPENAI_MODEL")["value"] == "compose-model"
    secret = _setting(response.json(), "OPENAI_API_KEY")
    assert secret["configured"] is True and secret["source"] == "file"
    assert "value" not in secret
    with test_engine.connect() as connection:
        # A server-provided secret is read from its variable, never copied into the database.
        assert connection.exec_driver_sql(
            "SELECT COUNT(*) FROM application_settings WHERE key = 'OPENAI_API_KEY'"
        ).scalar_one() == 0

    configuration.write_settings({"OPENAI_MODEL": "saved-in-settings"})
    monkeypatch.setattr(
        settings_api,
        "SETTING_DEFINITIONS",
        ({**environment_settings[0], "default": "changed-compose-model"}, environment_settings[1]),
    )
    application_database.init_database()

    assert get_setting("OPENAI_MODEL") == "saved-in-settings"


def test_settings_expose_only_llm_and_application_keys(settings_client):
    client, _ = settings_client
    payload = client.get("/api/settings").json()
    keys = {setting["key"] for setting in payload["settings"]}
    assert {"LLM_PROVIDER", "OPENAI_MODEL", "OLLAMA_MODEL", "OPENAI_API_KEY", "MISTRAL_MODEL", "MISTRAL_API_KEY"} <= keys
    assert _setting(payload, "LLM_PROVIDER")["options"] == ["openai", "mistral", "ollama"]
    removed = {"DATABASE_URL", "WEBSOCKET_HOST", "WEBSOCKET_PORT", "CONFIG_DATABASE_URL", "MCP_SERVER_REGISTRY"}
    assert not keys & removed


def test_database_connection_test_is_no_longer_offered(settings_client):
    client, _ = settings_client
    assert client.post("/api/settings/test", json={"provider": "database"}).status_code == 422


def test_settings_describe_defaults_units_and_visibility_without_leaking_secrets(settings_client, monkeypatch):
    client, _ = settings_client
    monkeypatch.setitem(settings_api.DEFINITIONS_BY_KEY["OPENAI_API_KEY"], "default", "env-provided-credential")
    payload = client.get("/api/settings").json()

    drawdown = _setting(payload, "SIGNAL_DRAWDOWN")
    assert drawdown["default"] == 0.20
    assert drawdown["unit"] == "percent"
    assert (drawdown["minimum"], drawdown["maximum"]) == (0.05, 0.8)
    assert _setting(payload, "OLLAMA_MODEL")["shown_when"] == {"LLM_PROVIDER": "ollama"}
    assert _setting(payload, "MISTRAL_MODEL")["shown_when"] == {"LLM_PROVIDER": "mistral"}
    assert _setting(payload, "MISTRAL_API_KEY")["shown_when"] == {"LLM_PROVIDER": "mistral"}

    secret = _setting(payload, "OPENAI_API_KEY")
    assert "default" not in secret and "value" not in secret
    assert "env-provided-credential" not in json.dumps(payload)
    assert _setting(payload, "DATA_ENCRYPTION_KEY")["kind"] == "status"
    assert all("pending_restart" not in setting for setting in payload["settings"])


def test_invalid_values_are_rejected_with_the_setting_label(settings_client):
    client, _ = settings_client
    response = client.put("/api/settings", json={"values": {"SIGNAL_SMA_LONG": 0}})
    assert response.status_code == 422
    assert response.json()["detail"] == "Valeur invalide pour « Moyenne longue »."

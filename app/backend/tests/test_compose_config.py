from pathlib import Path
import re


ROOT = Path(__file__).resolve().parents[3]


def _service_block(compose: str, name: str) -> str:
    match = re.search(
        rf"(?ms)^  {re.escape(name)}:\n(.*?)(?=^  [A-Za-z0-9_-]+:\n|^volumes:)",
        compose,
    )
    assert match, f"Compose service {name!r} is missing"
    return match.group(1)


def test_compose_uses_persistent_healthy_postgres_and_opt_in_collector():
    compose = (ROOT / "compose.yaml").read_text()

    database = _service_block(compose, "db")
    assert "image: postgres:" in database
    assert "postgres_data:/var/lib/postgresql/data" in database
    assert "pg_isready" in database
    assert "ports:" not in database
    assert "POSTGRES_PASSWORD_FILE: /run/secrets/postgres_password" in database
    assert "- postgres_password" in database
    example = (ROOT / ".env.example").read_text()
    assert "POSTGRES_PASSWORD_FILE=./secrets/postgres_password" in example

    backend = _service_block(compose, "backend")
    assert "condition: service_healthy" in backend
    assert "DATABASE_HOST: db" in backend
    assert "DATABASE_USER: ${POSTGRES_USER:-trading}" in backend
    assert "DATABASE_PASSWORD_FILE: /run/secrets/postgres_password" in backend
    assert "SETTINGS_ENCRYPTION_KEY_FILE: /run/secrets/settings_encryption_key" in backend
    assert "OPENAI_API_KEY:" not in backend
    assert "ALPHA_VANTAGE_API_KEY:" not in backend
    assert "MARKETAUX_API_TOKEN:" not in backend
    assert "DATABASE_URL:" not in backend
    assert "127.0.0.1:8000:8000" in backend

    collector = _service_block(compose, "collector")
    assert 'profiles: ["collector"]' in collector
    assert "jobs.daily_collection" in collector
    assert "DATABASE_PASSWORD_FILE: /run/secrets/postgres_password" in collector
    assert "SETTINGS_ENCRYPTION_KEY_FILE: /run/secrets/settings_encryption_key" in collector
    assert "- settings_encryption_key" in collector
    assert "DATABASE_URL:" not in collector


def test_compose_provider_environment_is_allowlisted():
    compose = (ROOT / "compose.yaml").read_text()
    assert "env_file:" not in compose

    required_provider_settings = (
        "OPENAI_MODEL",
        "LLM_PROVIDER",
        "USE_OLLAMA",
        "OLLAMA_BASE_URL",
        "OLLAMA_MODEL",
        "SUMMARY_PRICE_HISTORY_DAYS",
        "SUMMARY_NEWS_ARTICLES_PER_SCOPE",
        "HTTP_MAX_ATTEMPTS",
        "HTTP_BACKOFF_SECONDS",
    )
    for service_name in ("backend", "collector"):
        service = _service_block(compose, service_name)
        for setting in required_provider_settings:
            assert f"{setting}:" in service
        assert "OPENAI_API_KEY_FILE:" in service
        assert "SETTINGS_ENCRYPTION_KEY_FILE:" in service
        assert "ALPHA_VANTAGE_API_KEY_FILE:" not in service
        assert "MARKETAUX_API_TOKEN_FILE:" not in service


def test_compose_backend_logs_use_container_writable_path():
    compose = (ROOT / "compose.yaml").read_text()
    backend = _service_block(compose, "backend")

    assert "LOG_DIR: /tmp/trading-back-logs" in backend


def test_frontend_proxies_http_api_and_websocket_to_backend():
    compose = (ROOT / "compose.yaml").read_text()
    nginx = (ROOT / "app" / "frontend" / "nginx.conf").read_text()

    frontend = _service_block(compose, "frontend")
    assert "app/frontend/Dockerfile" in frontend
    assert "127.0.0.1:8080:8080" in frontend
    assert "location /api/" in nginx
    assert "proxy_pass http://backend:8000;" in nginx
    assert "location = /api/ws" in nginx
    assert "proxy_set_header Upgrade $http_upgrade;" in nginx

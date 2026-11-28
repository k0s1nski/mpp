import os
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy.engine import URL

BASE_DIR = Path(__file__).resolve().parent
REPOSITORY_ROOT = (
    Path(os.environ["TRADING_REPOSITORY_ROOT"]).resolve()
    if "TRADING_REPOSITORY_ROOT" in os.environ
    else Path(__file__).resolve().parents[3]
)
load_dotenv(REPOSITORY_ROOT / ".env")


def _read_secret(environment_name: str, file_environment_name: str) -> str | None:
    secret_file = os.getenv(file_environment_name)
    if secret_file:
        # Relative paths (e.g. ./secrets/... in .env) are resolved against the
        # repository root, matching Compose, so the working directory is irrelevant.
        secret_path = Path(secret_file)
        if not secret_path.is_absolute():
            secret_path = REPOSITORY_ROOT / secret_path
        try:
            return secret_path.read_text(encoding="utf-8").rstrip("\r\n")
        except OSError as error:
            raise RuntimeError(
                f"Unable to read secret file configured by {file_environment_name}."
            ) from error
    return os.getenv(environment_name)


if os.getenv("DATABASE_HOST"):
    database_password = _read_secret("DATABASE_PASSWORD", "DATABASE_PASSWORD_FILE")
    if not database_password:
        raise RuntimeError(
            "A non-empty DATABASE_PASSWORD or DATABASE_PASSWORD_FILE is required with DATABASE_HOST."
        )
    DATABASE_URL = URL.create(
        "postgresql+psycopg",
        username=os.getenv("DATABASE_USER"),
        password=database_password,
        host=os.environ["DATABASE_HOST"],
        port=int(os.getenv("DATABASE_PORT", "5432")),
        database=os.getenv("DATABASE_NAME"),
    ).render_as_string(hide_password=False)
else:
    DATABASE_URL = os.getenv(
        "DATABASE_URL", f"sqlite:///{REPOSITORY_ROOT / 'src' / 'stocks.db'}"
    )

# Keep the legacy SQLite location stable even though the Python package now lives
# under app/backend. Existing local databases are intentionally not moved.
# Settings live in this durable bootstrap database so DATABASE_URL can itself be
# changed from the UI without losing access to the pending value on restart.
CONFIG_DATABASE_URL = os.getenv("CONFIG_DATABASE_URL", DATABASE_URL)
SETTINGS_ENCRYPTION_KEY = _read_secret(
    "SETTINGS_ENCRYPTION_KEY", "SETTINGS_ENCRYPTION_KEY_FILE"
)
WEBSOCKET_HOST = os.getenv("WEBSOCKET_HOST", "127.0.0.1")
WEBSOCKET_PORT = int(os.getenv("WEBSOCKET_PORT", 8000))
OPENAI_API_KEY = _read_secret("OPENAI_API_KEY", "OPENAI_API_KEY_FILE")
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
USE_OLLAMA = os.getenv("USE_OLLAMA", "false").lower() == "true"
OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "llama3.2")
configured_llm_provider = os.getenv("LLM_PROVIDER", "ollama" if USE_OLLAMA else "openai").lower()
LLM_PROVIDER = (
    configured_llm_provider
    if configured_llm_provider in {"openai", "ollama"}
    else ("ollama" if USE_OLLAMA else "openai")
)
TRUSTED_SETTINGS_ORIGINS = tuple(
    origin.strip().rstrip("/")
    for origin in os.getenv(
        "TRUSTED_SETTINGS_ORIGINS",
        "http://127.0.0.1:8080,http://localhost:8080,"
        "http://127.0.0.1:5173,http://localhost:5173",
    ).split(",")
    if origin.strip()
)
SUMMARY_PRICE_HISTORY_DAYS = int(os.getenv("SUMMARY_PRICE_HISTORY_DAYS", "14"))
SUMMARY_NEWS_ARTICLES_PER_SCOPE = int(os.getenv("SUMMARY_NEWS_ARTICLES_PER_SCOPE", "5"))
ALPHA_VANTAGE_API_KEY = _read_secret(
    "ALPHA_VANTAGE_API_KEY", "ALPHA_VANTAGE_API_KEY_FILE"
)
MARKET_DATA_PROVIDER = os.getenv("MARKET_DATA_PROVIDER", "alpha_vantage").strip().lower()
MARKETAUX_API_TOKEN = _read_secret("MARKETAUX_API_TOKEN", "MARKETAUX_API_TOKEN_FILE")
MARKETAUX_BASE_URL = os.getenv("MARKETAUX_BASE_URL", "https://api.marketaux.com/v1")
NEWS_PROVIDER = os.getenv("NEWS_PROVIDER", "marketaux").lower()
HTTP_MAX_ATTEMPTS = int(os.getenv("HTTP_MAX_ATTEMPTS", "3"))
HTTP_BACKOFF_SECONDS = float(os.getenv("HTTP_BACKOFF_SECONDS", "1"))
ALPHA_VANTAGE_REQUEST_INTERVAL_SECONDS = float(
    os.getenv("ALPHA_VANTAGE_REQUEST_INTERVAL_SECONDS", "12")
)
MARKETAUX_REQUEST_INTERVAL_SECONDS = float(os.getenv("MARKETAUX_REQUEST_INTERVAL_SECONDS", "1"))
ALPHA_VANTAGE_TIMEOUT_SECONDS = float(os.getenv("ALPHA_VANTAGE_TIMEOUT_SECONDS", "30"))
MARKETAUX_TIMEOUT_SECONDS = float(os.getenv("MARKETAUX_TIMEOUT_SECONDS", "15"))

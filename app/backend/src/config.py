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

SETTINGS_ENCRYPTION_KEY = _read_secret(
    "SETTINGS_ENCRYPTION_KEY", "SETTINGS_ENCRYPTION_KEY_FILE"
)
WEBSOCKET_HOST = os.getenv("WEBSOCKET_HOST", "127.0.0.1")
WEBSOCKET_PORT = int(os.getenv("WEBSOCKET_PORT", 8000))
OPENAI_API_KEY = _read_secret("OPENAI_API_KEY", "OPENAI_API_KEY_FILE")
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
MISTRAL_API_KEY = _read_secret("MISTRAL_API_KEY", "MISTRAL_API_KEY_FILE")
# Enable Banking (ADR 0020): the private key file wins over the one saved in the app (ADR 0023).
ENABLE_BANKING_PRIVATE_KEY = _read_secret("ENABLE_BANKING_PRIVATE_KEY", "ENABLE_BANKING_PRIVATE_KEY_FILE")
ENABLE_BANKING_APP_ID = os.getenv("ENABLE_BANKING_APP_ID", "")
# Public HTTPS address of the app, for the bank's redirect after consent.
PUBLIC_BASE_URL = os.getenv("PUBLIC_BASE_URL", "")
MISTRAL_MODEL = os.getenv("MISTRAL_MODEL", "mistral-small-latest")
USE_OLLAMA = os.getenv("USE_OLLAMA", "false").lower() == "true"
OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "llama3.2")
configured_llm_provider = os.getenv("LLM_PROVIDER", "ollama" if USE_OLLAMA else "openai").lower()
LLM_PROVIDER = (
    configured_llm_provider
    if configured_llm_provider in {"openai", "ollama", "mistral"}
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
# Reverse proxies whose X-Forwarded-* headers are believed (ADR 0021): the
# frontend nginx and the edge nginx. Uvicorn's --forwarded-allow-ips uses it too.
TRUSTED_PROXIES = tuple(
    address.strip()
    for address in os.getenv("TRUSTED_PROXIES", "127.0.0.1").split(",")
    if address.strip()
)


def _addresses(name: str) -> tuple[str, ...]:
    return tuple(item.strip() for item in os.getenv(name, "").split(",") if item.strip())


# Mobile gateway (ADR 0031). Its headers are believed only with this shared secret; without it, or without
# a console host and home networks, no phone can be paired.
GATEWAY_SECRET = _read_secret("GATEWAY_SECRET", "GATEWAY_SECRET_FILE") or ""
# Host names on which a phone may be accepted: the internal address served by the gateway itself.
CONSOLE_HOSTS = _addresses("CONSOLE_HOSTS")
# Networks (CIDR) the owner's own machines are on, and the addresses of the edge proxy.
HOME_NETWORKS = _addresses("HOME_NETWORKS")
EDGE_ADDRESSES = _addresses("EDGE_ADDRESSES")
# Where the app reaches the gateway, home address first, written in the pairing QR code.
MOBILE_URLS = _addresses("MOBILE_URLS")
# Authority that signs the phones' certificates, and the certificate of the one that signed the gateway's.
DEVICE_CA_CERT_FILE = os.getenv("DEVICE_CA_CERT_FILE", "")
DEVICE_CA_KEY_FILE = os.getenv("DEVICE_CA_KEY_FILE", "")
SERVER_CA_CERT_FILE = os.getenv("SERVER_CA_CERT_FILE", "")

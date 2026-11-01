from dotenv import load_dotenv
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
REPOSITORY_ROOT = (
    Path(os.environ["TRADING_REPOSITORY_ROOT"]).resolve()
    if "TRADING_REPOSITORY_ROOT" in os.environ
    else Path(__file__).resolve().parents[3]
)
load_dotenv(REPOSITORY_ROOT / ".env")

# Keep the legacy SQLite location stable even though the Python package now lives
# under app/backend. Existing local databases are intentionally not moved.
DATABASE_URL = os.getenv(
    "DATABASE_URL", f"sqlite:///{REPOSITORY_ROOT / 'src' / 'stocks.db'}"
)
# Settings live in this durable bootstrap database so DATABASE_URL can itself be
# changed from the UI without losing access to the pending value on restart.
CONFIG_DATABASE_URL = os.getenv("CONFIG_DATABASE_URL", DATABASE_URL)
SETTINGS_ENCRYPTION_KEY = os.getenv("SETTINGS_ENCRYPTION_KEY")
WEBSOCKET_HOST = os.getenv("WEBSOCKET_HOST", "127.0.0.1")
WEBSOCKET_PORT = int(os.getenv("WEBSOCKET_PORT", 8000))
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
USE_OLLAMA = os.getenv("USE_OLLAMA", "false").lower() == "true"
OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "llama3.2")
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "ollama" if USE_OLLAMA else "openai").lower()
AZURE_OPENAI_API_KEY = os.getenv("AZURE_OPENAI_API_KEY")
AZURE_OPENAI_ENDPOINT = os.getenv("AZURE_OPENAI_ENDPOINT")
AZURE_OPENAI_DEPLOYMENT = os.getenv("AZURE_OPENAI_DEPLOYMENT")
AZURE_OPENAI_API_VERSION = os.getenv("AZURE_OPENAI_API_VERSION", "2024-10-21")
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
ALPHA_VANTAGE_API_KEY = os.getenv("ALPHA_VANTAGE_API_KEY")
MARKET_DATA_PROVIDER = os.getenv("MARKET_DATA_PROVIDER", "alpha_vantage").strip().lower()
MARKETAUX_API_TOKEN = os.getenv("MARKETAUX_API_TOKEN")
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

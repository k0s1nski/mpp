"""Make the test suite independent of the developer's .env, secrets and cwd.

This module is imported by pytest before any test module, so the environment
is sanitized before ``config`` is first imported.
"""

import os
import tempfile
from pathlib import Path

_ISOLATED_VARIABLES = (
    "DATABASE_URL",
    "CONFIG_DATABASE_URL",
    "DATABASE_HOST",
    "DATABASE_PORT",
    "DATABASE_NAME",
    "DATABASE_USER",
    "DATABASE_PASSWORD",
    "SETTINGS_ENCRYPTION_KEY",
    "NEW_SETTINGS_ENCRYPTION_KEY",
    "OPENAI_API_KEY",
    "ALPHA_VANTAGE_API_KEY",
    "MARKETAUX_API_TOKEN",
    "LLM_PROVIDER",
    "USE_OLLAMA",
    "MARKET_DATA_PROVIDER",
    "NEWS_PROVIDER",
    "TRADING_PROCESS_ROLE",
)

# Never load the repository .env during tests.
os.environ["PYTHON_DOTENV_DISABLED"] = "true"

for _name in list(os.environ):
    if _name in _ISOLATED_VARIABLES or _name.endswith("_FILE"):
        del os.environ[_name]

# Keep any accidental use of the default engine away from the real local database.
_TEST_DATA_DIR = Path(tempfile.mkdtemp(prefix="trading-back-tests-"))
os.environ["DATABASE_URL"] = f"sqlite:///{_TEST_DATA_DIR / 'stocks.db'}"
# Tests deliberately trigger errors; keep them out of the real logs/ folder.
os.environ["LOG_DIR"] = str(_TEST_DATA_DIR / "logs")


import pytest  # noqa: E402  (environment must be sanitized before app imports)


@pytest.fixture(autouse=True)
def _reset_schema_ready_marker():
    """init_database skips schema work once per process; isolate each test."""
    import database.init_db as init_db

    init_db._SCHEMA_READY_URL = None
    yield
    init_db._SCHEMA_READY_URL = None

"""Make the test suite independent of the developer's .env, secrets and cwd.

This module is imported by pytest before any test module, so the environment
is sanitized before ``config`` is first imported.
"""

import base64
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
    "MISTRAL_API_KEY",
    "ALPHA_VANTAGE_API_KEY",
    "MARKETAUX_API_TOKEN",
    "LLM_PROVIDER",
    "USE_OLLAMA",
    "MARKET_DATA_PROVIDER",
    "NEWS_PROVIDER",
    "TRADING_PROCESS_ROLE",
)

# The built-in scheduler (ADR 0025) never starts in tests; tests call its functions directly.
os.environ["SCHEDULER_ENABLED"] = "false"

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
# Throwaway column-encryption and blind-index keys (ADR 0021), fresh per run.
for _variable, _file_name in (
    ("DATA_ENCRYPTION_KEY_FILE", "data_encryption_key"),
    ("DATA_INDEX_KEY_FILE", "data_index_key"),
):
    _key_path = _TEST_DATA_DIR / _file_name
    _key_path.write_text("test:" + base64.b64encode(os.urandom(32)).decode("ascii") + "\n", encoding="utf-8")
    os.environ[_variable] = str(_key_path)


import pytest  # noqa: E402  (environment must be sanitized before app imports)


@pytest.fixture(autouse=True)
def _reset_schema_ready_marker():
    """init_database skips schema work once per process; isolate each test."""
    import database.init_db as init_db

    init_db._SCHEMA_READY_URL = None
    yield
    init_db._SCHEMA_READY_URL = None


@pytest.fixture(autouse=True)
def background_jobs(monkeypatch):
    """Automatic background runs (ADR 0025) are recorded, never run: no network, no thread."""
    import jobs.background as background

    queued: list[str] = []
    monkeypatch.setattr(background, "_submit", lambda key, function: queued.append(key) or True)
    return queued


@pytest.fixture(autouse=True)
def _reset_data_keys():
    """Tests may point the key files elsewhere; never leak cached keys between tests."""
    from security import crypto

    crypto.reset_keys()
    yield
    crypto.reset_keys()


@pytest.fixture
def app_db(tmp_path, monkeypatch):
    """A migrated, empty application database bound to SessionLocal; yields the session factory."""
    from sqlalchemy import create_engine

    import database.init_db as init_db

    engine = create_engine(f"sqlite:///{tmp_path / 'app.db'}", connect_args={"check_same_thread": False})
    init_db.run_migrations(engine)
    original_bind = init_db.SessionLocal.kw["bind"]
    monkeypatch.setattr(init_db, "engine", engine)
    init_db.SessionLocal.configure(bind=engine)
    yield init_db.SessionLocal
    init_db.SessionLocal.configure(bind=original_bind)
    engine.dispose()

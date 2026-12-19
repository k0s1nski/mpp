import json
import os
from pathlib import Path
import subprocess
import sys

from sqlalchemy.engine import make_url


ROOT = Path(__file__).resolve().parents[3]


def test_backend_modules_live_at_the_source_root():
    source_root = ROOT / "app" / "backend" / "src"

    assert (source_root / "main.py").is_file()
    assert (source_root / "config.py").is_file()
    assert (source_root / "api" / "health.py").is_file()
    assert (source_root / "jobs" / "daily_collection.py").is_file()
    assert not (source_root / "trading_back").exists()
    assert not (source_root / "__init__.py").exists()
    assert not (ROOT / "app" / "backend" / "static").exists()
    assert not (ROOT / "app" / "backend" / "templates").exists()


def _read_config_paths(
    repository_root: Path | None, working_dir: Path, *, include_database_url: bool
) -> dict[str, str]:
    environment = {
        "PATH": os.environ.get("PATH", ""),
        "PYTHONPATH": str(ROOT / "app" / "backend" / "src"),
        "PYTHON_DOTENV_DISABLED": "true",
    }
    if repository_root is not None:
        environment["TRADING_REPOSITORY_ROOT"] = str(repository_root)

    output = (
        "import json; from config import DATABASE_URL, REPOSITORY_ROOT; "
        "print(json.dumps({'root': str(REPOSITORY_ROOT), 'database_url': DATABASE_URL}))"
        if include_database_url
        else "import json; from config import REPOSITORY_ROOT; "
        "print(json.dumps({'root': str(REPOSITORY_ROOT)}))"
    )
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            output,
        ],
        cwd=working_dir,
        env=environment,
        check=True,
        capture_output=True,
        text=True,
    )
    return json.loads(result.stdout)


def test_direct_source_root_imports_and_runtime_modules(tmp_path):
    environment = {
        "PATH": os.environ.get("PATH", ""),
        "PYTHONPATH": str(ROOT / "app" / "backend" / "src"),
        "PYTHON_DOTENV_DISABLED": "true",
        "TRADING_REPOSITORY_ROOT": str(tmp_path),
    }
    subprocess.run(
        [
            sys.executable,
            "-c",
            "import main; import jobs.daily_collection; import api.health; "
            "assert main.app.title == 'Trading Back'",
        ],
        cwd=tmp_path,
        env=environment,
        check=True,
        capture_output=True,
        text=True,
    )


def test_host_config_keeps_repository_root(tmp_path):
    paths = _read_config_paths(None, tmp_path, include_database_url=False)

    assert paths["root"] == str(ROOT)


def test_host_default_database_keeps_root_src_location(tmp_path):
    paths = _read_config_paths(None, tmp_path, include_database_url=True)

    assert paths["root"] == str(ROOT)
    assert paths["database_url"] == f"sqlite:///{ROOT / 'src' / 'stocks.db'}"


def test_container_can_set_an_explicit_root_for_dotenv_and_sqlite(tmp_path):
    container_root = tmp_path / "backend"
    container_root.mkdir()

    paths = _read_config_paths(container_root, tmp_path, include_database_url=True)

    assert paths["root"] == str(container_root)
    assert paths["database_url"] == f"sqlite:///{container_root / 'src' / 'stocks.db'}"


def test_secret_files_build_encoded_database_url_and_load_settings_secrets(tmp_path):
    database_password_file = tmp_path / "postgres_password"
    encryption_key_file = tmp_path / "settings_encryption_key"
    openai_key_file = tmp_path / "openai_api_key"
    mistral_key_file = tmp_path / "mistral_api_key"
    database_password_file.write_text("p@ss:/word?%\n", encoding="utf-8")
    encryption_key_file.write_text("encryption-key\n", encoding="utf-8")
    openai_key_file.write_text("provider-key\n", encoding="utf-8")
    mistral_key_file.write_text("mistral-provider-key\n", encoding="utf-8")
    environment = {
        "PATH": os.environ.get("PATH", ""),
        "PYTHONPATH": str(ROOT / "app" / "backend" / "src"),
        "PYTHON_DOTENV_DISABLED": "true",
        "TRADING_REPOSITORY_ROOT": str(tmp_path),
        "DATABASE_HOST": "db",
        "DATABASE_PORT": "5432",
        "DATABASE_USER": "user@host",
        "DATABASE_NAME": "trading",
        "DATABASE_PASSWORD_FILE": str(database_password_file),
        "SETTINGS_ENCRYPTION_KEY_FILE": str(encryption_key_file),
        "OPENAI_API_KEY_FILE": str(openai_key_file),
        "MISTRAL_API_KEY_FILE": str(mistral_key_file),
    }

    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "import json; from config import DATABASE_URL, SETTINGS_ENCRYPTION_KEY, OPENAI_API_KEY, MISTRAL_API_KEY; "
            "print(json.dumps({'database_url': DATABASE_URL, "
            "'encryption_key': SETTINGS_ENCRYPTION_KEY, 'openai_key': OPENAI_API_KEY, "
            "'mistral_key': MISTRAL_API_KEY}))",
        ],
        cwd=tmp_path,
        env=environment,
        check=True,
        capture_output=True,
        text=True,
    )
    values = json.loads(result.stdout)
    database_url = make_url(values["database_url"])

    assert database_url.username == "user@host"
    assert database_url.password == "p@ss:/word?%"
    assert database_url.host == "db"
    assert database_url.database == "trading"
    assert values["encryption_key"] == "encryption-key"
    assert values["openai_key"] == "provider-key"
    assert values["mistral_key"] == "mistral-provider-key"


def test_relative_secret_file_resolves_against_repository_root(tmp_path, monkeypatch):
    import config

    (tmp_path / "secrets").mkdir()
    (tmp_path / "secrets" / "token").write_text("relative-secret\n", encoding="utf-8")
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)
    monkeypatch.setattr(config, "REPOSITORY_ROOT", tmp_path)
    monkeypatch.setenv("EXAMPLE_TOKEN_FILE", "./secrets/token")

    assert config._read_secret("EXAMPLE_TOKEN", "EXAMPLE_TOKEN_FILE") == "relative-secret"


def test_absolute_secret_file_is_used_as_is(tmp_path, monkeypatch):
    import config

    secret = tmp_path / "token"
    secret.write_text("absolute-secret", encoding="utf-8")
    monkeypatch.setattr(config, "REPOSITORY_ROOT", tmp_path / "unused")
    monkeypatch.setenv("EXAMPLE_TOKEN_FILE", str(secret))

    assert config._read_secret("EXAMPLE_TOKEN", "EXAMPLE_TOKEN_FILE") == "absolute-secret"

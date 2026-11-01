import json
import os
from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[3]


def test_backend_modules_live_at_the_source_root():
    source_root = ROOT / "app" / "backend" / "src"

    assert (source_root / "main.py").is_file()
    assert (source_root / "config.py").is_file()
    assert (source_root / "api" / "portfolio.py").is_file()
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
            "import main; import jobs.daily_collection; import api.portfolio; "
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

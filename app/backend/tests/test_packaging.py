"""Every top-level module under src/ must be packaged, or the Docker image cannot import it."""

import tomllib
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]


def test_every_top_level_module_is_packaged():
    config = tomllib.loads((BACKEND / "pyproject.toml").read_text())["tool"]["setuptools"]
    modules = {path.stem for path in (BACKEND / "src").glob("*.py")}
    assert modules <= set(config["py-modules"])
    packages = {path.parent.name for path in (BACKEND / "src").glob("*/__init__.py")}
    prefixes = [pattern.rstrip("*") for pattern in config["packages"]["find"]["include"]]
    assert all(any(package.startswith(prefix) for prefix in prefixes) for package in packages), packages

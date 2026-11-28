"""Live application settings backed by the durable configuration database."""

from typing import Any

from database.configuration import read_setting


def get_setting(key: str, default: Any = None) -> Any:
    return read_setting(key, default)


def has_setting(key: str) -> bool:
    marker = object()
    return read_setting(key, marker) is not marker

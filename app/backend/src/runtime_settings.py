"""Live application settings backed by the durable configuration database."""

import os
from typing import Any

from database.configuration import read_setting


def get_setting(key: str, default: Any = None) -> Any:
    if os.getenv("TRADING_PROCESS_ROLE") == "collector":
        return default
    return read_setting(key, default)


def has_setting(key: str) -> bool:
    if os.getenv("TRADING_PROCESS_ROLE") == "collector":
        return False
    marker = object()
    return read_setting(key, marker) is not marker

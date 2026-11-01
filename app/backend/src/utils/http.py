"""HTTP request helpers for external data providers."""

from __future__ import annotations

import threading
import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any

import requests

from config import (
    ALPHA_VANTAGE_REQUEST_INTERVAL_SECONDS,
    HTTP_BACKOFF_SECONDS,
    HTTP_MAX_ATTEMPTS,
    MARKETAUX_REQUEST_INTERVAL_SECONDS,
)
from runtime_settings import get_setting

_RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}
_rate_limit_lock = threading.Lock()
_last_request_at: dict[str, float] = {}


def _retry_after_seconds(response: requests.Response | None) -> float | None:
    if response is None:
        return None
    value = response.headers.get("Retry-After")
    if not value:
        return None
    try:
        return max(0.0, float(value))
    except ValueError:
        try:
            retry_at = parsedate_to_datetime(value)
            if retry_at.tzinfo is None:
                retry_at = retry_at.replace(tzinfo=timezone.utc)
            return max(0.0, (retry_at - datetime.now(timezone.utc)).total_seconds())
        except (TypeError, ValueError, OverflowError):
            return None


def _wait_for_provider(provider: str, minimum_interval: float) -> None:
    with _rate_limit_lock:
        now = time.monotonic()
        wait = max(0.0, minimum_interval - (now - _last_request_at.get(provider, 0.0)))
        if wait:
            time.sleep(wait)
        _last_request_at[provider] = time.monotonic()


def get_with_retries(
    url: str,
    *,
    params: dict[str, Any],
    timeout: float,
    provider: str,
) -> requests.Response:
    """Perform a rate-limited GET with bounded retries and exponential backoff."""
    intervals = {
        "alpha_vantage": get_setting("ALPHA_VANTAGE_REQUEST_INTERVAL_SECONDS", ALPHA_VANTAGE_REQUEST_INTERVAL_SECONDS),
        "marketaux": get_setting("MARKETAUX_REQUEST_INTERVAL_SECONDS", MARKETAUX_REQUEST_INTERVAL_SECONDS),
    }
    minimum_interval = max(0.0, intervals.get(provider, 0.0))
    attempts = max(1, get_setting("HTTP_MAX_ATTEMPTS", HTTP_MAX_ATTEMPTS))

    for attempt in range(attempts):
        _wait_for_provider(provider, minimum_interval)
        try:
            response = requests.get(url, params=params, timeout=timeout, allow_redirects=False)
        except requests.RequestException as error:
            if attempt == attempts - 1:
                raise
            response = error.response
            delay = _retry_after_seconds(response)
            if delay is None:
                delay = max(0.0, get_setting("HTTP_BACKOFF_SECONDS", HTTP_BACKOFF_SECONDS)) * (2**attempt)
            time.sleep(delay)
            continue

        status_code = getattr(response, "status_code", 200)
        if status_code in _RETRYABLE_STATUS_CODES and attempt < attempts - 1:
            delay = _retry_after_seconds(response)
            if delay is None:
                delay = max(0.0, get_setting("HTTP_BACKOFF_SECONDS", HTTP_BACKOFF_SECONDS)) * (2**attempt)
            time.sleep(delay)
            continue
        response.raise_for_status()
        return response

    raise RuntimeError("HTTP request retry loop exited unexpectedly")


__all__ = ["get_with_retries"]
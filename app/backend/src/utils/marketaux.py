from __future__ import annotations

from typing import Iterable
from urllib.parse import urlparse

import requests

from config import MARKETAUX_API_TOKEN, MARKETAUX_BASE_URL, MARKETAUX_TIMEOUT_SECONDS
from runtime_settings import get_setting
from utils.logger import get_logger
from utils.http import get_with_retries

logger = get_logger("marketaux")


def _normalize_symbols(symbols: str | Iterable[str] | None) -> str | None:
    if symbols is None:
        return None
    if isinstance(symbols, str):
        return symbols.strip()
    cleaned = [str(item).strip() for item in symbols if str(item).strip()]
    return ",".join(cleaned) if cleaned else None


def fetch_marketaux_news(
    symbols: str | Iterable[str] | None = None,
    industries: str | Iterable[str] | None = None,
    *,
    limit: int = 10,
    page: int = 1,
    language: str | None = None,
    country: str | None = None,
    published_after: str | None = None,
    published_before: str | None = None,
) -> dict:
    """Fetch a Marketaux financial-news page while never logging the API token."""
    token = get_setting("MARKETAUX_API_TOKEN", MARKETAUX_API_TOKEN)
    if not token or not token.strip():
        logger.error("MARKETAUX_API_TOKEN is not configured properly.")
        raise RuntimeError("MARKETAUX_API_TOKEN must be set in the environment before fetching Marketaux news.")

    base_url = get_setting("MARKETAUX_BASE_URL", MARKETAUX_BASE_URL)
    parsed_base_url = urlparse(base_url)
    if (
        parsed_base_url.scheme != "https"
        or parsed_base_url.hostname != "api.marketaux.com"
        or parsed_base_url.username
        or parsed_base_url.password
        or parsed_base_url.port not in {None, 443}
    ):
        raise RuntimeError("MARKETAUX_BASE_URL must use the approved Marketaux HTTPS endpoint.")
    url = f"{base_url.rstrip('/')}/news/all"
    normalized_symbols = _normalize_symbols(symbols)
    normalized_industries = _normalize_symbols(industries)
    params: dict[str, str | int] = {
        "api_token": token,
        "limit": max(1, int(limit)),
        "page": max(1, int(page)),
    }
    if normalized_symbols:
        params["symbols"] = normalized_symbols
    if normalized_industries:
        params["industries"] = normalized_industries
    if country:
        params["countries"] = country.strip().upper()
    if language:
        params["language"] = language.strip().lower()
    if published_after:
        params["published_after"] = published_after
    if published_before:
        params["published_before"] = published_before

    logger.info(
        "Requesting Marketaux news for symbols=%s limit=%s page=%s",
        normalized_symbols or "all",
        params["limit"],
        params["page"],
    )

    try:
        response = get_with_retries(
            url,
            params=params,
            timeout=get_setting("MARKETAUX_TIMEOUT_SECONDS", MARKETAUX_TIMEOUT_SECONDS),
            provider="marketaux",
        )
        payload = response.json()
        if not isinstance(payload, dict):
            raise ValueError("Malformed Marketaux response payload.")
        return payload
    except requests.RequestException as exc:
        status_code = exc.response.status_code if exc.response is not None else "unavailable"
        logger.error("Marketaux news request failed for symbols=%s (status=%s; %s)", normalized_symbols or "all", status_code, type(exc).__name__)
        raise RuntimeError("Error fetching Marketaux news") from None
    except ValueError as exc:
        logger.error("Marketaux response decode failed for symbols=%s: %s", normalized_symbols or "all", exc)
        raise


__all__ = ["fetch_marketaux_news"]

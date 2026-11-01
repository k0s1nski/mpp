"""Configuration API with masked secrets and explicit restart boundaries."""

from __future__ import annotations

import asyncio
from ipaddress import ip_address
import json
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlparse

import requests
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.engine import make_url

from config import (
    ALPHA_VANTAGE_API_KEY,
    ALPHA_VANTAGE_REQUEST_INTERVAL_SECONDS,
    ALPHA_VANTAGE_TIMEOUT_SECONDS,
    AZURE_OPENAI_API_KEY,
    AZURE_OPENAI_API_VERSION,
    AZURE_OPENAI_DEPLOYMENT,
    AZURE_OPENAI_ENDPOINT,
    DATABASE_URL,
    HTTP_BACKOFF_SECONDS,
    HTTP_MAX_ATTEMPTS,
    LLM_PROVIDER,
    MARKETAUX_API_TOKEN,
    MARKETAUX_BASE_URL,
    MARKETAUX_REQUEST_INTERVAL_SECONDS,
    MARKETAUX_TIMEOUT_SECONDS,
    MARKET_DATA_PROVIDER,
    NEWS_PROVIDER,
    OLLAMA_BASE_URL,
    OLLAMA_MODEL,
    OPENAI_API_KEY,
    OPENAI_MODEL,
    SUMMARY_NEWS_ARTICLES_PER_SCOPE,
    SUMMARY_PRICE_HISTORY_DAYS,
    SETTINGS_ENCRYPTION_KEY,
    USE_OLLAMA,
    TRUSTED_SETTINGS_ORIGINS,
    WEBSOCKET_HOST,
    WEBSOCKET_PORT,
)
from database.configuration import delete_settings, write_settings
import database.init_db as application_database
from runtime_settings import get_setting

router = APIRouter(prefix="/api/settings", tags=["settings"])

SETTING_DEFINITIONS: tuple[dict[str, Any], ...] = (
    {"key": "DATABASE_URL", "label": "Application database URL", "group": "Database", "kind": "secret", "default": DATABASE_URL, "restart": True, "description": "Pending application database target. It is not used until restart; CONFIG_DATABASE_URL must keep pointing to the durable settings database."},
    {"key": "WEBSOCKET_HOST", "label": "WebSocket host", "group": "Application", "kind": "string", "default": WEBSOCKET_HOST, "restart": True, "description": "Bind address used when starting the backend through its bundled entry point."},
    {"key": "WEBSOCKET_PORT", "label": "WebSocket port", "group": "Application", "kind": "integer", "default": WEBSOCKET_PORT, "restart": True, "minimum": 1, "maximum": 65535, "description": "Bind port used when starting the backend through its bundled entry point."},
    {"key": "LLM_PROVIDER", "label": "LLM provider", "group": "Language model", "kind": "choice", "options": ["openai", "azure_openai", "ollama"], "default": LLM_PROVIDER, "restart": False},
    {"key": "OPENAI_API_KEY", "label": "OpenAI API key", "group": "Language model", "kind": "secret", "default": OPENAI_API_KEY, "restart": False},
    {"key": "OPENAI_MODEL", "label": "OpenAI model", "group": "Language model", "kind": "string", "default": OPENAI_MODEL, "restart": False},
    {"key": "USE_OLLAMA", "label": "Use Ollama (legacy selector)", "group": "Language model", "kind": "boolean", "default": USE_OLLAMA, "restart": False, "description": "Legacy environment compatibility setting. LLM_PROVIDER selects the active provider."},
    {"key": "OLLAMA_BASE_URL", "label": "Ollama base URL", "group": "Language model", "kind": "string", "default": OLLAMA_BASE_URL, "restart": False},
    {"key": "OLLAMA_MODEL", "label": "Ollama model", "group": "Language model", "kind": "string", "default": OLLAMA_MODEL, "restart": False},
    {"key": "AZURE_OPENAI_API_KEY", "label": "Azure OpenAI API key", "group": "Language model", "kind": "secret", "default": AZURE_OPENAI_API_KEY, "restart": False},
    {"key": "AZURE_OPENAI_ENDPOINT", "label": "Azure OpenAI endpoint", "group": "Language model", "kind": "string", "default": AZURE_OPENAI_ENDPOINT, "restart": False},
    {"key": "AZURE_OPENAI_DEPLOYMENT", "label": "Azure OpenAI deployment", "group": "Language model", "kind": "string", "default": AZURE_OPENAI_DEPLOYMENT, "restart": False},
    {"key": "AZURE_OPENAI_API_VERSION", "label": "Azure OpenAI API version", "group": "Language model", "kind": "string", "default": AZURE_OPENAI_API_VERSION, "restart": False},
    {"key": "MARKET_DATA_PROVIDER", "label": "Market data provider", "group": "Market data", "kind": "choice", "options": ["alpha_vantage"], "default": MARKET_DATA_PROVIDER, "restart": False},
    {"key": "ALPHA_VANTAGE_API_KEY", "label": "Alpha Vantage API key", "group": "Market data", "kind": "secret", "default": ALPHA_VANTAGE_API_KEY, "restart": False},
    {"key": "ALPHA_VANTAGE_REQUEST_INTERVAL_SECONDS", "label": "Alpha Vantage request interval (seconds)", "group": "Market data", "kind": "decimal", "default": ALPHA_VANTAGE_REQUEST_INTERVAL_SECONDS, "restart": False, "minimum": 0},
    {"key": "ALPHA_VANTAGE_TIMEOUT_SECONDS", "label": "Alpha Vantage request timeout (seconds)", "group": "Market data", "kind": "decimal", "default": ALPHA_VANTAGE_TIMEOUT_SECONDS, "restart": False, "minimum": 1, "maximum": 120},
    {"key": "NEWS_PROVIDER", "label": "News provider", "group": "News", "kind": "choice", "options": ["marketaux"], "default": NEWS_PROVIDER, "restart": False},
    {"key": "MARKETAUX_API_TOKEN", "label": "Marketaux API token", "group": "News", "kind": "secret", "default": MARKETAUX_API_TOKEN, "restart": False},
    {"key": "MARKETAUX_BASE_URL", "label": "Marketaux base URL", "group": "News", "kind": "string", "default": MARKETAUX_BASE_URL, "restart": False},
    {"key": "MARKETAUX_REQUEST_INTERVAL_SECONDS", "label": "Marketaux request interval (seconds)", "group": "News", "kind": "decimal", "default": MARKETAUX_REQUEST_INTERVAL_SECONDS, "restart": False, "minimum": 0},
    {"key": "MARKETAUX_TIMEOUT_SECONDS", "label": "Marketaux request timeout (seconds)", "group": "News", "kind": "decimal", "default": MARKETAUX_TIMEOUT_SECONDS, "restart": False, "minimum": 1, "maximum": 120},
    {"key": "SUMMARY_PRICE_HISTORY_DAYS", "label": "Summary price-history days", "group": "Summaries", "kind": "integer", "default": SUMMARY_PRICE_HISTORY_DAYS, "restart": False, "minimum": 1},
    {"key": "SUMMARY_NEWS_ARTICLES_PER_SCOPE", "label": "Summary articles per scope", "group": "Summaries", "kind": "integer", "default": SUMMARY_NEWS_ARTICLES_PER_SCOPE, "restart": False, "minimum": 1},
    {"key": "HTTP_MAX_ATTEMPTS", "label": "HTTP maximum attempts", "group": "Network", "kind": "integer", "default": HTTP_MAX_ATTEMPTS, "restart": False, "minimum": 1, "maximum": 10},
    {"key": "HTTP_BACKOFF_SECONDS", "label": "HTTP retry backoff (seconds)", "group": "Network", "kind": "decimal", "default": HTTP_BACKOFF_SECONDS, "restart": False, "minimum": 0},
)
DEFINITIONS_BY_KEY = {item["key"]: item for item in SETTING_DEFINITIONS}


class SettingsUpdate(BaseModel):
    values: dict[str, Any]
    clear_secrets: list[str] = Field(default_factory=list)


class TestRequest(BaseModel):
    provider: Literal["database", "marketaux", "alpha_vantage", "llm"]


def require_same_origin(request: Request) -> None:
    host = request.headers.get("host")
    if not host or "/" in host or "@" in host:
        raise HTTPException(status_code=403, detail="Invalid request host.")
    origin = request.headers.get("origin")
    if not origin:
        raise HTTPException(status_code=403, detail="An approved request origin is required.")

    parsed_origin = urlparse(origin)
    parsed_host = urlparse(f"//{host}")
    allowed_origins = set()
    allowed_hosts = set()
    for configured_origin in TRUSTED_SETTINGS_ORIGINS:
        allowed = urlparse(configured_origin)
        if (
            allowed.scheme not in {"http", "https"}
            or not allowed.hostname
            or allowed.username
            or allowed.password
            or allowed.path
            or allowed.params
            or allowed.query
            or allowed.fragment
        ):
            continue
        allowed_origins.add((allowed.scheme.lower(), allowed.netloc.lower()))
        allowed_hosts.add(allowed.hostname.lower())

    if (
        (parsed_origin.scheme.lower(), parsed_origin.netloc.lower()) not in allowed_origins
        or not parsed_origin.hostname
        or parsed_origin.username
        or parsed_origin.password
    ):
        raise HTTPException(status_code=403, detail="Cross-origin request rejected.")
    if not parsed_host.hostname:
        raise HTTPException(status_code=403, detail="Invalid request host.")

    request_hostname = parsed_host.hostname.lower()
    origin_hostname = parsed_origin.hostname.lower()
    same_loopback = request_hostname == origin_hostname
    try:
        same_loopback = ip_address(request_hostname).is_loopback and ip_address(origin_hostname).is_loopback
    except ValueError:
        same_loopback = same_loopback or (
            request_hostname == "localhost" and origin_hostname == "127.0.0.1"
        ) or (
            request_hostname == "127.0.0.1" and origin_hostname == "localhost"
        )
    if request_hostname not in allowed_hosts and not same_loopback:
        raise HTTPException(status_code=403, detail="Untrusted request host.")


def _coerce_value(key: str, value: Any) -> Any:
    definition = DEFINITIONS_BY_KEY[key]
    kind = definition["kind"]
    try:
        if kind == "boolean":
            if isinstance(value, bool):
                result = value
            elif isinstance(value, str) and value.lower() in {"true", "false"}:
                result = value.lower() == "true"
            else:
                raise ValueError
        elif kind == "integer":
            if isinstance(value, bool):
                raise ValueError
            result = int(value)
        elif kind == "decimal":
            if isinstance(value, bool):
                raise ValueError
            result = float(value)
        elif kind == "choice":
            result = str(value).strip().lower()
            if result not in definition["options"]:
                raise ValueError
        elif kind == "secret":
            if not isinstance(value, str):
                raise ValueError
            result = value.strip()
        else:
            if not isinstance(value, str):
                raise ValueError
            result = value.strip()
            if not result and key != "AZURE_OPENAI_ENDPOINT":
                raise ValueError
        if key == "DATABASE_URL":
            parsed = urlparse(result)
            if parsed.scheme not in {"sqlite", "postgresql", "postgresql+psycopg"}:
                raise ValueError
        if key == "MARKETAUX_BASE_URL":
            parsed = urlparse(result)
            if (
                parsed.scheme != "https"
                or parsed.hostname != "api.marketaux.com"
                or parsed.username
                or parsed.password
                or parsed.port not in {None, 443}
            ):
                raise ValueError
        if key == "AZURE_OPENAI_ENDPOINT":
            parsed = urlparse(result)
            if (
                parsed.scheme != "https"
                or not parsed.hostname
                or not parsed.hostname.endswith(".openai.azure.com")
                or parsed.username
                or parsed.password
                or parsed.port not in {None, 443}
            ):
                raise ValueError
        if key == "OLLAMA_BASE_URL":
            parsed = urlparse(result)
            hostname = parsed.hostname or ""
            local_host = hostname.lower() in {"localhost", "ollama", "host.docker.internal"}
            try:
                from ipaddress import ip_address

                address = ip_address(hostname)
                local_host = address.is_loopback or address.is_private
            except ValueError:
                pass
            if (
                parsed.scheme not in {"http", "https"}
                or not local_host
                or parsed.username
                or parsed.password
                or parsed.port not in {None, 80, 443, 11434}
            ):
                raise ValueError
        if "minimum" in definition and result < definition["minimum"]:
            raise ValueError
        if "maximum" in definition and result > definition["maximum"]:
            raise ValueError
        return result
    except (TypeError, ValueError, OverflowError):
        raise HTTPException(status_code=422, detail=f"Invalid value for {key}.") from None


def _setting_response() -> dict[str, Any]:
    response = []
    for definition in SETTING_DEFINITIONS:
        key = definition["key"]
        value = get_setting(key, definition["default"])
        item = {
            "key": key,
            "label": definition["label"],
            "group": definition["group"],
            "kind": definition["kind"],
            "restart_required": definition["restart"],
            "description": definition.get("description", ""),
            "options": definition.get("options", []),
            "configured": bool(value) if definition["kind"] == "secret" else True,
            "value": None if definition["kind"] == "secret" else value,
            "minimum": definition.get("minimum"),
            "maximum": definition.get("maximum"),
        }
        if definition["kind"] == "secret":
            item.pop("value", None)
            item["configured"] = bool(value)
        if definition["restart"]:
            active_value = {
                "DATABASE_URL": application_database.ACTIVE_DATABASE_URL,
                "WEBSOCKET_HOST": application_database.ACTIVE_WEBSOCKET_HOST or WEBSOCKET_HOST,
                "WEBSOCKET_PORT": application_database.ACTIVE_WEBSOCKET_PORT or WEBSOCKET_PORT,
            }.get(key)
            if key == "DATABASE_URL":
                item["pending_restart"] = bool(value) and str(value) != str(active_value)
            else:
                item["pending_restart"] = value != active_value
        else:
            item["pending_restart"] = False
        response.append(item)

    response.append({
        "key": "CONFIG_DATABASE_URL",
        "label": "Settings bootstrap database URL",
        "group": "Database",
        "kind": "secret",
        "restart_required": True,
        "pending_restart": False,
        "configured": True,
        "description": "Read from the CONFIG_DATABASE_URL process environment variable; intentionally not editable here. Keep this database stable and available so pending settings remain accessible.",
        "options": [],
    })
    response.append({
        "key": "SETTINGS_ENCRYPTION_KEY",
        "label": "Settings encryption key",
        "group": "Database",
        "kind": "secret",
        "restart_required": True,
        "pending_restart": False,
        "configured": bool(SETTINGS_ENCRYPTION_KEY),
        "description": "Provided through the SETTINGS_ENCRYPTION_KEY process environment variable; never stored in the settings database.",
        "options": [],
    })
    return {"settings": response}


@router.get("")
def read_settings() -> dict[str, Any]:
    return _setting_response()


@router.put("", dependencies=[Depends(require_same_origin)])
def update_settings(payload: SettingsUpdate) -> dict[str, Any]:
    updates: dict[str, Any] = {}
    clear_secrets = set(payload.clear_secrets)
    if any(key not in DEFINITIONS_BY_KEY or DEFINITIONS_BY_KEY[key]["kind"] != "secret" for key in clear_secrets):
        raise HTTPException(status_code=422, detail="Invalid secret clear request.")
    for key, value in payload.values.items():
        if key not in DEFINITIONS_BY_KEY:
            raise HTTPException(status_code=422, detail="Unknown setting.")
        definition = DEFINITIONS_BY_KEY[key]
        if definition["kind"] == "secret" and (value is None or value == ""):
            continue
        updates[key] = _coerce_value(key, value)
    try:
        if updates:
            write_settings(updates)
        if clear_secrets:
            delete_settings(clear_secrets)
    except RuntimeError as error:
        raise HTTPException(status_code=503, detail=str(error)) from None
    return _setting_response()


def _test_connection(provider: str) -> tuple[bool, str]:
    try:
        if provider == "database":
            database_url = get_setting("DATABASE_URL", DATABASE_URL)
            parsed_url = make_url(database_url)
            if (
                parsed_url.get_backend_name() == "sqlite"
                and parsed_url.database not in {None, "", ":memory:"}
            ):
                database_path = Path(parsed_url.database)
                if not database_path.exists():
                    return False, "Configured SQLite database file does not exist."
            test_engine = application_database._create_database_engine(database_url)
            try:
                with test_engine.connect() as connection:
                    connection.execute(text("SELECT 1"))
            finally:
                test_engine.dispose()
            return True, "Configured application database connection succeeded."
        if provider == "marketaux":
            token = get_setting("MARKETAUX_API_TOKEN", MARKETAUX_API_TOKEN)
            if not token:
                return False, "Marketaux token is not configured."
            base_url = get_setting("MARKETAUX_BASE_URL", MARKETAUX_BASE_URL)
            parsed_url = urlparse(base_url)
            if (
                parsed_url.scheme != "https"
                or parsed_url.hostname != "api.marketaux.com"
                or parsed_url.username
                or parsed_url.password
                or parsed_url.port not in {None, 443}
            ):
                return False, "Marketaux endpoint is not approved."
            response = requests.get(
                f"{base_url.rstrip('/')}/news/all",
                params={"api_token": token, "limit": 1},
                timeout=(3, 7),
                allow_redirects=False,
                stream=True,
            )
            response.raise_for_status()
            response.close()
            return True, "Marketaux connection succeeded."
        if provider == "alpha_vantage":
            api_key = get_setting("ALPHA_VANTAGE_API_KEY", ALPHA_VANTAGE_API_KEY)
            if not api_key:
                return False, "Alpha Vantage API key is not configured."
            response = requests.get(
                "https://www.alphavantage.co/query",
                params={"function": "GLOBAL_QUOTE", "symbol": "IBM", "apikey": api_key},
                timeout=(3, 7),
                allow_redirects=False,
                stream=True,
            )
            response.raise_for_status()
            content_length = response.headers.get("Content-Length")
            if content_length and int(content_length) > 65536:
                return False, "Alpha Vantage response exceeded the connection-test limit."
            body_bytes = bytearray()
            for chunk in response.iter_content(chunk_size=8192):
                body_bytes.extend(chunk)
                if len(body_bytes) > 65536:
                    return False, "Alpha Vantage response exceeded the connection-test limit."
            response.close()
            body = json.loads(body_bytes)
            if "Error Message" in body or "Note" in body:
                return False, "Alpha Vantage rejected the request or rate limit was reached."
            return True, "Alpha Vantage connection succeeded."
        from utils.llm import get_llm

        async def invoke_with_timeout():
            return await asyncio.wait_for(
                get_llm().ainvoke("Reply with OK."),
                timeout=10,
            )

        asyncio.run(invoke_with_timeout())
        return True, "Selected language model connection succeeded."
    except Exception:
        # Provider exception text can include request URLs, headers, or credentials.
        return False, "Connection failed. Check the saved settings and provider status."


@router.post("/test", dependencies=[Depends(require_same_origin)])
def test_connection(payload: TestRequest) -> dict[str, Any]:
    success, message = _test_connection(payload.provider)
    return {"provider": payload.provider, "success": success, "message": message}


__all__ = ["get_setting", "router"]

"""Configuration API with masked secrets."""

from __future__ import annotations

import asyncio
from ipaddress import ip_address
from typing import Any, Literal
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, HTTPException
from starlette.requests import HTTPConnection
from pydantic import BaseModel, Field

from config import (
    LLM_PROVIDER,
    OLLAMA_BASE_URL,
    OLLAMA_MODEL,
    OPENAI_API_KEY,
    OPENAI_MODEL,
    SETTINGS_ENCRYPTION_KEY,
    TRUSTED_SETTINGS_ORIGINS,
)
from database.configuration import delete_settings, write_settings
from runtime_settings import get_setting

router = APIRouter(prefix="/api/settings", tags=["settings"])

SETTING_DEFINITIONS: tuple[dict[str, Any], ...] = (
    {"key": "LLM_PROVIDER", "label": "LLM provider", "group": "Language model", "kind": "choice", "options": ["openai", "ollama"], "default": LLM_PROVIDER, "restart": False},
    {"key": "OPENAI_API_KEY", "label": "OpenAI API key", "group": "Language model", "kind": "secret", "default": OPENAI_API_KEY, "restart": False},
    {"key": "OPENAI_MODEL", "label": "OpenAI model", "group": "Language model", "kind": "string", "default": OPENAI_MODEL, "restart": False},
    {"key": "OLLAMA_BASE_URL", "label": "Ollama base URL", "group": "Language model", "kind": "string", "default": OLLAMA_BASE_URL, "restart": False},
    {"key": "OLLAMA_MODEL", "label": "Ollama model", "group": "Language model", "kind": "string", "default": OLLAMA_MODEL, "restart": False},
    {"key": "SIGNAL_SMA_LONG", "label": "Moyenne longue (jours)", "group": "Signaux", "kind": "integer", "default": 200, "restart": False, "minimum": 50, "maximum": 400},
    {"key": "SIGNAL_SMA_SHORT", "label": "Moyenne courte (jours)", "group": "Signaux", "kind": "integer", "default": 50, "restart": False, "minimum": 10, "maximum": 200},
    {"key": "SIGNAL_DRAWDOWN", "label": "Baisse depuis le plus haut (fraction)", "group": "Signaux", "kind": "decimal", "default": 0.20, "restart": False, "minimum": 0.05, "maximum": 0.8},
    {"key": "SIGNAL_EXTENSION", "label": "Écart à la moyenne longue (fraction)", "group": "Signaux", "kind": "decimal", "default": 0.30, "restart": False, "minimum": 0.05, "maximum": 2},
    {"key": "SIGNAL_CONCENTRATION", "label": "Poids maximal d'une ligne (fraction)", "group": "Signaux", "kind": "decimal", "default": 0.15, "restart": False, "minimum": 0.01, "maximum": 1},
    {"key": "SIGNAL_EVENT_DAYS", "label": "Fenêtre des événements (jours)", "group": "Signaux", "kind": "integer", "default": 14, "restart": False, "minimum": 1, "maximum": 90},
    {"key": "TAX_RATE_CTO", "label": "Flat tax sur plus-values CTO (fraction)", "group": "Fiscalité", "kind": "decimal", "default": 0.314, "restart": False, "minimum": 0, "maximum": 1, "description": "PFU 31,4 % depuis le 1er janvier 2026 (LFSS 2026)."},
    {"key": "TAX_RATE_EMPLOYEE_SAVINGS", "label": "Prélèvements sociaux PEE (fraction)", "group": "Fiscalité", "kind": "decimal", "default": 0.186, "restart": False, "minimum": 0, "maximum": 1, "description": "18,6 % depuis 2026 ; vérifiez le taux applicable à votre plan."},
)
DEFINITIONS_BY_KEY = {item["key"]: item for item in SETTING_DEFINITIONS}


class SettingsUpdate(BaseModel):
    values: dict[str, Any]
    clear_secrets: list[str] = Field(default_factory=list)


class TestRequest(BaseModel):
    provider: Literal["llm"]


def require_same_origin(request: HTTPConnection) -> None:
    """Reject requests whose Origin is not in TRUSTED_SETTINGS_ORIGINS (not authentication).

    Works for HTTP requests and WebSocket handshakes alike.
    """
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
            if not result:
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
        item["pending_restart"] = False
        response.append(item)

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

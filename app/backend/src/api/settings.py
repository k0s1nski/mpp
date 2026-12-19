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
    MISTRAL_API_KEY,
    MISTRAL_MODEL,
    OLLAMA_BASE_URL,
    OLLAMA_MODEL,
    OPENAI_API_KEY,
    OPENAI_MODEL,
    SETTINGS_ENCRYPTION_KEY,
    TRUSTED_SETTINGS_ORIGINS,
)
from database.configuration import delete_settings, write_settings
from runtime_settings import get_setting

def _require_admin():
    from auth.dependency import require_role

    return require_role("admin")


router = APIRouter(prefix="/api/settings", tags=["settings"], dependencies=[Depends(_require_admin())])

SETTING_DEFINITIONS: tuple[dict[str, Any], ...] = (
    # "unit": "percent" marks a fraction (0.2) the page shows and edits as a percentage (20 %).
    # "shown_when" hides a field unless another setting has the given value.
    {"key": "SIGNAL_SMA_LONG", "label": "Moyenne longue", "group": "Signaux", "kind": "integer", "unit": "days", "default": 200, "restart": False, "minimum": 50, "maximum": 400,
     "description": "Repère de la tendance de fond : un cours au-dessus, avec la moyenne courte en hausse, pousse à acheter ; en dessous, avec la moyenne courte en baisse, pousse à vendre."},
    {"key": "SIGNAL_SMA_SHORT", "label": "Moyenne courte", "group": "Signaux", "kind": "integer", "unit": "days", "default": 50, "restart": False, "minimum": 10, "maximum": 200,
     "description": "Sa pente confirme la tendance mesurée par la moyenne longue."},
    {"key": "SIGNAL_DRAWDOWN", "label": "Baisse depuis le plus haut", "group": "Signaux", "kind": "decimal", "unit": "percent", "default": 0.20, "restart": False, "minimum": 0.05, "maximum": 0.8,
     "description": "Une baisse au moins égale depuis le plus haut sur un an, tendance de fond intacte, pousse à acheter."},
    {"key": "SIGNAL_EXTENSION", "label": "Écart à la moyenne longue", "group": "Signaux", "kind": "decimal", "unit": "percent", "default": 0.30, "restart": False, "minimum": 0.05, "maximum": 2,
     "description": "Un cours au moins autant au-dessus de sa moyenne longue pousse à vendre."},
    {"key": "SIGNAL_CONCENTRATION", "label": "Poids maximal d'une ligne", "group": "Signaux", "kind": "decimal", "unit": "percent", "default": 0.15, "restart": False, "minimum": 0.01, "maximum": 1,
     "description": "Une position qui pèse plus que cela dans le portefeuille pousse à vendre, sauf objectif de poids propre à la valeur."},
    {"key": "SIGNAL_EVENT_DAYS", "label": "Fenêtre des événements", "group": "Signaux", "kind": "integer", "unit": "days", "default": 14, "restart": False, "minimum": 1, "maximum": 90,
     "description": "Les résultats et dividendes prévus dans ce délai apparaissent comme information dans le signal."},
    {"key": "TAX_RATE_CTO", "label": "Flat tax sur les plus-values du CTO", "group": "Fiscalité", "kind": "decimal", "unit": "percent", "default": 0.314, "restart": False, "minimum": 0, "maximum": 1,
     "description": "PFU de 31,4 % depuis le 1er janvier 2026 (LFSS 2026)."},
    {"key": "TAX_RATE_EMPLOYEE_SAVINGS", "label": "Prélèvements sociaux du PEE", "group": "Fiscalité", "kind": "decimal", "unit": "percent", "default": 0.186, "restart": False, "minimum": 0, "maximum": 1,
     "description": "18,6 % depuis 2026 ; vérifiez le taux applicable à votre plan."},
    {"key": "LLM_PROVIDER", "label": "Fournisseur", "group": "Intelligence artificielle", "kind": "choice", "options": ["openai", "mistral", "ollama"], "default": LLM_PROVIDER, "restart": False,
     "description": "Rédige les explications et le résumé de la semaine."},
    {"key": "OPENAI_API_KEY", "label": "Clé d'API OpenAI", "group": "Intelligence artificielle", "kind": "secret", "default": OPENAI_API_KEY, "restart": False,
     "shown_when": {"LLM_PROVIDER": "openai"}},
    {"key": "OPENAI_MODEL", "label": "Modèle OpenAI", "group": "Intelligence artificielle", "kind": "string", "default": OPENAI_MODEL, "restart": False,
     "shown_when": {"LLM_PROVIDER": "openai"}},
    {"key": "MISTRAL_API_KEY", "label": "Clé d'API Mistral", "group": "Intelligence artificielle", "kind": "secret", "default": MISTRAL_API_KEY, "restart": False,
     "shown_when": {"LLM_PROVIDER": "mistral"}},
    {"key": "MISTRAL_MODEL", "label": "Modèle Mistral", "group": "Intelligence artificielle", "kind": "string", "default": MISTRAL_MODEL, "restart": False,
     "shown_when": {"LLM_PROVIDER": "mistral"}},
    {"key": "OLLAMA_BASE_URL", "label": "Adresse du serveur Ollama", "group": "Intelligence artificielle", "kind": "string", "default": OLLAMA_BASE_URL, "restart": False,
     "shown_when": {"LLM_PROVIDER": "ollama"},
     "description": "Un serveur local ou du réseau privé, en http(s), sur le port 80, 443 ou 11434."},
    {"key": "OLLAMA_MODEL", "label": "Modèle Ollama", "group": "Intelligence artificielle", "kind": "string", "default": OLLAMA_MODEL, "restart": False,
     "shown_when": {"LLM_PROVIDER": "ollama"}},
)
DEFINITIONS_BY_KEY = {item["key"]: item for item in SETTING_DEFINITIONS}


class SettingsUpdate(BaseModel):
    values: dict[str, Any]
    clear_secrets: list[str] = Field(default_factory=list)


class TestRequest(BaseModel):
    provider: Literal["llm"]


def require_same_origin(request: HTTPConnection) -> None:
    """Reject requests whose Origin is not in TRUSTED_SETTINGS_ORIGINS (not authentication).

    Works for HTTP requests and WebSocket handshakes alike. Bearer-token requests
    (the mobile app) skip it: no browser attaches that header on its own, so they
    cannot be forged cross-site; ``require_user`` still validates the token.
    """
    if request.headers.get("authorization", "").lower().startswith("bearer "):
        return
    host = request.headers.get("host")
    if not host or "/" in host or "@" in host:
        raise HTTPException(status_code=403, detail="Requête refusée : hôte non reconnu.")
    origin = request.headers.get("origin")
    if not origin:
        raise HTTPException(status_code=403, detail="Requête refusée : origine de la page absente ou non approuvée.")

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
        raise HTTPException(status_code=403, detail="Requête refusée : cette page n'est pas une origine de confiance (TRUSTED_SETTINGS_ORIGINS).")
    if not parsed_host.hostname:
        raise HTTPException(status_code=403, detail="Requête refusée : hôte non reconnu.")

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
        raise HTTPException(status_code=403, detail="Requête refusée : hôte non reconnu.")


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
        raise HTTPException(status_code=422, detail=f"Valeur invalide pour « {DEFINITIONS_BY_KEY[key]['label']} ».") from None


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
            "unit": definition.get("unit"),
            "shown_when": definition.get("shown_when"),
        }
        if definition["kind"] == "secret":
            # Never expose a secret, nor its environment fallback, as a "default".
            item.pop("value", None)
            item["configured"] = bool(value)
        else:
            item["default"] = definition["default"]
        response.append(item)

    response.append({
        "key": "SETTINGS_ENCRYPTION_KEY",
        "label": "Clé de chiffrement des réglages",
        "group": "Sécurité",
        "kind": "status",
        "restart_required": True,
        "configured": bool(SETTINGS_ENCRYPTION_KEY),
        "description": "Fournie par la variable d'environnement SETTINGS_ENCRYPTION_KEY, jamais stockée en base. La changer demande de redémarrer l'API.",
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
        raise HTTPException(status_code=422, detail="Suppression de clé invalide.")
    for key, value in payload.values.items():
        if key not in DEFINITIONS_BY_KEY:
            raise HTTPException(status_code=422, detail="Réglage inconnu.")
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


from typing import Any

from config import (
    LLM_PROVIDER,
    MISTRAL_MODEL,
    OLLAMA_BASE_URL,
    OLLAMA_MODEL,
    OPENAI_MODEL,
)
from runtime_settings import get_setting
from services.settings import read_secret
from langchain_openai import ChatOpenAI
from langchain_mistralai import ChatMistralAI
from langchain_ollama import ChatOllama


# What the model is used for; each usage may name its own model of the provider (ADR 0028).
USAGES = ("assistant", "explanations", "news")


def model_override(usage: str | None) -> str:
    """The model set for ``usage`` in the settings, or "" to use the provider's default model."""
    if usage is None:
        return ""
    if usage not in USAGES:
        raise ValueError(f"Unknown language model usage: {usage}")
    value = get_setting(f"LLM_MODEL_{usage.upper()}", "")
    return value.strip() if isinstance(value, str) else ""


def get_llm_details(usage: str | None = None) -> tuple[Any, str, str]:
    """Build the configured chat model and return its provider metadata.

    ``usage`` (assistant, explanations, news) picks that usage's model when one is set;
    the provider, keys and address stay the same for every usage.
    """
    # LLM_PROVIDER is seeded into the settings database; the environment value
    # (which already honors the legacy USE_OLLAMA env fallback) is the default.
    provider = get_setting("LLM_PROVIDER", LLM_PROVIDER)
    override = model_override(usage)
    if provider == "ollama":
        base_url = get_setting("OLLAMA_BASE_URL", OLLAMA_BASE_URL)
        model_name = override or get_setting("OLLAMA_MODEL", OLLAMA_MODEL)
        return ChatOllama(
            base_url=base_url,
            model=model_name,
        ), "ollama", model_name
    if provider == "mistral":
        api_key = read_secret("MISTRAL_API_KEY")
        model_name = override or get_setting("MISTRAL_MODEL", MISTRAL_MODEL)
        if not api_key:
            raise RuntimeError("MISTRAL_API_KEY must be configured when LLM_PROVIDER is mistral.")
        return ChatMistralAI(
            api_key=api_key,
            model=model_name,
        ), "mistral", model_name
    if provider != "openai":
        raise RuntimeError("LLM_PROVIDER must be 'openai', 'ollama', or 'mistral'.")
    api_key = read_secret("OPENAI_API_KEY")
    model_name = override or get_setting("OPENAI_MODEL", OPENAI_MODEL)
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY must be configured when LLM_PROVIDER is openai.")
    return ChatOpenAI(
        api_key=api_key,
        model=model_name,
    ), "openai", model_name


def get_llm(usage: str | None = None):
    """Get the configured chat model (for ``usage`` when given)."""
    return get_llm_details(usage)[0]


def message_text(response: Any) -> str:
    """Text of a chat model reply (string content or a list of content parts)."""
    content = getattr(response, "content", response)
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(part.get("text", "") if isinstance(part, dict) else str(part) for part in content)
    return ""


def parse_json_answer(text: str) -> Any:
    """Parse a JSON answer, accepting a Markdown code fence around it."""
    import json

    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.split("\n", 1)[1] if "\n" in cleaned else ""
        cleaned = cleaned.rsplit("```", 1)[0]
    return json.loads(cleaned)

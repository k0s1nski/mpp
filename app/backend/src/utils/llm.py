
from typing import Any

from config import (
    AZURE_OPENAI_API_KEY,
    AZURE_OPENAI_API_VERSION,
    AZURE_OPENAI_DEPLOYMENT,
    AZURE_OPENAI_ENDPOINT,
    LLM_PROVIDER,
    OLLAMA_BASE_URL,
    OLLAMA_MODEL,
    OPENAI_API_KEY,
    OPENAI_MODEL,
    USE_OLLAMA,
)
from runtime_settings import get_setting, has_setting
from langchain_openai import AzureChatOpenAI, ChatOpenAI
from langchain_ollama import ChatOllama


def get_llm_details() -> tuple[Any, str, str]:
    """Build the configured chat model and return its provider metadata."""
    persisted_provider = get_setting("LLM_PROVIDER")
    if persisted_provider is not None:
        provider = persisted_provider
    elif has_setting("USE_OLLAMA"):
        provider = "ollama" if get_setting("USE_OLLAMA", USE_OLLAMA) else "openai"
    else:
        provider = LLM_PROVIDER
    if provider == "ollama":
        base_url = get_setting("OLLAMA_BASE_URL", OLLAMA_BASE_URL)
        model_name = get_setting("OLLAMA_MODEL", OLLAMA_MODEL)
        return ChatOllama(
            base_url=base_url,
            model=model_name,
        ), "ollama", model_name
    if provider == "azure_openai":
        azure_key = get_setting("AZURE_OPENAI_API_KEY", AZURE_OPENAI_API_KEY)
        azure_endpoint = get_setting("AZURE_OPENAI_ENDPOINT", AZURE_OPENAI_ENDPOINT)
        azure_deployment = get_setting("AZURE_OPENAI_DEPLOYMENT", AZURE_OPENAI_DEPLOYMENT)
        missing = [
            setting
            for setting, value in (
                ("AZURE_OPENAI_API_KEY", azure_key),
                ("AZURE_OPENAI_ENDPOINT", azure_endpoint),
                ("AZURE_OPENAI_DEPLOYMENT", azure_deployment),
            )
            if not value
        ]
        if missing:
            raise RuntimeError(f"Missing Azure OpenAI settings: {', '.join(missing)}")
        return AzureChatOpenAI(
            api_key=azure_key,
            azure_endpoint=azure_endpoint,
            azure_deployment=azure_deployment,
            api_version=get_setting("AZURE_OPENAI_API_VERSION", AZURE_OPENAI_API_VERSION),
        ), "azure_openai", azure_deployment
    if provider != "openai":
        raise RuntimeError("LLM_PROVIDER must be 'ollama', 'azure_openai', or 'openai'.")
    api_key = get_setting("OPENAI_API_KEY", OPENAI_API_KEY)
    model_name = get_setting("OPENAI_MODEL", OPENAI_MODEL)
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY must be set in the environment or .env when USE_OLLAMA is false.")
    return ChatOpenAI(
        api_key=api_key,
        model=model_name,
    ), "openai", model_name


def get_llm():
    """Get the configured chat model."""
    return get_llm_details()[0]

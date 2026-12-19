

import config
import pytest

from utils import llm


def test_get_llm_details_returns_ollama_metadata(monkeypatch):
    monkeypatch.setattr(llm, "LLM_PROVIDER", "ollama")
    monkeypatch.setattr(llm, "OLLAMA_MODEL", "local-summary-model")
    monkeypatch.setattr(llm, "ChatOllama", lambda **kwargs: kwargs)

    model, provider, model_name = llm.get_llm_details()

    assert model == {"base_url": llm.OLLAMA_BASE_URL, "model": "local-summary-model"}
    assert (provider, model_name) == ("ollama", "local-summary-model")


def test_get_llm_details_preserves_standard_openai(monkeypatch):
    monkeypatch.setattr(llm, "LLM_PROVIDER", "openai")
    monkeypatch.setattr(config, "OPENAI_API_KEY", "test-key")
    monkeypatch.setattr(llm, "OPENAI_MODEL", "gpt-test")
    monkeypatch.setattr(llm, "ChatOpenAI", lambda **kwargs: kwargs)

    model, provider, model_name = llm.get_llm_details()

    assert model == {"api_key": "test-key", "model": "gpt-test"}
    assert (provider, model_name) == ("openai", "gpt-test")


def test_get_llm_details_builds_mistral_model(monkeypatch):
    monkeypatch.setattr(llm, "LLM_PROVIDER", "mistral")
    monkeypatch.setattr(config, "MISTRAL_API_KEY", "test-key")
    monkeypatch.setattr(llm, "MISTRAL_MODEL", "mistral-test")
    monkeypatch.setattr(llm, "ChatMistralAI", lambda **kwargs: kwargs)

    model, provider, model_name = llm.get_llm_details()

    assert model == {"api_key": "test-key", "model": "mistral-test"}
    assert (provider, model_name) == ("mistral", "mistral-test")


def test_langchain_mistral_adapter_accepts_api_key_and_model():
    model = llm.ChatMistralAI(api_key="test-key", model="mistral-test")

    assert isinstance(model, llm.ChatMistralAI)


def test_get_llm_details_requires_mistral_api_key(monkeypatch):
    monkeypatch.setattr(llm, "LLM_PROVIDER", "mistral")
    monkeypatch.setattr(config, "MISTRAL_API_KEY", None)
    monkeypatch.setattr(llm, "get_setting", lambda key, default: default)

    with pytest.raises(RuntimeError, match="MISTRAL_API_KEY must be configured"):
        llm.get_llm_details()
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
    monkeypatch.setattr(llm, "OPENAI_API_KEY", "test-key")
    monkeypatch.setattr(llm, "OPENAI_MODEL", "gpt-test")
    monkeypatch.setattr(llm, "ChatOpenAI", lambda **kwargs: kwargs)

    model, provider, model_name = llm.get_llm_details()

    assert model == {"api_key": "test-key", "model": "gpt-test"}
    assert (provider, model_name) == ("openai", "gpt-test")
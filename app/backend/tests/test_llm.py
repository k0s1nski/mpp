import pytest

from utils import llm


def test_get_llm_details_returns_ollama_metadata(monkeypatch):
    monkeypatch.setattr(llm, "LLM_PROVIDER", "ollama")
    monkeypatch.setattr(llm, "OLLAMA_MODEL", "local-summary-model")
    monkeypatch.setattr(llm, "ChatOllama", lambda **kwargs: kwargs)

    model, provider, model_name = llm.get_llm_details()

    assert model == {"base_url": llm.OLLAMA_BASE_URL, "model": "local-summary-model"}
    assert (provider, model_name) == ("ollama", "local-summary-model")


def test_get_llm_details_configures_azure_openai(monkeypatch):
    monkeypatch.setattr(llm, "LLM_PROVIDER", "azure_openai")
    monkeypatch.setattr(llm, "AZURE_OPENAI_API_KEY", "test-key")
    monkeypatch.setattr(llm, "AZURE_OPENAI_ENDPOINT", "https://azure.example.test")
    monkeypatch.setattr(llm, "AZURE_OPENAI_DEPLOYMENT", "summary-deployment")
    monkeypatch.setattr(llm, "AzureChatOpenAI", lambda **kwargs: kwargs)

    model, provider, model_name = llm.get_llm_details()

    assert model["azure_deployment"] == "summary-deployment"
    assert model["azure_endpoint"] == "https://azure.example.test"
    assert (provider, model_name) == ("azure_openai", "summary-deployment")


def test_get_llm_details_rejects_incomplete_azure_settings(monkeypatch):
    monkeypatch.setattr(llm, "LLM_PROVIDER", "azure_openai")
    monkeypatch.setattr(llm, "AZURE_OPENAI_API_KEY", None)
    monkeypatch.setattr(llm, "AZURE_OPENAI_ENDPOINT", None)
    monkeypatch.setattr(llm, "AZURE_OPENAI_DEPLOYMENT", None)

    with pytest.raises(RuntimeError, match="AZURE_OPENAI_API_KEY"):
        llm.get_llm_details()


def test_get_llm_details_preserves_standard_openai(monkeypatch):
    monkeypatch.setattr(llm, "LLM_PROVIDER", "openai")
    monkeypatch.setattr(llm, "OPENAI_API_KEY", "test-key")
    monkeypatch.setattr(llm, "OPENAI_MODEL", "gpt-test")
    monkeypatch.setattr(llm, "ChatOpenAI", lambda **kwargs: kwargs)

    model, provider, model_name = llm.get_llm_details()

    assert model == {"api_key": "test-key", "model": "gpt-test"}
    assert (provider, model_name) == ("openai", "gpt-test")
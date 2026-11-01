import logging
import pytest
import requests
from utils.marketaux import fetch_marketaux_news


class DummyResponse:
    def __init__(self, payload):
        self._payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return self._payload


def test_fetch_marketaux_news_includes_token_and_redacts_logs(monkeypatch, caplog):
    sample_payload = {
        "data": [
            {
                "uuid": "abc-123",
                "title": "ACME beats expectations",
                "description": "Revenue rises with stronger hardware demand.",
                "snippet": "ACME reports strong results.",
                "url": "https://example.com/acme-beats",
                "source": "Example Wire",
                "published_at": "2026-05-28T10:00:00Z",
                "entities": [{"symbol": "ACME"}],
                "keywords": ["ACME", "earnings"],
            }
        ],
        "meta": {"found": 1, "returned": 1, "limit": 1, "page": 1},
    }

    def fake_get(url, params=None, timeout=None, allow_redirects=True):
        assert allow_redirects is False
        assert url == "https://api.marketaux.com/v1/news/all"
        assert params["api_token"] == "unit-test-marketaux-token"
        assert params["symbols"] == "ACME"
        assert params["limit"] == 1
        return DummyResponse(sample_payload)

    monkeypatch.setattr(requests, "get", fake_get)
    monkeypatch.setattr("utils.marketaux.MARKETAUX_API_TOKEN", "unit-test-marketaux-token")

    with caplog.at_level(logging.INFO):
        result = fetch_marketaux_news(symbols="ACME", limit=1)

    assert result["meta"]["returned"] == 1
    assert "unit-test-marketaux-token" not in caplog.text
    assert result["data"][0]["title"] == "ACME beats expectations"


def test_fetch_marketaux_news_requires_token(monkeypatch):
    monkeypatch.setattr("utils.marketaux.MARKETAUX_API_TOKEN", None)
    with pytest.raises(RuntimeError, match="MARKETAUX_API_TOKEN"):
        fetch_marketaux_news(symbols="ACME")


def test_fetch_marketaux_news_accepts_industry_filter(monkeypatch):
    def fake_get(_url, params=None, timeout=None, allow_redirects=True):
        assert allow_redirects is False
        assert params["industries"] == "Technology,Industrials"
        return DummyResponse({"data": []})

    monkeypatch.setattr(requests, "get", fake_get)
    monkeypatch.setattr("utils.marketaux.MARKETAUX_API_TOKEN", "unit-test-marketaux-token")

    assert fetch_marketaux_news(industries=["Technology", "Industrials"])["data"] == []

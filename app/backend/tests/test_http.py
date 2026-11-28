import requests
from fastapi.testclient import TestClient

from utils import http
from main import app


class DummyResponse:
    def __init__(self, status_code, headers=None):
        self.status_code = status_code
        self.headers = headers or {}

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(response=self)


def test_root_is_api_only_and_frontend_http_route_remains_available():
    client = TestClient(app)

    root_response = client.get("/")
    assert root_response.status_code == 200
    assert root_response.json() == {"service": "Trading Back API"}
    assert "text/html" not in root_response.headers["content-type"]

    health_response = client.get("/api/health")
    assert health_response.status_code == 200
    assert health_response.json()["status"] == "ok"

    route_paths = {route.path for route in app.routes}
    assert "/api/ws" in route_paths
    assert "/api/portfolio" in route_paths
    assert "/run-agent" in route_paths


def test_get_with_retries_honors_retry_after(monkeypatch):
    responses = [DummyResponse(429, {"Retry-After": "2"}), DummyResponse(200)]
    waits = []

    monkeypatch.setattr(http, "HTTP_MAX_ATTEMPTS", 3)
    monkeypatch.setattr(http, "MARKETAUX_REQUEST_INTERVAL_SECONDS", 0)
    monkeypatch.setattr(http, "_wait_for_provider", lambda *_args: None)
    monkeypatch.setattr(http.time, "sleep", waits.append)
    monkeypatch.setattr(http.requests, "get", lambda *_args, **_kwargs: responses.pop(0))

    response = http.get_with_retries(
        "https://provider.test", params={}, timeout=1, provider="marketaux"
    )

    assert response.status_code == 200
    assert waits == [2.0]


def test_get_with_retries_raises_after_max_attempts(monkeypatch):
    monkeypatch.setattr(http, "HTTP_MAX_ATTEMPTS", 2)
    monkeypatch.setattr(http, "MARKETAUX_REQUEST_INTERVAL_SECONDS", 0)
    monkeypatch.setattr(http, "_wait_for_provider", lambda *_args: None)
    monkeypatch.setattr(http.time, "sleep", lambda _delay: None)
    monkeypatch.setattr(http.requests, "get", lambda *_args, **_kwargs: DummyResponse(503))

    try:
        http.get_with_retries(
            "https://provider.test", params={}, timeout=1, provider="marketaux"
        )
    except requests.HTTPError as error:
        assert error.response.status_code == 503
    else:
        raise AssertionError("expected the final HTTP error to be raised")


def test_get_with_retries_does_not_retry_permanent_client_errors(monkeypatch):
    requests_made = []
    monkeypatch.setattr(http, "HTTP_MAX_ATTEMPTS", 3)
    monkeypatch.setattr(http, "MARKETAUX_REQUEST_INTERVAL_SECONDS", 0)
    monkeypatch.setattr(http, "_wait_for_provider", lambda *_args: None)

    def fake_get(*_args, **_kwargs):
        requests_made.append(True)
        return DummyResponse(400)

    monkeypatch.setattr(http.requests, "get", fake_get)

    try:
        http.get_with_retries(
            "https://provider.test", params={}, timeout=1, provider="marketaux"
        )
    except requests.HTTPError as error:
        assert error.response.status_code == 400
    else:
        raise AssertionError("expected the permanent HTTP error to be raised")

    assert len(requests_made) == 1

def test_startup_initializes_database_and_fails_closed(monkeypatch):
    import pytest
    from fastapi.testclient import TestClient

    import main

    calls = []
    monkeypatch.setattr(main, "init_database", lambda: calls.append("init"))
    with TestClient(main.app):
        pass
    assert calls == ["init"]

    def fail():
        raise RuntimeError("postgresql://user:secret@db/app")

    monkeypatch.setattr(main, "init_database", fail)
    with pytest.raises(RuntimeError):
        with TestClient(main.app):
            pass

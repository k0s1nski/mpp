from fastapi.testclient import TestClient

from main import app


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
    assert "/api/settings" in route_paths
    assert "/api/ws" not in route_paths
    assert "/run-agent" not in route_paths
    assert not any(path.startswith("/api/settings/mcp") for path in route_paths)


def test_health_ok():
    response = TestClient(app).get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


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

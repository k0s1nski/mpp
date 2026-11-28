from fastapi.testclient import TestClient

import api.agent_runs as agent_runs
from main import app


class ImmediateExecutor:
    def submit(self, function, *args):
        function(*args)


class DeferredExecutor:
    def __init__(self):
        self.calls = []

    def submit(self, function, *args):
        self.calls.append((function, args))


def _client(monkeypatch, executor, workflow=lambda: True):
    monkeypatch.setattr(agent_runs, "_tasks", {})
    monkeypatch.setattr(agent_runs, "_executor", executor)
    monkeypatch.setattr(agent_runs, "update_stocks_workflow", workflow)
    return TestClient(app)


def test_run_agent_is_queued_and_reports_success(monkeypatch):
    client = _client(monkeypatch, ImmediateExecutor())

    response = client.post("/api/run-agent")

    assert response.status_code == 202
    task_id = response.json()["task_id"]
    status_response = client.get(f"/api/run-agent/{task_id}")
    assert status_response.json() == {"task_id": task_id, "status": "succeeded", "error": None}


def test_legacy_path_starts_the_same_run(monkeypatch):
    client = _client(monkeypatch, ImmediateExecutor())

    response = client.post("/run-agent")

    assert response.status_code == 202
    assert client.get(f"/api/run-agent/{response.json()['task_id']}").json()["status"] == "succeeded"


def test_concurrent_run_is_rejected(monkeypatch):
    client = _client(monkeypatch, DeferredExecutor())

    assert client.post("/api/run-agent").status_code == 202
    assert client.post("/api/run-agent").status_code == 409


def test_failure_does_not_leak_exception_text(monkeypatch):
    def explode():
        raise RuntimeError("postgresql://user:secret@db/app")

    client = _client(monkeypatch, ImmediateExecutor(), explode)

    task_id = client.post("/api/run-agent").json()["task_id"]
    body = client.get(f"/api/run-agent/{task_id}").json()

    assert body["status"] == "failed"
    assert "secret" not in body["error"]
    assert task_id in body["error"]


def test_unknown_run_returns_404(monkeypatch):
    client = _client(monkeypatch, ImmediateExecutor())

    assert client.get("/api/run-agent/missing").status_code == 404

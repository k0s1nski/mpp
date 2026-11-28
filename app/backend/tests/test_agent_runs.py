import pytest
from fastapi.testclient import TestClient

import api.agent_runs as agent_runs
import api.settings as settings_api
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
    monkeypatch.setattr(settings_api, "TRUSTED_SETTINGS_ORIGINS", ("http://testserver",))
    return TestClient(app, headers={"Origin": "http://testserver"})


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


def test_cross_origin_and_missing_origin_are_rejected(monkeypatch):
    client = _client(monkeypatch, ImmediateExecutor(), lambda: pytest.fail("must not run"))

    for path in ("/api/run-agent", "/run-agent"):
        assert client.post(path, headers={"Origin": "https://evil.example"}).status_code == 403
    bare = TestClient(app)
    assert bare.post("/api/run-agent").status_code == 403
    assert agent_runs._tasks == {}


def test_running_task_blocks_new_runs_and_failed_submit_is_cleaned_up(monkeypatch):
    import threading

    release = threading.Event()
    started = threading.Event()

    def slow_workflow():
        started.set()
        release.wait(5)
        return False

    class ThreadExecutor:
        def submit(self, function, *args):
            threading.Thread(target=function, args=args, daemon=True).start()

    client = _client(monkeypatch, ThreadExecutor(), slow_workflow)
    task_id = client.post("/api/run-agent").json()["task_id"]
    assert started.wait(5)
    assert client.get(f"/api/run-agent/{task_id}").json()["status"] == "running"
    assert client.post("/api/run-agent").status_code == 409
    release.set()
    for _ in range(100):
        body = client.get(f"/api/run-agent/{task_id}").json()
        if body["status"] == "failed":
            break
        threading.Event().wait(0.02)
    assert body["status"] == "failed" and task_id in body["error"]

    class BrokenExecutor:
        def submit(self, *_args):
            raise RuntimeError("executor shut down")

    monkeypatch.setattr(agent_runs, "_executor", BrokenExecutor())
    with pytest.raises(RuntimeError):
        client.post("/api/run-agent")
    assert all(task["status"] in agent_runs._FINISHED for task in agent_runs._tasks.values())


def test_finished_tasks_are_pruned_by_age_and_count(monkeypatch):
    monkeypatch.setattr(agent_runs, "_tasks", {
        "old": {"task_id": "old", "status": "succeeded", "error": None, "updated_at": 0.0},
        "active": {"task_id": "active", "status": "running", "error": None, "updated_at": 0.0},
        **{
            f"t{index}": {"task_id": f"t{index}", "status": "failed", "error": "x", "updated_at": 10_000.0 + index}
            for index in range(3)
        },
    })
    monkeypatch.setattr(agent_runs, "_MAX_RETAINED_TASKS", 2)

    agent_runs._prune_tasks(now=10_000.0 + agent_runs._TASK_RETENTION_SECONDS - 1)

    assert set(agent_runs._tasks) == {"active", "t1", "t2"}

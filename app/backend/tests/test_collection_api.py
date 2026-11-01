from datetime import date

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import api.collection as collection_api
from database.init_db import get_session
from models.stocks import Base, PurchaseLot, Stock


class ImmediateExecutor:
    def submit(self, function, *args):
        function(*args)


def _client_with_stock():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine, expire_on_commit=False)
    with session_factory() as session:
        stock = Stock(name="Example", ticker="EXM", exchange="NYSE", currency="USD")
        session.add(stock)
        session.commit()
        session.add(
            PurchaseLot(
                stock_id=stock.id,
                purchase_date=date(2025, 1, 1),
                purchase_price=10,
                quantity=1,
            )
        )
        session.commit()
        stock_id = stock.id

    app = FastAPI()

    def override_session():
        session = session_factory()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_session] = override_session
    app.include_router(collection_api.router)
    return TestClient(app), stock_id, engine


def test_manual_collection_accepts_optional_stock_and_exposes_task_status(monkeypatch):
    client, _stock_id, engine = _client_with_stock()
    monkeypatch.setattr(collection_api, "_executor", ImmediateExecutor())
    received_ids = []
    monkeypatch.setattr(
        collection_api,
        "run_collection",
        lambda stock_id: received_ids.append(stock_id)
        or {
            "success": True,
            "prices": {"stocks_processed": 1, "rows_saved": 2, "errors": 0},
            "news_sync": True,
            "summaries": {"generated": 1, "errors": 0},
        },
    )

    response = client.post("/api/collection/run")
    null_response = client.post("/api/collection/run", json=None)

    assert response.status_code == 202
    assert null_response.status_code == 202
    queued = response.json()
    assert queued["status"] == "queued"
    assert isinstance(queued["task_id"], str)
    assert received_ids == [None, None]

    task = client.get(f"/api/collection/run/{queued['task_id']}")
    assert task.status_code == 200
    assert task.json() == {
        "task_id": queued["task_id"],
        "status": "succeeded",
        "result": {
            "success": True,
            "prices": {"stocks_processed": 1, "rows_saved": 2, "errors": 0},
            "news_sync": True,
            "summaries": {"generated": 1, "errors": 0},
        },
        "error": None,
    }
    engine.dispose()


def test_manual_collection_validates_stock_id_and_reports_failed_task(monkeypatch):
    client, stock_id, engine = _client_with_stock()
    monkeypatch.setattr(collection_api, "_executor", ImmediateExecutor())
    monkeypatch.setattr(
        collection_api,
        "run_collection",
        lambda selected_id: {
            "success": False,
            "prices": {"stocks_processed": 1, "rows_saved": 0, "errors": 1},
            "news_sync": None,
            "summaries": None,
            "error": f"Price collection failed for stock {selected_id}",
        },
    )

    missing_stock = client.post(
        "/api/collection/run", json={"stock_id": stock_id + 100}
    )
    assert missing_stock.status_code == 404
    assert client.post("/api/collection/run", json={"stock_id": 0}).status_code == 422

    response = client.post("/api/collection/run", json={"stock_id": stock_id})
    assert response.status_code == 202
    task_id = response.json()["task_id"]

    task = client.get(f"/api/collection/run/{task_id}")
    assert task.status_code == 200
    assert task.json() == {
        "task_id": task_id,
        "status": "failed",
        "result": None,
        "error": f"Collection failed. Check server logs for task {task_id}.",
    }

    assert client.get("/api/collection/run/unknown-task").status_code == 404
    engine.dispose()


def test_manual_collection_rejects_ineligible_stock_and_duplicate_active_task(monkeypatch):
    client, stock_id, engine = _client_with_stock()
    monkeypatch.setattr(collection_api, "_tasks", {})

    with engine.begin() as connection:
        connection.exec_driver_sql(
            "INSERT INTO stocks (name, ticker, exchange, currency, industries, is_active) "
            "VALUES ('No Holding', 'NONE', 'NYSE', 'USD', '[]', 1)"
        )
        ineligible_id = connection.exec_driver_sql(
            "SELECT id FROM stocks WHERE ticker = 'NONE'"
        ).scalar_one()

    ineligible = client.post(
        "/api/collection/run", json={"stock_id": ineligible_id}
    )
    assert ineligible.status_code == 422

    class QueuedExecutor:
        def submit(self, function, *args):
            self.function = function
            self.args = args

    executor = QueuedExecutor()
    monkeypatch.setattr(collection_api, "_executor", executor)
    first = client.post("/api/collection/run", json={"stock_id": stock_id})
    second = client.post("/api/collection/run")
    assert first.status_code == 202
    assert second.status_code == 409

    monkeypatch.setattr(collection_api, "run_collection", lambda _stock_id: {"success": True})
    executor.function(*executor.args)
    engine.dispose()


def test_manual_collection_expires_completed_task_records(monkeypatch):
    client, _stock_id, engine = _client_with_stock()
    monkeypatch.setattr(collection_api, "_tasks", {})
    monkeypatch.setattr(collection_api, "_executor", ImmediateExecutor())
    monkeypatch.setattr(collection_api, "run_collection", lambda _stock_id: {"success": True})

    response = client.post("/api/collection/run")
    task_id = response.json()["task_id"]
    assert client.get(f"/api/collection/run/{task_id}").status_code == 200

    monkeypatch.setattr(collection_api, "_TASK_RETENTION_SECONDS", -1)
    assert client.get(f"/api/collection/run/{task_id}").status_code == 404
    engine.dispose()

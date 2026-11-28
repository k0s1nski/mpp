import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import api.websocket_handler as websocket_handler
from database.init_db import Base
from main import app


@pytest.fixture
def websocket(monkeypatch):
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    monkeypatch.setattr(websocket_handler, "SessionLocal", sessionmaker(bind=engine))
    with TestClient(app).websocket_connect("/api/ws") as connection:
        yield connection
    engine.dispose()


def _send(connection, action, payload=None):
    connection.send_json({"action": action, "payload": payload or {}})
    return connection.receive_json()


def test_create_read_update_delete_stock(websocket):
    created = _send(websocket, "create_stock", {"name": "Alpha", "ticker": "aaa", "country": "fr"})
    assert created["status"] == "success"
    stock_id = created["data"]["id"]
    assert created["data"]["ticker"] == "AAA"
    assert created["data"]["country"] == "FR"

    updated = _send(websocket, "update_stock", {"stock_id": stock_id, "name": "Beta"})
    assert updated["data"]["name"] == "Beta"

    assert _send(websocket, "read_stock", {"stock_id": stock_id})["data"]["name"] == "Beta"
    assert _send(websocket, "delete_stock", {"stock_id": stock_id})["data"] == {"stock_id": stock_id}
    assert _send(websocket, "read_stock", {"stock_id": stock_id})["data"] is None


def test_unknown_fields_are_rejected_without_echoing_values(websocket):
    response = _send(websocket, "create_stock", {"name": "Alpha", "is_admin": "secret-value"})

    assert response["status"] == "error"
    assert "is_admin" in response["error"]
    assert "secret-value" not in response["error"]


def test_missing_required_field_is_reported(websocket):
    response = _send(websocket, "create_stock_news", {"stock_id": 1})

    assert response["status"] == "error"
    assert "resume" in response["error"]


def test_not_found_and_validation_errors_are_user_facing(websocket):
    missing = _send(websocket, "delete_stock", {"stock_id": 999})
    assert missing["error"] == "Stock not found"

    invalid = _send(websocket, "create_stock", {"name": "Alpha", "country": "France"})
    assert "country" in invalid["error"]


def test_unexpected_errors_are_generic(websocket, monkeypatch):
    def explode(_db, **_kwargs):
        raise RuntimeError("postgresql://user:secret@db/app")

    monkeypatch.setattr(websocket_handler._ACTIONS["read_stock"], "function", explode)

    response = _send(websocket, "read_stock", {"stock_id": 1})

    assert response["error"] == websocket_handler._GENERIC_ERROR


def test_unknown_action_and_bad_json(websocket):
    assert _send(websocket, "drop_tables")["error"] == "Unknown action"

    websocket.send_text("not json")
    assert websocket.receive_json()["error"] == "Message must be valid JSON"

    websocket.send_json(["not", "an", "object"])
    assert websocket.receive_json()["error"] == "Message must be a JSON object"

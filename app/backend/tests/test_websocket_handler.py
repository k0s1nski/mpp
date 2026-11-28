import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import api.settings as settings_api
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
    monkeypatch.setattr(settings_api, "TRUSTED_SETTINGS_ORIGINS", ("http://testserver",))
    with TestClient(app).websocket_connect("/api/ws", headers={"Origin": "http://testserver"}) as connection:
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


@pytest.mark.parametrize("headers", [{}, {"Origin": "https://evil.example"}])
def test_handshake_without_trusted_origin_is_refused(monkeypatch, headers):
    from starlette.websockets import WebSocketDisconnect

    monkeypatch.setattr(settings_api, "TRUSTED_SETTINGS_ORIGINS", ("http://testserver",))
    with pytest.raises(WebSocketDisconnect) as refused:
        with TestClient(app).websocket_connect("/api/ws", headers=headers):
            pass
    assert refused.value.code == 1008


@pytest.mark.parametrize(
    ("kind", "create_payload", "update_field", "id_field"),
    [
        (
            "stock_value",
            {"date": "2026-11-27", "open": 1, "high": 2, "low": 0.5, "close": 1.5, "volume": 10},
            ("close", 1.75),
            "stock_value_id",
        ),
        ("stock_news", {"resume": "Summary", "date": "2026-11-27", "title": "T"}, ("title", "T2"), "stock_news_id"),
        ("stock_resume", {"resume": "Resume", "date": "2026-11-27"}, ("resume", "Resume 2"), "stock_resume_id"),
    ],
)
def test_child_record_crud(websocket, kind, create_payload, update_field, id_field):
    stock_id = _send(websocket, "create_stock", {"name": "Alpha", "ticker": "AAA"})["data"]["id"]

    created = _send(websocket, f"create_{kind}", {"stock_id": stock_id, **create_payload})
    assert created["status"] == "success", created
    record_id = created["data"]["id"]

    field, value = update_field
    updated = _send(websocket, f"update_{kind}", {id_field: record_id, field: value})
    assert updated["data"][field] == value
    # Omitted fields are left unchanged.
    assert updated["data"]["date"] == created["data"]["date"]

    assert _send(websocket, f"read_{kind}", {id_field: record_id})["data"]["id"] == record_id
    assert _send(websocket, f"delete_{kind}", {id_field: record_id})["data"] == {id_field: record_id}
    assert "not found" in _send(websocket, f"delete_{kind}", {id_field: record_id})["error"]


def test_missing_payload_reports_required_field(websocket):
    websocket.send_json({"action": "read_stock"})
    response = websocket.receive_json()
    assert response["status"] == "error"
    assert "stock_id" in response["error"]


def test_crud_validation_errors_do_not_echo_input(websocket):
    stock_id = _send(websocket, "create_stock", {"name": "Alpha", "ticker": "AAA"})["data"]["id"]

    bad_date = _send(websocket, "create_stock_resume", {"stock_id": stock_id, "resume": "r", "date": "bad-date-xyz"})
    assert bad_date["error"] == "Invalid date; expected YYYY-MM-DD"

    bad_industry = _send(websocket, "create_stock", {"name": "Beta", "industries": ["NotAnIndustry-xyz"]})
    assert "position 0" in bad_industry["error"]
    assert "xyz" not in bad_industry["error"]


def test_unexpected_value_errors_are_generic(websocket, monkeypatch):
    def explode(_db, **_kwargs):
        raise ValueError("internal detail postgresql://user:secret@db")

    monkeypatch.setattr(websocket_handler._ACTIONS["read_stock"], "function", explode)

    assert _send(websocket, "read_stock", {"stock_id": 1})["error"] == websocket_handler._GENERIC_ERROR


@pytest.mark.parametrize(
    ("error", "status", "detail"),
    [
        ("configuration", 400, "No enabled MCP tool is assigned to this application role."),
        ("tool", 502, "The primary tool for symbol_search failed. No eligible alternates are configured."),
        ("remote", 502, "The symbol search request failed."),
    ],
)
def test_symbol_search_maps_provider_errors(monkeypatch, error, status, detail):
    from services import mcp_remote

    exceptions = {
        "configuration": mcp_remote.MCPConfigurationError("No enabled MCP tool is assigned to this application role."),
        "tool": mcp_remote.MCPToolRequestError("symbol_search", {"server_name": "s", "tool": "t"}, []),
        "remote": mcp_remote.MCPRemoteError("connection reset with internal details"),
    }

    class Provider:
        def search_symbols(self, _query):
            raise exceptions[error]

    monkeypatch.setattr(websocket_handler, "get_market_data_provider", Provider)
    response = TestClient(app).get("/api/stocks/search", params={"query": "air"})

    assert response.status_code == status
    assert response.json() == {"detail": detail}

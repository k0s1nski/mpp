"""Versioned API (ADR 0022): /api/v1 serves the same routes as /api, and the contract is committed."""

import json
import re
from pathlib import Path

from fastapi.testclient import TestClient

CONTRACT = Path(__file__).resolve().parents[3] / "docs" / "api" / "openapi-v1.json"


def test_api_v1_aliases(app_db):
    import main

    client = TestClient(main.app, headers={"Origin": "http://testserver"})
    assert client.get("/api/v1/health").json() == client.get("/api/health").json()
    for path in ("/api/v1/accounts", "/api/v1/portfolio", "/api/v1/banking/connections"):
        assert client.get(path).status_code == 401
        assert client.get(path).json() == client.get(path.replace("/api/v1", "/api")).json()
    assert client.get("/api/v1/auth/setup").json() == client.get("/api/auth/setup").json()
    assert client.get("/api/v2/health").status_code == 404


def test_v1_contract_lists_every_api_route_under_v1():
    from api_contract import openapi_v1

    document = openapi_v1()
    assert document["info"]["version"] == "1"
    paths = set(document["paths"])
    assert "/api/v1/health" in paths and "/api/v1/imports/preview" in paths
    assert not any(re.match(r"^/api/(?!v1/)", path) for path in paths)
    assert "/api/v1/banking/callback" not in paths  # browser redirect, not part of the client contract


def test_committed_contract_is_current():
    from api_contract import openapi_v1, render

    assert CONTRACT.exists(), "run `make openapi` and commit docs/api/openapi-v1.json"
    assert CONTRACT.read_text() == render(openapi_v1()), "API changed: run `make openapi` and commit the result"
    json.loads(CONTRACT.read_text())

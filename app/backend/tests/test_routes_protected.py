"""Every API route needs a login, except health and the login endpoints (ADR 0021)."""

import re

from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

PUBLIC = {
    ("GET", "/api/health"),
    # The bank redirects back without the session cookie; the one-time state authenticates (ADR 0020).
    ("GET", "/api/banking/callback"),
    ("POST", "/api/auth/login"),
    ("POST", "/api/auth/token"),
    ("POST", "/api/auth/refresh"),
    ("POST", "/api/auth/invitations/{token}"),
    ("POST", "/api/auth/totp/start"),
    ("POST", "/api/auth/totp/confirm"),
    # First start only: answers while no account exists (ADR 0021).
    ("GET", "/api/auth/setup"),
    ("POST", "/api/auth/setup"),
}


def _routes():
    import main

    for route in main.app.routes:
        if isinstance(route, APIRoute):
            for method in route.methods - {"HEAD", "OPTIONS"}:
                yield method, route.path


def test_every_route_requires_auth(app_db):
    import main

    client = TestClient(main.app, headers={"Origin": "http://testserver"})
    checked = 0
    for method, path in _routes():
        if (method, path) in PUBLIC:
            continue
        url = re.sub(r"\{[^}]+\}", "1", path)
        response = client.request(method, url, json={})
        assert response.status_code == 401, f"{method} {path} -> {response.status_code}"
        checked += 1
    assert checked > 20


def test_public_routes_are_the_expected_ones():

    paths = {path for _, path in _routes()}
    assert {path for _, path in PUBLIC} <= paths

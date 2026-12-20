"""Every API route needs a login, except health and the login endpoints (ADR 0021)."""

import re

from fastapi.testclient import TestClient
from route_walk import http_routes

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

    for methods, path in http_routes(main.app):
        for method in methods - {"HEAD", "OPTIONS"}:
            yield method, path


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

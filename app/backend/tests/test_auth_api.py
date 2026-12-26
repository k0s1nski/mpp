"""Web sessions, mobile tokens, roles and per-account access over HTTP (ADR 0021)."""

import re
from datetime import date, datetime, timedelta, timezone

import pyotp
import pytest
from fastapi.testclient import TestClient

import api.settings as settings_api
import auth.clock as clock
from auth_helpers import ORIGIN, PASSWORD, login, make_user
from route_walk import http_routes

NOW = datetime(2026, 12, 19, 9, 0, tzinfo=timezone.utc)


@pytest.fixture
def frozen(monkeypatch):
    state = {"now": NOW}
    monkeypatch.setattr(clock, "now", lambda: state["now"])
    return state


@pytest.fixture
def app(app_db, monkeypatch):
    import main

    monkeypatch.setattr(settings_api, "TRUSTED_SETTINGS_ORIGINS", (ORIGIN,))
    return main.app


def _client(app, **headers):
    return TestClient(app, headers={"Origin": ORIGIN, **headers})


def test_cookie_flags(app, app_db, monkeypatch):
    import config

    secret = make_user(app_db, "owner")
    response = login(_client(app), "owner", secret)
    cookie = response.headers["set-cookie"]
    assert "mpp_session=" in cookie and "HttpOnly" in cookie and "SameSite=strict" in cookie
    assert "Secure" not in cookie
    assert "code" not in response.text and "password" not in response.text

    monkeypatch.setattr(config, "TRUSTED_PROXIES", ("testclient",))
    secure = login(_client(app, **{"X-Forwarded-Proto": "https"}), "owner", secret)
    assert "Secure" in secure.headers["set-cookie"]
    monkeypatch.setattr(config, "TRUSTED_PROXIES", ())
    untrusted = login(_client(app, **{"X-Forwarded-Proto": "https"}), "owner", secret)
    assert "Secure" not in untrusted.headers["set-cookie"]


def test_me_and_logout(app, app_db):
    secret = make_user(app_db, "owner")
    client = _client(app)
    login(client, "owner", secret)
    me = client.get("/api/auth/me").json()
    assert me["username"] == "owner" and me["role"] == "admin"
    assert "totp_secret" not in me and "password_hash" not in me
    assert client.post("/api/auth/logout").status_code == 204
    assert client.get("/api/auth/me").status_code == 401


def test_wrong_login_is_401_without_detail_leak(app, app_db):
    make_user(app_db, "owner")
    response = _client(app).post("/api/auth/login", json={"username": "owner", "password": "bad bad bad", "code": "1"})
    assert response.status_code == 401
    unknown = _client(app).post("/api/auth/login", json={"username": "ghost", "password": "bad bad bad", "code": "1"})
    assert unknown.json() == response.json()


def test_session_idle_expiry(app, app_db, frozen):
    secret = make_user(app_db, "owner", now=NOW)
    client = _client(app)
    login(client, "owner", secret, at=NOW)
    frozen["now"] = NOW + timedelta(minutes=29)
    assert client.get("/api/auth/me").status_code == 200
    frozen["now"] = NOW + timedelta(minutes=29 + 31)
    assert client.get("/api/auth/me").status_code == 401


def test_session_absolute_expiry(app, app_db, frozen):
    secret = make_user(app_db, "owner", now=NOW)
    client = _client(app)
    login(client, "owner", secret, at=NOW)
    for minutes in range(20, 12 * 60, 20):
        frozen["now"] = NOW + timedelta(minutes=minutes)
        assert client.get("/api/auth/me").status_code == 200
    frozen["now"] = NOW + timedelta(hours=12, minutes=1)
    assert client.get("/api/auth/me").status_code == 401


def _token(app, secret, username="owner"):
    response = TestClient(app).post("/api/auth/token", json={
        "username": username, "password": PASSWORD, "code": pyotp.TOTP(secret).now(), "device_name": "Pixel 9"})
    assert response.status_code == 200, response.text
    return response.json()


def test_refresh_rotates_and_reuse_revokes_family(app, app_db):
    secret = make_user(app_db, "owner")
    first = _token(app, secret)
    assert first["expires_in"] == 900
    bearer = TestClient(app, headers={"Authorization": f"Bearer {first['access_token']}"})
    assert bearer.get("/api/auth/me").json()["username"] == "owner"

    plain = TestClient(app)
    second = plain.post("/api/auth/refresh", json={"refresh_token": first["refresh_token"]})
    assert second.status_code == 200
    second = second.json()
    assert second["refresh_token"] != first["refresh_token"]
    assert TestClient(app, headers={"Authorization": f"Bearer {first['access_token']}"}).get("/api/auth/me").status_code == 401

    reuse = plain.post("/api/auth/refresh", json={"refresh_token": first["refresh_token"]})
    assert reuse.status_code == 401
    assert plain.post("/api/auth/refresh", json={"refresh_token": second["refresh_token"]}).status_code == 401
    assert TestClient(app, headers={"Authorization": f"Bearer {second['access_token']}"}).get("/api/auth/me").status_code == 401


def test_access_token_expires_after_15_minutes(app, app_db, frozen):
    secret = make_user(app_db, "owner", now=NOW)
    response = TestClient(app).post("/api/auth/token", json={
        "username": "owner", "password": PASSWORD, "code": pyotp.TOTP(secret).at(NOW), "device_name": "Pixel"})
    bearer = TestClient(app, headers={"Authorization": f"Bearer {response.json()['access_token']}"})
    frozen["now"] = NOW + timedelta(minutes=14)
    assert bearer.get("/api/auth/me").status_code == 200
    frozen["now"] = NOW + timedelta(minutes=16)
    assert bearer.get("/api/auth/me").status_code == 401


def test_revoked_device_loses_access(app, app_db):
    secret = make_user(app_db, "owner")
    tokens = _token(app, secret)
    web = _client(app)
    login(web, "owner", secret)
    sessions = web.get("/api/auth/sessions").json()
    device_id = sessions["devices"][0]["id"]
    assert web.delete(f"/api/auth/devices/{device_id}", headers={"X-TOTP-Code": pyotp.TOTP(secret).now()}).status_code == 204
    assert TestClient(app, headers={"Authorization": f"Bearer {tokens['access_token']}"}).get("/api/auth/me").status_code == 401
    assert TestClient(app).post("/api/auth/refresh", json={"refresh_token": tokens["refresh_token"]}).status_code == 401


def test_bearer_mutation_needs_no_origin(app, app_db):
    secret = make_user(app_db, "owner")
    tokens = _token(app, secret)
    client = TestClient(app, headers={"Authorization": f"Bearer {tokens['access_token']}"})
    response = client.post("/api/accounts", json={"name": "CTO", "kind": "cto", "broker": "Broker"})
    assert response.status_code == 201, response.text


def test_cookie_mutation_needs_origin(app, app_db):
    secret = make_user(app_db, "owner")
    client = TestClient(app)
    login(client, "owner", secret)
    response = client.post("/api/accounts", json={"name": "CTO", "kind": "cto", "broker": "Broker"})
    assert response.status_code == 403
    assert client.post("/api/accounts", json={"name": "CTO", "kind": "cto", "broker": "Broker"},
                       headers={"Origin": ORIGIN}).status_code == 201


# Viewers may hold their own assistant conversations: its tools only read (ADR 0028).
# The movement search is a POST that changes nothing (ADR 0030).
VIEWER_ALLOWED = ("/api/auth/", "/api/assistant/conversations", "/api/cash-movements/search")


def _mutating_routes(app):
    for methods, path in http_routes(app):
        if not path.startswith(VIEWER_ALLOWED):
            for method in methods & {"POST", "PUT", "PATCH", "DELETE"}:
                yield method, path


def test_viewer_cannot_mutate(app, app_db):
    make_user(app_db, "owner")
    secret = make_user(app_db, "vera", role="viewer")
    client = _client(app)
    login(client, "vera", secret)
    checked = 0
    for method, path in _mutating_routes(app):
        response = client.request(method, re.sub(r"\{[^}]+\}", "1", path), json={})
        assert response.status_code == 403, f"{method} {path} -> {response.status_code}"
        checked += 1
    assert checked > 8


def test_member_cannot_manage_users(app, app_db):
    make_user(app_db, "owner")
    secret = make_user(app_db, "bob", role="member")
    client = _client(app)
    login(client, "bob", secret)
    assert client.get("/api/users").status_code == 403
    assert client.post("/api/users", json={"username": "eve", "display_name": "Eve", "role": "admin"}).status_code == 403
    assert client.patch("/api/users/1", json={"role": "viewer"}).status_code == 403
    assert client.get("/api/settings").status_code == 403


def test_admin_invites_and_manages_users(app, app_db):
    secret = make_user(app_db, "owner")
    client = _client(app)
    login(client, "owner", secret)
    invited = client.post("/api/users", json={"username": "bob", "display_name": "Bob", "role": "member"})
    assert invited.status_code == 201, invited.text
    token = invited.json()["invitation_token"]
    public = TestClient(app)
    uri = public.post(f"/api/auth/invitations/{token}", json={"password": "another long password"}).json()["otpauth_uri"]
    bob_secret = pyotp.parse_uri(uri).secret
    confirmed = public.post("/api/auth/totp/confirm", json={
        "username": "bob", "password": "another long password", "code": pyotp.TOTP(bob_secret).now()})
    assert confirmed.status_code == 200 and len(confirmed.json()["recovery_codes"]) == 10
    users = client.get("/api/users").json()
    bob = next(user for user in users if user["username"] == "bob")
    assert bob["totp_enrolled"] is True and "totp_secret" not in bob
    assert client.patch(f"/api/users/{bob['id']}", json={"role": "viewer"}).json()["role"] == "viewer"
    assert client.patch(f"/api/users/{bob['id']}", json={"disabled": True}).json()["disabled"] is True


def test_user_management_needs_recent_totp(app, app_db, frozen):
    secret = make_user(app_db, "owner", now=NOW)
    client = _client(app)
    login(client, "owner", secret, at=NOW)
    frozen["now"] = NOW + timedelta(minutes=10)
    body = {"username": "bob", "display_name": "Bob", "role": "member"}
    stale = client.post("/api/users", json=body)
    assert stale.status_code == 403 and stale.json()["detail"]["code"] == "totp_required"
    fresh = client.post("/api/users", json=body, headers={"X-TOTP-Code": pyotp.TOTP(secret).at(frozen["now"])})
    assert fresh.status_code == 201


@pytest.fixture
def shared(app, app_db):
    """Owner holds accounts A and B; Bob (member) can read A only."""
    from models.schema import Account, Instrument, NewsArticle, NewsArticleInstrument, PriceDaily, Transaction

    owner_secret = make_user(app_db, "owner")
    bob_secret = make_user(app_db, "bob", role="member")
    owner = _client(app)
    login(owner, "owner", owner_secret)
    a = owner.post("/api/accounts", json={"name": "Compte A", "kind": "cto", "broker": "TR"}).json()["id"]
    b = owner.post("/api/accounts", json={"name": "Compte B", "kind": "cto", "broker": "TR"}).json()["id"]
    with app_db() as db:
        ids = {}
        for symbol in ("AAA.PA", "BBB.PA"):
            instrument = Instrument(symbol=symbol, name=symbol, kind="share", exchange="XPAR", currency="EUR")
            db.add(instrument)
            db.flush()
            ids[symbol] = instrument.id
            for offset in range(5):
                db.add(PriceDaily(instrument_id=instrument.id, date=date.today() - timedelta(days=offset),
                                  open=10, high=10, low=10, close=10, volume=1))
            article = NewsArticle(url=f"https://example.test/{symbol}", title=symbol, provider="google_rss",
                                  relevant=True, published_at=datetime.now(timezone.utc))
            db.add(article)
            db.flush()
            db.add(NewsArticleInstrument(article_id=article.id, instrument_id=instrument.id))
        for account_id, symbol in ((a, "AAA.PA"), (b, "BBB.PA")):
            db.add(Transaction(account_id=account_id, instrument_id=ids[symbol], kind="buy",
                               date=date.today() - timedelta(days=3), quantity=1, unit_price=10, fees=0))
        db.commit()
        assert db.get(Account, a).owner_user_id is not None
    access = owner.put(f"/api/accounts/{a}/access", json=[{"user_id": 2, "permission": "read"}])
    assert access.status_code == 200, access.text
    bob = _client(app)
    login(bob, "bob", bob_secret)
    return {"bob": bob, "owner": owner, "a": a, "b": b, "ids": ids}


def test_user_sees_only_shared_accounts(shared):
    bob = shared["bob"]
    assert [account["id"] for account in bob.get("/api/accounts").json()] == [shared["a"]]


def test_transactions_only_from_readable_accounts(shared):
    bob = shared["bob"]
    assert {tx["account_id"] for tx in bob.get("/api/transactions").json()} == {shared["a"]}
    assert bob.get(f"/api/transactions?account_id={shared['b']}").json() == []
    write = bob.post("/api/transactions", json={"account_id": shared["a"], "kind": "deposit",
                                                "date": "2026-01-01", "amount": "10"})
    assert write.status_code == 403


def test_portfolio_only_from_readable_accounts(shared):
    body = shared["bob"].get("/api/portfolio").json()
    assert [account["id"] for account in body["accounts"]] == [shared["a"]]
    assert {position["symbol"] for position in body["positions"]} == {"AAA.PA"}
    assert shared["bob"].get(f"/api/portfolio/performance?account_id={shared['b']}").status_code == 404
    owner = shared["owner"].get("/api/portfolio").json()
    assert {position["symbol"] for position in owner["positions"]} == {"AAA.PA", "BBB.PA"}


def test_signals_and_holdings_only_from_readable_accounts(shared):
    bob = shared["bob"]
    assert {item["symbol"] for item in bob.get("/api/signals").json()} <= {"AAA.PA"}
    assert bob.get(f"/api/holdings/{shared['ids']['BBB.PA']}").status_code == 404
    assert bob.get(f"/api/holdings/{shared['ids']['AAA.PA']}").status_code == 200


def test_news_only_from_readable_accounts(shared):
    assert {item["symbol"] for item in shared["bob"].get("/api/news").json()} == {"AAA.PA"}
    assert shared["bob"].get(f"/api/news?instrument_id={shared['ids']['BBB.PA']}").json() == []


def test_member_owns_accounts_they_create(shared):
    bob = shared["bob"]
    created = bob.post("/api/accounts", json={"name": "Compte Bob", "kind": "cto", "broker": "TR"})
    assert created.status_code == 201
    assert {account["name"] for account in bob.get("/api/accounts").json()} == {"Compte A", "Compte Bob"}
    assert bob.patch(f"/api/accounts/{shared['a']}", json={"name": "X"}).status_code == 403


def test_user_saves_theme(app, app_db):
    secret = make_user(app_db, "owner")
    client = _client(app)
    login(client, "owner", secret)
    assert client.get("/api/auth/me").json()["theme"] == "system"
    assert client.patch("/api/auth/me", json={"theme": "dark"}).json()["theme"] == "dark"
    assert client.get("/api/auth/me").json()["theme"] == "dark"
    assert client.patch("/api/auth/me", json={"theme": "purple"}).status_code == 422


def test_first_start_setup_creates_the_owner_once(app, app_db):
    client = _client(app)
    assert client.get("/api/auth/setup").json() == {"needed": True}
    body = {"username": "anna", "display_name": "Anna", "password": PASSWORD}
    created = client.post("/api/auth/setup", json=body)
    assert created.status_code == 201
    uri = created.json()["otpauth_uri"]
    assert uri.startswith("otpauth://totp/") and "anna" in uri
    assert "password" not in created.text

    # The account only works once the authenticator app is confirmed.
    secret = pyotp.parse_uri(uri).secret
    confirmed = client.post("/api/auth/totp/confirm", json={"username": "anna", "password": PASSWORD,
                                                             "code": pyotp.TOTP(secret).now()})
    assert confirmed.status_code == 200 and len(confirmed.json()["recovery_codes"]) == 10
    login(client, "anna", secret)
    me = client.get("/api/auth/me").json()
    assert me["role"] == "admin" and me["display_name"] == "Anna"

    assert client.get("/api/auth/setup").json() == {"needed": False}
    again = _client(app).post("/api/auth/setup", json={**body, "username": "mallory"})
    assert again.status_code == 409


def test_setup_is_closed_while_the_first_owner_is_still_enrolling(app, app_db):
    client = _client(app)
    assert client.post("/api/auth/setup", json={"username": "anna", "display_name": "Anna",
                                                "password": PASSWORD}).status_code == 201
    assert client.get("/api/auth/setup").json() == {"needed": False}
    assert client.post("/api/auth/setup", json={"username": "eve", "display_name": "Eve",
                                                "password": PASSWORD}).status_code == 409


def test_setup_needs_a_trusted_origin_and_a_strong_password(app, app_db):
    foreign = TestClient(app, headers={"Origin": "https://evil.example"})
    body = {"username": "anna", "display_name": "Anna", "password": PASSWORD}
    assert foreign.post("/api/auth/setup", json=body).status_code == 403
    weak = _client(app).post("/api/auth/setup", json={**body, "password": "short"})
    assert weak.status_code == 422 and weak.json()["detail"]["code"] == "weak_password"
    assert _client(app).post("/api/auth/setup", json={**body, "username": "bad name!"}).status_code == 422

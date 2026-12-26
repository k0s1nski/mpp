"""Linking a phone, and every way in that must stay shut (ADR 0031)."""

from datetime import datetime, timedelta, timezone

import pyotp
import pytest
from auth_helpers import login, make_user
from fastapi.testclient import TestClient
from phone_helpers import CONSOLE, EDGE, HOME, OUTSIDE, Codes, Phone, configure, console, make_authority, pair, through

from models.auth import AddressWatch, AppUser, Device, DevicePairing, Intrusion

START = datetime(2026, 12, 26, 12, 0, tzinfo=timezone.utc)


@pytest.fixture
def frozen(monkeypatch):
    import auth.clock as clock

    # The certificate dates follow this clock too, so it starts at the real time.
    state = {"now": datetime.now(timezone.utc).replace(microsecond=0)}
    monkeypatch.setattr(clock, "now", lambda: state["now"])
    return state


@pytest.fixture
def app(app_db, monkeypatch, tmp_path):
    import main

    configure(monkeypatch, tmp_path)
    return main.app


@pytest.fixture
def owner(app, app_db, frozen):
    """The admin signed in on the internal address, and their code generator."""
    secret = make_user(app_db, "owner", now=frozen["now"])
    web = console(app)
    login(web, "owner", secret, at=frozen["now"])
    return web, Codes(secret, frozen)


def _kinds(app_db) -> dict[str, int]:
    with app_db() as db:
        return {row.kind: row.count for row in db.query(Intrusion)}


# ---- The normal path ----

def test_a_phone_is_linked_unlocked_and_reads(app, owner):
    phone = pair(app, *owner)
    assert phone.client().get("/api/v1/auth/me").status_code == 401  # linked, still locked
    assert phone.unlock("edge", OUTSIDE).json()["expires_in"] == 900
    assert phone.client("edge", OUTSIDE).get("/api/v1/auth/me").json()["username"] == "owner"
    assert phone.client().get("/api/v1/portfolio").status_code == 200
    assert phone.client().post("/api/v1/device/lock").status_code == 204
    assert phone.client().get("/api/v1/auth/me").status_code == 401


def test_nothing_secret_is_stored_or_shown_again(app, owner, app_db):
    from sqlalchemy import text

    web, codes = owner
    phone = pair(app, web, codes)
    phone.unlock()
    assert "secret" not in web.get(f"/api/pairing/{phone.qr['id']}").text
    with app_db() as db:
        raw = " ".join(str(tuple(row)) for table in ("device_pairing", "device", "device_session", "auth_event")
                       for row in db.execute(text(f"SELECT * FROM {table}")))
    assert phone.qr["secret"] not in raw and phone.token not in raw


# ---- Only from the internal address ----

@pytest.mark.parametrize(("address", "host", "extra"), [
    (EDGE, CONSOLE, {}),  # the relay itself, with the internal name forged
    (OUTSIDE, CONSOLE, {}),
    (HOME, "mpp.example.com", {}),
    (HOME, CONSOLE, {"X-Mpp-Received-Forwarding": "203.0.113.7"}),  # a relay on the home network
    ("not-an-address", CONSOLE, {}),
    (HOME, CONSOLE, {"X-Mpp-Zone": "edge"}),
])
def test_pairing_is_refused_elsewhere_even_with_a_good_code(app, owner, app_db, monkeypatch, address, host, extra):
    import api.settings

    web, codes = owner
    monkeypatch.setattr(api.settings, "TRUSTED_SETTINGS_ORIGINS", (f"http://{CONSOLE}", "http://mpp.example.com"))
    cookie = web.cookies.get("mpp_session")
    other = console(app, address, host, **extra)
    other.cookies.set("mpp_session", cookie)
    response = other.post("/api/pairing", headers=codes())
    assert response.status_code in (401, 403, 404)
    with app_db() as db:
        assert db.query(DevicePairing).count() == 0
        assert db.query(Intrusion).count() == 1


def test_forged_gateway_headers_through_the_public_way_are_ignored(app, owner, app_db):
    web, codes = owner
    for secret in ("", "wrong"):
        forged = TestClient(app, base_url=f"http://{CONSOLE}", headers={
            **through("console", HOME), "X-Mpp-Gateway": secret, "Origin": f"http://{CONSOLE}"})
        forged.cookies.set("mpp_session", web.cookies.get("mpp_session"))
        assert forged.post("/api/pairing", headers=codes()).status_code == 403
        assert forged.get("/api/pairing/console").json() == {
            "allowed": False, "reason": "not_console", "hosts": [CONSOLE]}


@pytest.mark.parametrize("name", ["GATEWAY_SECRET", "CONSOLE_HOSTS", "HOME_NETWORKS"])
def test_pairing_stays_closed_when_not_configured(app, owner, monkeypatch, name):
    import config

    monkeypatch.setattr(config, name, "" if name == "GATEWAY_SECRET" else ())
    web, codes = owner
    assert web.post("/api/pairing", headers=codes()).status_code == 503


def test_each_step_needs_its_own_code(app, owner, frozen):
    web, codes = owner
    login_code = {"X-TOTP-Code": codes.totp.at(frozen["now"])}
    assert web.post("/api/pairing").json()["detail"]["code"] == "totp_required"
    assert web.post("/api/pairing", headers=login_code).json()["detail"]["code"] == "totp_reused"
    first = codes()
    opened = web.post("/api/pairing", headers=first).json()
    phone = Phone(app)
    phone.scan(opened["qr"])
    phone.enrol()
    url = f"/api/pairing/{opened['id']}/accept"
    assert web.post(url, json={"code": phone.code()}, headers=first).json()["detail"]["code"] == "totp_reused"
    assert web.post(url, json={"code": phone.code()}).json()["detail"]["code"] == "totp_required"
    assert web.post(url, json={"code": phone.code()}, headers=codes()).status_code == 200


def test_wrong_codes_lock_the_account(app, owner, app_db):
    web, _ = owner
    for _ in range(5):
        assert web.post("/api/pairing", headers={"X-TOTP-Code": "000000"}).status_code == 403
    assert web.post("/api/pairing", headers={"X-TOTP-Code": "000000"}).status_code == 429


def test_a_member_cannot_link_a_phone(app, owner, app_db, frozen):
    secret = make_user(app_db, "bob", role="member", now=frozen["now"])
    web = console(app)
    login(web, "bob", secret, at=frozen["now"])
    assert web.post("/api/pairing", headers=Codes(secret, frozen)()).status_code == 403


# ---- The phone's side of the pairing ----

def _opened(app, owner) -> Phone:
    web, codes = owner
    phone = Phone(app)
    phone.scan(web.post("/api/pairing", headers=codes()).json()["qr"])
    return phone


def test_enrolment_only_at_home(app, owner):
    phone = _opened(app, owner)
    assert phone.client("edge", OUTSIDE).post("/api/v1/pairing/enrol", json=phone.enrolment()).status_code == 401
    assert TestClient(app).post("/api/v1/pairing/enrol", json=phone.enrolment()).status_code == 401


def test_a_qr_code_serves_once(app, owner):
    phone = _opened(app, owner)
    assert phone.enrol().status_code == 200
    thief = Phone(app, "Thief")
    thief.qr, thief.secret = phone.qr, phone.secret
    assert thief.enrol().status_code == 409


def test_keys_or_name_cannot_be_swapped(app, owner, app_db):
    from phone_helpers import b64

    phone, other = _opened(app, owner), Phone(app)
    assert phone.enrol(transport_key=b64(other.spki(other.transport))).status_code == 401
    assert phone.enrol(device_name="Other").status_code == 401
    assert phone.enrol(unlock_signature=phone.enrolment()["transport_signature"]).status_code == 401
    # Three wrong proofs closed it: the right one no longer works.
    assert phone.enrol().status_code == 401
    assert _kinds(app_db)["bad_pairing_proof"] == 4


def test_a_pairing_expires(app, owner, frozen):
    phone = _opened(app, owner)
    phone.enrol()
    frozen["now"] += timedelta(minutes=11)
    web, codes = owner
    assert web.post(f"/api/pairing/{phone.qr['id']}/accept", json={"code": phone.code()},
                    headers=codes()).status_code == 409
    assert phone.collect().status_code == 409


def test_nothing_is_signed_before_acceptance_or_after_refusal(app, owner):
    web, _ = owner
    phone = _opened(app, owner)
    phone.enrol()
    assert phone.collect().json() == {"state": "enrolled", "device_id": None, "certificate": None}
    assert web.post(f"/api/pairing/{phone.qr['id']}/refuse").status_code == 204
    assert phone.collect().status_code == 409


def test_accepting_needs_the_number_shown(app, owner):
    web, codes = owner
    phone = _opened(app, owner)
    phone.enrol()
    wrong = f"{(int(phone.code()) + 1) % 1_000_000:06d}"
    response = web.post(f"/api/pairing/{phone.qr['id']}/accept", json={"code": wrong}, headers=codes())
    assert response.json()["detail"]["code"] == "pairing_changed"


# ---- An accepted phone, and those who are not ----

def test_a_token_is_worth_nothing_without_its_phone(app, owner):
    web, codes = owner
    phone, other = pair(app, web, codes), pair(app, web, codes, "Second")
    phone.unlock()
    other.token = phone.token
    assert other.client().get("/api/v1/auth/me").status_code == 401
    bearer = {"Authorization": f"Bearer {phone.token}"}
    assert TestClient(app, headers=bearer).get("/api/v1/auth/me").status_code == 401
    assert console(app).get("/api/v1/auth/me", headers=bearer).status_code == 401
    # Nor a web cookie on the phones' door.
    phone.token = None
    client = phone.client()
    client.cookies.set("mpp_session", web.cookies.get("mpp_session"))
    assert client.get("/api/v1/auth/me").status_code == 401


def test_a_certificate_nginx_did_not_verify_is_ignored(app, owner):
    phone = pair(app, *owner)
    phone.unlock()
    for verify in ("FAILED:self signed certificate", "NONE", ""):
        assert phone.client(verify=verify).get("/api/v1/auth/me").status_code == 401


def test_challenge_serves_once_and_expires(app, owner, frozen, app_db):
    phone = pair(app, *owner)
    client = phone.client()
    answer = phone.answer(client.post("/api/v1/device/challenge").json())
    assert client.post("/api/v1/device/unlock", json=answer).status_code == 200
    assert client.post("/api/v1/device/unlock", json=answer).status_code == 409
    late = phone.answer(client.post("/api/v1/device/challenge").json())
    frozen["now"] += timedelta(seconds=91)
    assert client.post("/api/v1/device/unlock", json=late).status_code == 409
    # The connection key is not enough: the owner's fingerprint or face is asked every time.
    challenge = client.post("/api/v1/device/challenge").json()
    assert client.post("/api/v1/device/unlock", json=phone.answer(challenge, phone.transport)).status_code == 401
    assert client.post("/api/v1/device/unlock", json=phone.answer(challenge)).status_code == 409
    assert _kinds(app_db)["bad_unlock"] == 1


def test_access_ends_after_15_minutes(app, owner, frozen):
    phone = pair(app, *owner)
    phone.unlock()
    frozen["now"] += timedelta(minutes=14)
    assert phone.client().get("/api/v1/auth/me").status_code == 200
    frozen["now"] += timedelta(minutes=2)
    assert phone.client().get("/api/v1/auth/me").status_code == 401


def test_a_revoked_phone_is_out_at_once(app, owner, app_db):
    web, codes = owner
    phone = pair(app, web, codes)
    phone.unlock()
    revoked = web.delete(f"/api/auth/devices/{phone.device_id}", headers=codes())
    assert revoked.status_code == 204
    assert phone.client().get("/api/v1/auth/me").status_code == 401
    assert phone.client().post("/api/v1/device/challenge").status_code == 401
    assert phone.client("edge", OUTSIDE).get("/internal/gate").status_code == 403
    assert _kinds(app_db)["revoked_device"] == 1


def test_disabling_the_user_stops_their_phone(app, owner, app_db):
    phone = pair(app, *owner)
    phone.unlock()
    with app_db() as db:
        db.query(AppUser).one().disabled_at = START
        db.commit()
    assert phone.client().get("/api/v1/auth/me").status_code == 401
    assert phone.client().get("/internal/gate").status_code == 403


def test_the_phones_door_serves_only_what_the_app_reads(app, owner, app_db):
    from route_walk import http_routes

    from auth.mobile_door import served

    phone = pair(app, *owner)
    phone.unlock()
    client = phone.client()
    refused = 0
    for methods, path in http_routes(app):
        for method in methods - {"HEAD", "OPTIONS"}:
            url = path.replace("{instrument_id}", "1")
            if path.startswith("/api/") and not served(method, url):
                assert client.request(method, path, json={}).status_code == 404, f"{method} {path}"
                refused += 1
    assert refused > 60
    for method, path in (("POST", "/api/v1/auth/login"), ("GET", "/api/v1/users"), ("GET", "/api/v1/settings"),
                         ("GET", "/api/v1/transactions/export"), ("POST", "/api/v1/pairing")):
        assert client.request(method, path, json={}).status_code == 404


def test_renewal_only_near_the_end_and_for_the_same_key(app, owner, frozen):
    from phone_helpers import b64

    phone = pair(app, *owner)
    same = {"transport_key": b64(phone.spki(phone.transport))}
    assert phone.client().post("/api/v1/device/renew", json=same).status_code == 409
    frozen["now"] += timedelta(days=320)
    other = {"transport_key": b64(phone.spki(phone.unlocker))}
    assert phone.client().post("/api/v1/device/renew", json=other).status_code == 401
    renewed = phone.client().post("/api/v1/device/renew", json=same)
    assert renewed.status_code == 200
    phone.certificate = renewed.json()["certificate"]
    assert phone.unlock().status_code == 200


# ---- The gate and the bans ----

def _gate(app, zone="edge", address=OUTSIDE, route="app", **headers):
    return TestClient(app).get("/internal/gate", headers={
        **through(zone, address), "X-Mpp-Client-Verify": "NONE", "X-Mpp-Route": route, **headers}).status_code


def test_the_gate_answers_only_the_gateway(app, owner):
    assert TestClient(app).get("/internal/gate").status_code == 401
    assert console(app).get("/internal/gate").status_code == 401


def test_three_attempts_ban_longer_each_time(app, owner, app_db, frozen):
    for step in (timedelta(hours=1), timedelta(days=1), timedelta(days=30), timedelta(days=30)):
        for _ in range(3):
            assert _gate(app) == 403
        with app_db() as db:
            until = db.get(AddressWatch, OUTSIDE).banned_until.replace(tzinfo=timezone.utc)
        assert until - frozen["now"] == step
        before = _kinds(app_db)
        assert _gate(app) == 403
        assert _kinds(app_db) == before  # a banned address no longer writes anything
        frozen["now"] = until + timedelta(minutes=11)


def test_slow_attempts_are_recorded_without_a_ban(app, owner, app_db, frozen):
    for _ in range(4):
        _gate(app)
        frozen["now"] += timedelta(minutes=11)
    with app_db() as db:
        assert db.get(AddressWatch, OUTSIDE).banned_until is None
        assert sum(row.count for row in db.query(Intrusion)) == 4


def test_a_ban_never_stops_an_accepted_phone_nor_the_home(app, owner, app_db):
    phone = pair(app, *owner)
    for _ in range(5):
        _gate(app)
        _gate(app, "lan", HOME)
        _gate(app, "edge", EDGE)
    assert phone.client("edge", OUTSIDE).get("/internal/gate").status_code == 204
    with app_db() as db:
        assert [row.address for row in db.query(AddressWatch)] == [OUTSIDE]
        assert {row.address for row in db.query(Intrusion)} == {OUTSIDE, HOME, EDGE}


def test_ipv6_neighbours_share_a_ban(app, owner, app_db):
    for last in range(3):
        _gate(app, address=f"2001:db8:1:2::{last + 1}")
    with app_db() as db:
        watch = db.query(AddressWatch).one()
        assert watch.address == "2001:db8:1:2::/64" and watch.banned_until is not None


def test_the_pairing_route_opens_only_while_a_pairing_is_live(app, owner, frozen):
    assert _gate(app, "lan", HOME, "pairing") == 403
    _opened(app, owner)
    assert _gate(app, "lan", HOME, "pairing") == 204
    assert _gate(app, "edge", OUTSIDE, "pairing") == 403
    assert _gate(app, "lan", HOME, "app") == 403
    frozen["now"] += timedelta(minutes=11)
    assert _gate(app, "lan", HOME, "pairing") == 403


def test_a_foreign_certificate_is_refused(app, owner, app_db, tmp_path):
    foreign, _ = make_authority(tmp_path, "foreign")
    phone = Phone(app)
    phone.certificate = (tmp_path / "foreign.crt").read_text()
    client = phone.client("edge", OUTSIDE, verify="FAILED:unable to get local issuer certificate")
    assert client.get("/internal/gate").status_code == 403
    assert _kinds(app_db) == {"bad_certificate": 1}


def test_admin_sees_attempts_and_lifts_a_ban(app, owner, app_db):
    web, codes = owner
    for _ in range(3):
        _gate(app)
    seen = web.get("/api/security/intrusions").json()
    assert seen["items"][0]["count"] == 3 and seen["bans"][0]["address"] == OUTSIDE
    assert any(item["code"] == "intrusion" for item in web.get("/api/todo").json()["items"])
    assert web.post("/api/security/bans/lift", json={"address": OUTSIDE}, headers=codes()).status_code == 204
    assert web.get("/api/security/intrusions").json()["bans"] == []


def test_a_locked_phone_still_gets_the_alerts(app, owner, background_jobs):
    phone = pair(app, *owner)
    _gate(app)
    items = phone.client().get("/api/v1/device/alerts").json()["items"]
    assert [(item["kind"], item["address"]) for item in items] == [("no_certificate", OUTSIDE)]
    assert f"intrusion:{OUTSIDE}:no_certificate:False" in background_jobs


def test_push_goes_once_a_day_per_address_and_kind(app, owner, app_db, monkeypatch, frozen):
    from jobs import intrusion_alerts
    from services import notifications

    sent = []
    monkeypatch.setattr(notifications, "deliver", lambda db, user_id, title, body, url="/": sent.append(title) or 1)
    from models.schema import PushSubscription

    with app_db() as db:
        db.add(PushSubscription(user_id=db.query(AppUser).one().id, endpoint="https://push.example/1",
                                endpoint_hash="i" * 64, p256dh="p", auth="a"))
        db.commit()
    for banned in (False, False, True):
        intrusion_alerts.notify_admins(OUTSIDE, "no_certificate", banned, frozen["now"])
    assert sent == ["Tentative d'accès refusée", "Adresse bannie"]


def test_failed_web_login_is_an_attempt_but_bans_nobody(app, owner, app_db):
    web = TestClient(app)
    for _ in range(4):
        web.post("/api/auth/login", json={"username": "owner", "password": "nope", "code": "000000"})
    assert _kinds(app_db)["login_failed"] == 4
    with app_db() as db:
        assert db.query(AddressWatch).count() == 0


def test_purge_forgets_old_pairings_and_attempts(app, owner, app_db, frozen):
    from auth import devices
    from services import intrusion

    pair(app, *owner)
    _gate(app)
    with app_db() as db:
        devices.purge(db, frozen["now"] + timedelta(days=2))
        intrusion.purge(db, frozen["now"] + timedelta(days=366))
        db.commit()
        assert db.query(DevicePairing).count() == 0 and db.query(Intrusion).count() == 0
        assert db.query(Device).count() == 1


def test_old_password_token_routes_are_gone(app):
    for path in ("/api/auth/token", "/api/v1/auth/token", "/api/auth/refresh"):
        assert TestClient(app).post(path, json={}).status_code == 404


def test_codes_match_pyotp():
    from auth import totp

    secret = totp.new_secret()
    step = int(START.timestamp()) // 30
    assert totp.matching_step(secret, pyotp.TOTP(secret).at(START), START) == step
    assert totp.matching_step(secret, pyotp.TOTP(secret).at(START - timedelta(seconds=30)), START) == step - 1
    assert totp.matching_step(secret, pyotp.TOTP(secret).at(START - timedelta(seconds=90)), START) is None
    assert totp.matching_step(secret, "²²²²²²", START) is None

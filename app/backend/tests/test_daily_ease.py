"""Daily ease (ADR 0025): categories, the to-do list, notifications and automatic refreshes."""

import json
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import jwt
import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select, text

import api.settings as settings_api
from api.cash import categories_router
from api.cash import router as cash_router
from api.push import router as push_router
from api.todo import router as todo_router
from auth.dependency import require_user
from auth_helpers import as_owner
from models.auth import AppUser
from models.schema import (
    Account,
    BankConnection,
    CashMovement,
    Category,
    ImportBatch,
    Institution,
    JobExecution,
    NotificationSent,
    PushSubscription,
)
from security.crypto import blind_index
from services import categories, notifications, webpush

NOW = datetime.now(timezone.utc)


def _movement(account_id, ref, amount, label, counterparty=None, mcc=None, kind="card", day=date(2026, 12, 10)):
    return CashMovement(account_id=account_id, booking_date=day, amount=Decimal(amount), label=label,
                        label_hash=blind_index(label), counterparty=counterparty,
                        counterparty_hash=blind_index(counterparty) if counterparty else None, mcc=mcc, kind=kind,
                        source="enable_banking", external_id=ref)


@pytest.fixture
def owner(app_db):
    with app_db() as db:
        user = AppUser(username="owner", display_name="Owner", role="admin")
        db.add(user)
        db.commit()
        db.refresh(user)
        db.expunge(user)
    return user


@pytest.fixture
def client(app_db, owner, monkeypatch):
    monkeypatch.setattr(settings_api, "TRUSTED_SETTINGS_ORIGINS", ("http://testserver",))
    app = FastAPI()
    for router in (cash_router, categories_router, todo_router, push_router):
        app.include_router(router)
    app.dependency_overrides[require_user] = lambda: owner
    test_client = TestClient(app, headers={"Origin": "http://testserver"})
    test_client.db = app_db
    return test_client


def test_built_in_rules():
    assert categories.built_in("CB CARREFOUR 12/12", None, None, Decimal("-30"), "card") == "groceries"
    assert categories.built_in("PAIEMENT", None, "5812", Decimal("-12"), "card") == "restaurants"
    assert categories.built_in("VIR SEPA SALAIRE DECEMBRE", "Employeur", None, Decimal("2500"), "transfer") == "income"
    assert categories.built_in("SALAIRE", None, None, Decimal("-1"), "transfer") is None  # income is never negative
    assert categories.built_in("Frais tenue de compte", None, None, Decimal("-2"), "fee") == "fees"
    assert categories.match_text("CB MAGASIN 12/03 CARTE 4974", None) == "cb magasin carte"


def test_learning_files_similar_movements_and_keeps_hand_choices(client, owner):
    with client.db() as db:
        account = Account(name="Courant", kind="current", broker="BNP")
        db.add(account)
        db.flush()
        rows = [_movement(account.id, f"r{i}", "-9.99", f"PRLV ACME {i}/12", "ACME Sport") for i in range(3)]
        rows.append(_movement(account.id, "r9", "-20", "CB AUTRE", "Autre"))
        db.add_all(rows)
        db.commit()
        ids, account_id = [row.id for row in rows], account.id
        leisure = db.scalar(select(Category.id).where(Category.seed_key == "leisure"))
        health = db.scalar(select(Category.id).where(Category.seed_key == "health"))
    assert len(client.get("/api/categories").json()) == len(categories.SEEDS)
    hand = client.patch(f"/api/cash-movements/{ids[2]}", json={"category_id": health, "apply_to_similar": False})
    assert hand.status_code == 200
    response = client.patch(f"/api/cash-movements/{ids[0]}", json={"category_id": leisure})
    assert response.status_code == 200, response.text
    assert response.json()["similar_updated"] == 1  # the hand-filed one stays
    with client.db() as db:
        found = {row.id: (row.category_id, row.category_source) for row in db.scalars(select(CashMovement))}
        assert found[ids[0]] == (leisure, "user") and found[ids[1]] == (leisure, "rule")
        assert found[ids[2]] == (health, "user") and found[ids[3]] == (None, None)
        # The rule holds a blind index, never the counterparty.
        assert "ACME" not in str(db.execute(text("SELECT * FROM category_rule")).all())
        # A new movement from the same counterparty is filed by the rule.
        new = _movement(account_id, "r10", "-9.99", "PRLV ACME 1/01", "ACME Sport")
        db.get(Account, account_id).owner_user_id = owner.id
        assert categories.categorise_account(db, db.get(Account, account_id), [new]) == 1
        assert (new.category_id, new.category_source) == (leisure, "rule")
    summary = client.get("/api/cash-movements/summary", params={"month": "2026-12"}).json()
    assert summary["spending"] == "-49.97" and summary["income"] == "0.00"
    assert client.get("/api/cash-movements", params={"uncategorised": True}).json()[0]["id"] == ids[3]
    assert client.patch(f"/api/cash-movements/{ids[0]}", json={"category_id": 999}).status_code == 422


def _decrypt(body: bytes, receiver: ec.EllipticCurvePrivateKey, auth: bytes) -> bytes:
    """The browser side of RFC 8291, to check what the server sends."""
    salt, size, key_length = body[:16], int.from_bytes(body[16:20], "big"), body[20]
    sender = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), body[21:21 + key_length])
    point = serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    shared = receiver.exchange(ec.ECDH(), sender)
    info = b"WebPush: info\x00" + receiver.public_key().public_bytes(*point) + sender.public_bytes(*point)

    def hkdf(salt_value, ikm, label, length):
        return HKDF(algorithm=hashes.SHA256(), length=length, salt=salt_value, info=label).derive(ikm)

    ikm = hkdf(auth, shared, info, 32)
    plain = AESGCM(hkdf(salt, ikm, b"Content-Encoding: aes128gcm\x00", 16)).decrypt(
        hkdf(salt, ikm, b"Content-Encoding: nonce\x00", 12), body[21 + key_length:], None)
    assert size == 4096 and plain.endswith(b"\x02")
    return plain[:-1]


def _browser():
    receiver = ec.generate_private_key(ec.SECP256R1())
    auth = b"0123456789abcdef"
    p256dh = webpush.b64url(receiver.public_key().public_bytes(serialization.Encoding.X962,
                                                               serialization.PublicFormat.UncompressedPoint))
    return receiver, auth, p256dh


@pytest.fixture
def settings_db(app_db, monkeypatch):
    from database import configuration

    engine = app_db.kw["bind"]
    configuration.ConfigurationBase.metadata.create_all(engine)
    original = configuration.ConfigurationSession.kw["bind"]
    configuration.ConfigurationSession.configure(bind=engine)
    monkeypatch.setattr(configuration, "configuration_database_ready", True)
    yield app_db
    configuration.ConfigurationSession.configure(bind=original)


def test_payload_is_encrypted_for_the_browser_and_signed(settings_db):
    app_db = settings_db
    receiver, auth, p256dh = _browser()
    body = webpush.encrypt(b'{"title":"t"}', p256dh, webpush.b64url(auth))
    assert _decrypt(body, receiver, auth) == b'{"title":"t"}'
    public = webpush.application_server_key()
    assert public == webpush.application_server_key()  # created once, then kept
    with app_db() as db:
        stored = db.execute(text("SELECT value FROM application_settings WHERE key = 'WEB_PUSH_VAPID_PRIVATE_KEY'")).scalar()
    assert stored and "PRIVATE KEY" not in str(stored)  # encrypted with the data key
    header = webpush.vapid_header("https://push.example.com/send/abc", webpush._load_or_create_key())
    token = header.split("t=")[1].split(",")[0]
    key = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), webpush.b64url_decode(public))
    claims = jwt.decode(token, key, algorithms=["ES256"], audience="https://push.example.com")
    assert claims["sub"].startswith("https://")


def test_subscribe_and_notify_once(client, owner, monkeypatch):
    _, auth, p256dh = _browser()
    endpoint = "https://push.example.com/send/device-1"
    response = client.post("/api/push/subscriptions", json={"endpoint": endpoint,
                                                            "keys": {"p256dh": p256dh, "auth": webpush.b64url(auth)}})
    assert response.status_code == 201 and response.json() == {"devices": 1}
    assert endpoint not in response.text
    sent = []
    monkeypatch.setattr(webpush, "send", lambda *args: sent.append(json.loads(args[3])) or webpush.Delivery(True, False, 201))
    with client.db() as db:
        assert endpoint not in str(db.execute(text("SELECT endpoint FROM push_subscription")).scalar())
        assert notifications.notify(db, owner.id, "consent", "1:x:7", "Titre", "Corps") is True
        assert notifications.notify(db, owner.id, "consent", "1:x:7", "Titre", "Corps") is False
        db.commit()
    assert sent == [{"title": "Titre", "body": "Corps", "url": "/"}]
    monkeypatch.setattr(webpush, "send", lambda *args: webpush.Delivery(False, True, 410))
    assert client.post("/api/push/test").json() == {"delivered": 0}
    with client.db() as db:
        assert db.scalar(select(PushSubscription.id)) is None  # the browser unsubscribed: forgotten


def test_consent_reminders_step_down(app_db, owner, monkeypatch):
    sent = []
    monkeypatch.setattr(notifications, "deliver", lambda db, user_id, title, body, url="/": sent.append(title) or 1)
    with app_db() as db:
        db.add(PushSubscription(user_id=owner.id, endpoint="https://p.example/1", endpoint_hash="h" * 64,
                                p256dh="k", auth="a"))
        bank = db.scalars(select(Institution)).first()
        db.add(BankConnection(institution_id=bank.id, owner_user_id=owner.id, status="active",
                              valid_until=NOW + timedelta(days=6, hours=1)))
        db.commit()
        assert notifications.consent_alerts(db, NOW) == 1
        assert notifications.consent_alerts(db, NOW + timedelta(hours=2)) == 0
        assert notifications.consent_alerts(db, NOW + timedelta(days=4)) == 1  # 2 days left: the next step
        assert db.scalar(select(NotificationSent.kind)) == "consent"
    assert len(sent) == 2 and "accès à renouveler" in sent[0]


def test_todo_lists_what_needs_the_owner(client, owner):
    with client.db() as db:
        bank = db.scalars(select(Institution)).first()
        db.add(BankConnection(institution_id=bank.id, owner_user_id=owner.id, status="active",
                              valid_until=NOW + timedelta(days=5)))
        db.add(ImportBatch(user_id=owner.id, source="trade_republic_csv", file_name="x.csv", file_size=1,
                           file_sha256="0" * 64, status="confirmed", confirmed_at=NOW - timedelta(days=40)))
        db.add(JobExecution(job="daily_collection", trigger="schedule", started_at=NOW - timedelta(days=3),
                            finished_at=NOW - timedelta(days=3), status="success", summary={}))
        db.commit()
    body = client.get("/api/todo").json()
    codes = [item["code"] for item in body["items"]]
    assert codes == ["consent_expiring", "collection_late", "import_due"]
    assert body["freshness"]["stale"] is True and body["freshness"]["status"] == "success"
    assert body["items"][0]["href"] == "#/accounts"


def test_transactions_queue_a_refresh(app_db, background_jobs, monkeypatch):
    import api.instruments as instruments_api
    from api.accounts import router as accounts_router
    from api.instruments import router as instruments_router
    from api.transactions import router as transactions_router

    monkeypatch.setattr(settings_api, "TRUSTED_SETTINGS_ORIGINS", ("http://testserver",))
    monkeypatch.setattr(instruments_api, "run_collection", lambda **options: None)
    app = as_owner(FastAPI())
    for router in (accounts_router, instruments_router, transactions_router):
        app.include_router(router)
    api = TestClient(app, headers={"Origin": "http://testserver"})
    account = api.post("/api/accounts", json={"name": "CTO", "kind": "cto", "broker": "B"}).json()["id"]
    instrument = api.post("/api/instruments", json={"symbol": "SOP.PA", "name": "Sopra", "kind": "share"}).json()["id"]
    response = api.post("/api/transactions", json={"account_id": account, "instrument_id": instrument, "kind": "buy",
                                                   "date": "2026-12-01", "quantity": 1, "unit_price": 100})
    assert response.status_code == 201, response.text
    assert background_jobs == [f"refresh:{instrument}"]

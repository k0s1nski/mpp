"""Enable Banking consent, account linking and the ``banks`` stage (ADR 0020, 0024). The client is faked."""

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import func, select

import api.settings as settings_api
import services.banking.sync as sync
from api.banking import public_router as banking_callback_router
from api.banking import router as banking_router
from auth_helpers import as_owner
from models.schema import (
    Category,
    Account,
    BalanceSnapshot,
    BankConnection,
    BankSyncRun,
    CashMovement,
    Institution,
    JobExecution,
)
from security.crypto import blind_index
from services.banking.enable_banking import (
    AccessRefused,
    Aspsp,
    Balance,
    BankTransaction,
    RetryLater,
    SessionAccount,
    SessionExpired,
    SessionInfo,
)
from services.groups import account_balances

NOW = datetime(2026, 12, 19, 10, 0, tzinfo=timezone.utc)
TODAY = NOW.date()
IBAN_MAIN = "FR7630004000031234567890143"
IBAN_OTHER = "FR7630004000039876543210987"


def _tx(ref, amount, label="CARTE BOULANGERIE", day=date(2026, 12, 10), **extra):
    values = {"entry_reference": ref, "transaction_id": None, "amount": Decimal(amount), "currency": "EUR",
              "booking_date": day, "value_date": day, "status": "booked", "label": label,
              "counterparty": "Boulangerie", "reference": None, "mcc": "5462", "bank_code": None}
    values.update(extra)
    return BankTransaction(**values)


class FakeClient:
    def __init__(self, accounts=(), balances=None, transactions=None, error=None):
        self.accounts = list(accounts)
        self.balance_map = balances or {}
        self.transaction_map = transactions or {}
        self.error = error
        self.authorizations = []
        self.calls = []

    def aspsps(self, country):
        return [Aspsp("Revolut", country), Aspsp("BNP Paribas", country), Aspsp("Boursorama", country)]

    def start_authorization(self, aspsp_name, country, redirect_url, state, valid_until):
        self.authorizations.append({"aspsp": aspsp_name, "redirect": redirect_url, "state": state,
                                    "valid_until": valid_until})
        return "https://bank.example/consent"

    def create_session(self, code):
        return SessionInfo("sess-secret", NOW + timedelta(days=90), self.accounts)

    def balances(self, uid):
        self.calls.append(("balances", uid))
        if self.error:
            raise self.error
        return self.balance_map.get(uid, [])

    def transactions(self, uid, date_from, psu_headers=None):
        self.calls.append(("transactions", uid, date_from))
        if self.error:
            raise self.error
        return iter(self.transaction_map.get(uid, []))

    def delete_session(self, session_id):
        self.calls.append(("delete",))


@pytest.fixture
def db(app_db):
    with app_db() as session:
        yield session


def _bank(db, name="BNP Paribas"):
    return db.scalars(select(Institution).where(Institution.name == name)).one()


def _connection(db, name="BNP Paribas", valid_days=90, **extra):
    connection = BankConnection(institution_id=_bank(db, name).id, session_id="sess-secret", status="active",
                                valid_until=NOW + timedelta(days=valid_days), **extra)
    db.add(connection)
    db.flush()
    return connection


def _linked(db, connection, uid, name, kind="current", **extra):
    account = Account(name=name, kind=kind, broker="Banque", bank_connection_id=connection.id,
                      external_account_uid=uid, balance_source="reported", **extra)
    db.add(account)
    db.flush()
    return account


# --- consent -----------------------------------------------------------------

@pytest.fixture
def api(app_db, monkeypatch, background_jobs):
    monkeypatch.setattr(settings_api, "TRUSTED_SETTINGS_ORIGINS", ("http://testserver",))
    fake = FakeClient(accounts=[SessionAccount("uid-1", IBAN_MAIN, "Compte chèques", "EUR", "CACC")])
    monkeypatch.setattr(sync, "make_client", lambda db: fake)
    monkeypatch.setattr(sync, "public_base_url", lambda db: "https://pecule.example")
    import api.banking as banking_module

    banking_module._aspsp_cache.clear()
    app = as_owner(FastAPI())
    app.include_router(banking_router)
    app.include_router(banking_callback_router)
    from auth.dependency import require_recent_totp

    app.dependency_overrides[require_recent_totp] = lambda: None
    client = TestClient(app, headers={"Origin": "http://testserver"})
    client.fake, client.db, client.background_jobs = fake, app_db, background_jobs
    return client


def test_connect_then_callback_links_accounts(api):
    with api.db() as db:
        bank_id = _bank(db).id
    response = api.post("/api/banking/connect", json={"institution_id": bank_id})
    assert response.status_code == 200, response.text
    assert response.json() == {"url": "https://bank.example/consent"}
    auth = api.fake.authorizations[0]
    assert auth["aspsp"] == "BNP Paribas" and auth["redirect"] == "https://pecule.example/api/banking/callback"
    with api.db() as db:
        pending = db.scalars(select(BankConnection)).one()
        assert pending.status == "pending" and pending.state_hash and auth["state"] not in pending.state_hash

    callback = api.get("/api/banking/callback", params={"code": "c-1", "state": auth["state"]}, follow_redirects=False)
    assert callback.status_code == 303 and callback.headers["location"] == "/#/accounts?banque=liee"
    assert api.background_jobs == ["banks"]  # ADR 0025: the first sync starts at once
    with api.db() as db:
        connection = db.scalars(select(BankConnection)).one()
        assert connection.status == "active" and connection.state_hash is None and connection.session_id == "sess-secret"
        account = db.scalars(select(Account)).one()
        assert (account.kind, account.external_account_uid, account.iban_masked) == ("current", "uid-1", "FR76 •••• 0143")
        assert account.iban_hash == blind_index(IBAN_MAIN) and account.balance_source == "reported"
    listed = api.get("/api/banking/connections").json()
    # The listing counts from the real clock; the fake consent ends 90 days after the fixed NOW.
    expected_days = (NOW + timedelta(days=90) - datetime.now(timezone.utc)).days
    assert listed[0]["institution"] == "BNP Paribas" and listed[0]["days_left"] in {expected_days, expected_days + 1}
    assert "sess-secret" not in api.get("/api/banking/connections").text and "uid-1" not in listed.__repr__()


def test_callback_rejects_unknown_state(api):
    response = api.get("/api/banking/callback", params={"code": "c-1", "state": "forged"}, follow_redirects=False)
    assert response.status_code == 303 and response.headers["location"] == "/#/accounts?banque=refusee"
    with api.db() as db:
        assert db.scalar(select(func.count()).select_from(Account)) == 0


def test_callback_state_is_single_use_and_expires(api):
    with api.db() as db:
        bank_id = _bank(db).id
    api.post("/api/banking/connect", json={"institution_id": bank_id})
    state = api.fake.authorizations[0]["state"]
    with api.db() as db:
        db.scalars(select(BankConnection)).one().created_at = NOW - timedelta(hours=2)
        db.commit()
    response = api.get("/api/banking/callback", params={"code": "c", "state": state}, follow_redirects=False)
    assert response.headers["location"] == "/#/accounts?banque=refusee"


def test_bank_error_on_callback_is_reported(api):
    with api.db() as db:
        bank_id = _bank(db).id
    api.post("/api/banking/connect", json={"institution_id": bank_id})
    state = api.fake.authorizations[0]["state"]
    response = api.get("/api/banking/callback", params={"error": "access_denied", "state": state},
                       follow_redirects=False)
    assert response.headers["location"] == "/#/accounts?banque=refusee"


def test_delete_connection_revokes_and_keeps_history(api):
    with api.db() as db:
        connection = _connection(db)
        _linked(db, connection, "uid-1", "Courant")
        db.commit()
        connection_id = connection.id
    assert api.delete(f"/api/banking/connections/{connection_id}").status_code == 204
    with api.db() as db:
        connection = db.get(BankConnection, connection_id)
        assert connection.status == "revoked" and connection.session_id is None
        assert db.scalar(select(func.count()).select_from(Account)) == 1
    assert ("delete",) in api.fake.calls


# --- linking -----------------------------------------------------------------

def test_accounts_matched_by_iban_hash(db):
    existing = Account(name="Mon compte BNP", kind="current", broker="BNP Paribas", iban=IBAN_MAIN,
                       iban_hash=blind_index(IBAN_MAIN), iban_masked="FR76 •••• 0143", balance_source="manual",
                       manual_balance=Decimal("10"))
    db.add(existing)
    connection = _connection(db)
    result = sync.link_accounts(db, connection, [
        SessionAccount("uid-1", "fr76 3000 4000 0312 3456 7890 143", "Compte chèques", "EUR", "CACC"),
        SessionAccount("uid-2", IBAN_OTHER, "Livret A", "EUR", "SVGS"),
    ], owner_user_id=None)
    accounts = {a.external_account_uid: a for a in db.scalars(select(Account))}
    assert accounts["uid-1"].id == existing.id and accounts["uid-1"].name == "Mon compte BNP"
    assert accounts["uid-1"].balance_source == "reported" and accounts["uid-1"].bank_connection_id == connection.id
    assert accounts["uid-2"].kind == "savings" and accounts["uid-2"].iban == IBAN_OTHER
    assert result == {"matched": 1, "created": 1, "merged": 0}


def test_linked_pocket_replaces_manual_pocket(db):
    connection = _connection(db, "Revolut")
    parent = Account(name="Revolut", kind="current", broker="Revolut", iban_hash=blind_index(IBAN_MAIN),
                     balance_source="manual", manual_balance=Decimal("1000"))
    db.add(parent)
    db.flush()
    pocket = Account(name="Coffre Voyage", kind="pocket", broker="Revolut", parent_account_id=parent.id,
                     balance_source="manual", manual_balance=Decimal("300"))
    db.add(pocket)
    db.flush()
    result = sync.link_accounts(db, connection, [
        SessionAccount("uid-main", IBAN_MAIN, "Compte principal", "EUR", "CACC"),
        SessionAccount("uid-pocket", None, "coffre  voyage", "EUR", "CACC"),
    ], owner_user_id=None)
    assert result == {"matched": 1, "created": 0, "merged": 1}
    assert db.scalar(select(func.count()).select_from(Account)) == 2
    assert pocket.external_account_uid == "uid-pocket" and pocket.balance_source == "reported"
    # The bank reports both balances apart: the pocket is no longer taken off its parent.
    db.add_all([BalanceSnapshot(account_id=parent.id, date=TODAY, amount=Decimal("700"), source="enable_banking"),
                BalanceSnapshot(account_id=pocket.id, date=TODAY, amount=Decimal("300"), source="enable_banking")])
    db.flush()
    balances = account_balances(db, TODAY)
    assert balances[parent.id] == Decimal("700") and balances[pocket.id] == Decimal("300")


# --- the banks stage ---------------------------------------------------------

def test_stage_dedupes_by_entry_reference(db):
    connection = _connection(db)
    account = _linked(db, connection, "uid-1", "Courant")
    fake = FakeClient(
        balances={"uid-1": [Balance(Decimal("812.40"), "EUR", "CLBD", date(2026, 12, 18))]},
        transactions={"uid-1": [_tx("r1", "-12.40"), _tx("r2", "1500", label="VIR SALAIRE", mcc=None),
                                _tx("r3", "-5", status="pending")]})
    first = sync.sync_connection(db, fake, connection, None, TODAY, NOW)
    assert (first.status, first.movements_new, first.movements_duplicate) == ("success", 2, 0)
    second = sync.sync_connection(db, fake, connection, None, TODAY, NOW)
    assert (second.movements_new, second.movements_duplicate) == (0, 2)
    rows = db.scalars(select(CashMovement).order_by(CashMovement.amount)).all()
    assert [(r.external_id, r.kind, r.amount) for r in rows] == [("r1", "card", Decimal("-12.40")),
                                                                 ("r2", "transfer", Decimal("1500"))]
    assert rows[0].label == "CARTE BOULANGERIE" and rows[0].label_hash == blind_index("CARTE BOULANGERIE")
    # ADR 0025: filed on arrival, by card code (bakery) and by keyword (salary).
    seeds = {c.id: c.seed_key for c in db.scalars(select(Category))}
    assert [(seeds[r.category_id], r.category_source) for r in rows] == [("groceries", "auto"), ("income", "auto")]
    snapshot = db.scalars(select(BalanceSnapshot)).one()
    assert (snapshot.account_id, snapshot.date, snapshot.amount) == (account.id, date(2026, 12, 18), Decimal("812.40"))
    assert account_balances(db, TODAY)[account.id] == Decimal("812.40")
    # The second run asks from a week before the last booked movement, not 90 days back.
    assert fake.calls[1][2] == TODAY - timedelta(days=89) and fake.calls[3][2] == date(2026, 12, 3)


def test_rows_without_reference_get_a_stable_key(db):
    connection = _connection(db)
    _linked(db, connection, "uid-1", "Courant")
    rows = [_tx(None, "-3"), _tx(None, "-3")]  # two identical coffees on the same day
    fake = FakeClient(transactions={"uid-1": rows})
    assert sync.sync_connection(db, fake, connection, None, TODAY, NOW).movements_new == 2
    assert sync.sync_connection(db, fake, connection, None, TODAY, NOW).movements_new == 0


def test_expired_consent_marks_connection_and_continues(app_db, monkeypatch):
    with app_db() as db:
        expired = _connection(db, "BNP Paribas")
        _linked(db, expired, "uid-bnp", "BNP")
        good = _connection(db, "Revolut")
        _linked(db, good, "uid-rev", "Revolut")
        db.commit()
        expired_id, good_id = expired.id, good.id

    class Router(FakeClient):
        def balances(self, uid):
            if uid == "uid-bnp":
                raise SessionExpired("session_expired")
            return [Balance(Decimal("5"), "EUR", "CLBD", TODAY)]

    monkeypatch.setattr(sync, "make_client", lambda db: Router())
    with app_db() as db:
        detail = sync.banks_stage(db, None, None, TODAY, execution_id=None, now=NOW)
        db.commit()
    assert detail["errors"] == {str(expired_id): "consent_expired"}
    with app_db() as db:
        assert db.get(BankConnection, expired_id).status == "expired"
        assert db.get(BankConnection, good_id).status == "active"
        statuses = {run.bank_connection_id: run.status for run in db.scalars(select(BankSyncRun))}
        assert statuses == {expired_id: "consent_expired", good_id: "success"}


def test_rate_limit_is_recorded(db):
    connection = _connection(db)
    _linked(db, connection, "uid-1", "Courant")
    run = sync.sync_connection(db, FakeClient(error=RetryLater("rate_limited")), connection, None, TODAY, NOW)
    assert (run.status, run.error_code, run.http_status) == ("rate_limited", "rate_limited", 429)
    assert connection.status == "active"


def test_warning_14_days_before_expiry(app_db, monkeypatch):
    with app_db() as db:
        soon = _connection(db, "BNP Paribas", valid_days=10)
        _connection(db, "Revolut", valid_days=60)
        db.commit()
        soon_id = soon.id
    monkeypatch.setattr(sync, "make_client", lambda db: FakeClient())
    with app_db() as db:
        detail = sync.banks_stage(db, None, None, TODAY, execution_id=None, now=NOW)
    assert detail["warnings"] == [{"connection_id": soon_id, "code": "consent_expiring", "days_left": 10}]


def test_bank_sync_run_recorded_per_connection(app_db, monkeypatch):
    with app_db() as db:
        execution = JobExecution(job="daily_collection", trigger="schedule", started_at=NOW, summary={})
        db.add(execution)
        first = _connection(db, "BNP Paribas")
        _linked(db, first, "uid-1", "BNP")
        _connection(db, "Revolut", valid_days=30)
        db.commit()
        execution_id = execution.id
    fake = FakeClient(balances={"uid-1": [Balance(Decimal("9"), "EUR", "CLBD", TODAY)]},
                      transactions={"uid-1": [_tx("r1", "-1")]})
    monkeypatch.setattr(sync, "make_client", lambda db: fake)
    with app_db() as db:
        sync.banks_stage(db, None, None, TODAY, execution_id=execution_id, now=NOW)
        db.commit()
    with app_db() as db:
        runs = db.scalars(select(BankSyncRun).order_by(BankSyncRun.bank_connection_id)).all()
        assert [(r.execution_id, r.status, r.accounts_updated, r.movements_new, r.consent_days_left) for r in runs] == [
            (execution_id, "success", 1, 1, 90), (execution_id, "success", 0, 0, 30)]
        assert runs[0].balance_date == TODAY and runs[0].finished_at is not None
        columns = set(BankSyncRun.__table__.columns.keys())
        assert not columns & {"body", "response", "detail", "payload"}


def test_stage_without_configuration_is_skipped(app_db, monkeypatch):
    def missing(db):
        raise sync.EnableBankingError("not_configured")

    with app_db() as db:
        _connection(db)
        db.commit()
    monkeypatch.setattr(sync, "make_client", missing)
    with app_db() as db:
        assert sync.banks_stage(db, None, None, TODAY, execution_id=None, now=NOW) == {"skipped": "not_configured"}
    with app_db() as db:
        assert sync.banks_stage(db, None, None, TODAY) is not None


def test_banks_come_from_enable_banking_and_any_can_be_linked(api):
    listed = api.get("/api/banking/institutions", params={"country": "FR"}).json()
    assert listed["source"] == "enable_banking" and "FR" in listed["countries"]
    assert [bank["name"] for bank in listed["banks"]] == ["BNP Paribas", "Boursorama", "Revolut"]
    response = api.post("/api/banking/connect", json={"aspsp_name": "Boursorama", "country": "FR"})
    assert response.status_code == 200, response.text
    assert api.fake.authorizations[0]["aspsp"] == "Boursorama"
    with api.db() as db:
        bank = db.scalars(select(Institution).where(Institution.aspsp_name == "Boursorama")).one()
        assert (bank.access, bank.country) == ("enable_banking", "FR")
    api.post("/api/banking/connect", json={"aspsp_name": "Revolut", "country": "FR"})
    with api.db() as db:  # the seeded Revolut is reused
        assert db.scalar(select(func.count()).select_from(Institution).where(Institution.aspsp_name == "Revolut")) == 1


def test_refused_application_is_a_configuration_error(api, monkeypatch):
    def refuse(*args):
        raise AccessRefused("access_refused")

    monkeypatch.setattr(api.fake, "start_authorization", refuse)
    with api.db() as db:
        bank_id = _bank(db).id
    response = api.post("/api/banking/connect", json={"institution_id": bank_id})
    assert response.status_code == 422 and response.json()["detail"] == {"code": "access_refused"}
    with api.db() as db:
        assert db.scalar(select(func.count()).select_from(BankConnection)) == 0


def test_bank_list_falls_back_to_known_banks(api, monkeypatch):
    import api.banking as banking_api

    def missing(db):
        raise sync.EnableBankingError("not_configured")

    banking_api._aspsp_cache.clear()
    monkeypatch.setattr(sync, "make_client", missing)
    listed = api.get("/api/banking/institutions", params={"country": "FR"}).json()
    assert listed["source"] == "known" and listed["error_code"] == "not_configured"
    assert [bank["name"] for bank in listed["banks"]] == ["BNP Paribas", "Revolut"]

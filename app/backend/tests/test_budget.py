"""Search, trend, limits, recurring payments, exports and the yearly report (ADR 0030)."""

from datetime import date, timedelta
from decimal import Decimal

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select

import api.cash as cash_api
import api.settings as settings_api
import api.todo as todo_api
from api.insights import router as insights_router
from api.transactions import router as transactions_router
from auth.dependency import AccountScope, account_scope, require_user
from models.auth import AppUser
from models.schema import Account, CashMovement, Category, CategoryLimit, Instrument, Transaction
from security.crypto import blind_index
from services import notifications
from services.budget import add_months, budget, recurring
from services.monthly_report import yearly_report

D = Decimal
TODAY = date(2026, 12, 15)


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
    monkeypatch.setattr(cash_api, "_today", lambda: TODAY)
    monkeypatch.setattr(todo_api, "_today", lambda: TODAY)
    app = FastAPI()
    for router in (cash_api.router, cash_api.categories_router, todo_api.router, insights_router, transactions_router):
        app.include_router(router)
    app.dependency_overrides[require_user] = lambda: owner
    return TestClient(app, headers={"Origin": "http://testserver"})


@pytest.fixture
def bank(app_db):
    with app_db() as db:
        accounts = [Account(name=name, kind="current", broker="BNP", balance_source="manual", manual_balance=D("100"))
                    for name in ("Courant", "Autre")]
        db.add_all(accounts)
        db.commit()
        return [account.id for account in accounts]


@pytest.fixture
def add(app_db):
    count = iter(range(1000))

    def _add(account_id, day, amount, label, counterparty=None, category=None):
        with app_db() as db:
            category_id = db.scalar(select(Category.id).where(Category.seed_key == category)) if category else None
            db.add(CashMovement(account_id=account_id, booking_date=day, amount=D(amount), label=label,
                                label_hash=blind_index(label), counterparty=counterparty, category_id=category_id, kind="card",
                                source="enable_banking", external_id=str(next(count))))
            db.commit()
            return category_id

    return _add


def test_search_ignores_case_and_accents_over_every_month(client, bank, add):
    add(bank[0], date(2026, 1, 5), "-12.40", "CB CAFÉ DE LA GARE")
    add(bank[0], date(2026, 12, 5), "-3.10", "CB cafe du port", "Café du Port")
    add(bank[1], date(2026, 12, 6), "-9", "CB LIBRAIRIE")

    def found(**payload):
        return [row["label"] for row in client.post("/api/cash-movements/search", json=payload).json()]

    assert found(text="café") == ["CB cafe du port", "CB CAFÉ DE LA GARE"]
    assert found(text="gare cafe") == ["CB CAFÉ DE LA GARE"]
    assert found(text="12,40") == found(text="12.40") == ["CB CAFÉ DE LA GARE"]
    assert found(text="cafe", limit=1, offset=1) == ["CB CAFÉ DE LA GARE"]
    assert found(text="cafe", account_id=bank[1]) == []
    assert client.post("/api/cash-movements/search", json={"text": "c"}).status_code == 422


def test_a_viewer_may_search_only_what_it_reads(app_db, client, bank, add):
    from auth.dependency import _VIEWER_WRITABLE

    assert "/api/cash-movements/search".startswith(_VIEWER_WRITABLE)
    add(bank[0], date(2026, 12, 5), "-3", "CB CAFE")
    add(bank[1], date(2026, 12, 5), "-4", "CB CAFE")
    viewer = AppUser(id=9, username="v", display_name="V", role="viewer")
    client.app.dependency_overrides[account_scope] = lambda: AccountScope(viewer, {bank[0]}, set())
    rows = client.post("/api/cash-movements/search", json={"text": "cafe"}).json()
    assert [row["account_id"] for row in rows] == [bank[0]]
    for method, path in (("GET", "trend?month=2026-12&"), ("GET", "export?"), ("GET", "summary?month=2026-12&")):
        assert client.request(method, f"/api/cash-movements/{path}account_id={bank[1]}").status_code == 404
    assert "Autre" not in client.get("/api/cash-movements/export").text


def test_movements_come_in_pages(client, bank, add):
    for day in (1, 2, 3):
        add(bank[0], date(2026, 12, day), "-1", f"CB {day}")
    rows = client.get("/api/cash-movements", params={"limit": 2, "offset": 2}).json()
    assert [row["label"] for row in rows] == ["CB 1"]


def test_trend_covers_twelve_months_without_transfers(client, bank, add):
    add(bank[0], date(2026, 1, 1), "1000", "SALAIRE", category="income")
    add(bank[0], date(2025, 12, 31), "-5", "AVANT")
    add(bank[0], date(2026, 12, 2), "-40", "COURSES", category="groceries")
    add(bank[0], date(2026, 12, 3), "-300", "LIVRET", category="savings")
    rows = client.get("/api/cash-movements/trend", params={"month": "2026-12"}).json()
    for month in ("0001-01", "9999-12", "2026-13"):  # no month before, no month after, no such month
        for path in ("trend", "summary"):
            assert client.get(f"/api/cash-movements/{path}", params={"month": month}).status_code == 422
    assert len(rows) == 12
    assert rows[0] == {"month": "2026-01", "income": "1000.00", "spending": "0.00"}
    assert rows[-1] == {"month": "2026-12", "income": "0.00", "spending": "-40.00"}


def test_the_current_month_is_compared_with_the_same_days(app_db, bank, add):
    groceries = add(bank[0], date(2026, 11, 15), "-20", "COURSES", category="groceries")
    add(bank[0], date(2026, 11, 16), "-70", "COURSES", category="groceries")
    add(bank[0], date(2026, 12, 2), "-30", "COURSES", category="groceries")
    with app_db() as db:
        now = budget(db, TODAY, TODAY, None, None)
        assert now["previous"]["end"] == date(2026, 11, 15) and now["previous"]["spending"] == D("-20")
        assert [line["previous_amount"] for line in now["categories"] if line["category_id"] == groceries] == [D("-20")]
        past = budget(db, TODAY, date(2027, 1, 3), None, None)
        assert past["previous"]["end"] == date(2026, 11, 30) and past["previous"]["spending"] == D("-90")


def test_a_limit_is_set_reported_and_removed(client, bank, add):
    groceries = add(bank[0], date(2026, 12, 2), "-60", "COURSES", category="groceries")
    path = f"/api/categories/{groceries}/limit"
    assert client.put(path, json={"amount": "50"}).json() == {"category_id": groceries, "limit": "50.00"}

    def line(**params):
        lines = client.get("/api/cash-movements/summary", params={"month": "2026-12", **params}).json()["categories"]
        return next(item for item in lines if item["category_id"] == groceries)

    assert line()["limit"] == "50.00"
    assert line(account_id=bank[0])["limit"] is None  # a limit covers every account
    items = [item for item in client.get("/api/todo").json()["items"] if item["code"] == "budget_exceeded"]
    assert [item["title"] for item in items] == ["Plafond dépassé : Alimentation"]
    client.put(path, json={"amount": "60"})
    assert not [item for item in client.get("/api/todo").json()["items"] if item["code"] == "budget_exceeded"]
    assert client.put(path, json={"amount": None}).json()["limit"] is None
    assert line()["limit"] is None


def test_a_limited_category_without_spending_is_listed(client, app_db):
    with app_db() as db:
        leisure = db.scalar(select(Category.id).where(Category.seed_key == "leisure"))
        savings = db.scalar(select(Category.id).where(Category.seed_key == "savings"))
    client.put(f"/api/categories/{leisure}/limit", json={"amount": "80"})
    lines = client.get("/api/cash-movements/summary", params={"month": "2026-12"}).json()["categories"]
    assert [(line["category_id"], line["amount"], line["limit"]) for line in lines] == [(leisure, "0.00", "80.00")]
    assert client.put(f"/api/categories/{savings}/limit", json={"amount": "80"}).status_code == 422
    assert client.put("/api/categories/999/limit", json={"amount": "80"}).status_code == 404
    assert client.put(f"/api/categories/{leisure}/limit", json={"amount": "0"}).status_code == 422


def test_a_passed_limit_notifies_once_a_month_without_amounts(app_db, owner, bank, add, monkeypatch):
    groceries = add(bank[0], date(2026, 12, 2), "-60", "COURSES", category="groceries")
    sent = []

    def notify(db, user_id, kind, key, title, body, url):
        sent.append((user_id, kind, key, title, body))
        return True

    monkeypatch.setattr(notifications, "_subscribers", lambda db: [owner])
    monkeypatch.setattr(notifications, "notify", notify)
    with app_db() as db:
        assert notifications.budget_alerts(db, TODAY) == 0
        db.add(CategoryLimit(user_id=owner.id, category_id=groceries, amount=D("50")))
        db.commit()
        assert notifications.budget_alerts(db, TODAY) == 1
    assert sent[0][:3] == (owner.id, "budget", f"{groceries}:2026-12")
    assert "50" not in sent[0][3] + sent[0][4] and "60" not in sent[0][3] + sent[0][4]


def test_recurring_payments(app_db, bank, add):
    for index, amount in enumerate(("-11.99", "-11.99", "-13.99")):
        add(bank[0], add_months(date(2026, 10, 3), index), amount, "PRLV", "Streaming", "subscriptions")
        add(bank[0], add_months(date(2026, 10, 3), index), "-45", "PRLV", "Streaming", "subscriptions")  # a second plan
        add(bank[0], add_months(date(2026, 10, 5), index), "-200", "VIR", "Livret", "savings")
    for day in range(0, 60, 7):
        add(bank[0], date(2026, 10, 10) + timedelta(days=day), "-50", "CB MARCHE")
    for month in (3, 4, 5):
        add(bank[0], date(2026, month, 1), "-30", "PRLV", "Ancienne salle")  # stopped
    add(bank[0], date(2025, 12, 10), "-120", "PRLV", "Assurance")
    add(bank[0], date(2026, 12, 8), "-125", "PRLV", "Assurance")
    with app_db() as db:
        found = recurring(db, TODAY, None)
        assert recurring(db, TODAY, {bank[1]}) == []
    assert [(item["name"], item["cadence"], item["amount"], item["previous_amount"]) for item in found] == [
        ("Streaming", "monthly", D("45"), None), ("Streaming", "monthly", D("13.99"), D("11.99")),
        ("Assurance", "yearly", D("125"), D("120"))]
    assert found[1]["next_date"] == date(2027, 1, 3) and found[1]["yearly"] == D("167.88")


def test_add_months_stays_inside_short_months():
    assert add_months(date(2026, 1, 31), 1) == date(2026, 2, 28)
    assert add_months(date(2026, 1, 15), -1) == date(2025, 12, 15)


def test_movements_export_opens_in_a_french_spreadsheet(client, bank, add):
    add(bank[0], date(2026, 12, 5), "-1234.50", '=HYPERLINK("http://x")', "Tiers; SA", "groceries")
    add(bank[0], date(2026, 11, 5), "-1", "NOVEMBRE")
    response = client.get("/api/cash-movements/export", params={"date_from": "2026-12-01"})
    assert response.content.startswith(b"\xef\xbb\xbf") and response.headers["cache-control"] == "no-store"
    lines = response.content.decode("utf-8-sig").splitlines()
    assert lines[0] == "Date;Compte;Libellé;Tiers;Type;Catégorie;Montant;Devise"
    # A label never runs as a formula; an amount stays a number.
    assert lines[1] == "05/12/2026;Courant;\"'=HYPERLINK(\"\"http://x\"\")\";\"Tiers; SA\";Carte;Alimentation;-1234,50;EUR"
    assert len(lines) == 2


def test_operations_export(client, app_db):
    with app_db() as db:
        account = Account(name="CTO", kind="cto", broker="TR")
        share = Instrument(symbol="AIR.PA", name="Airbus", kind="share", isin="NL0000235190")
        db.add_all([account, share])
        db.flush()
        db.add(Transaction(account_id=account.id, instrument_id=share.id, kind="buy", date=date(2026, 7, 1),
                           quantity=D("2.5"), unit_price=D("100"), fees=D("1")))
        db.commit()
    lines = client.get("/api/transactions/export").content.decode("utf-8-sig").splitlines()
    assert lines[1].startswith("01/07/2026;CTO;Achat;AIR.PA;Airbus;NL0000235190;2,5;100")


def test_yearly_report_stops_today_and_lists_its_months(app_db, client, bank, add):
    add(bank[0], date(2026, 1, 1), "1000", "SALAIRE", category="income")
    add(bank[0], date(2026, 12, 2), "-400", "COURSES", category="groceries")
    add(bank[0], date(2026, 12, 20), "-1", "PLUS TARD", category="groceries")
    with app_db() as db:
        report = yearly_report(db, 2026, TODAY)
    assert report["end"] == TODAY and report["cash"]["saved"] == D("600")
    assert report["cash"]["savings_rate_pct"] == D("60")
    assert len(report["months"]) == 12 and report["months"][0]["income"] == D("1000")
    assert client.get("/api/reports/yearly", params={"year": 2025}).json()["label"] == "2025"
    assert client.get("/api/reports/yearly", params={"year": 2099}).status_code == 422

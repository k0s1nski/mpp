"""Cash movements and account balances (ADR 0020). Labels are stored encrypted, returned in clear to readers."""

from datetime import date
from decimal import Decimal

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import text

from api.accounts import router as accounts_router
from api.cash import router as cash_router
from auth.dependency import AccountScope, account_scope
from auth_helpers import as_owner
from models.auth import AppUser
from models.schema import Account, BalanceSnapshot, CashMovement


@pytest.fixture
def setup(app_db):
    with app_db() as db:
        mine = Account(name="Courant", kind="current", broker="BNP", balance_source="reported")
        other = Account(name="Autre", kind="current", broker="BNP", balance_source="manual", manual_balance=Decimal("50"))
        db.add_all([mine, other])
        db.flush()
        db.add_all([
            CashMovement(account_id=mine.id, booking_date=date(2026, 12, 10), amount=Decimal("-12.40"), label="CARTE BOULANGERIE",
                         label_hash="a" * 64, counterparty="Boulangerie", kind="card", source="enable_banking", external_id="r1"),
            CashMovement(account_id=other.id, booking_date=date(2026, 12, 11), amount=Decimal("-99"), label="SECRET",
                         label_hash="b" * 64, kind="other", source="enable_banking", external_id="r2"),
            BalanceSnapshot(account_id=mine.id, date=date(2026, 12, 18), amount=Decimal("812.40"), source="enable_banking"),
        ])
        db.commit()
        return mine.id, other.id


def _client(scope=None):
    app = as_owner(FastAPI())
    app.include_router(accounts_router)
    app.include_router(cash_router)
    if scope is not None:
        app.dependency_overrides[account_scope] = lambda: scope
    return TestClient(app)


def test_movements_come_back_decrypted(setup, app_db):
    mine, _ = setup
    rows = _client().get("/api/cash-movements", params={"account_id": mine}).json()
    assert rows == [{"id": rows[0]["id"], "account_id": mine, "booking_date": "2026-12-10", "amount": "-12.40",
                     "currency": "EUR", "label": "CARTE BOULANGERIE", "counterparty": "Boulangerie", "kind": "card",
                     "category_id": None, "category_source": None, "source": "enable_banking"}]
    with app_db() as db:
        assert "BOULANGERIE" not in db.execute(text("SELECT label FROM cash_movement")).scalars().first()


def test_members_see_only_their_accounts(setup):
    mine, other = setup
    member = AppUser(username="bob", display_name="Bob", role="member")
    client = _client(AccountScope(member, {mine}, {mine}))
    assert [row["account_id"] for row in client.get("/api/cash-movements").json()] == [mine]
    assert client.get("/api/cash-movements", params={"account_id": other}).status_code == 404
    assert [row["account_id"] for row in client.get("/api/accounts/balances").json()] == [mine]


def test_balances_use_the_reported_amount(setup):
    mine, other = setup
    rows = {row["account_id"]: row for row in _client().get("/api/accounts/balances", params={"as_of": "2026-12-19"}).json()}
    assert rows[mine] == {"account_id": mine, "amount": "812.40", "source": "reported", "reported_on": "2026-12-18"}
    assert rows[other] == {"account_id": other, "amount": "50.00", "source": "manual", "reported_on": None}
    before = {row["account_id"]: row for row in _client().get("/api/accounts/balances", params={"as_of": "2026-12-01"}).json()}
    assert before[mine]["amount"] is None

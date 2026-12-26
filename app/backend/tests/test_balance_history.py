"""Evolution of each account and of the net worth (ADR 0029)."""

from datetime import date, timedelta
from decimal import Decimal

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

import api.collection as collection_api
import api.settings as settings_api
from api.accounts import router as accounts_router
from api.collection import router as collection_router
from auth_helpers import as_owner
from models.schema import Account, AssetGroup, BalanceSnapshot, CashMovement, FundNav, Instrument, PriceDaily, Transaction
from services.balance_history import balance_history
from services.groups import account_balances

TODAY = date.today()
D = Decimal


def ago(days):
    return TODAY - timedelta(days=days)


@pytest.fixture
def client(app_db, monkeypatch):
    monkeypatch.setattr(settings_api, "TRUSTED_SETTINGS_ORIGINS", ("http://testserver",))
    app = as_owner(FastAPI())
    app.include_router(accounts_router)
    app.include_router(collection_router)
    return TestClient(app, headers={"Origin": "http://testserver"})


@pytest.fixture
def db(app_db):
    with app_db() as session:
        yield session


def _group(db, seed="cash"):
    return db.query(AssetGroup).filter_by(seed_key=seed).one().id


def _bank(db, name="Courant", snapshots=(), movements=()):
    account = Account(name=name, kind="current", broker="Banque", balance_source="reported", asset_group_id=_group(db))
    db.add(account)
    db.flush()
    for day, amount in snapshots:
        db.add(BalanceSnapshot(account_id=account.id, date=day, amount=D(amount), currency="EUR", source="enable_banking"))
    for index, (day, amount) in enumerate(movements):
        db.add(CashMovement(account_id=account.id, booking_date=day, amount=D(amount), currency="EUR", label="x",
                            label_hash="h", kind="card", status="booked", source="enable_banking", external_id=str(index)))
    db.flush()
    return account


def _at(history, account, day):
    return history.accounts[account.id].amounts[history.days.index(day)]


def test_reported_balances_carry_forward_and_movements_rebuild_the_past(db):
    account = _bank(db, snapshots=[(ago(10), "1000"), (ago(5), "800")],
                    movements=[(ago(20), "500"), (ago(10), "-50"), (ago(7), "-200")])
    history = balance_history(db, TODAY, 60)
    assert _at(history, account, ago(8)) == D("1000")  # the bank's own figure wins over the movements
    assert _at(history, account, TODAY) == D("800")
    assert _at(history, account, ago(11)) == D("1050")
    assert _at(history, account, ago(21)) == D("550")
    series = history.accounts[account.id]
    assert series.estimated[history.days.index(ago(11))] and not series.estimated[-1]


def test_nothing_is_invented_before_the_first_sync_window(db):
    account = _bank(db, snapshots=[(ago(10), "1000")])
    history = balance_history(db, TODAY, 200)
    assert _at(history, account, ago(99)) == D("1000") and _at(history, account, ago(100)) is None
    assert history.net_worth[0][0] == ago(99)


def test_net_worth_starts_once_every_account_is_known(db):
    _bank(db, "Ancien", snapshots=[(ago(150), "100")])
    _bank(db, "Récent", snapshots=[(ago(1), "900")])
    history = balance_history(db, TODAY)
    assert history.net_worth[0][:2] == (ago(90), D("1000"))
    assert not history.incomplete


def test_securities_use_prices_cash_and_cost_before_the_first_price(db):
    account = Account(name="CTO", kind="cto", broker="TR", asset_group_id=_group(db, "stocks"))
    share = Instrument(symbol="AAA.PA", name="AAA", kind="share")
    fund = Instrument(symbol="F", name="F", kind="fund")
    db.add_all([account, share, fund])
    db.flush()
    db.add_all([
        Transaction(account_id=account.id, kind="deposit", date=ago(30), amount=D("1000")),
        Transaction(account_id=account.id, instrument_id=share.id, kind="buy", date=ago(20), quantity=D(2), unit_price=D(100), fees=D(1)),
        Transaction(account_id=account.id, instrument_id=fund.id, kind="buy", date=ago(20), quantity=D(10), unit_price=D(5), fees=D(0)),
        PriceDaily(instrument_id=share.id, date=ago(25), open=100, high=100, low=100, close=100, volume=1),
        PriceDaily(instrument_id=share.id, date=ago(2), open=110, high=110, low=110, close=110, volume=1),
        FundNav(instrument_id=fund.id, date=ago(10), nav=D(6)),
    ])
    db.flush()
    history = balance_history(db, TODAY)
    assert history.days[0] == ago(30)
    assert _at(history, account, ago(30)) == D("1000")
    assert _at(history, account, ago(15)) == D("999")  # 749 cash + 200 shares + fund at cost 50
    assert history.accounts[account.id].estimated[history.days.index(ago(15))]
    assert _at(history, account, TODAY) == D("1029") == account_balances(db, TODAY)[account.id]


def test_an_account_without_price_is_left_out_and_said_so(db):
    account = Account(name="CTO", kind="cto", broker="TR", asset_group_id=_group(db, "stocks"))
    share = Instrument(symbol="AAA.PA", name="AAA", kind="share")
    db.add_all([account, share])
    db.flush()
    db.add(Transaction(account_id=account.id, instrument_id=share.id, kind="buy", date=ago(20), quantity=D(2), unit_price=D(100), fees=D(0)))
    _bank(db, snapshots=[(ago(1), "10")])
    history = balance_history(db, TODAY, 30)
    assert history.incomplete and history.net_worth[-1][1] == D("10")


def test_long_spans_are_weekly_and_end_today(db):
    _bank(db, snapshots=[(ago(900), "10")])
    days = balance_history(db, TODAY).days
    assert days[-1] == TODAY and days[1] - days[0] == timedelta(days=7)


def test_typed_balances_are_recorded_at_each_change(client, app_db):
    created = client.post("/api/accounts", json={"name": "Livret", "kind": "savings", "broker": "B", "manual_balance": "100"}).json()
    pocket = client.post("/api/accounts", json={"name": "Poche", "kind": "pocket", "broker": "B",
                                                "parent_account_id": created["id"], "manual_balance": "30"}).json()
    with app_db() as db:
        for row in db.query(BalanceSnapshot):
            row.date = ago(10)
        db.commit()
    assert client.patch(f"/api/accounts/{created['id']}", json={"manual_balance": "150"}).status_code == 200
    assert client.patch(f"/api/accounts/{created['id']}", json={"manual_balance": "160"}).status_code == 200

    body = client.get("/api/accounts/history", params={"days": 30}).json()
    points = {item["account_id"]: item["points"] for item in body["accounts"]}
    assert [p["amount"] for p in points[created["id"]]] == ["70.00"] * 10 + ["130.00"]
    assert points[created["id"]][0]["date"] == ago(10).isoformat()  # nothing shown before it was recorded
    assert {p["amount"] for p in points[pocket["id"]]} == {"30.00"}
    assert body["net_worth"][0]["estimated"] and body["net_worth"][-1] == {"date": TODAY.isoformat(), "amount": "160.00", "estimated": False}
    with app_db() as db:
        assert db.query(BalanceSnapshot).filter_by(account_id=created["id"]).count() == 2
        assert account_balances(db, ago(5))[created["id"]] == D("70")
    balance = next(b for b in client.get("/api/accounts/balances").json() if b["account_id"] == created["id"])
    assert balance["reported_on"] is None  # a typed balance is never presented as the bank's


def test_a_typed_value_never_stands_in_for_the_bank(db):
    account = _bank(db)
    db.add(BalanceSnapshot(account_id=account.id, date=ago(3), amount=D(5), currency="EUR", source="manual"))
    db.flush()
    assert account_balances(db, TODAY)[account.id] is None
    assert balance_history(db, TODAY, 30).accounts[account.id].shown_from is None


def test_history_keeps_to_the_readable_accounts(db):
    mine, other = _bank(db, "A", snapshots=[(TODAY, "1")]), _bank(db, "B", snapshots=[(TODAY, "2")])
    history = balance_history(db, TODAY, 30, {mine.id})
    assert other.id not in history.accounts and history.net_worth[-1][1] == D("1")


def test_no_account_gives_an_empty_history(client):
    assert client.get("/api/accounts/history").json() == {"net_worth": [], "incomplete": False, "accounts": []}


def test_sync_button_runs_the_banks_stage_only(client, monkeypatch):
    calls = []
    monkeypatch.setattr(collection_api, "_start", lambda instrument_id, **options: calls.append(options) or {"task_id": "t"})
    assert client.post("/api/collection/banks").status_code == 202
    assert calls == [{"stages": ("banks",), "job": "bank_sync"}]


def test_upgrade_records_the_balances_already_typed(tmp_path):
    from alembic import command

    from database.init_db import _alembic_config

    engine = create_engine(f"sqlite:///{tmp_path / 'manual.db'}")
    with engine.begin() as connection:
        command.upgrade(_alembic_config(connection), "20261220_0013")
        connection.execute(text("INSERT INTO account (id, name, kind, broker, balance_source, manual_balance) VALUES "
                                "(1, 'Livret', 'savings', 'B', 'manual', 120), (2, 'CTO', 'cto', 'B', 'computed', NULL)"))
    with engine.begin() as connection:
        command.upgrade(_alembic_config(connection), "head")
        rows = connection.execute(text("SELECT account_id, amount, source FROM balance_snapshot")).all()
        assert [(r[0], float(r[1]), r[2]) for r in rows] == [(1, 120.0, "manual")]
        command.downgrade(_alembic_config(connection), "20261220_0013")
        assert connection.execute(text("SELECT COUNT(*) FROM balance_snapshot")).scalar() == 0
    engine.dispose()

"""Dividends, fees, target allocation and the monthly report (ADR 0027)."""

from datetime import date
from decimal import Decimal

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import api.settings as settings_api
from api.groups import router as groups_router
from api.insights import router as insights_router
from api.instruments import router as instruments_router
from api.portfolio import router as portfolio_router
from auth.dependency import AccountScope, account_scope
from auth_helpers import as_owner
from models.auth import AppUser
from models.schema import (Account, AssetGroup, CashMovement, CorporateEvent, FundNav, Instrument, PriceDaily,
                           Transaction)
from services.allocation import allocation
from services.fees import fees
from services.groups import default_group_id
from services.income import income
from services.monthly_report import monthly_report, previous_month

D = Decimal
TODAY = date(2026, 12, 19)


@pytest.fixture
def book(app_db):
    """A CTO with TotalEnergies (dividends, fees, TTF), a PEE fund, a bank account with a fee."""
    with app_db() as db:
        cto = Account(name="CTO", kind="cto", broker="TR", asset_group_id=default_group_id(db, "cto"))
        pee = Account(name="PEE", kind="employee_savings", plan="pee", broker="Amundi",
                      asset_group_id=default_group_id(db, "employee_savings", "pee"))
        bank = Account(name="Courant", kind="current", broker="BNP", balance_source="manual",
                       manual_balance=D("2000"), asset_group_id=default_group_id(db, "current"))
        tte = Instrument(symbol="TTE.PA", name="TotalEnergies", kind="share")
        sop = Instrument(symbol="SOP.PA", name="Sopra Steria", kind="share")
        fund = Instrument(symbol="AMUNDI-SOP", name="Amundi Sopra", kind="fund")
        db.add_all([cto, pee, bank, tte, sop, fund])
        db.flush()
        fund.tracks_instrument_id = sop.id
        db.add_all([
            Transaction(account_id=cto.id, instrument_id=tte.id, kind="buy", date=date(2025, 3, 1), quantity=D("10"),
                        unit_price=D("50"), fees=D("1"), tax=D("1.5")),
            Transaction(account_id=cto.id, instrument_id=tte.id, kind="dividend", date=date(2026, 1, 10),
                        amount=D("8"), tax=D("2")),
            Transaction(account_id=cto.id, instrument_id=tte.id, kind="buy", date=date(2026, 2, 1), quantity=D("10"),
                        unit_price=D("60"), fees=D("1"), tax=D("1.8")),
            Transaction(account_id=cto.id, instrument_id=tte.id, kind="dividend", date=date(2026, 6, 10),
                        amount=D("20"), tax=D("6")),
            Transaction(account_id=pee.id, instrument_id=fund.id, kind="buy", date=date(2026, 1, 5),
                        quantity=D("100"), unit_price=D("10")),
            Transaction(account_id=pee.id, instrument_id=fund.id, kind="buy", date=date(2026, 5, 5),
                        quantity=D("2"), unit_price=D("10"), origin="reinvested_dividend"),
            CashMovement(account_id=bank.id, booking_date=date(2026, 11, 3), amount=D("-4.50"), label="FRAIS",
                         label_hash="f" * 64, kind="fee", source="manual", external_id="fee1"),
            CashMovement(account_id=bank.id, booking_date=date(2026, 11, 5), amount=D("2500"), label="SALAIRE",
                         label_hash="s" * 64, kind="transfer", source="manual", external_id="pay1"),
            CashMovement(account_id=bank.id, booking_date=date(2026, 11, 6), amount=D("-800"), label="LOYER",
                         label_hash="l" * 64, kind="transfer", source="manual", external_id="rent1"),
            FundNav(instrument_id=fund.id, date=date(2026, 12, 1), nav=D("12"), source="manual"),
            CorporateEvent(instrument_id=tte.id, kind="ex_dividend", date=date(2027, 1, 2)),
        ])
        for day, close in ((date(2026, 10, 30), D("55")), (date(2026, 11, 28), D("66")), (date(2026, 12, 18), D("70"))):
            db.add(PriceDaily(instrument_id=tte.id, date=day, open=close, high=close, low=close, close=close, volume=0))
        for day, close in ((date(2026, 10, 30), D("200")), (date(2026, 11, 28), D("180")), (date(2026, 12, 18), D("200"))):
            db.add(PriceDaily(instrument_id=sop.id, date=day, open=close, high=close, low=close, close=close, volume=0))
        db.commit()
        return {"cto": cto.id, "pee": pee.id, "bank": bank.id, "tte": tte.id, "fund": fund.id}


def test_income_received_expected_and_yield(app_db, book):
    with app_db() as db:
        result = income(db, 2026, TODAY)
    assert result["received"] == {"net": D("40"), "gross": D("48"), "withholding": D("8"),
                                  "reinvested": D("20"), "count": 3}
    assert result["months"][0]["net"] == D("6") and result["months"][5]["net"] == D("14")
    # Per share: 6 / 10 shares in January, 14 / 20 in June; today 20 shares → 12 + 14.
    assert result["next_12m_net"] == D("26")
    assert [item["date"] for item in result["expected"]] == [date(2027, 1, 10), date(2027, 6, 10)]
    tte = next(line for line in result["holdings"] if line["symbol"] == "TTE.PA")
    assert tte["last_12m_net"] == D("20")
    assert tte["yield_on_cost_pct"] == D("20") * 100 / tte["invested"]
    assert result["upcoming_events"][0]["kind"] == "ex_dividend"


def test_income_respects_the_callers_accounts(app_db, book):
    with app_db() as db:
        result = income(db, 2026, TODAY, readable={book["pee"]})
    assert result["received"]["net"] == D("20") and result["next_12m_net"] == 0


def test_fees_paid_and_fund_charges(app_db, book):
    with app_db() as db:
        result = fees(db, 2026, TODAY)
        assert result["missing_charges"] == [book["fund"]]
        db.get(Instrument, book["fund"]).ongoing_charges_pct = D("1.2")
        db.commit()
        rated = fees(db, 2026, TODAY)
    assert result["paid"]["brokerage"] == D("1") and result["paid"]["transaction_tax"] == D("1.8")
    assert result["paid"]["withholding"] == D("8") and result["paid"]["bank_fees"] == D("4.50")
    assert result["paid"]["total"] == D("1") + D("1.8") + D("8") + D("4.50")
    # 102 units at the NAV moved by Sopra Steria since its date: 12 × 200 / 180; 1.2 % a year of that.
    assert rated["funds"][0]["value"] == D("102") * D("12") * D("200") / D("180")
    assert rated["ongoing_charges_yearly"] == rated["funds"][0]["value"] * D("1.2") / 100
    assert rated["ongoing_charges_horizon"]["amount"] == rated["ongoing_charges_yearly"] * 10


def test_allocation_targets_and_contribution(app_db, book):
    with app_db() as db:
        groups = {row.seed_key: row for row in db.query(AssetGroup)}
        groups["cash"].target_pct = D("20")
        groups["stocks"].target_pct = D("60")
        groups["employee_savings"].target_pct = D("20")
        db.commit()
        result = allocation(db, TODAY, contribution=D("1000"))
    lines = {line["name"]: line for line in result["groups"]}
    total = result["total"]
    assert total == lines["Liquidités"]["amount"] + lines["Bourse"]["amount"] + lines["Épargne salariale"]["amount"]
    assert result["target_sum_pct"] == 100
    assert sum(line["contribution"] for line in lines.values()) == D("1000")
    assert sum(line["rebalance"] for line in lines.values()) == D("1000")
    # The contribution goes only to groupings under their target.
    for line in lines.values():
        assert line["contribution"] == 0 or line["amount"] < (total + 1000) * line["target_pct"] / 100


def test_monthly_report(app_db, book):
    with app_db() as db:
        report = monthly_report(db, date(2026, 11, 1))
    assert report["label"] == "novembre 2026"
    assert report["cash"]["income"] == D("2500") and report["cash"]["spending"] == D("-804.50")
    assert report["fees"]["bank_fees"] == D("4.50")
    securities = report["securities"]
    assert securities["start"] == D("1100") and securities["end"] == D("1320") and securities["market_change"] == D("220")
    assert [m["symbol"] for m in report["movers"]["up"]] == ["TTE.PA"]
    assert report["movers"]["down"] == []  # Sopra Steria is held only through the fund
    assert report["net_worth"]["manual_balances"] is True
    assert previous_month(date(2027, 1, 3)) == date(2026, 12, 1)


@pytest.fixture
def client(app_db, monkeypatch):
    monkeypatch.setattr(settings_api, "TRUSTED_SETTINGS_ORIGINS", ("http://testserver",))
    app = as_owner(FastAPI())
    for router in (groups_router, insights_router, instruments_router, portfolio_router):
        app.include_router(router)
    return app, TestClient(app, headers={"Origin": "http://testserver"})


def test_api_routes(client, book):
    app, http = client
    assert http.get("/api/income", params={"year": 2026}).json()["received"]["net"] == "40.00"
    assert http.get("/api/fees", params={"year": 2026}).json()["paid"]["withholding"] == "8.00"
    report = http.get("/api/reports/monthly", params={"month": "2026-11"}).json()
    assert report["month"] == "2026-11" and report["cash"]["income"] == "2500.00"
    assert http.get("/api/reports/monthly", params={"month": "2026-13"}).status_code == 422
    assert http.get("/api/portfolio/allocation", params={"contribution": "500"}).json()["contribution"] == "500.00"


def test_targets_cannot_exceed_100(client, app_db, book):
    _, http = client
    groups = http.get("/api/groups").json()
    assert http.patch(f"/api/groups/{groups[0]['id']}", json={"target_pct": "70"}).json()["target_pct"] == "70.00"
    refused = http.patch(f"/api/groups/{groups[1]['id']}", json={"target_pct": "40"})
    assert refused.status_code == 422
    assert http.patch(f"/api/groups/{groups[0]['id']}", json={"target_pct": None}).json()["target_pct"] is None


def test_ongoing_charges_are_editable(client, book):
    _, http = client
    response = http.patch(f"/api/instruments/{book['fund']}", json={"ongoing_charges_pct": "0.85"})
    assert response.status_code == 200 and response.json()["ongoing_charges_pct"] == "0.8500"
    assert http.patch(f"/api/instruments/{book['fund']}", json={"ongoing_charges_pct": "50"}).status_code == 422
    assert http.patch("/api/instruments/999", json={"ongoing_charges_pct": "1"}).status_code == 404


def test_members_only_see_their_accounts(client, book):
    app, http = client
    member = AppUser(username="bob", display_name="Bob", role="member")
    app.dependency_overrides[account_scope] = lambda: AccountScope(member, {book["bank"]}, {book["bank"]})
    assert http.get("/api/income", params={"year": 2026}).json()["received"]["count"] == 0
    assert http.get("/api/fees", params={"year": 2026}).json()["paid"]["total"] == "4.50"


def test_monthly_report_notification_once_without_figures(app_db, monkeypatch):
    from models.schema import PushSubscription
    from services import notifications

    sent = []
    monkeypatch.setattr(notifications, "deliver", lambda db, user_id, title, body, url="/": sent.append((title, body, url)) or 1)
    with app_db() as db:
        user = AppUser(username="owner", display_name="Owner", role="admin")
        db.add(user)
        db.flush()
        db.add(PushSubscription(user_id=user.id, endpoint="https://p.example/1", endpoint_hash="h" * 64,
                                p256dh="k", auth="a"))
        db.commit()
        assert notifications.monthly_report_alert(db, date(2026, 12, 2)) == 1
        assert notifications.monthly_report_alert(db, date(2026, 12, 20)) == 0
        assert notifications.monthly_report_alert(db, date(2027, 1, 1)) == 1
    assert sent[0] == ("Votre bilan de novembre 2026 est prêt", "Patrimoine, revenus, dépenses et frais du mois.",
                       "/#/report?mois=2026-11")
    assert not any(character.isdigit() for character in sent[0][1])


def test_edge_cases_sold_lines_fee_rows_missing_values(app_db, book):
    """Sold holdings, account fees, a fund without value, a share without price, an empty net worth."""
    with app_db() as db:
        cto = db.get(Account, book["cto"])
        orphan = Instrument(symbol="NOPRICE", name="Sans cours", kind="share")
        gone = Instrument(symbol="GONE.PA", name="Vendue", kind="share")
        nonav = Instrument(symbol="NONAV", name="Fonds sans VL", kind="fund")
        db.add_all([orphan, gone, nonav])
        db.flush()
        db.add_all([
            Transaction(account_id=cto.id, kind="fee", date=date(2026, 3, 1), amount=D("3"), fees=D("0.5")),
            Transaction(account_id=cto.id, instrument_id=orphan.id, kind="buy", date=date(2026, 4, 1),
                        quantity=D("1"), unit_price=D("10")),
            Transaction(account_id=cto.id, instrument_id=gone.id, kind="buy", date=date(2026, 1, 2),
                        quantity=D("1"), unit_price=D("10")),
            Transaction(account_id=cto.id, instrument_id=gone.id, kind="dividend", date=date(2026, 3, 2),
                        amount=D("1")),
            Transaction(account_id=cto.id, instrument_id=gone.id, kind="sell", date=date(2026, 4, 2),
                        quantity=D("1"), unit_price=D("12")),
            Transaction(account_id=book["pee"], instrument_id=nonav.id, kind="buy", date=date(2026, 6, 1),
                        quantity=D("5"), unit_price=D("10")),
        ])
        db.commit()
        paid = fees(db, 2026, TODAY)
        assert paid["accounts"][0]["account_fees"] == D("3.5")
        missing = next(line for line in paid["funds"] if line["symbol"] == "NONAV")
        assert missing["incomplete"] is True and missing["yearly"] is None
        result = income(db, 2026, TODAY)
        # The sold share's dividend counts as received, but it is no longer a holding line.
        assert result["received"]["count"] == 4
        assert "GONE.PA" not in {line["symbol"] for line in result["holdings"]}
        assert "NOPRICE" not in {line["symbol"] for line in result["holdings"]}
        report = monthly_report(db, date(2026, 11, 1), {book["cto"], book["bank"]})
        assert "NOPRICE" not in {move["symbol"] for move in report["movers"]["up"] + report["movers"]["down"]}
        assert report["net_worth"]["manual_balances"] is True


def test_allocation_with_nothing_held(app_db):
    with app_db() as db:
        group = db.get(AssetGroup, default_group_id(db, "cto"))
        group.target_pct = D("50")
        db.commit()
        result = allocation(db, TODAY, None, D("100"))
    line = next(line for line in result["groups"] if line["group_id"] == group.id)
    assert line["current_pct"] is None and line["gap_pct"] is None
    assert line["contribution"] == D("50") and result["unallocated"] == D("50")


def test_empty_instrument_patch_changes_nothing(client, book):
    _, http = client
    http.patch(f"/api/instruments/{book['fund']}", json={"ongoing_charges_pct": "0.85"})
    response = http.patch(f"/api/instruments/{book['fund']}", json={})
    assert response.status_code == 200 and response.json()["ongoing_charges_pct"] == "0.8500"


def test_group_patch_without_target_keeps_it(client, book):
    _, http = client
    group = http.get("/api/groups").json()[0]
    http.patch(f"/api/groups/{group['id']}", json={"target_pct": "30"})
    response = http.patch(f"/api/groups/{group['id']}", json={"name": "Trésorerie"})
    assert response.json()["target_pct"] == "30.00" and response.json()["name"] == "Trésorerie"

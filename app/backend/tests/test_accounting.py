from datetime import date
from decimal import Decimal

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.portfolio import router as portfolio_router
from models.schema import Account, FundNav, Instrument, PriceDaily, Transaction
from services.accounting import account_summary, exposure_by_group, positions
from auth_helpers import as_owner

TODAY = date(2026, 11, 27)
D = Decimal


@pytest.fixture
def db(app_db):
    with app_db() as session:
        yield session


def _account(db, kind="cto", name=None):
    account = Account(name=name or kind, kind=kind, broker="Broker")
    db.add(account)
    db.flush()
    return account


def _share(db, symbol="AAA.PA"):
    instrument = Instrument(symbol=symbol, name=symbol, kind="share")
    db.add(instrument)
    db.flush()
    return instrument


def _fund(db, tracked, symbol="FCPE-SOPRA"):
    fund = Instrument(symbol=symbol, name="FCPE Sopra Steria Actions", kind="fund", tracks_instrument_id=tracked.id)
    db.add(fund)
    db.flush()
    return fund


def _tx(db, account, instrument, kind, day, quantity=None, price=None, fees=0, amount=None, unlock=None):
    tx = Transaction(account_id=account.id, instrument_id=instrument.id if instrument else None, kind=kind,
                     date=day, quantity=quantity, unit_price=price, fees=fees, amount=amount, unlock_date=unlock)
    db.add(tx)
    db.flush()
    return tx


def _close(db, instrument, day, close):
    db.add(PriceDaily(instrument_id=instrument.id, date=day, open=close, high=close, low=close, close=close,
                      volume=1))
    db.flush()


def _only(db, as_of=TODAY):
    [position] = positions(db, as_of)
    return position


def test_pmp_includes_buy_fees(db):
    account, share = _account(db), _share(db)
    _tx(db, account, share, "buy", date(2026, 1, 5), 10, 100, fees=2)
    position = _only(db)
    assert position.pmp == D("100.2")
    assert position.invested == D("1002")


def test_partial_sell_realised_gain(db):
    account, share = _account(db), _share(db)
    _tx(db, account, share, "buy", date(2026, 1, 5), 10, 100, fees=2)
    _tx(db, account, share, "sell", date(2026, 2, 5), 4, 120, fees=1)
    position = _only(db)
    assert position.realised == D("78.2")
    assert position.quantity == D("6")
    assert position.pmp == D("100.2")


def test_backdated_buy_recomputes_pmp(db):
    account, share = _account(db), _share(db)
    _tx(db, account, share, "buy", date(2026, 3, 1), 10, 100)
    _tx(db, account, share, "sell", date(2026, 3, 10), 10, 110)
    _tx(db, account, share, "buy", date(2026, 2, 1), 10, 80)  # entered later, dated earlier
    position = _only(db)
    # pmp 90 when the sell happens: realised = 10 * (110 - 90)
    assert position.realised == D("200")
    assert position.quantity == D("10")
    assert position.pmp == D("90")


def test_same_day_buy_then_sell_ordering(db):
    account, share = _account(db), _share(db)
    sell = _tx(db, account, share, "sell", date(2026, 1, 5), 5, 110)
    _tx(db, account, share, "buy", date(2026, 1, 5), 10, 100)
    assert sell.id < 2
    position = _only(db)
    assert position.quantity == D("5")
    assert position.realised == D("50")


def test_no_price_marks_missing_and_totals_incomplete(db):
    account, priced, unpriced = _account(db), _share(db, "AAA.PA"), _share(db, "BBB.PA")
    _tx(db, account, priced, "buy", date(2026, 1, 5), 10, 100)
    _tx(db, account, unpriced, "buy", date(2026, 1, 5), 1, 50)
    _close(db, priced, TODAY, 110)
    by_symbol = {position.symbol: position for position in positions(db, TODAY)}
    assert by_symbol["BBB.PA"].missing == "no_price" and by_symbol["BBB.PA"].value is None
    assert by_symbol["AAA.PA"].value == D("1100") and by_symbol["AAA.PA"].unrealised == D("100")
    [summary] = account_summary(db, TODAY)
    assert summary["value"] == D("1100")
    assert summary["incomplete"] is True


def test_fcpe_estimate_from_tracked_close(db):
    account, share = _account(db, "employee_savings"), _share(db, "SOP.PA")
    fund = _fund(db, share)
    _tx(db, account, fund, "buy", date(2026, 1, 5), 10, 45)
    db.add(FundNav(instrument_id=fund.id, date=date(2026, 11, 2), nav=50))
    db.flush()
    _close(db, share, date(2026, 11, 2), 100)
    _close(db, share, TODAY, 110)
    position = next(p for p in positions(db, TODAY) if p.kind == "fund")
    assert position.value == D("550")
    assert position.value_is_estimate is True
    assert position.price_date == TODAY
    assert position.group == "SOP.PA"


def test_fcpe_without_nav_missing(db):
    account, share = _account(db, "employee_savings"), _share(db, "SOP.PA")
    fund = _fund(db, share)
    _tx(db, account, fund, "buy", date(2026, 1, 5), 10, 45)
    _close(db, share, TODAY, 110)
    position = _only(db)
    assert position.missing == "no_nav"
    assert position.value is None


def test_fcpe_nav_after_last_close_uses_nav_unchanged(db):
    account, share = _account(db, "employee_savings"), _share(db, "SOP.PA")
    fund = _fund(db, share)
    _tx(db, account, fund, "buy", date(2026, 1, 5), 10, 45)
    _close(db, share, date(2026, 11, 20), 100)
    db.add(FundNav(instrument_id=fund.id, date=date(2026, 11, 25), nav=52))
    db.flush()
    position = _only(db)
    assert position.value == D("520")
    assert position.value_is_estimate is False
    assert position.price_date == date(2026, 11, 25)


def test_fcpe_nav_before_first_tracked_close_uses_nav_unchanged(db):
    account, share = _account(db, "employee_savings"), _share(db, "SOP.PA")
    fund = _fund(db, share)
    _tx(db, account, fund, "buy", date(2026, 1, 5), 10, 45)
    db.add(FundNav(instrument_id=fund.id, date=date(2026, 1, 5), nav=45))
    db.flush()
    _close(db, share, TODAY, 110)
    position = _only(db)
    assert position.value == D("450")
    assert position.value_is_estimate is False


def test_tax_cto_and_employee_savings(db):
    cto, pee = _account(db, "cto"), _account(db, "employee_savings")
    share, other = _share(db, "AAA.PA"), _share(db, "SOP.PA")
    fund = _fund(db, other)
    _tx(db, cto, share, "buy", date(2026, 1, 5), 10, 100)
    _tx(db, pee, fund, "buy", date(2026, 1, 5), 10, 100)
    _close(db, share, TODAY, 150)
    db.add(FundNav(instrument_id=fund.id, date=TODAY, nav=150))
    db.flush()
    by_symbol = {position.symbol: position for position in positions(db, TODAY)}
    assert by_symbol["AAA.PA"].tax_if_sold == D("157")  # 31.4 % of 500 (PFU 2026)
    assert by_symbol["AAA.PA"].net_if_sold == D("1343")
    assert by_symbol["FCPE-SOPRA"].tax_if_sold == D("93")  # 18.6 % of 500


def test_no_tax_on_a_loss(db):
    account, share = _account(db), _share(db)
    _tx(db, account, share, "buy", date(2026, 1, 5), 10, 100)
    _close(db, share, TODAY, 90)
    assert _only(db).tax_if_sold == D("0")


def test_exposure_groups_fund_with_tracked_share(db):
    cto, pee = _account(db, "cto"), _account(db, "employee_savings")
    sop, other = _share(db, "SOP.PA"), _share(db, "AAA.PA")
    fund = _fund(db, sop)
    _tx(db, cto, sop, "buy", date(2026, 1, 5), 1, 100)
    _tx(db, cto, other, "buy", date(2026, 1, 5), 1, 100)
    _tx(db, pee, fund, "buy", date(2026, 1, 5), 2, 100)
    _close(db, sop, TODAY, 100)
    _close(db, other, TODAY, 100)
    db.add(FundNav(instrument_id=fund.id, date=TODAY, nav=100))
    db.flush()
    exposure = exposure_by_group(positions(db, TODAY))
    assert exposure == {"SOP.PA": D("75"), "AAA.PA": D("25")}


def test_locked_quantity_and_next_unlock(db):
    pee, sop = _account(db, "employee_savings"), _share(db, "SOP.PA")
    fund = _fund(db, sop)
    _tx(db, pee, fund, "buy", date(2022, 1, 5), 4, 100, unlock=date(2026, 6, 1))
    _tx(db, pee, fund, "buy", date(2025, 1, 5), 6, 100, unlock=date(2030, 6, 1))
    position = _only(db)
    assert position.locked_quantity == D("6")
    assert position.next_unlock == date(2030, 6, 1)


def test_cash_only_when_deposit_exists(db):
    cto, other = _account(db, "cto"), _account(db, "cto", name="sans dépôt")
    share = _share(db)
    _tx(db, cto, None, "deposit", date(2026, 1, 1), amount=2000)
    _tx(db, cto, share, "buy", date(2026, 1, 5), 10, 100, fees=1)
    _tx(db, cto, share, "dividend", date(2026, 6, 1), amount=30)
    _tx(db, other, share, "buy", date(2026, 1, 5), 1, 100)
    summaries = {summary["name"]: summary for summary in account_summary(db, TODAY)}
    assert summaries["cto"]["cash"] == D("1029")
    assert summaries["cto"]["dividends"] == D("30")
    assert summaries["sans dépôt"]["cash"] is None


def test_closed_position_hidden_by_default(db):
    account, share = _account(db), _share(db)
    _tx(db, account, share, "buy", date(2026, 1, 5), 10, 100)
    _tx(db, account, share, "sell", date(2026, 2, 5), 10, 120)
    assert positions(db, TODAY) == []
    [closed] = positions(db, TODAY, include_closed=True)
    assert closed.realised == D("200")
    [summary] = account_summary(db, TODAY)
    assert summary["realised"] == D("200")


def test_portfolio_endpoint_shape(app_db):
    with app_db.begin() as session:
        account, share = _account(session), _share(session)
        _tx(session, account, share, "buy", date(2026, 1, 5), 10, 100)
        _close(session, share, TODAY, 110)
    app = as_owner(FastAPI())
    app.include_router(portfolio_router)
    body = TestClient(app).get(f"/api/portfolio?as_of={TODAY.isoformat()}").json()
    assert body["totals"] == {"value": "1100.00", "invested": "1000.00", "unrealised": "100.00",
                              "realised": "0.00", "dividends": "0.00", "incomplete": False}
    assert body["positions"][0]["quantity"] == "10.000000"
    assert body["exposure"] == [{"group": "AAA.PA", "name": "AAA.PA", "weight_pct": "100.00"}]
    assert body["accounts"][0]["value"] == "1100.00"


def test_tax_rates_come_from_settings(db, monkeypatch):
    import services.accounting as accounting

    monkeypatch.setattr(accounting, "get_setting", lambda key, default=None: {"TAX_RATE_CTO": 0.30}.get(key, default))
    account, share = _account(db), _share(db)
    _tx(db, account, share, "buy", date(2026, 1, 5), 10, 100)
    _close(db, share, TODAY, 150)
    assert _only(db).tax_if_sold == D("150")


def test_pea_after_tax_uses_social_charges(db):
    pea, share = _account(db, "pea"), _share(db)
    _tx(db, pea, share, "buy", date(2026, 1, 5), 10, 100)
    _close(db, share, TODAY, 150)
    position = _only(db)
    assert position.tax_if_sold == D("93")  # 18.6 % of 500 (prélèvements sociaux 2026)
    assert position.tax_note


def test_transfer_moves_cost_basis(db):
    pee = _account(db, "employee_savings")
    share = _share(db, "SOP.PA")
    fund_a, fund_b = _fund(db, share, "FUND-A"), _fund(db, share, "FUND-B")
    _tx(db, pee, fund_a, "buy", date(2026, 1, 5), 10, 100)
    _tx(db, pee, fund_a, "transfer_out", date(2026, 3, 1), 10, 120)
    _tx(db, pee, fund_b, "transfer_in", date(2026, 3, 1), 20, 60, amount=1000)
    for fund in (fund_a, fund_b):
        db.add(FundNav(instrument_id=fund.id, date=TODAY, nav=60))
    db.flush()
    by_symbol = {position.symbol: position for position in positions(db, TODAY, include_closed=True)}
    assert "FUND-A" not in by_symbol  # fully switched out, nothing realised
    assert by_symbol["FUND-B"].invested == D("1000") and by_symbol["FUND-B"].pmp == D("50")


def test_tax_on_buy_and_dividend(db):
    account, share = _account(db), _share(db)
    buy = _tx(db, account, share, "buy", date(2026, 1, 5), 10, 100)
    buy.tax = D("3")  # TTF is part of the acquisition cost
    dividend = _tx(db, account, share, "dividend", date(2026, 6, 1), amount=50)
    dividend.tax = D("6.40")  # withholding
    _close(db, share, TODAY, 100)
    position = _only(db)
    assert position.invested == D("1003") and position.dividends == D("43.60")

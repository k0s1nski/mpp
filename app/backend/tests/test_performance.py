from datetime import date, timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.portfolio import router as portfolio_router
from models.schema import Account, Instrument, PriceDaily, Transaction
from services.performance import benchmark_return, investor_flows, portfolio_flows, twr, value_series, xirr
from auth_helpers import as_owner


@pytest.fixture
def db(app_db):
    with app_db() as session:
        yield session


def _setup(db):
    account = Account(name="CTO", kind="cto", broker="TR")
    share = Instrument(symbol="AAA.PA", name="AAA", kind="share")
    db.add_all([account, share])
    db.flush()
    return account, share


def _close(db, instrument, day, close):
    db.add(PriceDaily(instrument_id=instrument.id, date=day, open=close, high=close, low=close, close=close, volume=1))
    db.flush()


def _buy(db, account, share, day, quantity, price, fees=0):
    db.add(Transaction(account_id=account.id, instrument_id=share.id, kind="buy", date=day, quantity=quantity,
                       unit_price=price, fees=fees))
    db.flush()


def test_xirr_single_year_ten_percent():
    assert xirr([(date(2025, 1, 1), -1000.0), (date(2026, 1, 1), 1100.0)]) == pytest.approx(0.10, abs=1e-4)


def test_xirr_two_deposits():
    flows = [(date(2025, 1, 1), -1000.0), (date(2025, 7, 1), -1000.0), (date(2026, 1, 1), 2150.0)]
    rate = xirr(flows)
    assert rate is not None and 0.09 < rate < 0.11


def test_xirr_none_without_sign_change():
    assert xirr([(date(2025, 1, 1), -1000.0), (date(2026, 1, 1), -10.0)]) is None
    assert xirr([]) is None


def test_twr_ignores_deposit_timing():
    series = [{"date": date(2026, 1, 1), "value": 1000.0}, {"date": date(2026, 1, 2), "value": 1000.0},
              {"date": date(2026, 1, 3), "value": 2000.0}]
    flows = {date(2026, 1, 1): 1000.0, date(2026, 1, 3): 1000.0}
    assert twr(series, flows) == pytest.approx(0.0)


def test_twr_chains_returns():
    series = [{"date": date(2026, 1, 1), "value": 1000.0}, {"date": date(2026, 1, 2), "value": 1100.0},
              {"date": date(2026, 1, 3), "value": 2200.0}]
    flows = {date(2026, 1, 1): 1000.0, date(2026, 1, 3): 1100.0}  # doubled holdings at 1100 value
    assert twr(series, flows) == pytest.approx(0.10)


def test_benchmark_return_from_index_closes(db):
    index = Instrument(symbol="^FCHI", name="CAC 40", kind="index")
    db.add(index)
    db.flush()
    _close(db, index, date(2026, 1, 2), 7000)
    _close(db, index, date(2026, 6, 1), 7700)
    assert benchmark_return(db, date(2026, 1, 1), date(2026, 6, 30)) == pytest.approx(0.10)
    assert benchmark_return(db, date(2027, 1, 1), date(2027, 6, 30)) is None


def test_series_carries_last_close_over_missing_days(db):
    account, share = _setup(db)
    other = Instrument(symbol="BBB.PA", name="BBB", kind="share")
    db.add(other)
    db.flush()
    _buy(db, account, share, date(2026, 1, 5), 10, 100)
    _close(db, share, date(2026, 1, 5), 100)
    _close(db, other, date(2026, 1, 6), 50)  # AAA has no close that day
    _close(db, share, date(2026, 1, 7), 110)
    series = value_series(db, date(2026, 1, 5), date(2026, 1, 7))
    assert [(point["date"], point["value"]) for point in series] == [
        (date(2026, 1, 5), 1000.0), (date(2026, 1, 6), 1000.0), (date(2026, 1, 7), 1100.0)]
    assert series[0]["invested"] == 1000.0


def test_flows_signs(db):
    account, share = _setup(db)
    _buy(db, account, share, date(2026, 1, 5), 10, 100, fees=1)
    db.add(Transaction(account_id=account.id, instrument_id=share.id, kind="dividend", date=date(2026, 3, 1),
                       amount=20))
    db.flush()
    assert portfolio_flows(db, None) == {date(2026, 1, 5): 1001.0, date(2026, 3, 1): -20.0}
    assert investor_flows(db, None) == [(date(2026, 1, 5), -1001.0), (date(2026, 3, 1), 20.0)]


def test_performance_endpoint(app_db):
    with app_db.begin() as session:
        account, share = _setup(session)
        index = Instrument(symbol="^FCHI", name="CAC 40", kind="index")
        session.add(index)
        session.flush()
        _buy(session, account, share, date(2025, 11, 27), 10, 100)
        for day, close, index_close in ((date(2025, 11, 27), 100, 8000), (date(2026, 11, 27), 110, 8400)):
            _close(session, share, day, close)
            _close(session, index, day, index_close)
    app = as_owner(FastAPI())
    app.include_router(portfolio_router)
    body = TestClient(app).get("/api/portfolio/performance?as_of=2026-11-27").json()
    assert body["start"] == "2025-11-27"
    assert body["xirr"] == pytest.approx(0.10, abs=1e-3)
    assert body["twr"] == pytest.approx(0.10, abs=1e-9)
    assert body["benchmark"] == {"symbol": "^FCHI", "return": pytest.approx(0.05)}
    assert [point["value"] for point in body["series"]] == [1000.0, 1100.0]


def test_performance_endpoint_empty(app_db):
    app = as_owner(FastAPI())
    app.include_router(portfolio_router)
    body = TestClient(app).get("/api/portfolio/performance").json()
    assert body == {"start": None, "series": [], "xirr": None, "twr": None, "incomplete": False,
                    "benchmark": {"symbol": "^FCHI", "return": None}}


def test_series_matches_daily_positions_with_fund_and_sale(db):
    from datetime import timedelta

    from models.schema import FundNav
    from services.accounting import positions

    account, share = _setup(db)
    pee = Account(name="PEE", kind="employee_savings", broker="Amundi")
    sop = Instrument(symbol="SOP.PA", name="Sopra", kind="share")
    db.add_all([pee, sop])
    db.flush()
    fund = Instrument(symbol="FCPE", name="FCPE", kind="fund", tracks_instrument_id=sop.id)
    db.add(fund)
    db.flush()
    start = date(2026, 1, 5)
    _buy(db, account, share, start, 10, 100, fees=2)
    _buy(db, pee, fund, start + timedelta(days=1), 5, 40)
    db.add(Transaction(account_id=account.id, instrument_id=share.id, kind="sell", date=start + timedelta(days=3),
                       quantity=4, unit_price=120, fees=1))
    db.add(FundNav(instrument_id=fund.id, date=start + timedelta(days=2), nav=41))
    db.flush()
    for offset in range(6):
        _close(db, share, start + timedelta(days=offset), 100 + offset)
        _close(db, sop, start + timedelta(days=offset), 200 + 3 * offset)
    series = value_series(db, start, start + timedelta(days=5))
    for point in series:
        expected = [p for p in positions(db, point["date"]) if p.value is not None]
        assert point["value"] == pytest.approx(sum(float(p.value) for p in expected))
        assert point["invested"] == pytest.approx(sum(float(p.invested) for p in expected))


def test_twr_ignores_a_holding_until_it_is_priced(db):
    from models.schema import FundNav
    from services.performance import performance

    account, share = _setup(db)
    pee = Account(name="PEE", kind="employee_savings", broker="Amundi")
    sop = Instrument(symbol="SOP.PA", name="Sopra", kind="share")
    db.add_all([pee, sop])
    db.flush()
    fund = Instrument(symbol="FCPE", name="FCPE", kind="fund", tracks_instrument_id=sop.id)
    db.add(fund)
    db.flush()
    start = date(2026, 1, 5)
    _buy(db, account, share, start, 10, 100)
    _buy(db, pee, fund, start, 100, 40)  # no NAV yet: unpriced
    for offset in range(5):
        _close(db, share, start + timedelta(days=offset), 100)  # flat
    db.add(FundNav(instrument_id=fund.id, date=start + timedelta(days=3), nav=45))
    db.flush()
    result = performance(db, start + timedelta(days=4))
    assert result["twr"] == pytest.approx(0.0, abs=1e-9)  # nothing moved once priced
    assert [point["value"] for point in result["series"]] == [1000.0, 1000.0, 1000.0, 5500.0, 5500.0]


def test_xirr_ignores_unpriced_holdings_and_flags_incomplete(db):
    from services.performance import performance

    account, share = _setup(db)
    pee = Account(name="PEE", kind="employee_savings", broker="Amundi")
    db.add(pee)
    db.flush()
    fund = Instrument(symbol="FCPE", name="FCPE", kind="fund", tracks_instrument_id=share.id)
    db.add(fund)
    db.flush()
    _buy(db, account, share, date(2025, 11, 27), 10, 100)
    _buy(db, pee, fund, date(2025, 11, 27), 10, 100)  # no NAV entered yet
    _close(db, share, date(2025, 11, 27), 100)
    _close(db, share, date(2026, 11, 27), 110)
    result = performance(db, date(2026, 11, 27))
    assert result["xirr"] == pytest.approx(0.10, abs=1e-3)
    assert result["incomplete"] is True


def test_fee_with_instrument_lowers_returns(db):
    from services.performance import performance

    account, share = _setup(db)
    _buy(db, account, share, date(2025, 1, 6), 10, 100)
    db.add(Transaction(account_id=account.id, instrument_id=share.id, kind="fee", date=date(2025, 1, 7), amount=50))
    db.flush()
    for day in (date(2025, 1, 6), date(2025, 1, 7), date(2026, 1, 6)):
        _close(db, share, day, 100)
    result = performance(db, date(2026, 1, 6))
    assert result["twr"] == pytest.approx(-0.05)
    assert result["xirr"] == pytest.approx(-0.0476, abs=1e-3)
    assert result["incomplete"] is False

from dataclasses import dataclass
from datetime import date, timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import api.settings as settings_api
from api.holdings import router as holdings_router
from api.signals import router as signals_router
from models.schema import (
    Account,
    CorporateEvent,
    FundNav,
    FundamentalSnapshot,
    HoldingRule,
    Instrument,
    PriceDaily,
    Signal,
    Transaction,
)
from services.signals import SignalContext, Thresholds, compute_signals, evaluate
from auth_helpers import as_owner

TODAY = date(2026, 11, 27)


@dataclass
class Levels:
    target_weight_pct: float | None = None
    buy_below: float | None = None
    sell_above: float | None = None
    stop: float | None = None


def linear(start: float, end: float, count: int = 300) -> list[float]:
    return [start + (end - start) * index / (count - 1) for index in range(count)]


def ctx(closes, **fields) -> SignalContext:
    defaults = dict(closes=closes, highs=list(closes), today=TODAY, fundamentals_history=[], events=[], rule=None,
                    weight=None, locked_all=False, next_unlock=None)
    defaults.update(fields)
    return SignalContext(**defaults)


def effects(result) -> dict[str, int]:
    return {reason.rule: reason.effect for reason in result.reasons}


def test_uptrend_with_buy_below_is_buy_zone():
    result = evaluate(ctx(linear(100, 160), rule=Levels(buy_below=170)), Thresholds())
    assert effects(result)["trend"] == 1
    assert effects(result)["buy_below"] == 2
    assert result.score == 3 and result.status == "buy_zone"


def test_downtrend_and_concentration_is_sell_zone():
    result = evaluate(ctx(linear(160, 100), weight=0.30), Thresholds())
    assert effects(result)["trend"] == -1
    assert effects(result)["concentration"] == -1
    assert result.status == "sell_zone"


def test_extended_concentrated_above_sell_level_is_sell_zone():
    closes = [100 * 1.004 ** index for index in range(300)]  # steep rise: close far above SMA200
    result = evaluate(ctx(closes, weight=0.20, rule=Levels(sell_above=300)), Thresholds())
    assert effects(result)["extension"] == -1
    assert effects(result)["sell_above"] == -2
    assert effects(result)["concentration"] == -1
    assert result.status == "sell_zone"


def test_target_weight_overrides_default_concentration():
    result = evaluate(ctx(linear(100, 101), weight=0.20, rule=Levels(target_weight_pct=25)), Thresholds())
    assert effects(result)["concentration"] == 0


def test_drawdown_in_intact_long_trend_adds_one():
    closes = linear(100, 200, 280) + linear(200, 155, 20)  # 22.5 % below the high, SMA200 still rising
    result = evaluate(ctx(closes), Thresholds())
    assert effects(result)["drawdown"] == 1


def test_short_history_gives_neutral_with_reason():
    result = evaluate(ctx(linear(100, 120, 50)), Thresholds())
    assert result.status == "neutral"
    trend = next(reason for reason in result.reasons if reason.rule == "trend")
    assert trend.effect == 0 and trend.text == "Historique de prix insuffisant"


def test_valuation_disabled_under_one_year():
    history = [(TODAY - timedelta(days=days), 12.0, None) for days in range(0, 200, 10)]
    result = evaluate(ctx(linear(100, 101), fundamentals_history=history), Thresholds())
    valuation = next(reason for reason in result.reasons if reason.rule == "valuation")
    assert valuation.effect == 0 and valuation.text == "Historique de valorisation insuffisant"


def test_cheap_pe_against_own_history_adds_one():
    history = [(TODAY - timedelta(days=400 - index * 10), 10.0 + index % 10, None) for index in range(40)]
    history.append((TODAY, 9.0, None))
    result = evaluate(ctx(linear(100, 101), fundamentals_history=history), Thresholds())
    assert effects(result)["valuation"] == 1


def test_high_yield_counts_as_cheap_without_pe():
    history = [(TODAY - timedelta(days=400 - index * 10), None, 0.02 + 0.001 * (index % 10)) for index in range(40)]
    history.append((TODAY, None, 0.05))
    result = evaluate(ctx(linear(100, 101), fundamentals_history=history), Thresholds())
    assert effects(result)["valuation"] == 1


def test_stop_hit_is_sell_zone_score():
    result = evaluate(ctx([100.0] * 300, rule=Levels(stop=150)), Thresholds())
    assert effects(result)["stop"] == -2
    assert result.status == "sell_zone"


def test_locked_fund_never_sell_zone():
    result = evaluate(ctx([100.0] * 300, rule=Levels(stop=150), locked_all=True, next_unlock=date(2029, 6, 1)),
                      Thresholds())
    assert result.status == "neutral"
    assert any(reason.text == "Parts bloquées jusqu'au 2029-06-01" for reason in result.reasons)


def test_event_reason_has_zero_effect():
    result = evaluate(ctx(linear(100, 101), events=[("earnings", TODAY + timedelta(days=5)),
                                                    ("ex_dividend", TODAY + timedelta(days=40))]), Thresholds())
    events = [reason for reason in result.reasons if reason.rule == "event"]
    assert len(events) == 1
    assert events[0].effect == 0 and "2026-12-02" in events[0].text and "Résultats" in events[0].text


def test_thresholds_read_from_settings(monkeypatch):
    import services.signals as signals

    monkeypatch.setattr(signals, "get_setting", lambda key, default=None: {"SIGNAL_CONCENTRATION": 0.25}.get(key, default))
    assert Thresholds.from_settings().concentration == 0.25
    assert Thresholds.from_settings().sma_long == 200


# --- integration -----------------------------------------------------------------------------------------------


def _prices(session, instrument, closes, end=TODAY):
    for offset, close in enumerate(reversed(closes)):
        day = end - timedelta(days=offset)
        session.add(PriceDaily(instrument_id=instrument.id, date=day, open=close, high=close, low=close, close=close,
                               volume=1))


@pytest.fixture
def seeded(app_db):
    with app_db.begin() as session:
        cto = Account(name="CTO", kind="cto", broker="TR")
        pee = Account(name="PEE", kind="employee_savings", broker="Amundi")
        sop = Instrument(symbol="SOP.PA", name="Sopra Steria", kind="share")
        other = Instrument(symbol="AAA.PA", name="AAA", kind="share")
        session.add_all([cto, pee, sop, other])
        session.flush()
        fund = Instrument(symbol="FCPE", name="FCPE Sopra", kind="fund", tracks_instrument_id=sop.id)
        session.add(fund)
        session.flush()
        _prices(session, sop, linear(160, 100))
        _prices(session, other, linear(100, 100.5))
        session.add_all([
            Transaction(account_id=cto.id, instrument_id=other.id, kind="buy", date=TODAY - timedelta(days=200),
                        quantity=10, unit_price=100, fees=0),
            Transaction(account_id=pee.id, instrument_id=fund.id, kind="buy", date=TODAY - timedelta(days=200),
                        quantity=100, unit_price=40, fees=0, unlock_date=date(2029, 6, 1)),
            FundNav(instrument_id=fund.id, date=TODAY, nav=40),
            CorporateEvent(instrument_id=sop.id, kind="earnings", date=TODAY + timedelta(days=3)),
            FundamentalSnapshot(instrument_id=sop.id, date=TODAY, pe=14.0),
        ])
        ids = {"sop": sop.id, "other": other.id, "fund": fund.id}
    return app_db, ids


def test_compute_signals_for_fund_uses_tracked_prices_and_group_weight(seeded):
    app_db, ids = seeded
    with app_db() as session:
        assert compute_signals(session, TODAY) == 2
        session.commit()
        fund_signal = session.query(Signal).filter_by(instrument_id=ids["fund"]).one()
        rules = {reason["rule"]: reason for reason in fund_signal.reasons}
        assert rules["trend"]["effect"] == -1  # SOP.PA falls
        assert rules["concentration"]["effect"] == -1  # 4000 of 5005 is SOP group
        assert fund_signal.status == "neutral"  # would be sell_zone, but all units are locked
        assert any(reason["rule"] == "event" for reason in fund_signal.reasons)
        assert session.query(Signal).filter_by(instrument_id=ids["other"]).one().status == "neutral"
        assert compute_signals(session, TODAY) == 2  # upsert, no duplicate
        session.commit()
        assert session.query(Signal).count() == 2


@pytest.fixture
def client(seeded, monkeypatch):
    monkeypatch.setattr(settings_api, "TRUSTED_SETTINGS_ORIGINS", ("http://testserver",))
    app = as_owner(FastAPI())
    app.include_router(holdings_router)
    app.include_router(signals_router)
    return TestClient(app, headers={"Origin": "http://testserver"}), seeded[1]


def test_holdings_endpoint_shape(client, monkeypatch):
    import services.holdings as holdings

    monkeypatch.setattr(holdings, "_today", lambda: TODAY)
    test_client, ids = client
    body = test_client.get(f"/api/holdings/{ids['fund']}").json()
    assert body["instrument"]["symbol"] == "FCPE"
    assert body["price_symbol"] == "SOP.PA"
    assert body["positions"][0]["value"] == "4000.00"
    assert body["events_upcoming"] == [{"kind": "earnings", "date": "2026-11-30", "amount": None}]
    assert body["fundamentals_latest"]["pe"] == 14.0
    last = body["prices"][-1]
    assert last["date"] == TODAY.isoformat() and last["sma50"] is not None and last["sma200"] is not None
    assert body["signal"]["status"] == "neutral"
    assert body["rule"] is None
    assert test_client.get("/api/holdings/999").status_code == 404


def test_the_dashboard_chart_goes_back_further_than_other_readers(client, monkeypatch):
    import services.holdings as holdings

    monkeypatch.setattr(holdings, "_today", lambda: TODAY)
    monkeypatch.setattr(holdings, "CHART_PRICE_POINTS", 5)
    test_client, ids = client
    prices = test_client.get(f"/api/holdings/{ids['fund']}").json()["prices"]
    assert len(prices) == 5 and prices[-1]["date"] == TODAY.isoformat()


def test_saving_a_rule_recomputes_the_signal(client, monkeypatch):
    import services.holdings as holdings

    monkeypatch.setattr(holdings, "_today", lambda: TODAY)
    test_client, ids = client
    saved = test_client.put(f"/api/holdings/{ids['other']}/rule", json={"buy_below": 101, "note": "renfort"})
    assert saved.status_code == 200
    assert saved.json()["rule"]["buy_below"] == 101
    reasons = {reason["rule"]: reason for reason in saved.json()["signal"]["reasons"]}
    assert reasons["buy_below"]["effect"] == 2
    assert test_client.put(f"/api/holdings/{ids['other']}/rule", json={"stop": 1},
                           headers={"Origin": "http://evil"}).status_code == 403


def test_signals_endpoint_lists_latest(client, monkeypatch):
    import services.holdings as holdings

    monkeypatch.setattr(holdings, "_today", lambda: TODAY)
    test_client, ids = client
    test_client.put(f"/api/holdings/{ids['other']}/rule", json={"buy_below": 101})
    signals = test_client.get("/api/signals").json()
    assert {item["symbol"]: item["status"] for item in signals} == {"AAA.PA": "buy_zone", "FCPE": "neutral"}
    assert signals[0]["status"] == "buy_zone"  # buy and sell zones first


def test_signals_stage_is_registered(seeded):
    from jobs.daily_collection import STAGE_HANDLERS, run_collection

    assert "signals" in STAGE_HANDLERS
    result = run_collection(stages=("signals",), today=TODAY, provider=object())
    assert result["stages"]["signals"]["detail"] == {"signals": 2}


def test_holding_rule_model_is_unique_per_instrument(seeded):
    app_db, ids = seeded
    with app_db() as session:
        session.add(HoldingRule(instrument_id=ids["other"], stop=1))
        session.commit()
        assert session.query(HoldingRule).count() == 1

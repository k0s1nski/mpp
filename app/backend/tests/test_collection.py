import time
from datetime import date, timedelta

from fastapi import FastAPI
from fastapi.testclient import TestClient

import api.collection as collection_api
import api.settings as settings_api
from jobs.daily_collection import run_collection
from models.schema import (
    Account,
    CorporateEvent,
    FundamentalSnapshot,
    Instrument,
    JobExecution,
    JobRun,
    PriceDaily,
    Transaction,
)
from services.market_data import Event, Fundamentals, PriceBar, ProviderError
from auth_helpers import as_owner

TODAY = date(2026, 11, 27)


class FakeProvider:
    def __init__(self, failing=()):
        self.failing = set(failing)
        self.history_calls: list[tuple[str, date]] = []

    def history(self, symbol, start):
        self.history_calls.append((symbol, start))
        if symbol in self.failing:
            raise ProviderError(f"no data for {symbol}")
        return [PriceBar(TODAY - timedelta(days=1), 10, 11, 9, 10.5, 10.5, 100),
                PriceBar(TODAY, 10.5, 12, 10, 11.5, 11.5, 120)]

    def fundamentals(self, symbol):
        return Fundamentals(pe=12.0, dividend_yield=0.03, sector="Technology")

    def events(self, symbol):
        return [Event("earnings", TODAY + timedelta(days=30))]

    def news(self, symbol):
        return []


def _share(session, symbol, **fields):
    instrument = Instrument(symbol=symbol, name=symbol, kind="share", **fields)
    session.add(instrument)
    session.flush()
    return instrument


def _buy(session, instrument, day):
    account = session.query(Account).first()
    if account is None:
        account = Account(name="CTO", kind="cto", broker="Trade Republic")
        session.add(account)
        session.flush()
    session.add(Transaction(account_id=account.id, instrument_id=instrument.id, kind="buy", date=day,
                            quantity=1, unit_price=10, fees=0))


def test_first_collection_starts_365_days_before_first_transaction(app_db):
    with app_db.begin() as session:
        instrument = _share(session, "AAA.PA")
        _buy(session, instrument, date(2025, 3, 10))
    provider = FakeProvider()
    run_collection(provider=provider, stages=("prices",), today=TODAY)
    assert ("AAA.PA", date(2025, 3, 10) - timedelta(days=365)) in provider.history_calls
    with app_db() as session:
        assert session.query(PriceDaily).count() == 2
        assert session.query(FundamentalSnapshot).one().pe == 12.0
        assert session.query(CorporateEvent).one().kind == "earnings"
        assert session.get(Instrument, 1).sector == "Technology"


def test_instrument_without_transactions_starts_400_days_back(app_db):
    with app_db.begin() as session:
        _share(session, "AAA.PA")
    provider = FakeProvider()
    run_collection(provider=provider, stages=("prices",), today=TODAY)
    assert provider.history_calls == [("AAA.PA", TODAY - timedelta(days=400))]


def test_incremental_collection_requests_from_day_after_last_price(app_db):
    with app_db.begin() as session:
        instrument = _share(session, "AAA.PA")
        session.add(PriceDaily(instrument_id=instrument.id, date=TODAY - timedelta(days=3),
                               open=1, high=1, low=1, close=1, volume=1))
    provider = FakeProvider()
    run_collection(provider=provider, stages=("prices",), today=TODAY)
    assert provider.history_calls == [("AAA.PA", TODAY - timedelta(days=3))]


def test_collection_rerequests_today_to_replace_a_partial_bar(app_db):
    with app_db.begin() as session:
        instrument = _share(session, "AAA.PA")
        session.add(PriceDaily(instrument_id=instrument.id, date=TODAY, open=1, high=1, low=1, close=1, volume=1))
    provider = FakeProvider()
    run_collection(provider=provider, stages=("prices",), today=TODAY)
    assert provider.history_calls == [("AAA.PA", TODAY)]
    with app_db() as session:
        assert session.query(PriceDaily).filter_by(date=TODAY).one().close == 11.5


def test_one_symbol_failure_does_not_stop_others(app_db):
    with app_db.begin() as session:
        _share(session, "AAA.PA")
        _share(session, "BBB.PA")
    result = run_collection(provider=FakeProvider(failing={"AAA.PA"}), stages=("prices", "benchmark"), today=TODAY)
    assert result["success"] is False
    with app_db() as session:
        bbb = session.query(Instrument).filter_by(symbol="BBB.PA").one()
        assert session.query(PriceDaily).filter_by(instrument_id=bbb.id).count() == 2
        runs = {run.stage: run for run in session.query(JobRun).all()}
        assert runs["prices"].status == "failed"
        assert set(runs["prices"].detail["errors"]) == {"AAA.PA"}
        assert runs["benchmark"].status == "succeeded"
        index = session.query(Instrument).filter_by(symbol="^FCHI").one()
        assert index.kind == "index" and index.name == "CAC 40"


def test_fund_collects_tracked_instrument_not_itself(app_db):
    with app_db.begin() as session:
        share = _share(session, "SOP.PA")
        fund = Instrument(symbol="FCPE-SOPRA", name="FCPE Sopra Steria Actions", kind="fund",
                          tracks_instrument_id=share.id)
        session.add(fund)
        session.flush()
        fund_id = fund.id
    provider = FakeProvider()
    run_collection(fund_id, provider=provider, stages=("prices",), today=TODAY)
    assert [symbol for symbol, _ in provider.history_calls] == ["SOP.PA"]


def test_refresh_api_returns_task_and_status(app_db, monkeypatch):
    monkeypatch.setattr(collection_api, "run_collection", lambda instrument_id=None, **options: {"success": True, "stages": {}})
    monkeypatch.setattr(settings_api, "TRUSTED_SETTINGS_ORIGINS", ("http://testserver",))
    app = as_owner(FastAPI())
    app.include_router(collection_api.router)
    client = TestClient(app, headers={"Origin": "http://testserver"})

    started = client.post("/api/collection/run", json={"instrument_id": None})
    assert started.status_code == 202
    task_id = started.json()["task_id"]
    for _ in range(50):
        status = client.get(f"/api/collection/run/{task_id}").json()
        if status["status"] in {"succeeded", "failed"}:
            break
        time.sleep(0.02)
    assert status["status"] == "succeeded"
    assert client.get("/api/collection/run/unknown").status_code == 404
    assert client.post("/api/collection/run", json={}, headers={"Origin": "http://evil"}).status_code == 403


def test_runs_endpoint_lists_latest_job_runs(app_db):
    with app_db.begin() as session:
        _share(session, "AAA.PA")
    run_collection(provider=FakeProvider(), stages=("prices",), today=TODAY)
    app = as_owner(FastAPI())
    app.include_router(collection_api.router)
    runs = TestClient(app).get("/api/collection/runs?limit=5").json()
    assert runs[0]["stage"] == "prices" and runs[0]["status"] == "succeeded"


def test_stage_exception_is_recorded_and_next_stage_runs(app_db, monkeypatch):
    import jobs.daily_collection as job

    def boom(*_args):
        raise RuntimeError("stage exploded")

    monkeypatch.setitem(job.STAGE_HANDLERS, "prices", boom)
    result = run_collection(provider=FakeProvider(), stages=("prices", "benchmark"), today=TODAY)
    assert result["stages"]["prices"]["status"] == "failed"
    assert "stage exploded" in result["stages"]["prices"]["detail"]["error"]
    assert result["stages"]["benchmark"]["status"] == "succeeded"


def test_backdated_transaction_triggers_backfill(app_db):
    with app_db.begin() as session:
        instrument = _share(session, "AAA.PA")
        for offset in range(10):
            session.add(PriceDaily(instrument_id=instrument.id, date=TODAY - timedelta(days=offset),
                                   open=1, high=1, low=1, close=1, volume=1))
        _buy(session, instrument, date(2025, 3, 10))  # entered after the first collection
    provider = FakeProvider()
    run_collection(provider=provider, stages=("prices",), today=TODAY)
    assert provider.history_calls == [("AAA.PA", date(2025, 3, 10) - timedelta(days=365))]


def test_collection_names_instrument_from_yahoo_when_name_is_symbol(app_db):
    class NamedProvider(FakeProvider):
        def fundamentals(self, symbol):
            return Fundamentals(pe=12.0, name="Sopra Steria Group SA")

    with app_db.begin() as session:
        _share(session, "SOP.PA")  # auto-created as a fund's tracked share: name == symbol
        _share(session, "AAA.PA", )
        session.query(Instrument).filter_by(symbol="AAA.PA").one().name = "Alpha chosen by the owner"
    run_collection(provider=NamedProvider(), stages=("prices",), today=TODAY)
    with app_db() as session:
        assert session.query(Instrument).filter_by(symbol="SOP.PA").one().name == "Sopra Steria Group SA"
        assert session.query(Instrument).filter_by(symbol="AAA.PA").one().name == "Alpha chosen by the owner"


def test_benchmark_history_covers_the_whole_portfolio(app_db):
    with app_db.begin() as session:
        instrument = _share(session, "AAA.PA")
        _buy(session, instrument, date(2025, 3, 10))
        index = Instrument(symbol="^FCHI", name="CAC 40", kind="index")
        session.add(index)
        session.flush()
        session.add(PriceDaily(instrument_id=index.id, date=TODAY, open=1, high=1, low=1, close=1, volume=1))
    provider = FakeProvider()
    run_collection(provider=provider, stages=("benchmark",), today=TODAY)
    assert provider.history_calls == [("^FCHI", date(2025, 3, 10) - timedelta(days=365))]


def test_incremental_collection_overwrites_last_stored_bar(app_db):
    with app_db.begin() as session:
        instrument = _share(session, "AAA.PA")
        session.add(PriceDaily(instrument_id=instrument.id, date=TODAY - timedelta(days=1),
                               open=1, high=1, low=1, close=1, volume=1))  # intraday bar stored at noon
    run_collection(provider=FakeProvider(), stages=("prices",), today=TODAY)
    with app_db() as session:
        closes = {row.date: row.close for row in session.query(PriceDaily)}
        assert closes == {TODAY - timedelta(days=1): 10.5, TODAY: 11.5}


def test_empty_incremental_history_is_not_an_error(app_db):
    class Weekend(FakeProvider):
        def history(self, symbol, start):
            self.history_calls.append((symbol, start))
            return []

    with app_db.begin() as session:
        instrument = _share(session, "AAA.PA")
        session.add(PriceDaily(instrument_id=instrument.id, date=TODAY - timedelta(days=1),
                               open=1, high=1, low=1, close=1, volume=1))
    result = run_collection(provider=Weekend(), stages=("prices",), today=TODAY)
    assert result["stages"]["prices"]["status"] == "succeeded"
    with app_db() as session:
        assert session.query(FundamentalSnapshot).count() == 1


def test_first_fetch_returning_nothing_is_an_error(app_db):
    class Empty(FakeProvider):
        def history(self, symbol, start):
            return []

    with app_db.begin() as session:
        _share(session, "AAA.PA")
    result = run_collection(provider=Empty(), stages=("prices",), today=TODAY)
    assert set(result["stages"]["prices"]["detail"]["errors"]) == {"AAA.PA"}


def test_fundamentals_saved_when_history_fails(app_db):
    with app_db.begin() as session:
        _share(session, "AAA.PA")
    run_collection(provider=FakeProvider(failing={"AAA.PA"}), stages=("prices",), today=TODAY)
    with app_db() as session:
        assert session.query(FundamentalSnapshot).count() == 1
        assert session.query(CorporateEvent).count() == 1


def test_regenerate_explanations_api_forces_the_ai_stages(app_db, monkeypatch):
    calls = []
    monkeypatch.setattr(collection_api, "run_collection",
                        lambda instrument_id=None, **options: calls.append((instrument_id, options)) or {"success": True, "stages": {}})
    monkeypatch.setattr(settings_api, "TRUSTED_SETTINGS_ORIGINS", ("http://testserver",))
    app = as_owner(FastAPI())
    app.include_router(collection_api.router)
    client = TestClient(app, headers={"Origin": "http://testserver"})

    task_id = client.post("/api/collection/explanations", json={"instrument_id": 7}).json()["task_id"]
    for _ in range(50):
        if client.get(f"/api/collection/run/{task_id}").json()["status"] == "succeeded":
            break
        time.sleep(0.02)
    assert calls == [(7, {"trigger": "manual", "stages": ("signals", "explanations"), "force_explanations": True})]
    assert client.post("/api/collection/explanations", json={}, headers={"Origin": "http://evil"}).status_code == 403


def test_runs_are_grouped_in_one_execution_banks_first(app_db):
    from jobs.daily_collection import STAGES

    assert STAGES[0] == "banks" and STAGES[1:] == ("prices", "benchmark", "news", "signals", "explanations", "purge")
    with app_db.begin() as session:
        _share(session, "AAA.PA")
        _share(session, "BBB.PA")
    result = run_collection(provider=FakeProvider(failing={"AAA.PA"}), stages=("banks", "prices", "benchmark"),
                            today=TODAY)
    with app_db() as session:
        execution = session.get(JobExecution, result["execution_id"])
        assert (execution.job, execution.trigger, execution.status) == ("daily_collection", "schedule", "partial")
        assert execution.summary == {"stages": {"banks": "succeeded", "prices": "failed", "benchmark": "succeeded"}}
        runs = {run.stage: run for run in session.query(JobRun).all()}
        assert {run.execution_id for run in runs.values()} == {execution.id}
        assert runs["banks"].detail == {"connections": 0}
        assert runs["prices"].items_failed == 1


def test_a_single_instrument_run_skips_the_banks(app_db):
    with app_db.begin() as session:
        share = _share(session, "AAA.PA")
        session.flush()
        share_id = share.id
    result = run_collection(share_id, provider=FakeProvider(), stages=("banks", "prices"), today=TODAY,
                            trigger="api")
    assert set(result["stages"]) == {"prices"}

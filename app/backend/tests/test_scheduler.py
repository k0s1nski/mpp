"""Built-in scheduler and automatic runs (ADR 0025)."""

from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

import jobs.background as background
from jobs import scheduler
from jobs.scheduler import BANK_JOB, DAILY_JOB, Plan, close_stale_runs, due_jobs, latest_slot
from models.schema import JobExecution

PARIS = ZoneInfo("Europe/Paris")
PLAN = Plan(collection=time(18, 45), banks=(time(7, 0), time(13, 0)), zone=PARIS)


def _paris(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 12, day, hour, minute, tzinfo=PARIS).astimezone(timezone.utc)


def _run(session, job, started, status="success"):
    session.add(JobExecution(job=job, trigger="schedule", started_at=started, finished_at=started, status=status,
                             summary={}))
    session.commit()


def test_latest_slot_is_today_or_yesterday():
    assert latest_slot(_paris(19, 20), (time(18, 45),), PARIS) == _paris(19, 18, 45)
    assert latest_slot(_paris(19, 9), (time(18, 45),), PARIS) == _paris(18, 18, 45)
    assert latest_slot(_paris(19, 14), (time(7), time(13), time(18, 45)), PARIS) == _paris(19, 13)


def test_missed_evening_run_is_caught_up_and_a_run_counts_once(app_db):
    with app_db() as session:
        _run(session, DAILY_JOB, _paris(17, 18, 45))
        # The server was off on the 18th evening: at 08:00 on the 19th the run is due again.
        assert due_jobs(session, _paris(19, 8), PLAN) == [DAILY_JOB]
        _run(session, DAILY_JOB, _paris(19, 8))
        assert due_jobs(session, _paris(19, 8, 1), PLAN) == []
        # 13:00 is a bank slot only.
        assert due_jobs(session, _paris(19, 13, 5), PLAN) == [BANK_JOB]
        _run(session, BANK_JOB, _paris(19, 13, 5))
        assert due_jobs(session, _paris(19, 15), PLAN) == []
        assert due_jobs(session, _paris(19, 18, 50), PLAN) == [DAILY_JOB]  # the daily run also syncs the banks


def test_stale_running_rows_are_closed(app_db):
    now = datetime.now(timezone.utc)
    with app_db() as session:
        _run(session, DAILY_JOB, now - timedelta(hours=7), status="running")
        _run(session, DAILY_JOB, now - timedelta(minutes=5), status="running")
        assert close_stale_runs(session, now) == 1
        assert sorted(row.status for row in session.query(JobExecution)) == ["failed", "running"]


def test_tick_queues_what_is_due(app_db, background_jobs):
    assert scheduler.tick(now=_paris(19, 20), plan=PLAN) == [DAILY_JOB]
    assert background_jobs == ["schedule:daily_collection"]


def test_scheduler_is_off_in_tests_and_parses_settings(monkeypatch):
    assert scheduler.enabled() is False
    monkeypatch.setenv("SCHEDULER_ENABLED", "true")
    monkeypatch.setenv("COLLECTION_TIME", "19:10")
    monkeypatch.setenv("BANK_SYNC_TIMES", "06:30")
    assert scheduler.enabled() is True
    plan = Plan.from_environment()
    assert (plan.collection, plan.banks, plan.zone.key) == (time(19, 10), (time(6, 30),), "Europe/Paris")


def test_submit_skips_a_job_already_waiting(monkeypatch):
    monkeypatch.undo()  # the real queue, with a job that blocks until released
    import threading

    release = threading.Event()
    ran: list[str] = []
    assert background._submit("slow", lambda: release.wait(2) and ran.append("slow"))
    assert background._submit("same", lambda: ran.append("first"))
    assert not background._submit("same", lambda: ran.append("second"))
    release.set()
    background.executor.submit(lambda: None).result(timeout=5)
    assert ran == ["slow", "first"]


def test_refresh_runs_full_collection_only_for_new_instruments(app_db, monkeypatch):
    from datetime import date

    from models.schema import Instrument, PriceDaily

    with app_db.begin() as session:
        old, new = Instrument(symbol="OLD.PA", name="Old", kind="share"), Instrument(symbol="NEW.PA", name="New", kind="share")
        session.add_all([old, new])
        session.flush()
        session.add(PriceDaily(instrument_id=old.id, date=date(2026, 12, 18), open=10, high=10, low=10, close=10,
                               adjusted_close=10, volume=0))
        ids = (old.id, new.id)
    calls = []
    import jobs.daily_collection as daily

    monkeypatch.setattr(daily, "run_collection", lambda **options: calls.append(options) or {})
    background._refresh(ids, None)
    assert calls[0] == {"instrument_id": ids[1], "trigger": "api", "user_id": None}
    assert calls[1]["instrument_ids"] == (ids[0],) and calls[1]["stages"] == background.REFRESH_STAGES

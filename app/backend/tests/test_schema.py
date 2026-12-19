from datetime import date

import pytest
from sqlalchemy import create_engine, inspect
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from database.init_db import _current_revision, run_migrations

EXPECTED_TABLES = {
    "instrument",
    "account",
    "transaction",
    "price_daily",
    "fund_nav",
    "fundamental_snapshot",
    "corporate_event",
    "holding_rule",
    "signal",
    "explanation",
    "news_article",
    "news_article_instrument",
    "job_run",
}
AUTH_TABLES = {"app_user", "invitation", "web_session", "device", "refresh_token", "auth_event", "account_access"}
HEAD = "20261219_0004"


@pytest.fixture
def engine(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'schema.db'}")
    run_migrations(engine)
    yield engine
    engine.dispose()


def test_init_database_creates_all_tables(engine):
    assert EXPECTED_TABLES <= set(inspect(engine).get_table_names())
    with engine.connect() as connection:
        assert _current_revision(connection) == HEAD


def test_migrations_rerun_on_tracked_database_is_a_noop(engine):
    run_migrations(engine)
    with engine.connect() as connection:
        assert _current_revision(connection) == HEAD


def test_price_daily_unique_per_day(engine):
    from models.schema import Instrument, PriceDaily

    with Session(engine) as session:
        instrument = Instrument(symbol="SOP.PA", name="Sopra Steria", kind="share")
        session.add(instrument)
        session.flush()
        for _ in range(2):
            session.add(PriceDaily(
                instrument_id=instrument.id, date=date(2026, 11, 27),
                open=1, high=1, low=1, close=1, volume=1,
            ))
        with pytest.raises(IntegrityError):
            session.flush()


def test_transaction_kind_constraint(engine):
    from models.schema import Account, Transaction

    with Session(engine) as session:
        account = Account(name="CTO", kind="cto", broker="Trade Republic")
        session.add(account)
        session.flush()
        session.add(Transaction(account_id=account.id, kind="gift", date=date(2026, 1, 1), amount=1))
        with pytest.raises(IntegrityError):
            session.flush()


def test_initial_revision_builds_the_model_tables(tmp_path):
    from alembic import command

    from database.init_db import _alembic_config

    engine = create_engine(f"sqlite:///{tmp_path / 'revision.db'}")
    with engine.begin() as connection:
        command.upgrade(_alembic_config(connection), "head")
    assert EXPECTED_TABLES <= set(inspect(engine).get_table_names())
    engine.dispose()


def test_auth_tables_exist(engine):
    assert AUTH_TABLES <= set(inspect(engine).get_table_names())


def test_user_totp_is_ciphertext(engine):
    from sqlalchemy import text

    from models.auth import AppUser

    with Session(engine) as session:
        session.add(AppUser(username="alice", display_name="Alice", role="admin", totp_secret="JBSWY3DPEHPK3PXP"))
        session.commit()
        raw = session.execute(text("SELECT totp_secret FROM app_user")).scalar_one()
        assert raw.startswith("v1:")
        assert "JBSWY3DPEHPK3PXP" not in raw
        assert session.query(AppUser).one().totp_secret == "JBSWY3DPEHPK3PXP"


def test_auth_upgrade_encrypts_existing_transaction_notes(tmp_path):
    from alembic import command
    from sqlalchemy import text

    from database.init_db import _alembic_config
    from models.schema import Transaction

    engine = create_engine(f"sqlite:///{tmp_path / 'notes.db'}")
    with engine.begin() as connection:
        command.upgrade(_alembic_config(connection), "20261129_0001")
        connection.execute(text("INSERT INTO account (id, name, kind, broker) VALUES (1, 'CTO', 'cto', 'TR')"))
        connection.execute(text(
            "INSERT INTO \"transaction\" (account_id, kind, date, fees, source, note, created_at) "
            "VALUES (1, 'deposit', '2026-01-01', 0, 'manual', 'plain note', '2026-01-01 00:00:00')"
        ))
    with engine.begin() as connection:
        command.upgrade(_alembic_config(connection), "head")
    with engine.connect() as connection:
        raw = connection.execute(text("SELECT note FROM \"transaction\"")).scalar_one()
    assert raw.startswith("v1:")
    with Session(engine) as session:
        assert session.query(Transaction).one().note == "plain note"
    with engine.begin() as connection:
        command.downgrade(_alembic_config(connection), "20261129_0001")
        assert connection.execute(text("SELECT note FROM \"transaction\"")).scalar_one() == "plain note"
        assert "app_user" not in inspect(connection).get_table_names()
    engine.dispose()

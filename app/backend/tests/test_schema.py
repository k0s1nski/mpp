from datetime import date

import pytest
from sqlalchemy import create_engine, inspect
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from database.init_db import _current_revision, run_migrations

EXPECTED_TABLES = {
    "category_limit",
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
AUTH_TABLES = {"app_user", "invitation", "web_session", "device", "device_session", "device_pairing", "intrusion", "address_watch", "auth_event", "account_access"}
HEAD = "20261226_0016"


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


IMPORT_TABLES = {"institution", "import_batch", "import_issue", "employee_savings_position"}


def test_import_keeps_hash_not_file(engine):
    from sqlalchemy import text

    from models.auth import AppUser
    from models.schema import ImportBatch

    assert IMPORT_TABLES <= set(inspect(engine).get_table_names())
    columns = {column["name"] for column in inspect(engine).get_columns("import_batch")}
    assert {"file_name", "file_size", "file_sha256"} <= columns
    assert not columns & {"content", "file", "file_content", "data", "raw"}
    with Session(engine) as session:
        user = AppUser(username="owner", display_name="Owner", role="admin", password_hash="x")
        session.add(user)
        session.flush()
        session.add(ImportBatch(user_id=user.id, source="trade_republic_csv", file_name="export-dupont.csv",
                                file_size=1234, file_sha256="a" * 64, status="previewed"))
        session.commit()
        raw = session.execute(text("SELECT file_name FROM import_batch")).scalar_one()
        assert raw.startswith("v1:") and "dupont" not in raw
        assert session.query(ImportBatch).one().file_name == "export-dupont.csv"


def test_unique_external_id_per_source(engine):
    from models.schema import Account, Transaction

    with Session(engine) as session:
        account = Account(name="TR", kind="pea", broker="Trade Republic")
        session.add(account)
        session.flush()
        common = {"account_id": account.id, "kind": "deposit", "date": date(2026, 1, 2), "amount": 10}
        session.add(Transaction(**common, source="trade_republic_csv", external_id="tx-1"))
        session.add(Transaction(**common, source="amundi_operations", external_id="tx-1"))
        session.add(Transaction(**common, source="manual"))
        session.add(Transaction(**common, source="manual"))
        session.flush()
        session.add(Transaction(**common, source="trade_republic_csv", external_id="tx-1"))
        with pytest.raises(IntegrityError):
            session.flush()


def test_new_account_kinds_and_institution(engine):
    from models.schema import Account, Institution

    with Session(engine) as session:
        bank = Institution(name="Banque Test", country="FR", access="manual")
        session.add(bank)
        session.flush()
        for kind in ("current", "savings", "pea"):
            session.add(Account(name=f"compte {kind}", kind=kind, broker="Banque Test", institution_id=bank.id))
        session.add(Account(name="plan", kind="employee_savings", broker="Amundi", plan="pereco"))
        session.commit()
        session.add(Account(name="bad", kind="crypto", broker="x"))
        with pytest.raises(IntegrityError):
            session.commit()


def test_group_upgrade_seeds_and_maps_existing_accounts(tmp_path):
    from alembic import command
    from sqlalchemy import text

    from database.init_db import _alembic_config

    engine = create_engine(f"sqlite:///{tmp_path / 'groups.db'}")
    with engine.begin() as connection:
        command.upgrade(_alembic_config(connection), "20261219_0005")
        connection.execute(text("INSERT INTO account (id, name, kind, broker) VALUES (1, 'CTO', 'cto', 'TR')"))
        connection.execute(text(
            "INSERT INTO account (id, name, kind, broker, plan) VALUES (2, 'Retraite', 'employee_savings', 'Amundi', 'pereco')"))
    with engine.begin() as connection:
        command.upgrade(_alembic_config(connection), "head")
        rows = dict(connection.execute(text(
            "SELECT a.name, g.name FROM account a JOIN asset_group g ON g.id = a.asset_group_id")).all())
    assert rows == {"CTO": "Bourse", "Retraite": "Retraite"}
    with engine.begin() as connection:
        command.downgrade(_alembic_config(connection), "20261219_0005")
        assert "asset_group" not in inspect(connection).get_table_names()
    engine.dispose()


BANKING_TABLES = {"bank_connection", "cash_movement", "category", "balance_snapshot"}


def test_banking_upgrade_from_previous_revision(tmp_path):
    from alembic import command

    from database.init_db import _alembic_config

    engine = create_engine(f"sqlite:///{tmp_path / 'banking.db'}")
    with engine.begin() as connection:
        command.upgrade(_alembic_config(connection), "20261219_0006")
    with engine.begin() as connection:
        command.upgrade(_alembic_config(connection), "head")
    assert BANKING_TABLES <= set(inspect(engine).get_table_names())
    columns = {column["name"] for column in inspect(engine).get_columns("account")}
    assert {"bank_connection_id", "external_account_uid"} <= columns
    with engine.begin() as connection:
        command.downgrade(_alembic_config(connection), "20261219_0006")
    assert not BANKING_TABLES & set(inspect(engine).get_table_names())
    engine.dispose()


def test_bank_data_is_ciphertext_and_unique(engine):
    from sqlalchemy import text

    from models.schema import Account, BalanceSnapshot, BankConnection, CashMovement, Institution

    with Session(engine) as session:
        bank = Institution(name="Banque Test", country="FR", access="enable_banking", aspsp_name="Banque Test")
        session.add(bank)
        session.flush()
        connection = BankConnection(institution_id=bank.id, session_id="sess-secret-1", status="active")
        session.add(connection)
        session.flush()
        account = Account(name="Courant", kind="current", broker="Banque Test", bank_connection_id=connection.id,
                          external_account_uid="uid-1")
        session.add(account)
        session.flush()
        common = {"account_id": account.id, "booking_date": date(2026, 11, 2), "amount": -12, "currency": "EUR",
                  "kind": "card", "source": "enable_banking"}
        session.add(CashMovement(**common, label="CARTE BOULANGERIE DUPONT", label_hash="a" * 64,
                                 counterparty="Dupont", reference="ref-9", external_id="e-1"))
        session.add(BalanceSnapshot(account_id=account.id, date=date(2026, 11, 30), amount=100, source="enable_banking"))
        session.commit()
        raw = session.execute(text("SELECT label || counterparty || reference FROM cash_movement")).scalar_one()
        assert "DUPONT" not in raw.upper() and "ref-9" not in raw
        assert "sess-secret-1" not in session.execute(text("SELECT session_id FROM bank_connection")).scalar_one()
        assert session.query(CashMovement).one().label == "CARTE BOULANGERIE DUPONT"
        session.add(CashMovement(**common, label="x", label_hash="b" * 64, external_id="e-1"))
        with pytest.raises(IntegrityError):
            session.flush()
        session.rollback()
        session.add(BalanceSnapshot(account_id=account.id, date=date(2026, 11, 30), amount=101, source="enable_banking"))
        with pytest.raises(IntegrityError):
            session.flush()


def test_nav_upgrade_fills_fund_navs_from_amundi_imports(tmp_path):
    from alembic import command
    from sqlalchemy import text

    from database.init_db import _alembic_config

    engine = create_engine(f"sqlite:///{tmp_path / 'navs.db'}")
    with engine.begin() as connection:
        command.upgrade(_alembic_config(connection), "20261219_0008")
        connection.execute(text("INSERT INTO account (id, name, kind, broker, plan) "
                                "VALUES (1, 'PEE', 'employee_savings', 'Amundi', 'pee')"))
        connection.execute(text("INSERT INTO instrument (id, symbol, name, kind, exchange, currency) VALUES (1, 'FCPE-A', 'FCPE A', 'fund', 'XPAR', 'EUR')"))
        connection.execute(text("INSERT INTO instrument (id, symbol, name, kind, exchange, currency) VALUES (2, 'FCPE-B', 'FCPE B', 'fund', 'XPAR', 'EUR')"))
        connection.execute(text("INSERT INTO fund_nav (instrument_id, date, nav, source) VALUES (1, '2026-03-01', 41.5, 'manual')"))
        for day, price, source in (("2026-02-01", 40, "amundi_operations"), ("2026-03-01", 41, "amundi_operations"),
                                   ("2026-04-01", 0, "amundi_operations"), ("2026-05-01", 45, "manual")):
            connection.execute(text(
                "INSERT INTO \"transaction\" (account_id, instrument_id, kind, date, quantity, unit_price, fees, tax, "
                "source, created_at) VALUES (1, 1, 'buy', :day, 1, :price, 0, 0, :source, '2026-01-01 00:00:00')"),
                {"day": day, "price": price, "source": source})
        connection.execute(text(
            "INSERT INTO import_batch (id, source, account_ids, file_name, file_size, file_sha256, status, rows_total, "
            "rows_created, rows_duplicate, rows_ignored, rows_to_review, rows_error, created_at) "
            "VALUES (1, 'amundi_positions', '[1]', 'x', 1, 'h', 'confirmed', 1, 1, 0, 0, 0, 0, '2026-01-01 00:00:00')"))
        connection.execute(text(
            "INSERT INTO employee_savings_position (account_id, instrument_id, units, nav, as_of, import_batch_id) "
            "VALUES (1, 2, 3, 12.5, '2026-12-18', 1)"))
    with engine.begin() as connection:
        command.upgrade(_alembic_config(connection), "head")
        rows = {tuple(row) for row in connection.execute(text(
            "SELECT instrument_id, date, CAST(nav AS TEXT), source FROM fund_nav ORDER BY instrument_id, date"))}
    assert rows == {(1, "2026-02-01", "40", "import"), (1, "2026-03-01", "41.5", "manual"),
                    (2, "2026-12-18", "12.5", "import")}
    engine.dispose()


def test_daily_ease_upgrade_seeds_categories_and_downgrades(tmp_path):
    """Revision 0010 (ADR 0025): same categories as a fresh database, and a clean way back."""
    from alembic import command
    from sqlalchemy import inspect, text

    from database.init_db import _alembic_config
    from services.categories import SEEDS

    engine = create_engine(f"sqlite:///{tmp_path / 'ease.db'}")
    with engine.begin() as connection:
        config = _alembic_config(connection)
        command.upgrade(config, "20261219_0010")
        keys = connection.execute(text("SELECT seed_key FROM category ORDER BY position")).scalars().all()
        assert keys == [key for key, _, _ in SEEDS]
        assert {"push_subscription", "notification_sent", "category_rule"} <= set(inspect(connection).get_table_names())
        command.downgrade(config, "20261219_0009")
        assert connection.execute(text("SELECT COUNT(*) FROM category")).scalar() == 0
        assert "push_subscription" not in inspect(connection).get_table_names()

"""Institutions, new account kinds, import journal and Amundi snapshots (ADR 0020, ADR 0024).

Revision ID: 20261219_0005
Revises: 20261219_0004
Create Date: 2026-12-19
"""

from alembic import op
import sqlalchemy as sa

revision = "20261219_0005"
down_revision = "20261219_0004"
branch_labels = None
depends_on = None


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(value) for value in values)})"


_OLD_ACCOUNT_KINDS = ("cto", "employee_savings")
_ACCOUNT_KINDS = ("cto", "pea", "employee_savings", "current", "savings")
_OLD_TRANSACTION_KINDS = ("buy", "sell", "dividend", "fee", "deposit", "withdrawal")
_TRANSACTION_KINDS = (*_OLD_TRANSACTION_KINDS, "transfer_in", "transfer_out")
_ORIGINS = ("voluntary", "profit_sharing", "participation", "employer_match", "reinvested_dividend")
_PLANS = ("pee", "peg", "pereco")


def _ts(name: str, nullable: bool = True) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable)


def _user_fk(name: str, ondelete: str = "SET NULL") -> sa.Column:
    return sa.Column(name, sa.Integer(), sa.ForeignKey("app_user.id", ondelete=ondelete), nullable=True)


def upgrade() -> None:
    op.create_table(
        "institution",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(), nullable=False, unique=True),
        sa.Column("country", sa.String(2), nullable=False, server_default="FR"),
        sa.Column("access", sa.String(24), nullable=False, server_default="manual"),
        sa.Column("aspsp_name", sa.String(), nullable=True),
        sa.CheckConstraint(_in("access", ("enable_banking", "csv_trade_republic", "xlsb_amundi", "manual")),
                           name="ck_institution_access"),
    )
    op.create_table(
        "import_batch",
        sa.Column("id", sa.Integer(), primary_key=True),
        _user_fk("user_id"),
        sa.Column("source", sa.String(32), nullable=False),
        sa.Column("account_ids", sa.JSON(), nullable=False),
        sa.Column("file_name", sa.Text(), nullable=False),
        sa.Column("file_size", sa.Integer(), nullable=False),
        sa.Column("file_sha256", sa.String(64), nullable=False, index=True),
        sa.Column("period_start", sa.Date(), nullable=True),
        sa.Column("period_end", sa.Date(), nullable=True),
        sa.Column("status", sa.String(16), nullable=False),
        *(sa.Column(name, sa.Integer(), nullable=False, server_default="0") for name in (
            "rows_total", "rows_created", "rows_duplicate", "rows_ignored", "rows_to_review", "rows_error")),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("error_code", sa.String(48), nullable=True),
        _ts("created_at", nullable=False),
        _ts("confirmed_at"),
        _ts("reverted_at"),
        _user_fk("reverted_by"),
        sa.CheckConstraint(_in("source", ("trade_republic_csv", "amundi_operations", "amundi_positions")),
                           name="ck_import_batch_source"),
        sa.CheckConstraint(_in("status", ("previewed", "confirmed", "discarded", "failed", "reverted")),
                           name="ck_import_batch_status"),
    )
    op.create_index("ix_import_batch_user_id", "import_batch", ["user_id"])
    op.create_table(
        "import_issue",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("import_batch_id", sa.Integer(), sa.ForeignKey("import_batch.id", ondelete="CASCADE"),
                  nullable=False, index=True),
        sa.Column("row_number", sa.Integer(), nullable=False),
        sa.Column("code", sa.String(48), nullable=False),
        sa.Column("severity", sa.String(8), nullable=False),
        _ts("resolved_at"),
        _user_fk("resolved_by"),
        sa.CheckConstraint(_in("severity", ("info", "warning", "error")), name="ck_import_issue_severity"),
    )
    op.create_table(
        "employee_savings_position",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("account_id", sa.Integer(), sa.ForeignKey("account.id"), nullable=False, index=True),
        sa.Column("instrument_id", sa.Integer(), sa.ForeignKey("instrument.id"), nullable=False, index=True),
        sa.Column("unlock_date", sa.Date(), nullable=True),
        sa.Column("units", sa.Numeric(24, 6), nullable=False),
        sa.Column("nav", sa.Numeric(18, 6), nullable=False),
        sa.Column("as_of", sa.Date(), nullable=False),
        sa.Column("import_batch_id", sa.Integer(), sa.ForeignKey("import_batch.id", ondelete="CASCADE"),
                  nullable=False, index=True),
        sa.UniqueConstraint("account_id", "instrument_id", "unlock_date", "as_of", name="uq_employee_savings_position"),
    )
    with op.batch_alter_table("account") as batch:
        batch.drop_constraint("ck_account_kind", type_="check")
        batch.create_check_constraint("ck_account_kind", _in("kind", _ACCOUNT_KINDS))
        batch.add_column(sa.Column("institution_id", sa.Integer(), nullable=True))
        batch.create_foreign_key("fk_account_institution", "institution", ["institution_id"], ["id"])
        batch.create_index("ix_account_institution_id", ["institution_id"])
        batch.add_column(sa.Column("plan", sa.String(8), nullable=True))
        batch.create_check_constraint("ck_account_plan", "plan IS NULL OR " + _in("plan", _PLANS))
        batch.add_column(sa.Column("currency", sa.String(3), nullable=False, server_default="EUR"))
        batch.add_column(sa.Column("iban", sa.Text(), nullable=True))
        batch.add_column(sa.Column("iban_hash", sa.String(64), nullable=True))
        batch.create_unique_constraint("uq_account_iban_hash", ["iban_hash"])
        batch.add_column(sa.Column("iban_masked", sa.String(40), nullable=True))
        batch.add_column(sa.Column("opened_on", sa.Date(), nullable=True))
        batch.add_column(sa.Column("closed_on", sa.Date(), nullable=True))
    with op.batch_alter_table("transaction") as batch:
        batch.drop_constraint("ck_transaction_kind", type_="check")
        batch.create_check_constraint("ck_transaction_kind", _in("kind", _TRANSACTION_KINDS))
        batch.add_column(sa.Column("origin", sa.String(24), nullable=True))
        batch.create_check_constraint("ck_transaction_origin", "origin IS NULL OR " + _in("origin", _ORIGINS))
        batch.add_column(sa.Column("tax", sa.Numeric(18, 6), nullable=False, server_default="0"))
        batch.add_column(sa.Column("external_id", sa.String(128), nullable=True))
        batch.add_column(sa.Column("import_batch_id", sa.Integer(), nullable=True))
        batch.create_foreign_key("fk_transaction_import_batch", "import_batch", ["import_batch_id"], ["id"],
                                 ondelete="SET NULL")
        batch.create_index("ix_transaction_import_batch_id", ["import_batch_id"])
        batch.create_unique_constraint("uq_transaction_external_id", ["account_id", "source", "external_id"])


def downgrade() -> None:
    # Rows that only the new schema can hold are removed first.
    op.execute("DELETE FROM \"transaction\" WHERE kind IN ('transfer_in', 'transfer_out')")
    with op.batch_alter_table("transaction") as batch:
        batch.drop_constraint("uq_transaction_external_id", type_="unique")
        batch.drop_index("ix_transaction_import_batch_id")
        batch.drop_constraint("fk_transaction_import_batch", type_="foreignkey")
        batch.drop_constraint("ck_transaction_origin", type_="check")
        for name in ("import_batch_id", "external_id", "tax", "origin"):
            batch.drop_column(name)
        batch.drop_constraint("ck_transaction_kind", type_="check")
        batch.create_check_constraint("ck_transaction_kind", _in("kind", _OLD_TRANSACTION_KINDS))
    op.drop_table("employee_savings_position")
    op.execute("DELETE FROM \"transaction\" WHERE account_id IN "
               "(SELECT id FROM account WHERE kind NOT IN ('cto', 'employee_savings'))")
    op.execute("DELETE FROM account_access WHERE account_id IN "
               "(SELECT id FROM account WHERE kind NOT IN ('cto', 'employee_savings'))")
    op.execute("DELETE FROM account WHERE kind NOT IN ('cto', 'employee_savings')")
    with op.batch_alter_table("account") as batch:
        batch.drop_constraint("uq_account_iban_hash", type_="unique")
        batch.drop_index("ix_account_institution_id")
        batch.drop_constraint("fk_account_institution", type_="foreignkey")
        batch.drop_constraint("ck_account_plan", type_="check")
        for name in ("closed_on", "opened_on", "iban_masked", "iban_hash", "iban", "currency", "plan",
                     "institution_id"):
            batch.drop_column(name)
        batch.drop_constraint("ck_account_kind", type_="check")
        batch.create_check_constraint("ck_account_kind", _in("kind", _OLD_ACCOUNT_KINDS))
    op.drop_table("import_issue")
    op.drop_index("ix_import_batch_user_id", table_name="import_batch")
    op.drop_table("import_batch")
    op.drop_table("institution")

"""Job executions, stage run counts and bank sync runs (ADR 0024); seed the four institutions (ADR 0020).

Revision ID: 20261219_0008
Revises: 20261219_0007
Create Date: 2026-12-19
"""

from alembic import op
import sqlalchemy as sa

revision = "20261219_0008"
down_revision = "20261219_0007"
branch_labels = None
depends_on = None

INSTITUTIONS = (
    # name, country, access, Enable Banking ASPSP name
    ("BNP Paribas", "FR", "enable_banking", "BNP Paribas"),
    ("Revolut", "FR", "enable_banking", "Revolut"),
    ("Trade Republic", "DE", "csv_trade_republic", None),
    ("Amundi", "FR", "xlsb_amundi", None),
)


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(value) for value in values)})"


def upgrade() -> None:
    op.create_table(
        "job_execution",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("job", sa.String(32), nullable=False),
        sa.Column("trigger", sa.String(16), nullable=False, server_default="schedule"),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("app_user.id", ondelete="SET NULL"), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", sa.String(16), nullable=False, server_default="running"),
        sa.Column("summary", sa.JSON(), nullable=False),
        sa.CheckConstraint(_in("status", ("running", "success", "partial", "failed")), name="ck_job_execution_status"),
        sa.CheckConstraint(_in("trigger", ("schedule", "manual", "api")), name="ck_job_execution_trigger"),
    )
    with op.batch_alter_table("job_run") as batch:
        batch.add_column(sa.Column("execution_id", sa.Integer(), nullable=True))
        batch.create_foreign_key("fk_job_run_execution", "job_execution", ["execution_id"], ["id"], ondelete="SET NULL")
        batch.create_index("ix_job_run_execution_id", ["execution_id"])
        batch.add_column(sa.Column("items_ok", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("items_failed", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("error_code", sa.String(48), nullable=True))
    op.create_table(
        "bank_sync_run",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("execution_id", sa.Integer(), sa.ForeignKey("job_execution.id", ondelete="CASCADE"), nullable=True,
                  index=True),
        sa.Column("bank_connection_id", sa.Integer(), sa.ForeignKey("bank_connection.id", ondelete="CASCADE"),
                  nullable=False, index=True),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("accounts_updated", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("movements_new", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("movements_duplicate", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("balance_date", sa.Date(), nullable=True),
        sa.Column("http_status", sa.Integer(), nullable=True),
        sa.Column("error_code", sa.String(48), nullable=True),
        sa.Column("consent_days_left", sa.Integer(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(_in("status", ("success", "partial", "failed", "consent_expired", "rate_limited")),
                           name="ck_bank_sync_run_status"),
    )
    institution = sa.table("institution", sa.column("name", sa.String), sa.column("country", sa.String),
                           sa.column("access", sa.String), sa.column("aspsp_name", sa.String))
    connection = op.get_bind()
    existing = {row[0] for row in connection.execute(sa.text("SELECT name FROM institution"))}
    rows = [{"name": name, "country": country, "access": access, "aspsp_name": aspsp}
            for name, country, access, aspsp in INSTITUTIONS if name not in existing]
    if rows:
        op.bulk_insert(institution, rows)


def downgrade() -> None:
    op.drop_table("bank_sync_run")
    with op.batch_alter_table("job_run") as batch:
        batch.drop_index("ix_job_run_execution_id")
        batch.drop_constraint("fk_job_run_execution", type_="foreignkey")
        for name in ("error_code", "items_failed", "items_ok", "execution_id"):
            batch.drop_column(name)
    op.drop_table("job_execution")

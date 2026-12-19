"""Enable Banking connections, cash movements, categories and reported balances (ADR 0020).

Text columns marked encrypted in models/schema.py (session id, label, counterparty,
reference) hold AES-GCM tokens; the tables start empty, so nothing is re-encrypted here.

Revision ID: 20261219_0007
Revises: 20261219_0006
Create Date: 2026-12-19
"""

from alembic import op
import sqlalchemy as sa


revision = "20261219_0007"
down_revision = "20261219_0006"
branch_labels = None
depends_on = None


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(value) for value in values)})"


def upgrade() -> None:
    op.create_table(
        "bank_connection",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("institution_id", sa.Integer(), sa.ForeignKey("institution.id"), nullable=False, index=True),
        sa.Column("owner_user_id", sa.Integer(), sa.ForeignKey("app_user.id", ondelete="SET NULL"), nullable=True,
                  index=True),
        sa.Column("session_id", sa.Text(), nullable=True),
        sa.Column("state_hash", sa.String(64), nullable=True, unique=True),
        sa.Column("valid_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", sa.String(16), nullable=False, server_default="pending"),
        sa.Column("last_success_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error_code", sa.String(48), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(_in("status", ("pending", "active", "expired", "revoked", "error")),
                           name="ck_bank_connection_status"),
    )
    op.create_table(
        "category",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(60), nullable=False),
        sa.Column("parent_id", sa.Integer(), sa.ForeignKey("category.id"), nullable=True),
        sa.Column("is_transfer", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.create_table(
        "cash_movement",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("account_id", sa.Integer(), sa.ForeignKey("account.id"), nullable=False, index=True),
        sa.Column("booking_date", sa.Date(), nullable=False, index=True),
        sa.Column("value_date", sa.Date(), nullable=True),
        sa.Column("amount", sa.Numeric(18, 2), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False, server_default="EUR"),
        sa.Column("original_amount", sa.Numeric(18, 2), nullable=True),
        sa.Column("original_currency", sa.String(3), nullable=True),
        sa.Column("label", sa.Text(), nullable=False),
        sa.Column("label_hash", sa.String(64), nullable=False, index=True),
        sa.Column("counterparty", sa.Text(), nullable=True),
        sa.Column("counterparty_hash", sa.String(64), nullable=True, index=True),
        sa.Column("reference", sa.Text(), nullable=True),
        sa.Column("mcc", sa.String(4), nullable=True),
        sa.Column("category_id", sa.Integer(), sa.ForeignKey("category.id", ondelete="SET NULL"), nullable=True,
                  index=True),
        sa.Column("kind", sa.String(16), nullable=False, server_default="other"),
        sa.Column("status", sa.String(8), nullable=False, server_default="booked"),
        sa.Column("source", sa.String(32), nullable=False),
        sa.Column("external_id", sa.String(128), nullable=False),
        sa.Column("import_batch_id", sa.Integer(), sa.ForeignKey("import_batch.id", ondelete="SET NULL"),
                  nullable=True, index=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(_in("kind", ("card", "transfer", "direct_debit", "interest", "fee", "top_up", "other")),
                           name="ck_cash_movement_kind"),
        sa.CheckConstraint(_in("source", ("enable_banking", "trade_republic_csv", "manual")),
                           name="ck_cash_movement_source"),
        sa.UniqueConstraint("account_id", "source", "external_id", name="uq_cash_movement_external_id"),
    )
    op.create_table(
        "balance_snapshot",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("account_id", sa.Integer(), sa.ForeignKey("account.id"), nullable=False, index=True),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("amount", sa.Numeric(18, 2), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False, server_default="EUR"),
        sa.Column("source", sa.String(24), nullable=False),
        sa.CheckConstraint(_in("source", ("enable_banking", "trade_republic_pdf", "manual")),
                           name="ck_balance_snapshot_source"),
        sa.UniqueConstraint("account_id", "date", "source", name="uq_balance_snapshot_day"),
    )
    with op.batch_alter_table("account") as batch:
        batch.add_column(sa.Column("bank_connection_id", sa.Integer(), nullable=True))
        batch.create_foreign_key("fk_account_bank_connection", "bank_connection", ["bank_connection_id"], ["id"],
                                 ondelete="SET NULL")
        batch.create_index("ix_account_bank_connection_id", ["bank_connection_id"])
        batch.add_column(sa.Column("external_account_uid", sa.String(128), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("account") as batch:
        batch.drop_index("ix_account_bank_connection_id")
        batch.drop_constraint("fk_account_bank_connection", type_="foreignkey")
        batch.drop_column("bank_connection_id")
        batch.drop_column("external_account_uid")
    op.drop_table("balance_snapshot")
    op.drop_table("cash_movement")
    op.drop_table("category")
    op.drop_table("bank_connection")

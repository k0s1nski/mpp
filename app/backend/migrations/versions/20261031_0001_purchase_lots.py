"""Create purchase lots for portfolio positions."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "20261031_0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    inspector = inspect(op.get_bind())
    if not inspector.has_table("stocks") or inspector.has_table("purchase_lots"):
        return
    op.create_table(
        "purchase_lots",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("stock_id", sa.Integer(), sa.ForeignKey("stocks.id"), nullable=False),
        sa.Column("purchase_date", sa.Date(), nullable=False),
        sa.Column("purchase_price", sa.Numeric(18, 6), nullable=False),
        sa.Column("quantity", sa.Numeric(24, 10), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("purchase_price > 0", name="ck_purchase_lot_positive_price"),
        sa.CheckConstraint("quantity > 0", name="ck_purchase_lot_positive_quantity"),
    )
    op.create_index("ix_purchase_lots_stock_id", "purchase_lots", ["stock_id"])


def downgrade() -> None:
    if not inspect(op.get_bind()).has_table("purchase_lots"):
        return
    op.drop_index("ix_purchase_lots_stock_id", table_name="purchase_lots")
    op.drop_table("purchase_lots")

"""Add the industries column to stocks.

Replaces the ad-hoc ALTER TABLE previously run by ``init_database``. It is
idempotent because databases created by ``create_all`` already have the column.
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "20261128_0002"
down_revision = "20261031_0001"
branch_labels = None
depends_on = None


def _stock_columns() -> set[str] | None:
    inspector = inspect(op.get_bind())
    if not inspector.has_table("stocks"):
        return None
    return {column["name"] for column in inspector.get_columns("stocks")}


def upgrade() -> None:
    columns = _stock_columns()
    if columns is None or "industries" in columns:
        return
    op.add_column(
        "stocks",
        sa.Column("industries", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
    )


def downgrade() -> None:
    columns = _stock_columns()
    if columns is None or "industries" not in columns:
        return
    with op.batch_alter_table("stocks") as batch_op:
        batch_op.drop_column("industries")

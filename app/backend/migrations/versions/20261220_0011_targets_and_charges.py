"""Target share per grouping and ongoing charges per fund (ADR 0027).

``asset_group.target_pct``: the owner's target share of net worth (0 to 100) for the
allocation and rebalancing view. ``instrument.ongoing_charges_pct``: a fund's or ETF's
yearly ongoing charges (TER, % of the amount held) for the fee analysis.

Revision ID: 20261220_0011
Revises: 20261219_0010
Create Date: 2026-12-20
"""

import sqlalchemy as sa
from alembic import op

revision = "20261220_0011"
down_revision = "20261219_0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("asset_group") as batch:
        batch.add_column(sa.Column("target_pct", sa.Numeric(5, 2), nullable=True))
    with op.batch_alter_table("instrument") as batch:
        batch.add_column(sa.Column("ongoing_charges_pct", sa.Numeric(6, 4), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("instrument") as batch:
        batch.drop_column("ongoing_charges_pct")
    with op.batch_alter_table("asset_group") as batch:
        batch.drop_column("target_pct")

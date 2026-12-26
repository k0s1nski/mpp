"""Monthly limit per spending category, one per user (ADR 0030).

Revision ID: 20261226_0015
Revises: 20261226_0014
Create Date: 2026-12-26
"""

import sqlalchemy as sa
from alembic import op

revision = "20261226_0015"
down_revision = "20261226_0014"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "category_limit",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("app_user.id", ondelete="CASCADE"), nullable=False),
        sa.Column("category_id", sa.Integer(), sa.ForeignKey("category.id", ondelete="CASCADE"), nullable=False),
        sa.Column("amount", sa.Numeric(18, 2), nullable=False),
        sa.UniqueConstraint("user_id", "category_id", name="uq_category_limit_user_category"),
    )


def downgrade() -> None:
    op.drop_table("category_limit")

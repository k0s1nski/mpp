"""Account owners and per-account sharing (ADR 0021).

Revision ID: 20261219_0003
Revises: 20261219_0002
Create Date: 2026-12-19
"""

from alembic import op
import sqlalchemy as sa

revision = "20261219_0003"
down_revision = "20261219_0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("account") as batch:
        batch.add_column(sa.Column("owner_user_id", sa.Integer(), nullable=True))
        batch.create_foreign_key("fk_account_owner_user", "app_user", ["owner_user_id"], ["id"], ondelete="SET NULL")
        batch.create_index("ix_account_owner_user_id", ["owner_user_id"])
    # Existing accounts go to the first admin, when there is one already.
    op.execute(
        "UPDATE account SET owner_user_id = "
        "(SELECT MIN(id) FROM app_user WHERE role = 'admin') WHERE owner_user_id IS NULL"
    )
    op.create_table(
        "account_access",
        sa.Column("account_id", sa.Integer(), sa.ForeignKey("account.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("app_user.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("permission", sa.String(8), nullable=False),
        sa.Column("granted_by", sa.Integer(), sa.ForeignKey("app_user.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("permission IN ('read', 'write')", name="ck_account_access_permission"),
    )


def downgrade() -> None:
    op.drop_table("account_access")
    with op.batch_alter_table("account") as batch:
        batch.drop_index("ix_account_owner_user_id")
        batch.drop_constraint("fk_account_owner_user", type_="foreignkey")
        batch.drop_column("owner_user_id")

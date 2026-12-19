"""Owner-defined account groupings and manual pockets (ADR 0020).

Seeds five groups and maps existing accounts by kind.

Revision ID: 20261219_0006
Revises: 20261219_0005
Create Date: 2026-12-19
"""

from alembic import op
import sqlalchemy as sa

revision = "20261219_0006"
down_revision = "20261219_0005"
branch_labels = None
depends_on = None

_KINDS = ("cto", "pea", "employee_savings", "current", "savings")
SEEDS = (
    # seed_key, name, role, position
    ("cash", "Liquidités", "cash", 1),
    ("savings", "Épargne", "savings", 2),
    ("stocks", "Bourse", "investment", 3),
    ("employee_savings", "Épargne salariale", "investment", 4),
    ("retirement", "Retraite", "retirement", 5),
)


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(value) for value in values)})"


def upgrade() -> None:
    groups = op.create_table(
        "asset_group",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(60), nullable=False, unique=True),
        sa.Column("role", sa.String(16), nullable=False),
        sa.Column("in_net_worth", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("position", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("color", sa.String(16), nullable=True),
        sa.Column("seed_key", sa.String(24), nullable=True, unique=True),
        sa.CheckConstraint(_in("role", ("cash", "savings", "investment", "retirement", "other")),
                           name="ck_asset_group_role"),
    )
    op.bulk_insert(groups, [{"seed_key": key, "name": name, "role": role, "in_net_worth": True, "position": position}
                            for key, name, role, position in SEEDS])
    with op.batch_alter_table("account") as batch:
        batch.drop_constraint("ck_account_kind", type_="check")
        batch.create_check_constraint("ck_account_kind", _in("kind", (*_KINDS, "pocket")))
        batch.add_column(sa.Column("asset_group_id", sa.Integer(), nullable=True))
        batch.create_foreign_key("fk_account_asset_group", "asset_group", ["asset_group_id"], ["id"])
        batch.create_index("ix_account_asset_group_id", ["asset_group_id"])
        batch.add_column(sa.Column("parent_account_id", sa.Integer(), nullable=True))
        batch.create_foreign_key("fk_account_parent", "account", ["parent_account_id"], ["id"])
        batch.create_index("ix_account_parent_account_id", ["parent_account_id"])
        batch.add_column(sa.Column("balance_source", sa.String(16), nullable=False, server_default="computed"))
        batch.create_check_constraint("ck_account_balance_source",
                                      _in("balance_source", ("computed", "reported", "manual")))
        batch.add_column(sa.Column("manual_balance", sa.Numeric(18, 2), nullable=True))
    mapping = {"current": "cash", "savings": "savings", "cto": "stocks", "pea": "stocks",
               "employee_savings": "employee_savings"}
    for kind, key in mapping.items():
        op.execute(f"UPDATE account SET asset_group_id = (SELECT id FROM asset_group WHERE seed_key = '{key}') "
                   f"WHERE kind = '{kind}'")
    op.execute("UPDATE account SET asset_group_id = (SELECT id FROM asset_group WHERE seed_key = 'retirement') "
               "WHERE kind = 'employee_savings' AND plan = 'pereco'")


def downgrade() -> None:
    op.execute("DELETE FROM account_access WHERE account_id IN (SELECT id FROM account WHERE kind = 'pocket')")
    op.execute("DELETE FROM account WHERE kind = 'pocket'")
    with op.batch_alter_table("account") as batch:
        batch.drop_constraint("ck_account_balance_source", type_="check")
        batch.drop_index("ix_account_parent_account_id")
        batch.drop_constraint("fk_account_parent", type_="foreignkey")
        batch.drop_index("ix_account_asset_group_id")
        batch.drop_constraint("fk_account_asset_group", type_="foreignkey")
        for name in ("manual_balance", "balance_source", "parent_account_id", "asset_group_id"):
            batch.drop_column(name)
        batch.drop_constraint("ck_account_kind", type_="check")
        batch.create_check_constraint("ck_account_kind", _in("kind", _KINDS))
    op.drop_table("asset_group")

"""Daily ease (ADR 0025): web push subscriptions, sent notifications, spending categories and rules,
the account mapping of each import.

Seeds the built-in categories (``seed_key`` keeps the keyword and card-code rules across renames).

Revision ID: 20261219_0010
Revises: 20261219_0009
Create Date: 2026-12-19
"""

from alembic import op
import sqlalchemy as sa

revision = "20261219_0010"
down_revision = "20261219_0009"
branch_labels = None
depends_on = None

CATEGORIES = (
    # seed_key, name, is_transfer
    ("groceries", "Alimentation", False),
    ("restaurants", "Restaurants et cafés", False),
    ("transport", "Transport", False),
    ("housing", "Logement et énergie", False),
    ("subscriptions", "Abonnements et télécoms", False),
    ("health", "Santé", False),
    ("leisure", "Loisirs et voyages", False),
    ("shopping", "Shopping", False),
    ("fees", "Frais bancaires", False),
    ("taxes", "Impôts et taxes", False),
    ("cash", "Retraits d'espèces", False),
    ("income", "Revenus", False),
    ("savings", "Épargne et placements", True),
    ("transfers", "Virements internes", True),
    ("other", "Autres dépenses", False),
)
CATEGORY_SOURCES = ("auto", "rule", "user")


def upgrade() -> None:
    with op.batch_alter_table("category") as batch:
        batch.add_column(sa.Column("seed_key", sa.String(24), nullable=True))
        batch.add_column(sa.Column("position", sa.Integer(), nullable=False, server_default="0"))
        batch.create_unique_constraint("uq_category_seed_key", ["seed_key"])
    category = sa.table("category", sa.column("seed_key", sa.String), sa.column("name", sa.String),
                        sa.column("is_transfer", sa.Boolean), sa.column("position", sa.Integer))
    op.bulk_insert(category, [{"seed_key": key, "name": name, "is_transfer": transfer, "position": index}
                              for index, (key, name, transfer) in enumerate(CATEGORIES, start=1)])

    with op.batch_alter_table("cash_movement") as batch:
        batch.add_column(sa.Column("category_source", sa.String(8), nullable=True))
        batch.create_check_constraint("ck_cash_movement_category_source",
                                      "category_source IN ('auto', 'rule', 'user')")

    op.create_table(
        "category_rule",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("owner_user_id", sa.Integer(), sa.ForeignKey("app_user.id", ondelete="CASCADE"), nullable=False),
        # Blind index of the counterparty, or of the label when the bank sends no counterparty.
        sa.Column("match_hash", sa.String(64), nullable=False),
        sa.Column("category_id", sa.Integer(), sa.ForeignKey("category.id", ondelete="CASCADE"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("owner_user_id", "match_hash", name="uq_category_rule_match"),
    )
    op.create_index("ix_category_rule_owner_user_id", "category_rule", ["owner_user_id"])

    with op.batch_alter_table("import_batch") as batch:
        batch.add_column(sa.Column("mapping", sa.JSON(), nullable=True))

    op.create_table(
        "push_subscription",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("app_user.id", ondelete="CASCADE"), nullable=False),
        sa.Column("endpoint", sa.Text(), nullable=False),
        sa.Column("endpoint_hash", sa.String(64), nullable=False),
        sa.Column("p256dh", sa.Text(), nullable=False),
        sa.Column("auth", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("failures", sa.Integer(), nullable=False, server_default="0"),
        sa.UniqueConstraint("endpoint_hash", name="uq_push_subscription_endpoint"),
    )
    op.create_index("ix_push_subscription_user_id", "push_subscription", ["user_id"])

    op.create_table(
        "notification_sent",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("app_user.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("key", sa.String(120), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("user_id", "kind", "key", name="uq_notification_sent"),
    )


def downgrade() -> None:
    op.drop_table("notification_sent")
    op.drop_index("ix_push_subscription_user_id", table_name="push_subscription")
    op.drop_table("push_subscription")
    with op.batch_alter_table("import_batch") as batch:
        batch.drop_column("mapping")
    op.drop_index("ix_category_rule_owner_user_id", table_name="category_rule")
    op.drop_table("category_rule")
    with op.batch_alter_table("cash_movement") as batch:
        batch.drop_constraint("ck_cash_movement_category_source", type_="check")
        batch.drop_column("category_source")
    op.execute("UPDATE cash_movement SET category_id = NULL WHERE category_id IN "
               "(SELECT id FROM category WHERE seed_key IS NOT NULL)")
    op.execute("DELETE FROM category WHERE seed_key IS NOT NULL")
    with op.batch_alter_table("category") as batch:
        batch.drop_constraint("uq_category_seed_key", type_="unique")
        batch.drop_column("position")
        batch.drop_column("seed_key")

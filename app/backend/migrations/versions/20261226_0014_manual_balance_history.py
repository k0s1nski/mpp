"""Record today's hand-typed balances as the start of their history (ADR 0029).

Until now only the latest value was kept; each change is recorded from here on.

Revision ID: 20261226_0014
Revises: 20261220_0013
Create Date: 2026-12-26
"""

from alembic import op

revision = "20261226_0014"
down_revision = "20261220_0013"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "INSERT INTO balance_snapshot (account_id, date, amount, currency, source) "
        "SELECT a.id, CURRENT_DATE, a.manual_balance, COALESCE(a.currency, 'EUR'), 'manual' FROM account a "
        "WHERE a.balance_source = 'manual' AND a.manual_balance IS NOT NULL "
        "AND NOT EXISTS (SELECT 1 FROM balance_snapshot b WHERE b.account_id = a.id "
        "AND b.date = CURRENT_DATE AND b.source = 'manual')")


def downgrade() -> None:
    op.execute("DELETE FROM balance_snapshot WHERE source = 'manual'")

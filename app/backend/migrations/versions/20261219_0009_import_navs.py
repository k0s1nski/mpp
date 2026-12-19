"""Fill fund NAVs from the Amundi files already imported, so their funds can be valued (ADR 0020).

Earlier imports kept each operation's unit price and each "Mes avoirs" NAV but no fund_nav row,
so the funds stayed "valeur liquidative à saisir". A NAV already known for that day wins.

Revision ID: 20261219_0009
Revises: 20261219_0008
Create Date: 2026-12-19
"""

from alembic import op

revision = "20261219_0009"
down_revision = "20261219_0008"
branch_labels = None
depends_on = None

_NOT_KNOWN = "NOT EXISTS (SELECT 1 FROM fund_nav f WHERE f.instrument_id = {i} AND f.date = {d})"


def upgrade() -> None:
    op.execute(
        "INSERT INTO fund_nav (instrument_id, date, nav, source) "
        "SELECT t.instrument_id, t.date, MAX(t.unit_price), 'import' FROM \"transaction\" t "
        "JOIN instrument i ON i.id = t.instrument_id "
        "WHERE i.kind = 'fund' AND t.source LIKE 'amundi%' AND t.unit_price > 0 "
        f"AND {_NOT_KNOWN.format(i='t.instrument_id', d='t.date')} "
        "GROUP BY t.instrument_id, t.date")
    op.execute(
        "INSERT INTO fund_nav (instrument_id, date, nav, source) "
        "SELECT p.instrument_id, p.as_of, MAX(p.nav), 'import' FROM employee_savings_position p "
        f"WHERE p.nav > 0 AND {_NOT_KNOWN.format(i='p.instrument_id', d='p.as_of')} "
        "GROUP BY p.instrument_id, p.as_of")


def downgrade() -> None:
    op.execute("DELETE FROM fund_nav WHERE source = 'import'")

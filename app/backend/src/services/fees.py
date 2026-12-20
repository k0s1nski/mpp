"""What the holdings and accounts cost (ADR 0027). Pure computation over stored rows, no network.

Paid in the year: brokerage on buys and sells (``fees``), transaction taxes on buys and
sells (``tax``: French TTF), withholding on dividends (``tax`` of a dividend), fee
transactions (custody, account fees), and bank fees (cash movements of kind ``fee``).
Estimated: each fund's or ETF's ongoing charges (``instrument.ongoing_charges_pct``) on
today's value, per year; funds without a rate are listed so the owner can enter it.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from models.schema import Account, CashMovement, Instrument, Transaction
from services.accounting import ZERO, positions

KINDS = ("brokerage", "transaction_tax", "withholding", "account_fees", "bank_fees")
HORIZON_YEARS = 10


def _d(value) -> Decimal:
    return ZERO if value is None else Decimal(str(value))


def paid(session: Session, start: date, end: date, readable: set[int] | None = None) -> dict[int, dict[str, Decimal]]:
    """Fees and taxes paid between ``start`` and ``end`` (inclusive), per account and kind."""
    statement = select(Transaction).where(Transaction.date >= start, Transaction.date <= end)
    movements = select(CashMovement).where(CashMovement.booking_date >= start, CashMovement.booking_date <= end,
                                           CashMovement.kind == "fee")
    if readable is not None:
        statement = statement.where(Transaction.account_id.in_(readable))
        movements = movements.where(CashMovement.account_id.in_(readable))
    per_account: dict[int, dict[str, Decimal]] = defaultdict(lambda: {kind: ZERO for kind in KINDS})
    for tx in session.scalars(statement):
        line = per_account[tx.account_id]
        if tx.kind in ("buy", "sell"):
            line["brokerage"] += _d(tx.fees)
            line["transaction_tax"] += _d(tx.tax)
        elif tx.kind == "dividend":
            line["withholding"] += _d(tx.tax)
            line["brokerage"] += _d(tx.fees)
        elif tx.kind == "fee":
            line["account_fees"] += _d(tx.amount) + _d(tx.fees)
    for movement in session.scalars(movements):
        # Bank fees are debits; a refund (positive) lowers them.
        per_account[movement.account_id]["bank_fees"] -= _d(movement.amount)
    return dict(per_account)


def fees(session: Session, year: int, today: date, readable: set[int] | None = None) -> dict:
    per_account = paid(session, date(year, 1, 1), date(year, 12, 31), readable)
    accounts = {row.id: row for row in session.scalars(select(Account))}
    totals = {kind: sum((line[kind] for line in per_account.values()), ZERO) for kind in KINDS}

    instruments = {row.id: row for row in session.scalars(select(Instrument))}
    funds: dict[int, dict] = {}
    for position in positions(session, today, account_ids=readable):
        instrument = instruments[position.instrument_id]
        # Every fund, and any other line given a rate (an ETF is stored as a share).
        if position.quantity <= 0 or (instrument.kind != "fund" and instrument.ongoing_charges_pct is None):
            continue
        line = funds.setdefault(instrument.id, {
            "instrument_id": instrument.id, "symbol": instrument.symbol, "name": instrument.name,
            "ongoing_charges_pct": str(instrument.ongoing_charges_pct) if instrument.ongoing_charges_pct is not None
            else None, "value": ZERO, "yearly": None, "incomplete": False})
        if position.value is None:
            line["incomplete"] = True
            continue
        line["value"] += position.value
    for line in funds.values():
        if line["ongoing_charges_pct"] is not None:
            line["yearly"] = line["value"] * Decimal(line["ongoing_charges_pct"]) / 100
    yearly_charges = sum((line["yearly"] for line in funds.values() if line["yearly"] is not None), ZERO)

    return {
        "year": year,
        "paid": {**totals, "total": sum(totals.values(), ZERO)},
        "accounts": [{"account_id": account_id, "name": accounts[account_id].name if account_id in accounts else None,
                      **line, "total": sum(line.values(), ZERO)}
                     for account_id, line in sorted(per_account.items()) if any(line.values())],
        "funds": sorted(funds.values(), key=lambda line: -line["value"]),
        "ongoing_charges_yearly": yearly_charges,
        "missing_charges": [line["instrument_id"] for line in funds.values() if line["ongoing_charges_pct"] is None],
        # Ongoing charges kept for HORIZON_YEARS on today's amounts, without growth: a floor, not a forecast.
        "ongoing_charges_horizon": {"years": HORIZON_YEARS, "amount": yearly_charges * HORIZON_YEARS},
    }


__all__ = ["fees", "paid", "KINDS"]

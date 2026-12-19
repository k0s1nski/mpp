"""Transaction ordering and running-quantity checks shared by the API and accounting."""

from __future__ import annotations

from decimal import Decimal
from typing import Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from models.schema import Transaction

SELL_EXCEEDS_HOLDINGS = "Cette vente dépasse la quantité détenue à cette date."
_ORDER = {"buy": 0, "transfer_in": 0, "dividend": 1, "fee": 1, "deposit": 1, "withdrawal": 1, "sell": 2, "transfer_out": 2}
_INCOMING = ("buy", "transfer_in")
_OUTGOING = ("sell", "transfer_out")


def ordered(transactions: Iterable[Transaction]) -> list[Transaction]:
    """Date order; on the same date buys come before sells (spec Review Focus 2)."""
    return sorted(transactions, key=lambda tx: (tx.date, _ORDER[tx.kind], tx.id or 0))


def holdings_never_negative(session: Session, account_id: int, instrument_id: int) -> bool:
    session.flush()
    rows = session.scalars(select(Transaction).where(
        Transaction.account_id == account_id,
        Transaction.instrument_id == instrument_id,
        Transaction.kind.in_(_INCOMING + _OUTGOING),
    ))
    quantity = Decimal(0)
    for tx in ordered(rows):
        quantity += tx.quantity if tx.kind in _INCOMING else -tx.quantity
        if quantity < 0:
            return False
    return True

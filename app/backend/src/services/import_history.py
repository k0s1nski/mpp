"""Import journal reads and import revert (ADR 0024).

A revert removes every row a confirmed import created (transactions, cash
movements, Amundi position snapshots) when no later row depends on them: if
removing the batch would make a running quantity negative, the revert is
refused and the rows that would go negative are named (id, date, kind only).
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from decimal import Decimal

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from models.schema import CashMovement, EmployeeSavingsPosition, ImportBatch, Transaction
from services.imports.apply import OPENING_SOURCE
from services.ledger import _INCOMING, _OUTGOING, ordered

REVERTABLE = "confirmed"


@dataclass
class RevertResult:
    reverted: bool
    blocking: list[dict] = field(default_factory=list)
    code: str = "revert_blocked"


def can_see(batch: ImportBatch, user_id: int | None, readable: set[int] | None) -> bool:
    """An admin sees every import; others see an import only if they can read every account it touched,
    and a preview without accounts only if they made it."""
    if readable is None:
        return True
    accounts = set(batch.account_ids or [])
    if not accounts:
        return batch.user_id is not None and batch.user_id == user_id
    return accounts <= readable


def counts(batch: ImportBatch) -> dict:
    return {"total": batch.rows_total, "created": batch.rows_created, "duplicate": batch.rows_duplicate,
            "ignored": batch.rows_ignored, "to_review": batch.rows_to_review, "error": batch.rows_error}


def _negative_after(db: Session, account_id: int, instrument_id: int, removed: set[int]) -> dict | None:
    """The first remaining row that makes the quantity negative once ``removed`` rows are gone."""
    rows = db.scalars(select(Transaction).where(
        Transaction.account_id == account_id, Transaction.instrument_id == instrument_id,
        Transaction.kind.in_(_INCOMING + _OUTGOING)))
    quantity = Decimal(0)
    for row in ordered(rows):
        if row.id in removed:
            continue
        quantity += row.quantity if row.kind in _INCOMING else -row.quantity
        if quantity < 0:
            return {"transaction_id": row.id, "account_id": row.account_id, "date": row.date.isoformat(),
                    "kind": row.kind, "import_batch_id": row.import_batch_id}
    return None


def blocking_rows(db: Session, batch_id: int) -> list[dict]:
    rows = db.scalars(select(Transaction).where(Transaction.import_batch_id == batch_id)).all()
    removed = {row.id for row in rows}
    pairs = sorted({(row.account_id, row.instrument_id) for row in rows if row.instrument_id is not None})
    found = [_negative_after(db, account_id, instrument_id, removed) for account_id, instrument_id in pairs]
    return [row for row in found if row is not None]


def replaced_openings(db: Session, batch: ImportBatch) -> bool:
    """True when ``batch`` re-sized Amundi opening positions that an earlier import had set.

    The earlier opening rows were replaced, not kept, so removing this batch would lose
    them (and the cost the owner confirmed): such a revert is refused.
    """
    owns_openings = db.scalar(select(Transaction.id).where(
        Transaction.import_batch_id == batch.id, Transaction.source == OPENING_SOURCE).limit(1))
    if owns_openings is None:
        return False
    accounts = set(batch.account_ids or [])
    earlier = db.scalars(select(ImportBatch).where(
        ImportBatch.id < batch.id, ImportBatch.status == REVERTABLE, ImportBatch.source.like("amundi%")))
    return any(accounts & set(other.account_ids or []) for other in earlier)


def revert(db: Session, batch: ImportBatch, user_id: int | None) -> RevertResult:
    """Remove the rows of ``batch``; the caller commits. Nothing changes when a later row blocks it."""
    if replaced_openings(db, batch):
        return RevertResult(False, code="opening_replaced")
    blocking = blocking_rows(db, batch.id)
    if blocking:
        return RevertResult(False, blocking)
    db.execute(delete(Transaction).where(Transaction.import_batch_id == batch.id))
    db.execute(delete(CashMovement).where(CashMovement.import_batch_id == batch.id))
    db.execute(delete(EmployeeSavingsPosition).where(EmployeeSavingsPosition.import_batch_id == batch.id))
    batch.status = "reverted"
    batch.reverted_at = dt.datetime.now(dt.timezone.utc)
    batch.reverted_by = user_id
    return RevertResult(True)

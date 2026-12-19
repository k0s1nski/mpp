"""Bank and card movements (ADR 0020): read-only list for the accounts the caller can read."""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from auth.dependency import AccountScope, account_scope
from database.init_db import get_session
from models.schema import CashMovement
from services.serialize import money

router = APIRouter(prefix="/api/cash-movements", tags=["cash"])


@router.get("")
def list_cash_movements(account_id: int | None = Query(None), date_from: date | None = Query(None),
                        date_to: date | None = Query(None), limit: int = Query(200, ge=1, le=1000),
                        db: Session = Depends(get_session), scope: AccountScope = Depends(account_scope)) -> list[dict]:
    statement = select(CashMovement).order_by(CashMovement.booking_date.desc(), CashMovement.id.desc()).limit(limit)
    if scope.readable is not None:
        statement = statement.where(CashMovement.account_id.in_(scope.readable))
    if account_id is not None:
        scope.check_read(account_id)
        statement = statement.where(CashMovement.account_id == account_id)
    if date_from is not None:
        statement = statement.where(CashMovement.booking_date >= date_from)
    if date_to is not None:
        statement = statement.where(CashMovement.booking_date <= date_to)
    return [{
        "id": row.id, "account_id": row.account_id, "booking_date": row.booking_date.isoformat(),
        "amount": money(row.amount), "currency": row.currency, "label": row.label, "counterparty": row.counterparty,
        "kind": row.kind, "category_id": row.category_id, "source": row.source,
    } for row in db.scalars(statement)]

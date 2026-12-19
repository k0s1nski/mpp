from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from auth.dependency import AccountScope, account_scope
from database.init_db import get_session
from services import holdings

router = APIRouter(prefix="/api/signals", tags=["signals"])


@router.get("")
def read_signals(as_of: date | None = Query(None, alias="date"), db: Session = Depends(get_session),
                 scope: AccountScope = Depends(account_scope)) -> list[dict]:
    """Live signals for every instrument held in the caller's accounts, buy and sell zones first."""
    return holdings.signals(db, as_of, scope.readable)

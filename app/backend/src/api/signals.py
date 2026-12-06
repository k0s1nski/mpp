from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from database.init_db import get_session
from services import holdings

router = APIRouter(prefix="/api/signals", tags=["signals"])


@router.get("")
def read_signals(as_of: date | None = Query(None, alias="date"), db: Session = Depends(get_session)) -> list[dict]:
    """Live signals for every held instrument, buy and sell zones first."""
    return holdings.signals(db, as_of)

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from auth.dependency import AccountScope, account_scope
from database.init_db import get_session
from services.news import relevant_news

router = APIRouter(prefix="/api/news", tags=["news"])


@router.get("")
def read_news(instrument_id: int | None = Query(None), days: int = Query(7, ge=1, le=30),
              db: Session = Depends(get_session), scope: AccountScope = Depends(account_scope)) -> list[dict]:
    """Relevant articles only, newest first; a fund reads its tracked share's news."""
    return relevant_news(db, instrument_id, days, account_ids=scope.readable)

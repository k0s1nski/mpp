from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from database.init_db import get_session
from models.schema import Instrument
from services.accounting import account_summary, exposure_by_group, positions, summarise
from services.explanations import latest_digest
from services.performance import performance
from services.serialize import money, serialize_position, serialize_totals

router = APIRouter(prefix="/api/portfolio", tags=["portfolio"])

@router.get("")
def read_portfolio(as_of: date | None = Query(None), db: Session = Depends(get_session)) -> dict:
    as_of = as_of or date.today()
    items = positions(db, as_of, include_closed=True)
    held = [p for p in items if p.quantity > 0]
    names = {row.symbol: row.name for row in db.scalars(select(Instrument))}
    return {
        "as_of": as_of.isoformat(),
        "positions": [serialize_position(p) for p in held],
        "accounts": [serialize_totals(summary) for summary in account_summary(db, as_of, items)],
        "exposure": [{"group": group, "name": names.get(group, group), "weight_pct": money(weight)}
                     for group, weight in exposure_by_group(held).items()],
        "totals": serialize_totals(summarise(items)),
    }


@router.get("/performance")
def read_performance(account_id: int | None = Query(None), as_of: date | None = Query(None),
                     db: Session = Depends(get_session)) -> dict:
    return performance(db, as_of or date.today(), account_id)


@router.get("/digest")
def read_digest(db: Session = Depends(get_session)) -> dict | None:
    return latest_digest(db)

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from api.settings import require_same_origin
from auth.dependency import AccountScope, account_scope
from database.init_db import get_session
from jobs import background
from models.schema import HoldingRule, Instrument
from services import holdings

router = APIRouter(prefix="/api/holdings", tags=["holdings"])


class RuleIn(BaseModel):
    target_weight_pct: float | None = Field(default=None, gt=0, le=100)
    buy_below: float | None = Field(default=None, gt=0)
    sell_above: float | None = Field(default=None, gt=0)
    stop: float | None = Field(default=None, gt=0)
    note: str | None = Field(default=None, max_length=500)


def _detail(db: Session, instrument_id: int, scope: AccountScope) -> dict:
    detail = holdings.holding_detail(db, instrument_id, account_ids=scope.readable, price_points=holdings.CHART_PRICE_POINTS)
    if detail is None:
        raise HTTPException(status_code=404, detail="Valeur introuvable.")
    return detail


@router.get("/{instrument_id}")
def read_holding(instrument_id: int, db: Session = Depends(get_session),
                 scope: AccountScope = Depends(account_scope)) -> dict:
    return _detail(db, instrument_id, scope)


@router.put("/{instrument_id}/rule", dependencies=[Depends(require_same_origin)])
def save_rule(instrument_id: int, payload: RuleIn, db: Session = Depends(get_session),
              scope: AccountScope = Depends(account_scope)) -> dict:
    _detail(db, instrument_id, scope)  # 404 unless held in one of the caller's accounts
    instrument = db.get(Instrument, instrument_id)
    if instrument is None or instrument.kind == "index":
        raise HTTPException(status_code=404, detail="Valeur introuvable.")
    rule = db.scalar(select(HoldingRule).where(HoldingRule.instrument_id == instrument_id))
    if rule is None:
        rule = HoldingRule(instrument_id=instrument_id)
        db.add(rule)
    for field, value in payload.model_dump().items():
        setattr(rule, field, value)
    db.commit()
    background.recompute_signals(scope.user.id)  # the stored signal follows the new levels (ADR 0025)
    return _detail(db, instrument_id, scope)

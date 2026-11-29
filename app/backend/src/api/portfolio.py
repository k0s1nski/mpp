from __future__ import annotations

from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from database.init_db import get_session
from models.schema import Instrument
from services.accounting import Position, account_summary, exposure_by_group, positions, summarise
from services.performance import performance

router = APIRouter(prefix="/api/portfolio", tags=["portfolio"])

CENT = Decimal("0.01")
QUANTITY = Decimal("0.0001")


def money(value: Decimal | None) -> str | None:
    return None if value is None else str(Decimal(value).quantize(CENT, rounding=ROUND_HALF_UP))


def quantity(value: Decimal | None) -> str | None:
    return None if value is None else str(Decimal(value).quantize(QUANTITY, rounding=ROUND_HALF_UP))


def serialize_position(position: Position) -> dict:
    return {
        "account_id": position.account_id, "instrument_id": position.instrument_id, "symbol": position.symbol,
        "name": position.name, "kind": position.kind, "group": position.group,
        "quantity": quantity(position.quantity), "locked_quantity": quantity(position.locked_quantity),
        "next_unlock": position.next_unlock.isoformat() if position.next_unlock else None,
        "pmp": money(position.pmp), "invested": money(position.invested), "price": money(position.price),
        "price_date": position.price_date.isoformat() if position.price_date else None,
        "value": money(position.value), "value_is_estimate": position.value_is_estimate,
        "unrealised": money(position.unrealised), "realised": money(position.realised),
        "dividends": money(position.dividends), "fees": money(position.fees),
        "tax_if_sold": money(position.tax_if_sold), "net_if_sold": money(position.net_if_sold),
        "tax_note": position.tax_note, "missing": position.missing,
    }


def _serialize_totals(totals: dict) -> dict:
    return {key: money(value) if isinstance(value, Decimal) else value for key, value in totals.items()}


@router.get("")
def read_portfolio(as_of: date | None = Query(None), db: Session = Depends(get_session)) -> dict:
    as_of = as_of or date.today()
    items = positions(db, as_of, include_closed=True)
    held = [p for p in items if p.quantity > 0]
    names = {row.symbol: row.name for row in db.scalars(select(Instrument))}
    return {
        "as_of": as_of.isoformat(),
        "positions": [serialize_position(p) for p in held],
        "accounts": [_serialize_totals(summary) for summary in account_summary(db, as_of, items)],
        "exposure": [{"group": group, "name": names.get(group, group), "weight_pct": money(weight)}
                     for group, weight in exposure_by_group(held).items()],
        "totals": _serialize_totals(summarise(items)),
    }


@router.get("/performance")
def read_performance(account_id: int | None = Query(None), as_of: date | None = Query(None),
                     db: Session = Depends(get_session)) -> dict:
    return performance(db, as_of or date.today(), account_id)

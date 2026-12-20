from __future__ import annotations

from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from auth.dependency import AccountScope, account_scope
from database.init_db import get_session
from models.schema import Instrument
from services.allocation import allocation
from services.accounting import account_summary, exposure_by_group, positions, summarise
from services.explanations import latest_digest
from services.groups import net_worth, totals_by_group
from services.performance import performance
from services.serialize import jsonable, money, serialize_position, serialize_totals

router = APIRouter(prefix="/api/portfolio", tags=["portfolio"])

@router.get("")
def read_portfolio(as_of: date | None = Query(None), db: Session = Depends(get_session),
                   scope: AccountScope = Depends(account_scope)) -> dict:
    as_of = as_of or date.today()
    items = positions(db, as_of, include_closed=True, account_ids=scope.readable)
    held = [p for p in items if p.quantity > 0]
    names = {row.symbol: row.name for row in db.scalars(select(Instrument))}
    groups = totals_by_group(db, as_of, scope.readable)
    return {
        "as_of": as_of.isoformat(),
        "positions": [serialize_position(p) for p in held],
        "accounts": [serialize_totals(summary) for summary in account_summary(db, as_of, items, scope.readable)],
        "exposure": [{"group": group, "name": names.get(group, group), "weight_pct": money(weight)}
                     for group, weight in exposure_by_group(held).items()],
        "totals": serialize_totals(summarise(items)),
        # Owner-defined groupings; pockets are taken off their parent (ADR 0020).
        "groups": [{"id": t.group_id, "name": t.name, "role": t.role, "in_net_worth": t.in_net_worth,
                    "amount": money(t.amount), "accounts": t.accounts, "incomplete": t.incomplete} for t in groups],
        "net_worth": money(net_worth(groups)),
        "net_worth_incomplete": any(t.incomplete for t in groups if t.in_net_worth),
    }


@router.get("/performance")
def read_performance(account_id: int | None = Query(None), as_of: date | None = Query(None),
                     db: Session = Depends(get_session), scope: AccountScope = Depends(account_scope)) -> dict:
    if account_id is not None:
        scope.check_read(account_id)
    return performance(db, as_of or date.today(), account_id, scope.readable)


@router.get("/digest")
def read_digest(db: Session = Depends(get_session), scope: AccountScope = Depends(account_scope)) -> dict | None:
    """The daily AI digest covers every account, so only admins read it."""
    if scope.readable is not None:
        return None
    return latest_digest(db)


@router.get("/allocation")
def read_allocation(contribution: Decimal = Query(Decimal(0), ge=0, le=Decimal("100000000")),
                    as_of: date | None = Query(None), db: Session = Depends(get_session),
                    scope: AccountScope = Depends(account_scope)) -> dict:
    """Current and target share of each grouping, the full rebalance, and where ``contribution`` should go."""
    return jsonable(allocation(db, as_of or date.today(), scope.readable, contribution))

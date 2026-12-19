"""Bank and card movements (ADR 0020): list, monthly summary and categories (ADR 0025)."""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from api.settings import require_same_origin
from auth.dependency import AccountScope, account_scope
from database.init_db import get_session
from models.schema import CashMovement, Category
from services.categories import learn, monthly_summary
from services.serialize import money

router = APIRouter(prefix="/api/cash-movements", tags=["cash"])
categories_router = APIRouter(prefix="/api/categories", tags=["cash"])


class CategoryChoice(BaseModel):
    category_id: int | None = None
    # Also file the owner's other movements with the same counterparty (a learned rule).
    apply_to_similar: bool = True


def serialize_movement(row: CashMovement) -> dict:
    return {
        "id": row.id, "account_id": row.account_id, "booking_date": row.booking_date.isoformat(),
        "amount": money(row.amount), "currency": row.currency, "label": row.label, "counterparty": row.counterparty,
        "kind": row.kind, "category_id": row.category_id, "category_source": row.category_source, "source": row.source,
    }


@categories_router.get("")
def list_categories(db: Session = Depends(get_session)) -> list[dict]:
    rows = db.scalars(select(Category).order_by(Category.position, Category.name))
    return [{"id": row.id, "name": row.name, "is_transfer": row.is_transfer, "seed_key": row.seed_key} for row in rows]


@router.get("")
def list_cash_movements(account_id: int | None = Query(None), date_from: date | None = Query(None),
                        date_to: date | None = Query(None), category_id: int | None = Query(None),
                        uncategorised: bool = Query(False), limit: int = Query(200, ge=1, le=1000),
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
    if category_id is not None:
        statement = statement.where(CashMovement.category_id == category_id)
    if uncategorised:
        statement = statement.where(CashMovement.category_id.is_(None))
    return [serialize_movement(row) for row in db.scalars(statement)]


@router.get("/summary")
def summary(month: str = Query(..., pattern=r"^\d{4}-\d{2}$"), account_id: int | None = Query(None),
            db: Session = Depends(get_session), scope: AccountScope = Depends(account_scope)) -> dict:
    """Income, spending and the amount of each category for one month (transfers and savings apart)."""
    if account_id is not None:
        scope.check_read(account_id)
    try:
        first = date(int(month[:4]), int(month[5:]), 1)
    except ValueError:
        raise HTTPException(status_code=422, detail="Mois invalide.") from None
    result = monthly_summary(db, first, scope.readable, account_id)
    return {"month": result["month"], "income": money(result["income"]), "spending": money(result["spending"]),
            "categories": [{**line, "amount": money(line["amount"])} for line in result["categories"]]}


@router.patch("/{movement_id}", dependencies=[Depends(require_same_origin)])
def categorise_movement(movement_id: int, payload: CategoryChoice, db: Session = Depends(get_session),
                        scope: AccountScope = Depends(account_scope)) -> dict:
    movement = db.get(CashMovement, movement_id)
    if movement is None or (scope.readable is not None and movement.account_id not in scope.readable):
        raise HTTPException(status_code=404, detail="Mouvement introuvable.")
    scope.check_write(movement.account_id)
    if payload.category_id is not None and db.get(Category, payload.category_id) is None:
        raise HTTPException(status_code=422, detail="Catégorie inconnue.")
    if payload.apply_to_similar:
        similar = learn(db, scope.user.id, movement, payload.category_id, scope.writable)
    else:
        movement.category_id = payload.category_id
        movement.category_source = "user" if payload.category_id is not None else None
        similar = 0
    db.commit()
    return {"movement": serialize_movement(movement), "similar_updated": similar}

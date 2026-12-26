"""Bank and card movements (ADR 0020): list, monthly summary and categories (ADR 0025),
search, trend, limits, recurring payments and CSV export (ADR 0030).
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy import Select, select
from sqlalchemy.orm import Session

from api.settings import require_same_origin
from auth.dependency import AccountScope, account_scope
from database.init_db import get_session
from models.schema import Account, CashMovement, Category, CategoryLimit
from services.budget import budget, recurring, search, trend
from services.categories import learn
from services.exports import csv_response
from services.serialize import jsonable, money

router = APIRouter(prefix="/api/cash-movements", tags=["cash"])
categories_router = APIRouter(prefix="/api/categories", tags=["cash"])

KIND_LABELS = {"card": "Carte", "transfer": "Virement", "direct_debit": "Prélèvement", "interest": "Intérêts",
               "fee": "Frais", "top_up": "Rechargement", "other": "Autre"}


def _today() -> date:
    return date.today()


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


class LimitIn(BaseModel):
    # None removes the limit.
    amount: Decimal | None = Field(gt=0, max_digits=12, decimal_places=2)


@categories_router.put("/{category_id}/limit", dependencies=[Depends(require_same_origin)])
def set_limit(category_id: int, payload: LimitIn, db: Session = Depends(get_session),
              scope: AccountScope = Depends(account_scope)) -> dict:
    """The caller's monthly limit for a spending category (ADR 0030)."""
    category = db.get(Category, category_id)
    if category is None:
        raise HTTPException(status_code=404, detail="Catégorie inconnue.")
    if category.is_transfer:
        raise HTTPException(status_code=422, detail="Cette catégorie n'est pas une dépense.")
    row = db.scalar(select(CategoryLimit).where(CategoryLimit.user_id == scope.user.id,
                                                CategoryLimit.category_id == category_id))
    if payload.amount is None:
        if row is not None:
            db.delete(row)
    elif row is None:
        db.add(CategoryLimit(user_id=scope.user.id, category_id=category_id, amount=payload.amount))
    else:
        row.amount = payload.amount
    db.commit()
    return {"category_id": category_id, "limit": money(payload.amount)}


def _movements(scope: AccountScope, account_id: int | None, date_from: date | None, date_to: date | None,
               uncategorised: bool = False) -> Select:
    """The caller's movements, latest first."""
    statement = select(CashMovement).order_by(CashMovement.booking_date.desc(), CashMovement.id.desc())
    if scope.readable is not None:
        statement = statement.where(CashMovement.account_id.in_(scope.readable))
    if account_id is not None:
        scope.check_read(account_id)
        statement = statement.where(CashMovement.account_id == account_id)
    if date_from is not None:
        statement = statement.where(CashMovement.booking_date >= date_from)
    if date_to is not None:
        statement = statement.where(CashMovement.booking_date <= date_to)
    if uncategorised:
        statement = statement.where(CashMovement.category_id.is_(None))
    return statement


@router.get("")
def list_cash_movements(account_id: int | None = Query(None), date_from: date | None = Query(None),
                        date_to: date | None = Query(None), category_id: int | None = Query(None),
                        uncategorised: bool = Query(False), limit: int = Query(200, ge=1, le=1000),
                        offset: int = Query(0, ge=0),
                        db: Session = Depends(get_session), scope: AccountScope = Depends(account_scope)) -> list[dict]:
    statement = _movements(scope, account_id, date_from, date_to, uncategorised)
    if category_id is not None:
        statement = statement.where(CashMovement.category_id == category_id)
    return [serialize_movement(row) for row in db.scalars(statement.limit(limit).offset(offset))]


class SearchIn(BaseModel):
    text: str = Field(min_length=2, max_length=80)
    account_id: int | None = None
    uncategorised: bool = False
    limit: int = Field(default=200, ge=1, le=1000)
    offset: int = Field(default=0, ge=0)


@router.post("/search", dependencies=[Depends(require_same_origin)])
def search_movements(payload: SearchIn, db: Session = Depends(get_session),
                     scope: AccountScope = Depends(account_scope)) -> list[dict]:
    """Movements of every month by label, counterparty or amount. Reads only; the text stays out of access logs."""
    rows = db.scalars(_movements(scope, payload.account_id, None, None, payload.uncategorised))
    return [serialize_movement(row) for row in search(rows, payload.text, payload.offset, payload.limit)]


@router.get("/export")
def export_movements(account_id: int | None = Query(None), date_from: date | None = Query(None),
                     date_to: date | None = Query(None), db: Session = Depends(get_session),
                     scope: AccountScope = Depends(account_scope)) -> Response:
    """The caller's movements as a CSV file, every month unless dates are given."""
    accounts = {row.id: row.name for row in db.scalars(select(Account))}
    categories = {row.id: row.name for row in db.scalars(select(Category))}
    return csv_response("mouvements.csv", ["Date", "Compte", "Libellé", "Tiers", "Type", "Catégorie", "Montant", "Devise"], (
        (row.booking_date, accounts.get(row.account_id), row.label, row.counterparty, KIND_LABELS.get(row.kind, row.kind),
         categories.get(row.category_id), row.amount, row.currency)
        for row in db.scalars(_movements(scope, account_id, date_from, date_to))))


def _month(value: str) -> date:
    year, month = int(value[:4]), int(value[5:])
    # The months around it are read too, so the first and last years of the calendar are refused.
    if not (1900 <= year <= 2999 and 1 <= month <= 12):
        raise HTTPException(status_code=422, detail="Mois invalide.")
    return date(year, month, 1)


@router.get("/summary")
def summary(month: str = Query(..., pattern=r"^\d{4}-\d{2}$"), account_id: int | None = Query(None),
            db: Session = Depends(get_session), scope: AccountScope = Depends(account_scope)) -> dict:
    """One month: income, spending, each category with the month before and the caller's limit (transfers apart)."""
    if account_id is not None:
        scope.check_read(account_id)
    return jsonable(budget(db, _month(month), _today(), scope.readable, scope.user.id, account_id))


@router.get("/trend")
def read_trend(month: str = Query(..., pattern=r"^\d{4}-\d{2}$"),
               account_id: int | None = Query(None), db: Session = Depends(get_session),
               scope: AccountScope = Depends(account_scope)) -> list[dict]:
    """Income and spending of the twelve months up to ``month`` (ADR 0030)."""
    if account_id is not None:
        scope.check_read(account_id)
    return jsonable(trend(db, _month(month), scope.readable, account_id))


@router.get("/recurring")
def read_recurring(db: Session = Depends(get_session), scope: AccountScope = Depends(account_scope)) -> list[dict]:
    """Subscriptions and other regular payments found in the movements (ADR 0030)."""
    return jsonable(recurring(db, _today(), scope.readable))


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

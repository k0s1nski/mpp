from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy.orm import Session

from database.init_db import get_session
from models.stocks import PurchaseLot
from services.portfolio import (
    create_purchase_lot,
    get_portfolio,
    get_portfolio_performance,
    update_purchase_lot,
)

router = APIRouter(prefix="/api", tags=["portfolio"])


class PositionCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    ticker: str = Field(min_length=1, max_length=32)
    buying_date: date
    buying_price_per_share: Decimal = Field(gt=0)
    exchange: str | None = Field(default=None, max_length=32)
    quantity: Decimal | None = Field(default=None, gt=0)
    invested_amount: Decimal | None = Field(default=None, gt=0)
    currency: str = Field(default="EUR", min_length=3, max_length=3)

    @model_validator(mode="after")
    def require_quantity_or_amount(self):
        if (self.quantity is None) == (self.invested_amount is None):
            raise ValueError("Provide exactly one of quantity or invested_amount")
        return self


class PositionUpdate(BaseModel):
    buying_date: date | None = None
    buying_price_per_share: Decimal | None = Field(default=None, gt=0)
    quantity: Decimal | None = Field(default=None, gt=0)
    invested_amount: Decimal | None = Field(default=None, gt=0)

    @model_validator(mode="after")
    def require_one_quantity_form(self):
        if self.quantity is not None and self.invested_amount is not None:
            raise ValueError("Provide only one of quantity or invested_amount")
        if all(
            value is None
            for value in (self.buying_date, self.buying_price_per_share, self.quantity, self.invested_amount)
        ):
            raise ValueError("At least one field must be provided")
        return self


def _serialize_lot(lot: PurchaseLot) -> dict:
    return {
        "id": lot.id,
        "stock_id": lot.stock_id,
        "ticker": lot.stock.ticker,
        "exchange": lot.stock.exchange,
        "currency": lot.stock.currency,
        "buying_date": lot.purchase_date.isoformat(),
        "buying_price_per_share": float(lot.purchase_price),
        "quantity": float(lot.quantity),
        "invested_amount": float(lot.purchase_price * lot.quantity),
    }


@router.get("/portfolio")
def read_portfolio(db: Session = Depends(get_session)):
    return get_portfolio(db)


@router.get("/portfolio/performance")
def read_portfolio_performance(db: Session = Depends(get_session)):
    return get_portfolio_performance(db)


@router.post("/positions", status_code=status.HTTP_201_CREATED)
def create_position(payload: PositionCreate, db: Session = Depends(get_session)):
    try:
        lot = create_purchase_lot(
            db,
            ticker=payload.ticker,
            purchase_date=payload.buying_date,
            purchase_price=payload.buying_price_per_share,
            quantity=payload.quantity,
            invested_amount=payload.invested_amount,
            currency=payload.currency,
            exchange=payload.exchange,
        )
    except ValueError as error:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(error)) from error
    return _serialize_lot(lot)


@router.patch("/positions/{lot_id}")
def update_position(lot_id: int, payload: PositionUpdate, db: Session = Depends(get_session)):
    lot = db.query(PurchaseLot).filter(PurchaseLot.id == lot_id).one_or_none()
    if lot is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Position not found")
    try:
        updated = update_purchase_lot(
            db,
            lot,
            purchase_date=payload.buying_date,
            purchase_price=payload.buying_price_per_share,
            quantity=payload.quantity,
            invested_amount=payload.invested_amount,
        )
    except ValueError as error:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(error)) from error
    return _serialize_lot(updated)


@router.delete("/positions/{lot_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_position(lot_id: int, db: Session = Depends(get_session)):
    lot = db.query(PurchaseLot).filter(PurchaseLot.id == lot_id).one_or_none()
    if lot is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Position not found")
    db.delete(lot)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)

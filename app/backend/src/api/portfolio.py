from datetime import date
from decimal import Decimal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Response, status
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy.orm import Session

from database.init_db import SessionLocal, get_session
from jobs.daily_collection import collect_historical_stock_prices
from models.stocks import PurchaseLot, Stock
from services.market_data import get_market_data_provider
from utils.logger import get_logger
from services.portfolio import (
    needs_company_name,
    create_purchase_lot,
    get_portfolio,
    get_portfolio_performance,
    update_purchase_lot,
)

router = APIRouter(prefix="/api", tags=["portfolio"])
logger = get_logger("portfolio_api")


def fill_company_name(stock_id: int) -> None:
    """Name a stock still called by its ticker, using the exact symbol-search match."""
    with SessionLocal() as db:
        stock = db.get(Stock, stock_id)
        if stock is None or not needs_company_name(stock):
            return
        ticker = stock.ticker
    matches = get_market_data_provider().search_symbols(ticker, limit=10)
    name = next((match.get("name") for match in matches if match.get("symbol", "").upper() == ticker), None)
    if not name or name.strip().upper() == ticker:
        return
    with SessionLocal() as db:
        stock = db.get(Stock, stock_id)
        if stock is not None and needs_company_name(stock):
            stock.name = stock.company_name = name.strip()[:200]
            db.commit()


def fetch_prices_for_stock(stock_id: int) -> None:
    """Fetch a stock's prices (and missing company name) after a purchase is saved.

    Runs after the response; failures are logged by type only because provider errors
    can contain remote details.
    """
    try:
        result = collect_historical_stock_prices(stock_id)
        logger.info("Fetched prices after purchase stock_id=%s rows_saved=%s", stock_id, result.get("rows_saved"))
    except Exception as error:
        logger.error("Price fetch after purchase failed stock_id=%s (%s)", stock_id, type(error).__name__)
    try:
        fill_company_name(stock_id)
    except Exception as error:
        logger.error("Company name lookup failed stock_id=%s (%s)", stock_id, type(error).__name__)


class PositionCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    ticker: str = Field(min_length=1, max_length=32)
    company_name: str | None = Field(default=None, max_length=200)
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
def create_position(payload: PositionCreate, background_tasks: BackgroundTasks, db: Session = Depends(get_session)):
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
            company_name=payload.company_name,
        )
    except ValueError as error:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(error)) from error
    background_tasks.add_task(fetch_prices_for_stock, lot.stock_id)
    return _serialize_lot(lot)


@router.patch("/positions/{lot_id}")
def update_position(lot_id: int, payload: PositionUpdate, background_tasks: BackgroundTasks, db: Session = Depends(get_session)):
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
    if payload.buying_date is not None:
        # An earlier purchase date needs earlier prices.
        background_tasks.add_task(fetch_prices_for_stock, updated.stock_id)
    return _serialize_lot(updated)


@router.delete("/positions/{lot_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_position(lot_id: int, db: Session = Depends(get_session)):
    lot = db.query(PurchaseLot).filter(PurchaseLot.id == lot_id).one_or_none()
    if lot is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Position not found")
    db.delete(lot)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)

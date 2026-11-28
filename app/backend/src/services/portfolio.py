from __future__ import annotations

from collections import defaultdict
from decimal import Decimal
from datetime import date
from typing import Any

from sqlalchemy.orm import Session, joinedload

from models.stocks import PurchaseLot, Stock, StockValue

BASE_CURRENCY = "EUR"


def _decimal(value: Any) -> Decimal:
    return Decimal(str(value))


def needs_company_name(stock: Stock) -> bool:
    """True while a stock is still named after its ticker (no company name known yet)."""
    return not stock.company_name or stock.company_name.strip().upper() == stock.ticker


def create_purchase_lot(
    db: Session,
    *,
    ticker: str,
    purchase_date: date,
    purchase_price: Decimal,
    currency: str,
    exchange: str | None = None,
    quantity: Decimal | None = None,
    invested_amount: Decimal | None = None,
    company_name: str | None = None,
) -> PurchaseLot:
    if (quantity is None) == (invested_amount is None):
        raise ValueError("Provide exactly one of quantity or invested_amount")
    if purchase_price <= 0 or (quantity is not None and quantity <= 0) or (
        invested_amount is not None and invested_amount <= 0
    ):
        raise ValueError("Purchase price and quantity or invested amount must be positive")

    normalized_ticker = ticker.strip().upper()
    normalized_currency = currency.strip().upper()
    normalized_exchange = exchange.strip().upper() if exchange else None
    if not normalized_ticker:
        raise ValueError("Ticker is required")
    if (
        len(normalized_currency) != 3
        or not normalized_currency.isascii()
        or not normalized_currency.isalpha()
    ):
        raise ValueError("Currency must be a three-letter code")

    if invested_amount is not None:
        quantity = invested_amount / purchase_price
    normalized_name = (company_name or "").strip()[:200] or None

    stock_query = (
        db.query(Stock)
        .filter(Stock.ticker == normalized_ticker, Stock.currency == normalized_currency)
    )
    if normalized_exchange:
        stock_query = stock_query.filter(Stock.exchange == normalized_exchange)
    stocks = stock_query.order_by(Stock.id).limit(2).all()
    if len(stocks) > 1:
        raise ValueError("Ticker matches multiple listings; provide the exchange")
    stock = stocks[0] if stocks else None
    if stock is None:
        stock = Stock(
            name=normalized_name or normalized_ticker,
            ticker=normalized_ticker,
            exchange=normalized_exchange or "UNKNOWN",
            currency=normalized_currency,
            company_name=normalized_name or normalized_ticker,
        )
        db.add(stock)
        db.flush()
    else:
        if not stock.is_active:
            stock.is_active = True
        if normalized_name and needs_company_name(stock):
            stock.name = stock.company_name = normalized_name

    lot = PurchaseLot(
        stock_id=stock.id,
        purchase_date=purchase_date,
        purchase_price=purchase_price,
        quantity=quantity,
    )
    db.add(lot)
    db.commit()
    db.refresh(lot)
    return lot


def update_purchase_lot(
    db: Session,
    lot: PurchaseLot,
    *,
    purchase_date: date | None = None,
    purchase_price: Decimal | None = None,
    quantity: Decimal | None = None,
    invested_amount: Decimal | None = None,
) -> PurchaseLot:
    if quantity is not None and invested_amount is not None:
        raise ValueError("Provide only one of quantity or invested_amount")
    updated_price = purchase_price if purchase_price is not None else _decimal(lot.purchase_price)
    if updated_price <= 0:
        raise ValueError("Purchase price must be positive")
    if quantity is not None:
        if quantity <= 0:
            raise ValueError("Quantity must be positive")
        lot.quantity = quantity
    elif invested_amount is not None:
        if invested_amount <= 0:
            raise ValueError("Invested amount must be positive")
        lot.quantity = invested_amount / updated_price
    if purchase_date is not None:
        lot.purchase_date = purchase_date
    lot.purchase_price = updated_price
    db.commit()
    db.refresh(lot)
    return lot


def _recent_prices(db: Session) -> dict[int, list[StockValue]]:
    recent: dict[int, list[StockValue]] = defaultdict(list)
    rows = (
        db.query(StockValue)
        .join(PurchaseLot, PurchaseLot.stock_id == StockValue.stock_id)
        .order_by(
            StockValue.stock_id,
            StockValue.date.desc(),
            StockValue.ingested_at.desc(),
            StockValue.id.desc(),
        )
        .all()
    )
    for row in rows:
        prices = recent[row.stock_id]
        if len(prices) >= 2:
            continue
        if not prices or prices[-1].date != row.date:
            prices.append(row)
    return recent


def get_portfolio(db: Session) -> dict[str, Any]:
    lots = (
        db.query(PurchaseLot)
        .options(joinedload(PurchaseLot.stock))
        .order_by(PurchaseLot.purchase_date, PurchaseLot.id)
        .all()
    )
    recent_prices = _recent_prices(db)
    grouped: dict[int, dict[str, Any]] = {}
    for lot in lots:
        stock = lot.stock
        position = grouped.setdefault(
            stock.id,
            {
                "stock": stock,
                "lots": [],
                "quantity": Decimal(0),
                "invested": Decimal(0),
                "last_purchase_date": lot.purchase_date,
                "purchase_lots": [],
            },
        )
        position["last_purchase_date"] = max(position["last_purchase_date"], lot.purchase_date)
        position["purchase_lots"].append(lot)
        quantity = _decimal(lot.quantity)
        invested = _decimal(lot.purchase_price) * quantity
        position["lots"].append(
            {
                "id": lot.id,
                "purchase_date": lot.purchase_date.isoformat(),
                "purchase_price": float(lot.purchase_price),
                "quantity": float(lot.quantity),
                "invested_amount": float(invested),
            }
        )
        position["quantity"] += quantity
        position["invested"] += invested

    results: list[dict[str, Any]] = []
    invested_by_currency: dict[str, Decimal] = defaultdict(Decimal)
    value_by_currency: dict[str, Decimal] = defaultdict(Decimal)
    daily_change_by_currency: dict[str, Decimal] = defaultdict(Decimal)
    daily_basis_by_currency: dict[str, Decimal] = defaultdict(Decimal)
    missing_price_currencies: set[str] = set()
    missing_daily_change_currencies: set[str] = set()
    all_prices_available = True
    all_daily_changes_available = True
    for item in grouped.values():
        stock = item["stock"]
        currency = stock.currency
        invested = item["invested"]
        price_history = recent_prices.get(stock.id, [])
        price = price_history[0] if price_history else None
        previous_price = price_history[1] if len(price_history) > 1 else None
        # The latest close is shown even when it predates the purchase (bought today or at
        # a weekend); the dashboard marks how old it is.
        current_price = _decimal(price.close) if price is not None else None
        current_value = current_price * item["quantity"] if current_price is not None else None
        gain_loss = current_value - invested if current_value is not None else None
        gain_loss_percent = (
            float(gain_loss / invested * 100) if gain_loss is not None and invested else None
        )
        daily_change = None
        daily_change_percent = None
        if price is not None and previous_price is not None:
            previous_quantity = sum(
                (
                    _decimal(lot.quantity)
                    for lot in item["purchase_lots"]
                    if lot.purchase_date <= previous_price.date
                ),
                Decimal(0),
            )
            new_lots = [
                lot
                for lot in item["purchase_lots"]
                if previous_price.date < lot.purchase_date <= price.date
            ]
            daily_change_value = previous_quantity * (
                _decimal(price.close) - _decimal(previous_price.close)
            ) + sum(
                (
                    _decimal(lot.quantity)
                    * (_decimal(price.close) - _decimal(lot.purchase_price))
                    for lot in new_lots
                ),
                Decimal(0),
            )
            daily_basis = previous_quantity * _decimal(previous_price.close) + sum(
                (_decimal(lot.purchase_price) * _decimal(lot.quantity) for lot in new_lots),
                Decimal(0),
            )
            daily_change = float(daily_change_value)
            daily_change_percent = (
                float(daily_change_value / daily_basis * 100) if daily_basis else None
            )
            daily_change_by_currency[currency] += daily_change_value
            daily_basis_by_currency[currency] += daily_basis
        else:
            all_daily_changes_available = False
            missing_daily_change_currencies.add(currency)
        if current_value is None:
            all_prices_available = False
            missing_price_currencies.add(currency)
        else:
            value_by_currency[currency] += current_value
        invested_by_currency[currency] += invested
        results.append(
            {
                "stock_id": stock.id,
                "ticker": stock.ticker,
                "name": stock.company_name or stock.name,
                "currency": currency,
                "quantity": float(item["quantity"]),
                "invested_amount": float(invested),
                "average_cost_per_share": float(invested / item["quantity"]),
                "current_price": float(current_price) if current_price is not None else None,
                "current_price_date": price.date.isoformat() if price is not None else None,
                "current_value": float(current_value) if current_value is not None else None,
                "gain_loss": float(gain_loss) if gain_loss is not None else None,
                "gain_loss_percent": gain_loss_percent,
                "daily_change": daily_change,
                "daily_change_percent": daily_change_percent,
                "weight_percent": None,
                "lots": item["lots"],
            }
        )

    currencies = set(invested_by_currency)
    currency_totals = {}
    for currency, invested in invested_by_currency.items():
        current_value = value_by_currency.get(currency)
        currency_prices_available = currency not in missing_price_currencies
        currency_daily_available = currency not in missing_daily_change_currencies
        currency_daily_change = daily_change_by_currency.get(currency, Decimal(0))
        currency_daily_basis = daily_basis_by_currency.get(currency, Decimal(0))
        currency_totals[currency] = {
            "invested_amount": float(invested),
            "current_value": float(current_value or 0) if currency_prices_available else None,
            "gain_loss": float((current_value or Decimal(0)) - invested) if currency_prices_available else None,
            "daily_change": float(currency_daily_change) if currency_daily_available else None,
            "daily_change_percent": (
                float(currency_daily_change / currency_daily_basis * 100)
                if currency_daily_available and currency_daily_basis
                else None
            ),
        }

    single_currency = len(currencies) <= 1
    total_invested = sum(invested_by_currency.values(), Decimal(0))
    total_value = sum(value_by_currency.values(), Decimal(0)) if all_prices_available else None
    if single_currency and currencies == {BASE_CURRENCY}:
        for result in results:
            if result["current_value"] is not None and total_value:
                result["weight_percent"] = result["current_value"] / float(total_value) * 100
        total_gain = total_value - total_invested if total_value is not None else None
        total_gain_percent = (
            float(total_gain / total_invested * 100) if total_gain is not None and total_invested else None
        )
        total_daily_change = (
            sum(daily_change_by_currency.values(), Decimal(0))
            if all_daily_changes_available
            else None
        )
        total_daily_basis = sum(daily_basis_by_currency.values(), Decimal(0))
        totals = {
            "invested_amount": float(total_invested),
            "current_value": float(total_value) if total_value is not None else None,
            "gain_loss": float(total_gain) if total_gain is not None else None,
            "gain_loss_percent": total_gain_percent,
            "daily_change": float(total_daily_change) if total_daily_change is not None else None,
            "daily_change_percent": (
                float(total_daily_change / total_daily_basis * 100)
                if total_daily_change is not None and total_daily_basis
                else None
            ),
        }
    elif not currencies:
        totals = {
            "invested_amount": 0.0,
            "current_value": 0.0,
            "gain_loss": 0.0,
            "gain_loss_percent": 0.0,
            "daily_change": 0.0,
            "daily_change_percent": 0.0,
        }
    else:
        totals = {
            "invested_amount": None,
            "current_value": None,
            "gain_loss": None,
            "gain_loss_percent": None,
            "daily_change": None,
            "daily_change_percent": None,
        }

    return {
        "base_currency": BASE_CURRENCY,
        "totals": totals,
        "currency_totals": currency_totals,
        "positions": results,
        "requires_fx_conversion": any(currency != BASE_CURRENCY for currency in currencies),
    }


def get_portfolio_performance(db: Session) -> dict[str, Any]:
    lots = (
        db.query(PurchaseLot)
        .options(joinedload(PurchaseLot.stock))
        .order_by(PurchaseLot.purchase_date, PurchaseLot.id)
        .all()
    )
    currencies = {lot.stock.currency for lot in lots}
    if any(currency != BASE_CURRENCY for currency in currencies):
        return {"currency": BASE_CURRENCY, "points": [], "requires_fx_conversion": True}
    if not lots:
        return {"currency": BASE_CURRENCY, "points": [], "requires_fx_conversion": False}

    stock_ids = {lot.stock_id for lot in lots}
    price_rows = (
        db.query(StockValue)
        .filter(StockValue.stock_id.in_(stock_ids))
        .order_by(
            StockValue.date,
            StockValue.stock_id,
            StockValue.ingested_at.desc(),
            StockValue.id.desc(),
        )
        .all()
    )
    prices_by_date: dict[date, dict[int, Decimal]] = defaultdict(dict)
    for row in price_rows:
        prices_by_date[row.date].setdefault(row.stock_id, _decimal(row.close))

    lots_by_date: dict[date, list[PurchaseLot]] = defaultdict(list)
    for lot in lots:
        lots_by_date[lot.purchase_date].append(lot)

    dates = sorted(set(prices_by_date) | set(lots_by_date))
    quantities: dict[int, Decimal] = defaultdict(Decimal)
    last_prices: dict[int, Decimal] = {}
    points = []
    for day in dates:
        for lot in lots_by_date.get(day, []):
            quantities[lot.stock_id] += _decimal(lot.quantity)
        last_prices.update(prices_by_date.get(day, {}))
        held_stock_ids = {stock_id for stock_id, quantity in quantities.items() if quantity > 0}
        if not held_stock_ids or not held_stock_ids.issubset(last_prices):
            continue
        current_value = sum(
            (quantities[stock_id] * last_prices[stock_id] for stock_id in held_stock_ids),
            Decimal(0),
        )
        invested = sum(
            (
                _decimal(lot.purchase_price) * _decimal(lot.quantity)
                for lot in lots
                if lot.purchase_date <= day
            ),
            Decimal(0),
        )
        points.append(
            {
                "date": day.isoformat(),
                "value": float(current_value),
                "invested_amount": float(invested),
            }
        )
    return {"currency": BASE_CURRENCY, "points": points, "requires_fx_conversion": False}


__all__ = [
    "BASE_CURRENCY",
    "create_purchase_lot",
    "needs_company_name",
    "get_portfolio",
    "get_portfolio_performance",
    "update_purchase_lot",
]

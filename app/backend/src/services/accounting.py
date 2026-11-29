"""Positions from transactions and stored prices (spec §5.3). Pure computation, no network."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from models.schema import Account, FundNav, Instrument, PriceDaily, Transaction
from services.ledger import ordered

ZERO = Decimal(0)
TAX_RATES = {"cto": Decimal("0.30"), "employee_savings": Decimal("0.172")}
EMPLOYEE_SAVINGS_TAX_NOTE = "Plus-value PEE : prélèvements sociaux uniquement (estimation)"


@dataclass
class Position:
    account_id: int
    instrument_id: int
    symbol: str
    name: str
    kind: str
    group: str  # symbol used for exposure: a fund is grouped with the share it tracks
    quantity: Decimal = ZERO
    pmp: Decimal = ZERO
    invested: Decimal = ZERO
    price: Decimal | None = None
    price_date: date | None = None
    value: Decimal | None = None
    value_is_estimate: bool = False
    unrealised: Decimal | None = None
    realised: Decimal = ZERO
    dividends: Decimal = ZERO
    fees: Decimal = ZERO
    tax_if_sold: Decimal | None = None
    net_if_sold: Decimal | None = None
    locked_quantity: Decimal = ZERO
    next_unlock: date | None = None
    missing: str | None = None  # None | "no_price" | "no_nav"
    tax_note: str | None = None
    unlock_dates: list[tuple[date, Decimal]] = field(default_factory=list, repr=False)


def _d(value) -> Decimal:
    return ZERO if value is None else Decimal(str(value))


def latest_close(session: Session, instrument_id: int, as_of: date) -> tuple[Decimal, date] | None:
    row = session.execute(
        select(PriceDaily.close, PriceDaily.date)
        .where(PriceDaily.instrument_id == instrument_id, PriceDaily.date <= as_of)
        .order_by(PriceDaily.date.desc()).limit(1)
    ).first()
    return None if row is None else (_d(row.close), row.date)


def fund_price(session: Session, fund: Instrument, as_of: date) -> tuple[Decimal | None, date | None, bool]:
    """Latest manual NAV, moved by the tracked share since the NAV date (estimate)."""
    nav = session.scalar(select(FundNav).where(FundNav.instrument_id == fund.id, FundNav.date <= as_of)
                         .order_by(FundNav.date.desc()).limit(1))
    if nav is None:
        return None, None, False
    if fund.tracks_instrument_id:
        today = latest_close(session, fund.tracks_instrument_id, as_of)
        at_nav = latest_close(session, fund.tracks_instrument_id, nav.date)
        if today and at_nav and today[1] > nav.date and at_nav[0] > 0:
            return _d(nav.nav) * today[0] / at_nav[0], today[1], True
    return _d(nav.nav), nav.date, False


def _replay(position: Position, transactions: list[Transaction]) -> None:
    cost = ZERO
    for tx in ordered(transactions):
        fees = _d(tx.fees)
        position.fees += fees
        if tx.kind == "buy":
            cost += _d(tx.quantity) * _d(tx.unit_price) + fees
            position.quantity += _d(tx.quantity)
            if tx.unlock_date:
                position.unlock_dates.append((tx.unlock_date, _d(tx.quantity)))
        elif tx.kind == "sell":
            quantity = _d(tx.quantity)
            if position.quantity <= 0:  # rejected by the API; never divide by zero on bad data
                continue
            average = cost / position.quantity
            position.realised += quantity * _d(tx.unit_price) - fees - quantity * average
            cost -= quantity * average
            position.quantity -= quantity
        elif tx.kind == "dividend":
            position.dividends += _d(tx.amount)
        elif tx.kind == "fee":
            position.fees += _d(tx.amount)
    position.invested = cost if position.quantity else ZERO
    position.pmp = cost / position.quantity if position.quantity else ZERO


def _value(session: Session, position: Position, instrument: Instrument, account: Account, as_of: date) -> None:
    if instrument.kind == "fund":
        price, price_date, estimate = fund_price(session, instrument, as_of)
        if price is None:
            position.missing = "no_nav"
            return
        position.value_is_estimate = estimate
    else:
        close = latest_close(session, instrument.id, as_of)
        if close is None:
            position.missing = "no_price"
            return
        price, price_date = close
    position.price, position.price_date = price, price_date
    position.value = position.quantity * price
    position.unrealised = position.value - position.invested
    rate = TAX_RATES[account.kind]
    position.tax_if_sold = rate * max(position.unrealised, ZERO)
    position.net_if_sold = position.value - position.tax_if_sold
    if account.kind == "employee_savings":
        position.tax_note = EMPLOYEE_SAVINGS_TAX_NOTE


def positions(session: Session, as_of: date, include_closed: bool = False) -> list[Position]:
    transactions = session.scalars(select(Transaction).where(
        Transaction.date <= as_of, Transaction.instrument_id.is_not(None)))
    grouped: dict[tuple[int, int], list[Transaction]] = defaultdict(list)
    for tx in transactions:
        grouped[(tx.account_id, tx.instrument_id)].append(tx)
    result = []
    for (account_id, instrument_id), rows in sorted(grouped.items()):
        account, instrument = session.get(Account, account_id), session.get(Instrument, instrument_id)
        tracked = session.get(Instrument, instrument.tracks_instrument_id) if instrument.tracks_instrument_id else None
        position = Position(account_id, instrument_id, instrument.symbol, instrument.name, instrument.kind,
                            group=tracked.symbol if tracked else instrument.symbol)
        _replay(position, rows)
        if position.quantity <= 0:
            if include_closed and (position.realised or position.dividends):
                result.append(position)
            continue
        future = [(day, quantity) for day, quantity in position.unlock_dates if day > as_of]
        position.locked_quantity = min(position.quantity, sum((q for _, q in future), ZERO))
        position.next_unlock = min((day for day, _ in future), default=None)
        _value(session, position, instrument, account, as_of)
        result.append(position)
    return result


def _cash(session: Session, account_id: int, as_of: date) -> Decimal | None:
    rows = list(session.scalars(select(Transaction).where(Transaction.account_id == account_id,
                                                          Transaction.date <= as_of)))
    if not any(tx.kind == "deposit" for tx in rows):
        return None
    cash = ZERO
    for tx in rows:
        fees = _d(tx.fees)
        if tx.kind == "deposit":
            cash += _d(tx.amount)
        elif tx.kind == "withdrawal":
            cash -= _d(tx.amount)
        elif tx.kind == "buy":
            cash -= _d(tx.quantity) * _d(tx.unit_price) + fees
        elif tx.kind == "sell":
            cash += _d(tx.quantity) * _d(tx.unit_price) - fees
        elif tx.kind == "dividend":
            cash += _d(tx.amount)
        elif tx.kind == "fee":
            cash -= _d(tx.amount)
    return cash


def summarise(items: list[Position]) -> dict:
    priced = [p for p in items if p.missing is None and p.quantity > 0]
    return {
        "value": sum((p.value for p in priced), ZERO),
        "invested": sum((p.invested for p in priced), ZERO),
        "unrealised": sum((p.unrealised for p in priced), ZERO),
        "realised": sum((p.realised for p in items), ZERO),
        "dividends": sum((p.dividends for p in items), ZERO),
        "incomplete": any(p.missing for p in items if p.quantity > 0),
    }


def account_summary(session: Session, as_of: date, items: list[Position] | None = None) -> list[dict]:
    items = positions(session, as_of, include_closed=True) if items is None else items
    summaries = []
    for account in session.scalars(select(Account).order_by(Account.id)):
        mine = [p for p in items if p.account_id == account.id]
        summaries.append({"id": account.id, "name": account.name, "kind": account.kind, "broker": account.broker,
                          **summarise(mine), "cash": _cash(session, account.id, as_of)})
    return summaries


def exposure_by_group(items: list[Position]) -> dict[str, Decimal]:
    values: dict[str, Decimal] = defaultdict(lambda: ZERO)
    for position in items:
        if position.value is not None and position.quantity > 0:
            values[position.group] += position.value
    total = sum(values.values(), ZERO)
    if not total:
        return {}
    return {group: value * 100 / total for group, value in sorted(values.items(), key=lambda kv: -kv[1])}

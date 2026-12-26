"""Positions from transactions and stored prices (spec §5.3). Pure computation, no network."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from models.schema import Account, FundNav, Instrument, PriceDaily, Transaction
from runtime_settings import get_setting
from services.ledger import ordered

ZERO = Decimal(0)
# PFU 31.4 % and social charges 18.6 % on capital income from 1 January 2026 (LFSS 2026); editable in settings.
# A PEA held 5 years or more pays the social charges only (18.6 % from 2026 as well).
TAX_RATE_DEFAULTS = {"cto": 0.314, "pea": 0.186, "employee_savings": 0.186}
TAX_RATE_SETTINGS = {"cto": "TAX_RATE_CTO", "pea": "TAX_RATE_PEA", "employee_savings": "TAX_RATE_EMPLOYEE_SAVINGS"}
EMPLOYEE_SAVINGS_TAX_NOTE = "Plus-value PEE : prélèvements sociaux uniquement (estimation)"
PEA_TAX_NOTE = "Plus-value PEA de plus de 5 ans : prélèvements sociaux uniquement (estimation)"
TAX_NOTES = {"employee_savings": EMPLOYEE_SAVINGS_TAX_NOTE, "pea": PEA_TAX_NOTE}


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


def estimate_fund_price(nav: Decimal, nav_date: date, close_now: tuple[Decimal, date] | None,
                        close_at_nav: tuple[Decimal, date] | None) -> tuple[Decimal, date, bool]:
    """Move the NAV by the tracked share's change since the NAV date; else the NAV unchanged."""
    if close_now and close_at_nav and close_now[1] > nav_date and close_at_nav[0] > 0:
        return nav * close_now[0] / close_at_nav[0], close_now[1], True
    return nav, nav_date, False


def fund_price(session: Session, fund: Instrument, as_of: date) -> tuple[Decimal | None, date | None, bool]:
    """Latest manual NAV, moved by the tracked share since the NAV date (estimate)."""
    nav = session.scalar(select(FundNav).where(FundNav.instrument_id == fund.id, FundNav.date <= as_of)
                         .order_by(FundNav.date.desc()).limit(1))
    if nav is None:
        return None, None, False
    close_now = close_at_nav = None
    if fund.tracks_instrument_id:
        close_now = latest_close(session, fund.tracks_instrument_id, as_of)
        close_at_nav = latest_close(session, fund.tracks_instrument_id, nav.date)
    return estimate_fund_price(_d(nav.nav), nav.date, close_now, close_at_nav)


class Book:
    """Running PMP state of one (account, instrument); apply transactions in ledger order."""

    def __init__(self) -> None:
        self.quantity = self.cost = self.realised = self.dividends = self.fees = ZERO
        self.unlock_dates: list[tuple[date, Decimal]] = []

    def apply(self, tx: Transaction) -> None:
        fees, tax = _d(tx.fees), _d(tx.tax)
        self.fees += fees
        if tx.kind in ("buy", "transfer_in"):
            if tx.kind == "transfer_in" and tx.amount is not None:
                # A switch or merger carries the cost basis of the units it replaced.
                self.cost += _d(tx.amount)
            else:
                self.cost += _d(tx.quantity) * _d(tx.unit_price) + fees + tax
            self.quantity += _d(tx.quantity)
            if tx.unlock_date:
                self.unlock_dates.append((tx.unlock_date, _d(tx.quantity)))
        elif tx.kind in ("sell", "transfer_out"):
            if self.quantity <= 0:  # rejected by the API; never divide by zero on bad data
                return
            quantity = _d(tx.quantity)
            average = self.cost / self.quantity
            if tx.kind == "sell":
                self.realised += quantity * _d(tx.unit_price) - fees - tax - quantity * average
            # A transfer out realises nothing: its cost basis moves with the units.
            self.cost -= quantity * average
            self.quantity -= quantity
        elif tx.kind == "dividend":
            self.dividends += _d(tx.amount) - tax
        elif tx.kind == "fee":
            self.fees += _d(tx.amount)

    @property
    def invested(self) -> Decimal:
        return self.cost if self.quantity else ZERO


def _replay(position: Position, transactions: list[Transaction]) -> None:
    book = Book()
    for tx in ordered(transactions):
        book.apply(tx)
    position.quantity, position.realised = book.quantity, book.realised
    position.dividends, position.fees, position.unlock_dates = book.dividends, book.fees, book.unlock_dates
    position.invested = book.invested
    position.pmp = book.cost / book.quantity if book.quantity else ZERO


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
    kind = account.kind if account.kind in TAX_RATE_SETTINGS else "cto"
    rate = Decimal(str(get_setting(TAX_RATE_SETTINGS[kind], TAX_RATE_DEFAULTS[kind])))
    position.tax_if_sold = rate * max(position.unrealised, ZERO)
    position.net_if_sold = position.value - position.tax_if_sold
    position.tax_note = TAX_NOTES.get(account.kind, position.tax_note)


def positions(session: Session, as_of: date, include_closed: bool = False,
              account_ids: set[int] | None = None) -> list[Position]:
    """Positions per (account, instrument); ``account_ids`` limits them to the caller's accounts."""
    statement = select(Transaction).where(Transaction.date <= as_of, Transaction.instrument_id.is_not(None))
    if account_ids is not None:
        statement = statement.where(Transaction.account_id.in_(account_ids))
    transactions = session.scalars(statement)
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


def cash_effect(tx: Transaction) -> Decimal:
    """What one transaction adds to (or takes from) the account's cash."""
    fees, tax = _d(tx.fees), _d(tx.tax)
    if tx.kind == "deposit":
        return _d(tx.amount)
    if tx.kind in ("withdrawal", "fee"):
        return -_d(tx.amount)
    if tx.kind == "buy":
        return -(_d(tx.quantity) * _d(tx.unit_price) + fees + tax)
    if tx.kind == "sell":
        return _d(tx.quantity) * _d(tx.unit_price) - fees - tax
    if tx.kind == "dividend":
        return _d(tx.amount) - tax
    return ZERO


def _cash(session: Session, account_id: int, as_of: date) -> Decimal | None:
    rows = list(session.scalars(select(Transaction).where(Transaction.account_id == account_id,
                                                          Transaction.date <= as_of)))
    if not any(tx.kind == "deposit" for tx in rows):
        return None
    return sum((cash_effect(tx) for tx in rows), ZERO)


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


def account_summary(session: Session, as_of: date, items: list[Position] | None = None,
                    account_ids: set[int] | None = None) -> list[dict]:
    items = positions(session, as_of, include_closed=True, account_ids=account_ids) if items is None else items
    summaries = []
    statement = select(Account).order_by(Account.id)
    if account_ids is not None:
        statement = statement.where(Account.id.in_(account_ids))
    for account in session.scalars(statement):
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

"""Value over time, money-weighted (XIRR) and time-weighted returns, CAC 40 comparison."""

from __future__ import annotations

from bisect import bisect_right
from collections import defaultdict
from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from models.schema import FundNav, Instrument, PriceDaily, Transaction
from services.accounting import ZERO, Book, estimate_fund_price, latest_close, positions
from services.ledger import ordered

BENCHMARK_SYMBOL = "^FCHI"


def _f(value) -> float:
    return float(value or 0)


def _scoped(statement, account_id: int | None, account_ids: set[int] | None):
    if account_id is not None:
        statement = statement.where(Transaction.account_id == account_id)
    if account_ids is not None:
        statement = statement.where(Transaction.account_id.in_(account_ids))
    return statement


def _transactions(session: Session, account_id: int | None, end: date | None = None,
                  account_ids: set[int] | None = None) -> list[Transaction]:
    statement = _scoped(select(Transaction).where(Transaction.kind.in_(("buy", "sell", "dividend", "fee"))),
                        account_id, account_ids)
    if end is not None:
        statement = statement.where(Transaction.date <= end)
    return list(session.scalars(statement))


def _flow(tx: Transaction) -> float:
    """Money moved into the holdings (positive) or taken out of them (negative)."""
    if tx.kind == "buy":
        return _f(tx.quantity) * _f(tx.unit_price) + _f(tx.fees)
    if tx.kind == "sell":
        return -(_f(tx.quantity) * _f(tx.unit_price) - _f(tx.fees))
    if tx.kind == "fee":
        return _f(tx.amount)  # money spent on the holding without adding value
    return -_f(tx.amount)  # dividend


def portfolio_flows(session: Session, account_id: int | None, end: date | None = None) -> dict[date, float]:
    flows: dict[date, float] = defaultdict(float)
    for tx in _transactions(session, account_id, end):
        flows[tx.date] += _flow(tx)
    return dict(sorted(flows.items()))


def investor_flows(session: Session, account_id: int | None, end: date | None = None) -> list[tuple[date, float]]:
    return [(day, -amount) for day, amount in portfolio_flows(session, account_id, end).items()]


def first_transaction_date(session: Session, account_id: int | None,
                           account_ids: set[int] | None = None) -> date | None:
    days = [tx.date for tx in _transactions(session, account_id, account_ids=account_ids)]
    return min(days, default=None)


class _Prices:
    """In-memory closes and NAVs, so the series needs three queries instead of one per day."""

    def __init__(self, session: Session, end: date) -> None:
        self.closes: dict[int, tuple[list[date], list[Decimal]]] = defaultdict(lambda: ([], []))
        self.navs: dict[int, tuple[list[date], list[Decimal]]] = defaultdict(lambda: ([], []))
        for row in session.execute(select(PriceDaily.instrument_id, PriceDaily.date, PriceDaily.close)
                                   .where(PriceDaily.date <= end).order_by(PriceDaily.date)):
            days, values = self.closes[row.instrument_id]
            days.append(row.date)
            values.append(Decimal(str(row.close)))
        for row in session.execute(select(FundNav.instrument_id, FundNav.date, FundNav.nav)
                                   .where(FundNav.date <= end).order_by(FundNav.date)):
            days, values = self.navs[row.instrument_id]
            days.append(row.date)
            values.append(Decimal(str(row.nav)))

    @staticmethod
    def _last(table, instrument_id: int, day: date) -> tuple[Decimal, date] | None:
        days, values = table.get(instrument_id, ([], []))
        index = bisect_right(days, day) - 1
        return None if index < 0 else (values[index], days[index])

    def price(self, instrument: Instrument, day: date) -> Decimal | None:
        if instrument.kind != "fund":
            close = self._last(self.closes, instrument.id, day)
            return None if close is None else close[0]
        nav = self._last(self.navs, instrument.id, day)
        if nav is None:
            return None
        tracked = instrument.tracks_instrument_id
        close_now = self._last(self.closes, tracked, day) if tracked else None
        close_at_nav = self._last(self.closes, tracked, nav[1]) if tracked else None
        return estimate_fund_price(nav[0], nav[1], close_now, close_at_nav)[0]


def value_series(session: Session, start: date, end: date, account_id: int | None = None,
                 account_ids: set[int] | None = None) -> list[dict]:
    """Daily value of the priced holdings, with each day's external `flow` for the time-weighted return.

    A holding counts only once it has a price: its purchases made while unpriced are not flows, and the day it
    gets its first price (e.g. the first FCPE unit value) its market value enters as a flow, not as a return.
    """
    days = sorted(set(session.scalars(
        select(PriceDaily.date).join(Instrument, Instrument.id == PriceDaily.instrument_id)
        .where(Instrument.kind != "index", PriceDaily.date >= start, PriceDaily.date <= end)
    )))
    instruments = {instrument.id: instrument for instrument in session.scalars(select(Instrument))}
    statement = _scoped(select(Transaction).where(Transaction.instrument_id.is_not(None), Transaction.date <= end),
                        account_id, account_ids)
    transactions = ordered(session.scalars(statement))
    prices = _Prices(session, end)
    books: dict[tuple[int, int], Book] = defaultdict(Book)
    previous: dict[tuple[int, int], Decimal] = {}  # value of each book counted on the previous point
    series, cursor = [], 0
    for day in days:
        day_flows: dict[tuple[int, int], Decimal] = defaultdict(lambda: ZERO)
        while cursor < len(transactions) and transactions[cursor].date <= day:
            tx = transactions[cursor]
            books[(tx.account_id, tx.instrument_id)].apply(tx)
            day_flows[(tx.account_id, tx.instrument_id)] += Decimal(str(_flow(tx)))
            cursor += 1
        value = invested = flow = ZERO
        current: dict[tuple[int, int], Decimal] = {}
        for key, book in books.items():
            price = prices.price(instruments[key[1]], day) if book.quantity > 0 else None
            if price is not None:
                current[key] = book.quantity * price
                value += current[key]
                invested += book.invested
                flow += day_flows[key] if key in previous else current[key]
            elif key in previous:
                # Sold out (proceeds are the flow) or, rarely, lost its price (leaves at its last value).
                flow += day_flows[key] if book.quantity <= 0 else -previous[key]
        previous = current
        series.append({"date": day, "value": float(value), "invested": float(invested), "flow": float(flow)})
    return series


def xirr(flows: list[tuple[date, float]]) -> float | None:
    flows = [(day, amount) for day, amount in flows if amount]
    if not flows or not (any(a > 0 for _, a in flows) and any(a < 0 for _, a in flows)):
        return None
    origin = min(day for day, _ in flows)
    years = [((day - origin).days / 365.0, amount) for day, amount in flows]

    def npv(rate: float) -> float:
        return sum(amount / (1 + rate) ** t for t, amount in years)

    rate = 0.1
    for _ in range(50):  # Newton
        derivative = sum(-t * amount / (1 + rate) ** (t + 1) for t, amount in years)
        if derivative == 0:
            break
        step = npv(rate) / derivative
        rate -= step
        if rate <= -0.99:
            break
        if abs(step) < 1e-10:
            return rate
    low, high = -0.99, 10.0  # bisection fallback
    if npv(low) * npv(high) > 0:
        return None
    for _ in range(200):
        middle = (low + high) / 2
        if npv(low) * npv(middle) <= 0:
            high = middle
        else:
            low = middle
    return (low + high) / 2


def twr(series: list[dict], flows: dict[date, float]) -> float | None:
    """Chain daily returns, removing flows; flows on non-trading days count on the next point."""
    if not series:
        return None
    pending = sorted(flows.items())
    growth, previous = 1.0, None
    for point in series:
        flow = 0.0
        while pending and pending[0][0] <= point["date"]:
            flow += pending.pop(0)[1]
        if previous:
            growth *= (point["value"] - flow) / previous
        previous = point["value"]
    return growth - 1


def benchmark_return(session: Session, start: date, end: date) -> float | None:
    index = session.scalar(select(Instrument).where(Instrument.symbol == BENCHMARK_SYMBOL))
    if index is None:
        return None
    first = session.execute(
        select(PriceDaily.close).where(PriceDaily.instrument_id == index.id, PriceDaily.date >= start,
                                       PriceDaily.date <= end).order_by(PriceDaily.date).limit(1)
    ).scalar()
    last = latest_close(session, index.id, end)
    if not first or last is None:
        return None
    return float(last[0]) / float(first) - 1


def performance(session: Session, as_of: date, account_id: int | None = None,
                account_ids: set[int] | None = None) -> dict:
    """``account_ids`` limits the whole computation to the caller's accounts (None: every account)."""
    start = first_transaction_date(session, account_id, account_ids)
    if start is None:
        return {"start": None, "series": [], "xirr": None, "twr": None, "incomplete": False,
                "benchmark": {"symbol": BENCHMARK_SYMBOL, "return": None}}
    series = value_series(session, start, as_of, account_id, account_ids)
    final_value = series[-1]["value"] if series else 0.0
    # XIRR uses the same priced-holdings flows as TWR, so an unpriced fund never distorts it.
    flows = [(point["date"], -point["flow"]) for point in series] + [(as_of, final_value)]
    incomplete = any(p.missing for p in positions(session, as_of, account_ids=account_ids)
                     if p.quantity > 0 and (account_id is None or p.account_id == account_id))
    return {
        "start": start.isoformat(),
        "series": [{"date": point["date"].isoformat(), "value": point["value"], "invested": point["invested"]}
                   for point in series],
        "xirr": xirr(flows),
        "twr": twr(series, {point["date"]: point["flow"] for point in series}),
        "incomplete": incomplete,
        "benchmark": {"symbol": BENCHMARK_SYMBOL, "return": benchmark_return(session, start, as_of)},
    }

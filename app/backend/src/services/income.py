"""Dividends and passive income (ADR 0027). Pure computation over stored rows, no network.

Received: ``dividend`` transactions (gross ``amount``, withholding in ``tax``) and Amundi
dividends reinvested into the fund (``buy`` with origin ``reinvested_dividend``).
Expected: for every share still held, each dividend received in the last 12 months is
repeated per share at today's quantity, on the same day one year later. Upcoming
ex-dividend and payment dates come from the collected corporate events.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from models.schema import Account, CorporateEvent, Instrument, Transaction
from services.accounting import ZERO, Book, positions
from services.ledger import ordered

YEAR = timedelta(days=365)


def _d(value) -> Decimal:
    return ZERO if value is None else Decimal(str(value))


def _scoped(statement, readable: set[int] | None):
    return statement if readable is None else statement.where(Transaction.account_id.in_(readable))


def payments(session: Session, readable: set[int] | None, end: date) -> list[dict]:
    """Every dividend received up to ``end``, with the quantity held that day (per-share amount)."""
    rows = ordered(session.scalars(_scoped(
        select(Transaction).where(Transaction.instrument_id.is_not(None), Transaction.date <= end), readable)))
    books: dict[tuple[int, int], Book] = defaultdict(Book)
    found = []
    for tx in rows:
        key = (tx.account_id, tx.instrument_id)
        held = books[key].quantity
        if tx.kind == "dividend":
            gross, tax = _d(tx.amount), _d(tx.tax)
            found.append({"date": tx.date, "account_id": tx.account_id, "instrument_id": tx.instrument_id,
                          "gross": gross, "tax": tax, "net": gross - tax, "reinvested": False,
                          "per_share": (gross - tax) / held if held > 0 else None})
        elif tx.kind == "buy" and tx.origin == "reinvested_dividend":
            net = _d(tx.amount) if tx.amount is not None else _d(tx.quantity) * _d(tx.unit_price)
            found.append({"date": tx.date, "account_id": tx.account_id, "instrument_id": tx.instrument_id,
                          "gross": net, "tax": ZERO, "net": net, "reinvested": True, "per_share": None})
        books[key].apply(tx)
    return found


def income(session: Session, year: int, today: date, readable: set[int] | None = None) -> dict:
    """Dividends of ``year`` by month and by holding, the last and next 12 months, and upcoming dates."""
    received = payments(session, readable, today)
    names = {row.id: (row.symbol, row.name) for row in session.scalars(select(Instrument))}
    accounts = {row.id: row.name for row in session.scalars(select(Account))}

    months = [{"month": f"{year}-{m:02d}", "net": ZERO, "gross": ZERO} for m in range(1, 13)]
    this_year = [p for p in received if p["date"].year == year]
    for payment in this_year:
        months[payment["date"].month - 1]["net"] += payment["net"]
        months[payment["date"].month - 1]["gross"] += payment["gross"]

    last_12 = [p for p in received if today - YEAR < p["date"] <= today]
    held = [p for p in positions(session, today, account_ids=readable) if p.quantity > 0]
    by_key = {(p.account_id, p.instrument_id): p for p in held}

    expected = []
    for payment in last_12:
        position = by_key.get((payment["account_id"], payment["instrument_id"]))
        if position is None or payment["per_share"] is None:
            continue  # sold since, or a reinvested fund dividend (no per-share amount)
        expected.append({"date": payment["date"] + YEAR, "account_id": payment["account_id"],
                         "instrument_id": payment["instrument_id"],
                         "net": payment["per_share"] * position.quantity})

    lines: dict[tuple[int, int], dict] = {}
    for position in held:
        lines[(position.account_id, position.instrument_id)] = {
            "account_id": position.account_id, "instrument_id": position.instrument_id,
            "invested": position.invested, "value": position.value,
            "year_net": ZERO, "last_12m_net": ZERO, "next_12m_net": ZERO}
    for payment in this_year:
        line = lines.get((payment["account_id"], payment["instrument_id"]))
        if line is not None:
            line["year_net"] += payment["net"]
    for payment in last_12:
        line = lines.get((payment["account_id"], payment["instrument_id"]))
        if line is not None:
            line["last_12m_net"] += payment["net"]
    for item in expected:
        lines[(item["account_id"], item["instrument_id"])]["next_12m_net"] += item["net"]

    holdings = []
    for line in lines.values():
        if not (line["year_net"] or line["last_12m_net"]):
            continue
        symbol, name = names[line["instrument_id"]]
        invested, value = line["invested"], line["value"]
        holdings.append({
            **line, "symbol": symbol, "name": name, "account": accounts.get(line["account_id"]),
            # Yield on cost: what the last 12 months paid on what the line cost.
            "yield_on_cost_pct": line["last_12m_net"] * 100 / invested if invested else None,
            "yield_pct": line["last_12m_net"] * 100 / value if value else None,
        })
    holdings.sort(key=lambda line: -line["last_12m_net"])

    held_ids = {p.instrument_id for p in held}
    events = session.scalars(select(CorporateEvent).where(
        CorporateEvent.instrument_id.in_(held_ids), CorporateEvent.date >= today,
        CorporateEvent.kind.in_(("ex_dividend", "dividend_payment"))).order_by(CorporateEvent.date)) if held_ids else []
    upcoming = [{"date": e.date, "kind": e.kind, "instrument_id": e.instrument_id,
                 "symbol": names[e.instrument_id][0], "name": names[e.instrument_id][1]} for e in events]
    expected.sort(key=lambda item: item["date"])

    return {
        "year": year,
        "received": {"net": sum((p["net"] for p in this_year), ZERO),
                     "gross": sum((p["gross"] for p in this_year), ZERO),
                     "withholding": sum((p["tax"] for p in this_year), ZERO),
                     "reinvested": sum((p["net"] for p in this_year if p["reinvested"]), ZERO),
                     "count": len(this_year)},
        "last_12m_net": sum((p["net"] for p in last_12), ZERO),
        "next_12m_net": sum((item["net"] for item in expected), ZERO),
        "months": months,
        "holdings": holdings,
        "expected": [{**item, "symbol": names[item["instrument_id"]][0], "name": names[item["instrument_id"]][1]}
                     for item in expected],
        "upcoming_events": upcoming,
        "payments": [{**p, "symbol": names[p["instrument_id"]][0], "name": names[p["instrument_id"]][1]}
                     for p in sorted(this_year, key=lambda p: p["date"], reverse=True)],
    }


__all__ = ["income", "payments"]

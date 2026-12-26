"""The month or the year in one page (ADR 0027, 0030): net worth, holdings, income, spending, fees. No LLM.

Every figure comes from stored rows. Net worth uses each account's amount on the first and
last day of the period: a manual balance is recorded at each change (ADR 0029), and its first
recorded value stands in for the time before (``manual_balances`` says when one is counted).
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from models.schema import Account, Instrument
from services.accounting import ZERO, latest_close, positions
from services.budget import trend
from services.categories import period_summary
from services.fees import KINDS, paid
from services.groups import net_worth, totals_by_group
from services.income import payments
from services.performance import value_series

MOVERS = 3
TOP_CATEGORIES = 5
MONTHS_FR = ("janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
             "novembre", "décembre")


def month_bounds(month: date) -> tuple[date, date]:
    start = month.replace(day=1)
    following = date(start.year + (start.month == 12), start.month % 12 + 1, 1)
    return start, following - timedelta(days=1)


def previous_month(today: date) -> date:
    return (today.replace(day=1) - timedelta(days=1)).replace(day=1)


def month_label(month: date) -> str:
    return f"{MONTHS_FR[month.month - 1]} {month.year}"


def _net_worth(session: Session, day: date, readable: set[int] | None) -> tuple[Decimal, bool]:
    groups = totals_by_group(session, day, readable)
    return net_worth(groups), any(group.incomplete for group in groups if group.in_net_worth)


def _securities(session: Session, start: date, end: date, readable: set[int] | None) -> dict:
    series = value_series(session, start - timedelta(days=10), end, account_ids=readable)
    before = [point for point in series if point["date"] < start]
    during = [point for point in series if start <= point["date"] <= end]
    opening = Decimal(str(before[-1]["value"])) if before else ZERO
    closing = Decimal(str(during[-1]["value"])) if during else opening
    flows = sum((Decimal(str(point["flow"])) for point in during), ZERO)
    return {"start": opening, "end": closing, "net_invested": flows,
            # What the market did, once money put in or taken out is removed.
            "market_change": closing - opening - flows}


def _movers(session: Session, start: date, end: date, readable: set[int] | None) -> list[dict]:
    held = {p.instrument_id for p in positions(session, end, account_ids=readable) if p.quantity > 0}
    moves = []
    for instrument in session.scalars(select(Instrument).where(Instrument.id.in_(held), Instrument.kind == "share")):
        first, last = latest_close(session, instrument.id, start - timedelta(days=1)), latest_close(session, instrument.id, end)
        if first is None or last is None or not first[0]:
            continue
        moves.append({"instrument_id": instrument.id, "symbol": instrument.symbol, "name": instrument.name,
                      "change_pct": (last[0] / first[0] - 1) * 100})
    moves.sort(key=lambda move: move["change_pct"])
    return moves


def _report(session: Session, start: date, end: date, readable: set[int] | None) -> dict:
    """Net worth, securities, income, spending, fees and movers from ``start`` to ``end`` included."""
    worth_start, incomplete_start = _net_worth(session, start - timedelta(days=1), readable)
    worth_end, incomplete_end = _net_worth(session, end, readable)
    manual = select(Account.id).where(Account.balance_source == "manual",
                                      Account.kind.not_in(("cto", "pea", "employee_savings")))
    if readable is not None:
        manual = manual.where(Account.id.in_(readable))

    dividends = [p for p in payments(session, readable, end) if start <= p["date"] <= end]
    names = {row.id: row.symbol for row in session.scalars(select(Instrument))}
    fee_lines = paid(session, start, end, readable)
    fee_totals = {kind: sum((line[kind] for line in fee_lines.values()), ZERO) for kind in KINDS}

    cash = period_summary(session, start, end + timedelta(days=1), readable)
    spending = [line for line in cash["categories"] if not line["is_transfer"] and line["amount"] < 0]
    saved = cash["income"] + cash["spending"]
    moves = _movers(session, start, end, readable)

    return {
        "start": start, "end": end,
        "net_worth": {"start": worth_start, "end": worth_end, "change": worth_end - worth_start,
                      "incomplete": incomplete_start or incomplete_end,
                      "manual_balances": session.scalar(manual.limit(1)) is not None},
        "securities": _securities(session, start, end, readable),
        "dividends": {"net": sum((p["net"] for p in dividends), ZERO), "count": len(dividends),
                      "lines": [{"date": p["date"], "symbol": names.get(p["instrument_id"]), "net": p["net"]}
                                for p in dividends]},
        "fees": {**fee_totals, "total": sum(fee_totals.values(), ZERO)},
        "cash": {"income": cash["income"], "spending": cash["spending"], "saved": saved,
                 "savings_rate_pct": saved * 100 / cash["income"] if cash["income"] > 0 else None,
                 "top_spending": [{"name": line["name"] or "Sans catégorie", "amount": line["amount"],
                                   "count": line["count"]} for line in spending[:TOP_CATEGORIES]]},
        "movers": {"up": [m for m in reversed(moves) if m["change_pct"] > 0][:MOVERS],
                   "down": [m for m in moves if m["change_pct"] < 0][:MOVERS]},
    }


def monthly_report(session: Session, month: date, readable: set[int] | None = None) -> dict:
    start, end = month_bounds(month)
    return {"month": start.isoformat()[:7], "label": month_label(start), **_report(session, start, end, readable)}


def yearly_report(session: Session, year: int, today: date, readable: set[int] | None = None) -> dict:
    """The same figures over a year (ADR 0030), up to today for the current one, with income and spending per month."""
    start, end = date(year, 1, 1), min(date(year, 12, 31), today)
    return {"year": year, "label": str(year), **_report(session, start, end, readable),
            "months": trend(session, date(year, 12, 1), 12, readable)}


__all__ = ["monthly_report", "month_bounds", "month_label", "previous_month", "yearly_report"]

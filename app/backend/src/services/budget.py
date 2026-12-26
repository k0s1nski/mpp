"""Budget over time (ADR 0030): 12-month trend, monthly limits per category, recurring payments, search.

Labels and counterparties are stored encrypted, so text is matched here after decryption, never in SQL.
"""

from __future__ import annotations

from calendar import monthrange
from collections import defaultdict
from collections.abc import Iterable
from datetime import date, timedelta
from decimal import Decimal
from itertools import pairwise

from sqlalchemy import Select, select
from sqlalchemy.orm import Session

from models.schema import CashMovement, Category, CategoryLimit
from services.categories import fold, match_text, monthly_summary, period_summary

ZERO = Decimal(0)
TREND_MONTHS = 12
RECURRING_WINDOW_DAYS = 400
# Amounts of one subscription stay within a quarter of the smallest (a price rise, an energy bill).
AMOUNT_SPREAD = Decimal("1.25")
# cadence: (shortest gap, longest gap in days, payments needed, months between two payments)
CADENCES = {"monthly": (25, 36, 3, 1), "quarterly": (84, 98, 3, 3), "yearly": (350, 380, 2, 12)}
LATE_DAYS = 10  # past this delay the payment is taken as stopped


def add_months(day: date, months: int) -> date:
    index = day.year * 12 + day.month - 1 + months
    year, month = divmod(index, 12)
    return date(year, month + 1, min(day.day, monthrange(year, month + 1)[1]))


def _scoped(statement: Select, readable: set[int] | None, account_id: int | None = None) -> Select:
    if readable is not None:
        statement = statement.where(CashMovement.account_id.in_(readable))
    if account_id is not None:
        statement = statement.where(CashMovement.account_id == account_id)
    return statement


def trend(db: Session, last_month: date, readable: set[int] | None,
          account_id: int | None = None) -> list[dict]:
    """Income and spending of the twelve months up to ``last_month``; transfers and savings stay apart."""
    first = add_months(last_month.replace(day=1), 1 - TREND_MONTHS)
    end = add_months(last_month.replace(day=1), 1)
    apart = set(db.scalars(select(Category.id).where(Category.is_transfer)))
    income: dict[str, Decimal] = defaultdict(Decimal)
    spending: dict[str, Decimal] = defaultdict(Decimal)
    rows = db.execute(_scoped(select(CashMovement.booking_date, CashMovement.amount, CashMovement.category_id).where(
        CashMovement.booking_date >= first, CashMovement.booking_date < end), readable, account_id))
    for day, amount, category_id in rows:
        if category_id not in apart:
            (income if amount > 0 else spending)[day.isoformat()[:7]] += Decimal(amount)
    keys = [add_months(first, index).isoformat()[:7] for index in range(TREND_MONTHS)]
    return [{"month": key, "income": income[key], "spending": spending[key]} for key in keys]


def limits(db: Session, user_id: int | None) -> dict[int, Decimal]:
    rows = db.scalars(select(CategoryLimit).where(CategoryLimit.user_id == user_id))
    return {row.category_id: Decimal(row.amount) for row in rows}


def overspent(db: Session, user_id: int, month: date, readable: set[int] | None) -> list[dict]:
    """The caller's categories whose spending this month is above the limit they set."""
    chosen = limits(db, user_id)
    if not chosen:
        return []
    return [{"category_id": line["category_id"], "name": line["name"]}
            for line in monthly_summary(db, month, readable)["categories"]
            if line["category_id"] in chosen and -line["amount"] > chosen[line["category_id"]]]


def budget(db: Session, month: date, today: date, readable: set[int] | None, user_id: int | None,
           account_id: int | None = None) -> dict:
    """One month by category, against the month before and the caller's limits.

    The current month is compared with the same days of the month before. Limits cover every
    account, so they are left out when one account is chosen.
    """
    start = month.replace(day=1)
    result = monthly_summary(db, start, readable, account_id)
    previous_start = add_months(start, -1)
    previous_end = start
    if start == today.replace(day=1):
        previous_end = min(start, previous_start + timedelta(days=today.day))
    previous = period_summary(db, previous_start, previous_end, readable, account_id)
    before = {line["category_id"]: line["amount"] for line in previous["categories"]}
    chosen = {} if account_id is not None else limits(db, user_id)
    seen = {line["category_id"] for line in result["categories"]}
    result["categories"] += [{"category_id": row.id, "name": row.name, "is_transfer": row.is_transfer, "amount": ZERO,
                              "count": 0}
                             for row in db.scalars(select(Category).where(Category.id.in_(set(chosen) - seen)))]
    for line in result["categories"]:
        line["previous_amount"] = before.get(line["category_id"], ZERO)
        line["limit"] = chosen.get(line["category_id"])
    result["previous"] = {"start": previous_start, "end": previous_end - timedelta(days=1),
                          "income": previous["income"], "spending": previous["spending"]}
    return result


def search(rows: Iterable[CashMovement], query: str, offset: int, limit: int) -> list[CashMovement]:
    """Movements whose label, counterparty or amount holds every word of ``query`` (accents and case ignored)."""
    words = fold(query).split()
    found: list[CashMovement] = []
    for row in rows:
        amount = f"{abs(Decimal(row.amount)):.2f}"
        text = f"{fold(row.label)} {fold(row.counterparty)} {amount} {amount.replace('.', ',')}"
        if all(word in text for word in words):
            if offset > 0:
                offset -= 1
                continue
            found.append(row)
            if len(found) == limit:
                break
    return found


def _cadence(days: list[date]) -> str | None:
    gaps = [(after - before).days for before, after in pairwise(days)]
    for name, (shortest, longest, needed, _) in CADENCES.items():
        if len(days) >= needed and all(shortest <= gap <= longest for gap in gaps):
            return name
    return None


def _by_amount(rows: list[CashMovement]) -> list[list[CashMovement]]:
    """Split one merchant's payments into runs of close amounts: two subscriptions stay two."""
    runs: list[list[CashMovement]] = []
    for row in sorted(rows, key=lambda item: abs(item.amount)):
        if runs and abs(row.amount) <= abs(runs[-1][0].amount) * AMOUNT_SPREAD:
            runs[-1].append(row)
        else:
            runs.append([row])
    return runs


def recurring(db: Session, today: date, readable: set[int] | None) -> list[dict]:
    """Payments to the same party, of close amounts, at a regular pace, and still running."""
    apart = set(db.scalars(select(Category.id).where(Category.is_transfer)))
    groups: dict[tuple[int, str], list[CashMovement]] = defaultdict(list)
    for row in db.scalars(_scoped(select(CashMovement).where(
            CashMovement.amount < 0, CashMovement.booking_date <= today,
            CashMovement.booking_date > today - timedelta(days=RECURRING_WINDOW_DAYS)), readable)):
        text = match_text(row.label, row.counterparty)
        if text and row.category_id not in apart:
            groups[row.account_id, text].append(row)
    found = []
    for rows in groups.values():
        for run in _by_amount(rows):
            run.sort(key=lambda row: (row.booking_date, row.id))
            cadence = _cadence([row.booking_date for row in run])
            if cadence is None:
                continue
            last = run[-1]
            _, longest, _, months = CADENCES[cadence]
            if (today - last.booking_date).days > longest + LATE_DAYS:
                continue
            amount = abs(Decimal(last.amount))
            before = abs(Decimal(run[-2].amount))
            found.append({"name": last.counterparty or last.label, "account_id": last.account_id,
                          "category_id": last.category_id, "cadence": cadence, "amount": amount,
                          "previous_amount": before if before != amount else None, "last_date": last.booking_date,
                          "next_date": add_months(last.booking_date, months), "yearly": amount * 12 / months})
    found.sort(key=lambda item: -item["yearly"])
    return found


__all__ = ["add_months", "budget", "limits", "overspent", "recurring", "search", "trend"]

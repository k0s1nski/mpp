"""Day-by-day amount of each account and of the net worth (ADR 0029).

Three sources, by kind of account:

* securities: the transactions replayed over the stored closes and fund values;
* linked bank accounts: the balances the bank reported, carried forward; before the first
  one, that balance minus the movements booked since (``estimated``);
* balances typed by hand: the values recorded at each change (nothing older exists).

The last point always equals ``services.groups.account_balances`` for the same day.
"""

from __future__ import annotations

from bisect import bisect_right
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from models.schema import Account, AssetGroup, BalanceSnapshot, CashMovement, Instrument, Transaction
from services.accounting import ZERO, Book, cash_effect
from services.banking.sync import FIRST_SYNC_DAYS
from services.groups import MANUAL_SNAPSHOT, SECURITIES_KINDS
from services.ledger import ordered
from services.performance import Prices

DAILY_POINTS = 400  # longer spans are read once a week


@dataclass
class AccountSeries:
    """``amounts`` holds one value per requested day; None: not known on that day."""

    amounts: list[Decimal | None]
    estimated: list[bool]
    # First day the owner should see on the account's own chart (None: nothing to show).
    shown_from: date | None = None


@dataclass
class History:
    days: list[date]
    accounts: dict[int, AccountSeries] = field(default_factory=dict)
    net_worth: list[tuple[date, Decimal, bool]] = field(default_factory=list)
    incomplete: bool = False


def _days(start: date, end: date) -> list[date]:
    span = (end - start).days
    step = 1 if span < DAILY_POINTS else 7
    return [end - timedelta(days=offset) for offset in range(span - span % step, -1, -step)]


def _securities(transactions: list[Transaction], instruments: dict[int, Instrument],
                prices: Prices, days: list[date]) -> AccountSeries:
    books: dict[int, Book] = defaultdict(Book)
    final: dict[int, Book] = defaultdict(Book)
    for tx in transactions:
        if tx.instrument_id is not None:
            final[tx.instrument_id].apply(tx)
    # Held today without any price: the account's amount is unknown, as in ``account_balances``.
    unpriced = {key for key, book in final.items()
                if book.quantity > 0 and prices.price(instruments[key], days[-1]) is None}
    # Cash counts only once a deposit was recorded, like ``accounting._cash``.
    cash, has_cash, cursor = ZERO, False, 0
    amounts: list[Decimal | None] = []
    estimated = []
    for day in days:
        at_cost = False
        while cursor < len(transactions) and transactions[cursor].date <= day:
            tx = transactions[cursor]
            cursor += 1
            cash += cash_effect(tx)
            has_cash = has_cash or tx.kind == "deposit"
            if tx.instrument_id is not None:
                books[tx.instrument_id].apply(tx)
        total: Decimal | None = cash if has_cash else ZERO
        for instrument_id, book in books.items():
            if book.quantity <= 0:
                continue
            price = prices.price(instruments[instrument_id], day)
            if price is None and instrument_id in unpriced:
                total = None
                break
            # Bought before its first known price: counted at cost until then.
            at_cost = at_cost or price is None
            total += book.invested if price is None else book.quantity * price
        amounts.append(total)
        estimated.append(at_cost)
    return AccountSeries(amounts, estimated, transactions[0].date if transactions else None)


def _reported(snapshots: list[BalanceSnapshot], movements: list[CashMovement], days: list[date]) -> AccountSeries:
    if not snapshots:
        return AccountSeries([None] * len(days), [False] * len(days))
    dates = [snapshot.date for snapshot in snapshots]
    first = snapshots[0]
    # The first sync asked the bank for this many days of movements: before that, nothing is known.
    known_from = first.date - timedelta(days=FIRST_SYNC_DAYS)
    earlier = [row for row in movements if row.booking_date <= first.date and row.currency == first.currency]
    amounts: list[Decimal | None] = []
    for day in days:
        index = bisect_right(dates, day) - 1
        if index >= 0:
            amounts.append(Decimal(snapshots[index].amount))
        elif day >= known_from:
            amounts.append(Decimal(first.amount) - sum((Decimal(row.amount) for row in earlier
                                                        if row.booking_date > day), ZERO))
        else:
            amounts.append(None)
    return AccountSeries(amounts, [day < first.date for day in days], known_from)


def _manual(account: Account, snapshots: list[BalanceSnapshot], days: list[date], today: date) -> AccountSeries:
    if account.manual_balance is None:
        return AccountSeries([None] * len(days), [False] * len(days))
    current = Decimal(account.manual_balance)
    if not snapshots:
        return AccountSeries([current] * len(days), [day < today for day in days], today)
    dates = [snapshot.date for snapshot in snapshots]
    amounts = []
    for day in days:
        # Before the first recorded value, that value stands in for the unknown past.
        index = max(bisect_right(dates, day) - 1, 0)
        amounts.append(current if day >= today else Decimal(snapshots[index].amount))
    return AccountSeries(amounts, [day < dates[0] for day in days], dates[0])


def balance_history(session: Session, end: date, span_days: int | None = None,
                    account_ids: set[int] | None = None, today: date | None = None) -> History:
    """``span_days`` limits the period; None goes back to the first thing known."""
    today = today or date.today()

    def scoped(statement, column):
        return statement if account_ids is None else statement.where(column.in_(account_ids))

    accounts = [account for account in session.scalars(scoped(select(Account).order_by(Account.id), Account.id))
                if not (account.closed_on and account.closed_on <= end)]
    transactions: dict[int, list[Transaction]] = defaultdict(list)
    for tx in ordered(session.scalars(scoped(select(Transaction).where(Transaction.date <= end),
                                             Transaction.account_id))):
        transactions[tx.account_id].append(tx)
    reported: dict[int, list[BalanceSnapshot]] = defaultdict(list)
    typed: dict[int, list[BalanceSnapshot]] = defaultdict(list)
    for snapshot in session.scalars(scoped(select(BalanceSnapshot).where(BalanceSnapshot.date <= end)
                                           .order_by(BalanceSnapshot.date, BalanceSnapshot.id),
                                           BalanceSnapshot.account_id)):
        (typed if snapshot.source == MANUAL_SNAPSHOT else reported)[snapshot.account_id].append(snapshot)

    if span_days is not None:
        start = end - timedelta(days=span_days)
    else:
        known = [rows[0].date for rows in transactions.values()]
        known += [rows[0].date - timedelta(days=FIRST_SYNC_DAYS) for rows in reported.values()]
        known += [rows[0].date for rows in typed.values()]
        start = min(known, default=end)
    history = History(_days(start, end))
    days = history.days

    movements: dict[int, list[CashMovement]] = defaultdict(list)
    for row in session.scalars(scoped(select(CashMovement).where(CashMovement.booking_date >= start,
                                                                 CashMovement.booking_date <= end),
                                      CashMovement.account_id)):
        movements[row.account_id].append(row)
    instruments = {instrument.id: instrument for instrument in session.scalars(select(Instrument))}
    prices = Prices(session, end)
    for account in accounts:
        if account.kind in SECURITIES_KINDS:
            series = _securities(transactions[account.id], instruments, prices, days)
        elif account.balance_source == "reported":
            series = _reported(reported[account.id], movements[account.id], days)
        else:
            series = _manual(account, typed[account.id], days, today)
        history.accounts[account.id] = series

    for account in accounts:  # a pocket kept by hand is carved out of its parent (services.groups)
        parent = history.accounts.get(account.parent_account_id) if account.parent_account_id else None
        if account.kind != "pocket" or account.balance_source != "manual" or parent is None:
            continue
        pocket = history.accounts[account.id]
        for index, amount in enumerate(pocket.amounts):
            if amount is not None and parent.amounts[index] is not None:
                parent.amounts[index] -= amount
                parent.estimated[index] = parent.estimated[index] or pocket.estimated[index]
    _add_net_worth(session, history, accounts)
    return history


def _add_net_worth(session: Session, history: History, accounts: list[Account]) -> None:
    """Sum of the accounts counted in net worth, from the first day all of them are known.

    Starting earlier would show a jump on the day a bank was linked, not a real gain.
    """
    counted_groups = set(session.scalars(select(AssetGroup.id).where(AssetGroup.in_net_worth.is_(True))))
    counted = [history.accounts[account.id] for account in accounts if account.asset_group_id in counted_groups]
    known = [series for series in counted if series.amounts[-1] is not None]
    history.incomplete = len(known) < len(counted)
    if not known:
        return
    first = 0
    for index in range(len(history.days)):
        if any(series.amounts[index] is None for series in known):
            first = index + 1
    for index in range(first, len(history.days)):
        history.net_worth.append((history.days[index], sum((series.amounts[index] for series in known), ZERO),
                                  any(series.estimated[index] for series in known)))

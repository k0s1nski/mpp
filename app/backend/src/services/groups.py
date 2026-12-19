"""Owner-defined groupings of accounts and their totals (ADR 0020, database.md ``asset_group``).

Every account belongs to one group. A pocket (``kind = pocket``) is carved out of
its parent account: its manual balance is counted in its own group and taken off
the parent's, so nothing is counted twice. Net worth sums the groups with
``in_net_worth``.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from sqlalchemy import insert, select
from sqlalchemy.orm import Session

from models.schema import Account, AssetGroup, BalanceSnapshot
from services.accounting import ZERO, account_summary

SECURITIES_KINDS = ("cto", "pea", "employee_savings")
# seed_key, name, role, position (same rows as revision 20261219_0006).
SEEDS = (
    ("cash", "Liquidités", "cash", 1),
    ("savings", "Épargne", "savings", 2),
    ("stocks", "Bourse", "investment", 3),
    ("employee_savings", "Épargne salariale", "investment", 4),
    ("retirement", "Retraite", "retirement", 5),
)
_DEFAULT_SEED = {"current": "cash", "savings": "savings", "cto": "stocks", "pea": "stocks",
                 "employee_savings": "employee_savings"}
_SEED_ROLE = {key: role for key, _, role, _ in SEEDS}


@dataclass
class GroupTotal:
    group_id: int
    name: str
    role: str
    in_net_worth: bool
    amount: Decimal = ZERO
    accounts: list[int] = field(default_factory=list)
    incomplete: bool = False


def seed_groups(connection) -> None:
    connection.execute(insert(AssetGroup), [
        {"seed_key": key, "name": name, "role": role, "in_net_worth": True, "position": position}
        for key, name, role, position in SEEDS
    ])


def default_group_id(session: Session, kind: str, plan: str | None = None,
                     parent: Account | None = None) -> int | None:
    """The seeded group for ``kind`` even after a rename; else the first group of its role, else the first."""
    if kind == "pocket" and parent is not None:
        return parent.asset_group_id
    key = "retirement" if kind == "employee_savings" and plan == "pereco" else _DEFAULT_SEED.get(kind, "cash")
    for condition in (AssetGroup.seed_key == key, AssetGroup.role == _SEED_ROLE[key], AssetGroup.id.is_not(None)):
        found = session.scalar(select(AssetGroup.id).where(condition).order_by(AssetGroup.position, AssetGroup.id))
        if found is not None:
            return found
    return None


def account_balances(session: Session, as_of: date, account_ids: set[int] | None = None) -> dict[int, Decimal | None]:
    """Each account's own amount: securities value plus known cash, or its manual balance; None when unknown.

    A parent's amount already has its pockets taken off.
    """
    summaries = {row["id"]: row for row in account_summary(session, as_of, account_ids=account_ids)}
    statement = select(Account)
    if account_ids is not None:
        statement = statement.where(Account.id.in_(account_ids))
    accounts = list(session.scalars(statement))
    balances: dict[int, Decimal | None] = {}
    for account in accounts:
        if account.closed_on and account.closed_on <= as_of:
            continue
        if account.kind in SECURITIES_KINDS:
            summary = summaries[account.id]
            balances[account.id] = None if summary["incomplete"] else summary["value"] + (summary["cash"] or ZERO)
        elif account.balance_source == "reported":
            # Linked through Enable Banking: the latest balance the bank reported up to that day.
            reported = session.scalar(select(BalanceSnapshot.amount).where(
                BalanceSnapshot.account_id == account.id, BalanceSnapshot.date <= as_of)
                .order_by(BalanceSnapshot.date.desc(), BalanceSnapshot.id.desc()).limit(1))
            balances[account.id] = None if reported is None else Decimal(reported)
        else:
            balances[account.id] = None if account.manual_balance is None else Decimal(account.manual_balance)
    for account in accounts:
        # Only a pocket the owner keeps by hand is carved out of its parent; a pocket the bank reports
        # is already outside the parent's balance.
        if (account.kind == "pocket" and account.balance_source == "manual"
                and account.parent_account_id in balances and account.id in balances):
            parent_balance, pocket_balance = balances[account.parent_account_id], balances[account.id]
            if parent_balance is not None and pocket_balance is not None:
                balances[account.parent_account_id] = parent_balance - pocket_balance
    return balances


def totals_by_group(session: Session, as_of: date, account_ids: set[int] | None = None) -> list[GroupTotal]:
    groups = list(session.scalars(select(AssetGroup).order_by(AssetGroup.position, AssetGroup.id)))
    totals = {group.id: GroupTotal(group.id, group.name, group.role, group.in_net_worth) for group in groups}
    balances = account_balances(session, as_of, account_ids)
    members: dict[int, list[int]] = defaultdict(list)
    for account_id, group_id in session.execute(select(Account.id, Account.asset_group_id).order_by(Account.id)):
        if account_id in balances and group_id in totals:
            members[group_id].append(account_id)
    for group_id, account_list in members.items():
        total = totals[group_id]
        total.accounts = account_list
        for account_id in account_list:
            if balances[account_id] is None:
                total.incomplete = True
            else:
                total.amount += balances[account_id]
    return list(totals.values())


def net_worth(totals: list[GroupTotal]) -> Decimal:
    return sum((total.amount for total in totals if total.in_net_worth), ZERO)

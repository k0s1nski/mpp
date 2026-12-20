"""Target allocation by grouping and how to get back to it (ADR 0027). Pure computation.

Only groupings counted in net worth take part. Each may carry ``target_pct`` (0 to 100,
summing to 100 at most). For a new contribution, the money goes to the groupings furthest
under their target, in proportion to how much each is missing, so nothing has to be sold;
the full rebalance (buy and sell) is given beside it.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from models.schema import AssetGroup
from services.accounting import ZERO
from services.groups import totals_by_group

HUNDRED = Decimal(100)


def allocation(session: Session, as_of: date, readable: set[int] | None = None,
               contribution: Decimal = ZERO) -> dict:
    targets = {row.id: row.target_pct for row in session.scalars(select(AssetGroup))}
    groups = [total for total in totals_by_group(session, as_of, readable) if total.in_net_worth and
              (total.accounts or targets.get(total.group_id) is not None)]
    total = sum((group.amount for group in groups), ZERO)
    after = total + contribution
    lines = []
    for group in groups:
        target = targets.get(group.group_id)
        target = None if target is None else Decimal(target)
        line = {"group_id": group.group_id, "name": group.name, "amount": group.amount,
                "current_pct": group.amount * HUNDRED / total if total else None,
                "target_pct": target, "gap_pct": None, "rebalance": None, "missing": ZERO,
                "contribution": ZERO, "incomplete": group.incomplete}
        if target is not None:
            goal = after * target / HUNDRED
            line["rebalance"] = goal - group.amount  # buy (+) or sell (-), contribution included
            line["missing"] = max(goal - group.amount, ZERO)
            if line["current_pct"] is not None:
                line["gap_pct"] = line["current_pct"] - target
        lines.append(line)
    missing = sum((line["missing"] for line in lines), ZERO)
    if contribution > 0 and missing > 0:
        share = min(contribution / missing, Decimal(1))
        for line in lines:
            line["contribution"] = line["missing"] * share
    for line in lines:
        del line["missing"]
    target_sum = sum((line["target_pct"] for line in lines if line["target_pct"] is not None), ZERO)
    return {
        "as_of": as_of, "total": total, "contribution": contribution,
        "target_sum_pct": target_sum,
        # What the contribution leaves once every target is reached (targets under 100 %).
        "unallocated": contribution - sum((line["contribution"] for line in lines), ZERO),
        "incomplete": any(line["incomplete"] for line in lines),
        "groups": lines,
    }


__all__ = ["allocation"]

"""Shapes shared by the import parsers. Nothing here touches the database."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Literal


class ImportFormatError(ValueError):
    """The whole file is refused (wrong format); ``code`` is shown to the owner, never file content."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


class RowError(ValueError):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class ImportWarning:
    """A row to look at: its line in the file and a code, no personal value (``import_issue``)."""

    row_number: int
    code: str
    severity: Literal["info", "warning", "error"] = "warning"


@dataclass
class ParsedRow:
    """One row ready to save into ``transaction`` or ``cash_movement``."""

    row_number: int
    target: Literal["transaction", "cash_movement"]
    account_type: Literal["cto", "pea", "cash", "employee_savings"]
    external_id: str
    kind: str
    date: date
    isin: str | None = None
    name: str | None = None
    quantity: Decimal | None = None
    unit_price: Decimal | None = None
    amount: Decimal | None = None
    fees: Decimal = Decimal(0)
    tax: Decimal = Decimal(0)
    currency: str = "EUR"
    original_amount: Decimal | None = None
    original_currency: str | None = None
    label: str | None = None
    counterparty: str | None = None
    reference: str | None = None
    mcc: str | None = None
    origin: str | None = None
    plan: Literal["pee", "peg", "pereco"] | None = None
    unlock_date: date | None = None


@dataclass
class ImportPreview:
    rows: list[ParsedRow] = field(default_factory=list)
    warnings: list[ImportWarning] = field(default_factory=list)
    rows_total: int = 0
    period_start: date | None = None
    period_end: date | None = None


def decimal_or_none(text: str | None) -> Decimal | None:
    text = (text or "").strip()
    if not text:
        return None
    try:
        value = Decimal(text)
    except InvalidOperation:
        raise RowError("invalid_number") from None
    if not value.is_finite():
        raise RowError("invalid_number")
    return value


def date_of(text: str | None) -> date:
    try:
        return date.fromisoformat((text or "").strip()[:10])
    except ValueError:
        raise RowError("invalid_date") from None

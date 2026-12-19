"""Trade Republic "Export des transactions" CSV (app → Relevés), format of April 2026 (ADR 0020).

- ``TRADING`` ``BUY``/``SELL`` → transaction buy/sell; ``fee`` and ``tax`` (French TTF) are kept
  apart and both join the cost basis. Quantities and prices are stored positive.
- ``DIVIDEND`` → dividend with the gross ``amount`` and the withholding from ``tax``.
- ``DELIVERY`` rows with opposite quantities on the same date, account and ISIN cancel out and
  are skipped; an unpaired delivery is a warning for the owner.
- ``account_type`` ``DEFAULT`` → CTO, ``PEA`` → PEA; other ``CASH`` rows → ``cash_movement`` of the
  Trade Republic cash account.
- An unknown type is a warning, never a guess.
"""

from __future__ import annotations

import csv
import io
from collections import defaultdict
from decimal import Decimal

from services.imports.base import (
    ImportFormatError,
    ImportPreview,
    ImportWarning,
    ParsedRow,
    RowError,
    date_of,
    decimal_or_none,
)

REQUIRED_COLUMNS = {
    "date", "account_type", "category", "type", "name", "symbol", "shares", "price", "amount",
    "fee", "tax", "currency", "description", "transaction_id",
}
ACCOUNT_TYPES = {"DEFAULT": "cto", "PEA": "pea"}
TRADE_KINDS = {"BUY": "buy", "SELL": "sell"}
DIVIDEND_TYPES = {"DIVIDEND", "CASH_DIVIDEND"}
CASH_KINDS = {
    "INTEREST_PAYMENT": "interest",
    "CARD_TRANSACTION": "card",
    "CARD_TRANSACTION_INTERNATIONAL": "card",
    "CARD_REFUND": "card",
    "CARD_ORDERING_FEE": "fee",
    "CUSTOMER_INBOUND": "transfer",
    "CUSTOMER_OUTBOUND": "transfer",
    "TRANSFER_INBOUND": "transfer",
    "TRANSFER_OUTBOUND": "transfer",
    "SEPA_INBOUND": "transfer",
    "SEPA_OUTBOUND": "transfer",
    "DIRECT_DEBIT": "direct_debit",
    "TOP_UP": "top_up",
    "FEE": "fee",
}
_MAX_BYTES = 20 * 1024 * 1024


def _text(row: dict, key: str) -> str | None:
    value = (row.get(key) or "").strip()
    return value or None


def _positive(value: Decimal | None) -> Decimal | None:
    return None if value is None else abs(value)


def parse_trade_republic(data: bytes) -> ImportPreview:
    if len(data) > _MAX_BYTES:
        raise ImportFormatError("file_too_large")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ImportFormatError("not_utf8") from None
    reader = csv.DictReader(io.StringIO(text, newline=""))
    if not REQUIRED_COLUMNS <= set(reader.fieldnames or ()):
        raise ImportFormatError("unknown_header")

    preview = ImportPreview()
    deliveries: dict[tuple, list[tuple[int, dict]]] = defaultdict(list)
    dates = []
    for row_number, row in enumerate(reader, start=2):
        preview.rows_total += 1
        try:
            day = date_of(row.get("date"))
            dates.append(day)
            category, kind = (_text(row, "category") or "").upper(), (_text(row, "type") or "").upper()
            if category == "DELIVERY":
                deliveries[(row.get("account_type"), _text(row, "symbol"), day)].append((row_number, row))
                continue
            parsed = _parse_row(row_number, row, day, category, kind)
        except RowError as error:
            preview.warnings.append(ImportWarning(row_number, error.code, "error"))
            continue
        if parsed is None:
            preview.warnings.append(ImportWarning(row_number, "unknown_type"))
        else:
            preview.rows.append(parsed)

    for rows in deliveries.values():
        try:
            total = sum((decimal_or_none(row.get("shares")) or Decimal(0) for _, row in rows), Decimal(0))
        except RowError:
            total = None
        if total != 0:
            preview.warnings.extend(ImportWarning(row_number, "unpaired_delivery") for row_number, _ in rows)
    preview.warnings.sort(key=lambda warning: warning.row_number)
    if dates:
        preview.period_start, preview.period_end = min(dates), max(dates)
    return preview


def _parse_row(row_number: int, row: dict, day, category: str, kind: str) -> ParsedRow | None:
    external_id = _text(row, "transaction_id")
    if external_id is None:
        raise RowError("missing_transaction_id")
    account = (_text(row, "account_type") or "DEFAULT").upper()
    if account not in ACCOUNT_TYPES:
        raise RowError("unknown_account_type")
    common = {"row_number": row_number, "external_id": external_id, "date": day,
              "currency": _text(row, "currency") or "EUR", "fees": _positive(decimal_or_none(row.get("fee"))) or Decimal(0),
              "tax": _positive(decimal_or_none(row.get("tax"))) or Decimal(0)}
    if category == "TRADING" and kind in TRADE_KINDS:
        quantity, price = _positive(decimal_or_none(row.get("shares"))), _positive(decimal_or_none(row.get("price")))
        if not quantity or price is None or _text(row, "symbol") is None:
            raise RowError("incomplete_trade")
        return ParsedRow(target="transaction", account_type=ACCOUNT_TYPES[account], kind=TRADE_KINDS[kind],
                         isin=_text(row, "symbol"), name=_text(row, "name"), quantity=quantity, unit_price=price,
                         **common)
    if kind in DIVIDEND_TYPES:
        amount = _positive(decimal_or_none(row.get("amount")))
        if amount is None or _text(row, "symbol") is None:
            raise RowError("incomplete_dividend")
        return ParsedRow(target="transaction", account_type=ACCOUNT_TYPES[account], kind="dividend",
                         isin=_text(row, "symbol"), name=_text(row, "name"), amount=amount, **common)
    if category == "CASH" and kind in CASH_KINDS:
        amount = decimal_or_none(row.get("amount"))
        if amount is None:
            raise RowError("incomplete_cash")
        return ParsedRow(target="cash_movement", account_type="cash", kind=CASH_KINDS[kind], amount=amount,
                         original_amount=decimal_or_none(row.get("original_amount")),
                         original_currency=_text(row, "original_currency"), label=_text(row, "description"),
                         counterparty=_text(row, "counterparty_name"), reference=_text(row, "payment_reference"),
                         mcc=_text(row, "mcc_code"), **common)
    return None

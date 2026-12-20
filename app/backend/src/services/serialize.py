"""JSON-safe views of computed values (decimals as exact strings)."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

from services.accounting import Position

CENT = Decimal("0.01")
QUANTITY = Decimal("0.000001")


def money(value: Decimal | None) -> str | None:
    return None if value is None else str(Decimal(value).quantize(CENT, rounding=ROUND_HALF_UP))


def quantity(value: Decimal | None) -> str | None:
    return None if value is None else str(Decimal(value).quantize(QUANTITY, rounding=ROUND_HALF_UP))


def serialize_position(position: Position) -> dict:
    return {
        "account_id": position.account_id, "instrument_id": position.instrument_id, "symbol": position.symbol,
        "name": position.name, "kind": position.kind, "group": position.group,
        "quantity": quantity(position.quantity), "locked_quantity": quantity(position.locked_quantity),
        "next_unlock": position.next_unlock.isoformat() if position.next_unlock else None,
        "pmp": money(position.pmp), "invested": money(position.invested), "price": money(position.price),
        "price_date": position.price_date.isoformat() if position.price_date else None,
        "value": money(position.value), "value_is_estimate": position.value_is_estimate,
        "unrealised": money(position.unrealised), "realised": money(position.realised),
        "dividends": money(position.dividends), "fees": money(position.fees),
        "tax_if_sold": money(position.tax_if_sold), "net_if_sold": money(position.net_if_sold),
        "tax_note": position.tax_note, "missing": position.missing,
    }


def serialize_totals(totals: dict) -> dict:
    return {key: money(value) if isinstance(value, Decimal) else value for key, value in totals.items()}


def jsonable(value):
    """Decimals as 2-decimal strings, dates as ISO strings, recursively (service results for the API)."""
    from datetime import date

    if isinstance(value, Decimal):
        return money(value)
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, dict):
        return {key: jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [jsonable(item) for item in value]
    return value

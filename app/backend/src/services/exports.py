"""CSV files a French spreadsheet opens directly: semicolons, decimal commas, UTF-8 with a mark (ADR 0030)."""

from __future__ import annotations

import csv
import io
from collections.abc import Iterable
from datetime import date
from decimal import Decimal

from fastapi import Response

# A cell starting like this is run as a formula by spreadsheets; bank labels are third-party text.
_FORMULA_STARTS = ("=", "+", "-", "@", "\t", "\r")


def _cell(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, Decimal):
        text = format(value, "f")
        whole, _, decimals = text.partition(".")
        # Cents stay; longer decimals (quantities) lose their trailing zeros.
        kept = decimals if len(decimals) <= 2 else decimals.rstrip("0")
        return f"{whole},{kept}" if kept else whole
    if isinstance(value, date):
        return value.strftime("%d/%m/%Y")
    text = str(value)
    return f"'{text}" if text.startswith(_FORMULA_STARTS) else text


def csv_response(file_name: str, header: list[str], rows: Iterable[Iterable[object]]) -> Response:
    buffer = io.StringIO()
    writer = csv.writer(buffer, delimiter=";", lineterminator="\r\n")
    writer.writerow(header)
    writer.writerows([_cell(value) for value in row] for row in rows)
    return Response(content=buffer.getvalue().encode("utf-8-sig"), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{file_name}"', "Cache-Control": "no-store"})


__all__ = ["csv_response"]

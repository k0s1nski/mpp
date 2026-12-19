"""Amundi employee savings exports (ADR 0020).

Two workbooks (xlsb as downloaded, or xlsx):

* the operations journal ("OpeJournal"): about six years of history;
* "Mes avoirs par échéance": the units held today, with no history.

The journal rarely starts at the first purchase, so ``reconcile`` proposes
opening positions for the units the snapshot holds beyond the history.
Columns are found by their title, on whichever row and sheet holds them.
"""

from __future__ import annotations

import hashlib
import io
import unicodedata
import zipfile
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any, Iterable

from services.imports.base import ImportFormatError, ImportPreview, ImportWarning, ParsedRow, RowError

EXCEL_EPOCH = date(1899, 12, 30)
# Amundi writes retirement money (PERECO) with a far-future availability date.
RETIREMENT_SENTINEL = date(2099, 1, 1)
HEADER_SCAN_ROWS = 30


@dataclass(frozen=True, order=True)
class PositionLine:
    plan: str
    name: str
    unlock_date: date | None
    units: Decimal
    nav: Decimal | None
    as_of: date


def _fold(text: Any) -> str:
    """Lower case, no accents, single spaces: how titles and labels are compared."""
    if text is None:
        return ""
    normal = unicodedata.normalize("NFKD", str(text))
    return " ".join("".join(c for c in normal if not unicodedata.combining(c)).lower().split())


def excel_date(value: Any) -> date | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        result = value.date()
    elif isinstance(value, date):
        result = value
    elif isinstance(value, (int, float, Decimal)) and not isinstance(value, bool):
        result = EXCEL_EPOCH + timedelta(days=int(value))
    else:
        text = str(value).strip()
        if _fold(text) in {"retraite", "depart a la retraite"}:
            return None
        try:
            if "/" in text:
                day, month, year = (int(part) for part in text.split("/"))
                result = date(year, month, day)
            else:
                result = date.fromisoformat(text[:10])
        except ValueError:
            raise RowError("invalid_date") from None
    return None if result >= RETIREMENT_SENTINEL else result


def _decimal(value: Any) -> Decimal | None:
    if value is None or value == "":
        return None
    if isinstance(value, float):
        value = repr(value)
    text = str(value).replace("\u00a0", "").replace(" ", "").replace("€", "")
    if "," in text:
        text = text.replace(".", "").replace(",", ".")
    try:
        result = Decimal(text)
    except InvalidOperation:
        raise RowError("invalid_number") from None
    if not result.is_finite():
        raise RowError("invalid_number")
    return result


def plan_of(value: Any) -> str | None:
    text = _fold(value)
    if not text:
        return None
    if "pereco" in text or "perco" in text or "retraite" in text:
        return "pereco"
    if "peg" in text.split() or "groupe" in text:
        return "peg"
    if "pee" in text.split() or "entreprise" in text:
        return "pee"
    return None


# --- workbook reading -------------------------------------------------------

def _sheets(data: bytes) -> Iterable[list[list[Any]]]:
    if not zipfile.is_zipfile(io.BytesIO(data)):
        raise ImportFormatError("not_a_workbook")
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        names = set(archive.namelist())
    try:
        if "xl/workbook.bin" in names:
            from pyxlsb import open_workbook

            with open_workbook(io.BytesIO(data)) as book:
                for name in book.sheets:
                    with book.get_sheet(name) as sheet:
                        yield [[cell.v for cell in row] for row in sheet.rows()]
            return
        if "xl/workbook.xml" in names:
            from openpyxl import load_workbook

            book = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
            try:
                for sheet in book.worksheets:
                    yield [list(row) for row in sheet.iter_rows(values_only=True)]
            finally:
                book.close()
            return
    except ImportFormatError:
        raise
    except Exception:
        raise ImportFormatError("not_a_workbook") from None
    raise ImportFormatError("not_a_workbook")


def _find_table(data: bytes, columns: dict[str, tuple[str, ...]]):
    """Return (rows, header_index, column positions) for the first sheet whose header has every column.

    ``columns`` maps a field to title prefixes, compared after folding.
    """
    for rows in _sheets(data):
        for index, row in enumerate(rows[:HEADER_SCAN_ROWS]):
            titles = [_fold(cell) for cell in row]
            found: dict[str, int] = {}
            for field, prefixes in columns.items():
                for position, title in enumerate(titles):
                    if title and any(title.startswith(prefix) for prefix in prefixes) and position not in found.values():
                        found[field] = position
                        break
            if len(found) == len(columns):
                return rows, index, found
    raise ImportFormatError("unknown_header")


def _cell(row: list[Any], position: int) -> Any:
    value = row[position] if position < len(row) else None
    return value.strip() if isinstance(value, str) else value


def _blank(row: list[Any]) -> bool:
    return all(cell is None or (isinstance(cell, str) and not cell.strip()) for cell in row)


# --- operations journal -----------------------------------------------------

OPERATION_COLUMNS = {
    "date": ("date de comptabilisation",),
    "label": ("libelle du mouvement",),
    "plan": ("dispositif",),
    "fund": ("support de placement",),
    "price": ("prix unitaire", "valeur liquidative"),
    "quantity": ("quantite",),
    "amount": ("montant net",),
    "unlock": ("date de disponibilite",),
}


def _kind_and_origin(label: str, quantity: Decimal | None) -> tuple[str, str | None] | None:
    text = _fold(label)
    if quantity is None or quantity == 0:
        return None
    if text.startswith("arb") or "arbitrage" in text:
        return ("transfer_out", None) if quantity < 0 else ("transfer_in", None)
    if "rembours" in text or "rachat" in text:
        return ("sell", None) if quantity < 0 else None
    if quantity < 0:
        return None
    if "abondement" in text:
        return "buy", "employer_match"
    if "interessement" in text:
        return "buy", "profit_sharing"
    if "participation" in text:
        return "buy", "participation"
    if text.startswith(("ost", "capit")) or "reinvest" in text or "dividende" in text:
        return "buy", "reinvested_dividend"
    if text.startswith(("sous", "vvp")) or "volontaire" in text or "versement" in text:
        return "buy", "voluntary"
    return None


def _row_key(*parts: Any) -> str:
    text = "\x1f".join("" if part is None else str(part) for part in parts)
    return hashlib.sha256(text.encode()).hexdigest()[:32]


def parse_amundi_operations(data: bytes) -> ImportPreview:
    rows, header, col = _find_table(data, OPERATION_COLUMNS)
    preview = ImportPreview()
    seen: dict[str, int] = defaultdict(int)
    for index in range(header + 1, len(rows)):
        row = rows[index]
        if _blank(row):
            continue
        row_number = index + 1
        preview.rows_total += 1
        try:
            when = excel_date(_cell(row, col["date"]))
            quantity = _decimal(_cell(row, col["quantity"]))
            price = _decimal(_cell(row, col["price"]))
            amount = _decimal(_cell(row, col["amount"]))
            unlock = excel_date(_cell(row, col["unlock"]))
        except RowError as error:
            preview.warnings.append(ImportWarning(row_number, error.code, "error"))
            continue
        label = str(_cell(row, col["label"]) or "")
        plan = plan_of(_cell(row, col["plan"]))
        name = str(_cell(row, col["fund"]) or "").strip()
        mapped = _kind_and_origin(label, quantity)
        if when is None:
            preview.warnings.append(ImportWarning(row_number, "invalid_date", "error"))
            continue
        if mapped is None or not name:
            preview.warnings.append(ImportWarning(row_number, "unknown_type"))
            continue
        if plan is None:
            preview.warnings.append(ImportWarning(row_number, "unknown_plan", "error"))
            continue
        kind, origin = mapped
        base = _row_key(when, label, plan, name, price, quantity, amount, unlock)
        seen[base] += 1  # identical rows in one file stay distinct, in file order
        preview.rows.append(ParsedRow(
            row_number=row_number,
            target="transaction",
            account_type="employee_savings",
            external_id=f"{base}-{seen[base]}",
            kind=kind,
            date=when,
            name=name,
            quantity=abs(quantity),
            unit_price=price,
            amount=abs(amount) if amount is not None else None,
            label=label,
            origin=origin,
            plan=plan,
            unlock_date=unlock,
        ))
    dates = [row.date for row in preview.rows]
    if dates:
        preview.period_start, preview.period_end = min(dates), max(dates)
    return preview


# --- positions snapshot ("Mes avoirs par échéance") -------------------------

POSITION_COLUMNS = {
    "plan": ("libelle dispositif", "dispositif"),
    "fund": ("libelle fcpe", "support de placement", "fcpe"),
    "unlock": ("echeance", "date de disponibilite"),
    "units": ("nombre de parts",),
    "nav": ("vl", "valeur liquidative"),
}


def parse_amundi_positions(data: bytes, as_of: date) -> list[PositionLine]:
    """Units held per plan, fund and unlock date. The file has no date: the owner gives ``as_of``.

    The plan cell is merged over the lines of a plan, so an empty one keeps the plan above.
    Lines with no fund or no units (totals) are skipped.
    """
    rows, header, col = _find_table(data, POSITION_COLUMNS)
    lines: list[PositionLine] = []
    plan: str | None = None
    for row in rows[header + 1:]:
        if _blank(row):
            continue
        plan = plan_of(_cell(row, col["plan"])) or plan
        name = _cell(row, col["fund"])
        try:
            units = _decimal(_cell(row, col["units"]))
            nav = _decimal(_cell(row, col["nav"]))
            unlock = excel_date(_cell(row, col["unlock"]))
        except RowError:
            continue
        if not name or units is None or plan is None:
            continue
        lines.append(PositionLine(plan, str(name).strip(), unlock, units, nav, as_of))
    return lines


def reconcile(history: ImportPreview, snapshot: list[PositionLine]) -> list[PositionLine]:
    """Opening positions: what the snapshot holds beyond the imported history.

    When the history holds more than the snapshot, no line is proposed and a
    ``history_exceeds_snapshot`` warning is added to ``history``.
    """
    held: dict[tuple, Decimal] = defaultdict(Decimal)
    for row in history.rows:
        key = (row.plan, row.name, row.unlock_date)
        sign = -1 if row.kind in ("sell", "transfer_out") else 1
        held[key] += sign * (row.quantity or 0)
    openings: list[PositionLine] = []
    for line in snapshot:
        key = (line.plan, line.name, line.unlock_date)
        gap = line.units - held.get(key, Decimal(0))
        if gap > 0:
            openings.append(PositionLine(line.plan, line.name, line.unlock_date, gap, line.nav, line.as_of))
        elif gap < 0:
            history.warnings.append(ImportWarning(0, "history_exceeds_snapshot"))
    return sorted(openings, key=lambda o: (o.plan, o.name, o.unlock_date or date.max))

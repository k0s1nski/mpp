"""Turn a parsed import into rows (ADR 0020, 0024). Callers commit or roll back.

Nothing here keeps the file: the parsers read bytes in memory, and the import
journal holds only the name (encrypted), size and hash.
"""

from __future__ import annotations

import hashlib
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from models.schema import Account, EmployeeSavingsPosition, FundNav, Instrument, Transaction
from services.imports.amundi import PositionLine, parse_amundi_operations, parse_amundi_positions, reconcile
from services.imports.base import ImportFormatError, ImportPreview, ParsedRow
from services.imports.trade_republic import parse_trade_republic
from services.ledger import holdings_never_negative

SOURCES = ("trade_republic_csv", "amundi_operations", "amundi_positions")
OPENING_SOURCE = "amundi_opening"
NAV_SOURCE = "import"
PLANS = ("pee", "peg", "pereco")


class ImportRefused(ValueError):
    """The confirm is refused as a whole; ``code`` (and a row number) reach the owner, no value."""

    def __init__(self, code: str, row_number: int | None = None):
        super().__init__(code)
        self.code = code
        self.row_number = row_number


@dataclass
class Parsed:
    preview: ImportPreview
    snapshot: list[PositionLine] = field(default_factory=list)
    as_of: date | None = None


def detect_source(data: bytes) -> str:
    """Which export a file is (ADR 0025): a workbook is Amundi, operations or positions by its columns;
    anything else is read as the Trade Republic CSV. Raises ImportFormatError when nothing fits."""
    if data[:2] == b"PK":  # xlsx and xlsb are zip archives
        try:
            parse_amundi_operations(data)
            return "amundi_operations"
        except ImportFormatError as error:
            if error.code != "unknown_header":
                raise
        parse_amundi_positions(data, date.today())
        return "amundi_positions"
    parse_trade_republic(data)
    return "trade_republic_csv"


def parse(source: str, data: bytes, as_of: date | None) -> Parsed:
    if source == "trade_republic_csv":
        return Parsed(parse_trade_republic(data))
    if source == "amundi_operations":
        return Parsed(parse_amundi_operations(data))
    if source == "amundi_positions":
        if as_of is None:
            raise ImportFormatError("as_of_missing")
        lines = parse_amundi_positions(data, as_of)
        return Parsed(ImportPreview(rows_total=len(lines), period_start=as_of, period_end=as_of), lines, as_of)
    raise ImportFormatError("unknown_source")


def row_key(row: ParsedRow) -> str:
    return row.plan if row.account_type == "employee_savings" else row.account_type


def target_keys(parsed: Parsed) -> list[str]:
    keys = {row_key(row) for row in parsed.preview.rows if row.target == "transaction"}
    keys |= {line.plan for line in parsed.snapshot}
    return sorted(keys)


def accepts(account: Account, key: str) -> bool:
    if key in PLANS:
        return account.kind == "employee_savings" and account.plan in (None, key)
    return account.kind == key


def suggested_accounts(db: Session, keys: list[str], writable: set[int] | None,
                       remembered: dict[str, int] | None = None) -> dict[str, int | None]:
    """The account for each line type: the one chosen at the last import of this source, else the only fit."""
    accounts = [a for a in db.scalars(select(Account).where(Account.closed_on.is_(None)))
                if writable is None or a.id in writable]
    by_id = {a.id: a for a in accounts}
    result = {}
    for key in keys:
        last = by_id.get((remembered or {}).get(key))
        if last is not None and accepts(last, key):
            result[key] = last.id
            continue
        exact = [a.id for a in accounts if accepts(a, key) and (key not in PLANS or a.plan == key)]
        result[key] = exact[0] if len(exact) == 1 else None
    return result


def duplicates(db: Session, source: str, rows: list[ParsedRow]) -> set[str]:
    ids = [row.external_id for row in rows if row.target == "transaction"]
    found: set[str] = set()
    for start in range(0, len(ids), 500):
        found |= set(db.scalars(select(Transaction.external_id).where(
            Transaction.source == source, Transaction.external_id.in_(ids[start:start + 500]))))
    return found


# --- Amundi opening positions -------------------------------------------------

def _plan_accounts(db: Session, mapping: dict[str, int] | None, readable: set[int] | None) -> dict[str, list[int]]:
    if mapping is not None:
        return {key: [account_id] for key, account_id in mapping.items() if key in PLANS}
    accounts: dict[str, list[int]] = defaultdict(list)
    for account in db.scalars(select(Account).where(Account.kind == "employee_savings", Account.plan.is_not(None))):
        if readable is None or account.id in readable:
            accounts[account.plan].append(account.id)
    return accounts


def _stored_history(db: Session, plan_accounts: dict[str, list[int]]) -> list[ParsedRow]:
    rows = []
    for plan, account_ids in plan_accounts.items():
        statement = (select(Transaction, Instrument.name).join(Instrument, Transaction.instrument_id == Instrument.id)
                     .where(Transaction.account_id.in_(account_ids), Transaction.source != OPENING_SOURCE,
                            Transaction.kind.in_(("buy", "sell", "transfer_in", "transfer_out"))))
        for tx, name in db.execute(statement):
            rows.append(ParsedRow(row_number=0, target="transaction", account_type="employee_savings", external_id="",
                                  kind=tx.kind, date=tx.date, name=name, quantity=tx.quantity, plan=plan,
                                  unlock_date=tx.unlock_date))
    return rows


def _stored_snapshot(db: Session, plan_accounts: dict[str, list[int]]) -> list[PositionLine]:
    lines = []
    for plan, account_ids in plan_accounts.items():
        latest = db.scalar(select(func.max(EmployeeSavingsPosition.as_of))
                           .where(EmployeeSavingsPosition.account_id.in_(account_ids)))
        if latest is None:
            continue
        statement = (select(EmployeeSavingsPosition, Instrument.name)
                     .join(Instrument, EmployeeSavingsPosition.instrument_id == Instrument.id)
                     .where(EmployeeSavingsPosition.account_id.in_(account_ids), EmployeeSavingsPosition.as_of == latest))
        for position, name in db.execute(statement):
            lines.append(PositionLine(plan, name, position.unlock_date, Decimal(position.units),
                                      Decimal(position.nav), position.as_of))
    return lines


def openings(db: Session, source: str, parsed: Parsed, *, mapping: dict[str, int] | None = None,
             readable: set[int] | None = None) -> list[PositionLine]:
    """Units the snapshot holds beyond the history (stored history plus this file)."""
    if source not in ("amundi_operations", "amundi_positions"):
        return []
    plan_accounts = _plan_accounts(db, mapping, readable)
    history = ImportPreview(rows=_stored_history(db, plan_accounts))
    snapshot = parsed.snapshot
    if source == "amundi_operations":
        history.rows += parsed.preview.rows
        snapshot = _stored_snapshot(db, plan_accounts)
    result = reconcile(history, snapshot)
    parsed.preview.warnings += history.warnings
    return result


# --- confirm ------------------------------------------------------------------

def _instrument(db: Session, row_name: str | None, isin: str | None, fund: bool) -> Instrument:
    if isin:
        found = db.scalars(select(Instrument).where(Instrument.isin == isin)).first()
        if found is None:
            found = Instrument(symbol=isin, isin=isin, name=row_name or isin, kind="share")
            db.add(found)
            db.flush()
        return found
    name = (row_name or "").strip()
    found = db.scalars(select(Instrument).where(Instrument.kind == "fund", Instrument.name == name)).first()
    if found is None:
        symbol = "FCPE-" + hashlib.sha256(name.encode()).hexdigest()[:12].upper()
        found = Instrument(symbol=symbol, name=name, kind="fund" if fund else "share")
        db.add(found)
        db.flush()
    return found


@dataclass
class Applied:
    created: int = 0
    duplicates: int = 0
    ignored: int = 0
    account_ids: set[int] = field(default_factory=set)
    # Instruments whose holdings changed: their prices and signals are refreshed (ADR 0025).
    instrument_ids: set[int] = field(default_factory=set)


def apply(db: Session, source: str, parsed: Parsed, mapping: dict[str, int], opening_costs: dict[int, Decimal],
          batch_id: int) -> Applied:
    """Add the rows of a confirmed import; raises ImportRefused (the caller rolls back)."""
    accounts = {key: db.get(Account, account_id) for key, account_id in mapping.items()}
    for key in target_keys(parsed):
        if accounts.get(key) is None:
            raise ImportRefused("account_missing")
        if not accepts(accounts[key], key):
            raise ImportRefused("account_kind_mismatch")
    proposed = openings(db, source, parsed, mapping=mapping)
    if any(index not in opening_costs or opening_costs[index] < 0 for index in range(len(proposed))):
        raise ImportRefused("opening_cost_missing")

    result = Applied(account_ids={accounts[key].id for key in target_keys(parsed)})
    known = duplicates(db, source, parsed.preview.rows)
    touched: dict[tuple[int, int], int] = {}
    earliest: dict[tuple[int, int], date] = {}
    fund = source.startswith("amundi")
    for row in parsed.preview.rows:
        if row.target != "transaction":
            result.ignored += 1
            continue
        if row.external_id in known:
            result.duplicates += 1
            continue
        account = accounts[row_key(row)]
        instrument = _instrument(db, row.name, row.isin, fund)
        db.add(Transaction(
            account_id=account.id, instrument_id=instrument.id, kind=row.kind, date=row.date,
            quantity=row.quantity, unit_price=row.unit_price, fees=row.fees, amount=row.amount, tax=row.tax,
            unlock_date=row.unlock_date, origin=row.origin, source=source, external_id=row.external_id,
            import_batch_id=batch_id))
        known.add(row.external_id)
        result.created += 1
        pair = (account.id, instrument.id)
        result.instrument_ids.add(instrument.id)
        touched.setdefault(pair, row.row_number)
        earliest[pair] = min(earliest.get(pair, row.date), row.date)

    for line in parsed.snapshot:
        account = accounts[line.plan]
        instrument = _instrument(db, line.name, None, True)
        exists = db.scalar(select(EmployeeSavingsPosition.id).where(
            EmployeeSavingsPosition.account_id == account.id, EmployeeSavingsPosition.instrument_id == instrument.id,
            EmployeeSavingsPosition.unlock_date.is_(None) if line.unlock_date is None
            else EmployeeSavingsPosition.unlock_date == line.unlock_date,
            EmployeeSavingsPosition.as_of == line.as_of))
        if exists is not None:
            result.duplicates += 1
            continue
        db.add(EmployeeSavingsPosition(account_id=account.id, instrument_id=instrument.id, unlock_date=line.unlock_date,
                                       units=line.units, nav=line.nav or 0, as_of=line.as_of, import_batch_id=batch_id))
        result.created += 1

    for index, line in enumerate(proposed):
        account = accounts[line.plan]
        instrument = _instrument(db, line.name, None, True)
        db.execute(delete(Transaction).where(
            Transaction.account_id == account.id, Transaction.instrument_id == instrument.id,
            Transaction.source == OPENING_SOURCE,
            Transaction.unlock_date.is_(None) if line.unlock_date is None else Transaction.unlock_date == line.unlock_date))
        db.flush()
        first = db.scalar(select(func.min(Transaction.date)).where(
            Transaction.account_id == account.id, Transaction.instrument_id == instrument.id))
        when = first - timedelta(days=1) if first else line.as_of
        unlock = line.unlock_date.isoformat() if line.unlock_date else "none"
        db.add(Transaction(
            account_id=account.id, instrument_id=instrument.id, kind="transfer_in", date=when, quantity=line.units,
            unit_price=line.nav, amount=opening_costs[index], unlock_date=line.unlock_date, source=OPENING_SOURCE,
            external_id=f"opening:{line.plan}:{instrument.id}:{unlock}", import_batch_id=batch_id))
        touched.setdefault((account.id, instrument.id), 0)
        result.created += 1

    for (account_id, instrument_id), row_number in touched.items():
        if not holdings_never_negative(db, account_id, instrument_id):
            raise ImportRefused("negative_holdings", row_number or None)
    if fund:
        _record_navs(db, parsed)
    return result


def _record_navs(db: Session, parsed: Parsed) -> None:
    """Keep the NAVs the file gives, so the funds can be valued; a NAV already known for that day wins.

    Rows already imported count too: importing a file again fills NAVs an older version did not keep.
    """
    navs: dict[tuple[int, date], Decimal] = {}
    for row in parsed.preview.rows:
        if row.target == "transaction" and row.unit_price and row.unit_price > 0:
            navs[(_instrument(db, row.name, row.isin, True).id, row.date)] = row.unit_price
    for line in parsed.snapshot:
        if line.nav and line.nav > 0:
            navs[(_instrument(db, line.name, None, True).id, line.as_of)] = line.nav
    for (instrument_id, day), nav in navs.items():
        if day > date.today():
            continue
        known = db.scalar(select(FundNav.id).where(FundNav.instrument_id == instrument_id, FundNav.date == day))
        if known is None:
            db.add(FundNav(instrument_id=instrument_id, date=day, nav=nav, source=NAV_SOURCE))

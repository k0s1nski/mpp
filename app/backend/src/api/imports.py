"""Statement imports: preview, confirm, discard (ADR 0020, 0024).

The file is read in memory and never stored. Confirm takes the same file again
and checks its hash against the preview, so nothing waits on disk in between.
Responses carry row numbers, codes and the figures the owner checks; never
labels, counterparties or IBANs.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import time
from decimal import Decimal, InvalidOperation
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile, status
from sqlalchemy.orm import Session

from api.settings import require_same_origin
from auth.dependency import AccountScope, account_scope
from database.init_db import get_session
from jobs import background
from models.schema import ImportBatch, ImportIssue
from services.imports.apply import (
    SOURCES,
    ImportRefused,
    Parsed,
    apply,
    detect_source,
    duplicates,
    openings,
    parse,
    row_key,
    suggested_accounts,
    target_keys,
)
from services.imports.base import ImportFormatError

router = APIRouter(prefix="/api/imports", tags=["imports"])
MAX_FILE_BYTES = 10 * 1024 * 1024
MAX_FILE_NAME = 200


def _refuse(code: str, row_number: int | None = None, status_code: int = 422) -> HTTPException:
    return HTTPException(status_code=status_code, detail={"code": code, "row_number": row_number})


async def _read(file: UploadFile) -> bytes:
    data = await file.read(MAX_FILE_BYTES + 1)
    if len(data) > MAX_FILE_BYTES:
        raise _refuse("file_too_large")
    return data


def _parse(source: str, data: bytes, as_of: dt.date | None) -> Parsed:
    if source not in SOURCES:
        raise _refuse("unknown_source")
    try:
        return parse(source, data, as_of)
    except ImportFormatError as error:
        raise _refuse(error.code) from None


def _text(value) -> str | None:
    return None if value is None else format(Decimal(value).normalize(), "f")


def _batch(db: Session, batch_id: int, scope: AccountScope) -> ImportBatch:
    batch = db.get(ImportBatch, batch_id)
    if batch is None or (scope.readable is not None and batch.user_id != scope.user.id):
        raise HTTPException(status_code=404, detail={"code": "import_not_found", "row_number": None})
    return batch


def _remembered_mapping(db: Session, source: str, user_id: int) -> dict[str, int]:
    """The account choice of the caller's last confirmed import of this source (ADR 0025)."""
    from sqlalchemy import select

    last = db.scalar(select(ImportBatch).where(ImportBatch.source == source, ImportBatch.status == "confirmed",
                                               ImportBatch.user_id == user_id, ImportBatch.mapping.is_not(None))
                     .order_by(ImportBatch.confirmed_at.desc(), ImportBatch.id.desc()).limit(1))
    return {str(key): int(value) for key, value in (last.mapping or {}).items()} if last else {}


@router.post("/preview", dependencies=[Depends(require_same_origin)])
async def preview_import(file: Annotated[UploadFile, File()], source: Annotated[str, Form()] = "auto",
                         as_of: Annotated[dt.date | None, Form()] = None, db: Session = Depends(get_session), scope: AccountScope = Depends(account_scope)) -> dict:
    """``source`` "auto" (the default) recognises the export; "Mes avoirs" without a date is dated today."""
    data = await _read(file)
    detected = source == "auto"
    if detected:
        try:
            source = detect_source(data)
        except ImportFormatError as error:
            raise _refuse("unknown_format" if error.code == "unknown_header" else error.code) from None
    if source == "amundi_positions" and as_of is None and detected:
        as_of = dt.date.today()
    parsed = _parse(source, data, as_of)
    found = duplicates(db, source, parsed.preview.rows)
    proposed = openings(db, source, parsed, readable=scope.readable)
    keys = target_keys(parsed)
    transactions = [row for row in parsed.preview.rows if row.target == "transaction"]
    new = sum(row.external_id not in found for row in transactions) + len(parsed.snapshot)
    batch = ImportBatch(
        user_id=scope.user.id, source=source, account_ids=[], file_name=(file.filename or "import")[:MAX_FILE_NAME],
        file_size=len(data), file_sha256=hashlib.sha256(data).hexdigest(), status="previewed",
        period_start=parsed.preview.period_start, period_end=parsed.preview.period_end,
        rows_total=parsed.preview.rows_total, rows_duplicate=len(transactions) - (new - len(parsed.snapshot)),
        rows_ignored=len(parsed.preview.rows) - len(transactions),
        rows_to_review=sum(w.severity != "error" for w in parsed.preview.warnings),
        rows_error=sum(w.severity == "error" for w in parsed.preview.warnings),
    )
    db.add(batch)
    db.flush()
    for warning in parsed.preview.warnings:
        db.add(ImportIssue(import_batch_id=batch.id, row_number=warning.row_number, code=warning.code,
                           severity=warning.severity))
    db.commit()
    targets = suggested_accounts(db, keys, scope.writable, _remembered_mapping(db, source, scope.user.id))
    blocking = any(w.severity == "error" for w in parsed.preview.warnings)
    return {
        "batch_id": batch.id, "source": source, "detected": detected,
        "as_of": parsed.as_of.isoformat() if parsed.as_of else None,
        # Nothing to choose: every line type has its account and no opening cost is asked (one-click confirm).
        "ready": all(targets.values()) and not proposed and not blocking,
        "rows_total": batch.rows_total, "new": new,
        "duplicates": batch.rows_duplicate, "ignored": batch.rows_ignored,
        "period_start": batch.period_start.isoformat() if batch.period_start else None,
        "period_end": batch.period_end.isoformat() if batch.period_end else None,
        "warnings": [{"row_number": w.row_number, "code": w.code, "severity": w.severity}
                     for w in parsed.preview.warnings],
        "targets": [{"key": key, "suggested_account_id": account_id} for key, account_id in targets.items()],
        "rows": [{
            "row_number": row.row_number, "key": row_key(row), "kind": row.kind, "date": row.date.isoformat(),
            "name": row.name, "isin": row.isin, "quantity": _text(row.quantity), "unit_price": _text(row.unit_price),
            "amount": _text(row.amount), "fees": _text(row.fees), "tax": _text(row.tax),
            "unlock_date": row.unlock_date.isoformat() if row.unlock_date else None,
            "duplicate": row.external_id in found,
        } for row in transactions],
        "positions": [{"key": line.plan, "name": line.name, "units": _text(line.units), "nav": _text(line.nav),
                       "unlock_date": line.unlock_date.isoformat() if line.unlock_date else None}
                      for line in parsed.snapshot],
        "openings": [{"index": index, "key": line.plan, "name": line.name, "units": _text(line.units),
                      "nav": _text(line.nav), "unlock_date": line.unlock_date.isoformat() if line.unlock_date else None}
                     for index, line in enumerate(proposed)],
    }


def _json_form(text: str | None, code: str) -> dict:
    try:
        value = json.loads(text) if text else {}
    except ValueError:
        raise _refuse(code) from None
    if not isinstance(value, dict):
        raise _refuse(code)
    return value


@router.post("/{batch_id}/confirm", dependencies=[Depends(require_same_origin)])
async def confirm_import(batch_id: int, file: Annotated[UploadFile, File()], mapping: Annotated[str, Form()],
                         opening_costs: Annotated[str | None, Form()] = None, db: Session = Depends(get_session),
                         scope: AccountScope = Depends(account_scope)) -> dict:
    started = time.monotonic()
    batch = _batch(db, batch_id, scope)
    if batch.status != "previewed":
        raise _refuse("import_not_pending", status_code=409)
    data = await _read(file)
    if hashlib.sha256(data).hexdigest() != batch.file_sha256:
        raise _refuse("file_changed", status_code=409)
    try:
        accounts = {str(key): int(value) for key, value in _json_form(mapping, "invalid_mapping").items()}
        costs = {int(key): Decimal(str(value)) for key, value in _json_form(opening_costs, "invalid_cost").items()}
    except (TypeError, ValueError, InvalidOperation):
        raise _refuse("invalid_mapping") from None
    for account_id in accounts.values():
        scope.check_write(account_id)
    as_of = batch.period_start if batch.source == "amundi_positions" else None
    parsed = _parse(batch.source, data, as_of)
    try:
        result = apply(db, batch.source, parsed, accounts, costs, batch.id)
    except ImportRefused as error:
        db.rollback()
        if error.code == "negative_holdings":
            batch = db.get(ImportBatch, batch_id)
            batch.status, batch.error_code = "failed", error.code
            db.commit()
        raise _refuse(error.code, error.row_number) from None
    batch.status = "confirmed"
    batch.confirmed_at = dt.datetime.now(dt.timezone.utc)
    batch.account_ids = sorted(result.account_ids)
    batch.mapping = {key: account_id for key, account_id in accounts.items() if key in target_keys(parsed)}
    batch.rows_created, batch.rows_duplicate, batch.rows_ignored = result.created, result.duplicates, result.ignored
    batch.duration_ms = int((time.monotonic() - started) * 1000)
    db.commit()
    # ADR 0025: new lines get their prices, benchmark and signals without a manual refresh.
    refreshing = background.refresh_instruments(result.instrument_ids, scope.user.id) if result.created else False
    return {"batch_id": batch.id, "created": result.created, "duplicates": result.duplicates, "ignored": result.ignored,
            "refreshing": refreshing}


@router.delete("/{batch_id}", status_code=status.HTTP_204_NO_CONTENT, dependencies=[Depends(require_same_origin)])
def discard_import(batch_id: int, db: Session = Depends(get_session), scope: AccountScope = Depends(account_scope)):
    batch = _batch(db, batch_id, scope)
    if batch.status != "previewed":
        raise _refuse("import_not_pending", status_code=409)
    batch.status = "discarded"
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)

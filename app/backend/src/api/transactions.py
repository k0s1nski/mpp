"""Manual transaction entry (spec §5.6) with holdings validation (Review Focus 1)."""

from __future__ import annotations

import datetime as dt
from datetime import date
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from api.settings import require_same_origin
from auth.dependency import AccountScope, account_scope
from database.init_db import get_session
from jobs import background
from models.schema import Account, Instrument, Transaction
from services.exports import csv_response
from services.ledger import SELL_EXCEEDS_HOLDINGS, holdings_never_negative

router = APIRouter(prefix="/api/transactions", tags=["transactions"])

Kind = Literal["buy", "sell", "dividend", "fee", "deposit", "withdrawal"]
_FIELDS = ("account_id", "instrument_id", "kind", "date", "quantity", "unit_price", "fees", "amount",
           "unlock_date", "note")
KIND_LABELS = {"buy": "Achat", "sell": "Vente", "dividend": "Dividende", "fee": "Frais", "deposit": "Dépôt",
               "withdrawal": "Retrait"}
QUANTITY_STEP = Decimal("0.000001")  # the precision shown everywhere, so "sell all" is always possible


class TransactionIn(BaseModel):
    account_id: int
    instrument_id: int | None = None
    kind: Kind
    date: dt.date
    quantity: Decimal | None = None
    unit_price: Decimal | None = None
    fees: Decimal = Field(default=Decimal(0), ge=0)
    amount: Decimal | None = None
    unlock_date: dt.date | None = None
    note: str | None = Field(default=None, max_length=500)


class TransactionPatch(BaseModel):
    account_id: int | None = None
    instrument_id: int | None = None
    kind: Kind | None = None
    date: dt.date | None = None
    quantity: Decimal | None = None
    unit_price: Decimal | None = None
    fees: Decimal | None = Field(default=None, ge=0)
    amount: Decimal | None = None
    unlock_date: dt.date | None = None
    note: str | None = Field(default=None, max_length=500)


def _decimal(value: Decimal | None) -> str | None:
    return None if value is None else format(Decimal(value).normalize(), "f")


def serialize_transaction(tx: Transaction) -> dict:
    return {
        "id": tx.id, "account_id": tx.account_id, "instrument_id": tx.instrument_id, "kind": tx.kind,
        "date": tx.date.isoformat(), "quantity": _decimal(tx.quantity), "unit_price": _decimal(tx.unit_price),
        "fees": _decimal(tx.fees), "amount": _decimal(tx.amount),
        "unlock_date": tx.unlock_date.isoformat() if tx.unlock_date else None, "note": tx.note,
    }


def _reject(message: str) -> None:
    raise HTTPException(status_code=422, detail=message)


def _normalise(db: Session, values: dict) -> dict:
    """Validate one transaction's fields; returns the values to store."""
    account = db.get(Account, values["account_id"])
    if account is None:
        _reject("Compte introuvable.")
    kind = values["kind"]
    if values["date"] > date.today():
        _reject("La date ne peut pas être dans le futur.")
    if values.get("unlock_date") and account.kind != "employee_savings":
        _reject("Une date de déblocage ne s'applique qu'à un compte d'épargne salariale.")
    if values.get("instrument_id") is not None and db.get(Instrument, values["instrument_id"]) is None:
        _reject("Instrument introuvable.")
    if kind in {"buy", "sell"}:
        if values.get("instrument_id") is None:
            _reject("Un achat ou une vente doit indiquer un instrument.")
        price = values.get("unit_price")
        if price is None or price <= 0:
            _reject("Le prix unitaire doit être positif.")
        if values.get("quantity") is None and kind == "buy" and values.get("amount") is not None:
            values["quantity"] = ((values["amount"] - values["fees"]) / price).quantize(QUANTITY_STEP)
        if values.get("quantity") is None or values["quantity"] <= 0:
            _reject("La quantité doit être positive.")
        if values["quantity"] != values["quantity"].quantize(QUANTITY_STEP):
            _reject("La quantité est limitée à 6 décimales.")
    else:
        if values.get("amount") is None or values["amount"] <= 0:
            _reject("Le montant doit être positif.")
        if kind in {"deposit", "withdrawal"}:
            values["instrument_id"] = None
        values["quantity"] = values["unit_price"] = None
    return values


def _check_holdings(db: Session, pairs: set[tuple[int, int | None]]) -> None:
    for account_id, instrument_id in pairs:
        if instrument_id is not None and not holdings_never_negative(db, account_id, instrument_id):
            db.rollback()
            _reject(SELL_EXCEEDS_HOLDINGS)


def _get(db: Session, transaction_id: int, scope: AccountScope) -> Transaction:
    tx = db.get(Transaction, transaction_id)
    if tx is None or not scope.can_read(tx.account_id):
        raise HTTPException(status_code=404, detail="Opération introuvable.")
    return tx


@router.get("")
def list_transactions(account_id: int | None = Query(None), instrument_id: int | None = Query(None),
                      db: Session = Depends(get_session), scope: AccountScope = Depends(account_scope)) -> list[dict]:
    statement = select(Transaction).order_by(Transaction.date.desc(), Transaction.id.desc())
    if scope.readable is not None:
        statement = statement.where(Transaction.account_id.in_(scope.readable))
    if account_id is not None:
        statement = statement.where(Transaction.account_id == account_id)
    if instrument_id is not None:
        statement = statement.where(Transaction.instrument_id == instrument_id)
    return [serialize_transaction(tx) for tx in db.scalars(statement)]


@router.get("/export")
def export_transactions(account_id: int | None = Query(None), db: Session = Depends(get_session),
                        scope: AccountScope = Depends(account_scope)) -> Response:
    """The caller's operations as a CSV file (ADR 0030)."""
    statement = select(Transaction).order_by(Transaction.date.desc(), Transaction.id.desc())
    if scope.readable is not None:
        statement = statement.where(Transaction.account_id.in_(scope.readable))
    if account_id is not None:
        scope.check_read(account_id)
        statement = statement.where(Transaction.account_id == account_id)
    accounts = {row.id: row.name for row in db.scalars(select(Account))}
    instruments = {row.id: row for row in db.scalars(select(Instrument))}

    def line(tx: Transaction) -> tuple:
        instrument = instruments.get(tx.instrument_id)
        return (tx.date, accounts.get(tx.account_id), KIND_LABELS.get(tx.kind, tx.kind),
                instrument.symbol if instrument else None, instrument.name if instrument else None,
                instrument.isin if instrument else None, tx.quantity, tx.unit_price, tx.fees, tx.tax, tx.amount,
                tx.unlock_date, tx.note)

    return csv_response("operations.csv", ["Date", "Compte", "Type", "Symbole", "Valeur", "ISIN", "Quantité", "Prix", "Frais",
                                           "Taxes", "Montant", "Déblocage", "Note"], map(line, db.scalars(statement)))


@router.post("", status_code=status.HTTP_201_CREATED, dependencies=[Depends(require_same_origin)])
def create_transaction(payload: TransactionIn, db: Session = Depends(get_session),
                       scope: AccountScope = Depends(account_scope)) -> dict:
    scope.check_write(payload.account_id)
    values = _normalise(db, payload.model_dump())
    tx = Transaction(**values, source="manual")
    db.add(tx)
    _check_holdings(db, {(tx.account_id, tx.instrument_id)})
    db.commit()
    background.refresh_instruments([tx.instrument_id], scope.user.id)  # ADR 0025: no manual refresh needed
    return serialize_transaction(tx)


@router.patch("/{transaction_id}", dependencies=[Depends(require_same_origin)])
def update_transaction(transaction_id: int, payload: TransactionPatch, db: Session = Depends(get_session),
                       scope: AccountScope = Depends(account_scope)) -> dict:
    tx = _get(db, transaction_id, scope)
    scope.check_write(tx.account_id)
    before = (tx.account_id, tx.instrument_id)
    values = {field: getattr(tx, field) for field in _FIELDS}
    changes = payload.model_dump(exclude_unset=True)
    if "quantity" in changes and "amount" not in changes and values["kind"] == "buy":
        values["amount"] = None  # an explicit quantity replaces a previously entered amount
    values.update(changes)
    scope.check_write(values["account_id"])
    values = _normalise(db, values)
    for field in _FIELDS:
        setattr(tx, field, values[field])
    _check_holdings(db, {before, (tx.account_id, tx.instrument_id)})
    db.commit()
    background.refresh_instruments([before[1], tx.instrument_id], scope.user.id)
    return serialize_transaction(tx)


@router.delete("/{transaction_id}", status_code=status.HTTP_204_NO_CONTENT,
               dependencies=[Depends(require_same_origin)])
def delete_transaction(transaction_id: int, db: Session = Depends(get_session),
                       scope: AccountScope = Depends(account_scope)) -> None:
    tx = _get(db, transaction_id, scope)
    scope.check_write(tx.account_id)
    pair = (tx.account_id, tx.instrument_id)
    db.delete(tx)
    _check_holdings(db, {pair})
    db.commit()
    background.refresh_instruments([pair[1]], scope.user.id)

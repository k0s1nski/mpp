from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from api.settings import require_same_origin
from database.init_db import get_session
from models.schema import Account

router = APIRouter(prefix="/api/accounts", tags=["accounts"])


class AccountIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    kind: Literal["cto", "employee_savings"]
    broker: str = Field(min_length=1, max_length=80)


class AccountRename(BaseModel):
    name: str = Field(min_length=1, max_length=80)


def serialize_account(account: Account) -> dict:
    return {"id": account.id, "name": account.name, "kind": account.kind, "broker": account.broker}


def _name_taken(db: Session, name: str, exclude_id: int | None = None) -> bool:
    existing = db.scalar(select(Account).where(Account.name == name))
    return existing is not None and existing.id != exclude_id


@router.get("")
def list_accounts(db: Session = Depends(get_session)) -> list[dict]:
    return [serialize_account(account) for account in db.scalars(select(Account).order_by(Account.id))]


@router.post("", status_code=status.HTTP_201_CREATED, dependencies=[Depends(require_same_origin)])
def create_account(payload: AccountIn, db: Session = Depends(get_session)) -> dict:
    name = payload.name.strip()
    if _name_taken(db, name):
        raise HTTPException(status_code=409, detail="Un compte porte déjà ce nom.")
    account = Account(name=name, kind=payload.kind, broker=payload.broker.strip())
    db.add(account)
    db.commit()
    return serialize_account(account)


@router.patch("/{account_id}", dependencies=[Depends(require_same_origin)])
def rename_account(account_id: int, payload: AccountRename, db: Session = Depends(get_session)) -> dict:
    account = db.get(Account, account_id)
    if account is None:
        raise HTTPException(status_code=404, detail="Compte introuvable.")
    name = payload.name.strip()
    if _name_taken(db, name, exclude_id=account_id):
        raise HTTPException(status_code=409, detail="Un compte porte déjà ce nom.")
    account.name = name
    db.commit()
    return serialize_account(account)

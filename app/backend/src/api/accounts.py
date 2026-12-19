from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from api.settings import require_same_origin
from auth.dependency import AccountScope, account_scope, client_ip, raise_auth, require_recent_totp
from auth.service import AuthError, record_event
from database.init_db import get_session
from models.auth import AccountAccess, AppUser
from models.schema import Account

router = APIRouter(prefix="/api/accounts", tags=["accounts"])


class AccountIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    kind: Literal["cto", "pea", "employee_savings", "current", "savings"]
    broker: str = Field(min_length=1, max_length=80)
    # Employee savings only: PEE, PEG or PERECO.
    plan: Literal["pee", "peg", "pereco"] | None = None

    @model_validator(mode="after")
    def _plan_only_for_employee_savings(self) -> "AccountIn":
        if self.plan is not None and self.kind != "employee_savings":
            raise ValueError("Un plan ne s'applique qu'à l'épargne salariale.")
        return self


class AccountRename(BaseModel):
    name: str = Field(min_length=1, max_length=80)


class AccessIn(BaseModel):
    user_id: int
    permission: Literal["read", "write"]


def serialize_account(account: Account) -> dict:
    # The full IBAN and its index never leave the server; only the masked form is shown.
    return {"id": account.id, "name": account.name, "kind": account.kind, "broker": account.broker,
            "owner_user_id": account.owner_user_id, "institution_id": account.institution_id,
            "plan": account.plan, "currency": account.currency or "EUR", "iban_masked": account.iban_masked,
            "opened_on": account.opened_on.isoformat() if account.opened_on else None,
            "closed_on": account.closed_on.isoformat() if account.closed_on else None}


def _name_taken(db: Session, name: str, exclude_id: int | None = None) -> bool:
    existing = db.scalar(select(Account).where(Account.name == name))
    return existing is not None and existing.id != exclude_id


def _account(db: Session, account_id: int, scope: AccountScope) -> Account:
    account = db.get(Account, account_id)
    if account is None or not scope.can_read(account_id):
        raise HTTPException(status_code=404, detail="Compte introuvable.")
    return account


@router.get("")
def list_accounts(db: Session = Depends(get_session), scope: AccountScope = Depends(account_scope)) -> list[dict]:
    statement = select(Account).order_by(Account.id)
    if scope.readable is not None:
        statement = statement.where(Account.id.in_(scope.readable))
    return [serialize_account(account) for account in db.scalars(statement)]


@router.post("", status_code=status.HTTP_201_CREATED, dependencies=[Depends(require_same_origin)])
def create_account(payload: AccountIn, db: Session = Depends(get_session),
                   scope: AccountScope = Depends(account_scope)) -> dict:
    name = payload.name.strip()
    if _name_taken(db, name):
        raise HTTPException(status_code=409, detail="Un compte porte déjà ce nom.")
    account = Account(name=name, kind=payload.kind, broker=payload.broker.strip(), plan=payload.plan,
                      owner_user_id=scope.user.id)
    db.add(account)
    db.commit()
    return serialize_account(account)


@router.patch("/{account_id}", dependencies=[Depends(require_same_origin)])
def rename_account(account_id: int, payload: AccountRename, db: Session = Depends(get_session),
                   scope: AccountScope = Depends(account_scope)) -> dict:
    account = _account(db, account_id, scope)
    scope.check_write(account_id)
    name = payload.name.strip()
    if _name_taken(db, name, exclude_id=account_id):
        raise HTTPException(status_code=409, detail="Un compte porte déjà ce nom.")
    account.name = name
    db.commit()
    return serialize_account(account)


def _access_list(db: Session, account_id: int) -> list[dict]:
    rows = db.scalars(select(AccountAccess).where(AccountAccess.account_id == account_id)
                      .order_by(AccountAccess.user_id))
    return [{"user_id": row.user_id, "permission": row.permission} for row in rows]


def _check_manage(account: Account, user: AppUser) -> None:
    if user.role != "admin" and account.owner_user_id != user.id:
        raise_auth(AuthError("forbidden"))


@router.get("/{account_id}/access")
def read_access(account_id: int, db: Session = Depends(get_session),
                scope: AccountScope = Depends(account_scope)) -> list[dict]:
    account = _account(db, account_id, scope)
    _check_manage(account, scope.user)
    return _access_list(db, account_id)


@router.put("/{account_id}/access", dependencies=[Depends(require_same_origin)])
def replace_access(account_id: int, payload: list[AccessIn], request: Request,
                   actor: AppUser = Depends(require_recent_totp), db: Session = Depends(get_session),
                   scope: AccountScope = Depends(account_scope)) -> list[dict]:
    """Replace who else may read or write this account (the owner always may)."""
    account = _account(db, account_id, scope)
    _check_manage(account, actor)
    before = {row["user_id"] for row in _access_list(db, account_id)}
    wanted = {item.user_id: item.permission for item in payload if item.user_id != account.owner_user_id}
    if any(db.get(AppUser, user_id) is None for user_id in wanted):
        raise HTTPException(status_code=422, detail="Utilisateur introuvable.")
    db.execute(delete(AccountAccess).where(AccountAccess.account_id == account_id))
    for user_id, permission in wanted.items():
        db.add(AccountAccess(account_id=account_id, user_id=user_id, permission=permission, granted_by=actor.id))
        if user_id not in before:
            record_event(db, "access_granted", user_id=user_id, actor_id=actor.id, ip=client_ip(request))
    for user_id in before - set(wanted):
        record_event(db, "access_revoked", user_id=user_id, actor_id=actor.id, ip=client_ip(request))
    db.commit()
    return _access_list(db, account_id)

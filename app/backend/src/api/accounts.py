from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from api.settings import require_same_origin
from auth.dependency import AccountScope, account_scope, client_ip, raise_auth, require_recent_totp
from auth.service import AuthError, record_event
from database.init_db import get_session
from models.auth import AccountAccess, AppUser
from models.schema import Account, AssetGroup, BalanceSnapshot
from services.balance_history import balance_history
from services.groups import MANUAL_SNAPSHOT, SECURITIES_KINDS, account_balances, default_group_id, record_manual_balance
from services.serialize import money

router = APIRouter(prefix="/api/accounts", tags=["accounts"])


Balance = Annotated[Decimal, Field(max_digits=16, decimal_places=2)]


class AccountIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    kind: Literal["cto", "pea", "employee_savings", "current", "savings", "pocket"]
    broker: str = Field(min_length=1, max_length=80)
    # Employee savings only: PEE, PEG or PERECO.
    plan: Literal["pee", "peg", "pereco"] | None = None
    asset_group_id: int | None = None
    # Pockets only: the account the pocket is carved out of.
    parent_account_id: int | None = None
    manual_balance: Balance | None = None

    @model_validator(mode="after")
    def _consistent(self) -> "AccountIn":
        if self.plan is not None and self.kind != "employee_savings":
            raise ValueError("Un plan ne s'applique qu'à l'épargne salariale.")
        if (self.kind == "pocket") != (self.parent_account_id is not None):
            raise ValueError("Une poche, et seulement une poche, a un compte parent.")
        return self


class AccountPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    asset_group_id: int | None = None
    manual_balance: Balance | None = None


class AccessIn(BaseModel):
    user_id: int
    permission: Literal["read", "write"]


def serialize_account(account: Account) -> dict:
    # The full IBAN and its index never leave the server; only the masked form is shown.
    return {"id": account.id, "name": account.name, "kind": account.kind, "broker": account.broker,
            "owner_user_id": account.owner_user_id, "institution_id": account.institution_id,
            "plan": account.plan, "currency": account.currency or "EUR", "iban_masked": account.iban_masked,
            "opened_on": account.opened_on.isoformat() if account.opened_on else None,
            "closed_on": account.closed_on.isoformat() if account.closed_on else None,
            "asset_group_id": account.asset_group_id, "parent_account_id": account.parent_account_id,
            "balance_source": account.balance_source,
            "manual_balance": money(account.manual_balance) if account.manual_balance is not None else None}


def _check_group(db: Session, group_id: int) -> None:
    if db.get(AssetGroup, group_id) is None:
        raise HTTPException(status_code=422, detail="Regroupement inconnu.")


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


@router.get("/balances")
def list_balances(as_of: date | None = None, db: Session = Depends(get_session),
                  scope: AccountScope = Depends(account_scope)) -> list[dict]:
    """Each readable account's amount on ``as_of`` (pockets already taken off their parent), and where it comes from."""
    as_of = as_of or date.today()
    balances = account_balances(db, as_of, scope.readable)
    latest = {}
    for account_id, day in db.execute(select(BalanceSnapshot.account_id, func.max(BalanceSnapshot.date))
                                      .where(BalanceSnapshot.date <= as_of, BalanceSnapshot.source != MANUAL_SNAPSHOT)
                                      .group_by(BalanceSnapshot.account_id)):
        latest[account_id] = day
    accounts = {a.id: a for a in db.scalars(select(Account).where(Account.id.in_(balances)))}
    return [{"account_id": account_id, "amount": money(amount), "source": accounts[account_id].balance_source,
             "reported_on": latest[account_id].isoformat() if account_id in latest else None}
            for account_id, amount in sorted(balances.items())]


@router.get("/history")
def read_history(days: int | None = Query(None, ge=7, le=3660), as_of: date | None = None,
                 db: Session = Depends(get_session), scope: AccountScope = Depends(account_scope)) -> dict:
    """Each readable account's amount over time and the net worth (ADR 0029).

    ``days`` limits the period; without it, everything known. Daily points, weekly beyond 400 days.
    """
    history = balance_history(db, as_of or date.today(), days, scope.readable)

    def points(series) -> list[dict]:
        if series.shown_from is None:
            return []
        return [{"date": day.isoformat(), "amount": money(amount), "estimated": estimated}
                for day, amount, estimated in zip(history.days, series.amounts, series.estimated, strict=True)
                if amount is not None and day >= series.shown_from]

    return {
        "net_worth": [{"date": day.isoformat(), "amount": money(amount), "estimated": estimated}
                      for day, amount, estimated in history.net_worth],
        "incomplete": history.incomplete,
        "accounts": [{"account_id": account_id, "points": points(series)}
                     for account_id, series in history.accounts.items()],
    }


@router.post("", status_code=status.HTTP_201_CREATED, dependencies=[Depends(require_same_origin)])
def create_account(payload: AccountIn, db: Session = Depends(get_session),
                   scope: AccountScope = Depends(account_scope)) -> dict:
    name = payload.name.strip()
    if _name_taken(db, name):
        raise HTTPException(status_code=409, detail="Un compte porte déjà ce nom.")
    parent = None
    if payload.parent_account_id is not None:
        parent = _account(db, payload.parent_account_id, scope)
        scope.check_write(parent.id)
        if parent.kind == "pocket":
            raise HTTPException(status_code=422, detail="Une poche ne peut pas contenir une autre poche.")
    group_id = payload.asset_group_id
    if group_id is not None:
        _check_group(db, group_id)
    else:
        group_id = default_group_id(db, payload.kind, payload.plan, parent)
    manual = payload.kind not in SECURITIES_KINDS and (payload.kind == "pocket" or payload.manual_balance is not None)
    account = Account(name=name, kind=payload.kind, broker=payload.broker.strip(), plan=payload.plan,
                      owner_user_id=scope.user.id, asset_group_id=group_id, parent_account_id=payload.parent_account_id,
                      balance_source="manual" if manual else "computed", manual_balance=payload.manual_balance)
    db.add(account)
    record_manual_balance(db, account)
    db.commit()
    return serialize_account(account)


@router.patch("/{account_id}", dependencies=[Depends(require_same_origin)])
def update_account(account_id: int, payload: AccountPatch, db: Session = Depends(get_session),
                   scope: AccountScope = Depends(account_scope)) -> dict:
    account = _account(db, account_id, scope)
    scope.check_write(account_id)
    changes = payload.model_dump(exclude_unset=True)
    if changes.get("name") is not None:
        name = changes["name"].strip()
        if _name_taken(db, name, exclude_id=account_id):
            raise HTTPException(status_code=409, detail="Un compte porte déjà ce nom.")
        account.name = name
    if changes.get("asset_group_id") is not None:
        _check_group(db, changes["asset_group_id"])
        account.asset_group_id = changes["asset_group_id"]
    if "manual_balance" in changes:
        if account.kind in SECURITIES_KINDS:
            raise HTTPException(status_code=422, detail="Le solde d'un compte-titres se calcule à partir des opérations.")
        account.manual_balance = changes["manual_balance"]
        account.balance_source = "manual" if changes["manual_balance"] is not None or account.kind == "pocket" else "computed"
        record_manual_balance(db, account)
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

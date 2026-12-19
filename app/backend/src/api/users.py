"""User management, admins only; changes need a recent TOTP (ADR 0021)."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from auth import service
from auth.dependency import raise_auth, require_recent_totp, require_role
from auth.users import list_users, public_view
from database.init_db import get_session
from models.auth import AppUser

router = APIRouter(prefix="/api/users", tags=["users"], dependencies=[Depends(require_role("admin"))])

Role = Literal["admin", "member", "viewer"]


class InviteIn(BaseModel):
    username: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9._-]+$")
    display_name: str = Field(min_length=1, max_length=128)
    role: Role


class UserPatch(BaseModel):
    role: Role | None = None
    disabled: bool | None = None


def _user(db: Session, user_id: int) -> AppUser:
    user = db.get(AppUser, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="Utilisateur introuvable.")
    return user


@router.get("")
def read_users(db: Session = Depends(get_session)) -> list[dict]:
    return list_users(db)


@router.post("", status_code=status.HTTP_201_CREATED)
def invite(payload: InviteIn, actor: AppUser = Depends(require_recent_totp), db: Session = Depends(get_session)) -> dict:
    """Returns the invitation token once; the admin sends the link to the person."""
    try:
        token = service.invite_user(db, actor, payload.username, payload.display_name, payload.role)
    except service.AuthError as error:
        raise_auth(error)
    user = db.query(AppUser).filter_by(username=payload.username).one()
    return {"user": public_view(user), "invitation_token": token}


@router.patch("/{user_id}")
def update_user(user_id: int, payload: UserPatch, actor: AppUser = Depends(require_recent_totp),
                db: Session = Depends(get_session)) -> dict:
    user = _user(db, user_id)
    try:
        if payload.role is not None and payload.role != user.role:
            service.set_role(db, actor, user, payload.role)
        if payload.disabled is True and user.disabled_at is None:
            service.disable_user(db, actor, user)
        elif payload.disabled is False and user.disabled_at is not None:
            user.disabled_at = None
            db.commit()
    except service.AuthError as error:
        raise_auth(error)
    return public_view(user)


@router.post("/{user_id}/reset-totp", status_code=status.HTTP_204_NO_CONTENT)
def reset_totp(user_id: int, actor: AppUser = Depends(require_recent_totp), db: Session = Depends(get_session)) -> None:
    try:
        service.reset_totp(db, actor, _user(db, user_id))
    except service.AuthError as error:
        raise_auth(error)

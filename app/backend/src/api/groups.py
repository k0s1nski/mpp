"""Owner-defined account groupings (ADR 0020). Everyone reads them; admins change them."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from api.settings import require_same_origin
from auth.dependency import require_role
from database.init_db import get_session
from models.schema import Account, AssetGroup

router = APIRouter(prefix="/api/groups", tags=["groups"])
Role = Literal["cash", "savings", "investment", "retirement", "other"]
_admin = [Depends(require_role("admin")), Depends(require_same_origin)]


class GroupIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    role: Role = "other"
    in_net_worth: bool = True
    color: str | None = Field(default=None, max_length=16)


class GroupPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=60)
    role: Role | None = None
    in_net_worth: bool | None = None
    position: int | None = None
    color: str | None = Field(default=None, max_length=16)


def serialize_group(group: AssetGroup) -> dict:
    return {"id": group.id, "name": group.name, "role": group.role, "in_net_worth": group.in_net_worth,
            "position": group.position, "color": group.color}


def _name_taken(db: Session, name: str, exclude_id: int | None = None) -> bool:
    found = db.scalar(select(AssetGroup.id).where(func.lower(AssetGroup.name) == name.lower()))
    return found is not None and found != exclude_id


@router.get("")
def list_groups(db: Session = Depends(get_session)) -> list[dict]:
    return [serialize_group(group) for group in db.scalars(select(AssetGroup).order_by(AssetGroup.position, AssetGroup.id))]


@router.post("", status_code=status.HTTP_201_CREATED, dependencies=_admin)
def create_group(payload: GroupIn, db: Session = Depends(get_session)) -> dict:
    name = payload.name.strip()
    if _name_taken(db, name):
        raise HTTPException(status_code=409, detail="Un regroupement porte déjà ce nom.")
    last = db.scalar(select(func.max(AssetGroup.position))) or 0
    group = AssetGroup(name=name, role=payload.role, in_net_worth=payload.in_net_worth, color=payload.color,
                       position=last + 1)
    db.add(group)
    db.commit()
    return serialize_group(group)


def _group(db: Session, group_id: int) -> AssetGroup:
    group = db.get(AssetGroup, group_id)
    if group is None:
        raise HTTPException(status_code=404, detail="Regroupement introuvable.")
    return group


@router.patch("/{group_id}", dependencies=_admin)
def update_group(group_id: int, payload: GroupPatch, db: Session = Depends(get_session)) -> dict:
    group = _group(db, group_id)
    changes = payload.model_dump(exclude_unset=True)
    if "name" in changes:
        changes["name"] = changes["name"].strip()
        if _name_taken(db, changes["name"], exclude_id=group_id):
            raise HTTPException(status_code=409, detail="Un regroupement porte déjà ce nom.")
    for key, value in changes.items():
        if value is not None or key == "color":
            setattr(group, key, value)
    db.commit()
    return serialize_group(group)


@router.delete("/{group_id}", status_code=status.HTTP_204_NO_CONTENT, dependencies=_admin)
def delete_group(group_id: int, db: Session = Depends(get_session)) -> Response:
    group = _group(db, group_id)
    if db.scalar(select(func.count()).select_from(Account).where(Account.asset_group_id == group_id)):
        raise HTTPException(status_code=409, detail="Déplacez d'abord les comptes de ce regroupement.")
    db.delete(group)
    db.commit()
    return Response(status_code=204)

"""Notifications on the phone or the browser (ADR 0025): subscribe, unsubscribe, test.

The endpoint and keys a browser gives are stored encrypted; the endpoint's
blind index finds the same device again. Responses never return them.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from api.settings import require_same_origin
from auth.dependency import require_user
from database.init_db import get_session
from models.auth import AppUser
from models.schema import PushSubscription
from security.crypto import blind_index
from services import webpush
from services.notifications import deliver

router = APIRouter(prefix="/api/push", tags=["push"])


class Keys(BaseModel):
    p256dh: str = Field(min_length=80, max_length=120)
    auth: str = Field(min_length=16, max_length=32)


class SubscriptionIn(BaseModel):
    endpoint: str = Field(min_length=12, max_length=2048)
    keys: Keys


class SubscriptionRef(BaseModel):
    endpoint: str = Field(min_length=12, max_length=2048)


def _devices(db: Session, user: AppUser) -> int:
    return db.scalar(select(func.count()).where(PushSubscription.user_id == user.id)) or 0


@router.get("/key")
def public_key() -> dict:
    return {"public_key": webpush.application_server_key()}


@router.get("/subscriptions")
def my_devices(db: Session = Depends(get_session), user: AppUser = Depends(require_user)) -> dict:
    return {"devices": _devices(db, user)}


@router.post("/subscriptions", status_code=status.HTTP_201_CREATED, dependencies=[Depends(require_same_origin)])
def subscribe(payload: SubscriptionIn, db: Session = Depends(get_session), user: AppUser = Depends(require_user)) -> dict:
    if not payload.endpoint.startswith("https://"):
        raise HTTPException(status_code=422, detail="Adresse de notification invalide.")
    try:
        webpush.b64url_decode(payload.keys.p256dh)
        webpush.b64url_decode(payload.keys.auth)
    except ValueError:
        raise HTTPException(status_code=422, detail="Clés de notification invalides.") from None
    key = blind_index(payload.endpoint)
    row = db.scalar(select(PushSubscription).where(PushSubscription.endpoint_hash == key))
    if row is None:
        row = PushSubscription(endpoint=payload.endpoint, endpoint_hash=key)
        db.add(row)
    row.user_id, row.p256dh, row.auth, row.failures = user.id, payload.keys.p256dh, payload.keys.auth, 0
    db.commit()
    return {"devices": _devices(db, user)}


@router.delete("/subscriptions", status_code=status.HTTP_204_NO_CONTENT, dependencies=[Depends(require_same_origin)])
def unsubscribe(payload: SubscriptionRef, db: Session = Depends(get_session), user: AppUser = Depends(require_user)):
    row = db.scalar(select(PushSubscription).where(PushSubscription.endpoint_hash == blind_index(payload.endpoint),
                                                   PushSubscription.user_id == user.id))
    if row is not None:
        db.delete(row)
        db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/test", dependencies=[Depends(require_same_origin)])
def test_notification(db: Session = Depends(get_session), user: AppUser = Depends(require_user)) -> dict:
    delivered = deliver(db, user.id, "Notifications activées", "Vous serez prévenu ici des signaux et des accès à renouveler.")
    db.commit()
    return {"delivered": delivered}

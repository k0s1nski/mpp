"""Phones: the gateway's question, pairing, unlocking and refused attempts (ADR 0031)."""

from __future__ import annotations

import datetime
import json

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

import config
from api.settings import require_same_origin
from auth import authority, clock, devices, gateway
from auth.dependency import (
    auth_http_error,
    client_ip,
    raise_auth,
    require_console,
    require_console_code,
    require_device,
    require_recent_totp,
    require_role,
    require_user,
)
from auth.service import AuthError, _aware
from database.init_db import get_session
from models.auth import AppUser, Device, DevicePairing
from services import intrusion

gate_router = APIRouter(include_in_schema=False)
pairing_router = APIRouter(prefix="/api/pairing", tags=["pairing"])
phone_router = APIRouter(prefix="/api/device", tags=["device"])
security_router = APIRouter(prefix="/api/security", tags=["security"])

_require_admin = require_role("admin")
# Signed in first (401), then the page's origin (403).
_FROM_PAGE = [Depends(require_user), Depends(require_same_origin)]
_KEY = Field(min_length=80, max_length=200)
_PROOF = Field(min_length=40, max_length=64)
_SIGNATURE = Field(min_length=80, max_length=120)
ALERT_DAYS = 7


def _refused(db: Session, request: Request, kind: str) -> None:
    here = gateway.door(request)
    intrusion.record(db, here.address, kind, here.zone)


@gate_router.get("/internal/gate", status_code=status.HTTP_204_NO_CONTENT)
def gate(request: Request, db: Session = Depends(get_session)) -> Response:
    """Asked by the gateway before it forwards anything from the phones' door: 204 or 403.

    An accepted phone always passes, even from a banned address: mobile networks share theirs.
    """
    here = gateway.door(request)
    if here.zone not in gateway.MOBILE_ZONES:
        raise auth_http_error("unauthenticated")
    route = request.headers.get("x-mpp-route", "")
    device, allowed = devices.known_device(db, here.key_hash)
    if allowed and route != "rejected":
        return Response(status_code=status.HTTP_204_NO_CONTENT)
    if intrusion.is_banned(db, here.address):
        raise auth_http_error("forbidden")
    if route == "pairing" and here.zone == "lan" and not here.certificate_presented and devices.any_live_pairing(db):
        return Response(status_code=status.HTTP_204_NO_CONTENT)
    if here.key_hash and route != "rejected":
        kind = "revoked_device"  # signed by our authority, but this phone is no longer accepted
    else:
        kind = "bad_certificate" if here.certificate_presented or route == "rejected" else "no_certificate"
    intrusion.record(db, here.address, kind, here.zone)
    raise auth_http_error("forbidden")


# ---- Pairing, page side: internal address only ----

def _pairing_view(pairing: DevicePairing) -> dict:
    live = pairing.state in devices.LIVE_STATES and _aware(pairing.expires_at) > clock.now()
    enrolled = live and pairing.state == "enrolled"
    return {"id": pairing.id, "state": pairing.state if live or pairing.state == "refused" else "closed",
            "expires_at": _aware(pairing.expires_at).isoformat(),
            "device_name": pairing.device_name if enrolled else None,
            "address": pairing.address if enrolled else None,
            "code": devices.comparison_code(pairing) if enrolled else None}


@pairing_router.get("/console")
def console_status(request: Request, _user: AppUser = Depends(_require_admin)) -> dict:
    """Whether a phone can be added from the address this page was opened on, and where to go otherwise."""
    reason = gateway.console_refusal(request)
    if reason is None:
        try:
            authority.check()
        except authority.AuthorityError:
            reason = "not_configured"
    return {"allowed": reason is None, "reason": reason, "hosts": list(config.CONSOLE_HOSTS)}


@pairing_router.post("", status_code=status.HTTP_201_CREATED, dependencies=_FROM_PAGE)
def open_pairing(user: AppUser = Depends(require_console_code), db: Session = Depends(get_session)) -> dict:
    """A QR code valid ten minutes, for one phone. Its content is returned once and never logged."""
    try:
        pairing, secret = devices.open_pairing(db, user)
        payload = {"v": 1, "id": pairing.id, "secret": secret, "ca": authority.server_fingerprint(),
                   "urls": list(config.MOBILE_URLS)}
    except authority.AuthorityError:
        raise auth_http_error("pairing_unavailable") from None
    return {**_pairing_view(pairing), "qr": json.dumps(payload, separators=(",", ":"))}


@pairing_router.get("/{pairing_id}")
def read_pairing(pairing_id: str, user: AppUser = Depends(require_console), db: Session = Depends(get_session)) -> dict:
    pairing = db.get(DevicePairing, pairing_id)
    if pairing is None or pairing.created_by != user.id:
        raise HTTPException(status_code=404, detail="Appairage introuvable.")
    return _pairing_view(pairing)


class AcceptIn(BaseModel):
    code: str = Field(pattern=r"^\d{6}$")


@pairing_router.post("/{pairing_id}/accept", dependencies=_FROM_PAGE)
def accept_pairing(pairing_id: str, payload: AcceptIn, request: Request, user: AppUser = Depends(require_console_code),
                   db: Session = Depends(get_session)) -> dict:
    """``code`` is the comparison number the admin saw: another phone taking the place changes it."""
    try:
        device = devices.accept(db, user, pairing_id, payload.code, client_ip(request))
    except AuthError as error:
        raise_auth(error)
    except authority.AuthorityError:
        db.rollback()
        raise auth_http_error("pairing_unavailable") from None
    return {"device_id": device.id, "name": device.name}


@pairing_router.post("/{pairing_id}/refuse", status_code=status.HTTP_204_NO_CONTENT,
                     dependencies=_FROM_PAGE)
def refuse_pairing(pairing_id: str, request: Request, user: AppUser = Depends(require_console),
                   db: Session = Depends(get_session)) -> Response:
    try:
        devices.refuse(db, user, pairing_id, client_ip(request))
    except AuthError as error:
        raise_auth(error)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---- Pairing, phone side: home listener only, no certificate yet ----

class EnrolIn(BaseModel):
    pairing_id: str = Field(pattern=r"^[0-9a-f]{32}$")
    device_name: str = Field(min_length=1, max_length=64, pattern=r"^[\w .()+'-]+$")
    transport_key: str = _KEY
    unlock_key: str = _KEY
    proof: str = _PROOF
    transport_signature: str = _SIGNATURE
    unlock_signature: str = _SIGNATURE


class CollectIn(BaseModel):
    pairing_id: str = Field(pattern=r"^[0-9a-f]{32}$")
    proof: str = _PROOF


def _at_home(request: Request) -> None:
    if gateway.door(request).zone != "lan":
        raise auth_http_error("unauthenticated")


@pairing_router.post("/enrol", dependencies=[Depends(_at_home)])
def enrol(payload: EnrolIn, request: Request, db: Session = Depends(get_session)) -> dict:
    try:
        devices.enrol(db, payload.pairing_id, payload.device_name, payload.transport_key, payload.unlock_key,
                      payload.proof, payload.transport_signature, payload.unlock_signature, client_ip(request))
    except AuthError as error:
        if error.code == "invalid_proof":
            _refused(db, request, "bad_pairing_proof")
        raise_auth(error)
    return {"state": "enrolled"}


@pairing_router.post("/collect", dependencies=[Depends(_at_home)])
def collect(payload: CollectIn, request: Request, db: Session = Depends(get_session)) -> dict:
    try:
        pairing = devices.collect(db, payload.pairing_id, payload.proof)
    except AuthError as error:
        if error.code == "invalid_proof":
            _refused(db, request, "bad_pairing_proof")
        raise_auth(error)
    accepted = pairing.state == "accepted"
    return {"state": pairing.state, "device_id": pairing.device_id if accepted else None,
            "certificate": pairing.certificate if accepted else None}


# ---- An accepted phone ----

class UnlockIn(BaseModel):
    challenge: str = Field(min_length=40, max_length=64)
    signature: str = _SIGNATURE


class RenewIn(BaseModel):
    transport_key: str = _KEY


@phone_router.post("/challenge")
def challenge(device: Device = Depends(require_device), db: Session = Depends(get_session)) -> dict:
    return {"challenge": devices.new_challenge(db, device), "device_id": device.id}


@phone_router.post("/unlock")
def unlock(payload: UnlockIn, request: Request, device: Device = Depends(require_device),
           db: Session = Depends(get_session)) -> dict:
    try:
        return devices.unlock(db, device, payload.challenge, payload.signature, client_ip(request))
    except AuthError as error:
        if error.code == "invalid_proof":
            _refused(db, request, "bad_unlock")
        raise_auth(error)


@phone_router.post("/lock", status_code=status.HTTP_204_NO_CONTENT)
def lock(device: Device = Depends(require_device), db: Session = Depends(get_session)) -> Response:
    devices.lock(db, device)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@phone_router.post("/renew")
def renew(payload: RenewIn, device: Device = Depends(require_device), db: Session = Depends(get_session)) -> dict:
    try:
        certificate, expires = devices.renew(db, device, payload.transport_key)
    except AuthError as error:
        raise_auth(error)
    except authority.AuthorityError:
        raise auth_http_error("pairing_unavailable") from None
    return {"certificate": certificate, "expires_at": expires.isoformat()}


@phone_router.get("/alerts")
def alerts(device: Device = Depends(require_device), db: Session = Depends(get_session)) -> dict:
    """Refused attempts of the last week, for an admin's phone still locked: no amount, no account."""
    owner = db.get(AppUser, device.user_id)
    if owner.role != "admin":
        return {"items": []}
    return {"items": intrusion.recent(db, clock.now() - datetime.timedelta(days=ALERT_DAYS), limit=50)}


# ---- Réglages › Sécurité ----

class LiftIn(BaseModel):
    address: str = Field(min_length=2, max_length=45)


@security_router.get("/intrusions")
def list_intrusions(_user: AppUser = Depends(_require_admin), db: Session = Depends(get_session)) -> dict:
    return {"items": intrusion.recent(db, clock.now() - datetime.timedelta(days=30)), "bans": intrusion.bans(db)}


@security_router.post("/bans/lift", status_code=status.HTTP_204_NO_CONTENT,
                      dependencies=[Depends(require_same_origin), Depends(_require_admin)])
def lift_ban(payload: LiftIn, _user: AppUser = Depends(require_recent_totp),
             db: Session = Depends(get_session)) -> Response:
    if not intrusion.lift(db, payload.address):
        raise HTTPException(status_code=404, detail="Cette adresse n'est pas bannie.")
    return Response(status_code=status.HTTP_204_NO_CONTENT)

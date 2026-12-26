"""Login, logout, invitations, TOTP enrolment and the caller's phones (ADR 0021, 0031).

Public routes: login, invitations, totp/start and totp/confirm. Phones sign in elsewhere (api/devices.py).
Every other route here needs a signed-in user.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from api.settings import require_same_origin
from auth import devices, gateway, service, sessions
from auth.dependency import client_ip, is_https, raise_auth, require_recent_totp, require_user
from auth.users import public_view
from database.init_db import get_session
from models.auth import AppUser, Device
from services import intrusion

router = APIRouter(prefix="/api/auth", tags=["auth"])


class LoginIn(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)
    code: str = Field(min_length=1, max_length=32)


class PasswordIn(BaseModel):
    password: str = Field(min_length=1, max_length=256)


class CredentialsIn(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)


class ConfirmIn(CredentialsIn):
    code: str = Field(min_length=1, max_length=32)


@router.post("/login")
def login(payload: LoginIn, request: Request, response: Response, db: Session = Depends(get_session)) -> dict:
    try:
        user = service.authenticate(db, payload.username, payload.password, payload.code, client_ip(request))
    except service.AuthError as error:
        if error.code in ("invalid", "locked"):
            intrusion.record(db, client_ip(request), "login_failed", gateway.door(request).zone)
        raise_auth(error)
    value = sessions.create(db, user, request.headers.get("user-agent"))
    response.set_cookie(sessions.COOKIE_NAME, value, httponly=True, samesite="strict", secure=is_https(request),
                        path="/", max_age=int(sessions.ABSOLUTE_TIMEOUT.total_seconds()))
    return public_view(user)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(request: Request, response: Response, _user: AppUser = Depends(require_user),
           db: Session = Depends(get_session)) -> Response:
    web_session = getattr(request.state, "web_session", None)
    if web_session is not None:
        sessions.revoke(db, web_session)
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    response.delete_cookie(sessions.COOKIE_NAME, path="/")
    return response


class MePatch(BaseModel):
    theme: Literal["system", "light", "dark"]


@router.get("/me")
def me(user: AppUser = Depends(require_user)) -> dict:
    return public_view(user)


@router.patch("/me", dependencies=[Depends(require_user), Depends(require_same_origin)])
def update_me(payload: MePatch, user: AppUser = Depends(require_user), db: Session = Depends(get_session)) -> dict:
    """The caller's own preferences (appearance, ADR 0023); viewers may change them too."""
    user.theme = payload.theme
    db.commit()
    return public_view(user)


@router.get("/sessions")
def list_sessions(request: Request, user: AppUser = Depends(require_user), db: Session = Depends(get_session)) -> dict:
    current = getattr(request.state, "web_session", None)
    phones = db.scalars(select(Device).where(Device.user_id == user.id, Device.revoked_at.is_(None))
                         .order_by(Device.id))
    return {
        "web_sessions": [{"created_at": row.created_at.isoformat(), "last_seen_at": row.last_seen_at.isoformat(),
                          "user_agent": row.user_agent, "current": current is not None and row.id_hash == current.id_hash}
                         for row in sessions.live_sessions(db, user)],
        "devices": [{"id": device.id, "name": device.name, "created_at": device.created_at.isoformat(),
                     "last_seen_at": device.last_seen_at.isoformat() if device.last_seen_at else None,
                     "last_address": device.last_address,
                     "certificate_expires_at": (device.certificate_expires_at.isoformat()
                                                if device.certificate_expires_at else None)}
                    for device in phones],
    }


@router.delete("/devices/{device_id}", status_code=status.HTTP_204_NO_CONTENT,
               dependencies=[Depends(require_user), Depends(require_same_origin)])
def revoke_device(device_id: int, request: Request, user: AppUser = Depends(require_recent_totp),
                  db: Session = Depends(get_session)) -> Response:
    device = db.get(Device, device_id)
    if device is None or (device.user_id != user.id and user.role != "admin"):
        raise HTTPException(status_code=404, detail="Appareil introuvable.")
    devices.revoke_device(db, device, user, client_ip(request))
    return Response(status_code=status.HTTP_204_NO_CONTENT)


class SetupIn(BaseModel):
    username: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9._-]+$")
    display_name: str = Field(min_length=1, max_length=128)
    password: str = Field(min_length=1, max_length=256)


@router.get("/setup")
def read_setup(db: Session = Depends(get_session)) -> dict:
    """Public: whether the first-start screen should be shown (no user exists yet)."""
    return {"needed": service.setup_needed(db)}


@router.post("/setup", status_code=status.HTTP_201_CREATED, dependencies=[Depends(require_same_origin)])
def create_first_owner(payload: SetupIn, db: Session = Depends(get_session)) -> dict:
    """First start: create the owner (admin) and start TOTP enrolment; closed once any user exists."""
    try:
        uri = service.create_first_admin(db, payload.username, payload.display_name.strip(), payload.password)
    except service.AuthError as error:
        db.rollback()
        raise_auth(error)
    return {"otpauth_uri": uri}


@router.post("/invitations/{token}")
def accept_invitation(token: str, payload: PasswordIn, db: Session = Depends(get_session)) -> dict:
    try:
        return {"otpauth_uri": service.accept_invitation(db, token, payload.password)}
    except service.AuthError as error:
        raise_auth(error)


@router.post("/totp/start")
def start_totp(payload: CredentialsIn, request: Request, db: Session = Depends(get_session)) -> dict:
    """After an admin reset the TOTP: password again, then a new secret to scan."""
    try:
        user = service.check_password_only(db, payload.username, payload.password, client_ip(request))
        return {"otpauth_uri": service.start_totp_enrolment(db, user)}
    except service.AuthError as error:
        raise_auth(error)


@router.post("/totp/confirm")
def confirm_totp(payload: ConfirmIn, request: Request, db: Session = Depends(get_session)) -> dict:
    try:
        user = service.check_password_only(db, payload.username, payload.password, client_ip(request))
        return {"recovery_codes": service.confirm_totp(db, user, payload.code)}
    except service.AuthError as error:
        raise_auth(error)

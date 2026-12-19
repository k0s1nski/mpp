"""Enable Banking consent and connections (ADR 0020).

The bank sends the browser back to ``/api/banking/callback`` from its own site,
so the SameSite=Strict session cookie is absent there: the callback is public
and the one-time ``state`` (hashed, 30 minutes, single use) is what proves it.
Nothing returned here carries a session id, an account uid or an IBAN.
"""

from __future__ import annotations

import time
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

import services.banking.sync as sync
from api.settings import require_same_origin
from auth.dependency import require_recent_totp, require_role, require_user
from database.init_db import get_session
from jobs import background
from models.auth import AppUser
from models.schema import Account, BankConnection, Institution
from services.banking.enable_banking import EnableBankingError
from utils.logger import get_logger

router = APIRouter(prefix="/api/banking", tags=["banking"])
# Viewers read; members and admins link and unlink their banks.
require_writer = require_role("admin", "member")
public_router = APIRouter(prefix="/api/banking", tags=["banking"])
logger = get_logger(__name__)

LINKED = "/#/accounts?banque=liee"
REFUSED = "/#/accounts?banque=refusee"
FAILED = "/#/accounts?banque=erreur"


COUNTRIES = ("FR", "BE", "DE", "ES", "IE", "IT", "LT", "LU", "NL", "PT")
ASPSP_CACHE_SECONDS = 12 * 3600
_aspsp_cache: dict[str, tuple[float, list[dict]]] = {}


class ConnectIn(BaseModel):
    """Either a bank already linked once (``institution_id``, for a renewal) or one from Enable Banking's list."""

    institution_id: int | None = None
    aspsp_name: str | None = Field(default=None, min_length=1, max_length=120)
    country: str | None = Field(default=None, pattern=r"^[A-Z]{2}$")


def _refuse(code: str, status_code: int = 422) -> HTTPException:
    return HTTPException(status_code=status_code, detail={"code": code})


@router.get("/institutions")
def list_institutions(country: str = Query("FR", pattern=r"^[A-Z]{2}$"), db: Session = Depends(get_session)) -> dict:
    """Banks offered for ``country``: Enable Banking's own list when the app is configured, else the known ones."""
    cached = _aspsp_cache.get(country)
    if cached and time.monotonic() - cached[0] < ASPSP_CACHE_SECONDS:
        return {"countries": list(COUNTRIES), "source": "enable_banking", "banks": cached[1]}
    try:
        banks = [{"name": a.name, "country": a.country} for a in sync.make_client(db).aspsps(country)]
        banks.sort(key=lambda bank: bank["name"].casefold())
        _aspsp_cache[country] = (time.monotonic(), banks)
        return {"countries": list(COUNTRIES), "source": "enable_banking", "banks": banks}
    except EnableBankingError as error:
        rows = db.scalars(select(Institution).where(Institution.access == "enable_banking",
                                                    Institution.country == country).order_by(Institution.name))
        return {"countries": list(COUNTRIES), "source": "known", "error_code": error.code,
                "banks": [{"name": row.aspsp_name or row.name, "country": row.country} for row in rows]}


@router.post("/connect", dependencies=[Depends(require_same_origin), Depends(require_recent_totp)])
def connect(payload: ConnectIn, db: Session = Depends(get_session),
            user: AppUser = Depends(require_writer)) -> dict:
    try:
        client = sync.make_client(db)
        if payload.institution_id is not None:
            institution = db.get(Institution, payload.institution_id)
            if institution is None:
                raise _refuse("institution_not_found", 404)
        elif payload.aspsp_name and payload.country:
            institution = sync.institution_for(db, payload.aspsp_name.strip(), payload.country)
        else:
            raise _refuse("institution_not_found", 404)
        url = sync.start_consent(db, client, institution, user.id, sync.public_base_url(db))
    except sync.ConsentError as error:
        db.rollback()
        raise _refuse(error.code) from None
    except EnableBankingError as error:
        db.rollback()
        configuration = ("not_configured", "public_url_missing", "access_refused", "invalid_private_key", "rejected")
        raise _refuse(error.code, 422 if error.code in configuration else 503) from None
    db.commit()
    return {"url": url}


@public_router.get("/callback", include_in_schema=False)
def callback(state: str = Query(""), code: str | None = Query(None), error: str | None = Query(None),
             db: Session = Depends(get_session)) -> RedirectResponse:
    try:
        client = sync.make_client(db)
        sync.finish_consent(db, client, state, None if error else code)
    except sync.ConsentError as failure:
        db.commit()  # the state is spent either way
        logger.info("Bank consent callback refused: %s", failure.code)
        return RedirectResponse(REFUSED, status_code=status.HTTP_303_SEE_OTHER)
    except EnableBankingError as failure:
        db.rollback()
        logger.warning("Bank consent callback failed: %s", failure.code)
        return RedirectResponse(FAILED, status_code=status.HTTP_303_SEE_OTHER)
    db.commit()
    background.sync_banks()  # balances and 89 days of movements now, not at the next daily run (ADR 0025)
    return RedirectResponse(LINKED, status_code=status.HTTP_303_SEE_OTHER)


def _visible(db: Session, user: AppUser):
    statement = select(BankConnection).where(BankConnection.status != "pending").order_by(BankConnection.id)
    if user.role != "admin":
        statement = statement.where(BankConnection.owner_user_id == user.id)
    return statement


@router.get("/connections")
def list_connections(db: Session = Depends(get_session), user: AppUser = Depends(require_user)) -> list[dict]:
    now = datetime.now(timezone.utc)
    result = []
    for connection in db.scalars(_visible(db, user)):
        institution = db.get(Institution, connection.institution_id)
        accounts = db.scalars(select(Account).where(Account.bank_connection_id == connection.id).order_by(Account.name))
        result.append({
            "id": connection.id, "institution_id": institution.id, "institution": institution.name,
            "status": connection.status,
            "valid_until": connection.valid_until.isoformat() if connection.valid_until else None,
            "days_left": sync.consent_days_left(connection, now),
            "last_success_at": connection.last_success_at.isoformat() if connection.last_success_at else None,
            "last_error_code": connection.last_error_code,
            "accounts": [{"id": a.id, "name": a.name, "kind": a.kind, "iban_masked": a.iban_masked} for a in accounts],
        })
    return result


@router.delete("/connections/{connection_id}", status_code=status.HTTP_204_NO_CONTENT,
               dependencies=[Depends(require_same_origin)])
def delete_connection(connection_id: int, db: Session = Depends(get_session),
                      user: AppUser = Depends(require_writer)) -> Response:
    connection = db.scalars(_visible(db, user).where(BankConnection.id == connection_id)).first()
    if connection is None:
        raise _refuse("connection_not_found", 404)
    if connection.session_id:
        try:
            sync.make_client(db).delete_session(connection.session_id)
        except EnableBankingError as error:  # the consent ends at the bank anyway when it expires
            logger.warning("Closing a bank session failed: %s", error.code)
    connection.status, connection.session_id = "revoked", None
    # Accounts and their history stay; the owner can delete them or keep them as manual accounts.
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)

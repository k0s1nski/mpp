"""FastAPI dependencies: who is calling, what they may do, which accounts they see (ADR 0021)."""

from __future__ import annotations

from dataclasses import dataclass

from fastapi import Depends, HTTPException, Request
from sqlalchemy import Select, or_, select
from sqlalchemy.orm import Session

import config
from auth import devices, gateway, sessions
from auth.service import AuthError, spend_totp, verify_recent_totp
from database.init_db import get_session
from models.auth import AccountAccess, AppUser, Device
from models.schema import Account

_SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
# Viewers change nothing but their own login and their own assistant conversations (read-only tools, ADR 0028).
# The movement search only reads: it is a POST so that the words searched stay out of access logs (ADR 0030).
_VIEWER_WRITABLE = ("/api/auth/", "/api/assistant/conversations", "/api/cash-movements/search")
_STATUS = {
    "invalid": 401, "unauthenticated": 401, "locked": 429, "disabled": 403, "totp_not_enrolled": 403,
    "forbidden": 403, "totp_required": 403, "weak_password": 422, "invalid_role": 422,  # nosec B105  # HTTP status map
    "last_admin": 409, "username_taken": 409, "already_enrolled": 409, "admin_exists": 409,
    "totp_reused": 403, "console_only": 403, "pairing_closed": 409, "pairing_changed": 409,  # nosec B105  # HTTP status map
    "pairing_used": 409, "pairing_unavailable": 503, "invalid_proof": 401, "challenge_expired": 409, "too_early": 409,
}
_MESSAGES = {
    "invalid": "Identifiant, mot de passe ou code incorrect.",
    "unauthenticated": "Connexion requise.",
    "locked": "Trop d'essais : réessayez dans 15 minutes.",
    "disabled": "Ce compte est désactivé.",
    "totp_not_enrolled": "La double authentification doit être configurée.",
    "forbidden": "Action non autorisée pour votre rôle.",
    "totp_required": "Confirmez avec un code de votre application d'authentification.",
    "weak_password": "Le mot de passe doit faire au moins 12 caractères.",  # nosec B105  # UI message, not a password
    "invalid_role": "Rôle inconnu.",
    "last_admin": "Il doit rester au moins un administrateur actif.",
    "username_taken": "Cet identifiant est déjà utilisé.",
    "already_enrolled": "La double authentification est déjà configurée.",
    "admin_exists": "Un administrateur existe déjà.",
    "totp_reused": "Ce code a déjà servi : attendez le suivant.",  # nosec B105  # UI message, not a password
    "console_only": "Un téléphone ne s'ajoute que depuis l'adresse interne de l'application.",
    "pairing_closed": "Cet appairage est terminé ou expiré : recommencez.",
    "pairing_changed": "Le code affiché a changé : vérifiez-le à nouveau.",
    "pairing_used": "Ce QR code a déjà servi : créez-en un autre.",
    "pairing_unavailable": "L'ajout de téléphones n'est pas configuré sur ce serveur.",
    "invalid_proof": "Preuve refusée.",
    "challenge_expired": "Demande expirée : réessayez.",
    "too_early": "Le certificat n'est pas encore à renouveler.",
}


def auth_http_error(code: str) -> HTTPException:
    return HTTPException(status_code=_STATUS.get(code, 400),
                         detail={"code": code, "message": _MESSAGES.get(code, "Requête refusée.")})


def raise_auth(error: AuthError):
    raise auth_http_error(error.code) from None


def client_ip(request: Request) -> str | None:
    """The caller's address: the one the mobile gateway saw, else the proxies' (ADR 0031)."""
    return gateway.door(request).address


def is_https(request: Request) -> bool:
    """HTTPS directly, or reported by a trusted proxy (the edge nginx terminates TLS)."""
    if request.url.scheme == "https":
        return True
    trusted = request.client is not None and request.client.host in config.TRUSTED_PROXIES
    return trusted and request.headers.get("x-forwarded-proto", "").lower() == "https"


def bearer_token(request: Request) -> str | None:
    header = request.headers.get("authorization", "")
    scheme, _, value = header.partition(" ")
    if scheme.lower() != "bearer":
        return None
    return value.strip() or None


def require_user(request: Request, db: Session = Depends(get_session)) -> AppUser:
    """The signed-in user, by phone token (mobile gateway) or session cookie (web); 401 otherwise.

    A token is worth nothing outside the connection of the phone it was given to, and a cookie is worth
    nothing on the phones' door (ADR 0031).

    Viewers are read-only: any non-GET outside ``/api/auth/`` and their assistant conversations is refused here.
    """
    user = None
    here = gateway.door(request)
    raw_bearer = bearer_token(request)
    if raw_bearer or here.zone in gateway.MOBILE_ZONES:
        mobile = raw_bearer and here.zone in gateway.MOBILE_ZONES
        found = devices.load_access(db, raw_bearer, here.key_hash) if mobile else None
        if found:
            user, device = found
            request.state.auth_kind, request.state.device = "bearer", device
    else:
        web_session = sessions.load(db, request.cookies.get(sessions.COOKIE_NAME))
        if web_session is not None:
            user = web_session.user
            request.state.auth_kind, request.state.web_session = "cookie", web_session
    if user is None:
        raise auth_http_error("unauthenticated")
    if (user.role == "viewer" and request.method not in _SAFE_METHODS
            and not request.url.path.startswith(_VIEWER_WRITABLE)):
        raise auth_http_error("forbidden")
    return user


def require_role(*roles: str):
    def dependency(user: AppUser = Depends(require_user)) -> AppUser:
        if user.role not in roles:
            raise auth_http_error("forbidden")
        return user

    return dependency


def require_recent_totp(request: Request, user: AppUser = Depends(require_user),
                        db: Session = Depends(get_session)) -> AppUser:
    """Sensitive actions: TOTP verified in the last 5 minutes, or a fresh code in ``X-TOTP-Code``."""
    code = request.headers.get("x-totp-code")
    kind = getattr(request.state, "auth_kind", None)
    if kind == "cookie":
        try:
            verify_recent_totp(request.state.web_session, code)
        except AuthError as error:
            raise_auth(error)
        db.commit()
    else:
        raise auth_http_error("totp_required")
    return user


def require_console(request: Request, user: AppUser = Depends(require_user),
                    db: Session = Depends(get_session)) -> AppUser:
    """An admin signed in on the internal address (ADR 0031). A refusal is recorded and notified."""
    from services import intrusion

    if user.role != "admin" or getattr(request.state, "auth_kind", None) != "cookie":
        raise auth_http_error("forbidden")
    reason = gateway.console_refusal(request)
    if reason == "not_configured":
        raise auth_http_error("pairing_unavailable")
    if reason is not None:
        here = gateway.door(request)
        intrusion.record(db, here.address, "console_refused", here.zone)
        raise auth_http_error("console_only")
    return user


def require_console_code(request: Request, user: AppUser = Depends(require_console),
                         db: Session = Depends(get_session)) -> AppUser:
    """The internal address plus a TOTP code typed for this very action."""
    try:
        spend_totp(db, user, request.headers.get("x-totp-code"), client_ip(request))
    except AuthError as error:
        raise_auth(error)
    return user


def require_device(request: Request, db: Session = Depends(get_session)) -> Device:
    """An accepted phone, known by its certificate alone: it has not been unlocked."""
    here = gateway.door(request)
    device, allowed = devices.known_device(db, here.key_hash)
    if here.zone not in gateway.MOBILE_ZONES or not allowed:
        raise auth_http_error("unauthenticated")
    return device


def readable_accounts(session: Session, user: AppUser) -> Select:
    """Ids of the accounts ``user`` may read: every account for an admin, else owned or shared."""
    if user.role == "admin":
        return select(Account.id)
    shared = select(AccountAccess.account_id).where(AccountAccess.user_id == user.id)
    return select(Account.id).where(or_(Account.owner_user_id == user.id, Account.id.in_(shared)))


def writable_accounts(session: Session, user: AppUser) -> Select:
    if user.role == "admin":
        return select(Account.id)
    if user.role == "viewer":
        return select(Account.id).where(Account.id.is_(None))
    shared = select(AccountAccess.account_id).where(AccountAccess.user_id == user.id,
                                                    AccountAccess.permission == "write")
    return select(Account.id).where(or_(Account.owner_user_id == user.id, Account.id.in_(shared)))


@dataclass
class AccountScope:
    """The caller's accounts. ``readable`` / ``writable`` are None for an admin (every account)."""

    user: AppUser
    readable: set[int] | None
    writable: set[int] | None

    def can_read(self, account_id: int) -> bool:
        return self.readable is None or account_id in self.readable

    def check_read(self, account_id: int) -> None:
        if not self.can_read(account_id):
            raise HTTPException(status_code=404, detail="Compte introuvable.")

    def check_write(self, account_id: int) -> None:
        self.check_read(account_id)
        if self.writable is not None and account_id not in self.writable:
            raise auth_http_error("forbidden")


def account_scope(user: AppUser = Depends(require_user), db: Session = Depends(get_session)) -> AccountScope:
    if user.role == "admin":
        return AccountScope(user, None, None)
    return AccountScope(user, set(db.scalars(readable_accounts(db, user))),
                        set(db.scalars(writable_accounts(db, user))))

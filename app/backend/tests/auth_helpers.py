"""Shared helpers for tests that need an authenticated user (ADR 0021)."""

from __future__ import annotations

import pyotp

from models.auth import AppUser

ORIGIN = "http://testserver"
PASSWORD = "correct horse battery"


def as_owner(app):
    """Treat every request to ``app`` as the admin owner (routers mounted without login)."""
    from auth.dependency import require_user

    owner = AppUser(username="owner", display_name="owner", role="admin")
    app.dependency_overrides[require_user] = lambda: owner
    return app


def make_user(session_factory, username: str, role: str = "admin", *, now=None) -> str:
    """Create a fully enrolled user; returns their TOTP secret. The first call creates the admin."""
    from auth import service

    with session_factory() as db:
        if not service.active_admin_exists(db):
            uri, _ = service.create_admin(db, username, PASSWORD, now=now)
            return pyotp.parse_uri(uri).secret
        admin = db.query(AppUser).filter_by(role="admin").order_by(AppUser.id).first()
        token = service.invite_user(db, admin, username, username.title(), role, now=now)
        uri = service.accept_invitation(db, token, PASSWORD, now=now)
        secret = pyotp.parse_uri(uri).secret
        user = db.query(AppUser).filter_by(username=username).one()
        service.confirm_totp(db, user, pyotp.TOTP(secret).at(now) if now else pyotp.TOTP(secret).now(), now=now)
        return secret


def login(client, username: str, secret: str, *, at=None):
    code = pyotp.TOTP(secret).at(at) if at else pyotp.TOTP(secret).now()
    response = client.post("/api/auth/login", json={"username": username, "password": PASSWORD, "code": code})
    assert response.status_code == 200, response.text
    return response

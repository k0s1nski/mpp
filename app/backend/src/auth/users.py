"""Read helpers for users; never expose hashes, TOTP secrets or recovery codes."""

from __future__ import annotations

from sqlalchemy import select

from models.auth import AppUser


def get_by_username(session, username: str) -> AppUser | None:
    return session.scalars(select(AppUser).where(AppUser.username == username)).first()


def public_view(user: AppUser) -> dict:
    """The fields the API may return about a user."""
    return {
        "id": user.id,
        "username": user.username,
        "display_name": user.display_name,
        "role": user.role,
        "theme": user.theme,
        "totp_enrolled": user.totp_enrolled_at is not None,
        "disabled": user.disabled_at is not None,
        "created_at": user.created_at.isoformat() if user.created_at else None,
        "last_login_at": user.last_login_at.isoformat() if user.last_login_at else None,
    }


def list_users(session) -> list[dict]:
    return [public_view(user) for user in session.scalars(select(AppUser).order_by(AppUser.username))]

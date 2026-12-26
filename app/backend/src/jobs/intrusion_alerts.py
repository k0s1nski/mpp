"""Tell the administrators about refused attempts and bans (ADR 0031), outside the refused request."""

from __future__ import annotations

import datetime

from sqlalchemy import select

from database.init_db import SessionLocal
from jobs import background
from models.auth import AppUser
from services import intrusion
from services.notifications import notify


def notify_admins(key: str, kind: str, banned: bool, now: datetime.datetime) -> int:
    """Web Push to the admins, at most once per address, kind and day (and once more for a ban)."""
    title = "Adresse bannie" if banned else "Tentative d'accès refusée"
    dedupe = f"{key}:{kind}:{now.date().isoformat()}:{'ban' if banned else 'try'}"
    with SessionLocal() as session:
        admins = list(session.scalars(select(AppUser.id).where(AppUser.role == "admin", AppUser.disabled_at.is_(None))))
        sent = sum(notify(session, user_id, "intrusion", dedupe, title, intrusion.KIND_TEXT[kind],
                          "/#/settings?partie=compte") for user_id in admins)
        session.commit()
    return sent


def queue(key: str, kind: str, banned: bool, now: datetime.datetime) -> None:
    # A ban has its own key: it must not be dropped because an ordinary attempt is still waiting.
    background.submit(f"intrusion:{key}:{kind}:{banned}", lambda: notify_admins(key, kind, banned, now))


def install() -> None:
    intrusion.on_attempt(queue)

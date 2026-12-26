"""Phone and browser notifications after each scheduled run (ADR 0025).

Each notification goes once per user (``notification_sent``): a signal entering
a buy or sell zone, a bank access about to expire, a failed collection
(admins), the weekly digest (admins), a spending limit passed. Texts name an instrument or a bank,
never an amount.
"""

from __future__ import annotations

import json
from datetime import date, datetime, timezone

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from auth.dependency import readable_accounts
from models.auth import AppUser
from models.schema import (
    BankConnection,
    Institution,
    Instrument,
    JobExecution,
    NotificationSent,
    PushSubscription,
    Signal,
)
from utils.logger import get_logger

logger = get_logger(__name__)

CONSENT_STEPS = (14, 7, 3, 1)  # days left at which a renewal reminder goes
MAX_FAILURES = 5  # a subscription failing this many times in a row is dropped
ZONE_TEXT = {"buy_zone": "est entrée en zone d'achat", "sell_zone": "est entrée en zone de vente"}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def deliver(db: Session, user_id: int, title: str, body: str, url: str = "/") -> int:
    """Send to every device of the user now; returns how many accepted it."""
    from services import webpush

    payload = json.dumps({"title": title, "body": body, "url": url}).encode("utf-8")
    delivered = 0
    for subscription in list(db.scalars(select(PushSubscription).where(PushSubscription.user_id == user_id))):
        result = webpush.send(subscription.endpoint, subscription.p256dh, subscription.auth, payload)
        if result.ok:
            subscription.failures, subscription.last_sent_at = 0, _now()
            delivered += 1
        elif result.gone or subscription.failures + 1 >= MAX_FAILURES:
            db.delete(subscription)
        else:
            subscription.failures += 1
    db.flush()
    return delivered


def notify(db: Session, user_id: int, kind: str, key: str, title: str, body: str, url: str = "/") -> bool:
    """Send once: False when this user already got this notification."""
    if not db.scalar(select(PushSubscription.id).where(PushSubscription.user_id == user_id).limit(1)):
        return False  # no device: nothing recorded, so a device added later still gets the next one
    try:
        with db.begin_nested():
            db.add(NotificationSent(user_id=user_id, kind=kind, key=key[:120], sent_at=_now()))
    except IntegrityError:
        return False
    deliver(db, user_id, title, body, url)
    return True


def _subscribers(db: Session) -> list[AppUser]:
    with_devices = select(PushSubscription.user_id)
    return list(db.scalars(select(AppUser).where(AppUser.id.in_(with_devices), AppUser.disabled_at.is_(None))))


def signal_alerts(db: Session, today: date) -> int:
    from services.accounting import positions

    holders: dict[int, set[int]] = {}
    for position in positions(db, today):
        if position.quantity > 0:
            holders.setdefault(position.instrument_id, set()).add(position.account_id)
    sent = 0
    users = _subscribers(db)
    readable = {user.id: set(db.scalars(readable_accounts(db, user))) for user in users}
    for signal in db.scalars(select(Signal).where(Signal.date == today, Signal.status.in_(tuple(ZONE_TEXT)))):
        previous = db.scalar(select(Signal.status).where(Signal.instrument_id == signal.instrument_id,
                                                         Signal.date < today).order_by(Signal.date.desc()).limit(1))
        if previous == signal.status:
            continue  # still in the same zone: said already
        instrument = db.get(Instrument, signal.instrument_id)
        for user in users:
            if not holders.get(signal.instrument_id, set()) & readable[user.id]:
                continue
            sent += notify(db, user.id, "signal", f"{signal.instrument_id}:{today.isoformat()}:{signal.status}",
                           f"{instrument.symbol} {ZONE_TEXT[signal.status]}", instrument.name,
                           f"/#/holding/{instrument.id}")
    return sent


def consent_alerts(db: Session, now: datetime | None = None) -> int:
    from services.banking.sync import consent_days_left

    now = now or _now()
    admins = [user.id for user in db.scalars(select(AppUser).where(AppUser.role == "admin",
                                                                   AppUser.disabled_at.is_(None)))]
    sent = 0
    for connection in db.scalars(select(BankConnection).where(BankConnection.status.in_(("active", "expired")))):
        days = consent_days_left(connection, now)
        if connection.status == "expired" or (days is not None and days < 0):
            step, body = "expired", "L'accès a expiré : renouvelez-le pour retrouver soldes et mouvements."
        elif days is not None and days <= CONSENT_STEPS[0]:
            step = str(min(item for item in CONSENT_STEPS if item >= days))
            body = f"L'accès expire dans {days} jour{'s' if days > 1 else ''}. Renouvelez-le depuis Comptes."
        else:
            continue
        institution = db.get(Institution, connection.institution_id)
        until = connection.valid_until.date().isoformat() if connection.valid_until else "none"
        for user_id in [connection.owner_user_id] if connection.owner_user_id else admins:
            sent += notify(db, user_id, "consent", f"{connection.id}:{until}:{step}",
                           f"{institution.name if institution else 'Banque'} : accès à renouveler", body, "/#/accounts")
    return sent


def run_alerts(db: Session, execution: JobExecution | None) -> int:
    if execution is None or execution.status != "failed":
        return 0
    admins = db.scalars(select(AppUser.id).where(AppUser.role == "admin", AppUser.disabled_at.is_(None)))
    return sum(notify(db, user_id, "run_failed", str(execution.id), "La collecte a échoué",
                      "Aucune étape n'a abouti. Consultez le journal des exécutions.", "/#/settings?partie=donnees")
               for user_id in list(admins))


def digest_alert(db: Session) -> int:
    from services.explanations import latest_digest

    digest = latest_digest(db)
    if digest is None:
        return 0
    admins = db.scalars(select(AppUser.id).where(AppUser.role == "admin", AppUser.disabled_at.is_(None)))
    return sum(notify(db, user_id, "digest", digest["date"], "Le résumé de la semaine est prêt",
                      "Ouvrez Placements pour le lire.", "/#/portfolio") for user_id in list(admins))


def monthly_report_alert(db: Session, today: date) -> int:
    """Once per user and month, from the first run of the next month; no figure in the text (lock screen)."""
    from services.monthly_report import month_label, previous_month

    month = previous_month(today)
    key = month.isoformat()[:7]
    return sum(notify(db, user.id, "monthly_report", key, f"Votre bilan de {month_label(month)} est prêt",
                      "Patrimoine, revenus, dépenses et frais du mois.", f"/#/report?mois={key}")
               for user in _subscribers(db))


def budget_alerts(db: Session, today: date) -> int:
    """Once per user, category and month, when spending passes the limit they set (ADR 0030)."""
    from services.budget import overspent

    sent = 0
    for user in _subscribers(db):
        readable = None if user.role == "admin" else set(db.scalars(readable_accounts(db, user)))
        for line in overspent(db, user.id, today, readable):
            sent += notify(db, user.id, "budget", f"{line['category_id']}:{today.isoformat()[:7]}",
                           f"Plafond dépassé : {line['name']}", "Ouvrez Budget pour voir le détail du mois.", "/#/cashflow")
    return sent


def after_collection(execution_id: int | None, today: date | None = None) -> int:
    """Everything worth a notification after a scheduled run; failures here never fail the run."""
    from database.init_db import SessionLocal

    today = today or date.today()
    sent = 0
    with SessionLocal() as db:
        execution = db.get(JobExecution, execution_id) if execution_id else None
        for step in (lambda: signal_alerts(db, today), lambda: consent_alerts(db), lambda: run_alerts(db, execution),
                     lambda: digest_alert(db), lambda: monthly_report_alert(db, today),
                     lambda: budget_alerts(db, today)):
            try:
                sent += step()
                db.commit()
            except Exception:
                db.rollback()
                logger.exception("Notification step failed")
    return sent


__all__ = ["after_collection", "budget_alerts", "consent_alerts", "deliver", "digest_alert", "monthly_report_alert", "notify", "run_alerts", "signal_alerts"]

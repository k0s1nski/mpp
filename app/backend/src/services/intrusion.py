"""Refused attempts, bans and alerts (ADR 0031): the fail2ban of the phones' door.

Three failures within ten minutes ban an address for an hour, then a day, then
thirty days. The home networks and the edge proxy are never banned, because a
ban there would lock the owner out, but their attempts are recorded and
notified like the others. No secret, certificate or token is ever stored here.
"""

from __future__ import annotations

import datetime
import ipaddress

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError

import config
from auth import clock
from auth.gateway import in_networks, parse_address
from auth.service import _aware
from models.auth import AddressWatch, AppUser, Intrusion
from utils.logger import get_logger

logger = get_logger("intrusion")

THRESHOLD = 3
WINDOW = datetime.timedelta(minutes=10)
BAN_STEPS = (datetime.timedelta(hours=1), datetime.timedelta(days=1), datetime.timedelta(days=30))
# An address quiet for this long after its last ban starts again at the first step.
FORGIVEN_AFTER = datetime.timedelta(days=90)
KEEP = datetime.timedelta(days=365)
KIND_TEXT = {
    "no_certificate": "Connexion sans téléphone accepté",
    "bad_certificate": "Certificat étranger ou périmé",
    "revoked_device": "Téléphone révoqué",
    "bad_pairing_proof": "Faux appairage",
    "bad_unlock": "Déverrouillage refusé",
    "forbidden_route": "Demande interdite à l'application",
    "console_refused": "Appairage tenté hors de l'adresse interne",
    "login_failed": "Connexion web refusée",
}


def watch_key(address: str | None) -> str:
    """An IPv4 address, or the /64 of an IPv6 one: a single line owns a whole /64."""
    parsed = parse_address(address)
    if parsed is None:
        return "unknown"
    if parsed.version == 6:
        return str(ipaddress.ip_network((parsed, 64), strict=False))
    return str(parsed)


def exempt(address: str | None) -> bool:
    return parse_address(address) is None or in_networks(address, config.HOME_NETWORKS + config.EDGE_ADDRESSES)


def is_banned(session, address: str | None) -> bool:
    if exempt(address):
        return False
    watch = session.get(AddressWatch, watch_key(address))
    return watch is not None and watch.banned_until is not None and _aware(watch.banned_until) > clock.now()


def _count(session, key: str, kind: str, zone: str, now: datetime.datetime) -> None:
    hour = now.replace(minute=0, second=0, microsecond=0)
    same = select(Intrusion).where(Intrusion.address == key, Intrusion.kind == kind, Intrusion.zone == zone,
                                   Intrusion.hour == hour).with_for_update()
    row = session.scalars(same).first()
    if row is None:
        try:
            with session.begin_nested():
                session.add(Intrusion(address=key, kind=kind, zone=zone, hour=hour, first_at=now, last_at=now, count=1))
            return
        except IntegrityError:  # another request created it meanwhile
            row = session.scalars(same).one()
    row.count, row.last_at = row.count + 1, now


def _watch(session, key: str, now: datetime.datetime) -> AddressWatch:
    same = select(AddressWatch).where(AddressWatch.address == key).with_for_update()
    row = session.scalars(same).first()
    if row is None:
        try:
            with session.begin_nested():
                row = AddressWatch(address=key, window_start=now, failures=0, bans=0, updated_at=now)
                session.add(row)
        except IntegrityError:
            row = session.scalars(same).one()
    return row


def record(session, address: str | None, kind: str, zone: str) -> bool:
    """Write one refused attempt; True when it banned the address. Commits."""
    now, key = clock.now(), watch_key(address)
    _count(session, key, kind, zone, now)
    banned = False
    # Through the ingress controller the address may be a cluster node's: banning it would hit everyone.
    if zone != "web" and not exempt(address):
        watch = _watch(session, key, now)
        if now - _aware(watch.window_start) > WINDOW:
            watch.window_start, watch.failures = now, 0
        if watch.banned_until is not None and now - _aware(watch.banned_until) > FORGIVEN_AFTER:
            watch.bans = 0
        watch.failures += 1
        already = watch.banned_until is not None and _aware(watch.banned_until) > now
        if watch.failures >= THRESHOLD and not already:
            watch.banned_until = now + BAN_STEPS[min(watch.bans, len(BAN_STEPS) - 1)]
            watch.bans, watch.failures, banned = watch.bans + 1, 0, True
        watch.updated_at = now
    session.commit()
    # Fixed words and a parsed address only: a line an outside fail2ban can read and nobody can forge.
    logger.warning("intrusion kind=%s zone=%s address=%s banned=%s", kind, zone, key, str(banned).lower())
    _alert(key, kind, banned, now)
    return banned


def _alert(key: str, kind: str, banned: bool, now: datetime.datetime) -> None:
    from jobs import background

    background.submit(f"intrusion:{key}:{kind}", lambda: notify_admins(key, kind, banned, now))


def notify_admins(key: str, kind: str, banned: bool, now: datetime.datetime) -> int:
    """Web Push to the admins, at most once per address, kind and day (and once more for a ban)."""
    from database.init_db import SessionLocal
    from services.notifications import notify

    title = "Adresse bannie" if banned else "Tentative d'accès refusée"
    dedupe = f"{key}:{kind}:{now.date().isoformat()}:{'ban' if banned else 'try'}"
    with SessionLocal() as session:
        admins = list(session.scalars(select(AppUser.id).where(AppUser.role == "admin", AppUser.disabled_at.is_(None))))
        sent = sum(notify(session, user_id, "intrusion", dedupe, title, KIND_TEXT[kind], "/#/settings?partie=compte")
                   for user_id in admins)
        session.commit()
    return sent


def lift(session, address: str) -> bool:
    watch = session.get(AddressWatch, address)
    if watch is None or watch.banned_until is None:
        return False
    watch.banned_until, watch.failures = None, 0
    session.commit()
    return True


def recent(session, since: datetime.datetime, limit: int = 100) -> list[dict]:
    rows = session.scalars(select(Intrusion).where(Intrusion.last_at > since)
                           .order_by(Intrusion.last_at.desc(), Intrusion.id.desc()).limit(limit))
    return [{"id": row.id, "address": row.address, "kind": row.kind, "label": KIND_TEXT[row.kind], "zone": row.zone,
             "count": row.count, "first_at": _aware(row.first_at).isoformat(), "last_at": _aware(row.last_at).isoformat()}
            for row in rows]


def bans(session) -> list[dict]:
    rows = session.scalars(select(AddressWatch).where(AddressWatch.banned_until > clock.now())
                           .order_by(AddressWatch.banned_until.desc()))
    return [{"address": row.address, "until": _aware(row.banned_until).isoformat(), "times": row.bans} for row in rows]


def count_since(session, since: datetime.datetime) -> int:
    return session.scalar(select(func.coalesce(func.sum(Intrusion.count), 0)).where(Intrusion.last_at > since))


def purge(session, now: datetime.datetime) -> int:
    session.execute(delete(AddressWatch).where(AddressWatch.updated_at < now - KEEP))
    return session.execute(delete(Intrusion).where(Intrusion.last_at < now - KEEP)).rowcount

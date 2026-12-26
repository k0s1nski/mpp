"""What needs the owner now, in one list for the home page (ADR 0025).

Bank access to renew, statements not imported for a while, fund values
missing, a spending limit passed, signals to look at, and (admins) a failed or late collection. Each
item carries a code, a few words to show and the page that settles it; no
amount.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from auth.dependency import AccountScope, account_scope
from database.init_db import get_session
from models.schema import BankConnection, ImportBatch, Institution, Instrument, JobExecution, PriceDaily
from services import intrusion
from services.accounting import positions
from services.budget import overspent
from services.banking.sync import EXPIRY_WARNING_DAYS, consent_days_left
from services.holdings import signals

router = APIRouter(prefix="/api/todo", tags=["todo"])

IMPORT_REMINDER_DAYS = 30
# The daily run is at most a day old; past this the data is shown as late.
STALE_AFTER = timedelta(hours=30)
IMPORT_GROUPS = {
    "trade_republic": ("Trade Republic", ("trade_republic_csv",)),
    "amundi": ("Amundi", ("amundi_operations", "amundi_positions")),
}


def _today() -> date:
    return date.today()


def _aware(moment: datetime | None) -> datetime | None:
    if moment is not None and moment.tzinfo is None:
        return moment.replace(tzinfo=timezone.utc)
    return moment


def freshness(db: Session, now: datetime) -> dict:
    """When the data was last brought up to date by a full collection."""
    last = db.scalar(select(JobExecution).where(JobExecution.job == "daily_collection",
                                                JobExecution.status.in_(("success", "partial")))
                     .order_by(JobExecution.finished_at.desc()).limit(1))
    running = db.scalar(select(func.count()).where(JobExecution.status == "running")) > 0
    finished = _aware(last.finished_at) if last else None
    latest_price = db.scalar(select(func.max(PriceDaily.date)).join(Instrument).where(Instrument.kind == "share"))
    return {
        "collected_at": finished.isoformat() if finished else None,
        "status": last.status if last else None,
        "prices_until": latest_price.isoformat() if latest_price else None,
        "stale": finished is None or now - finished > STALE_AFTER,
        "running": running,
    }


def _bank_items(db: Session, scope: AccountScope, now: datetime) -> list[dict]:
    statement = select(BankConnection).where(BankConnection.status.in_(("active", "expired")))
    if scope.readable is not None:
        statement = statement.where(BankConnection.owner_user_id == scope.user.id)
    items = []
    for connection in db.scalars(statement):
        days = consent_days_left(connection, now)
        institution = db.get(Institution, connection.institution_id)
        name = institution.name if institution else "Banque"
        if connection.status == "expired" or (days is not None and days < 0):
            items.append({"code": "consent_expired", "severity": "alert", "title": f"Accès à {name} expiré",
                          "detail": "Soldes et mouvements ne sont plus mis à jour.", "href": "#/accounts",
                          "action": "Renouveler", "institution_id": connection.institution_id})
        elif days is not None and days <= EXPIRY_WARNING_DAYS:
            items.append({"code": "consent_expiring", "severity": "warn",
                          "title": f"Accès à {name} : {days} jour{'s' if days > 1 else ''} restant{'s' if days > 1 else ''}",
                          "detail": "Renouvelez-le pour garder la synchronisation.", "href": "#/accounts",
                          "action": "Renouveler", "institution_id": connection.institution_id})
    return items


def _import_items(db: Session, scope: AccountScope, now: datetime) -> list[dict]:
    items = []
    for key, (label, sources) in IMPORT_GROUPS.items():
        statement = select(func.max(ImportBatch.confirmed_at)).where(ImportBatch.source.in_(sources),
                                                                      ImportBatch.status == "confirmed")
        if scope.readable is not None:
            statement = statement.where(ImportBatch.user_id == scope.user.id)
        last = _aware(db.scalar(statement))
        if last is None:
            continue  # never imported: nothing to remind
        days = (now - last).days
        if days >= IMPORT_REMINDER_DAYS:
            items.append({"code": "import_due", "severity": "info", "title": f"Relevé {label} à importer",
                          "detail": f"Dernier import il y a {days} jours.", "href": "#/import", "action": "Importer",
                          "source": key})
    return items


def _position_items(db: Session, scope: AccountScope, today: date) -> list[dict]:
    items, seen = [], set()
    for position in positions(db, today, account_ids=scope.readable):
        if position.quantity <= 0 or not position.missing or position.instrument_id in seen:
            continue
        seen.add(position.instrument_id)
        if position.missing == "no_nav":
            items.append({"code": "nav_missing", "severity": "warn", "title": f"Valeur liquidative de {position.name}",
                          "detail": "Importez « Mes avoirs » Amundi ou saisissez la valeur.", "href": "#/import",
                          "action": "Importer", "instrument_id": position.instrument_id})
        else:
            items.append({"code": "price_missing", "severity": "info", "title": f"Cours de {position.symbol} attendu",
                          "detail": "Il arrive avec la prochaine collecte.",
                          "href": f"#/holding/{position.instrument_id}", "action": "Voir",
                          "instrument_id": position.instrument_id})
    return items


def _budget_items(db: Session, scope: AccountScope, today: date) -> list[dict]:
    return [{"code": "budget_exceeded", "severity": "warn", "title": f"Plafond dépassé : {line['name']}",
             "detail": "Les dépenses du mois sont au-dessus de la limite que vous avez fixée.", "href": "#/cashflow",
             "action": "Voir le budget", "category_id": line["category_id"]}
            for line in overspent(db, scope.user.id, today, scope.readable)]


def _signal_items(db: Session, scope: AccountScope, today: date) -> list[dict]:
    labels = {"buy_zone": "zone d'achat", "sell_zone": "zone de vente"}
    return [{"code": "signal", "severity": "info", "title": f"{item['symbol']} en {labels[item['status']]}",
             "detail": item["name"], "href": f"#/holding/{item['instrument_id']}", "action": "Examiner",
             "instrument_id": item["instrument_id"]}
            for item in signals(db, today, scope.readable) if item["status"] in labels]


def _intrusion_items(db: Session, now: datetime) -> list[dict]:
    """Refused attempts of the last 24 hours, for admins (ADR 0031)."""
    count = intrusion.count_since(db, now - timedelta(days=1))
    if not count:
        return []
    return [{"code": "intrusion", "severity": "alert",
             "title": f"{count} tentative{'s' if count > 1 else ''} d'accès refusée{'s' if count > 1 else ''}",
             "detail": "Au cours des dernières 24 heures.", "href": "#/settings?partie=compte", "action": "Voir"}]


@router.get("")
def todo(db: Session = Depends(get_session), scope: AccountScope = Depends(account_scope)) -> dict:
    now = datetime.now(timezone.utc)
    today = _today()
    fresh = freshness(db, now)
    items = _bank_items(db, scope, now) + _import_items(db, scope, now) + _position_items(db, scope, today)
    items += _budget_items(db, scope, today)
    if scope.readable is None:  # admins: the collection itself
        latest = db.scalar(select(JobExecution).where(JobExecution.job == "daily_collection")
                           .order_by(JobExecution.started_at.desc()).limit(1))
        if latest is not None and latest.status == "failed":
            items.append({"code": "collection_failed", "severity": "alert", "title": "La dernière collecte a échoué",
                          "detail": "Le journal des exécutions dit quelle étape.", "href": "#/settings?partie=donnees",
                          "action": "Voir le journal"})
        elif fresh["stale"] and not fresh["running"] and latest is not None:
            items.append({"code": "collection_late", "severity": "warn", "title": "Données en retard",
                          "detail": "La collecte du soir n'a pas tourné ; elle sera rattrapée au prochain passage.",
                          "href": "#/settings?partie=donnees", "action": "Voir le journal"})
        items += _intrusion_items(db, now)
    items += _signal_items(db, scope, today)
    order = {"alert": 0, "warn": 1, "info": 2}
    items.sort(key=lambda item: order[item["severity"]])
    return {"freshness": fresh, "items": items}

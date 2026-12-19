"""Enable Banking consent, account linking and the daily ``banks`` stage (ADR 0020, 0024).

Personal values (labels, counterparties, IBANs, session ids) only ever go into
encrypted columns. Runs record counts and codes; errors are codes.
"""

from __future__ import annotations

import hashlib
import re
import secrets
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from typing import Iterable

from sqlalchemy import func, select
from sqlalchemy.orm import Session

import config
from database.configuration import read_setting
from models.schema import Account, BalanceSnapshot, BankConnection, BankSyncRun, CashMovement, Institution
from security.crypto import blind_index, normalise
from services.banking.enable_banking import (
    Balance,
    BankTransaction,
    EnableBankingClient,
    EnableBankingError,
    RetryLater,
    SessionAccount,
    SessionExpired,
)
from services.categories import Categoriser, owner_of
from services.groups import default_group_id
from services.settings import read_secret
from utils.logger import get_logger

logger = get_logger(__name__)

CONSENT_DAYS = 90
EXPIRY_WARNING_DAYS = 14
PENDING_TTL = timedelta(minutes=30)
FIRST_SYNC_DAYS = 89  # PSD2 gives 90 days of history without the user present
OVERLAP_DAYS = 7  # late-booked rows are fetched again; the unique key drops duplicates
BALANCE_PREFERENCE = ("CLBD", "ITBD", "XPCD", "CLAV", "ITAV", "ITAV", "OTHR")
SOURCE = "enable_banking"


class ConsentError(RuntimeError):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(moment: datetime | None) -> datetime | None:
    if moment is not None and moment.tzinfo is None:
        return moment.replace(tzinfo=timezone.utc)
    return moment


def make_client(db: Session) -> EnableBankingClient:
    app_id = read_setting("ENABLE_BANKING_APP_ID") or config.ENABLE_BANKING_APP_ID
    key = read_secret("ENABLE_BANKING_PRIVATE_KEY")
    if not app_id or not key:
        raise EnableBankingError("not_configured")
    return EnableBankingClient(str(app_id), key.encode())


def public_base_url(db: Session) -> str:
    url = str(read_setting("PUBLIC_BASE_URL") or config.PUBLIC_BASE_URL or "").rstrip("/")
    if not url.startswith("https://"):
        raise EnableBankingError("public_url_missing")
    return url


def institution_for(db: Session, aspsp_name: str, country: str) -> Institution:
    """The institution for an Enable Banking bank, created the first time it is linked."""
    found = db.scalars(select(Institution).where(Institution.aspsp_name == aspsp_name,
                                                 Institution.country == country)).first()
    if found is not None:
        return found
    name = aspsp_name
    if db.scalar(select(Institution.id).where(Institution.name == name)) is not None:
        name = f"{aspsp_name} ({country})"
    institution = Institution(name=name, country=country, access="enable_banking", aspsp_name=aspsp_name)
    db.add(institution)
    db.flush()
    return institution


def _state_hash(state: str) -> str:
    return hashlib.sha256(state.encode()).hexdigest()


def start_consent(db: Session, client, institution: Institution, owner_user_id: int | None, base_url: str,
                  now: datetime | None = None) -> str:
    """Create a pending connection and return the bank's consent URL."""
    if institution.access != "enable_banking" or not institution.aspsp_name:
        raise ConsentError("not_a_bank")
    now = now or _now()
    state = secrets.token_urlsafe(32)
    connection = BankConnection(institution_id=institution.id, owner_user_id=owner_user_id, status="pending",
                                state_hash=_state_hash(state), created_at=now)
    db.add(connection)
    db.flush()
    return client.start_authorization(institution.aspsp_name, institution.country, f"{base_url}/api/banking/callback",
                                      state, now + timedelta(days=CONSENT_DAYS))


def finish_consent(db: Session, client, state: str, code: str | None, now: datetime | None = None) -> dict:
    now = now or _now()
    connection = db.scalars(select(BankConnection).where(BankConnection.state_hash == _state_hash(state or ""))).first()
    if connection is None or connection.status != "pending":
        raise ConsentError("unknown_state")
    connection.state_hash = None  # single use, whatever happens next
    if _aware(connection.created_at) < now - PENDING_TTL:
        connection.status, connection.last_error_code = "error", "consent_timeout"
        raise ConsentError("unknown_state")
    if not code:
        connection.status, connection.last_error_code = "error", "consent_refused"
        raise ConsentError("consent_refused")
    session_info = client.create_session(code)
    connection.session_id = session_info.session_id
    connection.valid_until = session_info.valid_until or now + timedelta(days=CONSENT_DAYS)
    connection.status, connection.last_error_code = "active", None
    return link_accounts(db, connection, session_info.accounts, owner_user_id=connection.owner_user_id)


# --- linking -------------------------------------------------------------------

def _clean_iban(iban: str | None) -> str | None:
    cleaned = re.sub(r"\s+", "", iban or "").upper()
    return cleaned or None


def mask_iban(iban: str) -> str:
    return f"{iban[:4]} •••• {iban[-4:]}"


def _unique_name(db: Session, wanted: str) -> str:
    name, counter = wanted, 2
    while db.scalar(select(Account.id).where(Account.name == name)) is not None:
        name, counter = f"{wanted} ({counter})", counter + 1
    return name


def _attach(account: Account, connection: BankConnection, uid: str) -> None:
    account.bank_connection_id = connection.id
    account.external_account_uid = uid
    account.balance_source = "reported"
    account.manual_balance = None
    account.institution_id = account.institution_id or connection.institution_id


def link_accounts(db: Session, connection: BankConnection, session_accounts: Iterable[SessionAccount],
                  owner_user_id: int | None) -> dict:
    """Match each bank account by IBAN blind index; else take over a manual pocket of a linked parent
    with the same name (so it is never counted twice); else create it."""
    institution = db.get(Institution, connection.institution_id)
    result = {"matched": 0, "created": 0, "merged": 0}
    ordered = sorted(session_accounts, key=lambda item: item.iban is None)  # parents (with an IBAN) first
    for item in ordered:
        iban = _clean_iban(item.iban)
        account = db.scalars(select(Account).where(Account.external_account_uid == item.uid)).first()
        if account is None and iban:
            account = db.scalars(select(Account).where(Account.iban_hash == blind_index(iban))).first()
        if account is not None:
            _attach(account, connection, item.uid)
            db.flush()
            result["matched"] += 1
            continue
        parents = select(Account.id).where(Account.bank_connection_id == connection.id)
        pockets = db.scalars(select(Account).where(Account.kind == "pocket", Account.balance_source == "manual",
                                                   Account.parent_account_id.in_(parents)))
        pocket = next((p for p in pockets if item.name and normalise(p.name) == normalise(item.name)), None)
        if pocket is not None:
            _attach(pocket, connection, item.uid)
            db.flush()
            result["merged"] += 1
            continue
        kind = "savings" if (item.cash_account_type or "").upper() == "SVGS" else "current"
        label = item.name or institution.name
        account = Account(name=_unique_name(db, f"{institution.name} · {label}" if item.name else label), kind=kind,
                          broker=institution.name, institution_id=institution.id, currency=item.currency or "EUR",
                          owner_user_id=owner_user_id, asset_group_id=default_group_id(db, kind))
        if iban:
            account.iban, account.iban_hash, account.iban_masked = iban, blind_index(iban), mask_iban(iban)
        _attach(account, connection, item.uid)
        db.add(account)
        db.flush()
        result["created"] += 1
    return result


# --- sync ------------------------------------------------------------------------

def _pick_balance(balances: list[Balance]) -> Balance | None:
    for wanted in BALANCE_PREFERENCE:
        for balance in balances:
            if balance.balance_type == wanted:
                return balance
    return balances[0] if balances else None


_KINDS = (
    (("prlv", "prelevement", "direct debit", "sepa dd"), "direct_debit"),
    (("vir", "virement", "transfer"), "transfer"),
    (("interet", "interest"), "interest"),
    (("frais", "commission", "cotisation", "fee"), "fee"),
    (("top-up", "top up", "rechargement"), "top_up"),
)


def _kind(row: BankTransaction) -> str:
    if row.mcc:
        return "card"
    words = normalise(row.label or "").replace("é", "e")
    for keys, kind in _KINDS:
        if any(re.search(rf"\b{re.escape(key)}", words) for key in keys):
            return kind
    return "other"


def _external_ids(rows: list[BankTransaction]) -> list[str]:
    """The bank's reference; without one, a hash of the row and its rank among identical rows."""
    seen: Counter = Counter()
    ids = []
    for row in rows:
        reference = row.entry_reference or row.transaction_id
        if reference:
            ids.append(str(reference)[:128])
            continue
        content = f"{row.booking_date}|{row.amount}|{row.currency}|{normalise(row.label or '')}"
        seen[content] += 1
        ids.append("h:" + hashlib.sha256(f"{content}|{seen[content]}".encode()).hexdigest()[:40])
    return ids


def _sync_account(db: Session, client, account: Account, today: date) -> tuple[int, int, date | None]:
    balance = _pick_balance(client.balances(account.external_account_uid))
    balance_date = None
    if balance is not None:
        balance_date = balance.reference_date or today
        snapshot = db.scalars(select(BalanceSnapshot).where(
            BalanceSnapshot.account_id == account.id, BalanceSnapshot.date == balance_date,
            BalanceSnapshot.source == SOURCE)).first()
        if snapshot is None:
            snapshot = BalanceSnapshot(account_id=account.id, date=balance_date, source=SOURCE)
            db.add(snapshot)
        snapshot.amount, snapshot.currency = balance.amount, balance.currency
    last = db.scalar(select(func.max(CashMovement.booking_date)).where(
        CashMovement.account_id == account.id, CashMovement.source == SOURCE))
    date_from = last - timedelta(days=OVERLAP_DAYS) if last else today - timedelta(days=FIRST_SYNC_DAYS)
    rows = [row for row in client.transactions(account.external_account_uid, date_from)
            if row.status == "booked" and row.booking_date is not None]
    ids = _external_ids(rows)
    known = set(db.scalars(select(CashMovement.external_id).where(
        CashMovement.account_id == account.id, CashMovement.source == SOURCE, CashMovement.external_id.in_(ids))))
    new = 0
    categoriser = Categoriser.load(db, owner_of(db, account))  # ADR 0025: categories on arrival
    for row, external_id in zip(rows, ids, strict=True):
        if external_id in known:
            continue
        label = row.label or "—"
        movement = CashMovement(
            account_id=account.id, booking_date=row.booking_date, value_date=row.value_date, amount=row.amount,
            currency=row.currency, label=label, label_hash=blind_index(label), counterparty=row.counterparty,
            counterparty_hash=blind_index(row.counterparty) if row.counterparty else None, reference=row.reference,
            mcc=(row.mcc or None) and str(row.mcc)[:4], kind=_kind(row), status="booked", source=SOURCE,
            external_id=external_id)
        categoriser.apply(movement)
        db.add(movement)
        known.add(external_id)
        new += 1
    # Movements stored before categories existed, or that no rule matched yet.
    for movement in db.scalars(select(CashMovement).where(CashMovement.account_id == account.id,
                                                          CashMovement.category_source.is_(None))):
        categoriser.apply(movement)
    db.flush()
    return new, len(rows) - new, balance_date


def consent_days_left(connection: BankConnection, now: datetime) -> int | None:
    until = _aware(connection.valid_until)
    return None if until is None else (until - now).days


def sync_connection(db: Session, client, connection: BankConnection, execution_id: int | None, today: date,
                    now: datetime | None = None) -> BankSyncRun:
    now = now or _now()
    run = BankSyncRun(execution_id=execution_id, bank_connection_id=connection.id, status="success", started_at=now,
                      accounts_updated=0, movements_new=0, movements_duplicate=0,
                      consent_days_left=consent_days_left(connection, now))
    accounts = list(db.scalars(select(Account).where(Account.bank_connection_id == connection.id,
                                                     Account.external_account_uid.is_not(None))))
    failures = 0
    if run.consent_days_left is not None and run.consent_days_left < 0:
        connection.status, connection.last_error_code = "expired", "consent_expired"
        run.status, run.error_code = "consent_expired", "consent_expired"
        accounts = []
    for account in accounts:
        try:
            with db.begin_nested():
                new, duplicate, balance_date = _sync_account(db, client, account, today)
        except SessionExpired:
            connection.status, connection.last_error_code = "expired", "consent_expired"
            run.status, run.error_code, run.http_status = "consent_expired", "consent_expired", 401
            break
        except RetryLater as error:
            failures += 1
            run.error_code, run.http_status = error.code, 429 if error.code == "rate_limited" else None
            continue
        except EnableBankingError as error:
            failures += 1
            run.error_code = error.code
            continue
        run.accounts_updated += 1
        run.movements_new += new
        run.movements_duplicate += duplicate
        run.balance_date = max(filter(None, (run.balance_date, balance_date)), default=None)
    if run.status == "success" and failures:
        if run.accounts_updated:
            run.status = "partial"
        else:
            run.status = "rate_limited" if run.error_code in ("rate_limited", "timeout", "network_error",
                                                              "unavailable") else "failed"
    if run.status in ("success", "partial"):
        connection.last_success_at = now
        connection.last_error_code = None if run.status == "success" else run.error_code
    elif run.status != "consent_expired":
        connection.last_error_code = run.error_code
    run.finished_at = _now()
    db.add(run)
    db.flush()
    logger.info("Bank sync of connection %s: %s, %s new movements", connection.id, run.status, run.movements_new)
    return run


def banks_stage(session: Session, _provider=None, _instrument_id=None, today: date | None = None, *,
                execution_id: int | None = None, now: datetime | None = None) -> dict:
    """Sync every active connection; one connection failing never stops the others."""
    now = now or _now()
    today = today or now.date()
    connections = list(session.scalars(select(BankConnection).where(BankConnection.status == "active")
                                       .order_by(BankConnection.id)))
    if not connections:
        return {"connections": 0}
    try:
        client = make_client(session)
    except EnableBankingError as error:
        return {"skipped": error.code}
    detail: dict = {"connections": len(connections), "movements_new": 0, "errors": {}, "warnings": []}
    for connection in connections:
        run = sync_connection(session, client, connection, execution_id, today, now)
        detail["movements_new"] += run.movements_new
        if run.status not in ("success", "partial"):
            detail["errors"][str(connection.id)] = run.status
        days = run.consent_days_left
        if run.status != "consent_expired" and days is not None and days <= EXPIRY_WARNING_DAYS:
            detail["warnings"].append({"connection_id": connection.id, "code": "consent_expiring", "days_left": days})
        session.commit()
    return detail

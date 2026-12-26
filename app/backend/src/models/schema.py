"""Application tables (spec §5.2). Positions and performance are computed, not stored."""

from __future__ import annotations

import datetime

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)

from database.init_db import Base
from security.columns import EncryptedText


def _now() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc)


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(value) for value in values)})"


INSTRUMENT_KINDS = ("share", "fund", "index")
ACCOUNT_KINDS = ("cto", "pea", "employee_savings", "current", "savings", "pocket")
GROUP_ROLES = ("cash", "savings", "investment", "retirement", "other")
BALANCE_SOURCES = ("computed", "reported", "manual")
EMPLOYEE_SAVINGS_PLANS = ("pee", "peg", "pereco")
TRANSACTION_KINDS = ("buy", "sell", "dividend", "fee", "deposit", "withdrawal", "transfer_in", "transfer_out")
# Employee savings contributions (Amundi operations).
TRANSACTION_ORIGINS = ("voluntary", "profit_sharing", "participation", "employer_match", "reinvested_dividend")
INSTITUTION_ACCESS = ("enable_banking", "csv_trade_republic", "xlsb_amundi", "manual")
IMPORT_SOURCES = ("trade_republic_csv", "amundi_operations", "amundi_positions")
IMPORT_STATUSES = ("previewed", "confirmed", "discarded", "failed", "reverted")
ISSUE_SEVERITIES = ("info", "warning", "error")
EVENT_KINDS = ("earnings", "ex_dividend", "dividend_payment")
SIGNAL_STATUSES = ("buy_zone", "sell_zone", "neutral")
EXPLANATION_SCOPES = ("holding", "digest")
NEWS_PROVIDERS = ("yahoo", "google_rss")
JOB_STATUSES = ("running", "succeeded", "failed")
BANK_CONNECTION_STATUSES = ("pending", "active", "expired", "revoked", "error")
CASH_MOVEMENT_KINDS = ("card", "transfer", "direct_debit", "interest", "fee", "top_up", "other")
CASH_MOVEMENT_SOURCES = ("enable_banking", "trade_republic_csv", "manual")
BALANCE_SNAPSHOT_SOURCES = ("enable_banking", "trade_republic_pdf", "manual")
EXECUTION_STATUSES = ("running", "success", "partial", "failed")
EXECUTION_TRIGGERS = ("schedule", "manual", "api")
CATEGORY_SOURCES = ("auto", "rule", "user")
BANK_SYNC_STATUSES = ("success", "partial", "failed", "consent_expired", "rate_limited")
ASSISTANT_ROLES = ("user", "assistant")
# "ok": the answer passed the number guard; "fallback": its text was discarded (ADR 0028).
ASSISTANT_OUTCOMES = ("ok", "fallback", "error")
ASSISTANT_ACTION_STATUSES = ("proposed", "confirmed", "cancelled", "failed")


class Instrument(Base):
    __tablename__ = "instrument"
    __table_args__ = (CheckConstraint(_in("kind", INSTRUMENT_KINDS), name="ck_instrument_kind"),)

    id = Column(Integer, primary_key=True)
    symbol = Column(String(32), nullable=False, unique=True)
    name = Column(String, nullable=False)
    isin = Column(String(12), nullable=True)
    exchange = Column(String(16), nullable=False, default="XPAR")
    currency = Column(String(3), nullable=False, default="EUR")
    sector = Column(String, nullable=True)
    industry = Column(String, nullable=True)
    kind = Column(String(16), nullable=False, default="share")
    tracks_instrument_id = Column(Integer, ForeignKey("instrument.id"), nullable=True)
    # Yearly ongoing charges (TER) of a fund or ETF, % of the amount held (fee analysis, ADR 0027).
    ongoing_charges_pct = Column(Numeric(6, 4), nullable=True)


class Institution(Base):
    """A bank or broker, and how its data reaches the app (ADR 0020)."""

    __tablename__ = "institution"
    __table_args__ = (CheckConstraint(_in("access", INSTITUTION_ACCESS), name="ck_institution_access"),)

    id = Column(Integer, primary_key=True)
    name = Column(String, nullable=False, unique=True)
    country = Column(String(2), nullable=False, default="FR")
    access = Column(String(24), nullable=False, default="manual")
    aspsp_name = Column(String, nullable=True)


class AssetGroup(Base):
    """An owner-defined grouping of accounts (what counts as cash, savings, ...)."""

    __tablename__ = "asset_group"
    __table_args__ = (CheckConstraint(_in("role", GROUP_ROLES), name="ck_asset_group_role"),)

    id = Column(Integer, primary_key=True)
    name = Column(String(60), nullable=False, unique=True)
    role = Column(String(16), nullable=False, default="other")
    in_net_worth = Column(Boolean, nullable=False, default=True)
    position = Column(Integer, nullable=False, default=0)
    color = Column(String(16), nullable=True)
    # Identifies a seeded group across renames, for the default mapping by account kind.
    seed_key = Column(String(24), nullable=True, unique=True)
    # Target share of net worth, 0 to 100 (allocation and rebalancing, ADR 0027).
    target_pct = Column(Numeric(5, 2), nullable=True)


class Account(Base):
    __tablename__ = "account"
    __table_args__ = (
        CheckConstraint(_in("kind", ACCOUNT_KINDS), name="ck_account_kind"),
        CheckConstraint("plan IS NULL OR " + _in("plan", EMPLOYEE_SAVINGS_PLANS), name="ck_account_plan"),
        CheckConstraint(_in("balance_source", BALANCE_SOURCES), name="ck_account_balance_source"),
    )

    id = Column(Integer, primary_key=True)
    name = Column(String, nullable=False, unique=True)
    kind = Column(String(24), nullable=False)
    broker = Column(String, nullable=False)
    owner_user_id = Column(Integer, ForeignKey("app_user.id", ondelete="SET NULL"), nullable=True, index=True)
    institution_id = Column(Integer, ForeignKey("institution.id"), nullable=True, index=True)
    plan = Column(String(8), nullable=True)
    currency = Column(String(3), nullable=False, default="EUR")
    iban = Column(EncryptedText("account.iban"), nullable=True)
    # HMAC blind index of the normalised IBAN: matches a bank account without decrypting.
    iban_hash = Column(String(64), nullable=True, unique=True)
    iban_masked = Column(String(40), nullable=True)
    opened_on = Column(Date, nullable=True)
    closed_on = Column(Date, nullable=True)
    asset_group_id = Column(Integer, ForeignKey("asset_group.id"), nullable=True, index=True)
    # A pocket carved out of a parent account: its balance is taken off the parent's in every total.
    parent_account_id = Column(Integer, ForeignKey("account.id"), nullable=True, index=True)
    balance_source = Column(String(16), nullable=False, default="computed")
    manual_balance = Column(Numeric(18, 2), nullable=True)
    bank_connection_id = Column(Integer, ForeignKey("bank_connection.id", ondelete="SET NULL"), nullable=True,
                                index=True)
    # Enable Banking account uid: opaque, tied to one consent; never shown or logged.
    external_account_uid = Column(String(128), nullable=True)


class Transaction(Base):
    __tablename__ = "transaction"
    __table_args__ = (
        CheckConstraint(_in("kind", TRANSACTION_KINDS), name="ck_transaction_kind"),
        CheckConstraint("origin IS NULL OR " + _in("origin", TRANSACTION_ORIGINS), name="ck_transaction_origin"),
        # Re-importing a file never duplicates a row; manual rows have no external id.
        UniqueConstraint("account_id", "source", "external_id", name="uq_transaction_external_id"),
    )

    id = Column(Integer, primary_key=True)
    account_id = Column(Integer, ForeignKey("account.id"), nullable=False, index=True)
    instrument_id = Column(Integer, ForeignKey("instrument.id"), nullable=True, index=True)
    kind = Column(String(16), nullable=False)
    date = Column(Date, nullable=False)
    quantity = Column(Numeric(24, 10), nullable=True)
    unit_price = Column(Numeric(18, 6), nullable=True)
    fees = Column(Numeric(18, 6), nullable=False, default=0)
    amount = Column(Numeric(18, 6), nullable=True)
    unlock_date = Column(Date, nullable=True)
    source = Column(String(32), nullable=False, default="manual")
    note = Column(EncryptedText("transaction.note"), nullable=True)
    origin = Column(String(24), nullable=True)
    # French TTF on buys, withholding on dividends.
    tax = Column(Numeric(18, 6), nullable=False, default=0)
    external_id = Column(String(128), nullable=True)
    import_batch_id = Column(Integer, ForeignKey("import_batch.id", ondelete="SET NULL"), nullable=True, index=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_now)


class PriceDaily(Base):
    __tablename__ = "price_daily"
    __table_args__ = (UniqueConstraint("instrument_id", "date", name="uq_price_daily_day"),)

    id = Column(Integer, primary_key=True)
    instrument_id = Column(Integer, ForeignKey("instrument.id"), nullable=False, index=True)
    date = Column(Date, nullable=False)
    open = Column(Float, nullable=False)
    high = Column(Float, nullable=False)
    low = Column(Float, nullable=False)
    close = Column(Float, nullable=False)
    adjusted_close = Column(Float, nullable=True)
    volume = Column(Integer, nullable=False, default=0)


class FundNav(Base):
    __tablename__ = "fund_nav"
    __table_args__ = (UniqueConstraint("instrument_id", "date", name="uq_fund_nav_day"),)

    id = Column(Integer, primary_key=True)
    instrument_id = Column(Integer, ForeignKey("instrument.id"), nullable=False, index=True)
    date = Column(Date, nullable=False)
    nav = Column(Numeric(18, 6), nullable=False)
    source = Column(String(16), nullable=False, default="manual")


class FundamentalSnapshot(Base):
    __tablename__ = "fundamental_snapshot"
    __table_args__ = (UniqueConstraint("instrument_id", "date", name="uq_fundamental_day"),)

    id = Column(Integer, primary_key=True)
    instrument_id = Column(Integer, ForeignKey("instrument.id"), nullable=False, index=True)
    date = Column(Date, nullable=False)
    pe = Column(Float, nullable=True)
    dividend_yield = Column(Float, nullable=True)
    high_52w = Column(Float, nullable=True)
    low_52w = Column(Float, nullable=True)
    market_cap = Column(Float, nullable=True)


class CorporateEvent(Base):
    __tablename__ = "corporate_event"
    __table_args__ = (
        UniqueConstraint("instrument_id", "kind", "date", name="uq_corporate_event"),
        CheckConstraint(_in("kind", EVENT_KINDS), name="ck_corporate_event_kind"),
    )

    id = Column(Integer, primary_key=True)
    instrument_id = Column(Integer, ForeignKey("instrument.id"), nullable=False, index=True)
    kind = Column(String(24), nullable=False)
    date = Column(Date, nullable=False)
    amount = Column(Float, nullable=True)


class HoldingRule(Base):
    __tablename__ = "holding_rule"

    id = Column(Integer, primary_key=True)
    instrument_id = Column(Integer, ForeignKey("instrument.id"), nullable=False, unique=True)
    target_weight_pct = Column(Float, nullable=True)
    buy_below = Column(Float, nullable=True)
    sell_above = Column(Float, nullable=True)
    stop = Column(Float, nullable=True)
    note = Column(Text, nullable=True)


class Signal(Base):
    __tablename__ = "signal"
    __table_args__ = (
        UniqueConstraint("instrument_id", "date", name="uq_signal_day"),
        CheckConstraint(_in("status", SIGNAL_STATUSES), name="ck_signal_status"),
    )

    id = Column(Integer, primary_key=True)
    instrument_id = Column(Integer, ForeignKey("instrument.id"), nullable=False, index=True)
    date = Column(Date, nullable=False)
    status = Column(String(16), nullable=False)
    score = Column(Integer, nullable=False)
    reasons = Column(JSON, nullable=False, default=list)


class Explanation(Base):
    __tablename__ = "explanation"
    __table_args__ = (CheckConstraint(_in("scope", EXPLANATION_SCOPES), name="ck_explanation_scope"),)

    id = Column(Integer, primary_key=True)
    scope = Column(String(16), nullable=False)
    instrument_id = Column(Integer, ForeignKey("instrument.id"), nullable=True, index=True)
    date = Column(Date, nullable=False)
    text = Column(Text, nullable=False)
    model = Column(String, nullable=False)
    input_hash = Column(String(64), nullable=False)


class NewsArticle(Base):
    __tablename__ = "news_article"
    __table_args__ = (CheckConstraint(_in("provider", NEWS_PROVIDERS), name="ck_news_provider"),)

    id = Column(Integer, primary_key=True)
    url = Column(String, nullable=False, unique=True)
    title = Column(String, nullable=False)
    source = Column(String, nullable=True)
    published_at = Column(DateTime(timezone=True), nullable=True)
    provider = Column(String(16), nullable=False)
    relevant = Column(Boolean, nullable=True)


class NewsArticleInstrument(Base):
    __tablename__ = "news_article_instrument"
    __table_args__ = (UniqueConstraint("article_id", "instrument_id", name="uq_news_article_instrument"),)

    id = Column(Integer, primary_key=True)
    article_id = Column(Integer, ForeignKey("news_article.id"), nullable=False, index=True)
    instrument_id = Column(Integer, ForeignKey("instrument.id"), nullable=False, index=True)


class JobRun(Base):
    __tablename__ = "job_run"
    __table_args__ = (CheckConstraint(_in("status", JOB_STATUSES), name="ck_job_run_status"),)

    id = Column(Integer, primary_key=True)
    job = Column(String(32), nullable=False)
    stage = Column(String(32), nullable=False)
    started_at = Column(DateTime(timezone=True), nullable=False, default=_now)
    finished_at = Column(DateTime(timezone=True), nullable=True)
    status = Column(String(16), nullable=False, default="running")
    detail = Column(JSON, nullable=False, default=dict)
    execution_id = Column(Integer, ForeignKey("job_execution.id", ondelete="SET NULL"), nullable=True, index=True)
    items_ok = Column(Integer, nullable=True)
    items_failed = Column(Integer, nullable=True)
    error_code = Column(String(48), nullable=True)


class ImportBatch(Base):
    """Import journal (ADR 0024). The file itself is never stored: name (encrypted), size, hash."""

    __tablename__ = "import_batch"
    __table_args__ = (
        CheckConstraint(_in("source", IMPORT_SOURCES), name="ck_import_batch_source"),
        CheckConstraint(_in("status", IMPORT_STATUSES), name="ck_import_batch_status"),
    )

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("app_user.id", ondelete="SET NULL"), nullable=True, index=True)
    source = Column(String(32), nullable=False)
    account_ids = Column(JSON, nullable=False, default=list)
    # Line type (cto, pea, pee...) -> account id, so the next import of this source is pre-filled (ADR 0025).
    mapping = Column(JSON, nullable=True)
    file_name = Column(EncryptedText("import_batch.file_name"), nullable=False)
    file_size = Column(Integer, nullable=False)
    file_sha256 = Column(String(64), nullable=False, index=True)
    period_start = Column(Date, nullable=True)
    period_end = Column(Date, nullable=True)
    status = Column(String(16), nullable=False, default="previewed")
    rows_total = Column(Integer, nullable=False, default=0)
    rows_created = Column(Integer, nullable=False, default=0)
    rows_duplicate = Column(Integer, nullable=False, default=0)
    rows_ignored = Column(Integer, nullable=False, default=0)
    rows_to_review = Column(Integer, nullable=False, default=0)
    rows_error = Column(Integer, nullable=False, default=0)
    duration_ms = Column(Integer, nullable=True)
    error_code = Column(String(48), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_now)
    confirmed_at = Column(DateTime(timezone=True), nullable=True)
    reverted_at = Column(DateTime(timezone=True), nullable=True)
    reverted_by = Column(Integer, ForeignKey("app_user.id", ondelete="SET NULL"), nullable=True)


class ImportIssue(Base):
    """A row of an import that needs a look: row number and code only, no personal value."""

    __tablename__ = "import_issue"
    __table_args__ = (CheckConstraint(_in("severity", ISSUE_SEVERITIES), name="ck_import_issue_severity"),)

    id = Column(Integer, primary_key=True)
    import_batch_id = Column(Integer, ForeignKey("import_batch.id", ondelete="CASCADE"), nullable=False, index=True)
    row_number = Column(Integer, nullable=False)
    code = Column(String(48), nullable=False)
    severity = Column(String(8), nullable=False, default="warning")
    resolved_at = Column(DateTime(timezone=True), nullable=True)
    resolved_by = Column(Integer, ForeignKey("app_user.id", ondelete="SET NULL"), nullable=True)


class EmployeeSavingsPosition(Base):
    """Amundi "Mes avoirs" snapshot: units per fund and unlock date, on a confirmed date."""

    __tablename__ = "employee_savings_position"
    __table_args__ = (
        UniqueConstraint("account_id", "instrument_id", "unlock_date", "as_of", name="uq_employee_savings_position"),
    )

    id = Column(Integer, primary_key=True)
    account_id = Column(Integer, ForeignKey("account.id"), nullable=False, index=True)
    instrument_id = Column(Integer, ForeignKey("instrument.id"), nullable=False, index=True)
    unlock_date = Column(Date, nullable=True)
    units = Column(Numeric(24, 6), nullable=False)
    nav = Column(Numeric(18, 6), nullable=False)
    as_of = Column(Date, nullable=False)
    import_batch_id = Column(Integer, ForeignKey("import_batch.id", ondelete="CASCADE"), nullable=False, index=True)


class BankConnection(Base):
    """One Enable Banking consent (ADR 0020). The session id is encrypted with the data key."""

    __tablename__ = "bank_connection"
    __table_args__ = (CheckConstraint(_in("status", BANK_CONNECTION_STATUSES), name="ck_bank_connection_status"),)

    id = Column(Integer, primary_key=True)
    institution_id = Column(Integer, ForeignKey("institution.id"), nullable=False, index=True)
    owner_user_id = Column(Integer, ForeignKey("app_user.id", ondelete="SET NULL"), nullable=True, index=True)
    session_id = Column(EncryptedText("bank_connection.session_id"), nullable=True)
    # SHA-256 of the one-time state sent to the bank while the consent is pending.
    state_hash = Column(String(64), nullable=True, unique=True)
    valid_until = Column(DateTime(timezone=True), nullable=True)
    status = Column(String(16), nullable=False, default="pending")
    last_success_at = Column(DateTime(timezone=True), nullable=True)
    last_error_code = Column(String(48), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_now)


class Category(Base):
    __tablename__ = "category"
    __table_args__ = (UniqueConstraint("seed_key", name="uq_category_seed_key"),)

    id = Column(Integer, primary_key=True)
    name = Column(String(60), nullable=False)
    parent_id = Column(Integer, ForeignKey("category.id"), nullable=True)
    # Own-account transfers: left out of spending.
    is_transfer = Column(Boolean, nullable=False, default=False)
    # Built-in categories (ADR 0025): the keyword and card-code rules find them by this key.
    seed_key = Column(String(24), nullable=True)
    position = Column(Integer, nullable=False, default=0)


class CategoryRule(Base):
    """A category learned from the owner's choice, for every movement with the same counterparty (ADR 0025)."""

    __tablename__ = "category_rule"
    __table_args__ = (UniqueConstraint("owner_user_id", "match_hash", name="uq_category_rule_match"),)

    id = Column(Integer, primary_key=True)
    owner_user_id = Column(Integer, ForeignKey("app_user.id", ondelete="CASCADE"), nullable=False, index=True)
    # Blind index of the counterparty, or of the label when the bank sends no counterparty.
    match_hash = Column(String(64), nullable=False)
    category_id = Column(Integer, ForeignKey("category.id", ondelete="CASCADE"), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_now)


class CategoryLimit(Base):
    """The most a user wants to spend in a category each month (ADR 0030)."""

    __tablename__ = "category_limit"
    __table_args__ = (UniqueConstraint("user_id", "category_id", name="uq_category_limit_user_category"),)

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("app_user.id", ondelete="CASCADE"), nullable=False)
    category_id = Column(Integer, ForeignKey("category.id", ondelete="CASCADE"), nullable=False)
    amount = Column(Numeric(18, 2), nullable=False)


class CashMovement(Base):
    """Bank and card movements that are not securities trades (ADR 0020)."""

    __tablename__ = "cash_movement"
    __table_args__ = (
        CheckConstraint(_in("kind", CASH_MOVEMENT_KINDS), name="ck_cash_movement_kind"),
        CheckConstraint(_in("source", CASH_MOVEMENT_SOURCES), name="ck_cash_movement_source"),
        UniqueConstraint("account_id", "source", "external_id", name="uq_cash_movement_external_id"),
        CheckConstraint(_in("category_source", CATEGORY_SOURCES), name="ck_cash_movement_category_source"),
    )

    id = Column(Integer, primary_key=True)
    account_id = Column(Integer, ForeignKey("account.id"), nullable=False, index=True)
    booking_date = Column(Date, nullable=False, index=True)
    value_date = Column(Date, nullable=True)
    amount = Column(Numeric(18, 2), nullable=False)
    currency = Column(String(3), nullable=False, default="EUR")
    original_amount = Column(Numeric(18, 2), nullable=True)
    original_currency = Column(String(3), nullable=True)
    label = Column(EncryptedText("cash_movement.label"), nullable=False)
    label_hash = Column(String(64), nullable=False, index=True)
    counterparty = Column(EncryptedText("cash_movement.counterparty"), nullable=True)
    counterparty_hash = Column(String(64), nullable=True, index=True)
    reference = Column(EncryptedText("cash_movement.reference"), nullable=True)
    mcc = Column(String(4), nullable=True)
    category_id = Column(Integer, ForeignKey("category.id", ondelete="SET NULL"), nullable=True, index=True)
    # auto: keyword or card code; rule: learned from the owner; user: chosen by hand (never overwritten).
    category_source = Column(String(8), nullable=True)
    kind = Column(String(16), nullable=False, default="other")
    status = Column(String(8), nullable=False, default="booked")
    source = Column(String(32), nullable=False)
    external_id = Column(String(128), nullable=False)
    import_batch_id = Column(Integer, ForeignKey("import_batch.id", ondelete="SET NULL"), nullable=True, index=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_now)


class BalanceSnapshot(Base):
    """A balance as the bank reports it, to check the computed one."""

    __tablename__ = "balance_snapshot"
    __table_args__ = (
        CheckConstraint(_in("source", BALANCE_SNAPSHOT_SOURCES), name="ck_balance_snapshot_source"),
        UniqueConstraint("account_id", "date", "source", name="uq_balance_snapshot_day"),
    )

    id = Column(Integer, primary_key=True)
    account_id = Column(Integer, ForeignKey("account.id"), nullable=False, index=True)
    date = Column(Date, nullable=False)
    amount = Column(Numeric(18, 2), nullable=False)
    currency = Column(String(3), nullable=False, default="EUR")
    source = Column(String(24), nullable=False)


class JobExecution(Base):
    """One run of a job, grouping its stage runs (ADR 0024). ``summary`` holds counts, no personal value."""

    __tablename__ = "job_execution"
    __table_args__ = (
        CheckConstraint(_in("status", EXECUTION_STATUSES), name="ck_job_execution_status"),
        CheckConstraint(_in("trigger", EXECUTION_TRIGGERS), name="ck_job_execution_trigger"),
    )

    id = Column(Integer, primary_key=True)
    job = Column(String(32), nullable=False)
    trigger = Column(String(16), nullable=False, default="schedule")
    user_id = Column(Integer, ForeignKey("app_user.id", ondelete="SET NULL"), nullable=True)
    started_at = Column(DateTime(timezone=True), nullable=False, default=_now)
    finished_at = Column(DateTime(timezone=True), nullable=True)
    status = Column(String(16), nullable=False, default="running")
    summary = Column(JSON, nullable=False, default=dict)


class BankSyncRun(Base):
    """One bank connection synced by one execution: counts and codes, never a response body."""

    __tablename__ = "bank_sync_run"
    __table_args__ = (CheckConstraint(_in("status", BANK_SYNC_STATUSES), name="ck_bank_sync_run_status"),)

    id = Column(Integer, primary_key=True)
    execution_id = Column(Integer, ForeignKey("job_execution.id", ondelete="CASCADE"), nullable=True, index=True)
    bank_connection_id = Column(Integer, ForeignKey("bank_connection.id", ondelete="CASCADE"), nullable=False,
                                index=True)
    status = Column(String(16), nullable=False)
    accounts_updated = Column(Integer, nullable=False, default=0)
    movements_new = Column(Integer, nullable=False, default=0)
    movements_duplicate = Column(Integer, nullable=False, default=0)
    balance_date = Column(Date, nullable=True)
    http_status = Column(Integer, nullable=True)
    error_code = Column(String(48), nullable=True)
    consent_days_left = Column(Integer, nullable=True)
    started_at = Column(DateTime(timezone=True), nullable=False, default=_now)
    finished_at = Column(DateTime(timezone=True), nullable=True)


class PushSubscription(Base):
    """A browser or phone that accepted notifications (ADR 0025). The endpoint and keys are encrypted."""

    __tablename__ = "push_subscription"
    __table_args__ = (UniqueConstraint("endpoint_hash", name="uq_push_subscription_endpoint"),)

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("app_user.id", ondelete="CASCADE"), nullable=False, index=True)
    endpoint = Column(EncryptedText("push_subscription.endpoint"), nullable=False)
    endpoint_hash = Column(String(64), nullable=False)
    p256dh = Column(EncryptedText("push_subscription.p256dh"), nullable=False)
    auth = Column(EncryptedText("push_subscription.auth"), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_now)
    last_sent_at = Column(DateTime(timezone=True), nullable=True)
    failures = Column(Integer, nullable=False, default=0)


class NotificationSent(Base):
    """Each notification once per user: kind plus a key such as the instrument and day."""

    __tablename__ = "notification_sent"
    __table_args__ = (UniqueConstraint("user_id", "kind", "key", name="uq_notification_sent"),)

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("app_user.id", ondelete="CASCADE"), nullable=False)
    kind = Column(String(32), nullable=False)
    key = Column(String(120), nullable=False)
    sent_at = Column(DateTime(timezone=True), nullable=False, default=_now)


class AssistantConversation(Base):
    """One user's conversation with the assistant (ADR 0028); purged after ASSISTANT_RETENTION_DAYS idle."""

    __tablename__ = "assistant_conversation"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("app_user.id", ondelete="CASCADE"), nullable=False, index=True)
    title = Column(EncryptedText("assistant_conversation.title"), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_now)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=_now, index=True)


class AssistantMessage(Base):
    """A question or an answer. The text is encrypted; ``tools`` holds tool names only, never their results."""

    __tablename__ = "assistant_message"
    __table_args__ = (
        CheckConstraint(_in("role", ASSISTANT_ROLES), name="ck_assistant_message_role"),
        CheckConstraint(_in("outcome", ASSISTANT_OUTCOMES), name="ck_assistant_message_outcome"),
    )

    id = Column(Integer, primary_key=True)
    conversation_id = Column(Integer, ForeignKey("assistant_conversation.id", ondelete="CASCADE"), nullable=False, index=True)
    role = Column(String(16), nullable=False)
    content = Column(EncryptedText("assistant_message.content"), nullable=False)
    tools = Column(JSON, nullable=True)
    outcome = Column(String(16), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_now)


class AssistantAction(Base):
    """A change the assistant proposed (ADR 0028, phase 2); nothing is written until its user confirms it.

    ``payload`` holds the validated arguments of the matching route and ``summary`` the sentence shown
    on the card; both encrypted. ``result`` is the confirmation or the route's refusal, in French.
    """

    __tablename__ = "assistant_action"
    __table_args__ = (CheckConstraint(_in("status", ASSISTANT_ACTION_STATUSES), name="ck_assistant_action_status"),)

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("app_user.id", ondelete="CASCADE"), nullable=False, index=True)
    conversation_id = Column(Integer, ForeignKey("assistant_conversation.id", ondelete="CASCADE"), nullable=False, index=True)
    message_id = Column(Integer, ForeignKey("assistant_message.id", ondelete="CASCADE"), nullable=True, index=True)
    tool = Column(String(40), nullable=False)
    payload = Column(EncryptedText("assistant_action.payload"), nullable=False)
    summary = Column(EncryptedText("assistant_action.summary"), nullable=False)
    status = Column(String(16), nullable=False, default="proposed")
    result = Column(EncryptedText("assistant_action.result"), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_now)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    decided_at = Column(DateTime(timezone=True), nullable=True)

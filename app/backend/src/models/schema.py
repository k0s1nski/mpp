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
ACCOUNT_KINDS = ("cto", "employee_savings")
TRANSACTION_KINDS = ("buy", "sell", "dividend", "fee", "deposit", "withdrawal")
EVENT_KINDS = ("earnings", "ex_dividend", "dividend_payment")
SIGNAL_STATUSES = ("buy_zone", "sell_zone", "neutral")
EXPLANATION_SCOPES = ("holding", "digest")
NEWS_PROVIDERS = ("yahoo", "google_rss")
JOB_STATUSES = ("running", "succeeded", "failed")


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


class Account(Base):
    __tablename__ = "account"
    __table_args__ = (CheckConstraint(_in("kind", ACCOUNT_KINDS), name="ck_account_kind"),)

    id = Column(Integer, primary_key=True)
    name = Column(String, nullable=False, unique=True)
    kind = Column(String(24), nullable=False)
    broker = Column(String, nullable=False)
    owner_user_id = Column(Integer, ForeignKey("app_user.id", ondelete="SET NULL"), nullable=True, index=True)


class Transaction(Base):
    __tablename__ = "transaction"
    __table_args__ = (CheckConstraint(_in("kind", TRANSACTION_KINDS), name="ck_transaction_kind"),)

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

from sqlalchemy import Column, Integer, String, ForeignKey, Date, DateTime, Float, UniqueConstraint, Boolean, Text, JSON, Numeric
from sqlalchemy import CheckConstraint
from sqlalchemy.orm import relationship
from database.init_db import Base
from pydantic import BaseModel, Field, HttpUrl
import datetime

MARKETAUX_INDUSTRIES = (
    "Technology",
    "Industrials",
    "N/A",
    "Consumer Cyclical",
    "Healthcare",
    "Communication Services",
    "Financial Services",
    "Consumer Defensive",
    "Basic Materials",
    "Real Estate",
    "Energy",
    "Utilities",
    "Financial",
    "Services",
    "Consumer Goods",
    "Industrial Goods",
)

class StockDailyPrice(BaseModel):
    date: datetime.date = Field(..., description="Date of the stock price")
    open: float = Field(..., description="Opening price")
    high: float = Field(..., description="Highest price")
    low: float = Field(..., description="Lowest price")
    close: float = Field(..., description="Closing price")
    volume: int = Field(..., description="Trading volume")

class Stock(Base):
    __tablename__ = 'stocks'

    id = Column(Integer, primary_key=True)
    name = Column(String, nullable=False)
    ticker = Column(String, nullable=False, default="")
    exchange = Column(String, nullable=False, default="UNKNOWN")
    market = Column(String, nullable=True)
    country = Column(String(2), nullable=True)
    currency = Column(String(3), nullable=False, default="USD")
    company_name = Column(String, nullable=True)
    sector = Column(String, nullable=True)
    industry = Column(String, nullable=True)
    industries = Column(JSON, nullable=False, default=list)
    is_active = Column(Boolean, nullable=False, default=True)
    external_id = Column(String, nullable=True)
    description = Column(String)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.datetime.now(datetime.timezone.utc))
    updated_at = Column(DateTime(timezone=True), default=lambda: datetime.datetime.now(datetime.timezone.utc), onupdate=lambda: datetime.datetime.now(datetime.timezone.utc))
    volume = Column(Float, nullable=True)
    advice = Column(String, nullable=True)

    stock_values = relationship("StockValue", back_populates="stock")
    purchase_lots = relationship("PurchaseLot", back_populates="stock")
    stock_news = relationship("StockNews", back_populates="stock")
    stock_resumes = relationship("StockResume", back_populates="stock")
    analysis_runs = relationship("AnalysisRun", back_populates="stock")
    __table_args__ = (
        UniqueConstraint('ticker', 'exchange', 'currency', name='uix_stock_ticker_exchange_currency'),
        CheckConstraint(
            "country IS NULL OR (length(country)=2 AND country GLOB '[A-Z][A-Z]')",
            name='ck_stock_country_sqlite',
        ).ddl_if(dialect='sqlite'),
        CheckConstraint(
            "country IS NULL OR country ~ '^[A-Z]{2}$'",
            name='ck_stock_country_postgresql',
        ).ddl_if(dialect='postgresql'),
    )

class AnalysisRun(Base):
    __tablename__ = 'analysis_runs'
    __table_args__ = (
        UniqueConstraint('stock_id', 'analysis_as_of', 'input_snapshot_hash', 'report_version', name='uix_analysis_run_snapshot'),
    )

    id = Column(Integer, primary_key=True)
    stock_id = Column(Integer, ForeignKey('stocks.id'), nullable=False)
    analysis_as_of = Column(Date, nullable=False)
    window_start = Column(Date, nullable=False)
    window_end = Column(Date, nullable=False)
    signal = Column(String, nullable=False)
    confidence = Column(Float, nullable=False)
    uncertainty = Column(Float, nullable=False)
    status = Column(String, nullable=False, default='pending')
    input_snapshot_hash = Column(String, nullable=False)
    report_version = Column(String, nullable=False, default='v1')
    explanation = Column(String, nullable=True)
    risk_factors = Column(String, nullable=True)
    missing_data_warnings = Column(String, nullable=True)
    provider_metadata = Column(String, nullable=True)
    generated_at = Column(DateTime(timezone=True), default=lambda: datetime.datetime.now(datetime.timezone.utc))

    stock = relationship("Stock", back_populates="analysis_runs")

class StockResume(Base):
    __tablename__ = 'stock_resumes'
    __table_args__ = (UniqueConstraint('stock_id', 'date', name='uix_stock_date'),)

    id = Column(Integer, primary_key=True)
    stock_id = Column(Integer, ForeignKey('stocks.id'), nullable=False)
    resume = Column(String, nullable=False)
    date = Column(Date, nullable=False)

    stock = relationship("Stock", back_populates="stock_resumes")

class StockValue(Base):
    __tablename__ = 'stock_values'
    __table_args__ = (
        UniqueConstraint('stock_id', 'date', 'provider', name='uix_stock_value_date_provider'),
    )

    id = Column(Integer, primary_key=True)
    stock_id = Column(Integer, ForeignKey('stocks.id'), nullable=False)
    date = Column(Date, nullable=False)
    open = Column(Float, nullable=False)
    high = Column(Float, nullable=False)
    low = Column(Float, nullable=False)
    close = Column(Float, nullable=False)
    adjusted_close = Column(Float, nullable=True)
    volume = Column(Integer, nullable=False)
    currency = Column(String(3), nullable=False, default="USD")
    provider = Column(String, nullable=False, default="unknown")
    source_revision = Column(String, nullable=True)
    quality_status = Column(String, nullable=True)
    ingested_at = Column(DateTime(timezone=True), default=lambda: datetime.datetime.now(datetime.timezone.utc))

    stock = relationship("Stock", back_populates="stock_values")


class PurchaseLot(Base):
    __tablename__ = "purchase_lots"

    id = Column(Integer, primary_key=True)
    stock_id = Column(Integer, ForeignKey("stocks.id"), nullable=False, index=True)
    purchase_date = Column(Date, nullable=False)
    purchase_price = Column(Numeric(18, 6), nullable=False)
    quantity = Column(Numeric(24, 10), nullable=False)
    created_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.datetime.now(datetime.timezone.utc),
        nullable=False,
    )
    updated_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.datetime.now(datetime.timezone.utc),
        onupdate=lambda: datetime.datetime.now(datetime.timezone.utc),
        nullable=False,
    )

    stock = relationship("Stock", back_populates="purchase_lots")
    __table_args__ = (
        CheckConstraint("purchase_price > 0", name="ck_purchase_lot_positive_price"),
        CheckConstraint("quantity > 0", name="ck_purchase_lot_positive_quantity"),
    )

class StockNews(Base):
    __tablename__ = 'stock_news'
    __table_args__ = (UniqueConstraint('stock_id', 'date', 'title', name='uix_stock_news_date_title'),)

    id = Column(Integer, primary_key=True)
    stock_id = Column(Integer, ForeignKey('stocks.id'), nullable=False)
    title = Column(String, nullable=True)
    resume = Column(String, nullable=False)
    date = Column(Date, nullable=False)

    stock = relationship("Stock", back_populates="stock_news")


class NewsArticle(Base):
    __tablename__ = 'news_articles'
    __table_args__ = (
        UniqueConstraint('provider', 'provider_article_id', name='uix_news_provider_article_id'),
        UniqueConstraint('provider', 'canonical_url', name='uix_news_provider_url'),
        UniqueConstraint('provider', 'content_hash', name='uix_news_provider_content_hash'),
    )

    id = Column(Integer, primary_key=True)
    provider = Column(String, nullable=False, default='marketaux')
    provider_article_id = Column(String, nullable=True)
    canonical_url = Column(String, nullable=True)
    content_hash = Column(String, nullable=False)
    title = Column(String, nullable=True)
    description = Column(Text, nullable=True)
    snippet = Column(Text, nullable=True)
    image_url = Column(String, nullable=True)
    source_name = Column(String, nullable=True)
    source_domain = Column(String, nullable=True)
    published_at = Column(DateTime(timezone=True), nullable=True)
    language = Column(String, nullable=True)
    sentiment_score = Column(Float, nullable=True)
    relevance_score = Column(Float, nullable=True)
    entities_json = Column(Text, nullable=False, default='[]')
    raw_payload_json = Column(Text, nullable=False, default='{}')
    ingested_at = Column(DateTime(timezone=True), default=lambda: datetime.datetime.now(datetime.timezone.utc), nullable=False)


class NewsArticleStock(Base):
    __tablename__ = 'news_article_stocks'
    __table_args__ = (UniqueConstraint('article_id', 'stock_id', name='uix_news_article_stock'),)

    id = Column(Integer, primary_key=True)
    article_id = Column(Integer, ForeignKey('news_articles.id'), nullable=False)
    stock_id = Column(Integer, ForeignKey('stocks.id'), nullable=False)
    match_score = Column(Float, nullable=True)
    associated_at = Column(DateTime(timezone=True), default=lambda: datetime.datetime.now(datetime.timezone.utc), nullable=False)


class NewsArticleIndustry(Base):
    __tablename__ = 'news_article_industries'
    __table_args__ = (UniqueConstraint('article_id', 'industry', name='uix_news_article_industry'),)

    id = Column(Integer, primary_key=True)
    article_id = Column(Integer, ForeignKey('news_articles.id'), nullable=False)
    industry = Column(String, nullable=False)
    associated_at = Column(DateTime(timezone=True), default=lambda: datetime.datetime.now(datetime.timezone.utc), nullable=False)


class NewsSyncRun(Base):
    __tablename__ = 'news_sync_runs'
    __table_args__ = (UniqueConstraint('sync_date', name='uix_news_sync_date'),)

    id = Column(Integer, primary_key=True)
    sync_date = Column(Date, nullable=False)
    status = Column(String, nullable=False, default='running')
    started_at = Column(DateTime(timezone=True), nullable=False)
    window_start = Column(DateTime(timezone=True), nullable=False)
    window_end = Column(DateTime(timezone=True), nullable=False)
    finished_at = Column(DateTime(timezone=True), nullable=True)
    stock_scope_count = Column(Integer, nullable=False, default=0)
    industry_scope_count = Column(Integer, nullable=False, default=0)
    article_count = Column(Integer, nullable=False, default=0)
    error_summary = Column(Text, nullable=True)


class NewsSyncLock(Base):
    __tablename__ = 'news_sync_locks'

    lock_key = Column(String, primary_key=True)
    owner_token = Column(String, nullable=False)
    expires_at = Column(Float, nullable=False)


class NewsReport(Base):
    __tablename__ = 'news_reports'
    __table_args__ = (
        UniqueConstraint('report_date', 'report_type', 'scope_key', name='uix_news_report_date_type_scope'),
    )

    id = Column(Integer, primary_key=True)
    report_date = Column(Date, nullable=False)
    report_type = Column(String, nullable=False)
    scope_key = Column(String, nullable=False)
    scope_label = Column(String, nullable=False)
    title = Column(String, nullable=False)
    article_ids_json = Column(Text, nullable=False, default='[]')
    article_count = Column(Integer, nullable=False, default=0)
    status = Column(String, nullable=False, default='complete')
    created_at = Column(DateTime(timezone=True), default=datetime.datetime.now(datetime.timezone.utc), nullable=False)


class DailyStockSummary(Base):
    __tablename__ = 'daily_stock_summaries'
    __table_args__ = (
        UniqueConstraint('stock_id', 'summary_date', name='uix_daily_stock_summary_date'),
    )

    id = Column(Integer, primary_key=True)
    stock_id = Column(Integer, ForeignKey('stocks.id'), nullable=False)
    summary_date = Column(Date, nullable=False)
    ticker = Column(String, nullable=False)
    summary = Column(Text, nullable=False)
    llm_provider = Column(String, nullable=False)
    llm_model = Column(String, nullable=False)
    price_history_days = Column(Integer, nullable=False)
    industry_article_count = Column(Integer, nullable=False, default=0)
    stock_article_count = Column(Integer, nullable=False, default=0)
    generated_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.datetime.now(datetime.timezone.utc),
        nullable=False,
    )

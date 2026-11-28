from datetime import datetime, date
from functools import wraps
import re

from sqlalchemy.orm import Session
from sqlalchemy.exc import NoResultFound
from models.stocks import MARKETAUX_INDUSTRIES, Stock, StockValue, StockNews, StockResume, AnalysisRun


class CrudValidationError(ValueError):
    """Invalid CRUD input. Messages are safe to return and never echo the input."""


def _transactional(function):
    """Roll the session back if a write fails, so the session stays usable.

    Covers commit failures and validation errors raised after some attributes
    were already modified.
    """

    @wraps(function)
    def wrapper(db: Session, *args, **kwargs):
        try:
            return function(db, *args, **kwargs)
        except Exception:
            db.rollback()
            raise

    return wrapper


def _parse_date(date_value):
    if date_value is None:
        return None
    if isinstance(date_value, datetime):
        return date_value.date()
    if isinstance(date_value, date):
        return date_value
    if isinstance(date_value, str):
        try:
            return datetime.strptime(date_value, "%Y-%m-%d").date()
        except ValueError:
            raise CrudValidationError("Invalid date; expected YYYY-MM-DD") from None
    raise CrudValidationError("Invalid date format; expected YYYY-MM-DD or date object")


def _serialize_value(value):
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return value


def model_to_dict(instance):
    if instance is None:
        return None

    result = {}
    for column in instance.__table__.columns:
        result[column.name] = _serialize_value(getattr(instance, column.name))
    return result


def _validate_country_code(country: str):
    if country is None:
        return None
    if not isinstance(country, str):
        raise CrudValidationError("country must be a 2-letter country code string")
    code = country.strip().upper()
    if not re.match(r'^[A-Z]{2}$', code):
        raise CrudValidationError("country must be a 2-letter ISO country code")
    return code


def _normalize_industries(industries):
    if industries is None:
        return []
    if not isinstance(industries, (list, tuple)):
        raise CrudValidationError("industries must be a list of MarketAux industries")

    allowed = {industry.casefold(): industry for industry in MARKETAUX_INDUSTRIES}
    normalized = []
    for position, industry in enumerate(industries):
        if not isinstance(industry, str):
            raise CrudValidationError("industries must contain only strings")
        canonical_industry = allowed.get(industry.strip().casefold())
        if canonical_industry is None:
            raise CrudValidationError(f"Unsupported MarketAux industry at position {position}")
        if canonical_industry not in normalized:
            normalized.append(canonical_industry)
    if len(normalized) > 3:
        raise CrudValidationError("A stock can have at most 3 industries")
    return normalized


@_transactional
def create_stock(
    db: Session,
    name: str,
    description: str = None,
    volume: float = None,
    advice: str = None,
    country: str = None,
    ticker: str = None,
    exchange: str = None,
    currency: str = "USD",
    company_name: str = None,
    market: str = None,
    is_active: bool = True,
    external_id: str = None,
    industries: list[str] = None,
):
    country_code = _validate_country_code(country)
    normalized_industries = _normalize_industries(industries)
    normalized_ticker = (ticker or name or "UNKNOWN").strip().upper()
    normalized_exchange = (exchange or "UNKNOWN").strip().upper()
    normalized_currency = (currency or "USD").strip().upper()

    stock = Stock(
        name=name,
        ticker=normalized_ticker,
        exchange=normalized_exchange,
        currency=normalized_currency,
        company_name=company_name or name,
        market=market,
        is_active=is_active,
        external_id=external_id,
        description=description,
        volume=volume,
        advice=advice,
        country=country_code,
        industries=normalized_industries,
    )
    db.add(stock)
    db.commit()
    db.refresh(stock)
    return stock


def get_stock(db: Session, stock_id: int):
    return db.query(Stock).filter(Stock.id == stock_id).one_or_none()


@_transactional
def update_stock(
    db: Session,
    stock_id: int,
    name: str = None,
    description: str = None,
    volume: float = None,
    advice: str = None,
    country: str = None,
    ticker: str = None,
    exchange: str = None,
    currency: str = None,
    company_name: str = None,
    market: str = None,
    is_active: bool = None,
    external_id: str = None,
    industries: list[str] = None,
):
    stock = get_stock(db, stock_id)
    if stock is None:
        raise NoResultFound("Stock not found")

    if name is not None:
        stock.name = name
    if ticker is not None:
        stock.ticker = ticker.strip().upper()
    if exchange is not None:
        stock.exchange = exchange.strip().upper()
    if currency is not None:
        stock.currency = currency.strip().upper()
    if company_name is not None:
        stock.company_name = company_name
    if market is not None:
        stock.market = market
    if is_active is not None:
        stock.is_active = is_active
    if external_id is not None:
        stock.external_id = external_id
    if description is not None:
        stock.description = description
    if volume is not None:
        stock.volume = volume
    if advice is not None:
        stock.advice = advice
    if country is not None:
        stock.country = _validate_country_code(country)
    if industries is not None:
        stock.industries = _normalize_industries(industries)

    db.commit()
    db.refresh(stock)
    return stock


@_transactional
def delete_stock(db: Session, stock_id: int):
    stock = get_stock(db, stock_id)
    if stock is None:
        raise NoResultFound("Stock not found")

    db.delete(stock)
    db.commit()


@_transactional
def create_stock_value(
    db: Session,
    stock_id: int,
    date: str,
    open: float,
    high: float,
    low: float,
    close: float,
    volume: int,
    adjusted_close: float = None,
    currency: str = "USD",
    provider: str = "unknown",
    source_revision: str = None,
    quality_status: str = None,
):
    stock_value = StockValue(
        stock_id=stock_id,
        date=_parse_date(date),
        open=open,
        high=high,
        low=low,
        close=close,
        adjusted_close=adjusted_close,
        volume=volume,
        currency=(currency or "USD").strip().upper(),
        provider=(provider or "unknown").strip().lower(),
        source_revision=source_revision,
        quality_status=quality_status,
    )
    db.add(stock_value)
    db.commit()
    db.refresh(stock_value)
    return stock_value


def get_stock_value(db: Session, stock_value_id: int):
    return db.query(StockValue).filter(StockValue.id == stock_value_id).one_or_none()


@_transactional
def update_stock_value(
    db: Session,
    stock_value_id: int,
    date: str = None,
    open: float = None,
    high: float = None,
    low: float = None,
    close: float = None,
    volume: int = None,
    adjusted_close: float = None,
    currency: str = None,
    provider: str = None,
    source_revision: str = None,
    quality_status: str = None,
):
    stock_value = get_stock_value(db, stock_value_id)
    if stock_value is None:
        raise NoResultFound("Stock value not found")

    if date is not None:
        stock_value.date = _parse_date(date)
    if open is not None:
        stock_value.open = open
    if high is not None:
        stock_value.high = high
    if low is not None:
        stock_value.low = low
    if close is not None:
        stock_value.close = close
    if adjusted_close is not None:
        stock_value.adjusted_close = adjusted_close
    if volume is not None:
        stock_value.volume = volume
    if currency is not None:
        stock_value.currency = currency.strip().upper()
    if provider is not None:
        stock_value.provider = provider.strip().lower()
    if source_revision is not None:
        stock_value.source_revision = source_revision
    if quality_status is not None:
        stock_value.quality_status = quality_status

    db.commit()
    db.refresh(stock_value)
    return stock_value


@_transactional
def delete_stock_value(db: Session, stock_value_id: int):
    stock_value = get_stock_value(db, stock_value_id)
    if stock_value is None:
        raise NoResultFound("Stock value not found")

    db.delete(stock_value)
    db.commit()


@_transactional
def create_stock_news(db: Session, stock_id: int, resume: str, date: str, title: str = None):
    stock_news = StockNews(stock_id=stock_id, resume=resume, date=_parse_date(date), title=title)
    db.add(stock_news)
    db.commit()
    db.refresh(stock_news)
    return stock_news


def get_stock_news(db: Session, stock_news_id: int):
    return db.query(StockNews).filter(StockNews.id == stock_news_id).one_or_none()


@_transactional
def update_stock_news(db: Session, stock_news_id: int, resume: str = None, date: str = None, title: str = None):
    stock_news = get_stock_news(db, stock_news_id)
    if stock_news is None:
        raise NoResultFound("Stock news not found")

    if resume is not None:
        stock_news.resume = resume
    if date is not None:
        stock_news.date = _parse_date(date)
    if title is not None:
        stock_news.title = title

    db.commit()
    db.refresh(stock_news)
    return stock_news


@_transactional
def delete_stock_news(db: Session, stock_news_id: int):
    stock_news = get_stock_news(db, stock_news_id)
    if stock_news is None:
        raise NoResultFound("Stock news not found")

    db.delete(stock_news)
    db.commit()


@_transactional
def create_analysis_run(
    db: Session,
    stock_id: int,
    analysis_as_of: str,
    window_start: str,
    window_end: str,
    signal: str,
    confidence: float,
    uncertainty: float,
    status: str = "pending",
    input_snapshot_hash: str = None,
    report_version: str = "v1",
    explanation: str = None,
    risk_factors: str = None,
    missing_data_warnings: str = None,
    provider_metadata: str = None,
):
    analysis_run = AnalysisRun(
        stock_id=stock_id,
        analysis_as_of=_parse_date(analysis_as_of),
        window_start=_parse_date(window_start),
        window_end=_parse_date(window_end),
        signal=signal,
        confidence=float(confidence),
        uncertainty=float(uncertainty),
        status=status,
        input_snapshot_hash=input_snapshot_hash,
        report_version=report_version,
        explanation=explanation,
        risk_factors=risk_factors,
        missing_data_warnings=missing_data_warnings,
        provider_metadata=provider_metadata,
    )
    db.add(analysis_run)
    db.commit()
    db.refresh(analysis_run)
    return analysis_run


@_transactional
def create_stock_resume(db: Session, stock_id: int, resume: str, date: str):
    stock_resume = StockResume(stock_id=stock_id, resume=resume, date=_parse_date(date))
    db.add(stock_resume)
    db.commit()
    db.refresh(stock_resume)
    return stock_resume


def get_stock_resume(db: Session, stock_resume_id: int):
    return db.query(StockResume).filter(StockResume.id == stock_resume_id).one_or_none()


@_transactional
def update_stock_resume(db: Session, stock_resume_id: int, resume: str = None, date: str = None):
    stock_resume = get_stock_resume(db, stock_resume_id)
    if stock_resume is None:
        raise NoResultFound("Stock resume not found")

    if resume is not None:
        stock_resume.resume = resume
    if date is not None:
        stock_resume.date = _parse_date(date)

    db.commit()
    db.refresh(stock_resume)
    return stock_resume


@_transactional
def delete_stock_resume(db: Session, stock_resume_id: int):
    stock_resume = get_stock_resume(db, stock_resume_id)
    if stock_resume is None:
        raise NoResultFound("Stock resume not found")

    db.delete(stock_resume)
    db.commit()


def get_all_stocks(db: Session):
    return db.query(Stock).all()


def get_stock_values(db: Session, stock_id: int):
    return db.query(StockValue).filter(StockValue.stock_id == stock_id).all()


def get_stock_news_list(db: Session, stock_id: int):
    return db.query(StockNews).filter(StockNews.stock_id == stock_id).all()


def get_stock_resumes_list(db: Session, stock_id: int):
    return db.query(StockResume).filter(StockResume.stock_id == stock_id).all()

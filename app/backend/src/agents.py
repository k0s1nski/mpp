from langchain.tools import tool
from typing import Any, List, Dict
from datetime import date, datetime, timedelta, timezone
from time import sleep
import hashlib
import json
import uuid

from sqlalchemy import delete, update
from sqlalchemy.exc import IntegrityError

from database.init_db import SessionLocal
from models.stocks import (
    NewsArticle,
    NewsArticleIndustry,
    NewsArticleStock,
    NewsReport,
    NewsSyncLock,
    NewsSyncRun,
    Stock,
    StockNews,
    StockValue,
    StockDailyPrice,
)
from utils.logger import get_logger
from services.market_data import get_market_data_provider
from services.mcp_remote import MCPToolRequestError
from utils.news import get_industry_news, get_stock_news

logger = get_logger("agents")

# Tools
@tool
def get_stocks() -> str:
    """Get list of all stocks from the database."""
    logger.debug("Fetching all stocks from database...")
    session = SessionLocal()
    try:
        stocks = session.query(Stock).all()
        stock_list = [{"id": s.id, "name": s.name, "description": s.description} for s in stocks]
        logger.debug(f"Found {len(stock_list)} stocks")
        return json.dumps(stock_list)
    finally:
        session.close()

def _parse_news_data(news_data: Any) -> List[Dict]:
    """Parse news data from agent output into structured format."""
    try:
        if isinstance(news_data, str):
            data = json.loads(news_data)
            logger.debug(f"Parsed news data from string, type: {type(data)}, keys: {data.keys() if isinstance(data, dict) else 'N/A'}")
        else:
            data = news_data
            logger.debug(f"News data is already a structured type: {type(data)}")
        
        # Handle if it's a dict with 'articles' key (from news API)
        if isinstance(data, dict):
            logger.debug(f"News data is a dict, checking for 'articles' key...")
            if "articles" in data:
                logger.debug(f"'articles' key found, number of articles: {len(data['articles'])}")
                return data["articles"]
            return [data] if data else []
        
        # Handle if it's already a list
        if isinstance(data, list):
            logger.debug(f"News data is a list, number of items: {len(data)}")
            return data
        logger.warning("News data is not in expected format (dict with 'articles' or list), returning empty list")
        return []
    except Exception as e:
        logger.error(f"Error parsing news data: {str(e)}", exc_info=True)
        return []


def _normalize_news_payload(raw_news: Any) -> List[Dict]:
    """Return a list of article dictionaries for Marketaux-compatible payloads."""
    if raw_news is None:
        return []
    if isinstance(raw_news, list):
        return [item for item in raw_news if isinstance(item, dict)]
    if isinstance(raw_news, dict):
        for key in ("articles", "data"):
            value = raw_news.get(key)
            if isinstance(value, list):
                return [item for item in value if isinstance(item, dict)]
            if isinstance(value, dict):
                return [value]
        return []
    return []


def _article_values(article: Dict) -> Dict:
    title = str(article.get("title") or "").strip()
    description = article.get("description")
    published = article.get("published_at")
    provider_id = article.get("uuid") or article.get("id")
    url = article.get("url") or article.get("canonical_url")
    source = article.get("source")
    source_name = source.get("name") if isinstance(source, dict) else source
    source_domain = source.get("domain") if isinstance(source, dict) else article.get("source_domain")
    publication_day = str(published or "")[:10]
    content_hash = hashlib.sha256(
        "|".join((title, publication_day, str(source_name or source_domain or ""))).encode("utf-8")
    ).hexdigest()

    published_at = None
    if published:
        try:
            published_at = datetime.fromisoformat(str(published).replace("Z", "+00:00"))
            if published_at.tzinfo is None:
                published_at = published_at.replace(tzinfo=timezone.utc)
        except ValueError:
            published_at = None

    entities = article.get("entities") if isinstance(article.get("entities"), list) else []
    sentiment_scores = [
        entity.get("sentiment_score") for entity in entities
        if isinstance(entity, dict) and isinstance(entity.get("sentiment_score"), (int, float))
    ]
    sentiment = article.get("sentiment_score")
    if sentiment is None and sentiment_scores:
        sentiment = sum(sentiment_scores) / len(sentiment_scores)
    relevance_scores = [
        entity.get("match_score") for entity in entities
        if isinstance(entity, dict) and isinstance(entity.get("match_score"), (int, float))
    ]
    raw_payload = json.dumps(article, sort_keys=True, default=str)

    return {
        "provider": "mcp",
        "provider_article_id": str(provider_id) if provider_id else None,
        "canonical_url": str(url).strip() if url else None,
        "content_hash": content_hash,
        "title": title or None,
        "description": description,
        "snippet": article.get("snippet"),
        "image_url": article.get("image_url"),
        "source_name": str(source_name) if source_name else None,
        "source_domain": str(source_domain) if source_domain else None,
        "published_at": published_at,
        "language": article.get("language"),
        "sentiment_score": float(sentiment) if isinstance(sentiment, (int, float)) else None,
        "relevance_score": max(relevance_scores) if relevance_scores else None,
        "entities_json": json.dumps(entities, sort_keys=True, default=str),
        "raw_payload_json": raw_payload,
        "_identity": f"uuid:{provider_id}" if provider_id else f"url:{url}" if url else f"hash:{content_hash}",
    }


def _find_or_create_article(session, article: Dict):
    values = _article_values(article)
    existing = None
    if values["provider_article_id"]:
        existing = session.query(NewsArticle).filter_by(
            provider="mcp", provider_article_id=values["provider_article_id"]
        ).first()
    if existing is None and values["canonical_url"]:
        existing = session.query(NewsArticle).filter_by(
            provider="mcp", canonical_url=values["canonical_url"]
        ).first()
    if existing is None:
        existing = session.query(NewsArticle).filter_by(
            provider="mcp", content_hash=values["content_hash"]
        ).first()
    if existing:
        return existing, False, values["_identity"]

    values.pop("_identity")
    record = NewsArticle(**values)
    session.add(record)
    session.flush()
    return record, True, _article_values(article)["_identity"]


def _save_news_batch_to_db(
    all_news: List[Dict],
    stocks: List[Dict],
    industries: List[str] | None = None,
    report_date: date | None = None,
    scope_articles: Dict[tuple[str, str], List[Dict]] | None = None,
) -> Dict:
    """Upsert provider articles once, then associate and report them by retrieval scope."""
    session = SessionLocal()
    report_date = report_date or date.today()
    scope_articles = scope_articles or {}
    stock_by_key = {str(stock["id"]): stock for stock in stocks}
    if not scope_articles:
        for stock in stocks:
            scope_articles[("stock", str(stock["id"]))] = all_news
        for industry in industries or []:
            scope_articles[("industry", industry)] = all_news

    articles_by_identity = {}
    for articles in scope_articles.values():
        for article in articles:
            if isinstance(article, dict):
                values = _article_values(article)
                articles_by_identity.setdefault(values["_identity"], article)

    saved_count = 0
    skipped_count = len(all_news) - len(articles_by_identity)
    try:
        article_records = {}
        for identity, article in articles_by_identity.items():
            record, created, _ = _find_or_create_article(session, article)
            article_records[identity] = record
            if created:
                saved_count += 1
            else:
                skipped_count += 1

        for (report_type, scope_key), articles in scope_articles.items():
            article_ids = []
            for article in articles:
                values = _article_values(article)
                record = article_records.get(values["_identity"])
                if record is None:
                    continue
                article_ids.append(record.id)
                if report_type == "stock":
                    stock = stock_by_key.get(scope_key)
                    if stock is None:
                        continue
                    link = session.query(NewsArticleStock).filter_by(
                        article_id=record.id, stock_id=int(scope_key)
                    ).first()
                    if link is None:
                        article_entities = article.get("entities") if isinstance(article.get("entities"), list) else []
                        match_score = next((
                            entity.get("match_score") for entity in article_entities
                            if isinstance(entity, dict) and entity.get("symbol", "").upper() == (stock.get("ticker") or "").upper()
                        ), None)
                        session.add(NewsArticleStock(
                            article_id=record.id, stock_id=int(scope_key), match_score=match_score
                        ))
                    title = record.title or "Untitled article"
                    summary = f"[{record.source_name or 'Unknown'}] {title}"
                    if record.description:
                        summary += f" - {record.description[:100]}..."
                    legacy_date = report_date
                    legacy = session.query(StockNews).filter_by(
                        stock_id=int(scope_key), date=legacy_date, title=record.title
                    ).first()
                    if legacy is None:
                        session.add(StockNews(
                            stock_id=int(scope_key), title=record.title, resume=summary, date=legacy_date
                        ))
                elif report_type == "industry":
                    link = session.query(NewsArticleIndustry).filter_by(
                        article_id=record.id, industry=scope_key
                    ).first()
                    if link is None:
                        session.add(NewsArticleIndustry(article_id=record.id, industry=scope_key))

            article_ids = sorted(set(article_ids))
            report = session.query(NewsReport).filter_by(
                report_date=report_date, report_type=report_type, scope_key=scope_key
            ).first()
            stock = stock_by_key.get(scope_key, {})
            label = (stock.get("ticker") or stock.get("name") or scope_key) if report_type == "stock" else scope_key
            if report is None:
                report = NewsReport(
                    report_date=report_date,
                    report_type=report_type,
                    scope_key=scope_key,
                    scope_label=label,
                    title=f"{label} {report_type} news report",
                )
                session.add(report)
            else:
                report.scope_label = label
            report.article_ids_json = json.dumps(article_ids)
            report.article_count = len(article_ids)
            report.status = "complete"

        session.commit()
        return {
            "saved": saved_count,
            "skipped": skipped_count,
            "errors": 0,
            "total_processed": len(all_news),
            "unique_articles": len({record.id for record in article_records.values()}),
        }
    except Exception:
        session.rollback()
        logger.exception("Error saving normalized news batch")
        raise
    finally:
        session.close()


def _acquire_news_sync_lock(session, lock_key: str, lease_seconds: int = 900) -> str | None:
    owner_token = str(uuid.uuid4())
    now = datetime.now(timezone.utc).timestamp()
    session.add(NewsSyncLock(lock_key=lock_key, owner_token=owner_token, expires_at=now + lease_seconds))
    try:
        session.commit()
        return owner_token
    except IntegrityError:
        session.rollback()

    result = session.execute(
        update(NewsSyncLock)
        .where(NewsSyncLock.lock_key == lock_key, NewsSyncLock.expires_at <= now)
        .values(owner_token=owner_token, expires_at=now + lease_seconds)
    )
    session.commit()
    return owner_token if result.rowcount == 1 else None


def _release_news_sync_lock(session, lock_key: str, owner_token: str) -> None:
    session.execute(
        delete(NewsSyncLock).where(
            NewsSyncLock.lock_key == lock_key,
            NewsSyncLock.owner_token == owner_token,
        )
    )
    session.commit()


def _refresh_news_sync_lock(lock_key: str, owner_token: str, lease_seconds: int = 900) -> bool:
    session = SessionLocal()
    try:
        now = datetime.now(timezone.utc).timestamp()
        result = session.execute(
            update(NewsSyncLock)
            .where(
                NewsSyncLock.lock_key == lock_key,
                NewsSyncLock.owner_token == owner_token,
                NewsSyncLock.expires_at > now,
            )
            .values(expires_at=now + lease_seconds)
        )
        session.commit()
        return result.rowcount == 1
    finally:
        session.close()


def run_daily_news_sync(sync_date: date | None = None) -> bool:
    """Fetch daily stock and industry scopes once, guarded by a database lease."""
    sync_date = sync_date or date.today()
    lock_key = f"mcp-news:{sync_date.isoformat()}"
    session = SessionLocal()
    owner_token = None
    run = None
    fetch_errors = []
    window_start = datetime.combine(sync_date, datetime.min.time(), tzinfo=timezone.utc)
    window_end = min(datetime.now(timezone.utc), window_start + timedelta(days=1))
    published_after = window_start.isoformat().replace("+00:00", "Z")
    published_before = window_end.isoformat().replace("+00:00", "Z")
    try:
        owner_token = _acquire_news_sync_lock(session, lock_key)
        if owner_token is None:
            logger.info("News sync already holds the database lock for %s", sync_date)
            return False

        run = session.query(NewsSyncRun).filter_by(sync_date=sync_date).first()
        if run is not None and run.status == "complete":
            logger.info("News sync already completed for %s", sync_date)
            return True
        if run is None:
            run = NewsSyncRun(
                sync_date=sync_date,
                status="running",
                started_at=datetime.now(timezone.utc),
                window_start=window_start,
                window_end=window_end,
            )
            session.add(run)
        else:
            run.status = "running"
            run.started_at = datetime.now(timezone.utc)
            run.window_start = window_start
            run.window_end = window_end
            run.finished_at = None
            run.error_summary = None
        session.commit()

        tracked_stocks = session.query(Stock).filter(Stock.is_active.is_(True)).all()
        stock_scopes = [
            {
                "id": stock.id,
                "ticker": stock.ticker,
                "name": stock.name,
                "country": stock.country,
                "industry": stock.industry,
                "industries": stock.industries or [],
            }
            for stock in tracked_stocks
        ]
        industries = {
            industry.strip()
            for stock in stock_scopes
            for industry in stock["industries"]
            if isinstance(industry, str) and industry.strip()
        }
        industries.update(
            stock["industry"].strip()
            for stock in stock_scopes
            if stock.get("industry") and stock["industry"].strip()
        )
        industries = sorted(industries)
        session.close()
        session = None

        scope_articles = {}
        for stock in stock_scopes:
            ticker = (stock.get("ticker") or "").strip().upper()
            if not ticker:
                scope_articles[("stock", str(stock["id"]))] = []
                continue
            if not _refresh_news_sync_lock(lock_key, owner_token):
                raise RuntimeError("News sync database lease was lost")
            try:
                sleep(1)
                payload = get_stock_news(
                    stock_name=ticker,
                    country=stock.get("country"),
                    max_articles=5,
                    published_after=published_after,
                    published_before=published_before,
                )
                scope_articles[("stock", str(stock["id"]))] = _normalize_news_payload(payload)
            except Exception as error:
                if isinstance(error, MCPToolRequestError):
                    detail = str(error)[:450]
                    fetch_errors.append(f"MCP_ROLE_FAILURE:{detail}")
                    logger.error("Stock news retrieval failed: %s", detail)
                else:
                    fetch_errors.append(f"stock:{ticker}:{type(error).__name__}")
                    logger.error("Stock news retrieval failed for ticker=%s (%s)", ticker, type(error).__name__)

        for industry in industries:
            if not _refresh_news_sync_lock(lock_key, owner_token):
                raise RuntimeError("News sync database lease was lost")
            try:
                sleep(1)
                payload = get_industry_news(
                    industry=industry,
                    max_articles=10,
                    published_after=published_after,
                    published_before=published_before,
                )
                scope_articles[("industry", industry)] = _normalize_news_payload(payload)
            except Exception as error:
                if isinstance(error, MCPToolRequestError):
                    detail = str(error)[:450]
                    fetch_errors.append(f"MCP_ROLE_FAILURE:{detail}")
                    logger.error("Industry news retrieval failed: %s", detail)
                else:
                    fetch_errors.append(f"industry:{industry}:{type(error).__name__}")
                    logger.error("Industry news retrieval failed for industry=%s (%s)", industry, type(error).__name__)

        all_articles = [article for articles in scope_articles.values() for article in articles]
        persistence_result = _save_news_batch_to_db(
            all_articles,
            stock_scopes,
            industries=industries,
            report_date=sync_date,
            scope_articles=scope_articles,
        )
        session = SessionLocal()
        run = session.query(NewsSyncRun).filter_by(sync_date=sync_date).one()
        run.stock_scope_count = sum(1 for scope_type, _ in scope_articles if scope_type == "stock")
        run.industry_scope_count = sum(1 for scope_type, _ in scope_articles if scope_type == "industry")
        run.article_count = persistence_result["unique_articles"]
        run.status = "failed" if fetch_errors else "complete"
        run.error_summary = "; ".join(fetch_errors) or None
        run.finished_at = datetime.now(timezone.utc)
        session.commit()
        return not fetch_errors
    except Exception as error:
        if session is not None:
            session.rollback()
        failure_session = SessionLocal()
        try:
            failed_run = failure_session.query(NewsSyncRun).filter_by(sync_date=sync_date).first()
            if failed_run is not None:
                failed_run.status = "failed"
                failed_run.error_summary = type(error).__name__
                failed_run.finished_at = datetime.now(timezone.utc)
                failure_session.commit()
        except Exception:
            failure_session.rollback()
        finally:
            failure_session.close()
        logger.exception("Daily stock and industry news sync failed")
        return False
    finally:
        if session is not None:
            session.close()
        if owner_token is not None:
            lock_session = SessionLocal()
            try:
                _release_news_sync_lock(lock_session, lock_key, owner_token)
            finally:
                lock_session.close()


def _save_stock_value_history(stock_id: int, value: StockDailyPrice | dict, record_date: date) -> dict:
    """Save a stock value entry to history."""
    session = SessionLocal()
    try:
        if isinstance(value, dict):
            open_price = float(value["open"])
            high_price = float(value["high"])
            low_price = float(value["low"])
            close_price = float(value["close"])
            volume_value = int(value["volume"])
        else:
            open_price = value.open
            high_price = value.high
            low_price = value.low
            close_price = value.close
            volume_value = value.volume
        # Avoid duplicate inserts for the same stock/date
        existing = session.query(StockValue).filter_by(stock_id=stock_id, date=record_date).first()
        if existing:
            logger.debug(f"StockValue already exists for stock_id={stock_id} date={record_date}, skipping insert")
            return {
                "stock_value_id": existing.id,
                "stock_id": stock_id,
                "date": record_date.isoformat(),
                "open": existing.open,
                "high": existing.high,
                "low": existing.low,
                "close": existing.close,
                "volume": existing.volume,
                "skipped": True,
            }

        stock_value = StockValue(
            stock_id=stock_id,
            date=record_date,
            open=open_price,
            high=high_price,
            low=low_price,
            close=close_price,
            volume=volume_value,
        )
        session.add(stock_value)
        session.commit()
        session.refresh(stock_value)
        return {
            "stock_value_id": stock_value.id,
            "stock_id": stock_id,
            "date": record_date.isoformat(),
            "open": open_price,
            "high": high_price,
            "low": low_price,
            "close": close_price,
            "volume": volume_value,
        }
    except Exception as e:
        session.rollback()
        logger.error(f"Error saving stock value history for stock_id={stock_id}: {str(e)}", exc_info=True)
        return {"error": str(e)}
    finally:
        session.close()


def update_stocks_workflow():
    """Synchronize daily stock/industry news and update stock prices."""
    session = SessionLocal()
    stock_service = get_market_data_provider()
    try:
        stocks = session.query(Stock).all()
        stock_list = [{
            "id": stock.id,
            "name": stock.name,
            "ticker": stock.ticker,
            "country": stock.country,
        } for stock in stocks]
        if not stock_list:
            logger.warning("No stocks found in database")
            return False
    except Exception:
        logger.exception("Error fetching stocks for update workflow")
        return False
    finally:
        session.close()

    news_sync_succeeded = run_daily_news_sync()
    for stock in stock_list:
        symbol = (stock.get("ticker") or "").strip()
        if not symbol:
            logger.warning("No ticker configured for %s; skipping stock price fetch", stock["name"])
            continue
        try:
            stock_price = stock_service.get_stock_price(symbol)
            if stock_price is not None:
                price_result = _save_stock_value_history(stock["id"], stock_price, date.today())
                logger.info("Saved stock value history for %s: %s", stock["name"], price_result)
            else:
                logger.warning("No stock price returned for %s (%s)", stock["name"], symbol)
        except Exception:
            logger.exception("Error fetching or saving stock price for %s (%s)", stock["name"], symbol)

    logger.info("Stock update workflow completed; news sync success=%s", news_sync_succeeded)
    return news_sync_succeeded

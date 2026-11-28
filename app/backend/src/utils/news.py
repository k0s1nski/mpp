from datetime import date

from services.mcp_remote import get_news


def _date_value(value, default: date) -> str:
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, str):
        return value[:10]
    return default.isoformat()


def get_stock_news(
    stock_name: str,
    country: str | None = None,
    max_articles: int = 5,
    **kwargs,
) -> dict:
    """Fetch assigned MCP stock news without sending portfolio context."""
    today = date.today()
    after = _date_value(kwargs.get("published_after"), today)
    before = _date_value(kwargs.get("published_before"), today)
    return get_news("stock_news", stock_name, after, before, max_articles)


def get_industry_news(
    industry: str,
    country: str | None = None,
    max_articles: int = 10,
    **kwargs,
) -> dict:
    """Fetch assigned MCP industry news using only the industry and date scope."""
    today = date.today()
    after = _date_value(kwargs.get("published_after"), today)
    before = _date_value(kwargs.get("published_before"), today)
    return get_news("industry_news", industry, after, before, max_articles)

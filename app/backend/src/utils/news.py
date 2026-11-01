from config import NEWS_PROVIDER
from runtime_settings import get_setting
from utils.logger import get_logger
from utils.marketaux import fetch_marketaux_news

logger = get_logger("news")


def get_stock_news(stock_name: str, country: str | None = None, max_articles: int = 5, **kwargs) -> dict:
    """Fetch Marketaux news for a stock and return the raw provider payload."""
    provider_name = (get_setting("NEWS_PROVIDER", NEWS_PROVIDER) or "marketaux").lower()

    if provider_name != "marketaux":
        logger.warning("Unsupported news provider configured: %s. Using Marketaux instead.", provider_name)

    return fetch_marketaux_news(symbols=stock_name, limit=max_articles, country=country, **kwargs)


def get_industry_news(industry: str, country: str | None = None, max_articles: int = 10, **kwargs) -> dict:
    """Fetch Marketaux news associated with entities in an industry."""
    provider_name = (get_setting("NEWS_PROVIDER", NEWS_PROVIDER) or "marketaux").lower()

    if provider_name != "marketaux":
        logger.warning("Unsupported news provider configured: %s. Using Marketaux instead.", provider_name)

    return fetch_marketaux_news(industries=industry, limit=max_articles, country=country, **kwargs)

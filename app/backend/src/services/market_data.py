from __future__ import annotations

from typing import Any, Protocol

from config import MARKET_DATA_PROVIDER
from runtime_settings import get_setting
from models.stocks import StockDailyPrice
from utils.stockService import StockValueService


class MarketDataProvider(Protocol):
    def get_historical_stock_data(self, symbol: str) -> dict[str, Any] | None: ...

    def get_stock_price(self, symbol: str) -> StockDailyPrice | None: ...

    def search_symbols(self, query: str, limit: int = 10) -> list[dict[str, str]]: ...


def get_market_data_provider() -> MarketDataProvider:
    if get_setting("MARKET_DATA_PROVIDER", MARKET_DATA_PROVIDER) == "alpha_vantage":
        return StockValueService()
    raise ValueError(f"Unsupported market data provider: {MARKET_DATA_PROVIDER}")


__all__ = ["MarketDataProvider", "get_market_data_provider"]

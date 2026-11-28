from __future__ import annotations

from typing import Any, Protocol

from models.stocks import StockDailyPrice
from services.mcp_remote import MCPMarketDataProvider


class MarketDataProvider(Protocol):
    def get_historical_stock_data(self, symbol: str) -> dict[str, Any] | None: ...

    def get_stock_price(self, symbol: str) -> StockDailyPrice | None: ...

    def search_symbols(self, query: str, limit: int = 10) -> list[dict[str, str]]: ...


def get_market_data_provider() -> MarketDataProvider:
    return MCPMarketDataProvider()


__all__ = ["MarketDataProvider", "get_market_data_provider"]

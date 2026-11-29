"""Provider-neutral market data interface (spec §5.1)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Protocol


class ProviderError(RuntimeError):
    """The data provider failed or returned nothing usable."""


@dataclass(frozen=True)
class SymbolMatch:
    symbol: str
    name: str
    exchange: str
    kind: str  # "share" | "fund" | "index"


@dataclass(frozen=True)
class PriceBar:
    date: date
    open: float
    high: float
    low: float
    close: float
    adjusted_close: float | None
    volume: int


@dataclass(frozen=True)
class Fundamentals:
    pe: float | None = None
    dividend_yield: float | None = None  # fraction, 0.025 == 2.5 %
    high_52w: float | None = None
    low_52w: float | None = None
    market_cap: float | None = None
    sector: str | None = None
    industry: str | None = None
    isin: str | None = None
    name: str | None = None


@dataclass(frozen=True)
class Event:
    kind: str  # "earnings" | "ex_dividend" | "dividend_payment"
    date: date
    amount: float | None = None


@dataclass(frozen=True)
class NewsItem:
    url: str
    title: str
    source: str | None
    published_at: datetime | None


class MarketDataProvider(Protocol):
    def search(self, query: str, limit: int = 10) -> list[SymbolMatch]: ...

    def history(self, symbol: str, start: date) -> list[PriceBar]: ...

    def fundamentals(self, symbol: str) -> Fundamentals: ...

    def events(self, symbol: str) -> list[Event]: ...

    def news(self, symbol: str) -> list[NewsItem]: ...


def get_market_data_provider() -> MarketDataProvider:
    from services.yahoo import YahooProvider

    return YahooProvider()

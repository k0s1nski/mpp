"""Yahoo Finance (unofficial, free) through yfinance. Never called from page requests."""

from __future__ import annotations

import math
from datetime import date, datetime, timezone
from typing import Any

import yfinance as yf

from services.market_data import Event, Fundamentals, NewsItem, PriceBar, ProviderError, SymbolMatch

PARIS_EXCHANGES = {"PAR"}
_KINDS = {"EQUITY": "share", "MUTUALFUND": "fund", "ETF": "fund", "INDEX": "index"}


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return None if math.isnan(value) else float(value)


def _as_date(value: Any) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if hasattr(value, "date") and callable(value.date):  # pandas Timestamp
        return value.date()
    return None


def _dates(value: Any) -> list[date]:
    values = value if isinstance(value, (list, tuple)) else [value]
    return [parsed for parsed in (_as_date(item) for item in values) if parsed is not None]


class YahooProvider:
    def search(self, query: str, limit: int = 10) -> list[SymbolMatch]:
        try:
            quotes = yf.Search(query, max_results=limit * 2, news_count=0).quotes
        except Exception as error:
            raise ProviderError("Yahoo search failed.") from error
        matches = []
        for quote in quotes:
            symbol = quote.get("symbol") or ""
            if not (symbol.endswith(".PA") or quote.get("exchange") in PARIS_EXCHANGES):
                continue
            matches.append(SymbolMatch(
                symbol=symbol,
                name=quote.get("longname") or quote.get("shortname") or symbol,
                exchange=quote.get("exchange") or "PAR",
                kind=_KINDS.get(quote.get("quoteType", ""), "share"),
            ))
        return matches[:limit]

    def history(self, symbol: str, start: date) -> list[PriceBar]:
        try:
            frame = yf.Ticker(symbol).history(start=start.isoformat(), auto_adjust=False)
        except Exception as error:
            raise ProviderError(f"Yahoo history failed for {symbol}.") from error
        if frame is None or frame.empty:
            return []  # the caller decides whether "nothing" is an error (first fetch) or normal
        bars = []
        for index, row in frame.iterrows():
            close = _number(row.get("Close"))
            if close is None:
                continue
            bars.append(PriceBar(
                date=_as_date(index),
                open=_number(row.get("Open")) or close,
                high=_number(row.get("High")) or close,
                low=_number(row.get("Low")) or close,
                close=close,
                adjusted_close=_number(row.get("Adj Close")),
                volume=int(_number(row.get("Volume")) or 0),
            ))
        return sorted(bars, key=lambda bar: bar.date)

    def fundamentals(self, symbol: str) -> Fundamentals:
        try:
            ticker = yf.Ticker(symbol)
            info = ticker.info or {}
            isin = ticker.isin
        except Exception as error:
            raise ProviderError(f"Yahoo fundamentals failed for {symbol}.") from error
        dividend_yield = _number(info.get("dividendYield"))
        if dividend_yield is not None:  # yfinance 1.x reports a percentage (2.5 means 2.5 %)
            dividend_yield /= 100
        return Fundamentals(
            pe=_number(info.get("trailingPE")),
            dividend_yield=dividend_yield,
            high_52w=_number(info.get("fiftyTwoWeekHigh")),
            low_52w=_number(info.get("fiftyTwoWeekLow")),
            market_cap=_number(info.get("marketCap")),
            sector=info.get("sector"),
            industry=info.get("industry"),
            isin=isin if isinstance(isin, str) and len(isin) == 12 else None,
            name=info.get("longName") or info.get("shortName"),
        )

    def events(self, symbol: str) -> list[Event]:
        try:
            ticker = yf.Ticker(symbol)
            calendar = ticker.calendar or {}
            dividends = ticker.dividends
        except Exception as error:
            raise ProviderError(f"Yahoo events failed for {symbol}.") from error
        events = [Event("earnings", day) for day in _dates(calendar.get("Earnings Date"))]
        events += [Event("ex_dividend", day) for day in _dates(calendar.get("Ex-Dividend Date"))]
        if dividends is not None:
            for index, amount in dividends.items():
                day, value = _as_date(index), _number(amount)
                if day is not None and value is not None:
                    events.append(Event("dividend_payment", day, value))
        return events

    def news(self, symbol: str) -> list[NewsItem]:
        try:
            raw = yf.Ticker(symbol).get_news(count=20) or []
        except Exception as error:
            raise ProviderError(f"Yahoo news failed for {symbol}.") from error
        items = []
        for entry in raw:
            content = entry.get("content") or {}
            url = (content.get("canonicalUrl") or {}).get("url") or (content.get("clickThroughUrl") or {}).get("url")
            title = content.get("title")
            if not url or not title:
                continue
            published = content.get("pubDate")
            try:
                published_at = datetime.fromisoformat(published.replace("Z", "+00:00")) if published else None
            except ValueError:
                published_at = None
            if published_at is not None and published_at.tzinfo is None:
                published_at = published_at.replace(tzinfo=timezone.utc)
            items.append(NewsItem(url, title, (content.get("provider") or {}).get("displayName"), published_at))
        return items

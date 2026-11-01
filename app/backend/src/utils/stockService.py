"""Stock data service using Alpha Vantage API."""

import requests
import datetime
from time import sleep
from typing import Optional, Dict, Any
from pydantic import ValidationError
from config import (
    ALPHA_VANTAGE_API_KEY,
    ALPHA_VANTAGE_TIMEOUT_SECONDS,
    HTTP_BACKOFF_SECONDS,
    HTTP_MAX_ATTEMPTS,
)
from runtime_settings import get_setting
from utils.logger import get_logger
from utils.http import get_with_retries
from models.stocks import StockDailyPrice

logger = get_logger("stock_service")


class StockValueService:
    """Service for fetching stock value information from Alpha Vantage API."""

    BASE_URL = "https://www.alphavantage.co/query"

    def __init__(self, api_key: Optional[str] = None):
        """
        Initialize the stock service.

        Args:
            api_key: Alpha Vantage API key. If None, uses ALPHA_VANTAGE_API_KEY from config.
        """
        self.api_key = api_key or get_setting("ALPHA_VANTAGE_API_KEY", ALPHA_VANTAGE_API_KEY)
        if not self.api_key:
            logger.warning("Alpha Vantage API key not configured")

    def _get_json(self, params: dict[str, str]) -> dict[str, Any]:
        attempts = max(1, get_setting("HTTP_MAX_ATTEMPTS", HTTP_MAX_ATTEMPTS))
        for attempt in range(attempts):
            response = get_with_retries(
                self.BASE_URL,
                params=params,
                timeout=get_setting("ALPHA_VANTAGE_TIMEOUT_SECONDS", ALPHA_VANTAGE_TIMEOUT_SECONDS),
                provider="alpha_vantage",
            )
            data = response.json()
            if not isinstance(data, dict) or "Note" not in data:
                return data
            if attempt == attempts - 1:
                return data
            logger.warning("Alpha Vantage rate limit reached; retrying request")
            sleep(max(0.0, get_setting("HTTP_BACKOFF_SECONDS", HTTP_BACKOFF_SECONDS)) * (2**attempt))
        return {}

    def get_historical_stock_data(self, symbol: str) -> Optional[Dict[str, Any]]:
        """
        Fetch historical stock data for a given symbol.

        Args:
            symbol: Stock symbol (e.g., "AAPL", "GOOGL")

        Returns:
            Dictionary containing the historical stock data with keys:
            - date: Trading date
            - open: Opening price
            - high: Highest price
            - low: Lowest price
            - close: Closing price
            - volume: Trading volume

            Returns None if data cannot be retrieved.
        """
        if not self.api_key:
            logger.error("Alpha Vantage API key is not configured")
            return None

        try:
            params = {
                "function": "TIME_SERIES_DAILY",
                "symbol": symbol.upper(),
                "apikey": self.api_key,
            }

            logger.debug(f"Fetching daily stock data for symbol: {symbol}")
            data = self._get_json(params)

            # Check for API errors
            if "Error Message" in data:
                logger.error(f"API Error: {data['Error Message']}")
                return None

            if "Note" in data:
                logger.warning(f"API Rate Limit: {data['Note']}")
                return None

            # Extract time series data
            time_series = data.get("Time Series (Daily)", {})

            if not time_series:
                logger.warning(f"No time series data returned for symbol: {symbol}")
                logger.debug(f"API Response: {data}")
                return None

            # Validate each daily entry against StockDailyPrice model
            validated: Dict[str, dict] = {}
            for date_str, values in time_series.items():
                try:
                    parsed_date = datetime.datetime.strptime(date_str, "%Y-%m-%d").date()
                    model = StockDailyPrice(
                        date=parsed_date,
                        open=float(values.get("1. open")),
                        high=float(values.get("2. high")),
                        low=float(values.get("3. low")),
                        close=float(values.get("4. close")),
                        volume=int(values.get("5. volume")),
                    )
                    validated[date_str] = model.dict()
                except (TypeError, ValueError, ValidationError) as e:
                    logger.error(f"Validation error for {symbol} on {date_str}: {e}")
                    return None

            logger.info(f"Successfully fetched and validated {len(validated)} daily entries for {symbol}")
            return validated

        except requests.exceptions.Timeout:
            logger.error(f"Timeout fetching stock data for {symbol}")
            return None
        except requests.exceptions.RequestException as e:
            logger.error("Error fetching stock data for %s (%s)", symbol, type(e).__name__)
            return None
        except (KeyError, ValueError) as e:
            logger.error("Error parsing stock data for %s (%s)", symbol, type(e).__name__)
            return None
        except Exception as e:
            logger.error("Unexpected error fetching stock data for %s (%s)", symbol, type(e).__name__)
            return None

    def get_daily_stock_data(self, symbol: str) -> Optional[Dict[str, Any]]:
        """
        Fetch daily stock data for a given symbol.

        Args:
            symbol: Stock symbol (e.g., "AAPL", "GOOGL")

        Returns:
            Dictionary containing the latest stock data with keys:
            - date: Trading date
            - open: Opening price
            - high: Highest price
            - low: Lowest price
            - close: Closing price
            - volume: Trading volume

            Returns None if data cannot be retrieved.
        """
        if not self.api_key:
            logger.error("Alpha Vantage API key is not configured")
            return None

        try:
            params = {
                "function": "TIME_SERIES_DAILY",
                "symbol": symbol.upper(),
                "apikey": self.api_key,
            }

            logger.debug(f"Fetching daily stock data for symbol: {symbol}")
            data = self._get_json(params)

            # Check for API errors
            if "Error Message" in data:
                logger.error(f"API Error: {data['Error Message']}")
                return None

            if "Note" in data:
                logger.warning(f"API Rate Limit: {data['Note']}")
                return None

            # Extract time series data
            time_series = data.get("Time Series (Daily)", {})

            if not time_series:
                logger.warning(f"No time series data returned for symbol: {symbol}")
                logger.debug(f"API Response: {data}")
                return None

            # Get the latest date
            latest_date = sorted(time_series.keys(), reverse=True)[0]
            latest = time_series[latest_date]

            result = {
                "symbol": symbol.upper(),
                "date": latest_date,
                "open": float(latest["1. open"]),
                "high": float(latest["2. high"]),
                "low": float(latest["3. low"]),
                "close": float(latest["4. close"]),
                "volume": int(latest["5. volume"]),
            }

            logger.info(f"Successfully fetched stock data for {symbol}: Close=${result['close']}")
            return result

        except requests.exceptions.Timeout:
            logger.error(f"Timeout fetching stock data for {symbol}")
            return None
        except requests.exceptions.RequestException as e:
            logger.error("Error fetching stock data for %s (%s)", symbol, type(e).__name__)
            return None
        except (KeyError, ValueError) as e:
            logger.error("Error parsing stock data for %s (%s)", symbol, type(e).__name__)
            return None
        except Exception as e:
            logger.error("Unexpected error fetching stock data for %s (%s)", symbol, type(e).__name__)
            return None

    def get_stock_price(self, symbol: str) -> Optional[StockDailyPrice]:
        """
        Fetch the latest daily stock data for a stock and return it as a validated model.

        Args:
            symbol: Stock symbol (e.g., "AAPL")

        Returns:
            StockDailyPrice model or None if data cannot be retrieved.
        """
        latest_data = self.get_daily_stock_data(symbol)
        if not latest_data:
            return None

        try:
            return StockDailyPrice.model_validate(latest_data)
        except ValidationError as e:
            logger.error(f"Failed to validate latest stock price data for {symbol}: {e}")
            return None

    def search_symbols(self, query: str, limit: int = 10) -> list[dict[str, str]]:
        """Search the market for symbol and company matches."""
        if not self.api_key:
            logger.warning("Alpha Vantage API key is not configured")
            return []

        normalized = (query or "").strip()
        if not normalized:
            return []

        try:
            params = {
                "function": "SYMBOL_SEARCH",
                "keywords": normalized,
                "apikey": self.api_key,
            }
            logger.debug(f"Searching stock symbols for query: {normalized}")
            data = self._get_json(params)

            matches = data.get("bestMatches", [])
            results: list[dict[str, str]] = []

            for match in matches[:limit]:
                symbol = (match.get("1. symbol") or "").strip()
                if not symbol:
                    continue
                results.append({
                    "symbol": symbol.upper(),
                    "name": match.get("2. name") or symbol,
                    "type": match.get("3. type") or "",
                    "region": match.get("4. region") or "",
                    "market_open": match.get("5. marketOpen") or "",
                    "market_close": match.get("6. marketClose") or "",
                    "timezone": match.get("7. timezone") or "",
                    "currency": (match.get("8. currency") or "USD").strip().upper(),
                    "match_score": match.get("9. matchScore") or "",
                    "exchange": match.get("10. exchange") or "",
                })

            logger.info(f"Found {len(results)} matches for symbol search query: {normalized}")
            return results

        except requests.exceptions.Timeout:
            logger.error(f"Timeout searching stock symbols for query: {normalized}")
            return []
        except requests.exceptions.RequestException as e:
            logger.error("Error searching stock symbols for query=%s (%s)", normalized, type(e).__name__)
            return []
        except (KeyError, ValueError, TypeError) as e:
            logger.error("Error parsing stock symbol search response for query=%s (%s)", normalized, type(e).__name__)
            return []

    def compare_stocks(self, symbols: list[str]) -> Dict[str, Optional[Dict[str, Any]]]:
        """
        Fetch stock data for multiple symbols.

        Args:
            symbols: List of stock symbols

        Returns:
            Dictionary mapping symbol to stock data (or None if fetch failed)
        """
        results = {}
        for symbol in symbols:
            results[symbol] = self.get_daily_stock_data(symbol)
        return results

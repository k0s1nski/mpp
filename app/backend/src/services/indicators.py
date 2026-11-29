"""Pure price indicators; `closes`/`highs` are ordered oldest to newest."""

from __future__ import annotations

TRADING_DAYS_PER_YEAR = 252


def sma(closes: list[float], n: int) -> float | None:
    if n <= 0 or len(closes) < n:
        return None
    return sum(closes[-n:]) / n


def sma_slope(closes: list[float], n: int, lookback: int) -> float | None:
    """SMA today minus the SMA `lookback` trading days ago."""
    if len(closes) < n + lookback:
        return None
    return sma(closes, n) - sma(closes[:-lookback], n)


def high_52w(highs: list[float]) -> float | None:
    window = highs[-TRADING_DAYS_PER_YEAR:]
    return max(window) if window else None


def drawdown(close: float, high: float) -> float:
    return 1 - close / high if high else 0.0


def percentile_rank(value: float, history: list[float]) -> float | None:
    """Share of `history` at or below `value`."""
    if not history:
        return None
    return sum(1 for item in history if item <= value) / len(history)

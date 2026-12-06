import pytest

from services.indicators import drawdown, high_52w, percentile_rank, sma, sma_slope


def test_sma_none_when_short():
    assert sma([1.0, 2.0], 3) is None


def test_sma_values():
    assert sma([1.0, 2.0, 3.0, 4.0], 2) == pytest.approx(3.5)
    assert sma([1.0, 2.0, 3.0], 3) == pytest.approx(2.0)


def test_slope_sign():
    rising = [float(value) for value in range(30)]
    falling = list(reversed(rising))
    assert sma_slope(rising, 5, 10) == pytest.approx(10.0)
    assert sma_slope(falling, 5, 10) == pytest.approx(-10.0)
    assert sma_slope(rising, 25, 10) is None  # needs n + lookback closes


def test_high_52w_uses_last_252():
    highs = [500.0] + [100.0] * 251 + [120.0]
    assert high_52w(highs) == 120.0
    assert high_52w([]) is None


def test_drawdown():
    assert drawdown(80.0, 100.0) == pytest.approx(0.2)
    assert drawdown(100.0, 100.0) == 0.0


def test_percentile_rank():
    history = [10.0, 20.0, 30.0, 40.0]
    assert percentile_rank(20.0, history) == pytest.approx(0.5)
    assert percentile_rank(5.0, history) == 0.0
    assert percentile_rank(40.0, history) == 1.0
    assert percentile_rank(1.0, []) is None

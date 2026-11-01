import pytest

import services.market_data as market_data
from utils.stockService import StockValueService


def test_alpha_vantage_is_the_configured_market_data_adapter(monkeypatch):
    monkeypatch.setattr(market_data, "MARKET_DATA_PROVIDER", "alpha_vantage")

    provider = market_data.get_market_data_provider()

    assert isinstance(provider, StockValueService)


def test_unknown_market_data_provider_fails_explicitly(monkeypatch):
    monkeypatch.setattr(market_data, "MARKET_DATA_PROVIDER", "not-configured")

    with pytest.raises(ValueError, match="Unsupported market data provider"):
        market_data.get_market_data_provider()

from services.market_data import get_market_data_provider
from services.mcp_remote import MCPMarketDataProvider


def test_market_data_adapter_uses_remote_mcp_roles():
    assert isinstance(get_market_data_provider(), MCPMarketDataProvider)

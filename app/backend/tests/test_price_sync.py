from types import SimpleNamespace

import services.price_sync as price_sync


def test_update_stocks_workflow_fetches_price_with_ticker(monkeypatch):
    stock = SimpleNamespace(id=1, name="Test Company", ticker="TEST", country=None)

    class WorkflowSession:
        def query(self, _model):
            return SimpleNamespace(all=lambda: [stock])

        def close(self):
            return None

    requested_symbols = []
    monkeypatch.setattr(price_sync, "SessionLocal", WorkflowSession)
    monkeypatch.setattr(price_sync, "run_daily_news_sync", lambda: True)
    monkeypatch.setattr(price_sync, "_save_stock_value_history", lambda *_args: {})

    class FakeMarketDataProvider:
        def get_stock_price(self, symbol):
            requested_symbols.append(symbol)
            return None

    monkeypatch.setattr(price_sync, "get_market_data_provider", FakeMarketDataProvider)

    assert price_sync.update_stocks_workflow() is True
    assert requested_symbols == ["TEST"]

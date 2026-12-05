import asyncio
import inspect
from datetime import date, timedelta

import pytest

import mcp_server.server as server
from models.schema import Account, Instrument, PriceDaily, Transaction

TODAY = date(2026, 11, 27)


@pytest.fixture
def seeded(app_db, monkeypatch):
    monkeypatch.setattr(server, "_today", lambda: TODAY)
    import services.holdings as holdings

    monkeypatch.setattr(holdings, "_today", lambda: TODAY)
    with app_db.begin() as session:
        account = Account(name="CTO", kind="cto", broker="TR")
        share = Instrument(symbol="AAA.PA", name="Alpha", kind="share")
        session.add_all([account, share])
        session.flush()
        session.add(Transaction(account_id=account.id, instrument_id=share.id, kind="buy", date=TODAY - timedelta(days=10),
                                quantity=10, unit_price=100, fees=0))
        session.add(PriceDaily(instrument_id=share.id, date=TODAY, open=110, high=110, low=110, close=110, volume=1))
    return app_db


def test_list_positions(seeded):
    [position] = server.list_positions()
    assert position["symbol"] == "AAA.PA" and position["value"] == "1100.00"
    assert "account_id" in position and "name" in position


def test_get_holding_by_symbol_is_case_insensitive(seeded):
    assert server.get_holding("aaa.pa")["instrument"]["symbol"] == "AAA.PA"


def test_get_holding_unknown_symbol_raises_value_error(seeded):
    with pytest.raises(ValueError, match="Valeur inconnue"):
        server.get_holding("ZZZ.PA")


def test_get_signals_and_performance(seeded):
    assert [item["symbol"] for item in server.get_signals()] == ["AAA.PA"]
    performance = server.get_performance()
    assert performance["start"] == (TODAY - timedelta(days=10)).isoformat()
    assert "series" not in performance and performance["last_value"] == 1100.0


def test_server_registers_exactly_four_read_only_tools():
    tools = server.mcp.list_tools()
    if inspect.isawaitable(tools):
        tools = asyncio.run(tools)
    assert sorted(tool.name for tool in tools) == ["get_holding", "get_performance", "get_signals", "list_positions"]
    assert all(tool.annotations and tool.annotations.read_only_hint for tool in tools)

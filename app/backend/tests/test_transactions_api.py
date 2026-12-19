from datetime import date, timedelta
from decimal import Decimal

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import api.instruments as instruments_api
import api.settings as settings_api
from api.accounts import router as accounts_router
from api.instruments import router as instruments_router
from api.transactions import router as transactions_router
from services.market_data import ProviderError, SymbolMatch
from auth_helpers import as_owner

SELL_TOO_MUCH = "Cette vente dépasse la quantité détenue à cette date."


@pytest.fixture
def client(app_db, monkeypatch):
    monkeypatch.setattr(settings_api, "TRUSTED_SETTINGS_ORIGINS", ("http://testserver",))
    scheduled: list[int] = []
    monkeypatch.setattr(instruments_api, "run_collection",
                        lambda instrument_id=None, **options: scheduled.append(instrument_id))
    app = as_owner(FastAPI())
    for router in (accounts_router, instruments_router, transactions_router):
        app.include_router(router)
    test_client = TestClient(app, headers={"Origin": "http://testserver"})
    test_client.scheduled = scheduled
    return test_client


def _account(client, kind="cto", name=None):
    response = client.post("/api/accounts", json={"name": name or kind, "kind": kind, "broker": "Broker"})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _instrument(client, symbol="SOP.PA", kind="share", **extra):
    response = client.post("/api/instruments", json={"symbol": symbol, "name": symbol, "kind": kind, **extra})
    assert response.status_code in {200, 201}, response.text
    return response.json()["id"]


def _tx(client, **body):
    return client.post("/api/transactions", json=body)


def _buy(client, account_id, instrument_id, day="2026-01-10", quantity=10, unit_price=100, **extra):
    return _tx(client, account_id=account_id, instrument_id=instrument_id, kind="buy", date=day,
               quantity=quantity, unit_price=unit_price, **extra)


def test_buy_with_amount_computes_quantity(client):
    account, instrument = _account(client), _instrument(client)
    response = _tx(client, account_id=account, instrument_id=instrument, kind="buy", date="2026-01-10",
                   amount=1002, unit_price=100, fees=2)
    assert response.status_code == 201, response.text
    assert Decimal(response.json()["quantity"]) == Decimal("10")


def test_sell_more_than_held_is_rejected(client):
    account, instrument = _account(client), _instrument(client)
    assert _buy(client, account, instrument).status_code == 201
    response = _tx(client, account_id=account, instrument_id=instrument, kind="sell", date="2026-02-01",
                   quantity=11, unit_price=120)
    assert response.status_code == 422
    assert response.json()["detail"] == SELL_TOO_MUCH


def test_sell_before_first_buy_is_rejected(client):
    account, instrument = _account(client), _instrument(client)
    assert _buy(client, account, instrument, day="2026-03-01").status_code == 201
    response = _tx(client, account_id=account, instrument_id=instrument, kind="sell", date="2026-02-01",
                   quantity=1, unit_price=120)
    assert response.status_code == 422
    assert response.json()["detail"] == SELL_TOO_MUCH


def test_sell_in_another_account_is_rejected(client):
    cto, other = _account(client), _account(client, name="Other CTO")
    instrument = _instrument(client)
    assert _buy(client, cto, instrument).status_code == 201
    response = _tx(client, account_id=other, instrument_id=instrument, kind="sell", date="2026-02-01",
                   quantity=1, unit_price=120)
    assert response.status_code == 422


def test_same_day_buy_then_sell_is_accepted(client):
    account, instrument = _account(client), _instrument(client)
    assert _tx(client, account_id=account, instrument_id=instrument, kind="sell", date="2026-01-10",
               quantity=5, unit_price=120).status_code == 422
    assert _buy(client, account, instrument).status_code == 201
    assert _tx(client, account_id=account, instrument_id=instrument, kind="sell", date="2026-01-10",
               quantity=5, unit_price=120).status_code == 201


def test_deleting_a_buy_that_a_later_sell_needs_is_rejected(client):
    account, instrument = _account(client), _instrument(client)
    buy_id = _buy(client, account, instrument).json()["id"]
    assert _tx(client, account_id=account, instrument_id=instrument, kind="sell", date="2026-02-01",
               quantity=4, unit_price=120).status_code == 201
    assert client.delete(f"/api/transactions/{buy_id}").status_code == 422
    assert len(client.get("/api/transactions").json()) == 2


def test_editing_a_buy_below_later_sells_is_rejected(client):
    account, instrument = _account(client), _instrument(client)
    buy_id = _buy(client, account, instrument).json()["id"]
    _tx(client, account_id=account, instrument_id=instrument, kind="sell", date="2026-02-01",
        quantity=8, unit_price=120)
    assert client.patch(f"/api/transactions/{buy_id}", json={"quantity": 5}).status_code == 422
    assert client.patch(f"/api/transactions/{buy_id}", json={"quantity": 9}).status_code == 200


def test_unlock_date_rejected_on_cto(client):
    account, instrument = _account(client), _instrument(client)
    response = _buy(client, account, instrument, unlock_date="2031-01-10")
    assert response.status_code == 422


def test_unlock_date_accepted_on_employee_savings(client):
    account = _account(client, kind="employee_savings")
    share = _instrument(client)
    fund = _instrument(client, symbol="FCPE-SOPRA", kind="fund", tracks_symbol="SOP.PA")
    response = _buy(client, account, fund, unit_price=50, unlock_date="2031-01-10")
    assert response.status_code == 201, response.text
    assert response.json()["unlock_date"] == "2031-01-10"
    assert client.get("/api/instruments").json()[1]["tracks_instrument_id"] == share


def test_future_date_rejected(client):
    account, instrument = _account(client), _instrument(client)
    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    assert _buy(client, account, instrument, day=tomorrow).status_code == 422


def test_buy_requires_positive_price_and_quantity(client):
    account, instrument = _account(client), _instrument(client)
    assert _buy(client, account, instrument, unit_price=0).status_code == 422
    assert _tx(client, account_id=account, instrument_id=instrument, kind="buy", date="2026-01-10",
               unit_price=10).status_code == 422
    assert _tx(client, account_id=account, kind="buy", date="2026-01-10", quantity=1, unit_price=10).status_code == 422


def test_dividend_needs_amount(client):
    account, instrument = _account(client), _instrument(client)
    assert _tx(client, account_id=account, instrument_id=instrument, kind="dividend",
               date="2026-01-10").status_code == 422
    assert _tx(client, account_id=account, instrument_id=instrument, kind="dividend", date="2026-01-10",
               amount=12.5).status_code == 201
    assert _tx(client, account_id=account, kind="deposit", date="2026-01-10", amount=1000).status_code == 201


def test_nav_rejected_for_shares(client):
    share = _instrument(client)
    assert client.post(f"/api/instruments/{share}/nav", json={"date": "2026-11-01", "nav": 50}).status_code == 422


def test_nav_saved_for_funds_and_replaced_on_same_day(client):
    _instrument(client)
    fund = _instrument(client, symbol="FCPE-SOPRA", kind="fund", tracks_symbol="SOP.PA")
    assert client.post(f"/api/instruments/{fund}/nav", json={"date": "2026-11-01", "nav": 50}).status_code == 201
    assert client.post(f"/api/instruments/{fund}/nav", json={"date": "2026-11-01", "nav": 51}).status_code == 201
    navs = client.get(f"/api/instruments/{fund}/nav").json()
    assert [(item["date"], Decimal(item["nav"])) for item in navs] == [("2026-11-01", Decimal("51"))]


def test_adding_instrument_schedules_collection(client):
    instrument = _instrument(client)
    assert client.scheduled == [instrument]
    assert _instrument(client) == instrument  # idempotent on symbol
    assert client.scheduled == [instrument]


def test_search_returns_matches_and_maps_provider_errors(client, monkeypatch):
    class Provider:
        def search(self, query, limit=10):
            if query == "down":
                raise ProviderError("down")
            return [SymbolMatch("SOP.PA", "Sopra Steria Group", "PAR", "share")]

    monkeypatch.setattr(instruments_api, "get_market_data_provider", lambda: Provider())
    assert client.get("/api/instruments/search?query=sopra").json()[0]["symbol"] == "SOP.PA"
    assert client.get("/api/instruments/search?query=down").status_code == 502


def test_mutations_require_same_origin(client):
    response = client.post("/api/accounts", json={"name": "x", "kind": "cto", "broker": "b"},
                           headers={"Origin": "http://evil"})
    assert response.status_code == 403


def test_duplicate_account_name_conflicts(client):
    _account(client)
    assert client.post("/api/accounts", json={"name": "cto", "kind": "cto", "broker": "b"}).status_code == 409


def test_buy_by_amount_rounds_quantity_to_six_decimals_and_can_be_sold_out(client):
    account, instrument = _account(client), _instrument(client)
    bought = _tx(client, account_id=account, instrument_id=instrument, kind="buy", date="2026-01-10",
                 amount=1000, unit_price=3)
    assert bought.json()["quantity"] == "333.333333"
    sold = _tx(client, account_id=account, instrument_id=instrument, kind="sell", date="2026-02-01",
               quantity="333.333333", unit_price=3)
    assert sold.status_code == 201


def test_quantity_with_more_than_six_decimals_is_rejected(client):
    account, instrument = _account(client), _instrument(client)
    assert _buy(client, account, instrument, quantity="1.1234567").status_code == 422


def test_accounts_accept_pea_bank_kinds_and_plans(client):
    pea = client.post("/api/accounts", json={"name": "PEA", "kind": "pea", "broker": "Trade Republic"})
    assert pea.status_code == 201
    assert pea.json() | {"plan": None, "currency": "EUR", "iban_masked": None} == pea.json()
    peg = client.post("/api/accounts", json={"name": "PEG", "kind": "employee_savings", "broker": "Amundi", "plan": "peg"})
    assert peg.status_code == 201 and peg.json()["plan"] == "peg"
    assert "iban" not in peg.json() and "iban_hash" not in peg.json()
    assert client.post("/api/accounts", json={"name": "Courant", "kind": "current", "broker": "Banque"}).status_code == 201
    bad_plan = client.post("/api/accounts", json={"name": "X", "kind": "cto", "broker": "b", "plan": "pee"})
    assert bad_plan.status_code == 422

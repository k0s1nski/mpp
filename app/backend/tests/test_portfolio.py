from datetime import date
from decimal import Decimal

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from api.portfolio import PositionCreate, PositionUpdate, router
from database.init_db import get_session
from models.stocks import Base, Stock, StockValue
from services.portfolio import (
    create_purchase_lot,
    get_portfolio,
    get_portfolio_performance,
    update_purchase_lot,
)


@pytest.fixture
def portfolio_db():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine, expire_on_commit=False)()
    yield session
    session.close()
    engine.dispose()


def test_create_lot_computes_fractional_quantity_from_invested_amount(portfolio_db):
    lot = create_purchase_lot(
        portfolio_db,
        ticker="ACME",
        purchase_date=date(2026, 1, 5),
        purchase_price=Decimal("125"),
        invested_amount=Decimal("500"),
        currency="EUR",
    )

    assert lot.quantity == Decimal("4")
    assert lot.purchase_price == Decimal("125")


def test_ticker_with_ambiguous_exchange_requires_listing_selection(portfolio_db):
    portfolio_db.add_all(
        [
            Stock(name="Company A", ticker="DUP", exchange="NYSE", currency="USD"),
            Stock(name="Company B", ticker="DUP", exchange="NASDAQ", currency="USD"),
        ]
    )
    portfolio_db.commit()

    with pytest.raises(ValueError, match="provide the exchange"):
        create_purchase_lot(
            portfolio_db,
            ticker="DUP",
            purchase_date=date(2026, 1, 5),
            purchase_price=Decimal("10"),
            quantity=Decimal("1"),
            currency="USD",
        )

    lot = create_purchase_lot(
        portfolio_db,
        ticker="DUP",
        purchase_date=date(2026, 1, 5),
        purchase_price=Decimal("10"),
        quantity=Decimal("1"),
        currency="USD",
        exchange="NASDAQ",
    )
    assert lot.stock.exchange == "NASDAQ"


def test_adding_lot_reactivates_existing_stock_for_following(portfolio_db):
    stock = Stock(name="Dormant", ticker="DORM", exchange="XETRA", currency="EUR", is_active=False)
    portfolio_db.add(stock)
    portfolio_db.commit()

    create_purchase_lot(
        portfolio_db,
        ticker="DORM",
        purchase_date=date(2026, 1, 5),
        purchase_price=Decimal("10"),
        quantity=Decimal("1"),
        currency="EUR",
        exchange="XETRA",
    )

    assert stock.is_active is True


@pytest.mark.parametrize(
    "values",
    [
        {"quantity": None, "invested_amount": None},
        {"quantity": Decimal("2"), "invested_amount": Decimal("100")},
    ],
)
def test_create_lot_requires_exactly_one_quantity_input(portfolio_db, values):
    with pytest.raises(ValueError, match="exactly one"):
        create_purchase_lot(
            portfolio_db,
            ticker="ACME",
            purchase_date=date(2026, 1, 5),
            purchase_price=Decimal("25"),
            currency="EUR",
            **values,
        )


def test_portfolio_aggregates_lots_and_uses_latest_price(portfolio_db):
    first = create_purchase_lot(
        portfolio_db,
        ticker="ACME",
        purchase_date=date(2026, 1, 5),
        purchase_price=Decimal("100"),
        quantity=Decimal("2"),
        currency="EUR",
    )
    second = create_purchase_lot(
        portfolio_db,
        ticker="ACME",
        purchase_date=date(2026, 2, 5),
        purchase_price=Decimal("150"),
        invested_amount=Decimal("300"),
        currency="EUR",
    )
    stock = portfolio_db.query(Stock).filter_by(id=first.stock_id).one()
    portfolio_db.add_all(
        [
            StockValue(
                stock_id=stock.id,
                date=date(2026, 2, 6),
                open=159,
                high=161,
                low=157,
                close=160,
                volume=100,
                currency="EUR",
                provider="alpha_vantage",
            ),
            StockValue(
                stock_id=stock.id,
                date=date(2026, 2, 7),
                open=169,
                high=171,
                low=167,
                close=170,
                volume=100,
                currency="EUR",
                provider="alpha_vantage",
            ),
        ]
    )
    portfolio_db.commit()

    portfolio = get_portfolio(portfolio_db)
    position = portfolio["positions"][0]

    assert second.stock_id == first.stock_id
    assert len(position["lots"]) == 2
    assert position["quantity"] == 4
    assert position["invested_amount"] == 500
    assert position["average_cost_per_share"] == 125
    assert position["current_price"] == 170
    assert position["current_value"] == 680
    assert position["gain_loss"] == 180
    assert position["gain_loss_percent"] == 36
    assert position["daily_change"] == 40
    assert position["daily_change_percent"] == 6.25
    assert position["weight_percent"] == 100
    assert portfolio["totals"]["current_value"] == 680
    assert portfolio["totals"]["daily_change"] == 40


def test_portfolio_does_not_invent_current_value_without_price(portfolio_db):
    create_purchase_lot(
        portfolio_db,
        ticker="NO_PRICE",
        purchase_date=date(2026, 1, 5),
        purchase_price=Decimal("10"),
        quantity=Decimal("3"),
        currency="EUR",
    )

    portfolio = get_portfolio(portfolio_db)
    position = portfolio["positions"][0]

    assert position["current_value"] is None
    assert position["gain_loss"] is None
    assert position["weight_percent"] is None
    assert portfolio["totals"]["current_value"] is None


def test_latest_close_before_the_purchase_is_used_as_current_price(portfolio_db):
    lot = create_purchase_lot(
        portfolio_db,
        ticker="LATE",
        purchase_date=date(2026, 1, 5),
        purchase_price=Decimal("10"),
        quantity=Decimal("1"),
        currency="EUR",
    )
    portfolio_db.add(
        StockValue(
            stock_id=lot.stock_id,
            date=date(2026, 1, 2),
            open=8,
            high=9,
            low=7,
            close=8,
            volume=100,
            currency="EUR",
            provider="alpha_vantage",
        )
    )
    portfolio_db.commit()

    position = get_portfolio(portfolio_db)["positions"][0]

    # Bought on 5 Jan with only the 2 Jan close known: show that close and value it.
    assert position["current_price"] == 8
    assert position["current_price_date"] == "2026-01-02"
    assert position["current_value"] == 8
    assert position["gain_loss"] == -2
    assert position["daily_change"] is None  # needs two closes


def test_portfolio_suppresses_mixed_currency_totals_without_fx(portfolio_db):
    for symbol, currency in (("EU", "EUR"), ("US", "USD")):
        create_purchase_lot(
            portfolio_db,
            ticker=symbol,
            purchase_date=date(2026, 1, 5),
            purchase_price=Decimal("10"),
            quantity=Decimal("1"),
            currency=currency,
        )

    portfolio = get_portfolio(portfolio_db)

    assert portfolio["requires_fx_conversion"] is True
    assert portfolio["totals"]["invested_amount"] is None
    assert portfolio["totals"]["current_value"] is None
    assert set(portfolio["currency_totals"]) == {"EUR", "USD"}


def test_performance_series_reflects_lot_dates_and_daily_prices(portfolio_db):
    lot = create_purchase_lot(
        portfolio_db,
        ticker="ACME",
        purchase_date=date(2026, 1, 2),
        purchase_price=Decimal("10"),
        quantity=Decimal("2"),
        currency="EUR",
    )
    portfolio_db.add_all(
        [
            StockValue(
                stock_id=lot.stock_id,
                date=date(2026, 1, 2),
                open=10,
                high=11,
                low=9,
                close=11,
                volume=100,
                currency="EUR",
                provider="alpha_vantage",
            ),
            StockValue(
                stock_id=lot.stock_id,
                date=date(2026, 1, 3),
                open=11,
                high=12,
                low=10,
                close=12,
                volume=100,
                currency="EUR",
                provider="alpha_vantage",
            ),
        ]
    )
    portfolio_db.commit()

    series = get_portfolio_performance(portfolio_db)

    assert series["requires_fx_conversion"] is False
    assert series["points"] == [
        {"date": "2026-01-02", "value": 22.0, "invested_amount": 20.0},
        {"date": "2026-01-03", "value": 24.0, "invested_amount": 20.0},
    ]


def test_update_lot_can_change_invested_amount_and_price(portfolio_db):
    lot = create_purchase_lot(
        portfolio_db,
        ticker="ACME",
        purchase_date=date(2026, 1, 5),
        purchase_price=Decimal("25"),
        quantity=Decimal("4"),
        currency="EUR",
    )

    updated = update_purchase_lot(
        portfolio_db,
        lot,
        purchase_price=Decimal("50"),
        invested_amount=Decimal("300"),
    )

    assert updated.purchase_price == Decimal("50")
    assert updated.quantity == Decimal("6")


def test_position_schemas_require_one_share_input():
    common = {
        "ticker": "ACME",
        "buying_date": date(2026, 1, 5),
        "buying_price_per_share": Decimal("10"),
    }

    with pytest.raises(ValueError, match="exactly one"):
        PositionCreate(**common)
    with pytest.raises(ValueError, match="exactly one"):
        PositionCreate(**common, quantity=1, invested_amount=10)
    with pytest.raises(ValueError, match="only one"):
        PositionUpdate(quantity=1, invested_amount=10)


def test_position_http_api_supports_create_update_and_delete(portfolio_db):
    engine = portfolio_db.get_bind()
    testing_session = sessionmaker(bind=engine, expire_on_commit=False)

    def override_session():
        with testing_session() as session:
            yield session

    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_session] = override_session
    client = TestClient(app)

    created = client.post(
        "/api/positions",
        json={
            "ticker": "API",
            "buying_date": "2026-03-01",
            "buying_price_per_share": 25,
            "invested_amount": 100,
            "currency": "EUR",
        },
    )
    assert created.status_code == 201
    lot = created.json()
    assert lot["ticker"] == "API"
    assert lot["quantity"] == 4
    assert client.get("/api/portfolio").json()["positions"][0]["invested_amount"] == 100

    updated = client.patch(f"/api/positions/{lot['id']}", json={"quantity": 5})
    assert updated.status_code == 200
    assert updated.json()["quantity"] == 5

    deleted = client.delete(f"/api/positions/{lot['id']}")
    assert deleted.status_code == 204
    assert client.delete(f"/api/positions/{lot['id']}").status_code == 404


def test_saving_a_purchase_fetches_that_stocks_prices_in_the_background(portfolio_db, monkeypatch):
    import api.portfolio as portfolio_api

    testing_session = sessionmaker(bind=portfolio_db.get_bind(), expire_on_commit=False)

    def override_session():
        with testing_session() as session:
            yield session

    fetched = []
    monkeypatch.setattr(portfolio_api, "collect_historical_stock_prices", lambda stock_id: fetched.append(stock_id) or {"rows_saved": 3})
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_session] = override_session
    client = TestClient(app)

    lot = client.post("/api/positions", json={"ticker": "AIR.PA", "buying_date": "2026-11-28", "buying_price_per_share": 150, "quantity": 2}).json()
    assert fetched == [lot["stock_id"]]

    client.patch(f"/api/positions/{lot['id']}", json={"quantity": 3})
    assert fetched == [lot["stock_id"]]  # no date change: no new fetch

    client.patch(f"/api/positions/{lot['id']}", json={"buying_date": "2026-06-01"})
    assert fetched == [lot["stock_id"]] * 2


def test_a_failed_background_price_fetch_does_not_break_the_purchase(monkeypatch):
    import api.portfolio as portfolio_api

    def explode(_stock_id):
        raise RuntimeError("provider down")

    monkeypatch.setattr(portfolio_api, "collect_historical_stock_prices", explode)
    portfolio_api.fetch_prices_for_stock(1)  # logs, does not raise


def test_company_name_from_the_form_names_the_stock(portfolio_db):
    lot = create_purchase_lot(portfolio_db, ticker="SOP.PA", purchase_date=date(2026, 11, 27), purchase_price=Decimal("170"), quantity=Decimal("1"), currency="EUR", company_name="  Sopra Steria Group  ")
    assert get_portfolio(portfolio_db)["positions"][0]["name"] == "Sopra Steria Group"

    # A later purchase with another name does not rename a stock that already has one.
    create_purchase_lot(portfolio_db, ticker="SOP.PA", purchase_date=date(2026, 11, 28), purchase_price=Decimal("171"), quantity=Decimal("1"), currency="EUR", company_name="Something else")
    stock = portfolio_db.get(Stock, lot.stock_id)
    assert stock.company_name == "Sopra Steria Group"


def test_ticker_named_stock_gets_its_company_name_on_a_later_purchase(portfolio_db):
    lot = create_purchase_lot(portfolio_db, ticker="SOP.PA", purchase_date=date(2026, 11, 27), purchase_price=Decimal("170"), quantity=Decimal("1"), currency="EUR")
    assert portfolio_db.get(Stock, lot.stock_id).company_name == "SOP.PA"
    create_purchase_lot(portfolio_db, ticker="SOP.PA", purchase_date=date(2026, 11, 28), purchase_price=Decimal("171"), quantity=Decimal("1"), currency="EUR", company_name="Sopra Steria Group")
    assert portfolio_db.get(Stock, lot.stock_id).company_name == "Sopra Steria Group"


@pytest.mark.parametrize(
    ("matches", "expected"),
    [
        ([{"symbol": "SOP.XETRA", "name": "Wrong listing"}, {"symbol": "SOP.PA", "name": "Sopra Steria Group"}], "Sopra Steria Group"),
        ([{"symbol": "SOPR.PA", "name": "Not an exact match"}], "SOP.PA"),
        ([], "SOP.PA"),
    ],
)
def test_background_lookup_fills_a_missing_name_from_an_exact_symbol_match(portfolio_db, monkeypatch, matches, expected):
    import api.portfolio as portfolio_api

    lot = create_purchase_lot(portfolio_db, ticker="SOP.PA", purchase_date=date(2026, 11, 27), purchase_price=Decimal("170"), quantity=Decimal("1"), currency="EUR")
    portfolio_db.commit()
    monkeypatch.setattr(portfolio_api, "SessionLocal", sessionmaker(bind=portfolio_db.get_bind()))

    class Provider:
        def search_symbols(self, query, limit=10):
            assert query == "SOP.PA"
            return matches

    monkeypatch.setattr(portfolio_api, "get_market_data_provider", Provider)
    portfolio_api.fill_company_name(lot.stock_id)

    portfolio_db.expire_all()
    assert portfolio_db.get(Stock, lot.stock_id).company_name == expected


def test_background_lookup_skips_stocks_that_already_have_a_name(portfolio_db, monkeypatch):
    import api.portfolio as portfolio_api

    lot = create_purchase_lot(portfolio_db, ticker="SOP.PA", purchase_date=date(2026, 11, 27), purchase_price=Decimal("170"), quantity=Decimal("1"), currency="EUR", company_name="Sopra Steria Group")
    portfolio_db.commit()
    monkeypatch.setattr(portfolio_api, "SessionLocal", sessionmaker(bind=portfolio_db.get_bind()))
    monkeypatch.setattr(portfolio_api, "get_market_data_provider", lambda: pytest.fail("no lookup needed"))
    portfolio_api.fill_company_name(lot.stock_id)

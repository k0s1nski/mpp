import json
from datetime import date
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import agents as agents
from models.stocks import (
    Base,
    NewsArticle,
    NewsArticleIndustry,
    NewsArticleStock,
    NewsReport,
    Stock,
)


@pytest.fixture
def db_factory(monkeypatch):
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    testing_session = sessionmaker(bind=engine, expire_on_commit=False)
    monkeypatch.setattr(agents, "SessionLocal", testing_session)
    yield testing_session
    engine.dispose()


def test_update_stocks_workflow_fetches_price_with_ticker(monkeypatch):
    stock = SimpleNamespace(id=1, name="Test Company", ticker="TEST", country=None)

    class WorkflowSession:
        def query(self, _model):
            return SimpleNamespace(all=lambda: [stock])

        def close(self):
            return None

    requested_symbols = []
    monkeypatch.setattr(agents, "SessionLocal", WorkflowSession)
    monkeypatch.setattr(agents, "run_daily_news_sync", lambda: True)
    monkeypatch.setattr(agents, "_save_stock_value_history", lambda *_args: {})

    class FakeMarketDataProvider:
        def get_stock_price(self, symbol):
            requested_symbols.append(symbol)
            return None

    monkeypatch.setattr(agents, "get_market_data_provider", FakeMarketDataProvider)

    assert agents.update_stocks_workflow() is True
    assert requested_symbols == ["TEST"]


def test_daily_sync_fetches_stock_and_unique_industry_and_writes_separate_reports(
    db_factory, monkeypatch
):
    with db_factory() as session:
        first_stock = Stock(
            name="Alpha", ticker="AAA", exchange="NYSE", industries=["Technology", "Healthcare"]
        )
        second_stock = Stock(
            name="Beta", ticker="BBB", exchange="NASDAQ", industries=["Technology", "Energy"]
        )
        session.add_all([first_stock, second_stock])
        session.commit()
        first_stock_id, second_stock_id = first_stock.id, second_stock.id

    stock_queries = []
    industry_queries = []
    query_windows = []
    shared_article = {
        "uuid": "marketaux-shared-1",
        "title": "Technology market update",
        "description": "Shared across stock and industry scopes.",
        "source": "Example Wire",
        "url": "https://example.com/shared-update",
        "published_at": "2026-10-04T08:00:00Z",
        "entities": [{"symbol": "AAA", "match_score": 12.5, "sentiment_score": 0.3}],
    }

    def stock_news(*, stock_name, **kwargs):
        stock_queries.append(stock_name)
        query_windows.append((kwargs["published_after"], kwargs["published_before"]))
        return {"data": [shared_article]}

    def industry_news(*, industry, **kwargs):
        industry_queries.append(industry)
        query_windows.append((kwargs["published_after"], kwargs["published_before"]))
        return {"data": [shared_article]}

    monkeypatch.setattr(agents, "get_stock_news", stock_news)
    monkeypatch.setattr(agents, "get_industry_news", industry_news)
    monkeypatch.setattr(agents, "sleep", lambda _seconds: None)

    sync_day = date(2026, 10, 4)
    assert agents.run_daily_news_sync(sync_day) is True
    assert agents.run_daily_news_sync(sync_day) is True

    with db_factory() as session:
        articles = session.query(NewsArticle).all()
        stock_links = session.query(NewsArticleStock).all()
        industry_links = session.query(NewsArticleIndustry).all()
        reports = session.query(NewsReport).order_by(NewsReport.report_type, NewsReport.scope_key).all()
        from api.websocket_handler import get_news_reports
        api_reports = get_news_reports(sync_day, session)

    assert stock_queries == ["AAA", "BBB"]
    assert industry_queries == ["Energy", "Healthcare", "Technology"]
    assert len(set(query_windows)) == 1
    assert query_windows[0][0] == "2026-10-04T00:00:00Z"
    assert len(articles) == 1
    assert {link.stock_id for link in stock_links} == {first_stock_id, second_stock_id}
    assert len(industry_links) == 3
    assert [(report.report_type, report.scope_key, report.article_count) for report in reports] == [
        ("industry", "Energy", 1),
        ("industry", "Healthcare", 1),
        ("industry", "Technology", 1),
        ("stock", str(first_stock_id), 1),
        ("stock", str(second_stock_id), 1),
    ]
    assert json.loads(reports[0].article_ids_json) == [articles[0].id]
    assert len(api_reports["stock_reports"]) == 2
    assert len(api_reports["industry_reports"]) == 3
    assert api_reports["stock_reports"][0]["articles"][0]["url"] == "https://example.com/shared-update"


def test_database_news_lock_rejects_a_second_owner(db_factory):
    first_session = db_factory()
    second_session = db_factory()
    try:
        first_owner = agents._acquire_news_sync_lock(first_session, "news-lock-test")
        second_owner = agents._acquire_news_sync_lock(second_session, "news-lock-test")

        assert first_owner is not None
        assert second_owner is None

        agents._release_news_sync_lock(first_session, "news-lock-test", first_owner)
        assert agents._acquire_news_sync_lock(second_session, "news-lock-test") is not None
    finally:
        first_session.close()
        second_session.close()


def test_daily_sync_writes_empty_stock_report_when_ticker_is_missing(db_factory, monkeypatch):
    with db_factory() as session:
        stock = Stock(name="No Ticker Company", ticker="", exchange="UNKNOWN")
        session.add(stock)
        session.commit()
        stock_id = stock.id

    monkeypatch.setattr(
        agents,
        "get_stock_news",
        lambda **_kwargs: pytest.fail("news should not be queried without a ticker"),
    )
    monkeypatch.setattr(
        agents,
        "get_industry_news",
        lambda **_kwargs: pytest.fail("industry should not be queried without an industry"),
    )

    assert agents.run_daily_news_sync(date(2026, 10, 5)) is True

    with db_factory() as session:
        report = session.query(NewsReport).filter_by(
            report_date=date(2026, 10, 5), report_type="stock", scope_key=str(stock_id)
        ).one()
    assert report.scope_label == "No Ticker Company"
    assert report.article_count == 0
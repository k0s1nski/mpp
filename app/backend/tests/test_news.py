from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import services.news as news
from api.news import router as news_router
from models.schema import Account, Instrument, NewsArticle, NewsArticleInstrument, Transaction
from services.market_data import NewsItem, ProviderError
from services.news import classify_relevance, collect_news, fetch_google_rss, short_name
from auth_helpers import as_owner

TODAY = date(2026, 11, 27)
NOW = datetime(2026, 11, 27, 9, tzinfo=timezone.utc)

RSS = b"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>Google News</title>
<item><title>Sopra Steria remporte un contrat - Les Echos</title><link>https://news.google.com/a</link>
<pubDate>Thu, 26 Nov 2026 08:00:00 GMT</pubDate><source url="https://lesechos.fr">Les Echos</source></item>
<item><title>Le CAC 40 termine en baisse - Boursorama</title><link>https://news.google.com/b</link>
<pubDate>Wed, 25 Nov 2026 17:40:00 GMT</pubDate><source url="https://boursorama.com">Boursorama</source></item>
</channel></rss>"""


class FakeResponse:
    def __init__(self, body):
        self.body = body

    def read(self, size=-1):
        return self.body if size is None or size < 0 else self.body[:size]

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False


class FakeLLM:
    def __init__(self, answer=None, error=None):
        self.answer, self.error, self.calls = answer, error, []

    def invoke(self, messages):
        self.calls.append(messages)
        if self.error:
            raise self.error

        class Message:
            content = self.answer

        return Message()


def test_rss_parsing():
    requested = []

    def opener(url, timeout):
        requested.append((url, timeout))
        return FakeResponse(RSS)

    items = fetch_google_rss("Sopra Steria", opener=opener)
    assert [item.title for item in items] == ["Sopra Steria remporte un contrat - Les Echos", "Le CAC 40 termine en baisse - Boursorama"]
    assert items[0].source == "Les Echos"
    assert items[0].published_at == datetime(2026, 11, 26, 8, tzinfo=timezone.utc)
    assert "q=%22Sopra%20Steria%22" in requested[0][0] and "hl=fr" in requested[0][0]
    assert requested[0][1] == 10


def test_rss_with_entity_expansion_is_refused():
    bomb = (b'<?xml version="1.0"?><!DOCTYPE r [<!ENTITY a "aaaaaaaaaa"><!ENTITY b "&a;&a;&a;&a;&a;&a;">]>'
            b'<rss><channel><item><title>&b;</title><link>https://x</link></item></channel></rss>')
    with pytest.raises(ValueError):
        fetch_google_rss("Sopra Steria", opener=lambda url, timeout: FakeResponse(bomb))


def test_rss_larger_than_the_limit_is_refused(monkeypatch):
    monkeypatch.setattr(news, "RSS_MAX_BYTES", 16)
    with pytest.raises(ValueError):
        fetch_google_rss("Sopra Steria", opener=lambda url, timeout: FakeResponse(RSS))


def test_short_name_drops_corporate_suffixes():
    assert short_name("Sopra Steria Group") == "Sopra Steria"
    assert short_name("Airbus SE") == "Airbus"
    assert short_name("LVMH Moët Hennessy Louis Vuitton S.A.") == "LVMH Moët Hennessy Louis Vuitton"


def test_relevance_uses_llm_booleans():
    items = [NewsItem("u1", "Contrat géant", None, None), NewsItem("u2", "Sopra Steria recrute", None, None)]
    llm = FakeLLM("```json\n[true, false]\n```")
    assert classify_relevance(items, "Sopra Steria", llm=llm) == [True, False]
    assert len(llm.calls) == 1


def test_relevance_falls_back_to_name_match_on_llm_error():
    items = [NewsItem("u1", "Sopra Steria signe", None, None), NewsItem("u2", "Le CAC recule", None, None)]
    assert classify_relevance(items, "Sopra Steria", llm=FakeLLM(error=RuntimeError("down"))) == [True, False]


def test_relevance_falls_back_on_length_mismatch():
    items = [NewsItem("u1", "Sopra Steria signe", None, None), NewsItem("u2", "Le CAC recule", None, None)]
    assert classify_relevance(items, "Sopra Steria", llm=FakeLLM("[true]")) == [True, False]
    assert classify_relevance(items, "Sopra Steria", llm=FakeLLM("not json")) == [True, False]


def test_relevance_empty_input_makes_no_call():
    llm = FakeLLM("[]")
    assert classify_relevance([], "X", llm=llm) == []
    assert llm.calls == []


class FakeProvider:
    def __init__(self, items=None, error=False):
        self.items, self.error = items or [], error

    def news(self, symbol):
        if self.error:
            raise ProviderError("yahoo down")
        return self.items


@pytest.fixture
def held(app_db):
    with app_db.begin() as session:
        account = Account(name="PEE", kind="employee_savings", broker="Amundi")
        sop = Instrument(symbol="SOP.PA", name="Sopra Steria Group", kind="share")
        session.add_all([account, sop])
        session.flush()
        fund = Instrument(symbol="FCPE", name="FCPE Sopra", kind="fund", tracks_instrument_id=sop.id)
        session.add(fund)
        session.flush()
        session.add(Transaction(account_id=account.id, instrument_id=fund.id, kind="buy", date=date(2026, 1, 5),
                                quantity=10, unit_price=40, fees=0))
        ids = {"sop": sop.id, "fund": fund.id}
    return app_db, ids


def test_dedup_by_url_across_providers_and_runs(held, monkeypatch):
    app_db, ids = held
    recent = NOW - timedelta(days=1)
    yahoo_items = [NewsItem("https://same", "Sopra Steria signe", "Yahoo", recent),
                   NewsItem("https://old", "Sopra Steria en 2020", "Yahoo", NOW - timedelta(days=30))]
    monkeypatch.setattr(news, "fetch_google_rss", lambda name: [NewsItem("https://same", "Sopra Steria signe", "G", recent),
                                                               NewsItem("https://other", "CAC 40", "G", recent)])
    monkeypatch.setattr(news, "_now", lambda: NOW)
    llm = FakeLLM("[true, false]")
    with app_db() as session:
        detail = collect_news(session, FakeProvider(yahoo_items), None, TODAY, llm=llm)
        session.commit()
        assert detail["saved"] == 2
        assert {row.url: row.relevant for row in session.query(NewsArticle)} == {"https://same": True, "https://other": False}
        assert session.query(NewsArticleInstrument).filter_by(instrument_id=ids["sop"]).count() == 2
        # second run: nothing new to classify
        assert collect_news(session, FakeProvider(yahoo_items), None, TODAY, llm=FakeLLM(error=AssertionError))["saved"] == 0


def test_provider_failure_is_a_warning(held, monkeypatch):
    app_db, _ = held
    monkeypatch.setattr(news, "fetch_google_rss", lambda name: [])
    with app_db() as session:
        detail = collect_news(session, FakeProvider(error=True), None, TODAY, llm=FakeLLM("[]"))
    assert detail["warnings"] == {"SOP.PA": ["yahoo: yahoo down"]}
    assert "errors" not in detail


def test_news_api_returns_relevant_only(held, monkeypatch):
    app_db, ids = held
    monkeypatch.setattr(news, "fetch_google_rss", lambda name: [])
    monkeypatch.setattr(news, "_now", lambda: NOW)
    items = [NewsItem("https://a", "Sopra Steria A", "Y", NOW - timedelta(days=1)),
             NewsItem("https://b", "Autre", "Y", NOW - timedelta(hours=2))]
    with app_db() as session:
        collect_news(session, FakeProvider(items), None, TODAY, llm=FakeLLM("[true, true]"))
        session.add(NewsArticle(url="https://c", title="Hors sujet", provider="yahoo", relevant=False,
                                published_at=NOW))
        session.commit()
    app = as_owner(FastAPI())
    app.include_router(news_router)
    client = TestClient(app)
    body = client.get(f"/api/news?instrument_id={ids['fund']}").json()  # a fund reads its tracked share's news
    assert [item["url"] for item in body] == ["https://b", "https://a"]
    assert body[0]["symbol"] == "SOP.PA"
    assert [item["url"] for item in client.get("/api/news").json()] == ["https://b", "https://a"]


def test_news_stage_is_registered():
    from jobs.daily_collection import STAGE_HANDLERS

    assert "news" in STAGE_HANDLERS


def test_news_without_date_is_listed_last(held, monkeypatch):
    app_db, ids = held
    monkeypatch.setattr(news, "_now", lambda: NOW)
    with app_db() as session:
        for url, published in (("https://dated", NOW), ("https://undated", None)):
            article = NewsArticle(url=url, title="Sopra", provider="yahoo", relevant=True, published_at=published)
            session.add(article)
            session.flush()
            session.add(NewsArticleInstrument(article_id=article.id, instrument_id=ids["sop"]))
        session.commit()
        assert [item["url"] for item in news.relevant_news(session)] == ["https://dated", "https://undated"]

from datetime import date, datetime, timezone

import pandas as pd
import pytest

import services.yahoo as yahoo
from services.market_data import ProviderError, get_market_data_provider
from services.yahoo import YahooProvider


class FakeTicker:
    frames: dict[str, pd.DataFrame] = {}
    calendars: dict[str, dict] = {}
    dividend_series: dict[str, pd.Series] = {}
    infos: dict[str, dict] = {}
    news_items: dict[str, list] = {}

    def __init__(self, symbol):
        self.symbol = symbol

    def history(self, start=None, auto_adjust=True, **_kwargs):
        assert auto_adjust is False
        return self.frames.get(self.symbol, pd.DataFrame())

    @property
    def calendar(self):
        return self.calendars.get(self.symbol, {})

    @property
    def dividends(self):
        return self.dividend_series.get(self.symbol, pd.Series(dtype=float))

    @property
    def info(self):
        return self.infos.get(self.symbol, {})

    @property
    def isin(self):
        return "FR0000050809"

    def get_news(self, count=10):
        return self.news_items.get(self.symbol, [])[:count]


class FakeSearch:
    def __init__(self, query, max_results=8, **_kwargs):
        self.quotes = [
            {"symbol": "SOP.PA", "longname": "Sopra Steria Group", "exchange": "PAR", "quoteType": "EQUITY"},
            {"symbol": "SOP", "shortname": "Other SOP", "exchange": "NYQ", "quoteType": "EQUITY"},
            {"symbol": "AIR.PA", "shortname": "Airbus", "exchange": "PAR", "quoteType": "EQUITY"},
        ][:max_results]


@pytest.fixture(autouse=True)
def fake_yfinance(monkeypatch):
    monkeypatch.setattr(yahoo.yf, "Ticker", FakeTicker)
    monkeypatch.setattr(yahoo.yf, "Search", FakeSearch)
    for store in (FakeTicker.frames, FakeTicker.calendars, FakeTicker.dividend_series, FakeTicker.infos,
                  FakeTicker.news_items):
        store.clear()


def test_default_provider_is_yahoo():
    assert isinstance(get_market_data_provider(), YahooProvider)


def test_search_keeps_only_euronext_paris():
    matches = YahooProvider().search("sop")
    assert [match.symbol for match in matches] == ["SOP.PA", "AIR.PA"]
    assert matches[0].name == "Sopra Steria Group"
    assert matches[0].kind == "share"


def test_history_maps_rows_to_price_bars():
    index = pd.DatetimeIndex([datetime(2026, 11, 26), datetime(2026, 11, 27)], name="Date").tz_localize("Europe/Paris")
    FakeTicker.frames["SOP.PA"] = pd.DataFrame(
        {"Open": [180.0, 182.0], "High": [183.0, 185.0], "Low": [179.0, 181.0], "Close": [182.0, 184.5],
         "Adj Close": [181.0, 184.5], "Volume": [1000, 1200]},
        index=index,
    )
    bars = YahooProvider().history("SOP.PA", date(2026, 11, 1))
    assert [bar.date for bar in bars] == [date(2026, 11, 26), date(2026, 11, 27)]
    assert bars[1].close == 184.5 and bars[0].adjusted_close == 181.0 and bars[1].volume == 1200


def test_history_empty_returns_no_bars():
    assert YahooProvider().history("NOPE.PA", date(2026, 1, 1)) == []


def test_history_yfinance_exception_raises_provider_error(monkeypatch):
    def broken(self, **_kwargs):
        raise ConnectionError("yahoo down")

    monkeypatch.setattr(FakeTicker, "history", broken)
    with pytest.raises(ProviderError):
        YahooProvider().history("SOP.PA", date(2026, 1, 1))


def test_events_from_calendar_and_dividends():
    FakeTicker.calendars["SOP.PA"] = {
        "Earnings Date": [date(2027, 2, 25)],
        "Ex-Dividend Date": date(2027, 6, 2),
    }
    FakeTicker.dividend_series["SOP.PA"] = pd.Series(
        [4.65], index=pd.DatetimeIndex([datetime(2026, 6, 3, tzinfo=timezone.utc)])
    )
    events = YahooProvider().events("SOP.PA")
    assert {(event.kind, event.date, event.amount) for event in events} == {
        ("earnings", date(2027, 2, 25), None),
        ("ex_dividend", date(2027, 6, 2), None),
        ("dividend_payment", date(2026, 6, 3), 4.65),
    }


def test_fundamentals_missing_keys_are_none():
    FakeTicker.infos["SOP.PA"] = {"fiftyTwoWeekHigh": 230.0, "sector": "Technology"}
    fundamentals = YahooProvider().fundamentals("SOP.PA")
    assert fundamentals.pe is None
    assert fundamentals.high_52w == 230.0
    assert fundamentals.sector == "Technology"
    assert fundamentals.isin == "FR0000050809"


def test_dividend_yield_percent_is_normalised_to_a_fraction():
    FakeTicker.infos["SOP.PA"] = {"dividendYield": 2.5, "trailingPE": 14.2}
    fundamentals = YahooProvider().fundamentals("SOP.PA")
    assert fundamentals.dividend_yield == pytest.approx(0.025)
    assert fundamentals.pe == 14.2


def test_dividend_yield_below_one_percent_is_still_a_percent():
    FakeTicker.infos["AIR.PA"] = {"dividendYield": 0.8}
    assert YahooProvider().fundamentals("AIR.PA").dividend_yield == pytest.approx(0.008)


def test_news_maps_content_items():
    FakeTicker.news_items["SOP.PA"] = [
        {"id": "1", "content": {
            "title": "Sopra Steria signe un contrat",
            "pubDate": "2026-11-27T08:00:00Z",
            "provider": {"displayName": "Zonebourse"},
            "canonicalUrl": {"url": "https://example.com/a"},
        }},
        {"id": "2", "content": {"title": "No link"}},
    ]
    items = YahooProvider().news("SOP.PA")
    assert len(items) == 1
    assert items[0].url == "https://example.com/a"
    assert items[0].source == "Zonebourse"
    assert items[0].published_at == datetime(2026, 11, 27, 8, tzinfo=timezone.utc)


def test_fundamentals_carry_the_company_name():
    FakeTicker.infos["SOP.PA"] = {"longName": "Sopra Steria Group SA", "shortName": "SOPRA STERIA"}
    assert YahooProvider().fundamentals("SOP.PA").name == "Sopra Steria Group SA"
    FakeTicker.infos["SOP.PA"] = {"shortName": "SOPRA STERIA"}
    assert YahooProvider().fundamentals("SOP.PA").name == "SOPRA STERIA"

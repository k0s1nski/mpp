from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import services.holdings as holdings
from api.holdings import router as holdings_router
from api.portfolio import router as portfolio_router
from models.schema import Account, Explanation, Instrument, NewsArticle, NewsArticleInstrument, PriceDaily, Transaction
from services.explanations import allowed_numbers, explain_holding, numbers_in, weekly_digest
from auth_helpers import as_owner

TODAY = date(2026, 11, 27)


class FakeLLM:
    model_name = "fake-model"

    def __init__(self, answer="", error=None):
        self.answer, self.error, self.calls = answer, error, []

    def invoke(self, messages):
        self.calls.append(messages)
        if self.error:
            raise self.error

        class Message:
            content = self.answer

        return Message()


def test_numbers_in_normalises_decimal_comma_and_thousands():
    assert numbers_in("Gain de 1 100,50 € soit 10,0 % et 3 900 €") == {"1100.5", "10", "3900"}


def test_allowed_numbers_cover_roundings_percentages_and_dates():
    allowed = allowed_numbers({"value": "1100.456", "weight": 0.7179, "date": "2026-11-27", "text": "seuil de 115 €"})
    assert {"1100", "1100.5", "1100.46", "71.79", "71.8", "72", "2026", "11", "27", "115"} <= allowed


@pytest.fixture
def held(app_db):
    with app_db.begin() as session:
        account = Account(name="CTO", kind="cto", broker="TR")
        share = Instrument(symbol="AAA.PA", name="Alpha", kind="share")
        session.add_all([account, share])
        session.flush()
        session.add(Transaction(account_id=account.id, instrument_id=share.id, kind="buy", date=TODAY - timedelta(days=30),
                                quantity=10, unit_price=100, fees=0))
        for offset, close in ((0, 110.0), (7, 100.0)):
            session.add(PriceDaily(instrument_id=share.id, date=TODAY - timedelta(days=offset), open=close, high=close,
                                   low=close, close=close, volume=1))
        article = NewsArticle(url="https://n", title="Alpha relève ses objectifs", provider="yahoo", relevant=True,
                              published_at=datetime(2026, 11, 26, tzinfo=timezone.utc))
        session.add(article)
        session.flush()
        session.add(NewsArticleInstrument(article_id=article.id, instrument_id=share.id))
        share_id = share.id
    return app_db, share_id


def test_explanation_saved_when_numbers_match_input(held):
    app_db, share_id = held
    llm = FakeLLM("Alpha vaut 1100 € pour 1000 € investis, soit 100 € de plus-value avant impôt.")
    with app_db() as session:
        explanation = explain_holding(session, share_id, TODAY, llm=llm)
        session.commit()
        assert explanation is not None and explanation.model == "fake-model"
        assert session.query(Explanation).filter_by(scope="holding").count() == 1
        prompt = llm.calls[0][1].content
        assert "Alpha relève ses objectifs" in prompt and "1100.00" in prompt


def test_explanation_rejected_when_llm_invents_a_number(held):
    app_db, share_id = held
    with app_db() as session:
        assert explain_holding(session, share_id, TODAY, llm=FakeLLM("Objectif de cours : 187 €.")) is None
        assert session.query(Explanation).count() == 0


def test_explanation_not_regenerated_for_same_input(held):
    app_db, share_id = held
    with app_db() as session:
        first = explain_holding(session, share_id, TODAY, llm=FakeLLM("Alpha vaut 1100 €."))
        session.commit()
        again = FakeLLM("Alpha vaut 1100 €.")
        assert explain_holding(session, share_id, TODAY, llm=again).id == first.id
        assert again.calls == []


def test_llm_error_returns_none(held):
    app_db, share_id = held
    with app_db() as session:
        assert explain_holding(session, share_id, TODAY, llm=FakeLLM(error=RuntimeError("down"))) is None


def test_too_long_explanation_is_rejected(held):
    app_db, share_id = held
    with app_db() as session:
        assert explain_holding(session, share_id, TODAY, llm=FakeLLM("mot " * 200)) is None


def test_digest_once_per_week(held):
    app_db, _ = held
    llm = FakeLLM("Semaine positive : Alpha gagne 10 %, le portefeuille vaut 1100 €.")
    with app_db() as session:
        digest = weekly_digest(session, TODAY, llm=llm)
        session.commit()
        assert digest is not None and digest.scope == "digest"
        assert "AAA.PA" in llm.calls[0][1].content
        assert weekly_digest(session, TODAY + timedelta(days=3), llm=FakeLLM("x")) is None
        assert weekly_digest(session, TODAY + timedelta(days=7), llm=FakeLLM("Alpha gagne 10 %.")) is not None


def test_holdings_endpoint_includes_latest_explanation(held, monkeypatch):
    app_db, share_id = held
    monkeypatch.setattr(holdings, "_today", lambda: TODAY)
    with app_db() as session:
        explain_holding(session, share_id, TODAY, llm=FakeLLM("Alpha vaut 1100 €."))
        weekly_digest(session, TODAY, llm=FakeLLM("Alpha gagne 10 %."))
        session.commit()
    app = as_owner(FastAPI())
    app.include_router(holdings_router)
    app.include_router(portfolio_router)
    client = TestClient(app)
    explanation = client.get(f"/api/holdings/{share_id}").json()["explanation"]
    assert explanation == {"text": "Alpha vaut 1100 €.", "date": TODAY.isoformat(), "model": "fake-model"}
    assert client.get("/api/portfolio/digest").json()["text"] == "Alpha gagne 10 %."


def test_explanations_stage_survives_missing_llm(held, monkeypatch):
    import services.explanations as explanations
    from jobs.daily_collection import STAGE_HANDLERS, run_collection

    def no_llm(usage=None):
        raise RuntimeError("OPENAI_API_KEY must be configured")

    monkeypatch.setattr(explanations, "get_llm_details", no_llm)
    assert "explanations" in STAGE_HANDLERS
    result = run_collection(stages=("explanations",), today=TODAY, provider=object())
    assert result["stages"]["explanations"]["status"] == "succeeded"
    assert result["stages"]["explanations"]["detail"]["explanations"] == 0


def test_stale_explanation_is_not_shown(held, monkeypatch):
    app_db, share_id = held
    monkeypatch.setattr(holdings, "_today", lambda: TODAY)
    with app_db() as session:
        explain_holding(session, share_id, TODAY, llm=FakeLLM("Alpha vaut 1100 €."))
        account = session.query(Account).one()
        session.add(Transaction(account_id=account.id, instrument_id=share_id, kind="buy", date=TODAY,
                                quantity=5, unit_price=110, fees=0))  # inputs changed, no new text yet
        session.commit()
    app = as_owner(FastAPI())
    app.include_router(holdings_router)
    assert TestClient(app).get(f"/api/holdings/{share_id}").json()["explanation"] is None


def test_forced_explanation_is_rewritten_for_same_input(held):
    app_db, share_id = held
    with app_db() as session:
        first = explain_holding(session, share_id, TODAY, llm=FakeLLM("Alpha vaut 1100 €."))
        again = FakeLLM("Alpha vaut toujours 1100 €.")
        forced = explain_holding(session, share_id, TODAY, llm=again, force=True)
        assert len(again.calls) == 1
        assert forced.id != first.id and forced.text == "Alpha vaut toujours 1100 €."


def test_failed_forced_explanation_keeps_the_previous_text(held, monkeypatch):
    from services.explanations import latest_holding_explanation

    app_db, share_id = held
    with app_db() as session:
        explain_holding(session, share_id, TODAY, llm=FakeLLM("Alpha vaut 1100 €."))
        assert explain_holding(session, share_id, TODAY, llm=FakeLLM("Objectif : 187 €."), force=True) is None
        assert latest_holding_explanation(session, share_id, TODAY)["text"] == "Alpha vaut 1100 €."


def test_forced_digest_ignores_the_weekly_limit(held):
    app_db, _ = held
    with app_db() as session:
        weekly_digest(session, TODAY, llm=FakeLLM("Alpha gagne 10 %."))
        assert weekly_digest(session, TODAY + timedelta(days=1), llm=FakeLLM("Alpha gagne 10 %.")) is None
        assert weekly_digest(session, TODAY + timedelta(days=1), llm=FakeLLM("Alpha gagne 10 %."), force=True) is not None


def test_forced_stage_scoped_to_one_holding_skips_the_digest(held, monkeypatch):
    import services.explanations as explanations

    app_db, share_id = held
    llm = FakeLLM("Alpha vaut 1100 €.")
    monkeypatch.setattr(explanations, "get_llm_details", lambda usage=None: (llm, "openai", "fake-model"))
    with app_db() as session:
        explanations.explain_holding(session, share_id, TODAY, llm=FakeLLM("Alpha vaut 1100 €."))
        result = explanations.explanations_stage(session, TODAY, instrument_id=share_id, force=True)
    assert result == {"explanations": 1, "missing": 0, "digest": False, "forced": True}
    assert len(llm.calls) == 1


def test_holding_payload_writes_whole_quantities_without_exponent(held):
    from services.explanations import holding_payload

    app_db, share_id = held
    with app_db() as session:
        assert holding_payload(session, share_id, TODAY)["positions"][0]["quantite"] == "10"


def test_a_figure_quoted_exactly_as_given_is_allowed():
    assert {"0.0165", "1.65", "2"} <= allowed_numbers({"variation": 0.0165})
    assert "0.0165" in numbers_in("une hausse de 0,0165") and "0.0165" in allowed_numbers({"variation": -0.0165})

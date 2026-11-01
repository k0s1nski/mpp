import json
from datetime import date, datetime, timezone

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import services.daily_stock_summary as summaries
from models.stocks import (
    Base,
    DailyStockSummary,
    NewsArticle,
    NewsReport,
    Stock,
    StockValue,
)


@pytest.fixture
def summary_db(monkeypatch):
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    testing_session = sessionmaker(bind=engine, expire_on_commit=False)
    monkeypatch.setattr(summaries, "SessionLocal", testing_session)
    yield testing_session
    engine.dispose()


def _valid_summary():
    return (
        "Tendances du cours\n"
        + " ".join(["Le cours évolue dans une tendance modérée avec des variations observées."] * 5)
        + "\nÉvénements marquants de l'industrie\n"
        + " ".join(["Les nouvelles indiquent une évolution importante du secteur économique."] * 5)
        + "\nImpact potentiel sur l'action\n"
        + " ".join(["Ces facteurs pourraient influencer la performance future de cette action."] * 5)
    )


def test_summary_uses_daily_inputs_and_upserts_model_metadata(summary_db, monkeypatch):
    summary_date = date(2026, 10, 4)
    with summary_db() as session:
        stock = Stock(
            name="Société Exemple",
            company_name="Société Exemple SA",
            ticker="EXM",
            exchange="EPA",
            currency="EUR",
            industry="Technology",
            industries=["Technology"],
        )
        session.add(stock)
        session.flush()
        for day in range(1, 15):
            session.add(StockValue(
                stock_id=stock.id,
                date=date(2026, 9, day),
                open=10 + day,
                high=12 + day,
                low=9 + day,
                close=11 + day,
                volume=1000 + day,
                currency="EUR",
                provider="alpha_vantage",
            ))
        industry_article = NewsArticle(
            provider="marketaux",
            provider_article_id="industry-1",
            content_hash="industry-hash",
            title="Le secteur évolue",
            description="Actualité industrie utile.",
            source_name="Journal Exemple",
            published_at=datetime(2026, 10, 4, 8, tzinfo=timezone.utc),
            relevance_score=0.9,
        )
        stock_article = NewsArticle(
            provider="marketaux",
            provider_article_id="stock-1",
            content_hash="stock-hash",
            title="Résultats de EXM",
            description="Actualité propre à l'action.",
            source_name="Journal Exemple",
            published_at=datetime(2026, 10, 4, 9, tzinfo=timezone.utc),
            relevance_score=0.8,
        )
        session.add_all([industry_article, stock_article])
        session.flush()
        session.add_all([
            NewsReport(
                report_date=summary_date,
                report_type="industry",
                scope_key="Technology",
                scope_label="Technology",
                title="Technology industry news",
                article_ids_json=json.dumps([industry_article.id]),
            ),
            NewsReport(
                report_date=summary_date,
                report_type="stock",
                scope_key=str(stock.id),
                scope_label="EXM",
                title="EXM stock news",
                article_ids_json=json.dumps([stock_article.id]),
            ),
        ])
        stock_id = stock.id
        session.commit()

    generated_inputs = []

    class FakeModel:
        def invoke(self, messages):
            generated_inputs.append(messages[1].content)
            return type("Response", (), {"content": _valid_summary()})()

    monkeypatch.setattr(summaries, "get_llm_details", lambda: (FakeModel(), "azure_openai", "gpt-test"))

    first = summaries.summarize_stock(stock_id, summary_date)
    second = summaries.summarize_stock(stock_id, summary_date)

    with summary_db() as session:
        records = session.query(DailyStockSummary).all()

    assert len(records) == 1
    assert first.ticker == "EXM"
    assert second.summary_date == summary_date
    assert second.llm_provider == "azure_openai"
    assert second.llm_model == "gpt-test"
    assert second.price_history_days == 14
    assert second.industry_article_count == 1
    assert second.stock_article_count == 1
    assert summaries._word_count(second.summary) in range(150, 301)
    assert "\"industry_news\"" in generated_inputs[0]
    assert "\"stock_news\"" in generated_inputs[0]
    assert "\"prices\"" in generated_inputs[0]


def test_summary_rejects_output_outside_required_word_count(summary_db, monkeypatch):
    with summary_db() as session:
        stock = Stock(name="Test", ticker="TST", exchange="NYSE")
        session.add(stock)
        session.commit()
        stock_id = stock.id

    class FakeModel:
        def invoke(self, _messages):
            return type("Response", (), {"content": "Résumé trop court."})()

    monkeypatch.setattr(summaries, "get_llm_details", lambda: (FakeModel(), "ollama", "local-model"))

    with pytest.raises(ValueError, match="150-300 words"):
        summaries.summarize_stock(stock_id, date(2026, 10, 4))

    with summary_db() as session:
        assert session.query(DailyStockSummary).count() == 0
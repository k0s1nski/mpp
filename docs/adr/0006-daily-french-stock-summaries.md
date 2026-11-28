# ADR 0006: Generate and persist daily French stock summaries

- Title: Generate and persist daily French stock summaries
- Status: superseded for LLM provider selection by ADR 0013; summary generation and persistence remain accepted
- Date: 2026-10-04

## Context

The daily Kubernetes job already collects provider-aware historical prices and creates distinct Marketaux news reports per stock and industry. The application supports Ollama and a conventional OpenAI endpoint, but has no daily narrative artifact or Azure OpenAI configuration.

## Problem

After ingestion, each active ticker needs a concise, reproducible French summary grounded in recent prices and the day's stock-specific and industry news, with enough metadata to identify the model and inputs used.

## Decision

After both price and news collection succeed, generate one summary per active stock. Include 7–30 recent price records (14 by default) and up to 5–10 relevant articles for each stock and industry scope (5 by default). Serialize the input as structured JSON and instruct the model to treat article content as untrusted data.

Require a 150–300 word French output with headings for price trends, significant industry events, and potential stock impact. Reject output that violates length or section requirements. Persist it in `daily_stock_summaries`, unique by stock and summary date, with ticker, LLM provider/model, context counts, and generation time. Re-running the date replaces the existing summary rather than creating a duplicate.

Support Ollama and Azure OpenAI through an explicit `LLM_PROVIDER`; retain the conventional OpenAI provider for compatibility. Azure credentials and endpoint/deployment settings are supplied through environment configuration and Kubernetes Secret, never source control.

## Alternatives considered

- Store the narrative in `NewsReport`: rejected because a stock summary combines market prices, stock news, and several industries, while `NewsReport` models a single news scope.
- Generate summaries even when ingestion partially fails: rejected because stale or missing daily context could be presented as current.
- Accept arbitrary model output: rejected because the requested language, structure, and length are part of the persisted contract.
- Remove the existing Ollama/OpenAI paths: rejected to preserve current application configuration and local development.

## Consequences

Positive impacts:

- each summary has an explicit date, ticker, model provenance, and input counts
- generation is repeatable by stock/date and integrated into the scheduled workflow
- prompt data is structured and external article instructions are explicitly untrusted
- local Ollama and hosted Azure OpenAI are supported

Negative impacts:

- daily runs now require an available, correctly configured LLM after market/news collection
- strict output validation can fail a run when a model ignores the requested format
- the summary records the provider/model and context counts, not a full immutable copy of the source inputs
- Azure usage incurs deployment-specific latency and cost; Ollama requires a reachable service

## Risks

- news text may contain prompt injection; it is passed as data under a system instruction and must not be treated as executable instructions.
- model output is not financial advice and may still be inaccurate despite grounding instructions.
- valid word-count checking is language-aware but cannot determine factual correctness or French fluency.
- updating a same-day summary replaces its prior text; historical versions are not retained.

## Migration or rollout plan

1. Deploy the application so SQLAlchemy creates the new summary table.
2. Set `LLM_PROVIDER` and the corresponding Ollama or Azure settings in the runtime environment/Secret.
3. Run one controlled daily collection and inspect the summary text, metadata, and failure behavior.
4. Monitor LLM latency, rejected output, and provider cost before relying on unattended runs.

## Validation plan

- SQLite-backed tests for structured input, source-scope selection, word/section validation, model metadata, and same-day upsert
- factory tests for Ollama, Azure OpenAI, standard OpenAI, and missing Azure configuration
- orchestration test proving summaries run only after successful price/news ingestion
- staged provider validation using a secured runtime credential; no live LLM call in unit tests

## Related code

- `app/backend/src/services/daily_stock_summary.py`
- `app/backend/src/utils/llm.py`
- `app/backend/src/config.py`
- `app/backend/src/models/stocks.py`
- `app/backend/src/jobs/daily_collection.py`
- `app/backend/tests/test_daily_stock_summary.py`
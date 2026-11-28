# ADR 0003: Use Marketaux as the financial-news provider

- Title: Use Marketaux as the financial-news provider
- Status: superseded for news-provider choice by ADR 0014; the MarketAux industry catalog, article normalization and article model remain accepted
- Date: 2026-10-04

## Context

The repository ingests stock-relevant news to support report generation and operational review. The application needs a financial-news source that is aligned with ticker-aware market context and article provenance.

## Decision

Use Marketaux as the primary financial-news provider for the application. The provider selection is config-driven and the runtime token is validated without being logged or exposed. Provider responses are normalized before any application-level handling.

For daily ingestion, retrieve news by each active stock's canonical ticker and retrieve industry news once per distinct stock industry using Marketaux's documented `industries` filter. Persist each provider article once and represent stock and industry membership through separate association tables. Store separate report snapshots for each stock and industry scope. Guard one daily run with an expiring database lease and record run status so failed runs can be retried and completed dates remain idempotent.

## Alternatives considered

- keep a generic news source without ticker-aware filtering
- keep adding provider-specific logic directly into the application model
- ignore provider abstraction and accept brittle ingestion behavior

The selected approach keeps the ingestion path focused on the market context the app actually needs while keeping future provider portability manageable.

## Consequences

Positive impacts:

- better financial-news relevance for stock analysis and reports
- clearer separation between provider integration code and application logic
- explicit runtime secret handling and safer configuration

Negative impacts:

- the application still needs normalized article metadata before deeper persistence work
- provider rate limits and article quality must be monitored in production
- the normalized article and scope associations add database tables while legacy stock-news rows remain mirrored for compatibility
- daily sync is all-or-retry at the run level: any failed scope marks the run failed, though successfully fetched scope reports remain persisted
- reports are structured article collections; LLM narrative generation is outside this decision

## Migration or rollout plan

1. Add provider config and runtime validation.
2. Implement the Marketaux client and normalize provider payloads.
3. Run fixture-based validation and workflow checks.
4. Validate with the runtime token only when operationally needed.
5. Persist normalized articles and their provider metadata, deduplicated across stock and industry scopes.
6. Record daily sync runs and protect them with a renewable database lease.
7. Expose separate structured stock and industry report collections.

## Validation plan

- unit tests for token injection, redaction, and malformed payload handling
- workflow tests for the stock-news fetch path
- staged live validation only after the runtime token is supplied securely
- review of report freshness, relevance, and duplicate suppression before wider rollout
- SQLite-backed tests for shared-industry query reduction, cross-scope article deduplication, report separation, daily idempotency, and lock exclusivity
- endpoint-level coverage for structured split report retrieval

## Related code

- `app/backend/src/config.py`
- `app/backend/src/utils/news.py`
- `app/backend/src/utils/marketaux.py`
- `app/backend/src/agents.py`
- `app/backend/src/models/stocks.py`

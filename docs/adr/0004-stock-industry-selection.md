# ADR 0004: Store selected MarketAux industries per stock

- Title: Store selected MarketAux industries per stock
- Status: accepted
- Date: 2026-10-04

## Context

The dashboard previously allowed a manually entered advice value during stock creation, while the daily MarketAux workflow selected industry scopes from a single free-text stock field. Advice is no longer collected at stock creation; the existing field remains available for agent workflows to populate.

## Problem

Free-text industries can drift from MarketAux's supported filter values, and a company may need several related industries while the application should avoid duplicate provider requests.

## Decision

Store up to three canonical MarketAux industry values as a JSON array on each stock. Expose the documented MarketAux industry catalog to the dashboard and API, validate values and the limit in stock CRUD operations, and derive the daily request set as the sorted union across active stocks. Continue honoring existing singular `industry` values for backward compatibility. Remove the manual advice control from stock creation while preserving the stored advice field and existing API behavior.

## Alternatives considered

- Keep one free-text industry: rejected because it does not constrain values to the provider catalog or allow multiple related industries.
- Create a normalized stock-industry join table: deferred because the bounded list is small, per-stock, and does not require independent industry metadata.
- Fetch industries dynamically from MarketAux at every stock creation: deferred because it would add a provider dependency to the dashboard flow; the supported list is maintained by the application and can be updated when the provider catalog changes.

## Consequences

- Industry filter values are consistent with the provider catalog and at most three can be assigned per stock.
- Existing SQLite databases receive an additive `industries` column with an empty-array default.
- The catalog can become stale and must be reviewed against MarketAux's industry-list endpoint.
- The API gains a read-only endpoint for the available industry choices.

## Risks

- A provider catalog update may make the maintained allowlist incomplete or stale.
- Industry selections are stored as JSON, so database-level relational constraints do not enforce the three-value limit; CRUD validation does.

## Migration or rollout plan

1. Create the JSON column for new databases and add it idempotently to existing SQLite databases during initialization.
2. Keep existing singular `industry` values in the ingestion union during migration.
3. Populate the dashboard choices from the application catalog endpoint.

## Validation plan

- Test industry normalization, duplicate removal, unsupported-value rejection, and the three-industry limit.
- Test that daily ingestion fetches each unique selected industry once and emits separate reports.
- Run the focused stock and ingestion tests, then the full pytest suite.

## Related code

- `app/backend/src/models/stocks.py`
- `app/backend/src/api/crud.py`
- `app/backend/src/api/websocket_handler.py`
- `app/backend/src/agents.py`
- `app/backend/src/database/init_db.py`
- `app/backend/src/main.py`
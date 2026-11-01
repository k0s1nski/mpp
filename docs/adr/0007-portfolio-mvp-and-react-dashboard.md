# ADR 0007: Add portfolio lots and a React/Vite dashboard

- Title: Add portfolio lots and a React/Vite dashboard
- Status: accepted
- Date: 2026-10-31

## Context

Trading Back already has FastAPI, SQLAlchemy stock/price models, Alpha Vantage history collection, a scheduled collection job, and an inline browser dashboard. The portfolio MVP needs to represent multiple buys per stock, calculate holdings from market prices, expose portfolio APIs, and provide a dashboard that can grow into stock detail and analysis views.

## Problem

The current stock record represents a tracked listing, not an owned purchase. It cannot retain a user's purchase date, cost, or quantity, so it cannot produce cost basis or portfolio performance. The embedded dashboard is also difficult to evolve into a responsive portfolio application.

## Decision

- Add one `PurchaseLot` per buy, related to the existing `Stock` identity. Store purchase price and fractional share quantity as fixed-precision numeric values; when the user enters invested amount, compute quantity from price.
- Aggregate lots by stock for portfolio metrics. Read current prices from the latest persisted `StockValue` and historical portfolio values from stored price history.
- Use EUR as the wallet base currency. Until an FX source is selected and implemented, suppress wallet-wide totals and weights for holdings that are not all priced in EUR; expose per-currency figures rather than summing unlike currencies.
- Put symbol search and price access behind the `MarketDataProvider` protocol. Keep Alpha Vantage as the initial implementation because it is already integrated, while retaining its current retry and pacing behavior.
- Build the browser interface in React/TypeScript with Vite. At the time, FastAPI served the production build when available and retained the inline UI as a compatibility fallback; ADR 0010 supersedes that root-serving behavior.
- Add Alembic and an additive migration for purchase lots. Retain the current SQLAlchemy metadata bootstrap for legacy tables during this transition.

## Alternatives considered

- Replace all stock identity and price models: rejected because the existing identity key and provider-aware `StockValue` history already support the portfolio relationship.
- Store one mutable position per ticker: rejected because individual buys, dates, and cost prices would be lost.
- Add FX conversion using an unselected provider: deferred because stale or unavailable rates would make wallet totals misleading.
- Rebuild the backend and frontend from scratch: rejected because the existing data ingestion and scheduled jobs remain useful.
- Keep extending the inline HTML/JavaScript dashboard: rejected because portfolio charts, forms, and future detail views need a maintainable frontend build.

## Consequences

- Existing stock identity, provider price provenance, and ingestion workflows remain in use.
- Same-ticker purchases aggregate into a single position while preserving editable/deletable individual lots.
- Portfolio values are null when no stored current price exists; mixed-currency totals are not presented as valid EUR figures.
- The embedded-dashboard fallback described in this decision was removed by
  ADR 0010; the frontend container now serves the React build.
- The production application image now builds the frontend as a separate Node stage and copies static output into the Python runtime.
- The existing metadata bootstrap remains a compatibility mechanism; follow-up schema changes should add Alembic revisions.

## Risks

- Alpha Vantage quotas and coverage may be insufficient for a larger or Europe-heavy portfolio; confirm coverage for actual listings and monitor failed collection jobs.
- Without FX, a portfolio with non-EUR holdings has no wallet-wide value or allocation weights.
- The first migration is additive and must coexist with legacy startup-created schemas; future migration rollout should move schema authority fully to Alembic.
- Daily collection currently fetches provider history and filters persisted rows from the earliest purchase date; API quota behavior should be revisited before increasing the tracked universe.

## Migration or rollout plan

1. Apply `make db-upgrade` from the repository root.
2. Deploy the application with the React build included; its existing startup bootstrap remains responsible for legacy tables.
3. Add positions using the new portfolio API or dashboard and inspect the first daily collection and backfill.
4. Confirm Alpha Vantage coverage, price freshness, EUR totals, and explicit FX-required states before relying on portfolio-level metrics.

## Validation plan

- Unit and API tests for lot validation, invested-amount conversion, multiple-lot aggregation, no-price handling, and portfolio performance.
- Verify the Alembic revision against an isolated SQLite database.
- Build and type-check the Vite frontend.
- Run the existing backend regression suite.

## Related code

- `app/backend/src/models/stocks.py`
- `app/backend/src/services/portfolio.py`
- `app/backend/src/services/market_data.py`
- `app/backend/src/api/portfolio.py`
- `app/backend/src/jobs/daily_collection.py`
- `app/frontend/`
- `app/backend/migrations/versions/20261031_0001_purchase_lots.py`

# ADR 0005: Schedule daily collection with Kubernetes and PostgreSQL

- Title: Schedule daily collection with Kubernetes and PostgreSQL
- Status: accepted
- Date: 2026-10-04

> Update 2026-12-26: `deploy/kubernetes/` was removed; the Helm chart in `deploy/helm/` (ADR 0018) replaces it.

## Context

The backend already integrates Alpha Vantage for OHLCV data and Marketaux for ticker- and industry-scoped news. It uses SQLAlchemy with SQLite as the development default and has daily news synchronization state and idempotency controls, but it has no standalone daily job or deployment artifact.

## Problem

Daily market and news data must be collected independently of interactive API traffic, persisted with provider and timestamps, and retried safely when external APIs fail or apply rate limits.

## Decision

Use a standalone Python entry point, currently `python -m jobs.daily_collection` (module path updated by ADR 0010), scheduled by a Kubernetes CronJob at 02:00 UTC. Reuse Alpha Vantage and Marketaux, use bounded HTTP retries with `Retry-After`, exponential backoff, and provider-specific minimum intervals, and persist OHLCV records through SQLAlchemy to PostgreSQL in production. Preserve SQLite as the local-development default. Require provider credentials and the PostgreSQL connection URL from an externally managed Kubernetes Secret.

The CronJob forbids concurrent runs and has bounded retries and execution time. It does not provision PostgreSQL, publish the container image, or manage database backups and schema rollback.

## Alternatives considered

- Azure Functions timer trigger: valid, but Kubernetes was selected as requested and fits the containerized standalone job.
- MongoDB: not selected because the application already uses SQLAlchemy relational models, foreign keys, and unique constraints.
- Running collection inside FastAPI startup or a web request: rejected because job timing and retry behavior should not depend on API process availability or interactive traffic.
- Replacing the current providers: deferred because Alpha Vantage and Marketaux are already integrated and configured.

## Consequences

Positive impacts:

- scheduled collection is decoupled from the web-server lifecycle
- historical prices use provider trading dates and are idempotently upserted
- provider retries, rate limiting, and deployment settings are explicit
- production PostgreSQL uses the existing SQLAlchemy persistence model

Negative impacts:

- a container registry image and PostgreSQL service must be provisioned separately
- provider quotas can make a large ticker universe exceed the available daily request budget
- PostgreSQL and SQLite require dialect-specific country constraints
- the job retries the next scheduled day after persistent failures; operators must monitor failed Jobs

## Risks

- Alpha Vantage API plans may not allow the number or frequency of requested symbols; configure intervals to the subscribed plan and monitor provider usage.
- Kubernetes Secret provisioning and PostgreSQL availability are operational prerequisites.
- full historical responses consume memory and increase run duration as the tracked universe grows.
- `create_all` initializes missing tables but is not a general-purpose database migration strategy.

## Migration or rollout plan

1. Build and publish the collector image to the selected registry.
2. Provision PostgreSQL and a Kubernetes Secret containing the database URL and provider credentials.
3. Set the CronJob image reference and apply `deploy/kubernetes/daily-collection-cronjob.yaml`.
4. Inspect the first Job logs, collection counts, provider quotas, and persisted timestamps before relying on the schedule.
5. Roll back by suspending or deleting the CronJob; leave persisted data intact.

## Validation plan

- SQLite-backed tests for provider-date upserts and duplicate suppression
- SQL compilation test for SQLite and PostgreSQL-specific constraints
- HTTP tests for transient status retries, `Retry-After`, and retry exhaustion
- container build and manifest validation before cluster rollout
- staged first-run review of PostgreSQL schema creation and provider quotas

## Related code

- `app/backend/src/jobs/daily_collection.py`
- `app/backend/src/utils/http.py`
- `app/backend/src/utils/stockService.py`
- `app/backend/src/utils/marketaux.py`
- `app/backend/src/models/stocks.py`
- `deploy/kubernetes/daily-collection-cronjob.yaml`
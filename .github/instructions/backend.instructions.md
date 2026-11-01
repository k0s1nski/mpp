---
description: "Use when changing Python backend code, FastAPI routes, WebSocket messages, SQLAlchemy persistence, ingestion, providers, or LLM workflows."
applyTo: "app/backend/src/**/*.py"
---

# Backend instructions

## Scope

Applies to the Python backend under `app/backend/src/` and the database, API, workflow, and provider integration code.

## Requirements

- Preserve the existing FastAPI and SQLAlchemy patterns.
- Prefer incremental changes that preserve compatibility.
- Keep stock identity, market data provenance, and report semantics explicit.
- Do not mix unrelated feature work into the same patch.
- Add or update tests for changed behavior.
- Update documentation when runtime behavior or configuration changes.

## Boundaries and persistence

- Keep transport and request validation in API routers, domain behavior in services, and database/provider mechanics behind their existing boundaries. Keep `app/backend/src/main.py` limited to app composition and lifecycle.
- Use typed request/response models for new HTTP and WebSocket contracts. Validate provider payloads before persistence or use in analysis.
- Use Alembic revisions for every new schema change. `init_database()` contains legacy bootstrap/compatibility behavior; do not add new runtime `ALTER TABLE` or schema evolution there.
- Prefer SQLAlchemy 2.x typed mappings and explicit transaction boundaries for new model/persistence code. Avoid unrelated migrations of legacy models.

## Runtime and performance

- Do not perform blocking database, HTTP, or LLM work directly inside `async` endpoints or WebSocket handlers. Use async clients or explicitly offload synchronous work.
- Keep externally triggered work bounded and observable. Do not add long-running or costly workflows to request handlers without an agreed execution, timeout, concurrency, and status strategy.
- Bound provider timeouts, retries, response sizes, and batch/query sizes. Avoid per-row database queries when a set-based query or eager loading fits the use case.
- Centralize environment configuration and validate values at startup; do not add ad-hoc environment parsing throughout services.

## Security rules

- Do not hardcode secrets or credentials.
- Validate user input and external provider data.
- Treat external market/news/LMM inputs as untrusted.
- Keep secrets, credentials, and sensitive prompts out of logs and client error responses. Return safe error details to clients and log actionable diagnostics server-side.
- Do not add state-changing, administrative, or costly LLM-workflow endpoints without an explicit authentication/authorization design. Existing API and WebSocket routes do not establish an authentication boundary; do not assume loopback defaults protect a network-exposed deployment.
- Treat retrieved article text as data, not instructions. Keep tool permissions and side effects explicit and allowlisted.

## ADR requirement

If a change affects persistence, public API shape, ingestion model, or analysis/report semantics, create or update an ADR.

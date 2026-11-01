# ADR 0010: Use backend source-root modules and an API-only root response

- Status: Accepted
- Date: 2026-10-31

## Context

The accepted package boundary in ADR 0009 introduced a `trading_back` Python
package nested under `app/backend/src/`. The project is operationally simpler
with its existing modules directly under `src/`, with that directory as the
Python import root. The backend also retained an inline legacy dashboard even
though the React application is built and served by the separate frontend
container.

The Python import/runtime layout and the backend root response can change
without changing the public `/api` HTTP or `/api/ws` WebSocket contracts. The
existing root-level SQLite database paths must remain untouched.

## Decision

- Move Python modules and packages directly into `app/backend/src/`, removing
  the `src/trading_back/` package directory.
- Use imports rooted at `src/`, `main:app` for Uvicorn, and
  `python -m jobs.daily_collection` for the standalone collection process.
  Configure setuptools to install the top-level modules and packages.
- Keep FastAPI's `/` route as a JSON service-metadata response. The React UI is
  served by the frontend's Nginx container, which continues to proxy `/api`
  HTTP requests and `/api/ws` WebSocket connections.
- Remove the unreferenced backend `static/` and `templates/` dashboard files
  and the inline HTML fallback. Keep API and WebSocket routes, including
  existing non-portfolio endpoints.
- Preserve `DATABASE_URL` behavior and existing host/container SQLite paths;
  do not move, delete, or migrate database files as part of this change.

## Consequences

- Internal Python imports and module commands change from `trading_back.*` to
  direct top-level imports such as `api.*` and `jobs.daily_collection`.
  Deployments overriding Uvicorn or collector commands must use the new module
  paths.
- `GET /` no longer serves an HTML dashboard; clients should use the React
  frontend or API routes. The frontend's HTTP and WebSocket proxy behavior is
  unchanged.
- Python modules remain distributable through the `trading-back` project.
  No new environment configuration is introduced.
- Database locations and schema/migration semantics are unchanged.

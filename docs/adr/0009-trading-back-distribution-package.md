# ADR 0009: Use a conventional `trading_back` distribution package

- Status: Superseded by [ADR 0010](0010-backend-source-root-and-api-only-root.md)
- Date: 2026-10-31

## Context

The backend's Python source directory was itself a package named `src`, which
made imports and module commands depend on a non-conventional src-layout
boundary. The repository already has a separate root-level `src/stocks.db`;
that data path must not be confused with Python package code.

## Decision

Place backend modules in `app/backend/src/trading_back/` and discover
`trading_back*` beneath `src` with setuptools. Use `trading_back.*` for internal
imports, tests, Uvicorn, collector commands, and migration imports. Do not
provide an alias `src` package.

`Makefile` and pytest add `app/backend/src` to the import path. Config path
discovery continues to resolve the host repository root, and the default
SQLite URL continues to point to repository-root `src/stocks.db`. The frontend
build remains resolved from the repository's `app/frontend/dist` location.

## Consequences

- Internal Python imports and the collector invocation changed from `src.*` to
  `trading_back.*`; this is not an HTTP or WebSocket API change.
- Existing root SQLite files are neither moved nor modified, and no database
  migration semantics change.
- Package discovery now reflects the standard `src` layout and distributions
  expose the `trading_back` import package.

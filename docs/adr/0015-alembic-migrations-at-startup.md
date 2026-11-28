# ADR 0015: Apply Alembic migrations at API startup

- Status: Accepted
- Date: 2026-11-28

## Context

Startup ran `Base.metadata.create_all` and then an ad-hoc
`ALTER TABLE stocks ADD COLUMN industries`. Alembic held one conditional
revision (purchase lots) that nothing ran automatically, and databases carried
no recorded schema version. The ADR index listed schema authority as an open
boundary (ADR 0007, with context in ADR 0005). Both the API and the scheduled
collector call `init_database()`.

## Problem

Additive schema changes were split between startup code and Alembic, so
deployed databases could not be upgraded predictably. Naively running
`create_all` followed by `alembic upgrade head` would replay every revision on
top of freshly created tables, forcing every future revision to be idempotent,
and letting both the API and the collector migrate would race on PostgreSQL.

## Decision

- Alembic is the schema authority for existing databases. `init_database()`
  prepares the schema once per process, according to the database's state:
  - **No application tables** (`stocks` absent): build the current schema with
    `create_all` and `alembic stamp head`. Revisions never replay over new
    tables, so future revisions can be written normally.
  - **Tracked by Alembic** (`alembic_version` present): `alembic upgrade head`
    only. `create_all` does not run.
  - **Legacy, untracked** (tables but no `alembic_version`): one-time transition
    with `create_all` for missing tables, then `upgrade head`. Revisions
    `20261031_0001` and `20261128_0002` are conditional, so this is safe.
- **Only the API migrates.** The collector (`TRADING_PROCESS_ROLE=collector`)
  verifies that the schema is at head and fails with an explicit message
  otherwise. The API must be deployed or started before the collector after a
  schema change.
- The former ad-hoc `stocks.industries` addition is revision
  `20261128_0002`.
- `migrations/env.py` reuses the connection passed by startup. When run from
  the CLI (`make db-upgrade`) it targets the `DATABASE_URL` persisted in the
  settings database (which may be a pending-restart value), falling back to the
  environment value only when none is persisted, and raises if the settings
  database cannot be read rather than silently migrating another database.

## Alternatives considered

- **Keep migrations manual:** schema drift between deployments; rejected.
- **Alembic only, no `create_all`:** needs a complete baseline revision for the
  current schema; deferred. Stamping fresh databases gives the same outcome
  for new deployments without writing it now.
- **Both API and collector migrate, serialized with a PostgreSQL advisory
  lock:** works, but keeps DDL privileges and migration ownership in the
  collector; rejected in favour of one migrating role.
- **Dedicated migration job/init container:** no web-service deployment exists
  to host it yet; can replace startup migration later without changing
  revisions.

## Consequences

- New schema changes must ship as Alembic revisions; editing models alone only
  affects fresh databases.
- Startup fails if a migration fails (fail closed).
- `create_all` and the revision history must describe the same schema, since
  fresh databases are built from the models and stamped.
- The collector no longer needs DDL privileges, but it fails if it runs before
  the API has applied a new revision.
- A revision that **creates a table** should still guard with `has_table` for
  databases taking the legacy transition after that revision exists, because
  the transition's `create_all` builds current tables first.

## Risks

- Several API replicas starting at once could still race; today there is one
  API process.
- Downgrades are not exercised.
- The installed wheel does not ship `alembic.ini`/`migrations/`; deployments
  must use the source tree or the Docker image, which copies them.

## Migration or rollout plan

The first API start on an existing database performs the legacy transition and
records `20261128_0002`. Start the API before the next scheduled collector run.

## Validation plan

`tests/test_database.py` covers fresh, stamped-but-empty, tracked, and legacy
databases, once-per-process preparation, and the collector check on SQLite.
The legacy and fresh paths were also checked manually against PostgreSQL 16.
Adding a PostgreSQL CI job is a follow-up.

## Related code

- `app/backend/src/database/init_db.py` (`run_migrations`,
  `verify_schema_is_current`, `_find_alembic_ini`)
- `app/backend/migrations/env.py`
- `app/backend/migrations/versions/20261128_0002_stock_industries.py`
- `Makefile` (`db-upgrade`)

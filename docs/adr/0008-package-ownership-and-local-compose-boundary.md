# ADR 0008: Establish package ownership and a local Compose boundary

- Title: Establish package ownership and a local Compose boundary
- Status: accepted
- Date: 2026-10-31

> Update 2026-12-26: `deploy/kubernetes/` was removed; the Helm chart in `deploy/helm/` (ADR 0018) replaces it.

## Context

The repository contains a Python/FastAPI application, a React/Vite frontend,
legacy dashboard assets, database migration files, a Kubernetes collector
manifest, and local development tooling. The repository restructure assigns
the Python application and its project assets to `app/backend/`, the frontend
and its project assets to `app/frontend/`, and keeps orchestration,
documentation, CI, and shared development commands at the repository root.

The existing Kubernetes artifact is a collector CronJob, not a web application
deployment. A local runnable stack is useful for developing the API and
frontend without changing that deployment scope.

## Problem

Without explicit ownership boundaries, new files and commands can drift back
to the repository root or into the wrong application package. Local Compose
could also be mistaken for a production deployment or for a mechanism that
transfers existing SQLite data to PostgreSQL.

## Decision

- `app/backend/` owns Python code, the Python project/lock/configuration,
  backend Dockerfile, legacy templates/static assets, and Alembic
  configuration and migrations.
- `app/frontend/` owns React/Vite code, the npm lockfile, frontend Dockerfile,
  and Nginx configuration.
- The repository root owns the Makefile, Compose file, README and docs, CI,
  and `.env.example`. Docker builds use the repository root as build context.
- The local Compose stack provides PostgreSQL 16, the FastAPI backend, and the
  React frontend, served by unprivileged Nginx on container port 8080. Only
  the backend and frontend are published, at `127.0.0.1:8000` and
  `127.0.0.1:8080`; PostgreSQL has no host-published port and stores data in a
  named volume. The collector is excluded from the default services and is
  available through the `collector` profile.
- Compose selects its PostgreSQL service independently of the pre-existing
  SQLite databases. The restructure does not copy, convert, or migrate those
  SQLite files. Existing `stocks.db` and `src/stocks.db` remain separate and
  preserved, as do local configuration and logs.
- Require `POSTGRES_PASSWORD` for Compose; `.env.example` leaves it empty.
  Developers must copy `.env.example` to the root `.env` and set a strong,
  URI-safe password before starting the stack. No fallback database password
  is provided.
- Treat Compose as a local development boundary, not a production deployment
  or backup policy. Compose interpolates explicitly allowlisted settings from
  the host environment or root `.env` into backend and collector configuration;
  `.env` does not automatically enter containers. Provider and LLM values are
  passed only to the backend and collector through this allowlist.
- `deploy/kubernetes/` continues to contain the existing collector manifest
  and is reserved for possible future Helm work. No Helm chart is part of the
  current repository.

## Alternatives considered

- Keep all application assets at the repository root: rejected because the
  backend and frontend have separate runtimes, dependency locks, and
  containers.
- Put Compose under a deployment directory: rejected because it is the
  root-level local development entry point, while `deploy/kubernetes/`
  contains cluster-oriented deployment artifacts.
- Enable the collector by default in Compose: rejected because collection is
  a separate workflow and should not run implicitly when starting the local
  interactive stack.
- Make Compose migrate SQLite data: rejected because database conversion and
  migration semantics are outside the purpose of local service orchestration.
- Add a Helm chart as part of this restructure: deferred; the current
  Kubernetes directory retains its existing manifest only.

## Consequences

- Package ownership and root-level commands are explicit, and builds can
  reference both packages from a single build context.
- Developers can start the local API and frontend with a PostgreSQL service
  without altering the existing SQLite files.
- The local Compose database and SQLite development databases are separate
  data stores; switching between them does not transfer data.
- The default Compose stack publishes only the backend and frontend, bound to
  localhost; PostgreSQL is reachable by other Compose services but has no host
  port. Compose is not production-ready, and its named volume is not a backup.
- The current Kubernetes artifact remains collector-only; this decision does
  not add a web deployment or Helm chart.

## Risks

- A user may mistake the local Compose stack for a production configuration
  despite its development scope and lack of backup configuration.
- Developers may assume existing SQLite contents appear in Compose
  PostgreSQL; no such conversion is performed.
- Root-relative paths in build and command invocations must be maintained as
  package ownership evolves.

## Migration or rollout plan

The repository layout and Compose configuration are already implemented.
Update developer documentation and ADR indexing to describe the ownership
boundaries, root build context, localhost-only published service ports,
required database password, explicit environment allowlist, collector profile,
and data separation. No application-data migration is part of this restructure.

## Validation plan

- Check Make targets against their backend/frontend project locations.
- Check Compose service definitions, published ports, PostgreSQL volume and
  healthcheck, frontend proxy configuration, and collector profile.
- Confirm documentation identifies the existing Kubernetes artifact as
  collector-only and states that no Helm chart exists.
- Do not infer migration safety or production readiness from this local
  Compose decision; existing database migration semantics are unchanged.

## Related code

- `Makefile`
- `compose.yaml`
- `app/backend/`
- `app/frontend/`
- `deploy/kubernetes/daily-collection-cronjob.yaml`
- `.github/workflows/ci.yml`

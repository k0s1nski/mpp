# Architecture Decision Records

This directory records decisions with lasting effects on interfaces, persistence,
providers, deployment, and maintainability. An ADR's **accepted** status records
the decision; it does not mean every rollout step is complete or that every
operational prerequisite is in place.

## Current index

| ADR | Decision | Current implementation and interpretation |
|---|---|---|
| [0001](0001-record-architecture-decisions.md) | Record architecture decisions | The governance decision remains applicable: keep significant decisions and their documentation in sync. |
| [0002](0002-dashboard-experience-modernization.md) | Improve the original dashboard's visual usability without a framework rewrite | This describes the earlier embedded dashboard and remains historical context. ADR 0007 later chose React/Vite, so the embedded-UI limitation and rejected-rewrite rationale are no longer current constraints. |
| [0003](0003-marketaux-news-provider-migration.md) | Use Marketaux for financial news | Superseded by ADR 0014 for the provider choice: news now comes only from assigned MCP tools and the direct Marketaux client was removed. The MarketAux industry catalog, normalization, and article model remain in use. |
| [0004](0004-stock-industry-selection.md) | Store selected MarketAux industries per stock | Matches implementation: industry selection and the provider-supported catalog are implemented. |
| [0005](0005-daily-collection-kubernetes-postgresql.md) | Run daily collection as a Kubernetes-scheduled job using PostgreSQL in production | The collector and CronJob manifest exist. The manifest is not a turnkey deployment: its image is a placeholder, and the database, Kubernetes Secret, and related service setup are external prerequisites. |
| [0006](0006-daily-french-stock-summaries.md) | Generate and persist daily French summaries | Summary generation and persistence remain active; its Azure OpenAI provider choice is superseded by ADR 0013. Summaries are not currently surfaced in React or through an identified read endpoint. |
| [0007](0007-portfolio-mvp-and-react-dashboard.md) | Add purchase lots, portfolio APIs, and a React/Vite dashboard | The lots and React/Vite portfolio are implemented. Its embedded-dashboard fallback is superseded by ADR 0010. FX conversion remains intentionally deferred: without it, portfolio-wide EUR totals are unavailable for mixed-currency holdings. Market data now comes only from assigned MCP tools (ADR 0014). |
| [0008](0008-package-ownership-and-local-compose-boundary.md) | Establish package ownership and a local Compose boundary | Python project assets belong to `app/backend/`, React/Vite assets to `app/frontend/`, and root Compose provides a local PostgreSQL/API/frontend stack with the collector opt-in. Only backend port 8000 and frontend port 8080 are published, bound to localhost; PostgreSQL has no host port and requires a configured password. Compose does not migrate SQLite data and is local-development only, not production-ready. |
| [0009](0009-trading-back-distribution-package.md) | Give the backend a conventional `trading_back` distribution package | Superseded by ADR 0010; retained as historical context. |
| [0010](0010-backend-source-root-and-api-only-root.md) | Place backend modules directly in `src/` and remove the inline dashboard fallback | Current Python runtime and imports use modules/packages directly under `app/backend/src`; the backend root returns API metadata and the React frontend stays served by Nginx. HTTP/WebSocket routes and database paths remain unchanged. |
| [0011](0011-manual-collection-api-tasks.md) | Expose manual collection through an asynchronous task API | Active holdings with purchase lots only; one queued/running task per process, bounded completed-task retention, sanitized failures, and process-local state. The API remains unauthenticated and assumes a trusted boundary. |
| [0012](0012-database-backed-application-settings.md) | Persist application settings with a separate bootstrap database and encrypted credentials | Settings use `CONFIG_DATABASE_URL`; `DATABASE_URL` changes are pending-restart, saved secrets are encrypted, and the trusted-network/no-login boundary remains explicit. |
| [0013](0013-openai-and-ollama-providers.md) | Limit supported LLM providers to OpenAI and Ollama | Azure OpenAI configuration and runtime support are removed; stored Azure settings are cleaned up at startup and obsolete provider selections return to the configured default. |
| [0014](0014-remote-mcp-market-data-and-news.md) | Use restricted remote MCP servers for market data and news | Public HTTPS Streamable HTTP only, public DNS address pinning, encrypted settings registry, explicit contract-validated tool roles, optional one-time LLM-assisted role proposal from enabled-server metadata, EODHD-compatible `apikey` query support, and shared configuration for API and scheduled collection. Historical provider settings and data are retained; the direct provider clients and their retry/pacing settings were later removed as unused. The API remains unauthenticated and private/trusted-network-only. |
| [0015](0015-alembic-migrations-at-startup.md) | Apply Alembic migrations at API startup | Fresh databases are built and stamped at head, tracked databases are upgraded, legacy databases take a one-time transition; only the API migrates and the collector verifies the schema is at head. |
| [0016](0016-async-run-agent-task-api.md) | Run the manual stock update workflow as an asynchronous task | `POST /api/run-agent` returns 202 and a task ID to poll, 409 while one is active, and requires a trusted `Origin`; `POST /run-agent` is a deprecated alias. Breaking change for synchronous callers. The `/api/ws` handshake requires a trusted `Origin` too. |
| [0018](0018-helm-chart-kubernetes-deployment.md) | Deploy the full stack with a self-contained Helm chart | `deploy/helm/trading-back` deploys PostgreSQL, API, frontend, collector CronJob, optional Ollama and ingress with optional cert-manager TLS; generated secrets are kept across upgrades and uninstall; images are published to GHCR. |

## Status and follow-ups

ADRs 0001–0002, 0004–0005, 0007–0008, and 0010–0016 and 0018 remain **accepted**; ADR
0009 is superseded by ADR 0010, ADR 0006 is superseded by ADR 0013 for its LLM
provider choice, and ADR 0003 is superseded by ADR 0014 for its news-provider
choice. Keep those statuses: acceptance records the decision, not
implementation completeness. ADR 0002 is retained as the earlier dashboard
decision; ADR 0007 records the later frontend direction. That chronology does
not require rewriting either decision's history.

Before extending the related code, resolve or verify these open boundaries:

- **Persistence/migrations (ADR 0015):** Alembic is now the schema authority
  for existing databases and only the API migrates. Still open: there is no
  full baseline revision (fresh databases are built from the models and
  stamped), PostgreSQL upgrade paths are validated manually rather than in CI,
  and multiple API replicas starting at once are not serialized.
- **Summary access (ADR 0006):** if summaries should become user-visible, decide
  whether to add a read API, a React surface, or both, including the desired
  access contract. Generation and persistence alone do not settle that product
  and interface decision.
- **Collector deployment (ADR 0005):** before rollout, supply and validate the
  real image reference and external database, Secret, and service configuration.
- **Local Compose boundary (ADR 0008):** the Compose PostgreSQL service uses a
  named volume and a required password; only the backend and frontend are
  published on localhost. This remains local stack operation, not production
  deployment or a substitute for backups.

The documented deferral of FX in ADR 0007 remains intentional; selecting an FX
provider or changing the mixed-currency behavior would require an explicit
architecture decision before implementation.

## When to create or update an ADR

Create or update an ADR when a decision changes a public API or data contract,
alters persistence or identity semantics, changes provider or ingestion strategy,
changes deployment assumptions, introduces a major technology, or has
long-term maintenance consequences. Do not create ADRs for documentation-only
refreshes or agent coding guidance. If implementation changes a recorded
decision, update the relevant ADR rather than silently changing course.

## Files

- `template.md` contains the ADR template.
- Related-code paths in older ADRs are historical; see
  `docs/architecture/overview.md` for current module locations.
- Numbered ADRs record decisions over time.

# Product review

This page is an evidence-based snapshot of implemented product behavior and its
known limitations. It is not a roadmap or a statement of future commitments.

## Product at a glance

Trading Back currently has an interactive React portfolio dashboard and
compatibility HTTP/WebSocket API routes. Separately, a scheduled collector
gathers prices and news and generates daily French summaries. The collector is
not the interactive portfolio experience.

## Implemented workflows

### React portfolio

The frontend serves the React application at its root. Its current workflows
include:

- Create, edit, and delete purchase lots, entering fractional shares or an
  invested amount.
- Review holdings, portfolio totals, per-position values and gains/losses,
  currency allocation, and historical portfolio performance.
- Use persisted daily prices for current and historical portfolio valuations.

- Search provider symbols with ticker autocomplete when adding a position, or
  enter a ticker manually.
- Start collection for all holdings or one selected holding and monitor the
  task status.

The React app does not expose news reports or daily summaries. Portfolio values
are not converted between currencies: wallet-wide totals and percentage weights
are available only when all positions are valued in EUR. Position-level
allocation remains visible with each position's quote currency.

### Compatibility API

The FastAPI root returns JSON service metadata; the React application is served
by the frontend container. Existing stock, value, news, resume, search,
industry, reports, run-agent, and manual-collection endpoints remain available,
as does `/api/ws`.

`POST /api/run-agent` (and the deprecated `POST /run-agent` alias) queues
`update_stocks_workflow` in the background and returns a task ID to poll at
`GET /api/run-agent/{task_id}`; it is not the LLM daily-summary workflow. Most compatibility API flows are not
surfaced in the React portfolio; ticker search and manual collection are
available there.

### Scheduled collection and summaries

Daily collection runs as a separate workflow, in this order:

1. Collect and persist historical prices.
2. Synchronize news.
3. Generate and persist French stock summaries.

The dashboard can also start a manual all-stock or selected-stock run with
`POST /api/collection/run` and poll `GET /api/collection/run/{task_id}`. These
tasks run in the API process; their status is volatile and is not shared across
workers. Selected stocks must be active and have at least one purchase lot.
Only one task may be queued or running per process (another submission receives
HTTP 409); invalid selected stocks receive HTTP 422. POST submissions and GET
polls lazily prune completed task records older than one hour and trim excess
records to 100; expired IDs return HTTP 404 once cleanup runs. The cap can be
exceeded temporarily after an in-flight task completes. Failure responses are
generic; detailed diagnostics are available only in server logs. The
scheduled/one-shot collector remains a separate workflow.

The API is unauthenticated under the current local/trusted-boundary assumption.
Do not expose it beyond that boundary without authentication and rate limits.

If price collection or news synchronization fails, the later summary step is
skipped. Market data and stock/industry news use explicitly assigned remote
MCP tools; general news is a separate stateless search API. Summary generation supports Ollama, OpenAI and Mistral. Summaries persist, but the React app has no summary
view or read route.

Settings also exposes a manually invoked, one-time MCP role auto-configuration
API. It sends enabled-server tool names and descriptions to the already
configured LLM provider for proposals; metadata may leave the deployment when
using OpenAI, while Ollama's processing location depends on the operator's
endpoint. At runtime, the configured LLM receives the role request and schemas
for only the explicitly assigned enabled MCP tools, calls selected tools, and
formats results into the existing provider output. MCP schemas are tool-calling
metadata, not role-matching contracts. Credentials and unrelated discovered
tools are not sent to the role LLM. The endpoint remains unauthenticated and is
intended only for private/trusted-network deployments.

## Operational and verification limits

- Python application code, its project/lock/configuration, Dockerfile, and
  Alembic files are owned by `app/backend/`.
  React/Vite, its npm lockfile, frontend Dockerfile, and Nginx configuration
  are owned by `app/frontend/`. Root-level Make targets and Compose use these
  locations; Docker builds use the repository root as context.
- The default local Compose stack starts PostgreSQL 16, the FastAPI backend,
  and the React frontend, served by unprivileged Nginx on container port 8080.
  The frontend is published only on `127.0.0.1:8080` and proxies `/api/` and
  `/api/ws` to the backend, published only on `127.0.0.1:8000`. PostgreSQL has
  no host-published port and uses a named volume. Its password is required;
  `.env.example` leaves `POSTGRES_PASSWORD` empty. The collector is opt-in via
  the `collector` Compose profile, so starting the default stack does not run
  collection.
- Compose selects its PostgreSQL service; it does not migrate or copy data
  from either existing SQLite file (`stocks.db` or `src/stocks.db`); both
  remain preserved as separate data. The root `.env` and `logs/` are retained.
  Local Python runs use `DATABASE_URL` from the root environment configuration
  or SQLite fallback. Compose is for local development only and is not
  production-ready or a backup arrangement.
- Compose interpolates explicitly allowlisted settings from the host
  environment or root `.env` into the backend and collector configuration.
  `.env` does not automatically enter containers. The collector shares the
  durable settings database and encryption key with the backend; MCP bearer
  tokens and API keys are entered in Settings and are not passed as provider
  environment values. API keys configured for EODHD-compatible MCP servers are
  sent as an `apikey` query parameter, which the provider may log.
- The existing Kubernetes manifest remains a daily collector CronJob scheduled
  for 02:00 UTC. Its image is a placeholder and it expects an externally
  provisioned Secret. There is no web-service deployment in the provided
  Kubernetes configuration. `deploy/kubernetes/` is reserved for possible
  future Helm work, but there is currently no Helm chart.
- SQLite is the default database. The API applies Alembic migrations at
  startup (ADR 0015): new databases are built from the models and stamped,
  tracked databases are upgraded, and the collector only checks that the
  schema is current. The two revisions (purchase lots, stock industries) are
  conditional; this is not a general migration-safety or production-readiness
  guarantee.
- There are seventeen pytest modules under `app/backend/tests/`, plus a
  `conftest.py` that isolates them from the local `.env`, secrets, and
  database. `/api/ws`, the run-agent task API, application startup, and the
  migration paths (on SQLite) are tested. There are no tests for frontend
  behavior or deployment manifests, and PostgreSQL migrations are checked
  manually only; frontend verification is a build only.

These are implementation and deployment facts, not product commitments.

## Product decisions still open

The following choices are not settled by the implemented behavior:

- Should the React experience provide news reports or summaries in addition to
  its current portfolio, ticker-search, and manual-collection workflows?
- Should summaries remain a persisted collection output, or should users be
  able to read them through an interactive experience?
- Is cross-currency portfolio valuation in scope, and what should users see
  for mixed-currency totals until conversion is available?
- Is an interactive web-service deployment an intended supported product
  experience, separate from the scheduled collector?
- What role should the non-portfolio API flows have as the React portfolio
  evolves?

These are questions for product direction only; none implies planned work.

## Implementation evidence

The [architecture and implemented-feature overview](../architecture/overview.md)
is the code-oriented reference for current behavior; it describes verified
implementation rather than a roadmap. Related decision records:

- [Portfolio lots and React dashboard](../adr/0007-portfolio-mvp-and-react-dashboard.md)
- [Manual collection task API](../adr/0011-manual-collection-api-tasks.md)
- [Daily collection and Kubernetes deployment](../adr/0005-daily-collection-kubernetes-postgresql.md)
- [Daily French stock summaries](../adr/0006-daily-french-stock-summaries.md)

# Architecture and implemented-feature overview

Code and tests are the evidence for this guide; documentation is not proof of implementation. This overview records active behavior and important limits, not roadmap items.

## Repository layout and runtime

- `app/backend/` owns the Python project (`pyproject.toml`, `uv.lock`), Python modules/packages directly under `src/`, Alembic config/migrations, and backend tests. The distribution name is `trading-back` (see `app/backend/pyproject.toml`).
- `app/frontend/` owns the React/TypeScript/Vite app, npm lock/config, frontend Dockerfile, and Nginx config.
- Root `Makefile` and `compose.yaml` provide development/build and local-stack entry points; root `docs/`, `README.md`, and `.github/workflows/ci.yml` contain project documentation and CI.
- `deploy/helm/trading-back/` deploys the full stack on Kubernetes (PostgreSQL, backend, frontend, collector CronJob, optional Ollama and ingress); see ADR 0018. `deploy/kubernetes/daily-collection-cronjob.yaml` remains a standalone collector example.

Backend imports are rooted at `app/backend/src` (for example, `main:app` and `python -m jobs.daily_collection`). `make run` adds that source root to `PYTHONPATH`; the backend Dockerfile installs the locked dependencies from `app/backend/uv.lock` and the `trading-back` distribution with a pinned `uv` (`uv sync --frozen --no-dev`), and the root `.dockerignore` keeps `.env`, `secrets/`, virtual environments, and local databases out of the build context. The frontend is a separate npm package: its `build` script runs TypeScript project checks and Vite, while its Dockerfile builds with Node and serves the result from unprivileged Nginx. Nginx serves the React application and proxies `/api` HTTP and WebSocket traffic. FastAPI initializes the database in its lifespan handler (applying migrations; see Persistence) and `/` returns JSON API service metadata; no inline dashboard or backend frontend asset mount remains. The stock, portfolio, and manual-collection API routers are mounted in `app/backend/src/main.py`.

The browser UI is `app/frontend/src/App.tsx`: it reads portfolio and performance APIs, creates/edits/deletes purchase lots, provides provider-backed ticker autocomplete when adding a position, and starts/polls all-stock or selected-holding collection tasks. It does not expose news reports or daily summaries. Values use stored daily closes; there is no FX conversion. Mixed-currency wallet totals, weights, and performance are withheld, while per-position and per-currency figures remain in quote currency.

## User/API capabilities

Routes are implemented in `app/backend/src/api/websocket_handler.py`, `app/backend/src/api/portfolio.py`, `app/backend/src/api/collection.py`, `app/backend/src/api/settings.py`, `app/backend/src/api/mcp_settings.py`, and `app/backend/src/api/news.py`.

| Interface | Implemented behavior |
|---|---|
| `GET /api/health` | Basic liveness response; does not report provider or database readiness. |
| `GET /api/stocks`, `/api/stocks/{stock_id}/values`, `/api/stocks/{stock_id}/news`, `/api/stocks/{stock_id}/resumes` | Stock, stored-price, compatibility-news, and legacy `StockResume` reads. |
| `GET /api/stocks/search?query=...` | Provider-backed symbol/name search. |
| `GET /api/marketaux/industries` | MarketAux industry catalog. |
| `GET /api/news/reports/{report_date}` | Date-scoped stock/industry news reports. |
| `GET /api/news/search?query=...` | Stateless general-news search; the explicit query, date bounds, and result limit go to the configured LLM along with only enabled, assigned general-news MCP tools. |
| `/api/settings/mcp`, `PUT /api/settings/mcp/assignments`, `POST /api/settings/mcp/{server_id}/refresh`, and `POST /api/settings/mcp/auto-configure` | Manage remote MCP servers and discovered tools. Adding a server immediately tests it and discovers validated tool metadata; failed tests remain saved with an explicit failure status and no cached tools. Refresh repeats test/discovery and clears cached metadata on failure. Endpoint or credential changes invalidate the saved status/catalog but do not rewrite explicit role assignments; an enabled server is refreshed before remaining enabled and is disabled if that check fails. The encrypted registry stores each validated tool name, description, and schemas. Settings lists fixed application roles first, with ordered role tool assignments that may reference any configured server; every entry is checked against the saved catalog without requiring a live server. Schemas are tool-calling metadata, not role-matching contracts. `GET /api/settings/mcp` exposes `role_assignments: {role: [{server_id, tool}]}` and the saved tool names/descriptions, without credentials or schemas. Legacy per-server `assignments: {role: tool}` registries are read as ordered lists and upgraded on the next settings write; the legacy per-server field is only a single-tool compatibility projection and cannot represent full ordered lists. Server IDs must be unique. A server may be enabled after its live connection/tool-discovery check succeeds; role assignment is independent. Auto-configuration is a manually invoked proposal from all enabled servers' saved catalogs, without remote rediscovery or schemas; the backend verifies exact catalog references before saving. Unmatched roles are cleared and returned; LLM failure leaves existing assignments unchanged; settings changed during matching cause a conflict rather than overwriting the newer registry. Metadata is untrusted input. |
| `GET /api/portfolio`, `GET /api/portfolio/performance` | Grouped purchase lots, currency-safe metrics, and stored-price performance series. |
| `POST /api/positions`, `PATCH /api/positions/{lot_id}`, `DELETE /api/positions/{lot_id}` | Purchase-lot management. A create request uses a ticker/date/price and exactly one of quantity or invested amount. |
| `POST /api/collection/run`, `GET /api/collection/run/{task_id}` | POST accepts an optional `{"stock_id": integer}` body (omitted/null means all stocks) and returns `{"task_id": string, "status": "queued"}` with HTTP 202. A selected stock must be active and have a purchase lot; otherwise POST returns 422. Only one task may be queued/running per process; further submissions return 409. GET returns `task_id`, `status`, JSON-safe `result`, and sanitized `error`. An MCP role call fails visibly if the configured LLM or an assigned MCP tool fails; no unassigned tool or silent alternate is used. POST submission and GET polling lazily prune completed records older than one hour and trim excess records to 100. The cap can be exceeded temporarily after an in-flight task completes. An expired task ID returns 404 once cleanup runs; unknown/removed IDs also return 404. |
| `POST /api/run-agent`, `GET /api/run-agent/{task_id}` | POST queues `update_stocks_workflow()` in a background worker and returns `{"task_id", "status": "queued"}` with HTTP 202; a second submission while one is queued/running returns 409. GET returns `task_id`, `status` (`queued`/`running`/`succeeded`/`failed`), and a sanitized `error`. `POST /run-agent` is a deprecated alias of the POST. Both POST routes require a trusted `Origin` (`require_same_origin`). Unknown or expired IDs return 404; completed records are process-local and pruned after one hour or beyond 100; no result payload is returned (ADR 0016). Despite the route name, no LLM summaries are generated. |
| `GET/PUT /api/settings`, `POST /api/settings/test` | Read/update runtime configuration and run bounded connection checks. Credential values are encrypted in the settings database and never returned. Mutation/test requests require an origin from `TRUSTED_SETTINGS_ORIGINS`; this is not authentication. |
| `WS /api/ws` | JSON action/payload CRUD for stocks, stock values, compatibility news, and `StockResume` records. The handshake requires a trusted `Origin` (closed with 1008 otherwise). Payloads are validated by models generated from the CRUD signatures (unknown fields rejected); each message runs in a worker thread with its own session. Validation and not-found errors return field-level, input-free messages; anything else returns a generic error. |

MCP role assignments are validated against the saved catalog, not role-specific
input/output contracts. Runtime tool schemas are passed to the configured LLM;
only explicitly assigned enabled tools are exposed for each role.

Daily summaries are persisted but have no read API or UI. `StockResume` is a distinct legacy model, not the LLM-generated daily summary. The React app does not use the stock/news routes. Tests cover the root's API-only response, registered routes, and the `/api/ws` protocol.

## Collection and provider workflows

- **Manual update:** `app/backend/src/services/price_sync.py:update_stocks_workflow()` synchronizes news and requests a current price for each stored stock with a ticker. It runs from `POST /api/run-agent` on its own single-worker, process-local queue, separate from the collection queue, so the two can overlap (news sync stays guarded by its database lease). Task success reflects the news-sync result; per-stock price failures are only logged.
- **Scheduled/one-shot collection:** `python -m jobs.daily_collection` initializes persistence, upserts historical OHLCV from the first purchase date of each active stock, runs news sync, and generates summaries only when both price collection and news sync succeed. Any incomplete stage skips summaries and produces a non-zero process exit.
- **Dashboard manual collection:** `POST /api/collection/run` accepts an optional JSON `stock_id` and immediately returns a task ID; `GET /api/collection/run/{task_id}` returns task status, a JSON-safe result, and an error. All-stock runs reuse the daily pipeline. A selected-stock run limits price collection and summary generation to that stock, while news sync remains date-wide and uses its existing database lease. Task state is currently held in the API process and is lost on restart; it is not shared across API workers/replicas.
- **Manual collection safeguards:** Selected-stock requests require an active stock with at least one purchase lot. Only one task may be queued/running per process; overlapping submissions receive 409. POST submission and GET polling lazily prune completed records older than one hour and trim excess records to 100. An expired ID returns 404 when cleanup runs. A task completing after a pruning pass can temporarily push the retained count above the cap. API failure messages are generic, with details in server logs.
- **API trust boundary:** The existing API, including manual collection, is unauthenticated and assumes a trusted/local deployment boundary. Do not expose it beyond that boundary without authentication and rate limits.
- **News:** `run_daily_news_sync()` fetches ticker and distinct-industry news, normalizes/deduplicates articles, persists article associations and date-scoped reports, maintains compatibility `StockNews` rows, tracks sync status, and uses an expiring database lease.
- **Summaries:** `app/backend/src/services/daily_stock_summary.py` uses stored prices and report-linked stock/industry articles; it validates French sections and a 150–300 word range, then upserts one `DailyStockSummary` per stock/date with provider/model and input-count metadata.
- **Providers actually implemented:** LangChain's built-in `langchain[mcp]` `MCPAdapter` and FastMCP provide remote public HTTPS Streamable HTTP access to historical prices, symbol search, stock news, industry news, and stateless general news. MCP SDK 2.x is supported. For each fixed role, the configured LLM sees only its explicitly assigned tools on enabled servers, chooses and calls tools, then formats the result into the existing provider output. MCP schemas are metadata for tool calling, not role-matching contracts. Model output is bounded and checked at the application boundary; raw remote MCP results are not gated against strict role contracts. Summary and role-tool LLM providers are Ollama and OpenAI. The direct Alpha Vantage and Marketaux clients and their HTTP retry/pacing settings were removed; their historical rows and credential/selector configuration remain for compatibility but are not used.

`app/backend/Dockerfile` runs the API by default. The Compose collector profile overrides it with the one-shot collection module. The Kubernetes CronJob runs that same module at 02:00 UTC, but its image is a placeholder and its referenced secret is supplied externally; it is not a complete deployment or evidence of a configured database.

## Persistence and migration constraints

`app/backend/src/models/stocks.py` defines stock, price, purchase-lot, article/report/sync, compatibility news/resume, analysis-run, and summary models. `Stock` identity is `(ticker, exchange, currency)`; `StockValue` is unique by `(stock_id, date, provider)`; multiple `PurchaseLot` records form one portfolio position. Article identifiers/URLs/content fingerprints support deduplication, with separate stock and industry associations.

`app/backend/src/database/init_db.py` prepares the schema at API startup (ADR 0015): a database without application tables is built with `create_all` and stamped at head, an Alembic-tracked database is upgraded, and a legacy untracked database gets a one-time `create_all` plus upgrade. Only the API migrates; the collector verifies the schema is at head. The API also deletes retired settings (Azure OpenAI keys, `USE_OLLAMA`, HTTP retry settings) before seeding defaults. The host default SQLite URL points to repository-root `src/stocks.db` (configured relative to `TRADING_REPOSITORY_ROOT`), while root `stocks.db` is also preserved. Neither file is moved or automatically migrated. On the host, `TRADING_REPOSITORY_ROOT` resolves to the repository root; the backend image sets it to `/app/backend`, making its standalone SQLite fallback `/app/backend/src/stocks.db` writable. Compose overrides that fallback with PostgreSQL. There is no SQLite-to-Postgres import.

Alembic config lives at `app/backend/alembic.ini`; revisions `20261031_0001` (purchase lots) and `20261128_0002` (`stocks.industries`) under `app/backend/migrations/versions/` are both conditional. Neither is a full baseline; fresh databases are built from the models and stamped. `migrations/env.py` reuses the startup connection, or from the CLI targets the persisted `DATABASE_URL` and fails if the settings database is unreadable. Compose uses Postgres instead of either SQLite database and does not migrate their contents. Review database state before any schema change or migration; the existing startup bootstrap and limited Alembic history do not establish a general legacy-database migration guarantee.

## Local Compose and configuration

`compose.yaml` defines:

- PostgreSQL 16 Alpine with a named `postgres_data` volume and `pg_isready` healthcheck. No database host port is published. Its password is read from the mounted `postgres_password` secret file.
- The backend, which waits for healthy Postgres, uses the Compose PostgreSQL URL, has an `/api/health` container check, and is published only on `127.0.0.1:8000`.
- A separate `nginxinc/nginx-unprivileged` frontend serving on container port 8080, published only on `127.0.0.1:8080`. `app/frontend/nginx.conf` proxies `/api/` and the exact `/api/ws` path to backend port 8000 and serves the SPA fallback.
- An opt-in, one-shot collector under the `collector` profile. Compose passes an explicit environment allowlist to backend and collector; it does not use `env_file`.

The local Python default remains SQLite unless `DATABASE_URL` is set. Compose passes database host, name, and username separately, mounts the password secret file, and builds the SQLAlchemy URL in `app/backend/src/config.py`; URL components are escaped by SQLAlchemy. The local `.env` `DATABASE_URL` is not used by Compose. Provider credentials and the settings encryption key are also mounted as secret files rather than passed as container environment values. The backend entrypoint stages these read-only mounts for the unprivileged app user, then drops root privileges before starting the application. Do not equate the Compose volume with existing local data or backups. File-backed Compose secrets are intended for local development; Docker-daemon users can still access them.

The dashboard's settings are stored in `application_settings` on the durable `CONFIG_DATABASE_URL` bootstrap database, which defaults to `DATABASE_URL` for compatibility. The MCP registry, including bearer tokens, API keys, test status, and discovered tool metadata, is stored as one Fernet-encrypted setting using `SETTINGS_ENCRYPTION_KEY`; the key must be shared by the API and scheduled collector and backed up outside the database. The collector reads the same durable configuration database at startup, so dashboard changes are available to subsequent scheduled/manual collection calls without a separate provider configuration. Application `DATABASE_URL` and server bind settings take effect only at startup; changing the application database URL does not migrate or copy application data. Existing provider settings and historical rows are retained and are not migrated.

MCP registry mutations currently read and rewrite that whole setting without a database-level compare-and-swap. A refresh merges against the latest registry after remote discovery and rejects changed server credentials, but simultaneous writes in the final read/write window can still overwrite another update.

Remote MCP transport security is centralized in `services/mcp_remote.py`: LangChain's built-in adapter uses a FastMCP Streamable HTTP transport with an injected, pinned HTTPX client; only HTTPS port 443 is permitted; configured endpoint URLs with userinfo, query strings, or fragments are rejected; redirects, environment proxies, and non-public DNS answers are also rejected. An optional API key is encrypted with the registry and added as the `apikey` query parameter only to outbound requests (so the remote provider may log it). DNS is resolved and every answer must be globally routable. The HTTP network backend resolves again immediately before opening each TCP connection, validates the complete answer set, and connects to a numeric address while preserving the original hostname for TLS SNI and certificate verification. Timeouts, four-operation concurrency, tool count/schema size, SSE event size, response headers/bytes, result counts, and field sizes are bounded. Remote error text and SDK loggers that can emit remote payloads are suppressed. Settings mutation routes preserve the existing trusted-origin checks; this remains a no-login private/trusted deployment, not an authenticated public service.

The settings API intentionally has no login and must remain private/trusted-network-only. Mutation and connection-test origins must be explicitly trusted through `TRUSTED_SETTINGS_ORIGINS`; this protects browser requests against cross-site and DNS-rebinding origins but is not identity or authorization. Auto-configuration is a mutation with the same-origin safeguard, not authentication. Its tool metadata may leave the deployment when the configured provider is OpenAI; with Ollama, the endpoint location is determined by the operator's configuration. It is an explicit request, not a background process. Provider tests use saved configuration and make bounded outbound requests.

## Unwired schema/helpers

- `AnalysisRun` has persistence code but no active analysis-generation API/workflow.
- The `StockResume` API/WebSocket behavior is legacy CRUD; it is not the daily-summary workflow.

Do not present these as user capabilities unless a route or active workflow wires them in.

## Code and test map

| Area | Key files |
|---|---|
| Application entry/startup and API root | `app/backend/src/main.py` |
| HTTP/WebSocket stock, news, report, and search routes | `app/backend/src/api/websocket_handler.py`; persistence helpers in `app/backend/src/api/crud.py` |
| Portfolio API and calculations | `app/backend/src/api/portfolio.py`, `app/backend/src/services/portfolio.py` |
| Manual collection task API | `app/backend/src/api/collection.py`, `app/backend/src/jobs/daily_collection.py` |
| Database/config/models | `app/backend/src/database/init_db.py`, `app/backend/src/database/configuration.py`, `app/backend/src/config.py`, `app/backend/src/models/stocks.py` |
| Settings API and dashboard | `app/backend/src/api/settings.py`, `app/backend/src/api/mcp_settings.py`, `app/backend/src/runtime_settings.py`, `app/frontend/src/SettingsPage.tsx` |
| Providers and orchestration | `app/backend/src/services/news_sync.py`, `app/backend/src/services/price_sync.py`, `app/backend/src/services/market_data.py`, `app/backend/src/services/daily_stock_summary.py`, `app/backend/src/jobs/daily_collection.py`, `app/backend/src/utils/` |
| React UI/build/proxy | `app/frontend/src/`, `app/frontend/vite.config.ts`, `app/frontend/Dockerfile`, `app/frontend/nginx.conf` |
| CI and infrastructure | `.github/workflows/ci.yml`, `Makefile`, `compose.yaml`, `deploy/kubernetes/daily-collection-cronjob.yaml` |

Backend test modules live in `app/backend/tests/` and are scoped by filename: `test_agent_runs.py`; `test_collection_api.py`; `test_compose_config.py` and `test_config_paths.py`; `test_daily_collection.py` and `test_daily_stock_summary.py`; `test_database.py`; `test_http.py`; `test_llm.py`; `test_market_data.py`; `test_mcp_remote.py`; `test_news_sync.py` and `test_price_sync.py`; `test_portfolio.py`; `test_settings_api.py`; `test_stocks.py`; and `test_websocket_handler.py` (protocol-level `/api/ws` tests). `tests/conftest.py` isolates the suite from the local `.env`, secrets, and database. Useful entry points from repository root:

```sh
make sync
make lint
make test
make frontend-build
make build
make docker-build
docker compose config
docker compose build backend frontend
```

`make db-upgrade` runs Alembic with `app/backend/alembic.ini`; it is not a substitute for assessing the target database. `app/backend/tests/test_compose_config.py` covers persistent Postgres configuration, required local credentials, opt-in collection, and the frontend HTTP/WebSocket proxy wiring.

**Validation status (2026-11-28 review follow-up):** `make lint` and `make test` pass; the backend and frontend Docker images build; migrations were exercised against SQLite in tests and manually against PostgreSQL 16. Local `make build` needs npm, which was unavailable, so the frontend was built through its Docker image.

## Safe-change reminders

Trace a route/job through service, model, and tests before changing behavior. Preserve listing identity, provider provenance, report date/scope semantics, portfolio currency constraints, compatibility surfaces, and the SQLite location unless the task explicitly changes them. Update this guide when active behavior or boundaries change; check `docs/product/` for product status and `docs/adr/` for recorded architectural decisions.

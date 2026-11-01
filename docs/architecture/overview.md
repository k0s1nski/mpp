# Architecture and implemented-feature overview

Code and tests are the evidence for this guide; documentation is not proof of implementation. This overview records active behavior and important limits, not roadmap items.

## Repository layout and runtime

- `app/backend/` owns the Python project (`pyproject.toml`, `uv.lock`), Python modules/packages directly under `src/`, Alembic config/migrations, and backend tests. The distribution name is `trading-back` (see `app/backend/pyproject.toml`).
- `app/frontend/` owns the React/TypeScript/Vite app, npm lock/config, frontend Dockerfile, and Nginx config.
- Root `Makefile` and `compose.yaml` provide development/build and local-stack entry points; root `docs/`, `README.md`, and `.github/workflows/ci.yml` contain project documentation and CI.
- `deploy/kubernetes/daily-collection-cronjob.yaml` is the only Kubernetes manifest: a collector CronJob. There is no Helm chart or web-service deployment.

Backend imports are rooted at `app/backend/src` (for example, `main:app` and `python -m jobs.daily_collection`). `make run` adds that source root to `PYTHONPATH`; the backend Dockerfile installs the `trading-back` distribution with its top-level modules and packages. The frontend is a separate npm package: its `build` script runs TypeScript project checks and Vite, while its Dockerfile builds with Node and serves the result from unprivileged Nginx. Nginx serves the React application and proxies `/api` HTTP and WebSocket traffic. FastAPI initializes the database on startup and `/` returns JSON API service metadata; no inline dashboard or backend frontend asset mount remains. The stock, portfolio, and manual-collection API routers are mounted in `app/backend/src/main.py`.

The browser UI is `app/frontend/src/App.tsx`: it reads portfolio and performance APIs, creates/edits/deletes purchase lots, provides provider-backed ticker autocomplete when adding a position, and starts/polls all-stock or selected-holding collection tasks. It does not expose news reports or daily summaries. Values use stored daily closes; there is no FX conversion. Mixed-currency wallet totals, weights, and performance are withheld, while per-position and per-currency figures remain in quote currency.

## User/API capabilities

Routes are implemented in `app/backend/src/api/websocket_handler.py`, `app/backend/src/api/portfolio.py`, `app/backend/src/api/collection.py`, and `app/backend/src/api/settings.py`.

| Interface | Implemented behavior |
|---|---|
| `GET /api/health` | Basic liveness response; does not report provider or database readiness. |
| `GET /api/stocks`, `/api/stocks/{stock_id}/values`, `/api/stocks/{stock_id}/news`, `/api/stocks/{stock_id}/resumes` | Stock, stored-price, compatibility-news, and legacy `StockResume` reads. |
| `GET /api/stocks/search?query=...` | Provider-backed symbol/name search. |
| `GET /api/marketaux/industries` | MarketAux industry catalog. |
| `GET /api/news/reports/{report_date}` | Date-scoped stock/industry news reports. |
| `GET /api/portfolio`, `GET /api/portfolio/performance` | Grouped purchase lots, currency-safe metrics, and stored-price performance series. |
| `POST /api/positions`, `PATCH /api/positions/{lot_id}`, `DELETE /api/positions/{lot_id}` | Purchase-lot management. A create request uses a ticker/date/price and exactly one of quantity or invested amount. |
| `POST /api/collection/run`, `GET /api/collection/run/{task_id}` | POST accepts an optional `{"stock_id": integer}` body (omitted/null means all stocks) and returns `{"task_id": string, "status": "queued"}` with HTTP 202. A selected stock must be active and have a purchase lot; otherwise POST returns 422. Only one task may be queued/running per process; further submissions return 409. GET returns `task_id`, `status`, JSON-safe `result`, and sanitized `error`; failure details are logged server-side. POST submission and GET polling lazily prune completed records older than one hour and trim excess records to 100. The cap can be exceeded temporarily after an in-flight task completes. An expired task ID returns 404 once cleanup runs; unknown/removed IDs also return 404. |
| `POST /api/run-agent`, `POST /run-agent` | Both invoke `update_stocks_workflow()`; despite the route name, they do not generate LLM summaries. |
| `GET/PUT /api/settings`, `POST /api/settings/test` | Read/update runtime configuration and run bounded connection checks. Credential values are encrypted in the settings database and never returned. Mutation/test requests require an origin from `TRUSTED_SETTINGS_ORIGINS`; this is not authentication. |
| `WS /api/ws` | JSON action/payload CRUD for stocks, stock values, compatibility news, and `StockResume` records. |

Daily summaries are persisted but have no read API or UI. `StockResume` is a distinct legacy model, not the LLM-generated daily summary. The React app does not use the stock/news routes. Tests cover the root's API-only response and registered HTTP/WebSocket routes; there are no protocol-level WebSocket tests.

## Collection and provider workflows

- **Manual update:** `app/backend/src/agents.py:update_stocks_workflow()` synchronizes news and requests a current price for each stored stock with a ticker.
- **Scheduled/one-shot collection:** `python -m jobs.daily_collection` initializes persistence, upserts historical OHLCV from the first purchase date of each active stock, runs news sync, and generates summaries only when both price collection and news sync succeed. Any incomplete stage skips summaries and produces a non-zero process exit.
- **Dashboard manual collection:** `POST /api/collection/run` accepts an optional JSON `stock_id` and immediately returns a task ID; `GET /api/collection/run/{task_id}` returns task status, a JSON-safe result, and an error. All-stock runs reuse the daily pipeline. A selected-stock run limits price collection and summary generation to that stock, while news sync remains date-wide and uses its existing database lease. Task state is currently held in the API process and is lost on restart; it is not shared across API workers/replicas.
- **Manual collection safeguards:** Selected-stock requests require an active stock with at least one purchase lot. Only one task may be queued/running per process; overlapping submissions receive 409. POST submission and GET polling lazily prune completed records older than one hour and trim excess records to 100. An expired ID returns 404 when cleanup runs. A task completing after a pruning pass can temporarily push the retained count above the cap. API failure messages are generic, with details in server logs.
- **API trust boundary:** The existing API, including manual collection, is unauthenticated and assumes a trusted/local deployment boundary. Do not expose it beyond that boundary without authentication and rate limits.
- **News:** `run_daily_news_sync()` fetches ticker and distinct-industry news, normalizes/deduplicates articles, persists article associations and date-scoped reports, maintains compatibility `StockNews` rows, tracks sync status, and uses an expiring database lease.
- **Summaries:** `app/backend/src/services/daily_stock_summary.py` uses stored prices and report-linked stock/industry articles; it validates French sections and a 150–300 word range, then upserts one `DailyStockSummary` per stock/date with provider/model and input-count metadata.
- **Providers actually implemented:** Alpha Vantage is the sole market-data adapter (including search); MarketAux is the news provider. Summary LLM providers are Ollama, Azure OpenAI, and OpenAI. A protocol or configuration value does not imply another adapter is available. `app/backend/src/utils/http.py` applies provider intervals, bounded retries, exponential backoff, and `Retry-After` handling to external GET requests.

`app/backend/Dockerfile` runs the API by default. The Compose collector profile overrides it with the one-shot collection module. The Kubernetes CronJob runs that same module at 02:00 UTC, but its image is a placeholder and its referenced secret is supplied externally; it is not a complete deployment or evidence of a configured database.

## Persistence and migration constraints

`app/backend/src/models/stocks.py` defines stock, price, purchase-lot, article/report/sync, compatibility news/resume, analysis-run, and summary models. `Stock` identity is `(ticker, exchange, currency)`; `StockValue` is unique by `(stock_id, date, provider)`; multiple `PurchaseLot` records form one portfolio position. Article identifiers/URLs/content fingerprints support deduplication, with separate stock and industry associations.

`app/backend/src/database/init_db.py` creates metadata at application/collector startup and applies a compatibility addition for `stocks.industries`; startup does not run Alembic. The host default SQLite URL points to repository-root `src/stocks.db` (configured relative to `TRADING_REPOSITORY_ROOT`), while root `stocks.db` is also preserved. Neither file is moved or automatically migrated. On the host, `TRADING_REPOSITORY_ROOT` resolves to the repository root; the backend image sets it to `/app/backend`, making its standalone SQLite fallback `/app/backend/src/stocks.db` writable. Compose overrides that fallback with PostgreSQL. There is no SQLite-to-Postgres import.

Alembic config and the one conditional purchase-lots revision live at `app/backend/alembic.ini` and `app/backend/migrations/versions/20261031_0001_purchase_lots.py`. That revision skips creation if `stocks` is absent or `purchase_lots` already exists; it is not a baseline schema migration. Compose uses Postgres instead of either SQLite database and does not migrate their contents. Review database state before any schema change or migration; the existing startup bootstrap and limited Alembic history do not establish a general legacy-database migration guarantee.

## Local Compose and configuration

`compose.yaml` defines:

- PostgreSQL 16 Alpine with a named `postgres_data` volume and `pg_isready` healthcheck. No database host port is published. `POSTGRES_PASSWORD` is required; there is no fallback password.
- The backend, which waits for healthy Postgres, uses the Compose PostgreSQL URL, has an `/api/health` container check, and is published only on `127.0.0.1:8000`.
- A separate `nginxinc/nginx-unprivileged` frontend serving on container port 8080, published only on `127.0.0.1:8080`. `app/frontend/nginx.conf` proxies `/api/` and the exact `/api/ws` path to backend port 8000 and serves the SPA fallback.
- An opt-in, one-shot collector under the `collector` profile. Compose passes an explicit environment allowlist to backend and collector; it does not use `env_file`.

The local Python default remains SQLite unless `DATABASE_URL` is set. Compose overrides it to Postgres. Do not equate the Compose volume with existing local data or backups. `app/backend/src/config.py` loads the root `.env` (when present) and defines provider/runtime settings; Compose explicitly passes the settings it supports.

The dashboard's settings are stored in `application_settings` on the durable `CONFIG_DATABASE_URL` bootstrap database, which defaults to `DATABASE_URL` for compatibility. Saved credentials use Fernet encryption with `SETTINGS_ENCRYPTION_KEY`, which must be backed up outside the database. Live provider/model/retry/summary settings are read from this store at use time; application `DATABASE_URL` and server bind settings take effect only at startup. Changing the application database URL does not migrate or copy application data. The API initializes the application database at startup; a manual dashboard collection run does not reload pending restart-only settings. The standalone scheduled collector remains environment-configured and initializes its own database target.

The settings API intentionally has no login and must remain private/trusted-network-only. Mutation and connection-test origins must be explicitly trusted through `TRUSTED_SETTINGS_ORIGINS`; this protects browser requests against cross-site and DNS-rebinding origins but is not identity or authorization. Provider tests use saved configuration and make bounded outbound requests.

## Unwired schema/helpers

- `AnalysisRun` has persistence code but no active analysis-generation API/workflow.
- `app/backend/src/agent/tools/web.py`, `app/backend/src/agent/tools/crawl.py`, and `app/backend/src/utils/crawlService.py` define web-search/crawling helpers, but they are not connected to the stock-update or collection workflows.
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
| Settings API and dashboard | `app/backend/src/api/settings.py`, `app/backend/src/runtime_settings.py`, `app/frontend/src/SettingsPage.tsx` |
| Providers and orchestration | `app/backend/src/agents.py`, `app/backend/src/services/market_data.py`, `app/backend/src/services/daily_stock_summary.py`, `app/backend/src/jobs/daily_collection.py`, `app/backend/src/utils/` |
| React UI/build/proxy | `app/frontend/src/`, `app/frontend/vite.config.ts`, `app/frontend/Dockerfile`, `app/frontend/nginx.conf` |
| CI and infrastructure | `.github/workflows/ci.yml`, `Makefile`, `compose.yaml`, `deploy/kubernetes/daily-collection-cronjob.yaml` |

Backend test modules live in `app/backend/tests/` and are scoped by filename: `test_agents.py`; `test_compose_config.py` and `test_config_paths.py`; `test_daily_collection.py` and `test_daily_stock_summary.py`; `test_database.py`; `test_http.py`; `test_llm.py` and `test_market_data.py`; `test_news.py`; `test_portfolio.py`; and `test_stocks.py`. There are no protocol-level WebSocket tests. Useful entry points from repository root:

```sh
make sync
make test
make frontend-build
make build
make docker-build
docker compose config
docker compose build backend frontend
```

`make db-upgrade` runs Alembic with `app/backend/alembic.ini`; it is not a substitute for assessing the target database. `app/backend/tests/test_compose_config.py` covers persistent Postgres configuration, required local credentials, opt-in collection, and the frontend HTTP/WebSocket proxy wiring.

**Validation status for this refresh:** `make test` passed (57 tests); `uv build` succeeded; Compose configuration and current backend/frontend Docker builds succeeded; `nginx -t` passed with a temporary local backend host mapping. `make build` failed locally because npm is unavailable on the host, although the frontend build succeeded in Docker. The Compose services were not started, so database startup and end-to-end HTTP/WebSocket integration were not runtime-tested.

## Safe-change reminders

Trace a route/job through service, model, and tests before changing behavior. Preserve listing identity, provider provenance, report date/scope semantics, portfolio currency constraints, compatibility surfaces, and the SQLite location unless the task explicitly changes them. Update this guide when active behavior or boundaries change; check `docs/product/` for product status and `docs/adr/` for recorded architectural decisions.

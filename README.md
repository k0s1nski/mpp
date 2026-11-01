# Trading Back Project

Trading Back consists of a FastAPI backend, a React/Vite portfolio frontend, and a separate scheduled collector. The backend retains its existing HTTP and WebSocket API routes.

## Project Structure

```
trading-back
├── app/
│   ├── backend/                 # Python package, uv project/lock/config, Dockerfile
│   │   ├── src/                 # Backend Python modules and packages
│   │   ├── migrations/          # Alembic environment and revisions
│   │   └── tests/               # Backend tests
│   └── frontend/                # React/Vite app, npm lock/config, Dockerfile, Nginx
├── deploy/kubernetes/           # Existing collector CronJob manifest
├── docs/                        # Product, architecture, and ADR documentation
├── .github/                     # CI and repository guidance
├── .env.example                 # Environment variable reference
├── Makefile                     # Root development/build/DB commands
├── compose.yaml                 # Local PostgreSQL + API + frontend stack
└── README.md
```

## Application settings

The portfolio UI includes a **Settings** page for application and provider configuration. Settings are persisted in the database; safe provider, model, retry, summary, and timeout changes are read live. `DATABASE_URL`, `WEBSOCKET_HOST`, and `WEBSOCKET_PORT` are pending-restart settings. The bundled `make run` and backend container entry points load their saved values before binding. Existing direct `uvicorn main:app` deployments must continue to provide their bind host and port through the server command/environment.

The settings database is a bootstrap dependency:

- `CONFIG_DATABASE_URL` selects the durable database where settings are stored. It defaults to `DATABASE_URL` for compatibility.
- Before changing `DATABASE_URL` in the UI, set `CONFIG_DATABASE_URL` explicitly to the current/stable settings database and keep it available across restarts. On restart, the backend reads the pending application `DATABASE_URL` from this bootstrap database and switches the application data connection. The page never suggests that the current connection changes immediately.
- Changing `DATABASE_URL` changes the backend's connection target; it does not copy or migrate existing application data. Back up the current database and migrate data/schema separately before switching production data stores.
- If the settings database is missing or unavailable at startup, the backend fails startup rather than silently ignoring saved settings. If the bootstrap URL is not explicitly pinned before changing the environment `DATABASE_URL`, the new value may point to a database that has no settings; keep the original URL available as `CONFIG_DATABASE_URL`.

Credentials saved through the page are encrypted with Fernet using `SETTINGS_ENCRYPTION_KEY`, which must be supplied outside the database and is never editable in the page. Generate a key with:

```sh
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Back up this key separately from the database. A missing, changed, or damaged key causes startup to fail closed when encrypted settings exist. To rotate it, stop the backend, back up the settings database and old key, set `SETTINGS_ENCRYPTION_KEY` to the old key and `NEW_SETTINGS_ENCRYPTION_KEY` to the generated replacement, then run `python -m database.rotate_settings_key` from the backend source environment. After successful completion, replace `SETTINGS_ENCRYPTION_KEY` with the new key and remove `NEW_SETTINGS_ENCRYPTION_KEY` before restarting. Never put either key in source control or command output.

Secret fields are never returned by the API; responses expose only whether a value is configured. Blank secret inputs preserve saved credentials. Use the explicit **Clear** action to remove a saved credential (an environment fallback may still be configured). Provider tests use saved values only, do not submit or persist draft credentials, and may make external network requests or consume API quota. Database/provider failures are returned as generic messages, not raw URLs or provider responses.

This application intentionally has no login and must remain private/trusted-network-only. Settings mutation and test routes require an exact `Origin` listed in `TRUSTED_SETTINGS_ORIGINS` and a trusted request host; configure the allowed dashboard origin in the environment when using a non-default host or port. These checks are defense in depth, not authentication. Ollama endpoints are restricted to local/private destinations and Marketaux/Azure endpoints are constrained to their service hostnames. The separate scheduled collector is environment-configured and is explicitly outside live dashboard-setting updates; update its environment and restart it separately.

The Settings page exposes all application/provider runtime values from `config.py`: `DATABASE_URL`, `WEBSOCKET_HOST`, `WEBSOCKET_PORT`, `OPENAI_API_KEY`, `OPENAI_MODEL`, `USE_OLLAMA`, `OLLAMA_BASE_URL`, `OLLAMA_MODEL`, `LLM_PROVIDER`, `AZURE_OPENAI_API_KEY`, `AZURE_OPENAI_ENDPOINT`, `AZURE_OPENAI_DEPLOYMENT`, `AZURE_OPENAI_API_VERSION`, `SUMMARY_PRICE_HISTORY_DAYS`, `SUMMARY_NEWS_ARTICLES_PER_SCOPE`, `ALPHA_VANTAGE_API_KEY`, `MARKET_DATA_PROVIDER`, `MARKETAUX_API_TOKEN`, `MARKETAUX_BASE_URL`, `NEWS_PROVIDER`, `HTTP_MAX_ATTEMPTS`, `HTTP_BACKOFF_SECONDS`, `ALPHA_VANTAGE_REQUEST_INTERVAL_SECONDS`, `MARKETAUX_REQUEST_INTERVAL_SECONDS`, and both provider request timeouts. `CONFIG_DATABASE_URL`, `SETTINGS_ENCRYPTION_KEY`, and `TRUSTED_SETTINGS_ORIGINS` remain environment-managed bootstrap/security controls and are not editable in the page.

Python source and project configuration belong to `app/backend/`; the frontend has its own independent project and lockfile in `app/frontend/`. Compose and Docker builds use the repository root as the build context so both Dockerfiles can copy from their owned subdirectories. `deploy/kubernetes/` currently contains the collector manifest only; it is reserved for possible future Helm work, but there is no Helm chart.

Backend Python modules are imported from the `app/backend/src` root (for
example, `python -m jobs.daily_collection`; the ASGI app is `main:app`). The
distribution is still named `trading-back`. This layout change does not alter
HTTP/WebSocket contracts or move the root `src/stocks.db`.

## Local development

1. **Clone the repository:**
   ```
   git clone <repository-url>
   cd trading-back
   ```

2. **Install the `uv` package manager:**
   ```
   pip install uv
   ```

3. **Create a `.env` file:**
   ```
   cp .env.example .env
   ```

4. **Install locked backend dependencies** (Python 3.11+ and `uv`):
   ```
make sync
   ```

5. **Install frontend dependencies (Node.js 22+):**
   ```
make frontend-install
   ```

6. **Start the FastAPI server** (default host `127.0.0.1`, port `8000`):
   ```
make run
   ```

7. **Run the React/Vite development server** in another terminal:
   ```
npm --prefix app/frontend run dev
   ```
Open `http://127.0.0.1:5173`; Vite proxies `/api` and WebSocket requests to FastAPI. Run `make frontend-build` to build the frontend for serving through FastAPI at `/`.

8. **Check the health endpoint and WebSocket** (the latter is also available through Vite's proxy):
```
http://127.0.0.1:8000/api/health
ws://127.0.0.1:8000/api/ws
```

Make targets run Python commands with `uv --project app/backend`; `make db-upgrade` invokes the backend Alembic configuration. Migration behavior has not changed: the existing SQLAlchemy startup bootstrap and the limited Alembic history are not a general-purpose legacy-database migration guarantee. Review the migration and database state before applying it; do not infer that a migration is generally safe or production-ready.

### Local Docker Compose

From the repository root, start the interactive local stack:

```sh
cp .env.example .env
```

Edit `.env` and set the empty `POSTGRES_PASSWORD` to a strong, URI-safe value
before starting Compose. Using only letters and digits avoids URL-escaping
issues in the database URI. Then run:

```sh
docker compose up --build
```

Compose starts PostgreSQL 16 (`postgres:16-alpine`), the FastAPI backend, and
the React frontend served by unprivileged Nginx on container port 8080. The
frontend is available at `http://127.0.0.1:8080` and proxies `/api/` and
`/api/ws` to the backend, also published at `http://127.0.0.1:8000`. Both
published ports bind to localhost only; PostgreSQL has no host-published port.
It has a healthcheck and stores data in the named `postgres_data` volume. The
collector is not part of the default stack; opt into its one-shot service with
`docker compose --profile collector run --rm collector`.

Compose requires `POSTGRES_PASSWORD`; `.env.example` intentionally leaves it empty, and there are no fallback database credentials. Compose interpolates selected, explicitly allowlisted settings from the invoking environment or root `.env` into the backend and, when run, collector configuration. The `.env` file is not automatically copied into containers; provider and LLM settings are passed only to the backend and collector through that allowlist.

The Compose database is separate from the local SQLite databases. Compose configures the backend to use its PostgreSQL service; it does not copy or migrate data from either existing SQLite file (`stocks.db` or `src/stocks.db`). Both files remain preserved and separate, as do the existing root `.env` and `logs/`. Local Python runs use `DATABASE_URL` from the root `.env` when present. Without it, the application fallback points to `src/stocks.db`; `.env.example` instead sets `sqlite:///./stocks.db`, relative to the process working directory (the repository root for the documented Make commands). Check your own `.env` before choosing a database.

**Security and persistence:** Compose is for local development only and is not production-ready. Its backend and frontend ports bind only to `127.0.0.1`; PostgreSQL is not host-published. Do not commit `.env`. The PostgreSQL named volume persists container data across ordinary container recreation; it is not a backup, and removing the volume removes that Compose database's persisted contents. No production deployment or backup configuration is supplied by this Compose setup.

## Usage

- Connect to the WebSocket server to perform CRUD operations on stocks, stock values, and stock news.
- Use the provided API methods to create, read, update, and delete records.
- Create a position with `POST /api/positions`, supplying `ticker`, `buying_date`, `buying_price_per_share`, and exactly one of `quantity` or `invested_amount`. Multiple purchases of the same ticker are stored as separate lots.
- Read grouped holdings and portfolio metrics from `GET /api/portfolio`; daily historical portfolio values are available from `GET /api/portfolio/performance`. Use `PATCH /api/positions/{lot_id}` and `DELETE /api/positions/{lot_id}` to maintain a purchase lot.
- The overview reports daily change from the latest two distinct stored closes; until two closes are available, that metric is shown as unavailable.
- The refreshed dashboard supports adding, editing, and deleting lots, with the current portfolio value, average cost, gain/loss, allocation, and stored-price performance history.
- When adding a position, use the ticker autocomplete to search provider symbols or enter a ticker manually. The dashboard also lets you start collection for all holdings or one selected holding and monitor its status.
- Manual collection uses `POST /api/collection/run` with an optional `{"stock_id": 123}` body (`{}` or no body runs the all-stock job). A selected stock must be active and have a purchase lot (otherwise HTTP 422); only one task may be queued/running in each API process (otherwise HTTP 409). The response is HTTP 202 with a task ID; poll `GET /api/collection/run/{task_id}` for status. Completed task state is process-local and lost on restart. POST submissions and GET polls lazily prune completed records older than one hour and trim excess records to 100; expired IDs then return 404. The cap can be exceeded temporarily after an in-flight task completes. Failure responses are generic; use server logs for details. The scheduled collector remains available separately.
- The API is unauthenticated and assumes a local/trusted deployment boundary. Do not expose it beyond that boundary without authentication and rate limits.
- The wallet base currency is EUR. Until an FX provider is implemented, mixed-currency totals and portfolio weights are intentionally withheld; each position and per-currency totals remain labeled in its quote currency.

## Build and CI

Use the Makefile to run the same checks and builds as GitHub Actions:

```sh
make sync
make test
make build
make docker-build
```

`make build` builds the Vite dashboard and the Python distribution. `make docker-build` builds the backend image from `app/backend/Dockerfile` using the repository root as context, tagged `trading-back:local`. GitHub Actions runs the build and backend tests on pull requests and pushes to `main` or `master`; it does not publish images or deploy the application.

For the local Compose stack, `make compose-up` builds and starts the services,
`make compose-logs` follows their logs, and `make compose-down` stops them while
preserving the PostgreSQL volume. `make compose-collector` runs the opt-in
collector once. `docker compose down --volumes` removes the persisted Compose
database and should only be used when that data is intentionally disposable.

## Frontend feature review checklist

The React/Vite dashboard should be reviewed as a portfolio surface, not just a CRUD page. The core feature set to review for each release includes:

- portfolio overview, position allocation, and historical value chart
- create/edit/delete flows for purchase lots and duplicate ticker holdings
- quantity versus invested-amount input and form validation
- clear empty, loading, and error states across the app
- delete confirmation for purchase lots
- responsive layout for narrow screens and browser-based operations
- keyboard-friendly navigation and accessible controls
- consistent data-labeling and readable typography
- light/dark theme and an explicit AI-estimate disclaimer

The dashboard is a React/Vite application under `app/frontend/`; Nginx serves its production build and proxies `/api` HTTP and WebSocket requests to FastAPI. The backend root (`/`) returns API service metadata rather than rendering an inline dashboard.

## Stock search configuration

Market-data access is selected through `MARKET_DATA_PROVIDER` (currently `alpha_vantage`) and implemented behind the `MarketDataProvider` protocol. Set `ALPHA_VANTAGE_API_KEY` in your `.env` to enable provider-backed ticker search and prices. Alpha Vantage is reused because it is already integrated and has the retry/pacing safeguards described below. Its free-tier throughput may be insufficient as the wallet grows; retries help with transient errors but do not guarantee provider uptime or freshness, and European listing coverage must be checked for the actual holdings. Confirm the provider's current quota and coverage before relying on scheduled collection. Another provider can be added without changing portfolio calculations.

## News provider configuration

The application uses Marketaux as the news provider. Set the runtime secret in your environment as `MARKETAUX_API_TOKEN` and optionally override the base URL with `MARKETAUX_BASE_URL`. The default provider is selected through `NEWS_PROVIDER` and should stay on `marketaux`.

The ingestion workflow uses each stock's stored ticker when requesting price data; display names are not valid substitutes for provider symbols. Provider API credentials must not be written to logs. If a credential has appeared in a log, rotate it and remove or restrict access to the exposed log file.

The stock creation form no longer collects manual advice; the existing advice field remains available for agent workflows to populate. Each stock can be assigned up to three industries from the MarketAux industry catalog, exposed at `/api/marketaux/industries`. Daily news synchronization fetches stock-specific news by canonical ticker and industry news once per distinct selected industry across active stocks, within a UTC publication window for the sync date. Existing stocks with the legacy singular `industry` value continue to contribute that value. Articles are stored once with provider identity, source, publication time, sentiment, and raw provider metadata, then associated with each matching stock and industry scope. A database lease prevents concurrent daily runs; failed runs remain retryable, while a completed date is idempotent. The legacy `stock_news` records continue to be maintained for existing clients.

Split news reports are available from `GET /api/news/reports/{report_date}` using an ISO date such as `/api/news/reports/2026-10-04`. The response has separate `stock_reports` and `industry_reports` arrays, each including its scope, status, and normalized article details.

## Daily data collection

The standalone job `python -m jobs.daily_collection` collects daily OHLCV history for active stocks that have purchase lots, starting at each stock's earliest purchase date. It runs the existing Marketaux stock and industry news sync and generates French summaries after both data collectors succeed. Price rows retain the provider's trading date and are upserted by stock, date, and provider; news sync is guarded and idempotent by UTC date. The job exits non-zero if collection or summary generation fails.

The initial portfolio migration is `20261031_0001` under `app/backend/migrations/versions/`. The application still uses SQLAlchemy metadata creation to bootstrap existing tables at startup; Alembic contains the portfolio migration history. Run `make db-upgrade` to invoke the configured Alembic upgrade. The revision has conditional handling for a startup-created `purchase_lots` table and a database without a `stocks` table; these are revision-specific semantics, not a general migration-safety or production-readiness guarantee.

Provider calls use bounded retries for transient HTTP errors and `Retry-After`, exponential backoff, and per-provider minimum request intervals. Defaults are three attempts, one second of backoff, 12 seconds between Alpha Vantage calls, and one second between Marketaux calls. Adjust these values to the quotas of the API plans in use. Alpha Vantage plan limits may prevent a full stock universe from being collected in one run; monitor failed Kubernetes Jobs and provider usage.

For PostgreSQL, configure `DATABASE_URL` with the SQLAlchemy psycopg URL form, for example `postgresql+psycopg://user:password@host:5432/database`. SQLite remains the local-development default. The `psycopg[binary]` driver is included in project dependencies.

The Kubernetes CronJob manifest in `deploy/kubernetes/daily-collection-cronjob.yaml` runs at 02:00 UTC, prevents overlapping executions, and expects an externally provisioned Secret named `trading-back-collector-secrets` with `DATABASE_URL`, `ALPHA_VANTAGE_API_KEY`, and `MARKETAUX_API_TOKEN`. Build the backend image from the repository root with `docker build -f app/backend/Dockerfile -t trading-back:latest .`, publish it to your container registry, and replace the example image reference before applying the manifest. Do not commit database credentials or provider keys. The manifest requires Kubernetes 1.27 or newer for the `timeZone` field; PostgreSQL itself must be provisioned and backed up separately. This repository does not currently include a Helm chart.

Application file logs use `LOG_DIR` (default `logs`); the container writes them under `/tmp/trading-back-logs`, and the CronJob mounts ephemeral storage there. Kubernetes logs are also emitted to standard output.

Daily summaries use 14 trading-price records by default (configurable between 7 and 30) and up to five relevant articles for each of the industry and stock scopes (configurable between 5 and 10). The French output must contain 150–300 words and the sections “Tendances du cours”, “Événements marquants de l'industrie”, and “Impact potentiel sur l'action”; invalid model output is rejected and not stored. Rows in `daily_stock_summaries` are unique by stock and summary date and record ticker, LLM provider/model, context counts, and generation time.

Choose `LLM_PROVIDER=ollama` with `OLLAMA_BASE_URL`/`OLLAMA_MODEL`, or `LLM_PROVIDER=azure_openai` with `AZURE_OPENAI_API_KEY`, `AZURE_OPENAI_ENDPOINT`, `AZURE_OPENAI_DEPLOYMENT`, and optionally `AZURE_OPENAI_API_VERSION`. The existing `openai` provider remains supported. For Kubernetes, put the selected provider settings in the externally managed `trading-back-collector-secrets` Secret; an Ollama endpoint must be reachable from the Job Pod. Never commit LLM credentials.

Useful operations are `kubectl get cronjobs`, `kubectl get jobs`, and `kubectl logs job/<job-name>`. To pause collection, suspend the CronJob; already-running jobs are not terminated automatically. The job does not manage PostgreSQL provisioning or schema rollback.

## Contributing

Contributions are welcome! Please open an issue or submit a pull request for any improvements or bug fixes.

## License

This project is licensed under the MIT License. See the LICENSE file for details.# mpp

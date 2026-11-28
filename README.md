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

The portfolio UI includes a **Settings** page for application and provider configuration. Settings are persisted in the database; safe provider, model, and summary changes are read live. `DATABASE_URL`, `WEBSOCKET_HOST`, and `WEBSOCKET_PORT` are pending-restart settings. The bundled `make run` and backend container entry points load their saved values before binding. Existing direct `uvicorn main:app` deployments must continue to provide their bind host and port through the server command/environment.

The settings database is a bootstrap dependency:

- `CONFIG_DATABASE_URL` selects the durable database where settings are stored. It defaults to `DATABASE_URL` for compatibility.
- Before changing `DATABASE_URL` in the UI, set `CONFIG_DATABASE_URL` explicitly to the current/stable settings database and keep it available across restarts. On restart, the backend reads the pending application `DATABASE_URL` from this bootstrap database and switches the application data connection. The page never suggests that the current connection changes immediately.
- Changing `DATABASE_URL` changes the backend's connection target; it does not copy or migrate existing application data. Back up the current database and migrate data/schema separately before switching production data stores.
- If the settings database is missing or unavailable at startup, the backend fails startup rather than silently ignoring saved settings. If the bootstrap URL is not explicitly pinned before changing the environment `DATABASE_URL`, the new value may point to a database that has no settings; keep the original URL available as `CONFIG_DATABASE_URL`.

Settings seeded from the process environment and credentials saved through the page are encrypted with Fernet using `SETTINGS_ENCRYPTION_KEY`, which must be supplied outside the database and is never editable in the page. Compose mounts secret files under `/run/secrets` rather than putting their contents into container environment variables. Before starting Compose, create the files referenced by `.env.example`:

```sh
mkdir -p secrets
chmod 700 secrets
openssl rand -hex 32 > secrets/postgres_password
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())" > secrets/settings_encryption_key
touch secrets/openai_api_key
chmod 600 secrets/*
```

Relative `*_FILE` paths (such as `./secrets/...` in `.env`) are resolved against the repository root, matching Compose, so host-run commands work from any directory. Add provider credentials to their corresponding files as needed, and keep the PostgreSQL password and encryption key non-empty. The backend entrypoint stages mounted files with app-user-only permissions before dropping root privileges; the application itself runs as the unprivileged `app` user. Restrict access to the source files and back up the encryption key separately from the database. A missing, changed, or damaged key causes startup to fail closed. To rotate the key, stop the backend, back up the settings database and old key, create a replacement key file, set `NEW_SETTINGS_ENCRYPTION_KEY_FILE` to its path, and run `python -m database.rotate_settings_key` from the backend source environment while the configured encryption-key file still contains the old key. After successful completion, replace the mounted encryption-key file with the replacement. Never put secret contents in source control or command output. File-backed Compose secrets keep contents out of container environment variables, but users with access to the Docker daemon or secret files can still access them; use a dedicated secrets manager for shared or production deployments.

The Compose PostgreSQL URL is built in the backend from separate host, database, and username values plus the mounted password file. SQLAlchemy encodes URL components, so passwords may contain reserved URI characters. PostgreSQL uses `POSTGRES_PASSWORD_FILE` only to initialize a new data volume; changing the password file later does not rotate credentials in an existing volume. Rotate the database role password explicitly before updating its file.

Secret fields are never returned by the API; responses expose only whether a value is configured. Blank secret inputs preserve saved credentials. Use the explicit **Clear** action to remove a saved credential (an environment fallback may still be configured). Provider tests use saved values only, do not submit or persist draft credentials, and may make external network requests or consume API quota. Database/provider failures are returned as generic messages, not raw URLs or provider responses.

This application intentionally has no login and must remain private/trusted-network-only. Settings mutation and test routes, the `POST /api/run-agent` and `POST /run-agent` routes, and the `/api/ws` WebSocket handshake require an exact `Origin` listed in `TRUSTED_SETTINGS_ORIGINS` and a trusted request host (the WebSocket is closed with code 1008 otherwise); configure the allowed dashboard origin in the environment when using a non-default host or port. These checks are defense in depth, not authentication. Remote MCP endpoints must be public HTTPS on port 443; DNS answers are validated and pinned per connection, redirects and proxies are disabled, TLS verification is enabled, concurrency/request/response sizes and timeouts are bounded, and SDK loggers that might emit remote payloads are suppressed. Configure only MCP operators trusted with task-specific stock symbols and search terms; portfolio holdings, balances, and account data are never sent. The scheduled collector reads the same durable settings database and uses the same encryption key as the backend.

The Settings page exposes the application and provider runtime values supported by `config.py`, including database and bind settings, OpenAI/Ollama configuration, market/news provider settings, summary limits, retry policy, and timeouts. `CONFIG_DATABASE_URL`, `SETTINGS_ENCRYPTION_KEY`, and `TRUSTED_SETTINGS_ORIGINS` remain environment-managed bootstrap/security controls and are not editable in the page. LLM providers are OpenAI and Ollama.

For one-time MCP role setup, manually invoke `POST /api/settings/mcp/auto-configure`. It discovers metadata only from enabled configured MCP servers and asks the already configured OpenAI or Ollama provider to match tools to the fixed application roles. Tool names, descriptions, and locally computed schema-compatibility labels are untrusted metadata sent to the selected provider; full input/output schemas are checked locally and are not sent. With OpenAI, the sent metadata may leave the deployment; with Ollama, where it is processed depends on the endpoint configured by the operator. Credentials are not sent to the LLM, and it does not call MCP tools. The backend accepts only exact discovered choices that pass existing role validation, saves the resulting assignments, and returns unmatched roles after clearing them. Discovery or LLM failure leaves previous assignments unchanged; if MCP settings change while matching is in progress, the operation returns a conflict and preserves the newer settings. This is manually triggered, not background behavior. The mutation uses the same-origin safeguard but the API has no authentication and must remain private/trusted-network-only.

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

4. **Install locked backend dependencies** (Python 3.11, pinned in `app/backend/.python-version` to match CI and the Docker image, and `uv`; `uv python install 3.11` provides it if missing):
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

Make targets run Python commands with `uv --project app/backend`; the API applies database migrations at startup (ADR 0015): a database without application tables is created from the models and stamped at the latest revision, a database already tracked by Alembic is upgraded, and a legacy untracked database is created/upgraded once to start tracking. Only the API migrates; the scheduled collector checks that the schema is current and fails with a clear message otherwise, so start the API before the collector after an upgrade. `make db-upgrade` applies the same revisions manually to the `DATABASE_URL` saved in the settings database (falling back to the environment value) and fails if the settings database cannot be read. The Alembic history is short; it is not a general guarantee for arbitrary legacy databases, so back up before upgrading important data.

### Local Docker Compose

From the repository root, start the interactive local stack:

```sh
cp .env.example .env
```

Edit `.env` for non-secret settings, then create and populate the secret files
as described above. Back up the encryption key separately from the database;
losing it prevents decrypting saved credentials. Then run:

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

Compose requires the PostgreSQL password and settings encryption key files; there are no fallback credentials or encryption keys. Non-secret settings are interpolated from the invoking environment or root `.env` into backend and collector configuration. The `.env` file is not automatically copied into containers. On first backend startup, the resolved editable settings are seeded into `application_settings`; saved values are not overwritten on later starts. Secret values are encrypted with the mounted settings encryption key.

The Compose database is separate from the local SQLite databases. Compose passes the database host, name, and username separately, mounts the password file, and the backend constructs an encoded SQLAlchemy `DATABASE_URL`; password characters requiring URI escaping are supported. PostgreSQL uses its password file only to initialize a new volume, so changing the file for an existing volume requires an explicit database-role password rotation. `DATABASE_URL` in `.env` is for local Python runs and is ignored by Compose. Compose does not copy or migrate data from either existing SQLite file (`stocks.db` or `src/stocks.db`). Both files remain preserved and separate, as do the existing root `.env` and `logs/`. Local Python runs use `DATABASE_URL` from the root `.env` when present. Without it, the application fallback points to `src/stocks.db`; `.env.example` instead sets `sqlite:///./stocks.db`, relative to the process working directory (the repository root for the documented Make commands). Check your own `.env` before choosing a database.

**Security and persistence:** Compose is for local development only and is not production-ready. Its backend and frontend ports bind only to `127.0.0.1`; PostgreSQL is not host-published. Do not commit `.env` or files in `secrets/`. File-backed secrets are still accessible to Docker-daemon users and host users with file access; use a dedicated secrets manager for shared or production deployments. The PostgreSQL named volume persists container data across ordinary container recreation; it is not a backup, and removing the volume removes that Compose database's persisted contents. No production deployment or backup configuration is supplied by this Compose setup.

## Usage

- Connect to the WebSocket server (`/api/ws`, with a trusted `Origin` header) to perform CRUD operations on stocks, stock values, stock news, and resumes. Each message is `{"action": ..., "payload": {...}}`; payloads are validated against the action's parameters, so unknown or missing fields return `Invalid payload: <field>: <message>`. Error messages never echo submitted values; unexpected server errors return a generic message, with details in the server logs.
- Start the stock update workflow with `POST /api/run-agent` (trusted `Origin` required). It returns HTTP 202 with a task ID; poll `GET /api/run-agent/{task_id}` for `queued`, `running`, `succeeded`, or `failed`. A second submission while one is active returns 409. `POST /run-agent` is a deprecated alias. **Breaking change (ADR 0016):** both POST routes previously ran synchronously and returned HTTP 200 with `status`/`message`/`data`.
- Use the provided API methods to create, read, update, and delete records.
- Create a position with `POST /api/positions`, supplying `ticker`, `buying_date`, `buying_price_per_share`, and exactly one of `quantity` or `invested_amount`. Multiple purchases of the same ticker are stored as separate lots.
- Read grouped holdings and portfolio metrics from `GET /api/portfolio`; daily historical portfolio values are available from `GET /api/portfolio/performance`. Use `PATCH /api/positions/{lot_id}` and `DELETE /api/positions/{lot_id}` to maintain a purchase lot.
- The overview reports daily change from the latest two distinct stored closes; until two closes are available, that metric is shown as unavailable.
- The dashboard has four tabs with linkable URLs (`#/`, `#/news`, `#/data`, `#/settings`):
  - **Portfolio:** totals, value over time against the amount invested, allocation, and holdings. An indicator shows how fresh prices are and links to the Data tab. Select a holding to open its detail page (`#/holding/{stock_id}`): closing-price chart with 1M/3M/1Y/All ranges, your average cost and purchase dates marked on the chart, each purchase's result with edit/delete, and the day's news for that stock.
  - **News:** the day's reports for your holdings and their industries (source, time, and sentiment), any earlier day, and a general news search over a date range (needs a general-news MCP tool assigned in Settings).
  - **Data:** start and follow the market data collection (all holdings or one) and the stock update, and see each holding's last close, its age, and whether it is current (up to 4 days old), stale, or missing.
- When adding a purchase, use the symbol autocomplete or enter a ticker manually. Saving a purchase (or changing its date) fetches that stock's price history in the background; the holding shows "Fetching price…" until it arrives. Collection stores prices from the first purchase onward plus the latest close before it, so a purchase made today or at a weekend immediately shows the most recent close. Charts can be read with the arrow keys as well as the mouse.
- Manual collection uses `POST /api/collection/run` with an optional `{"stock_id": 123}` body (`{}` or no body runs the all-stock job). A selected stock must be active and have a purchase lot (otherwise HTTP 422); only one task may be queued/running in each API process (otherwise HTTP 409). The response is HTTP 202 with a task ID; poll `GET /api/collection/run/{task_id}` for status. Completed task state is process-local and lost on restart. POST submissions and GET polls lazily prune completed records older than one hour and trim excess records to 100; expired IDs then return 404. The cap can be exceeded temporarily after an in-flight task completes. Failure responses are generic; use server logs for details. The scheduled collector remains available separately.
- The API is unauthenticated and assumes a local/trusted deployment boundary. Do not expose it beyond that boundary without authentication and rate limits.
- The wallet base currency is EUR. Until an FX provider is implemented, mixed-currency totals and portfolio weights are intentionally withheld; each position and per-currency totals remain labeled in its quote currency.

## Build and CI

Use the Makefile to run the same checks and builds as GitHub Actions:

```sh
make sync
make lint
make test
make build
make docker-build
```

`make lint` runs ruff over the backend sources, tests, and migrations. `make frontend-e2e` runs the dashboard's Playwright browser tests (desktop and mobile, API mocked) in the pinned `mcr.microsoft.com/playwright` image, so it needs only Docker; pass `E2E_ARGS` to filter, or `SCREENSHOTS=1` to save review screenshots under `app/frontend/screenshots/`. `app/frontend/e2e/live.spec.ts` drives a real backend instead when run with `LIVE=1` and `BACKEND_URL`. `make build` builds the Vite dashboard and the Python distribution (it needs Node.js/npm). `make docker-build` builds the backend image from `app/backend/Dockerfile` using the repository root as context, tagged `trading-back:local`; the image installs exactly the dependencies locked in `app/backend/uv.lock` (`uv sync --frozen --no-dev`), and `.dockerignore` keeps `.env`, `secrets/`, virtual environments, and local databases out of the build context. GitHub Actions runs lint, the build, backend tests, and the browser tests on pull requests and pushes to `main` or `master`; it does not publish images or deploy the application.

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

Market data and stock/industry news use remote Streamable HTTP MCP servers configured in **Settings → Remote MCP providers**. The client uses LangChain's built-in `langchain[mcp]` adapter with FastMCP and MCP SDK 2.x. Enter a public HTTPS endpoint, then optionally configure a bearer token or API key. The API key is sent as the `apikey` query parameter for EODHD-compatible endpoints; keep it out of the endpoint URL. Blank preserves a saved key; use **Clear saved API key** to remove it. Query-string credentials may be logged by the remote provider. Discover available tools, then explicitly assign tools to historical prices, symbol search, stock news, industry news, or general-news search. Assignments are checked against fixed input/output schema contracts and remote results are validated before use. Unassigned tools are never called. Existing `MARKET_DATA_PROVIDER`, `ALPHA_VANTAGE_API_KEY`, `NEWS_PROVIDER`, and `MARKETAUX_API_TOKEN`/`MARKETAUX_BASE_URL` configuration and historical records remain compatible as stored data, but do not select providers for the new execution path. The direct Alpha Vantage and Marketaux clients, and their HTTP retry/pacing settings (`HTTP_MAX_ATTEMPTS`, `HTTP_BACKOFF_SECONDS`, `*_REQUEST_INTERVAL_SECONDS`, `*_TIMEOUT_SECONDS`), were removed; those environment variables are now ignored.

## News provider configuration

General news is exposed as a stateless `GET /api/news/search?query=...` endpoint. Only the explicit search term and bounded date/limit parameters are sent to its assigned MCP tool; general results are not persisted.

The ingestion workflow uses each stock's stored ticker when requesting price data; display names are not valid substitutes for provider symbols. Provider API credentials must not be written to logs. If a credential has appeared in a log, rotate it and remove or restrict access to the exposed log file.

The stock creation form no longer collects manual advice; the existing advice field remains available for agent workflows to populate. Each stock can be assigned up to three industries from the MarketAux industry catalog, exposed at `/api/marketaux/industries`. Daily news synchronization fetches stock-specific news by canonical ticker and industry news once per distinct selected industry across active stocks, within a UTC publication window for the sync date. Existing stocks with the legacy singular `industry` value continue to contribute that value. Articles are stored once with provider identity, source, publication time, sentiment, and raw provider metadata, then associated with each matching stock and industry scope. A database lease prevents concurrent daily runs; failed runs remain retryable, while a completed date is idempotent. The legacy `stock_news` records continue to be maintained for existing clients.

Split news reports are available from `GET /api/news/reports/{report_date}` using an ISO date such as `/api/news/reports/2026-10-04`. The response has separate `stock_reports` and `industry_reports` arrays, each including its scope, status, and normalized article details.

## Daily data collection

The standalone job `python -m jobs.daily_collection` collects daily OHLCV history for active stocks that have purchase lots, starting at each stock's earliest purchase date. It runs the assigned MCP stock and industry news tools and generates French summaries after both data collectors succeed. Price rows retain the provider's trading date and are upserted by stock, date, and provider; news sync is guarded and idempotent by UTC date. The job exits non-zero if collection or summary generation fails.

Revisions live under `app/backend/migrations/versions/`: `20261031_0001` (purchase lots) and `20261128_0002` (`stocks.industries`, replacing the former ad-hoc startup `ALTER TABLE`). Both are conditional, so the one-time transition of legacy untracked databases is safe. New schema changes must ship as Alembic revisions; see "Local development" above and ADR 0015 for how startup applies them.

MCP calls use short connection/read/write timeouts, a single bounded response, and no retry behavior. The assigned remote service controls its own quotas and availability; monitor failed collection jobs and provider usage.

For PostgreSQL, configure `DATABASE_URL` with the SQLAlchemy psycopg URL form, for example `postgresql+psycopg://user:password@host:5432/database`. SQLite remains the local-development default. The `psycopg[binary]` driver is included in project dependencies.

The Kubernetes CronJob manifest in `deploy/kubernetes/daily-collection-cronjob.yaml` runs at 02:00 UTC and prevents overlapping executions. Configure its `CONFIG_DATABASE_URL` and `SETTINGS_ENCRYPTION_KEY` to access the same durable MCP registry as the backend; ensure the database and key are provisioned privately. Build the backend image from the repository root with `docker build -f app/backend/Dockerfile -t trading-back:latest .`, publish it to your container registry, and replace the example image reference before applying the manifest. Do not commit database credentials or provider keys. The manifest requires Kubernetes 1.27 or newer for the `timeZone` field; PostgreSQL itself must be provisioned and backed up separately. This repository does not currently include a Helm chart.

Application file logs use `LOG_DIR` (default `logs`); the container writes them under `/tmp/trading-back-logs`, and the CronJob mounts ephemeral storage there. Kubernetes logs are also emitted to standard output.

Daily summaries use 14 trading-price records by default (configurable between 7 and 30) and up to five relevant articles for each of the industry and stock scopes (configurable between 5 and 10). The French output must contain 150–300 words and the sections “Tendances du cours”, “Événements marquants de l'industrie”, and “Impact potentiel sur l'action”; invalid model output is rejected and not stored. Rows in `daily_stock_summaries` are unique by stock and summary date and record ticker, LLM provider/model, context counts, and generation time.

Choose `LLM_PROVIDER=ollama` with `OLLAMA_BASE_URL`/`OLLAMA_MODEL`, or `LLM_PROVIDER=openai` with `OPENAI_API_KEY` and `OPENAI_MODEL`. For Kubernetes, put the selected provider settings in the externally managed `trading-back-collector-secrets` Secret; an Ollama endpoint must be reachable from the Job Pod. Never commit LLM credentials.

Useful operations are `kubectl get cronjobs`, `kubectl get jobs`, and `kubectl logs job/<job-name>`. To pause collection, suspend the CronJob; already-running jobs are not terminated automatically. The job does not manage PostgreSQL provisioning or schema rollback.

## Contributing

Contributions are welcome! Please open an issue or submit a pull request for any improvements or bug fixes.

## License

This project is licensed under the MIT License. See the LICENSE file for details.# mpp

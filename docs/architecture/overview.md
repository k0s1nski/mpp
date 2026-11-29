# Architecture overview

Current design: [ADR 0017](../adr/0017-direct-yahoo-data-and-deterministic-signals.md).
Design spec: `docs/superpowers/specs/2026-11-29-portfolio-decision-support-design.md`.

## Runtime pieces

| Piece | Entry point | Role |
|---|---|---|
| API | `app/backend/src/main.py` (`main:app`, `make run`) | FastAPI; applies Alembic migrations at startup (ADR 0015); every route reads or writes the database only, never Yahoo or the LLM, except symbol search and the background fetch after a new instrument. |
| Collector | `python -m jobs.daily_collection` (Compose profile `collector`, Kubernetes CronJob) | Staged daily job; verifies the schema, never migrates. |
| MCP server | `python -m mcp_server.server` (`make mcp`) | Read-only stdio server for Claude Desktop; verifies the schema, never migrates. |
| Dashboard | `app/frontend/src/App.tsx` (React/Vite, served by Nginx) | Hash routes `#/`, `#/holding/{instrument_id}`, `#/transactions`, `#/news`, `#/settings`; French UI. |

## HTTP API

| Route | Purpose |
|---|---|
| `GET /api/health` | Liveness. |
| `GET/POST /api/accounts`, `PATCH /api/accounts/{id}` | Accounts (`cto`, `employee_savings`). |
| `GET /api/instruments`, `GET /api/instruments/search?query=`, `POST /api/instruments` | Instruments; search is Euronext Paris only (Yahoo); creating one schedules its collection. A fund needs `tracks_symbol`. |
| `GET/POST /api/instruments/{id}/nav` | Manual FCPE unit values. |
| `GET/POST /api/transactions`, `PATCH/DELETE /api/transactions/{id}` | Manual transactions; a change that would make a running quantity negative is rejected (422). |
| `GET /api/portfolio?as_of=` | Positions, per-account summaries, exposure (fund grouped with its share), totals with `incomplete`. |
| `GET /api/portfolio/performance?account_id=&as_of=` | Value series, XIRR, TWR, CAC 40 return. |
| `GET /api/portfolio/digest` | Latest weekly AI digest or `null`. |
| `GET /api/signals?date=` | Live signals for held instruments, buy and sell zones first. |
| `GET /api/holdings/{instrument_id}`, `PUT /api/holdings/{instrument_id}/rule` | Holding detail (positions, signal, explanation, levels, events, prices with SMA 50/200, fundamentals); saving levels returns the recomputed detail. |
| `GET /api/news?instrument_id=&days=` | Relevant articles; a fund reads its tracked share's news. |
| `POST /api/collection/run`, `GET /api/collection/run/{task_id}`, `GET /api/collection/runs` | Start the job in the background, poll it, list recent stage runs. |
| `GET/PUT /api/settings`, `POST /api/settings/test` | LLM provider and signal thresholds; secrets encrypted and never returned. |

Mutating routes require an `Origin` listed in `TRUSTED_SETTINGS_ORIGINS`. This is
defense in depth, not authentication: the app stays private/trusted-network only.

## Daily job stages

`jobs/daily_collection.py` runs `prices → benchmark → news → signals → explanations`.
Each stage writes a `job_run` row; a failing stage or symbol never stops the next.

| Stage | Module | What it does |
|---|---|---|
| prices | `jobs/daily_collection.py` | Incremental `PriceDaily` per share (first fetch starts 365 days before the first transaction), daily `FundamentalSnapshot`, `CorporateEvent` upserts. Funds are skipped; their tracked share is collected. |
| benchmark | same | CAC 40 (`^FCHI`) closes. |
| news | `services/news.py` | Yahoo + Google News RSS, last 7 days, de-duplicated by URL, LLM relevance filter with a company-name fallback. |
| signals | `services/signals.py` | Persists one `Signal` per held instrument per day. |
| explanations | `services/explanations.py` | French explanation per holding (only when its inputs changed) and a weekly digest; any invented number discards the text. |

## Backend modules (`app/backend/src`)

| Module | Responsibility |
|---|---|
| `models/schema.py` | All tables; one Alembic revision `20261129_0001`. |
| `services/market_data.py`, `services/yahoo.py` | Provider protocol and the `yfinance` implementation. |
| `services/ledger.py` | Transaction ordering (buys before sells on a date) and the holdings check. |
| `services/accounting.py` | PMP `Book`, positions, FCPE estimate, after-tax figures, cash, exposure. |
| `services/performance.py` | In-memory value series, XIRR, TWR, benchmark. |
| `services/indicators.py`, `services/signals.py` | Pure indicators; rule engine (`evaluate`) and database side (`evaluate_holdings`, `compute_signals`). |
| `services/holdings.py` | Holding detail and the signal list (used by the API and the MCP server). |
| `services/news.py`, `services/explanations.py` | News collection; AI texts with the number guard. |
| `services/serialize.py` | Decimal-as-string JSON views. |
| `database/configuration.py` | Settings table in the application database, Fernet-encrypted secrets. |

## Tests

Backend tests (`app/backend/tests/`, `make test`) never touch the network: Yahoo,
RSS and the LLM are faked, and each test gets a fresh migrated SQLite database
(`app_db` fixture). Browser tests (`app/frontend/e2e/`, `make frontend-e2e`) mock
every `/api` call and fail on any unmocked request.

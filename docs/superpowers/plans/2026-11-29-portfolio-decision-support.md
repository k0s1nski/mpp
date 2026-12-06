# Portfolio Decision Support Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Turn Trading Back into a fast, single-user portfolio app that tracks a Trade Republic CTO and an Amundi Sopra Steria FCPE, and shows a transparent buy / sell / neutral signal per holding, with AI used only to explain.

**Architecture:** Free Yahoo Finance data (`yfinance`) is collected by one daily job into PostgreSQL; pages only read the database. Accounting (PMP), performance (XIRR/TWR) and signals are plain Python over stored transactions and prices. The LLM (existing OpenAI/Ollama wrapper) writes French explanations, a weekly digest, and filters news relevance. A read-only stdio MCP server exposes the portfolio to Claude Desktop. The old MCP-client data path and legacy schema are deleted (no data migration: app is not deployed).

**Tech Stack:** Python ≥ 3.11, FastAPI, SQLAlchemy 2, Alembic, PostgreSQL (SQLite in tests), `yfinance`, LangChain OpenAI/Ollama (existing `utils/llm.py`), `mcp` (server side), React 19 + TypeScript + Vite, pytest, Playwright.

**Spec:** `docs/superpowers/specs/2026-11-29-portfolio-decision-support-design.md`

## Global Constraints

- No data migration and no backward compatibility: delete legacy code, tables and both Alembic revisions; ship one initial revision.
- Free data only: `yfinance` for prices, dividends, calendar, fundamentals, search, news; Google News RSS (`https://news.google.com/rss/search?q=<quoted company name>&hl=fr&gl=FR&ceid=FR:fr`) for French news; CAC 40 benchmark symbol `^FCHI`.
- Euronext Paris symbols use the `.PA` suffix; all money is EUR; no FX code.
- Pages never call Yahoo or the LLM; only the collection job and the "add instrument" background fetch do.
- The LLM never produces or alters a number, price or signal.
- Cost basis: PMP (weighted average), acquisition fees included in cost.
- After-tax estimate: CTO 30 % PFU on positive gain; employee savings 17.2 % social charges on positive gain, with the note "Plus-value PEE : prélèvements sociaux uniquement (estimation)".
- Signal defaults: SMA 200 / SMA 50, drawdown 20 %, extension 30 %, concentration 15 %, event window 14 days.
- Tests make no network calls: Yahoo, RSS and LLM are faked.
- Backend style: ruff config in `app/backend/pyproject.toml` (line length 120); tests in `app/backend/tests/`, `pythonpath = src`.
- No notifications, no broker import, no authentication, no public deployment.
- No new frontend dependencies.

**Test command** (from repo root), referred to below as `$T`:
`PYTHONPATH=app/backend/src uv run --project app/backend -- pytest -c app/backend/pytest.ini`

## Review Focus

1. **Selling more than held, or selling before the first buy date** → API returns 422 with a clear message; no negative quantities ever stored. (Task 5)
2. **Back-dated or edited transactions, and same-day buy + sell** → PMP and realised P&L are recomputed in date order, buys before sells on the same date. (Task 6)
3. **Instrument with no stored price yet / Yahoo returns empty or fails for one symbol** → position value is `null` with reason `"no_price"`, other symbols still collect, signals show "not enough history", no 500. (Tasks 4, 6, 10)
4. **FCPE with no NAV entered yet, or NAV dated before the first `SOP.PA` close** → value `null` (no NAV) or last NAV unchanged (no proxy close), flagged `estimate=false`. (Task 6)
5. **LLM unavailable, or LLM text contains a number not in its input** → explanation stored as absent; pages show signal and reasons without it. (Task 13)

---

## File map

Backend (`app/backend/src/`):

| File | Responsibility |
|---|---|
| `models/schema.py` (create; replaces `models/stocks.py`) | All ORM tables of spec §5.2 |
| `migrations/versions/20261129_0001_initial.py` (create) | Single initial revision |
| `services/market_data.py` (rewrite) | `MarketDataProvider` protocol + dataclasses |
| `services/yahoo.py` (create) | `YahooProvider` |
| `services/accounting.py` (create) | Positions, PMP, realised, cash, FCPE valuation, after-tax |
| `services/performance.py` (create) | Value series, XIRR, TWR, benchmark |
| `services/indicators.py` (create) | Pure indicator functions |
| `services/signals.py` (create) | Rule engine + persistence |
| `services/news.py` (create; replaces `news_sync.py`, `utils/news.py`) | Yahoo + RSS fetch, relevance filter, storage |
| `services/explanations.py` (create; replaces `daily_stock_summary.py`) | Per-holding explanation, weekly digest, number guard |
| `jobs/daily_collection.py` (rewrite) | Staged job with `job_run` records |
| `api/instruments.py`, `api/accounts.py`, `api/transactions.py`, `api/portfolio.py` (rewrite), `api/holdings.py`, `api/signals.py`, `api/news.py` (rewrite), `api/collection.py` (rewrite), `api/settings.py` (trim), `api/health.py` | HTTP routes |
| `mcp_server/server.py` (create) | Read-only stdio MCP server |

Deleted: `services/mcp_remote.py`, `api/mcp_settings.py`, `api/crud.py`, `api/agent_runs.py`, `api/websocket_handler.py`, `services/price_sync.py`, `services/news_sync.py`, `services/daily_stock_summary.py`, `utils/news.py`, `models/stocks.py`, both old migration files, and their tests. `database/rotate_settings_key.py` is kept and switched to the application engine in Task 2.

Frontend (`app/frontend/src/`): `api.ts` (rewrite types), `App.tsx`, `router.ts`, `pages/PortfolioPage.tsx`, `pages/HoldingPage.tsx`, `pages/TransactionsPage.tsx` (create, replaces `DataPage.tsx`), `pages/NewsPage.tsx`, `components/TransactionDialog.tsx` (replaces `PositionDialog.tsx`), `components/SignalCard.tsx` (create), `components/LineChart.tsx` (multi-series), `SettingsPage.tsx` (trim).

---

## Phase 1 — Clean slate

### Task 1: New schema and single initial migration

**Files:**
- Create: `app/backend/src/models/schema.py`, `app/backend/migrations/versions/20261129_0001_initial.py`
- Delete: `app/backend/src/models/stocks.py`, `app/backend/migrations/versions/20261031_0001_purchase_lots.py`, `app/backend/migrations/versions/20261128_0002_stock_industries.py`
- Modify: `app/backend/src/models/__init__.py`, `app/backend/migrations/env.py` (import `models.schema`), `app/backend/src/database/init_db.py` (drop legacy/untracked-database branch and `RETIRED_SETTING_KEYS`; keep: empty DB → `create_all` + stamp head; tracked DB → upgrade)
- Test: `app/backend/tests/test_schema.py` (replaces `test_database.py`, `test_stocks.py`)

**Interfaces:**
- Produces (SQLAlchemy models in `models.schema`, `Base` from `database.init_db`):
  - `Instrument(id, symbol: str unique, name, isin|None, exchange="XPAR", currency="EUR", sector|None, industry|None, kind: "share"|"fund"|"index", tracks_instrument_id|None FK instrument)`
  - `Account(id, name unique, kind: "cto"|"employee_savings", broker: str)`
  - `Transaction(id, account_id FK, instrument_id FK|None, kind: "buy"|"sell"|"dividend"|"fee"|"deposit"|"withdrawal", date, quantity: Numeric(24,10)|None, unit_price: Numeric(18,6)|None, fees: Numeric(18,6)=0, amount: Numeric(18,6)|None, unlock_date|None, source="manual", note|None, created_at)`
  - `PriceDaily(instrument_id, date, open, high, low, close, adjusted_close|None, volume)` unique `(instrument_id, date)`
  - `FundNav(instrument_id, date, nav: Numeric(18,6), source="manual")` unique `(instrument_id, date)`
  - `FundamentalSnapshot(instrument_id, date, pe|None, dividend_yield|None, high_52w|None, low_52w|None, market_cap|None)` unique `(instrument_id, date)`
  - `CorporateEvent(instrument_id, kind: "earnings"|"ex_dividend"|"dividend_payment", date, amount|None)` unique `(instrument_id, kind, date)`
  - `HoldingRule(instrument_id unique, target_weight_pct|None, buy_below|None, sell_above|None, stop|None, note|None)`
  - `Signal(instrument_id, date, status: "buy_zone"|"sell_zone"|"neutral", score: int, reasons: JSON)` unique `(instrument_id, date)`
  - `Explanation(id, scope: "holding"|"digest", instrument_id|None, date, text, model, input_hash)`
  - `NewsArticle(id, url unique, title, source|None, published_at|None, provider: "yahoo"|"google_rss", relevant: bool|None)` and `NewsArticleInstrument(article_id, instrument_id)` unique pair
  - `JobRun(id, job, stage, started_at, finished_at|None, status: "running"|"succeeded"|"failed", detail: JSON)`
  - Settings table stays where `database/configuration.py` defines it.

- [ ] **Step 1: Write failing tests** in `test_schema.py`:
  - `test_init_database_creates_all_tables` — on a fresh SQLite URL, `init_database()` then `inspect(engine).get_table_names()` ⊇ `{"instrument","account","transaction","price_daily","fund_nav","fundamental_snapshot","corporate_event","holding_rule","signal","explanation","news_article","news_article_instrument","job_run"}` and Alembic current revision == `"20261129_0001"`.
  - `test_price_daily_unique_per_day` — inserting two `PriceDaily` rows with the same `(instrument_id, date)` raises `IntegrityError`.
  - `test_transaction_kind_constraint` — `kind="gift"` raises `IntegrityError` (CheckConstraint).
- [ ] **Step 2: Run** `$T app/backend/tests/test_schema.py -v` → FAIL (`models.schema` missing).
- [ ] **Step 3: Implement** the models, the revision (id `20261129_0001`, `down_revision=None`, built from the models with explicit `op.create_table` calls), and the trimmed `init_database`.
- [ ] **Step 4: Run** `$T app/backend/tests/test_schema.py -v` → PASS.
- [ ] **Step 5: Commit** `git commit -m "Replace legacy schema with a single initial revision"`

### Task 2: Remove the MCP client path and legacy code; simplify settings

**Files:**
- Delete: files listed under "Deleted" in the file map, plus tests `test_mcp_remote.py`, `test_agent_runs.py`, `test_websocket_handler.py`, `test_news_sync.py`, `test_daily_stock_summary.py`, `test_price_sync.py`, `test_market_data.py`, `test_collection_api.py`, `test_daily_collection.py`, `test_portfolio.py`, `test_stocks.py`, `test_database.py` (rewritten in later tasks)
- Create: `app/backend/src/api/health.py` (`GET /api/health` → `{"status": "ok"}`)
- Modify: `main.py` (include only health + settings routers for now), `api/settings.py` (remove `DATABASE_URL`, `WEBSOCKET_HOST`, `WEBSOCKET_PORT` definitions; keep LLM and add signal-threshold keys in Task 10), `config.py` (remove `CONFIG_DATABASE_URL` split, MCP, Alpha Vantage, Marketaux, news-provider settings; settings DB = application DB), `database/configuration.py` (use the application engine), `pyproject.toml` (remove `mcp` *client-only* extras `langchain[mcp]`, `httpx2`, `httpcore2`; keep `mcp` for Task 15; add `yfinance`), `compose.yaml`, `.env.example`, `tests/conftest.py` (drop removed variables)
- Frontend: remove MCP sections from `SettingsPage.tsx`; temporarily stub pages that call deleted routes so `npm run build` passes
- Test: `app/backend/tests/test_settings_api.py` (update), `app/backend/tests/test_http.py` (update)

**Interfaces:**
- Produces: `GET /api/health`; settings API unchanged in shape (`GET/PUT /api/settings`, `POST /api/settings/test` with `provider: "llm"` only).

- [ ] **Step 1: Update tests:** `test_health_ok` (200, `{"status":"ok"}`); in `test_settings_api.py` assert `GET /api/settings` contains no `DATABASE_URL`/`WEBSOCKET_*`/MCP keys and still contains `LLM_PROVIDER`, `OPENAI_MODEL`, `OLLAMA_MODEL`.
- [ ] **Step 2: Run** `$T -q` → FAIL.
- [ ] **Step 3: Delete and trim** as listed; `uv lock --project app/backend`.
- [ ] **Step 4: Verify:** `$T -q` → PASS; `make lint` → no errors; `grep -rn "mcp_remote\|MARKETAUX\|ALPHA_VANTAGE\|CONFIG_DATABASE_URL" app/backend/src compose.yaml .env.example` → no output; `npm --prefix app/frontend run build` → succeeds.
- [ ] **Step 5: Commit** `git commit -m "Remove the MCP client data path and legacy code"`

---

## Phase 2 — Fast data

### Task 3: Yahoo provider

**Files:**
- Rewrite: `app/backend/src/services/market_data.py`
- Create: `app/backend/src/services/yahoo.py`
- Test: `app/backend/tests/test_yahoo.py`

**Interfaces:**
- Produces (in `services.market_data`):
  - dataclasses `SymbolMatch(symbol, name, exchange, kind)`, `PriceBar(date, open, high, low, close, adjusted_close, volume)`, `Fundamentals(pe, dividend_yield, high_52w, low_52w, market_cap, sector, industry, isin)` (all optional floats/str), `Event(kind, date, amount)`, `NewsItem(url, title, source, published_at)`
  - `class MarketDataProvider(Protocol)`: `search(query: str, limit: int = 10) -> list[SymbolMatch]`, `history(symbol: str, start: date) -> list[PriceBar]`, `fundamentals(symbol: str) -> Fundamentals`, `events(symbol: str) -> list[Event]`, `news(symbol: str) -> list[NewsItem]`
  - `get_market_data_provider() -> MarketDataProvider` returns `YahooProvider()`
  - `class ProviderError(RuntimeError)`
- `YahooProvider` wraps `yfinance.Ticker` / `yfinance.Search`; search keeps only results whose symbol ends with `.PA` or whose exchange is `PAR`; any `yfinance` exception or empty frame for history → `ProviderError`.

- [ ] **Step 1: Write failing tests** with `monkeypatch` replacing `yfinance.Ticker` and `yfinance.Search` by fakes returning pandas frames / dicts:
  - `test_search_keeps_only_euronext_paris` — fake results `SOP.PA`, `SOP` (NYSE), `AIR.PA` → returns symbols `["SOP.PA","AIR.PA"]`.
  - `test_history_maps_rows_to_price_bars` — frame with Date index, Open/High/Low/Close/Adj Close/Volume → `PriceBar` list in date order.
  - `test_history_empty_raises_provider_error`.
  - `test_events_from_calendar_and_dividends` — calendar earnings date + ex-dividend date + last dividends series → `Event` kinds `earnings`, `ex_dividend`, `dividend_payment`.
  - `test_fundamentals_missing_keys_are_none` — `info` without `trailingPE` → `pe is None`.
- [ ] **Step 2: Run** `$T app/backend/tests/test_yahoo.py -v` → FAIL.
- [ ] **Step 3: Implement** `YahooProvider` (dividend yield normalised to a fraction: Yahoo may return percent; if value > 1 divide by 100).
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `git commit -m "Add a Yahoo Finance market-data provider"`

### Task 4: Staged collection job and refresh API

**Files:**
- Rewrite: `app/backend/src/jobs/daily_collection.py`, `app/backend/src/api/collection.py`
- Test: `app/backend/tests/test_collection.py`

**Interfaces:**
- Consumes: `get_market_data_provider()`, models from Task 1.
- Produces:
  - `collect_instrument(session, provider, instrument: Instrument) -> dict` — prices (incremental from last stored date + 1; first time from `min(transaction.date) - 365 days`, or today − 400 days if no transaction), fundamentals snapshot for today, events upsert.
  - `run_collection(instrument_id: int | None = None, *, provider: MarketDataProvider | None = None, stages: tuple[str, ...] = STAGES) -> dict` with `STAGES = ("prices", "benchmark", "news", "signals", "explanations")`; each stage writes one `JobRun` (`job="daily"`); a stage failure is recorded and the next stages still run; unknown stages registered later (news/signals/explanations) are no-ops until their tasks add them via a `STAGE_HANDLERS: dict[str, Callable[[Session, MarketDataProvider, int | None], dict]]`.
  - Benchmark stage ensures an `Instrument(symbol="^FCHI", kind="index", name="CAC 40")` and collects its prices.
  - Fund instruments (`kind="fund"`) are skipped by the price stage; their `tracks_instrument` is collected instead.
  - `main()` CLI entry kept (`python -m jobs.daily_collection`).
  - API: `POST /api/collection/run` (body `{"instrument_id": int | null}`, same-origin guard, 202 `{"task_id"}`), `GET /api/collection/run/{task_id}` (`{"status","result","error"}`), `GET /api/collection/runs?limit=20` (latest `JobRun` rows). Keep the existing in-process executor pattern.

- [ ] **Step 1: Write failing tests** with a `FakeProvider`:
  - `test_first_collection_starts_365_days_before_first_transaction`.
  - `test_incremental_collection_requests_from_day_after_last_price`.
  - `test_one_symbol_failure_does_not_stop_others` — provider raises `ProviderError` for `AAA.PA`; `BBB.PA` prices saved; prices `JobRun.status == "failed"` with `detail["errors"] == {"AAA.PA": "..."}`; benchmark stage still `succeeded`.
  - `test_fund_collects_tracked_instrument_not_itself`.
  - `test_refresh_api_returns_task_and_status`.
- [ ] **Step 2: Run** `$T app/backend/tests/test_collection.py -v` → FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `git commit -m "Collect prices, fundamentals and events in a staged daily job"`

---

## Phase 3 — Accounting

### Task 5: Instruments, accounts and transactions API

**Files:**
- Create: `app/backend/src/api/instruments.py`, `app/backend/src/api/accounts.py`, `app/backend/src/api/transactions.py`
- Modify: `main.py` (include routers)
- Test: `app/backend/tests/test_transactions_api.py`

**Interfaces:**
- Produces:
  - `GET /api/instruments/search?query=` → `list[SymbolMatch]` (calls provider; 502 on `ProviderError`).
  - `POST /api/instruments` `{symbol, name, kind, tracks_symbol?}` → 201 instrument; idempotent on symbol; schedules `run_collection(instrument_id)` as a FastAPI background task.
  - `GET/POST /api/accounts`, `PATCH /api/accounts/{id}` (`name`), body `{name, kind, broker}`.
  - `GET /api/transactions?account_id=&instrument_id=`, `POST /api/transactions`, `PATCH /api/transactions/{id}`, `DELETE /api/transactions/{id}` (204).
  - `POST /api/instruments/{id}/nav` `{date, nav}` → 201; only for `kind="fund"`.
- Validation (422): buy/sell need `instrument_id`, `quantity > 0`, `unit_price > 0`; buy may give `amount` instead of `quantity` → `quantity = (amount − fees) / unit_price`; dividend/fee/deposit/withdrawal need `amount > 0`; `unlock_date` only on `employee_savings` accounts; date not in the future; a sell (or an edit/delete) that would make the running quantity for that account+instrument negative on any date → 422 `"Cette vente dépasse la quantité détenue à cette date."`.
- All mutating routes use `require_same_origin` from `api/settings.py`.

- [ ] **Step 1: Write failing tests:** `test_buy_with_amount_computes_quantity`, `test_sell_more_than_held_is_rejected`, `test_sell_before_first_buy_is_rejected`, `test_deleting_a_buy_that_a_later_sell_needs_is_rejected`, `test_unlock_date_rejected_on_cto`, `test_future_date_rejected`, `test_nav_rejected_for_shares`, `test_adding_instrument_schedules_collection` (monkeypatch `run_collection`).
- [ ] **Step 2: Run** `$T app/backend/tests/test_transactions_api.py -v` → FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `git commit -m "Record accounts, instruments and transactions"`

### Task 6: Positions, PMP, FCPE valuation and after-tax

**Files:**
- Create: `app/backend/src/services/accounting.py`
- Rewrite: `app/backend/src/api/portfolio.py` (`GET /api/portfolio`)
- Test: `app/backend/tests/test_accounting.py`

**Interfaces:**
- Produces:
  - `@dataclass Position(account_id, instrument_id, symbol, name, kind, quantity: Decimal, pmp: Decimal, invested: Decimal, price: Decimal | None, price_date: date | None, value: Decimal | None, value_is_estimate: bool, unrealised: Decimal | None, realised: Decimal, dividends: Decimal, fees: Decimal, tax_if_sold: Decimal | None, net_if_sold: Decimal | None, locked_quantity: Decimal, next_unlock: date | None, missing: str | None)` — `missing ∈ {None, "no_price", "no_nav"}`.
  - `positions(session, as_of: date) -> list[Position]` (quantity > 0 only, plus closed positions with realised ≠ 0 when `include_closed=True`).
  - `account_summary(session, as_of) -> list[dict]` with `value, invested, unrealised, realised, dividends, cash | None` (cash shown only if the account has ≥ 1 deposit).
  - `exposure_by_group(positions) -> dict[str, Decimal]` — groups a fund with its `tracks_instrument` (key = tracked symbol), weights as % of total value.
- Algorithm (pinned): process transactions per (account, instrument) sorted by `(date, buy before sell, id)`; buy: `cost += q*p + fees; qty += q`; sell: `realised += q*p − fees − q*(cost/qty); cost −= q*(cost/qty); qty −= q`; `pmp = cost/qty`; dividend → `dividends += amount`; fee → `fees += amount`.
- FCPE value: latest `FundNav` ≤ as_of; if a tracked close exists on/after the NAV date, `value = units × nav × close_today / close_on_or_before_nav_date`, `value_is_estimate = True`; with no NAV → `missing="no_nav"`.
- Tax: CTO `0.30 × max(unrealised, 0)`; employee savings `0.172 × max(unrealised, 0)`.
- `GET /api/portfolio` → `{as_of, positions, accounts, exposure, totals: {value, invested, unrealised, realised, dividends}}`; totals exclude positions with `missing`, and `totals.incomplete: bool`.

- [ ] **Step 1: Write failing tests:** `test_pmp_includes_buy_fees` (buy 10 @ 100 fee 2 → pmp 100.2), `test_partial_sell_realised_gain` (then sell 4 @ 120 fee 1 → realised 78.2, qty 6, pmp 100.2), `test_backdated_buy_recomputes_pmp`, `test_same_day_buy_then_sell_ordering`, `test_no_price_marks_missing_and_totals_incomplete`, `test_fcpe_estimate_from_tracked_close` (NAV 50 on D0, SOP close 100 on D0 and 110 today, 10 units → value 550, estimate True), `test_fcpe_without_nav_missing`, `test_fcpe_nav_after_last_close_uses_nav_unchanged`, `test_tax_cto_and_employee_savings`, `test_exposure_groups_fund_with_tracked_share`, `test_cash_only_when_deposit_exists`.
- [ ] **Step 2: Run** `$T app/backend/tests/test_accounting.py -v` → FAIL.
- [ ] **Step 3: Implement** with `Decimal` throughout; serialize as strings rounded to 2 dp (quantities 4 dp) in the API.
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `git commit -m "Compute positions with PMP, FCPE estimates and after-tax figures"`

### Task 7: Performance and benchmark

**Files:**
- Create: `app/backend/src/services/performance.py`
- Modify: `app/backend/src/api/portfolio.py` (`GET /api/portfolio/performance?account_id=`)
- Test: `app/backend/tests/test_performance.py`

**Interfaces:**
- Consumes: transaction replay from Task 6 (expose `holdings_on(session, day) -> dict[(account_id, instrument_id), Decimal]` from `accounting.py` if needed).
- Produces:
  - `value_series(session, start: date, end: date, account_id: int | None) -> list[{date, value, invested}]` over trading days with a stored close (carry last close forward; FCPE via Task 6 valuation).
  - `xirr(flows: list[tuple[date, float]]) -> float | None` — Newton then bisection fallback on [−0.99, 10]; `None` if no sign change.
  - `twr(series, flows) -> float` — daily chain `(V_t − F_t)/V_{t−1}`, flows = buys (+cost incl. fees) minus sells (−proceeds) minus dividends on day t.
  - `benchmark_return(session, start, end) -> float | None` from `^FCHI` closes.
  - Endpoint → `{series, xirr, twr, benchmark: {symbol: "^FCHI", return}, start}`; `start` = first transaction date.

- [ ] **Step 1: Write failing tests:** `test_xirr_single_year_ten_percent` (−1000 on 2025-01-01, +1100 on 2026-01-01 → 0.10 ± 1e-4), `test_xirr_none_without_sign_change`, `test_twr_ignores_deposit_timing` (doubling capital mid-period with flat prices → twr 0), `test_benchmark_return_from_index_closes`, `test_series_carries_last_close_over_missing_days`.
- [ ] **Step 2: Run** → FAIL. **Step 3: Implement.** **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `git commit -m "Add XIRR, TWR and CAC 40 comparison"`

### Task 8: Frontend — accounts, transactions, portfolio

**Files:**
- Rewrite: `app/frontend/src/api.ts` (types mirroring Tasks 5–7 responses), `pages/PortfolioPage.tsx`, `App.tsx`, `router.ts` (routes `#/`, `#/holding/:id`, `#/transactions`, `#/news`, `#/settings`)
- Create: `pages/TransactionsPage.tsx`, `components/TransactionDialog.tsx`, `components/NavDialog.tsx`
- Delete: `pages/DataPage.tsx`, `components/PositionDialog.tsx`
- Test: `app/frontend/e2e/portfolio.spec.ts`, `app/frontend/e2e/transactions.spec.ts` (mocked API, existing `fixtures.ts` pattern)

**Interfaces:**
- Transactions dialog: account select (with "new account" inline: name, kind, broker), kind select, instrument search (debounced 300 ms → `/api/instruments/search`, creates the instrument on pick), date (default today), quantity **or** amount for buys, unit price, fees, unlock date (only for employee-savings accounts), "Enregistrer et ajouter un autre" button keeping account and kind. Shows the API's 422 message inline.
- Portfolio page: totals (with "incomplet" badge when `totals.incomplete`), one card per account (value, invested, unrealised, realised, dividends, cash if present), exposure list with the Sopra Steria group, value-over-time chart with CAC 40 comparison, XIRR and TWR.
- Transactions page: filterable table, edit/delete, "Valeur liquidative" button per fund opening `NavDialog`; "Actualiser les données" button calling the collection API and showing the latest `JobRun` rows.

- [ ] **Step 1: Write failing e2e specs:** `adds a buy with an amount and keeps the dialog open with "add another"`, `shows the server message when a sell exceeds holdings`, `shows unlock date only for employee-savings accounts`, `shows the incomplete badge when a position has no price`, `shows combined Sopra Steria exposure`.
- [ ] **Step 2: Run** `make frontend-e2e E2E_ARGS="portfolio.spec.ts transactions.spec.ts"` → FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** the same + `npm --prefix app/frontend run build` → PASS.
- [ ] **Step 5: Commit** `git commit -m "Add transactions and account views to the dashboard"`

---

## Phase 4 — Signals

### Task 9: Indicators

**Files:**
- Create: `app/backend/src/services/indicators.py`
- Test: `app/backend/tests/test_indicators.py`

**Interfaces:**
- Produces (pure, `closes` oldest→newest, `list[float]`):
  - `sma(closes, n) -> float | None` (None if `len < n`)
  - `sma_slope(closes, n, lookback) -> float | None` — `sma(today) − sma(lookback trading days ago)`
  - `high_52w(highs) -> float | None` over last 252 values
  - `drawdown(close, high) -> float` — `1 − close/high`
  - `percentile_rank(value, history) -> float | None` — share of history ≤ value, None if empty

- [ ] **Step 1: Tests:** `test_sma_none_when_short`, `test_sma_values`, `test_slope_sign`, `test_high_52w_uses_last_252`, `test_drawdown`, `test_percentile_rank`.
- [ ] **Step 2: Run** → FAIL. **Step 3: Implement.** **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `git commit -m "Add price indicators"`

### Task 10: Rule engine, holding rules, signal API

**Files:**
- Create: `app/backend/src/services/signals.py`, `app/backend/src/api/signals.py`, `app/backend/src/api/holdings.py`
- Modify: `jobs/daily_collection.py` (register `"signals"` stage handler), `api/settings.py` (threshold keys)
- Test: `app/backend/tests/test_signals.py`

**Interfaces:**
- Consumes: Task 9 indicators, Task 6 `positions` / `exposure_by_group`, `HoldingRule`, `FundamentalSnapshot`, `CorporateEvent`.
- Produces:
  - `@dataclass Reason(rule: str, value: float | str | None, threshold: float | str | None, effect: int, text: str)` — `text` in French.
  - `@dataclass SignalResult(status, score, reasons: list[Reason])`
  - `Thresholds` dataclass with defaults `sma_long=200, sma_short=50, slope_lookback=20, drawdown=0.20, extension=0.30, concentration=0.15, event_days=14, valuation_min_days=365`; loaded from settings keys `SIGNAL_SMA_LONG`, `SIGNAL_SMA_SHORT`, `SIGNAL_DRAWDOWN`, `SIGNAL_EXTENSION`, `SIGNAL_CONCENTRATION`, `SIGNAL_EVENT_DAYS` (editable in Settings).
  - `evaluate(ctx: SignalContext, t: Thresholds) -> SignalResult` (pure); `SignalContext(closes, highs, today, fundamentals_history, events, rule: HoldingRule | None, weight: float | None, locked_all: bool, next_unlock: date | None)`.
  - `compute_signals(session, as_of) -> int` — one `Signal` row per held instrument (fund evaluated on its tracked instrument's prices, weight = group weight), upsert on `(instrument_id, date)`.
  - `GET /api/signals?date=` (latest by default) → list `{instrument_id, symbol, status, score, reasons}`; `GET /api/holdings/{instrument_id}` → `{instrument, positions, signal, rule, events_upcoming, prices: [{date, close, sma50, sma200}], fundamentals_latest}`; `PUT /api/holdings/{instrument_id}/rule` (same-origin).
- Rules (pinned effects): trend +1 (close > SMA200 and SMA50 slope > 0) / −1 (close < SMA200 and slope < 0); drawdown +1 (drawdown ≥ 0.20 and SMA200 slope over 60 days ≥ 0); extension −1 (close ≥ 1.30 × SMA200); valuation +1/−1 (P/E percentile ≤ 1/3 → +1, ≥ 2/3 → −1; if no P/E use dividend yield with inverted sense), disabled with effect 0 and text "Historique de valorisation insuffisant" until snapshots span ≥ 365 days; buy_below +2 (close ≤), sell_above −2 (close ≥), stop −2 (close ≤ stop); concentration −1 (weight > target or 0.15); event within 14 days → effect 0, text names the event and date. Not enough closes for SMA200 → trend/extension/drawdown effect 0 with "Historique de prix insuffisant".
- Status: `score ≥ 2 → buy_zone`, `score ≤ −2 → sell_zone`, else `neutral`. If `locked_all` and status is `sell_zone` → `neutral` with reason `"Parts bloquées jusqu'au <date>"`.

- [ ] **Step 1: Tests (pure `evaluate`):** `test_uptrend_with_buy_below_is_buy_zone`, `test_extended_concentrated_downtrend_is_sell_zone`, `test_short_history_gives_neutral_with_reason`, `test_valuation_disabled_under_one_year`, `test_stop_hit_is_sell_zone_score`, `test_locked_fund_never_sell_zone`, `test_event_reason_has_zero_effect`; integration `test_compute_signals_for_fund_uses_tracked_prices_and_group_weight`, `test_holdings_endpoint_shape`.
- [ ] **Step 2: Run** `$T app/backend/tests/test_signals.py -v` → FAIL. **Step 3: Implement.** **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `git commit -m "Compute transparent buy/sell signals per holding"`

### Task 11: Frontend — signal home and holding page

**Files:**
- Modify: `pages/PortfolioPage.tsx` (holdings list sorted `buy_zone`, `sell_zone`, `neutral`, each with status chip and top non-zero reason), `pages/HoldingPage.tsx`, `components/LineChart.tsx` (accept `series: {label, points, dashed?}[]` and horizontal `levels: {label, value}[]`), `SettingsPage.tsx` (threshold fields)
- Create: `components/SignalCard.tsx`
- Test: `app/frontend/e2e/holding.spec.ts`

**Interfaces:**
- Holding page: chart close + SMA50 + SMA200 + owner levels; `SignalCard` with status, score and every reason (effect sign shown as ▲/▼/•); position block per account with PMP, value ("estimation" label when `value_is_estimate`), unrealised, `net_if_sold` and tax; upcoming events; rule editor (target weight %, buy below, sell above, stop, note).

- [ ] **Step 1: e2e specs:** `lists buy-zone holdings first`, `shows all reasons on the holding page`, `saves a sell-above level and draws it on the chart`, `labels FCPE value as an estimate`.
- [ ] **Step 2: Run** → FAIL. **Step 3: Implement.** **Step 4: Run** + `npm --prefix app/frontend run build` → PASS.
- [ ] **Step 5: Commit** `git commit -m "Show signals on the portfolio and holding pages"`

---

## Phase 5 — AI where it pays

### Task 12: News collection and relevance filter

**Files:**
- Create: `app/backend/src/services/news.py`; rewrite `app/backend/src/api/news.py`
- Modify: `jobs/daily_collection.py` (register `"news"` stage)
- Test: `app/backend/tests/test_news.py`

**Interfaces:**
- Produces:
  - `fetch_google_rss(company_name: str, opener=urllib.request.urlopen) -> list[NewsItem]` (stdlib `urllib` + `xml.etree`; 10 s timeout).
  - `classify_relevance(items: list[NewsItem], company_name: str, llm=None) -> list[bool]` — one LLM call per instrument, JSON array of booleans of equal length; on any LLM error or bad JSON fall back to `company_name.lower() in title.lower()`.
  - `collect_news(session, provider, instrument_id: int | None) -> dict` — Yahoo `provider.news(symbol)` + RSS, de-duplicated by URL, last 7 days only, stores `relevant`.
  - `GET /api/news?instrument_id=&days=7` → relevant articles only, newest first.
- Fund instruments use their tracked instrument's name/symbol.

- [ ] **Step 1: Tests:** `test_rss_parsing` (fixture XML string), `test_dedup_by_url_across_providers`, `test_relevance_uses_llm_booleans`, `test_relevance_falls_back_to_name_match_on_llm_error`, `test_relevance_falls_back_on_length_mismatch`, `test_news_api_returns_relevant_only`.
- [ ] **Step 2: Run** → FAIL. **Step 3: Implement.** **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `git commit -m "Collect Yahoo and Google News articles with a relevance filter"`

### Task 13: Explanations and weekly digest

**Files:**
- Create: `app/backend/src/services/explanations.py`
- Modify: `jobs/daily_collection.py` (register `"explanations"` stage), `api/holdings.py` (add `explanation`), `api/portfolio.py` (`GET /api/portfolio/digest`)
- Test: `app/backend/tests/test_explanations.py`

**Interfaces:**
- Consumes: `utils.llm.get_llm_details()`, Task 10 `Signal`, Task 6 `positions`, Task 12 relevant news.
- Produces:
  - `numbers_in(text: str) -> set[str]` — regex `\d+(?:[.,]\d+)?`, normalised (comma → dot, trailing zeros stripped).
  - `allowed_numbers(payload: dict) -> set[str]` — every number in the payload rendered at 0, 1 and 2 decimals, plus percentages ×100 at the same precisions, plus dates' day/month/year parts.
  - `explain_holding(session, instrument_id, as_of, llm=None) -> Explanation | None` — payload `{signal, reasons, position figures, last 7 days headlines}`; French, ≤ 120 words; regenerate only if `sha256(payload)` differs from the latest stored `input_hash`; returns `None` and stores nothing if the LLM fails or `numbers_in(text) − allowed_numbers(payload)` is non-empty (log the offending numbers).
  - `weekly_digest(session, as_of, llm=None) -> Explanation | None` — runs when no digest exists in the last 7 days; payload: week value change, top 3 movers, zone changes, relevant headlines; ≤ 250 words; same guard.
  - System prompt (French) states: use only the provided figures, quote them exactly, no advice beyond the signal, no new numbers.

- [ ] **Step 1: Tests (fake LLM):** `test_explanation_saved_when_numbers_match_input`, `test_explanation_rejected_when_llm_invents_a_number`, `test_explanation_not_regenerated_for_same_input`, `test_llm_error_returns_none`, `test_digest_once_per_week`, `test_holdings_endpoint_includes_latest_explanation`.
- [ ] **Step 2: Run** → FAIL. **Step 3: Implement.** **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `git commit -m "Explain signals and write a weekly digest with a number guard"`

### Task 14: Frontend — news and explanations

**Files:**
- Modify: `pages/HoldingPage.tsx` (explanation block labelled "Texte généré par IA", recent relevant news), `pages/PortfolioPage.tsx` (digest card), `pages/NewsPage.tsx` (filter by holding, uses `/api/news`), `components/ArticleList.tsx`
- Test: `app/frontend/e2e/news.spec.ts`, extend `holding.spec.ts`

- [ ] **Step 1: e2e specs:** `holding page shows the AI explanation with its label`, `holding page still shows signal when explanation is absent`, `news page filters by holding`, `portfolio shows the weekly digest`.
- [ ] **Step 2: Run** → FAIL. **Step 3: Implement.** **Step 4: Run** + build → PASS.
- [ ] **Step 5: Commit** `git commit -m "Show explanations, digest and relevant news"`

---

## Phase 6 — Outbound MCP and docs

### Task 15: Read-only MCP server

**Files:**
- Create: `app/backend/src/mcp_server/__init__.py`, `app/backend/src/mcp_server/server.py`
- Modify: `pyproject.toml` (include `mcp_server*` package), `Makefile` (`mcp:` target running `python -m mcp_server.server`), `README.md` (Claude Desktop config snippet)
- Test: `app/backend/tests/test_mcp_server.py`

**Interfaces:**
- Consumes: `accounting.positions`, `performance` endpoint logic, `signals` query, `api/holdings` detail builder (factor it into `services/holdings.py::holding_detail(session, instrument_id) -> dict` if not already).
- Produces: plain functions `list_positions() -> list[dict]`, `get_holding(symbol: str) -> dict`, `get_signals() -> list[dict]`, `get_performance() -> dict`, registered as tools on the high-level server class of the installed `mcp` package (check `mcp.server` for `FastMCP`/`MCPServer`), transport stdio. No write tools.

- [ ] **Step 1: Tests** call the plain functions on a seeded SQLite DB: `test_list_positions`, `test_get_holding_unknown_symbol_raises_value_error`, `test_server_registers_exactly_four_tools` (inspect the server's tool registry).
- [ ] **Step 2: Run** → FAIL. **Step 3: Implement.** **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `git commit -m "Expose the portfolio through a read-only MCP server"`

### Task 16: Documentation and full verification

**Files:**
- Create: `docs/adr/0017-direct-yahoo-data-and-deterministic-signals.md` (supersedes 0003, 0006, 0014; status of those set to "superseded by 0017")
- Modify: `README.md` (remove MCP-client, Alpha Vantage, Marketaux, DB-switching sections; add data sources, signals, manual entry, MCP server), `docs/architecture/overview.md`, `docs/product/backlog.md` (EPIC-001 marked superseded), `deploy/kubernetes/daily-collection-cronjob.yaml` (env vars), `.github/workflows/ci.yml` if it references removed files

- [ ] **Step 1: Verify:** `make test` → all pass; `make lint` → clean; `npm --prefix app/frontend run build` → succeeds; `make frontend-e2e` → all pass; `docker compose config -q` → no error; `grep -rni "marketaux\|alpha.vantage\|mcp_remote\|CONFIG_DATABASE_URL" README.md docs/architecture app compose.yaml .env.example` → no output.
- [ ] **Step 2: Manual run:** `make compose-up`, add an account, add `SOP.PA` and one other `.PA` share, click "Actualiser les données", confirm prices, a signal with reasons, and the CAC 40 comparison appear.
- [ ] **Step 3: Commit** `git commit -m "Document direct Yahoo data, signals and the MCP server"`

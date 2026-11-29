# Portfolio decision support — design

- Date: 2026-11-29
- Status: draft, awaiting owner approval
- Approach chosen: **A — direct data, deterministic signals, AI only for explanations**

## 1. Intent

The owner wants the app to answer one question per holding: **"is now a good
moment to buy more or to sell?"** The owner keeps positions for **months to
years**, so signals use weekly-to-yearly horizons and ignore daily noise.

No tool predicts the right moment. The app's job is to put, next to each holding,
the facts that matter for that decision, combine them into a transparent signal
("worth looking at: buy zone / sell zone / nothing to do"), and say *why*.

The app must feel fast: every page reads from the local database; nothing on a
page load waits for a network call or an LLM.

## 2. Context (what the owner holds)

| Account | Holdings | Notes |
|---|---|---|
| Trade Republic — compte-titres ordinaire (CTO) | Euronext Paris shares, EUR | Realised gains taxed at the 30 % flat tax (PFU) |
| Amundi — employee savings (épargne salariale) | FCPE (fund) invested in Sopra Steria shares (employer, `SOP.PA`, Euronext Paris) | Fund units with their own NAV; lock-up / unlock dates apply; buy/sell windows are constrained |

- Everything is in EUR; FX conversion is **not needed** for this scope.
- **Data budget: free only.**
- Transactions are entered manually (no broker export import).
- No notifications: the owner checks the app.
- Single user, private, not deployed. **No data migration or backward
  compatibility is required**; the schema can be reset.

## 3. Goals, non-goals, anti-goals

**Goals**
1. Complete, correct position accounting: buys, sells, dividends, fees, per account.
2. Per-holding decision panel with a deterministic buy/sell/neutral signal and its reasons.
3. Portfolio-level risk view, notably **total Sopra Steria exposure across both accounts**
   (salary and savings tied to the same company).
4. Fast manual entry of transactions, including past ones.
5. Every page answers from the database in well under a second.
6. AI writes plain-French explanations and news digests on top of computed numbers.
7. Expose a read-only MCP server so Claude Desktop can query the portfolio.

**Non-goals**
- Intraday trading, real-time quotes, order placement, broker API connections.
- Multi-user, authentication, public deployment.
- Non-EUR markets and FX (revisit if a non-EUR holding appears).
- Tax filing; the app shows estimated after-tax figures only.
- Notifications (email, Telegram, push).
- Importing broker exports (Trade Republic, Amundi).

**Anti-goals (failure even if it "works")**
- An LLM produces or alters any number, price, or signal.
- A signal shown without its reasons, or presented as certainty.
- A page that stalls because Yahoo or the LLM is slow/down.
- Silent wrong totals after a partial price update.

## 4. Approaches considered

| | Approach | Trade-off | Verdict |
|---|---|---|---|
| **A** | Direct free data (Yahoo Finance via `yfinance`) stored locally; signals in plain Python; LLM only explains; app exposes its own MCP server | Removes ~1,300 lines of MCP client code and its Settings UI; fastest and reproducible | **Chosen** |
| B | Keep MCP as data layer, call tools directly without LLM | Extra hop, depends on third-party free MCP servers, slower and more fragile | Rejected |
| C | Ask the LLM "buy, sell or hold?" | Unreproducible, unverifiable, contradicts "AI only where relevant" | Rejected |

## 5. Design

### 5.1 Data sources (all free)

| Need | Source | Cadence |
|---|---|---|
| Daily OHLC + adjusted close | Yahoo Finance via `yfinance` (`SYMBOL.PA`) | Daily after Paris close (~18:30 Europe/Paris), plus on-demand when a holding is added |
| Dividends history, ex-dividend & earnings dates | `yfinance` (`dividends`, `calendar`) | Daily |
| Valuation snapshot (P/E, dividend yield, 52-week high/low) | `yfinance` `info` | Daily; stored as a dated snapshot so history builds up over time |
| Benchmark | CAC 40 (`^FCHI`) via `yfinance` | Daily |
| News | Yahoo ticker news + Google News RSS (French query on company name) | Daily |
| Symbol search | `yfinance` search, filtered to Euronext Paris | On demand |
| Sopra Steria FCPE NAV | Entered manually by the owner from Amundi statements; between entries, estimated from `SOP.PA` daily moves | Owner, whenever a statement arrives |

All provider access sits behind one `MarketDataProvider` interface
(`services/market_data.py` keeps this role) with a single `YahooProvider`
implementation, so a paid provider can be added later without touching callers.
Provider failures are recorded per run and never block pages; the UI shows
data freshness (already exists in `freshness.ts`).

### 5.2 Data model (fresh schema, single initial Alembic revision)

Removed: `AnalysisRun`, `StockResume`, `StockNews`, `Stock.advice`,
`Stock.volume`, MCP registry/settings, legacy compatibility paths, both
existing Alembic revisions.

New/kept tables (essentials only):

- `instrument` — ticker, name, ISIN, exchange, currency, sector, industry, kind
  (`share`, `fund`), and for a fund an optional `tracks_instrument` (the FCPE
  tracks `SOP.PA`).
- `fund_nav` — instrument, date, NAV per unit, source (`manual`).
- `account` — name, kind (`cto`, `employee_savings`), broker.
- `transaction` — account, instrument (nullable for cash), kind
  (`buy`, `sell`, `dividend`, `fee`, `deposit`, `withdrawal`), date, quantity,
  unit price, fees, amount, source (`manual`),
  `unlock_date` (employee savings only).
- `price_daily` — instrument, date, OHLC, adjusted close, volume.
- `fundamental_snapshot` — instrument, date, P/E, dividend yield, 52w high/low, market cap.
- `corporate_event` — instrument, kind (`earnings`, `ex_dividend`, `dividend_payment`), date, amount.
- `holding_rule` — instrument, optional target weight, buy-below price,
  sell-above price, stop price, note.
- `signal` — instrument, date, status (`buy_zone`, `sell_zone`, `neutral`),
  score, reasons (JSON list of `{rule, value, threshold, effect}`).
- `explanation` — instrument or portfolio, date, text, model, input hash.
- `news_article` / `news_article_instrument` — kept from today, simplified.
- `job_run` — job name, started/finished, status, error summary.
- `app_setting` — LLM provider/model/keys (kept, encrypted as today).

Positions, cost basis, realised/unrealised P&L and performance are **computed**
from `transaction` + `price_daily`, not stored. Cost basis uses the French
weighted-average cost method (PMP, prix moyen pondéré).

### 5.3 Accounting & performance

- **FCPE valuation:** units × latest manual NAV; between NAV entries, the value
  is estimated as last NAV × (`SOP.PA` close today / `SOP.PA` close on the NAV
  date) and labelled "estimate" with the date of the last real NAV.
- Per position and per account: quantity, PMP, invested, market value,
  unrealised P&L, realised P&L, dividends received, fees paid.
- **Estimated after-tax gain if sold today** (CTO: PFU on the gain — 31.4 % since 2026, a setting;
  employee savings: shown separately, social charges only, with a note).
- Portfolio return: money-weighted annualised return (XIRR) and
  time-weighted return; comparison against CAC 40 over the same periods.
- Value-over-time chart per account and total (existing `LineChart`).

### 5.4 Signals (deterministic, months-to-years horizon)

Each rule yields a signed contribution and a human-readable reason. Default
thresholds are constants in one module and overridable per holding through
`holding_rule`.

| Rule | Leans buy when | Leans sell when |
|---|---|---|
| Trend | Price above 200-day MA and 50-day MA rising | Price below 200-day MA and 50-day MA falling |
| Drawdown | ≥ 20 % below 52-week high while long-term trend not broken | — |
| Extension | — | ≥ 30 % above 200-day MA |
| Valuation vs own history | P/E or yield in the cheap third of its stored range | In the expensive third |
| Owner's levels | Price ≤ buy-below | Price ≥ sell-above, or ≤ stop |
| Concentration | — | Position (or combined Sopra Steria exposure) above target weight / default 15 % |
| Events | — (informational) | — (informational: earnings or ex-dividend within 14 days → "wait / be aware") |

Output per holding: status, score, ordered reasons, and the
"if sold today" after-tax figure. The FCPE's signal is computed on `SOP.PA` prices (the fund tracks it);
concentration counts FCPE value + any directly held Sopra Steria shares together.
Employee-savings lots that are still locked
are excluded from sell suggestions and shown with their unlock date.

Valuation rules are disabled with a visible "not enough history" reason until
at least 12 months of snapshots exist (Yahoo's free fundamentals are patchy).

### 5.5 Where AI is used (and only there)

1. **Per-holding explanation** (French, ≤ 120 words): input is the computed
   signal, reasons, position figures and the last 7 days of news headlines;
   output is prose only. Regenerated when the signal's input hash changes.
2. **Weekly portfolio digest**: what moved, why (news), which holdings changed zone.
3. **News relevance filter**: classify RSS articles as relevant to the holding or not
   (cheap model), so Google News noise does not reach the page.

LLM provider stays configurable (OpenAI or Ollama, as today). Prompts state
that numbers must be quoted from the input; the stored text is shown with
"generated" labelling. If the LLM is unavailable, pages show signals and
reasons without the explanation.

### 5.6 Manual entry

- One form for any transaction kind, with symbol search, date defaulting to
  today, amount-or-quantity input (existing invested-amount behaviour kept),
  and "add another" to enter past history quickly.
- FCPE entries take units, NAV and an unlock date; a separate small form
  records a new NAV from an Amundi statement.
- Edit and delete on every transaction; totals recompute immediately.

### 5.7 Jobs and speed

- One scheduled job (`jobs/daily_collection.py`, reworked): prices → events &
  fundamentals → news → signals → explanations. Each stage records a `job_run`;
  a failed stage does not stop independent later stages (signals still run on
  the prices that did arrive).
- Pages only read the database. The "refresh now" button triggers the job in the
  background (existing async task pattern from ADR 0016).
- Price history is fetched once in full (from first transaction − 1 year, for the
  200-day MA), then incrementally.

### 5.8 Outbound MCP server

A small read-only MCP server (stdio, run locally) exposing: `list_positions`,
`get_holding(symbol)`, `get_signals`, `get_performance`. No write tools. Lets the
owner ask Claude Desktop questions like "which holdings are in a buy zone and why".

### 5.9 Frontend

- **Home:** portfolio totals, account split, combined Sopra Steria exposure,
  list of holdings sorted by signal (buy zone / sell zone first), each with its
  top reason.
- **Holding page:** price chart with 50/200-day MAs and owner levels, signal
  card with all reasons, position & after-tax figures, upcoming events,
  AI explanation, recent news.
- **Transactions page:** list/filter, manual add/edit/delete, record FCPE NAV.
- **Settings:** LLM provider, signal default thresholds. MCP screens removed.

## 6. Constraints

- Free data only; `yfinance` is unofficial and may break — failures must be
  visible, and stored data keeps the app usable.
- Single user, trusted network, no authentication (unchanged).
- Keep current stack: FastAPI, SQLAlchemy/Alembic, PostgreSQL via Compose,
  React/Vite, existing tests style (pytest, Playwright).

## 7. Phasing

1. **Clean slate:** remove MCP client/data path, legacy models and code, reset Alembic to one revision, new schema.
2. **Data:** `YahooProvider`, daily job, events, fundamentals snapshots, benchmark.
3. **Accounting:** transactions, accounts, PMP, realised/unrealised, after-tax, XIRR/TWR, manual entry UI.
4. **Signals:** rules engine, `holding_rule`, home and holding pages.
5. **AI:** explanations, weekly digest, news relevance filter.
6. **Outbound MCP server.**

Each phase ends with a working app and passing tests.

## 8. Calls made by the designer (owner to check)

- Yahoo Finance via `yfinance` as the single free source; Google News RSS for French news.
- PMP (weighted-average) cost basis, matching French tax practice.
- 30 % PFU for CTO after-tax estimate; employee savings shown separately.
- Default thresholds: 200/50-day MAs, 20 % drawdown, 30 % extension, 15 % concentration, 14-day event window.
- Stay with PostgreSQL + Compose; SQLite only in tests.
- Keep OpenAI/Ollama choice and encrypted LLM settings; drop the DB-switching settings.
- Outbound MCP over stdio only (local Claude Desktop), read-only.
- FCPE value between NAV entries estimated from `SOP.PA` moves, clearly labelled as an estimate.

## 9. Owner's answers

- Amundi holding is an **FCPE fund** → manual NAV + `SOP.PA`-based estimate (estimate method is the designer's call).
- **No notifications.**
- **No import**; manual entry only.

## 10. Left to the builder

Module layout, exact rule scoring weights, chart styling, prompt wording,
test fixtures.

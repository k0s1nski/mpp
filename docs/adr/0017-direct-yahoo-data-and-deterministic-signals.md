# ADR 0017: Direct Yahoo data, deterministic signals, AI only to explain

- **Status:** Accepted
- **Date:** 2026-11-29
- **Supersedes:** ADR 0003 (news provider), ADR 0006 (daily summaries), ADR 0012 (separate bootstrap settings database), ADR 0014 (remote MCP data path), ADR 0016 (run-agent task API)

## Context

The owner holds Euronext Paris shares in a Trade Republic compte-titres (CTO)
and a Sopra Steria FCPE at Amundi, keeps positions for months to years, uses
free data only, and wants the app to answer "is now a good moment to buy more
or to sell?" for each holding. The previous design fetched every price and
article through remote MCP tools chosen and formatted by an LLM: two LLM round
trips per call, non-reproducible results, no FX and buy-only lots. The
application has never been deployed, so no data needs migrating.

## Decision

- **Data:** call Yahoo Finance through `yfinance` (prices, dividends, earnings
  and ex-dividend dates, valuation snapshot, CAC 40 `^FCHI`, symbol search,
  news) plus Google News RSS for French news. One staged daily job stores
  everything; pages only read the database. All money is EUR; no FX code.
- **Accounting:** one `transaction` table (buy, sell, dividend, fee, deposit,
  withdrawal) per `account` (`cto`, `employee_savings`). Positions are computed
  with the French weighted-average cost (PMP), acquisition fees included.
  After-tax estimate: 31.4 % PFU (CTO) and 18.6 % social charges (PEE) since 1 January 2026 (LFSS 2026), editable as settings.
- **FCPE:** the owner enters the unit value (NAV) from Amundi statements; between
  entries the value is estimated from `SOP.PA` and labelled as an estimate.
- **Signals:** fixed rules over a months-to-years horizon (trend vs SMA 200 /
  SMA 50, drawdown, extension, valuation vs own history, owner's levels,
  concentration including the combined Sopra Steria exposure, upcoming events).
  Each rule returns a reason with a signed effect; score ≥ 2 is a buy zone,
  ≤ −2 a sell zone. Locked FCPE units are never shown in a sell zone.
- **AI:** OpenAI, Mistral or Ollama (ADR 0013) only writes French explanations, a weekly
  digest and a news relevance filter. Any number in generated text that is not
  in its input causes the text to be discarded.
- **MCP:** the app no longer consumes MCP servers. It exposes a read-only stdio
  MCP server (`make mcp`) with four tools for Claude Desktop.
- **Schema:** one initial Alembic revision; settings live in the application
  database (secrets still Fernet-encrypted).

## Alternatives considered

- Keep MCP for data but call tools without the LLM: extra hop and dependence on
  third-party free MCP servers. Rejected.
- Ask the LLM for a buy/sell verdict: unreproducible and unverifiable. Rejected.
- A paid data provider (e.g. EODHD): out of the free-only budget; the
  `MarketDataProvider` protocol keeps that door open.

## Consequences

- About 9,000 lines of MCP client, settings and legacy code were removed.
- Pages answer from the database in milliseconds; a 2-year, 12-holding
  performance series computes in about 30 ms.
- `yfinance` is unofficial: failures are recorded per stage and symbol in
  `job_run` and shown on the Transactions page; stored data keeps the app usable.
- Valuation rules stay neutral until a year of daily snapshots has accumulated.
- No notifications and no broker import (owner's choice).

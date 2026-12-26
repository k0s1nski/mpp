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
| [0003](0003-marketaux-news-provider-migration.md) | Use Marketaux for financial news | Superseded by ADR 0017: news comes from Yahoo Finance and Google News RSS. |
| [0004](0004-stock-industry-selection.md) | Store selected MarketAux industries per stock | Historical: the MarketAux industry catalog and per-stock industries were removed with the schema reset (ADR 0017); sector and industry now come from Yahoo. |
| [0005](0005-daily-collection-kubernetes-postgresql.md) | Run daily collection as a Kubernetes-scheduled job using PostgreSQL in production | The collector and CronJob manifest exist. The manifest is not a turnkey deployment: its image is a placeholder, and the database, Kubernetes Secret, and related service setup are external prerequisites. |
| [0006](0006-daily-french-stock-summaries.md) | Generate and persist daily French summaries | Superseded by ADR 0017: replaced by per-holding signal explanations and a weekly digest, both shown in the dashboard. |
| [0007](0007-portfolio-mvp-and-react-dashboard.md) | Add purchase lots, portfolio APIs, and a React/Vite dashboard | The React/Vite dashboard stays. Purchase lots were replaced by accounts and transactions (ADR 0017); FX is no longer needed because every holding is in EUR. |
| [0008](0008-package-ownership-and-local-compose-boundary.md) | Establish package ownership and a local Compose boundary | Python project assets belong to `app/backend/`, React/Vite assets to `app/frontend/`, and root Compose provides a local PostgreSQL/API/frontend stack with the collector opt-in. Only backend port 8000 and frontend port 8080 are published, bound to localhost; PostgreSQL has no host port and requires a configured password. Compose does not migrate SQLite data and is local-development only, not production-ready. |
| [0009](0009-trading-back-distribution-package.md) | Give the backend a conventional `trading_back` distribution package | Superseded by ADR 0010; retained as historical context. |
| [0010](0010-backend-source-root-and-api-only-root.md) | Place backend modules directly in `src/` and remove the inline dashboard fallback | Current Python runtime and imports use modules/packages directly under `app/backend/src`; the backend root returns API metadata and the React frontend stays served by Nginx. HTTP/WebSocket routes and database paths remain unchanged. |
| [0011](0011-manual-collection-api-tasks.md) | Expose manual collection through an asynchronous task API | The task pattern stays (`POST /api/collection/run`, poll by ID); the job now runs the stages of ADR 0017 and records each in `job_run`. |
| [0012](0012-database-backed-application-settings.md) | Persist application settings with a separate bootstrap database and encrypted credentials | Superseded by ADR 0017 for the bootstrap database: settings live in the application database; Fernet-encrypted secrets and the trusted-network boundary remain. |
| [0013](0013-openai-and-ollama-providers.md) | Support OpenAI, Ollama, and Mistral LLM providers | Azure OpenAI configuration and runtime support are removed; Mistral uses the hosted API and its encrypted API-key setting. |
| [0014](0014-remote-mcp-market-data-and-news.md) | Use restricted remote MCP servers for market data and news | Superseded by ADR 0017: the MCP client path was removed; the app now exposes its own read-only MCP server. |
| [0015](0015-alembic-migrations-at-startup.md) | Apply Alembic migrations at API startup | Still applies; history was reset to one initial revision (`20261129_0001`) and the legacy-database branch removed (ADR 0017). |
| [0016](0016-async-run-agent-task-api.md) | Run the manual stock update workflow as an asynchronous task | Superseded by ADR 0017: `/api/run-agent` and the WebSocket API were removed. |
| [0017](0017-direct-yahoo-data-and-deterministic-signals.md) | Direct Yahoo data, deterministic signals, AI only to explain | Current design: Yahoo/RSS daily collection, accounts and transactions with PMP, FCPE estimate, rule-based signals with reasons, LLM explanations behind a number guard, read-only MCP server. |
| [0018](0018-helm-chart-kubernetes-deployment.md) | Deploy the full stack with a self-contained Helm chart | `deploy/helm` deploys PostgreSQL, API, dashboard, collector CronJob, optional Ollama and ingress with optional cert-manager TLS; generated secrets are kept across upgrades and uninstall; images are published to GHCR. |
| [0019](0019-terminal-dashboard-and-prioritized-next-step.md) | Use a terminal-style portfolio dashboard with a data-driven next step | Responsive sidebar navigation and prioritized portfolio follow-up reuse existing API routes and forms; no persistence or backend contract changes. |
| [0020](0020-bank-aggregation-and-statement-imports.md) | Aggregate bank accounts with Enable Banking and broker statement imports | Accepted. BNP Paribas and Revolut through Enable Banking (PSD2); Trade Republic through its CSV export and Amundi through its operations and positions exports. Implemented (Phases 2 and 3). Revisits ADR 0017's "no broker import". |
| [0021](0021-authentication-and-external-exposure.md) | Authenticate every request and expose the app through an edge proxy | Accepted and implemented. Login with TOTP, web sessions and device tokens; TLS at the owner's edge nginx (Let's Encrypt), HTTP inside; encrypted `age` backups (`docs/operations/backup.md`). Replaces the no-login boundary of ADRs 0008, 0012 and 0017 once accepted. |
| [0022](0022-android-client-and-versioned-api.md) | Serve an Android client through a versioned API, PWA first | Accepted. `/api/v1` with an OpenAPI contract checked in CI; installable PWA that never caches API data; native Kotlin app later if needed. |
| [0023](0023-ocean-design-and-administration-settings.md) | Océan visual design and an administration settings screen | Accepted. Bento look in light and dark themes; admin screen for AI, Enable Banking and runtime settings, with write-only encrypted secrets. Implemented: Océan look and write-only AI keys; the Enable Banking and other sections arrive with their phases. |
| [0024](0024-import-and-job-run-history.md) | Keep a history of imports and job runs | Accepted and implemented. Import journal with per-row issues and revert, file hash only (no raw files), `job_execution` and `bank_sync_run` per run, 24-month retention. |
| [0025](0025-automatic-runs-and-daily-ease.md) | Run everything on its own and remove daily chores | Accepted and implemented. Scheduler in the API with catch-up, refresh after each change, to-do list, Web Push, import auto-detection with remembered accounts, spending categories, daily backup without cron. |
| [0026](0026-security-and-quality-gates-in-ci.md) | Security and quality gates in CI/CD | Proposed and implemented. Trivy (repository and images), Gitleaks, CodeQL, Bandit, pip-audit, npm audit, zizmor, dependency review, SonarQube Cloud, Scorecard; actions and images pinned; images signed with SBOM and provenance. |
| [0027](0027-income-fees-allocation-monthly-report.md) | Dividends, fees, target allocation and the monthly report | Accepted and implemented. `GET /api/income`, `/api/fees`, `/api/portfolio/allocation`, `/api/reports/monthly`; group targets and fund ongoing charges (revision `20261220_0011`); tabs Revenus et frais and Bilan; monthly push. |
| [0028](0028-conversational-assistant.md) | Conversational assistant | Accepted; phases 1 and 2 implemented. Read tools over the existing services under the caller's scope, direct tool calling, number guard, bank labels never sent, one model per usage, conversations encrypted and kept 30 days by default (revision `20261220_0012`), page Assistant; actions proposed as cards and run only once confirmed (revision `20261220_0013`). |
| [0029](0029-account-history-and-screen-redesign.md) | Account history and screen redesign | Accepted (owner chose the four lots, 2026-12-26); all implemented. Evolution of each account and of the net worth from stored balances, movements and prices, typed balances recorded at each change (revision `20261226_0014`), one « Ajouter un compte » button; then home and menu, budget, finishing touches. |
| [0030](0030-budget-over-time-and-exports.md) | Budget over time, limits, yearly report and exports | Accepted (lot 3 of ADR 0029, 2026-12-26). Search over encrypted labels, comparison with the month before, twelve-month trend, limits per user and category (revision `20261226_0015`), recurring payments found on read, yearly report, CSV exports. |
| [0031](0031-android-app-device-pairing-and-intrusion-bans.md) | Native Android app, phones accepted from the internal address, intrusion bans | Accepted (2026-12-26). Implemented: mutual-TLS gateway in the cluster, pairing by QR code accepted only on the internal address, short tokens tied to the phone's certificate, bans and alerts (revision `20261226_0016`, `docs/operations/android.md`). Replaces the mobile tokens of ADR 0021 and phase 2 of ADR 0022. The app is in `app/android/` (Kotlin, read-only at first), tested on virtual phones and published by `.github/workflows/android.yml`. |
| [0032](0032-https-on-the-internal-network.md) | HTTPS on the internal network, with an authority of our own | Accepted (2026-12-26). Implemented: `deploy/authority` (cert-manager, limited to one domain), HTTPS on the gateway, authority to download (`docs/operations/internal-https.md`). |

## Status and follow-ups

ADR 0017 is the current market-data and domain design; ADR 0019 records the
current dashboard layout and next-step policy. ADR 0020 is accepted and implemented, and ADR 0022 is accepted and implemented (phase 1);
both describe the target architecture in `docs/architecture/target.md`. ADR 0021
(accepted, implemented) adds login with TOTP, roles and column encryption; it
replaces the no-login boundary of ADRs 0008, 0012 and 0017. ADR 0023 (accepted)
fixes the Océan look and the administration settings screen. ADRs 0003, 0006, 0009, 0012
(bootstrap database), 0014 and 0016 are superseded; 0002, 0004 and 0007 are
partly historical as described above. Open boundaries:

- **Free data (ADR 0017):** `yfinance` is unofficial; watch the `job_run`
  failures shown on the Transactions page, and keep the `MarketDataProvider`
  protocol as the seam for a paid provider.
- **Valuation history:** valuation rules stay neutral until a year of daily
  fundamentals snapshots exists.
- **Collector deployment (ADR 0005):** supply and validate the real image
  reference, database and Secret before any rollout.
- **Local Compose boundary (ADR 0008):** local development only, not production
  or a substitute for backups.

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

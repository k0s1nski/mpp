# Architecture overview

Current design: [ADR 0017](../adr/0017-direct-yahoo-data-and-deterministic-signals.md).
Design spec: `docs/superpowers/specs/2026-11-29-portfolio-decision-support-design.md`.
Target design (bank aggregation, authentication, Android, Océan look, history): [target.md](target.md), ADRs 0020 to 0024. Authentication and column encryption (ADR 0021) are implemented; the rest is in progress. This page describes what is implemented.

## Runtime pieces

| Piece | Entry point | Role |
|---|---|---|
| API | `app/backend/src/main.py` (`main:app`, `make run`) | FastAPI; applies Alembic migrations at startup (ADR 0015); every route reads or writes the database only, never Yahoo or the LLM, except symbol search and the background fetch after a new instrument. |
| Collector | `python -m jobs.daily_collection` (Compose profile `collector`, Kubernetes CronJob, Helm chart) | Staged daily job; verifies the schema, never migrates. |
| Backup | `deploy/backup/backup.sh` in the backup image (Compose profile `backup`, `make compose-backup`; Helm CronJob when `backup.enabled`) | Nightly `pg_dump -Fc` piped into `age` for the configured public keys, 30-day retention; `restore-check.sh` restores into a scratch database and compares row counts, `restore.sh` replaces the database (`CONFIRM_RESTORE=yes`). See `docs/operations/backup.md`. |
| MCP server | `python -m mcp_server.server` (`make mcp`) | Read-only stdio server for Claude Desktop; verifies the schema, never migrates. |
| Dashboard | `app/frontend/src/App.tsx` (React/Vite, served by Nginx) | Hash routes `#/`, `#/holding/{instrument_id}`, `#/transactions`, `#/news`, `#/settings`; French UI in the Océan look (ADR 0023: `src/theme/ocean.css`, Bricolage Grotesque self-hosted), light and dark; the theme follows the system unless the user picks one in Réglages › Apparence (`PATCH /api/auth/me`, cached in `localStorage`). With no account at all it shows Premier lancement (`GET/POST /api/auth/setup`: owner username, display name, password, then the QR code and recovery codes; closed once any account exists, trusted origin only). Without a session it shows Connexion (password, then TOTP or a recovery code; first TOTP enrolment after an invitation or a reset), `#/invitation/{token}` sets the password and shows the QR code (rendered locally) and the recovery codes once. Accueil starts with the net worth and one card per grouping that holds accounts. Importer ends with Historique (filters, outcome counts, issues, « Annuler l'import » with the blocking reason). Réglages adds Journal des exécutions (admins: runs, stages, bank syncs), Regroupements (admins: rename, nature, in net worth, move accounts, add manual pockets), Utilisateurs (admins) and Sécurité (sessions, devices, Révoquer); sensitive actions ask for a fresh code when the server requires it. Viewers see no edit controls. The production build is installable as a Progressive Web App (ADR 0022): `public/manifest.webmanifest` (French, standalone, Océan icons under `public/icons/`, one maskable) and a service worker built from `src/sw.ts` to `/sw.js`, registered by `src/pwa.ts` in production only; it caches the app shell (pages, scripts, styles, fonts, icons of this origin; navigations network-first, hashed assets cache-first) and lets every `/api` request go straight to the network, so no financial data is stored on the device. Nginx sends CSP `default-src 'self'`, `frame-ancestors 'none'`, `Referrer-Policy: no-referrer`, `nosniff`. The portfolio prioritizes missing fund NAV entry, missing-price collection, then a rule signal to inspect; all actions reuse existing APIs and flows. |

## HTTP API

Every route below is also served under `/api/v1/` (ADR 0022): `api_version.ApiVersionMiddleware` rewrites `/api/v1/...` to `/api/...` before routing, so both prefixes reach the same handler, authentication and origin checks. The versioned contract is `docs/api/openapi-v1.json` (`make openapi` regenerates it, `make openapi-check` fails in CI when the routes or schemas changed without regenerating it); the public bank callback is left out because only the bank calls it.

| Route | Purpose |
|---|---|
| `GET /api/health` | Liveness; public. |
| `POST /api/auth/login`, `POST /api/auth/logout`, `GET /api/auth/me` | Web login (password then TOTP or a recovery code) sets the `mpp_session` cookie: HttpOnly, SameSite=Strict, Secure behind HTTPS; idle 30 min, absolute 12 h. |
| `POST /api/auth/token`, `POST /api/auth/refresh` | Mobile login: opaque 15-minute access token and a single-use refresh token (reuse revokes the family). |
| `GET /api/auth/sessions`, `DELETE /api/auth/devices/{id}` | The caller's live sessions and devices; revoking a device ends its tokens. |
| `POST /api/auth/invitations/{token}`, `POST /api/auth/totp/start`, `POST /api/auth/totp/confirm` | Invitation (set password), then TOTP enrolment; confirming returns 10 recovery codes once. Public. |
| `GET/POST /api/users`, `PATCH /api/users/{id}`, `POST /api/users/{id}/reset-totp` | Admins only: invite (returns the one-time token), change role, disable, reset TOTP. |
| `GET/POST /api/groups`, `PATCH/DELETE /api/groups/{id}` | Owner-defined groupings (`role` cash/savings/investment/retirement/other, `in_net_worth`); everyone reads, admins change; delete refused (409) while an account uses it. Five seeded groups (`seed_key` keeps the default mapping by account kind across renames). |
| `GET/PUT /api/accounts/{id}/access` | Owner or admin: who else may read or write the account. |
| `GET/POST /api/accounts`, `PATCH /api/accounts/{id}` | Accounts (`cto`, `pea`, `employee_savings` with `plan` `pee`/`peg`/`pereco`, `current`, `savings`); only the masked IBAN is returned. `PATCH` changes `name`, `asset_group_id`, `manual_balance`; a `pocket` needs `parent_account_id` (not another pocket) and lands in its parent's group unless told otherwise. |
| `GET /api/instruments`, `GET /api/instruments/search?query=`, `POST /api/instruments` | Instruments; search is Euronext Paris only (Yahoo); creating one schedules its collection. A fund needs `tracks_symbol`. |
| `GET/POST /api/instruments/{id}/nav` | Manual FCPE unit values. |
| `GET/POST /api/transactions`, `PATCH/DELETE /api/transactions/{id}` | Manual transactions; a change that would make a running quantity negative is rejected (422). |
| `POST /api/imports/preview`, `POST /api/imports/{id}/confirm`, `DELETE /api/imports/{id}` | Statement imports (ADR 0020, 0024), `source` `trade_republic_csv`, `amundi_operations` or `amundi_positions` (with `as_of`). Preview reads the file in memory (10 MB max), writes only the `import_batch` journal (encrypted name, size, SHA-256) and its `import_issue` codes, and returns new/duplicate counts, rows (no labels, counterparties or IBANs), the suggested account per line type and Amundi opening positions. Confirm re-sends the same file (hash checked, 409 `file_changed`) with `mapping` (line type → writable account) and `opening_costs`; Amundi imports also store the fund NAVs the file gives (each operation's unit price on its date, the snapshot NAV on `as_of`; `fund_nav.source = import`, a NAV already known for that day wins, rows already imported count too), so the funds can be valued; revision `20261219_0009` fills them for earlier imports. It is all-or-nothing: a running quantity going negative rolls back and marks the batch `failed` (422 `negative_holdings`). Re-importing creates nothing (unique `account_id, source, external_id`). Delete discards a preview and keeps the journal line. |
| `GET /api/imports?source=&status=`, `GET /api/imports/{id}`, `POST /api/imports/{id}/revert` | Import journal (ADR 0024, `api/history.py`, `services/import_history.py`): imports with outcome counts; an admin sees all, others only imports whose accounts they can all read (and their own previews). Detail lists issues as row number and code only. Revert (write access to every account of the import, TOTP in the last 5 minutes, trusted origin) removes the transactions, cash movements and Amundi snapshots of that batch only; when a later row would make a running quantity negative it is refused with 409 `revert_blocked` and the blocking rows (id, date, kind, origin batch); an Amundi import that re-sized opening positions set by an earlier import is refused with 409 `opening_replaced`, since those earlier openings were replaced and would be lost. |
| `GET /api/runs`, `GET /api/runs/{id}` | Admins: run history, each run's stages (status, counts, error code) and bank syncs (institution, counts, HTTP status, error code, consent days left), never a response body or session id. |
| `GET /api/banking/institutions`, `POST /api/banking/connect`, `GET /api/banking/callback`, `GET /api/banking/connections`, `DELETE /api/banking/connections/{id}` | Enable Banking (ADR 0020). `institutions?country=` lists Enable Banking's banks for personal accounts in that country (cached 12 h), or the known banks with an `error_code` when it cannot be reached. `connect` takes `{aspsp_name, country}` (the institution is created on first use) or `{institution_id}` for a renewal; members and admins, TOTP in the last 5 minutes. It creates a pending connection with a one-time `state` (stored hashed, 30 minutes) and returns the bank's consent URL; the redirect goes to `PUBLIC_BASE_URL/api/banking/callback`. The callback is public, because the session cookie (SameSite=Strict) does not come back from the bank's site: the state authenticates it, once. It opens the session, links each bank account (same IBAN blind index → existing account; a manual pocket of a linked parent with the same name → that pocket, so it is never counted twice; else a new `current` or `savings` account) and redirects to `#/accounts?banque=liee|refusee|erreur`. Connections list status, days left and linked accounts (masked IBAN only); delete closes the bank session and keeps the accounts and their history. |
| `GET /api/accounts/balances?as_of=` | Each readable account's amount (securities value plus cash, the latest bank-reported balance, or the manual one; pockets the owner keeps by hand already taken off their parent) with `source` and `reported_on`. |
| `GET /api/cash-movements?account_id=&date_from=&date_to=&limit=` | Bank and card movements of the caller's readable accounts, newest first, labels and counterparties decrypted for the reader. |
| `GET /api/portfolio?as_of=` | Positions, per-account summaries, exposure (fund grouped with its share), totals with `incomplete`, `groups` (amount per grouping, `services/groups.totals_by_group`: securities value plus cash, or the manual balance; a pocket is taken off its parent) and `net_worth`. |
| `GET /api/portfolio/performance?account_id=&as_of=` | Value series, XIRR, TWR, CAC 40 return. |
| `GET /api/portfolio/digest` | Latest weekly AI digest or `null`. |
| `GET /api/signals?date=` | Live signals for held instruments, buy and sell zones first. |
| `GET /api/holdings/{instrument_id}`, `PUT /api/holdings/{instrument_id}/rule` | Holding detail (positions, signal, explanation, levels, events, prices with SMA 50/200, fundamentals); saving levels returns the recomputed detail. |
| `GET /api/news?instrument_id=&days=` | Relevant articles; a fund reads its tracked share's news. |
| `POST /api/collection/run`, `GET /api/collection/run/{task_id}`, `GET /api/collection/runs` | Start the job in the background, poll it, list recent stage runs. |
| `POST /api/collection/explanations` | Force the AI texts now (signals then explanations, no new prices), even when their inputs have not changed: one holding with `instrument_id`, else every holding and the weekly digest. Polled like a run; a text that fails the checks keeps the previous one. |
| `GET/PUT /api/settings`, `PUT /api/settings/{key}`, `POST /api/settings/test` | Admin only. Signal thresholds, tax rates and OpenAI, Mistral or Ollama LLM provider. API keys are write-only (ADR 0023): `GET` gives `{set, set_at, hint, source}` (hint = last 4 characters of keys of 16 or more), `PUT /api/settings/{key}` (TOTP in the last 5 minutes) saves or clears one key, returns 204 and writes a `setting_secret_changed` auth event with the key name only; the bulk `PUT` refuses secrets. The Banques group holds `PUBLIC_BASE_URL`, `ENABLE_BANKING_APP_ID` and the write-only `ENABLE_BANKING_PRIVATE_KEY` (a PEM pasted on one line is rebuilt and must be an RSA private key; its hint is the SHA-256 fingerprint of the public key). A key from the server (`OPENAI_API_KEY_FILE`, `MISTRAL_API_KEY_FILE`, `ENABLE_BANKING_PRIVATE_KEY_FILE` or the variable) wins and is locked (`source: "file"`, 409). Each non-secret setting carries its `default`, `minimum`/`maximum`, `unit` (`percent`: a fraction edited as a percentage; `days`) and `shown_when` (shown only while another setting has a value); the data key is a read-only `status` entry. |

Every route except health and the public auth routes needs a signed-in user
(ADR 0021; `tests/test_routes_protected.py` walks `app.routes`). Viewers are
read-only. Members see only the accounts they own or that were shared with them:
accounts, transactions, portfolio, performance, signals, holdings and news are
filtered through `auth.dependency.account_scope`; the weekly digest and settings
are admin only. User management and sharing need a TOTP check in the last 5
minutes (or a fresh `X-TOTP-Code`). Cookie requests that change data also need an
`Origin` listed in `TRUSTED_SETTINGS_ORIGINS`; bearer requests do not.
`TRUSTED_PROXIES` names the proxies whose `X-Forwarded-*` headers are believed.
The first admin is created on the host with `make setup-admin`. Outside access goes through the edge nginx sample in `deploy/edge-nginx/` (TLS, HSTS, 5 requests a minute on login routes, API description hidden); the frontend nginx keeps the scheme it reports in `X-Forwarded-Proto`.

## Daily job stages

`jobs/daily_collection.py` runs `banks → prices → benchmark → news → signals → explanations → purge`.
One `job_execution` row groups the run (`trigger` schedule, manual or api; `status` success,
partial or failed; `summary` holds stage statuses only). Each stage writes a `job_run` row
linked to it, with `items_failed` and `error_code`; a failing stage or symbol never stops the
next. A run for one instrument skips `banks` and `purge`.

| Stage | Module | What it does |
|---|---|---|
| banks | `services/banking/sync.py` | Each active Enable Banking connection: reported balance into `balance_snapshot`, booked movements into `cash_movement` (first run 89 days back, then 7 days before the last booked one; deduplicated on the bank's `entry_reference`, else a hash of the row and its rank). One `bank_sync_run` per connection with counts, `consent_days_left` and codes, never a response body. An expired consent marks the connection `expired`, a rate limit is `rate_limited`; the other connections still run. A consent ending within 14 days is a `consent_expiring` warning. Skipped (`not_configured`) without an application id and private key. |
| prices | `jobs/daily_collection.py` | Incremental `PriceDaily` per share (first fetch starts 365 days before the first transaction), daily `FundamentalSnapshot`, `CorporateEvent` upserts. Funds are skipped; their tracked share is collected. |
| benchmark | same | CAC 40 (`^FCHI`) closes. |
| news | `services/news.py` | Yahoo + Google News RSS, last 7 days, de-duplicated by URL, LLM relevance filter with a company-name fallback. |
| signals | `services/signals.py` | Persists one `Signal` per held instrument per day. |
| explanations | `services/explanations.py` | French explanation per holding (only when its inputs changed) and a weekly digest; any invented number discards the text. The regenerate buttons force both (`force=True`). |
| purge | `jobs/daily_collection.py` (`purge_stage`) | Deletes `job_execution`, `job_run` and `bank_sync_run` rows older than 24 months (ADR 0024). |

## Backend modules (`app/backend/src`)

| Module | Responsibility |
|---|---|
| `services/banking/sync.py`, `services/banking/keys.py` | Consent, account linking, the `banks` stage (above); PEM normalisation and fingerprint. Bank-linked accounts (`balance_source = reported`) are valued at their latest `balance_snapshot`; only manual pockets are taken off their parent. |
| `services/banking/enable_banking.py` | Enable Banking client: RS256 JWT per call (`kid` = application id, 1 h), `/auth`, `/sessions`, balances, transactions following `continuation_key`; errors are codes (`RetryLater` for 429, timeouts and network, `SessionExpired` for 401 on account calls, `AccessRefused` for 403 or a refused application, shown to the owner as a configuration problem); only Enable Banking's upper-case error name is logged, never a body; never logs session ids, account uids or labels (httpx request logging is silenced). |
| `services/imports/` | `trade_republic.py` and `amundi.py` parse files to `ParsedRow`s (no database); `apply.py` maps them to accounts, finds or creates instruments (ISIN, or fund name with symbol `FCPE-<hash>`), computes Amundi opening positions, records fund NAVs and checks holdings. |
| `models/schema.py`, `models/auth.py` | Tables; Alembic revisions `20261129_0001` (initial), `20261219_0002` (authentication, encrypted `transaction.note`), `20261219_0003` (account owners and sharing), `20261219_0004` (settings secrets under the data key), `20261219_0005` (institutions, account kinds and IBAN, transaction `origin`/`tax`/`external_id` unique per account and source, `import_batch` journal with encrypted file name and hash only, `import_issue`, `employee_savings_position`), `20261219_0006` (`asset_group` seeded, account `asset_group_id`, `parent_account_id`, `balance_source`, `manual_balance`, kind `pocket`), `20261219_0007` (`bank_connection` with the encrypted Enable Banking session id, `cash_movement` with encrypted label, counterparty and reference plus blind-index hashes, `category`, `balance_snapshot`, account `bank_connection_id` and `external_account_uid`), `20261219_0008` (`job_execution`, `job_run.execution_id`/`items_ok`/`items_failed`/`error_code`, `bank_sync_run`, the four institutions seeded). Accounting: `transfer_in`/`transfer_out` move the cost basis without realising a gain; `tax` adds to buy cost and comes off sells and dividends; PEA uses `TAX_RATE_PEA` (18.6 %). |
| `security/crypto.py`, `security/columns.py` | AES-256-GCM column encryption (`EncryptedText`), blind index, key rotation. |
| `auth/` | Argon2id passwords, TOTP and recovery codes, lockout, invitations and roles (`service`), web sessions, mobile tokens, FastAPI dependencies (`require_user`, `require_role`, `account_scope`), `setup_admin`. |
| `services/market_data.py`, `services/yahoo.py` | Provider protocol and the `yfinance` implementation. |
| `services/ledger.py` | Transaction ordering (buys before sells on a date) and the holdings check. |
| `services/accounting.py` | PMP `Book`, positions, FCPE estimate, after-tax figures, cash, exposure. |
| `services/performance.py` | In-memory value series, XIRR, TWR, benchmark. |
| `services/indicators.py`, `services/signals.py` | Pure indicators; rule engine (`evaluate`) and database side (`evaluate_holdings`, `compute_signals`). |
| `services/holdings.py` | Holding detail and the signal list (used by the API and the MCP server). |
| `services/news.py`, `services/explanations.py` | News collection; AI texts with the number guard. |
| `utils/llm.py` | OpenAI, Mistral and Ollama chat-model selection for news and explanations. |
| `services/serialize.py` | Decimal-as-string JSON views. |
| `database/configuration.py` | Settings table in the application database; secrets stored as AES-GCM tokens under the data key (`application_settings.<KEY>` as associated data) with their `set_at`. |
| `services/settings.py` | Write-only secrets: server file first, then the saved value; `secret_status` for the API (ADR 0023). |
| `database/rotate_settings_key.py` | Re-encrypts saved secrets under the newest data key after a rotation. |

## Tests

Backend tests (`app/backend/tests/`, `make test`) never touch the network: Yahoo,
RSS and the LLM are faked, and each test gets a fresh migrated SQLite database
(`app_db` fixture). Browser tests (`app/frontend/e2e/`, `make frontend-e2e`) mock
every `/api` call and fail on any unmocked request.

## Kubernetes

`deploy/helm/trading-back/` deploys PostgreSQL, the API, the dashboard, the collector CronJob, optional Ollama, an optional encrypted backup CronJob (`backup.enabled`, age public keys in `backup.ageRecipients`, PVC kept on uninstall; it mounts only the database password) and an optional ingress with cert-manager TLS (ADR 0018). Chart workloads do not mount service-account tokens because they do not call the Kubernetes API. `deploy/kubernetes/daily-collection-cronjob.yaml` remains a standalone collector example.

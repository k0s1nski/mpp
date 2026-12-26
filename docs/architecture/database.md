# Target database structure (proposed, 2026-12-19)

Planned PostgreSQL 16 schema for ADRs 0020 to 0022. Tables marked
**existing** are in revision `20261129_0001` today; **changed** tables gain
columns; **new** tables are added by the revisions listed at the end.

🔒 marks a column encrypted in the backend (AES-256-GCM, `EncryptedText`,
ADR 0021). 🔎 marks its blind index (HMAC-SHA256, `CHAR(64)`), used for
duplicates and grouping without decrypting. Money is `NUMERIC`, never float.

## Diagram

```mermaid
erDiagram
  institution ||--o{ account : holds
  asset_group ||--o{ account : groups
  account ||--o{ account : "pockets of"
  institution ||--o{ bank_connection : "linked by"
  bank_connection ||--o{ account : feeds
  account ||--o{ transaction : "securities ledger"
  account ||--o{ cash_movement : "cash ledger"
  account ||--o{ balance_snapshot : "reported balance"
  account ||--o{ employee_savings_position : "Amundi snapshot"
  instrument ||--o{ transaction : ""
  instrument ||--o{ employee_savings_position : ""
  instrument ||--o{ price_daily : ""
  instrument ||--o{ fund_nav : ""
  instrument ||--o{ signal : ""
  instrument ||--o| holding_rule : ""
  import_batch ||--o{ transaction : created
  import_batch ||--o{ cash_movement : created
  import_batch ||--o{ employee_savings_position : created
  import_batch ||--o{ import_issue : has
  job_execution ||--o{ job_run : stages
  job_execution ||--o{ bank_sync_run : banks
  bank_connection ||--o{ bank_sync_run : synced
  category ||--o{ cash_movement : classifies
  category ||--o{ category : parent
  app_user ||--o{ web_session : ""
  app_user ||--o{ device : ""
  app_user ||--o{ account : owns
  app_user ||--o{ account_access : ""
  account ||--o{ account_access : "shared via"
  app_user ||--o{ invitation : ""
  device ||--o{ device_session : ""
  app_user ||--o{ device_pairing : opens
  app_user ||--o{ auth_event : ""
```

Unchanged market tables (`price_daily`, `fundamental_snapshot`,
`corporate_event`, `signal`, `explanation`, `news_article`,
`news_article_instrument`, `job_run`, `holding_rule`, `application_settings`)
keep their current columns.

## Accounts and institutions

### `institution` (new)

| Column | Type | Notes |
|---|---|---|
| id | serial PK | |
| name | text unique | `BNP Paribas`, `Revolut`, `Trade Republic`, `Amundi` |
| country | char(2) | `FR`, `LT` … (Enable Banking ASPSP country) |
| access | text | `enable_banking`, `csv_trade_republic`, `xlsb_amundi`, `manual` |
| aspsp_name | text null | Exact Enable Banking ASPSP name |

### `account` (changed)

| Column | Type | Notes |
|---|---|---|
| id | serial PK | existing |
| name | text unique | existing |
| kind | text | `current`, `savings`, `pocket`, `cto`, `pea`, `employee_savings` (was `cto`, `employee_savings`) |
| broker | text | existing, kept for compatibility; filled from `institution.name` |
| institution_id | FK institution | new |
| plan | text null | `pee`, `peg`, `pereco` for employee savings |
| currency | char(3) | default `EUR` |
| iban 🔒 | text null | full IBAN |
| iban_hash 🔎 | char(64) null unique | match an Enable Banking account to an existing account |
| iban_masked | text null | `FR76 •••• 1184`, shown in the UI |
| bank_connection_id | FK bank_connection null | |
| external_account_uid | text null | Enable Banking account `uid` |
| opened_on | date null | |
| closed_on | date null | hidden from totals after this date |
| owner_user_id | FK app_user | who the account belongs to |
| asset_group_id | FK asset_group | the owner's grouping; defaults from `kind` when the account is created |
| parent_account_id | FK account null | a pocket (sub-account) carved out of a parent account |
| balance_source | text | `computed` (sum of movements), `reported` (bank balance), `manual` (owner enters it) |

### `asset_group` (new): owner-defined groupings

The owner decides what counts as cash. Each account, and each pocket, belongs
to one group; the dashboard totals and the allocation chart are per group.

| Column | Type | Notes |
|---|---|---|
| id | serial PK | |
| name | text unique | `Liquidités`, `Épargne de précaution`, `Projets`, `Bourse`, `Épargne salariale`, `Retraite`, or any name |
| role | text | `cash`, `savings`, `investment`, `retirement`, `other`: drives defaults and which totals it feeds |
| in_net_worth | bool | default true; false for money held for someone else |
| position | int | display order |
| color | text null | one of the design system series colours |

Seeded groups: Liquidités (`cash`), Épargne (`savings`), Bourse
(`investment`), Épargne salariale (`investment`), Retraite (`retirement`).
Default mapping by account kind: `current` → Liquidités, `savings` → Épargne,
`cto`/`pea` → Bourse, `employee_savings` → Épargne salariale (PERECO →
Retraite). The owner can rename, add or delete groups (an account must move
first) and reassign any account or pocket.

**Pockets.** Revolut shows several pockets (and savings or investment
products) in one app. Where Enable Banking returns a pocket as its own
account, it is a normal `account` the owner groups freely. Where it does not,
the owner adds a pocket by hand: an `account` with `parent_account_id`, kind
`pocket` and `balance_source = manual`; its balance is subtracted from the
parent's in every total, so nothing is counted twice. Which Revolut products
PSD2 exposes is checked when the account is first linked.

## Ledgers

### `transaction` (changed): securities

| Column | Type | Notes |
|---|---|---|
| id … created_at | | existing columns unchanged |
| kind | text | existing set + `transfer_in`, `transfer_out` (switches, fund mergers, deliveries) |
| origin | text null | employee savings: `voluntary`, `profit_sharing` (intéressement), `participation`, `employer_match` (abondement), `reinvested_dividend` |
| tax | numeric(18,6) | default 0; French TTF, withholding on dividends |
| external_id | text null | TR `transaction_id`, or SHA-256 of the Amundi row key |
| import_batch_id | FK import_batch null | |
| note 🔒 | text null | now encrypted |
| | | **unique** `(account_id, source, external_id)` |

### `cash_movement` (new): bank and card movements

| Column | Type | Notes |
|---|---|---|
| id | bigserial PK | |
| account_id | FK account | indexed with `booking_date` |
| booking_date | date | |
| value_date | date null | |
| amount | numeric(18,2) | signed: + credit, − debit |
| currency | char(3) | |
| original_amount | numeric(18,2) null | foreign-currency card payments |
| original_currency | char(3) null | |
| label 🔒 | text | bank label |
| label_hash 🔎 | char(64) | normalised label |
| counterparty 🔒 | text null | |
| counterparty_hash 🔎 | char(64) null | grouping by merchant |
| reference 🔒 | text null | payment reference |
| mcc | char(4) null | card merchant category |
| category_id | FK category null | |
| kind | text | `card`, `transfer`, `direct_debit`, `interest`, `fee`, `top_up`, `other` |
| status | text | `booked` (pending rows are not stored) |
| source | text | `enable_banking`, `trade_republic_csv`, `manual` |
| external_id | text | bank `entry_reference` / TR `transaction_id` |
| import_batch_id | FK import_batch null | |
| created_at | timestamptz | |
| | | **unique** `(account_id, source, external_id)` |

### `category` (new)

| Column | Type | Notes |
|---|---|---|
| id | serial PK | |
| name | text | `Courses`, `Logement`, `Transport`, `Revenus`, `Épargne` … |
| parent_id | FK category null | two levels |
| is_transfer | bool | own-account transfers, excluded from spending |

### `category_limit` (ADR 0030)

| Column | Type | Notes |
|---|---|---|
| id | serial PK | |
| user_id | FK app_user | **unique** with `category_id` |
| category_id | FK category | |
| amount | numeric(18,2) | most to spend in a month, over the accounts the user reads |

### `balance_snapshot` (new)

| Column | Type | Notes |
|---|---|---|
| id | serial PK | |
| account_id | FK account | |
| date | date | **unique** with `account_id`, `source` |
| amount | numeric(18,2) | as reported |
| source | text | `enable_banking`, `trade_republic_pdf`, `manual` |

A balance typed by hand is recorded too (`source = manual`, one row per account and day, ADR 0029); it never
stands in for a bank-reported one. Revision `20261226_0014` starts that history with the balances already typed.

### `employee_savings_position` (new): Amundi snapshot

| Column | Type | Notes |
|---|---|---|
| id | serial PK | |
| account_id | FK account | the plan (PEE, PEG, PERECO) |
| instrument_id | FK instrument | the fund (`kind = fund`) |
| unlock_date | date null | null = retirement (PERECO) |
| units | numeric(24,6) | |
| nav | numeric(18,6) | |
| as_of | date | confirmed by the owner at import |
| import_batch_id | FK import_batch | |
| | | **unique** `(account_id, instrument_id, unlock_date, as_of)` |

## Imports and bank connections

### `import_batch` (new): import journal (ADR 0024)

| Column | Type | Notes |
|---|---|---|
| id | serial PK | |
| user_id | FK app_user | who imported |
| source | text | `trade_republic_csv`, `amundi_operations`, `amundi_positions` |
| account_ids | int[] | accounts touched |
| file_name | text 🔒 | |
| file_size | int | bytes |
| file_sha256 | char(64) | warns when the same file is imported again |
| period_start, period_end | date null | dates covered by the file |
| status | text | `previewed`, `confirmed`, `discarded`, `failed`, `reverted` |
| rows_total, rows_created, rows_duplicate, rows_ignored, rows_to_review, rows_error | int | |
| duration_ms | int | parse and save time |
| error_code | text null | for `failed` |
| created_at, confirmed_at | timestamptz | |
| reverted_at, reverted_by | timestamptz null, FK app_user null | |

### `import_issue` (new)

| Column | Type | Notes |
|---|---|---|
| id | serial PK | |
| import_batch_id | FK import_batch, cascade | |
| row_number | int | line in the file |
| code | text | `possible_duplicate`, `unknown_isin`, `free_receipt_pair`, `missing_opening_units`… |
| severity | text | `info`, `warning`, `error` |
| resolved_at, resolved_by | timestamptz null, FK app_user null | |

No personal values: the row number and code point to the encrypted ledger.

The uploaded file itself is not stored (ADR 0024): only its name, size and hash.

## Job history (ADR 0024)

### `job_execution` (new)

| Column | Type | Notes |
|---|---|---|
| id | serial PK | |
| job | text | `daily_collection`, `manual_collection`, `backup`… |
| trigger | text | `schedule`, `manual`, `api` |
| user_id | FK app_user null | for manual runs |
| started_at, finished_at | timestamptz | |
| status | text | `running`, `success`, `partial`, `failed` |
| summary | jsonb | counts per stage, no personal values |

### `job_run` (changed)

Adds `execution_id` (FK job_execution), `items_ok`, `items_failed` (int) and
`error_code` (text null). Kept 24 months instead of 90 days.

### `bank_sync_run` (new)

| Column | Type | Notes |
|---|---|---|
| id | serial PK | |
| execution_id | FK job_execution | |
| bank_connection_id | FK bank_connection | |
| status | text | `success`, `partial`, `failed`, `consent_expired`, `rate_limited` |
| accounts_updated, movements_new, movements_duplicate | int | |
| balance_date | date null | |
| http_status, error_code | int null, text null | from Enable Banking, never response bodies |
| consent_days_left | int | |
| started_at, finished_at | timestamptz | |

## Authentication (ADR 0021)

### `app_user` (new)

| Column | Type | Notes |
|---|---|---|
| id | serial PK | |
| username | text unique | |
| display_name | text | |
| email 🔒 | text null | for invitations only, never shown in logs |
| role | text | `admin`, `member`, `viewer` |
| password_hash | text null | Argon2id; null until the invitation is accepted |
| totp_secret 🔒 | text null | null until TOTP enrolment starts |
| totp_enrolled_at | timestamptz null | set when the first code is confirmed; login refused while null |
| recovery_codes 🔒 | text null | hashed list, encrypted as a whole |
| failed_logins | int | lockout counter |
| locked_until | timestamptz null | |
| disabled_at | timestamptz null | disables login and revokes every session and device |
| created_at, last_login_at | timestamptz | |

### `invitation` (new)

| Column | Type | Notes |
|---|---|---|
| id | serial PK | |
| user_id | FK app_user | the account being set up |
| token_hash | char(64) unique | single use |
| created_by | FK app_user | an admin |
| expires_at | timestamptz | 48 h |
| used_at | timestamptz null | |

### `account_access` (new)

| Column | Type | Notes |
|---|---|---|
| account_id | FK account | PK with `user_id` |
| user_id | FK app_user | |
| permission | text | `read`, `write` |
| granted_by | FK app_user | |
| created_at | timestamptz | |

The account's owner (`account.owner_user_id`) always has `write`; admins see
every account.

### `web_session` (new)

| Column | Type | Notes |
|---|---|---|
| id_hash | char(64) PK | SHA-256 of the cookie value |
| user_id | FK app_user | |
| created_at, last_seen_at, expires_at | timestamptz | idle 30 min, absolute 12 h |
| totp_verified_at | timestamptz | for sensitive actions (5 min) |
| user_agent | text | |
| revoked_at | timestamptz null | |

### Phones and refused attempts (ADR 0031)

Only public keys and hashes: a copy of the database gives access to nothing.

| Table | Columns |
|---|---|
| `device` | id, user_id, name (`Pixel 9`), created_at, last_seen_at, last_address, revoked_at, accepted_by, transport_key_hash char(64) unique (SHA-256 of the connection key), unlock_key (public), certificate_expires_at, challenge_hash, challenge_expires_at |
| `device_session` | token_hash PK, device_id, created_at, expires_at (15 minutes); one per phone |
| `device_pairing` | id, created_by, state (`open`, `enrolled`, `accepted`, `refused`, `closed`), secret (encrypted, erased when refused or closed), expires_at, failures, device_name, public keys, address, certificate, device_id; purged after a day |
| `intrusion` | address (an IPv6 /64), kind, zone, hour, first_at, last_at, count; one row per address, kind, zone and hour; kept a year |
| `address_watch` | address PK, window_start, failures, bans, banned_until, updated_at |

`app_user.last_totp_step` keeps the last TOTP step used, so a code never accepts a phone twice.

### `auth_event` (new)

| Column | Type | Notes |
|---|---|---|
| id | bigserial PK | |
| user_id | FK app_user null | |
| kind | text | `login_ok`, `login_failed`, `totp_failed`, `token_refresh`, `token_reuse`, `revoke`, `sensitive_action`, `user_created`, `user_disabled`, `role_changed`, `totp_reset`, `access_granted`, `access_revoked` |
| actor_id | FK app_user null | the admin who acted, for user management events |
| ip | inet | from the trusted proxy header |
| device_id | FK device null | |
| created_at | timestamptz | purged after 12 months |

### `application_settings` (changed, ADR 0023)

Existing key/value table (ADR 0012). Secret values move from Fernet to the
🔒 `EncryptedText` type; new keys:

| Key | Secret | Notes |
|---|---|---|
| `llm.provider`, `llm.model`, `llm.ollama_url`, `llm.daily_call_cap` | no | |
| `llm.api_key.<provider>` | 🔒 | write-only; `set_at` and last 4 characters kept for display |
| `enable_banking.environment`, `enable_banking.app_id`, `enable_banking.syncs_per_day`, `enable_banking.country` | no | |
| `enable_banking.private_key_pem` | 🔒 | write-only; SHA-256 fingerprint kept; ignored when `ENABLE_BANKING_PRIVATE_KEY_FILE` is set |
| `collector.daily_time`, `collector.history_years`, `collector.yahoo_enabled`, `collector.news_enabled` | no | |
| `signals.concentration_threshold`, `signals.ma_short`, `signals.ma_long`, `signals.buy_drawdown`, `signals.sell_gain` | no | |
| `security.public_url`, `security.trusted_proxies` | no | session lengths and lockout stay code constants, shown read-only |
| `backup.schedule`, `backup.destination`, `mcp.enabled` | no | |

`app_user.theme` (`system`, `light` or `dark`, default `system`) stores the
appearance choice.

## Assistant (ADR 0028)

### `assistant_conversation` (new)

| Column | Type | Notes |
|---|---|---|
| `id` | integer PK | |
| `user_id` | FK `app_user`, cascade | only this user reads it |
| `title` | text 🔒 | the first question, 60 characters |
| `created_at`, `updated_at` | timestamptz | `updated_at` drives the purge after `ASSISTANT_RETENTION_DAYS` |

### `assistant_message` (new)

| Column | Type | Notes |
|---|---|---|
| `id` | integer PK | |
| `conversation_id` | FK `assistant_conversation`, cascade | |
| `role` | `user` \| `assistant` | |
| `content` | text 🔒 | |
| `tools` | JSON | answers only: tool names and screen links, never tool results |
| `outcome` | `ok` \| `fallback` \| `error`, null for questions | `fallback`: the number guard discarded the text |
| `created_at` | timestamptz | the hourly question limit counts these |

### `assistant_action` (new, phase 2)

| Column | Type | Notes |
|---|---|---|
| `id` | integer PK | |
| `user_id` | FK `app_user`, cascade | only this user confirms it |
| `conversation_id`, `message_id` | FK, cascade | the answer whose card shows it |
| `tool` | varchar(40) | `ajouter_transaction`, `classer_mouvements`, `saisir_vl`, `regler_niveaux`, `cible_regroupement`, `lancer_collecte` |
| `payload` | text 🔒 | validated route arguments (JSON) |
| `summary` | text 🔒 | the sentence on the card |
| `status` | `proposed` \| `confirmed` \| `cancelled` \| `failed` | shown `expired` past `expires_at` |
| `result` | text 🔒 | the confirmation or the route's refusal |
| `created_at`, `expires_at`, `decided_at` | timestamptz | proposals live 10 minutes |

## Keys outside the database

| File | Use |
|---|---|
| `SETTINGS_ENCRYPTION_KEY_FILE` | legacy Fernet key, read only by revision `20261219_0004` to move saved secrets under the data key |
| `DATA_ENCRYPTION_KEY_FILE` | AES-256-GCM keys (one per line, `key_id:base64`) for 🔒 columns |
| `DATA_INDEX_KEY_FILE` | HMAC key for 🔎 columns |
| `ENABLE_BANKING_PRIVATE_KEY_FILE` | optional PEM key signing Enable Banking JWTs; overrides the key entered in the app |

## Revisions

| Revision | Phase | Content |
|---|---|---|
| `20261219_0002_auth` | 1 | `app_user`, `invitation`, `web_session`, `device`, `refresh_token`, `auth_event`; encrypts `transaction.note` |
| `20261219_0003_account_access` | 1 | `account_access`, `account.owner_user_id` (existing accounts go to the first admin, at upgrade or when `make setup-admin` creates it) |
| `20261219_0004_settings_secrets` | 6 | settings secrets under the data key; `auth_event.detail` |
| `20261219_0005_accounts_imports` | 2 | `institution`, new `account` columns and kinds, `transaction` changes, `import_batch` (with the ADR 0024 journal columns), `import_issue`, `employee_savings_position` |
| `20261219_0006_asset_groups` | 2 | `asset_group` (seeded, `seed_key`), `account.asset_group_id`, `parent_account_id`, `balance_source`, `manual_balance`, kind `pocket` |
| `20270101_0005_banking` | 3 | `bank_connection`, `cash_movement`, `category`, `balance_snapshot` |
| `20270101_0006_history` | 2–3 | `import_batch` journal columns, `import_issue`, `job_execution`, `job_run` columns, `bank_sync_run` |
| `20261220_0012_assistant` | ADR 0028 | `assistant_conversation`, `assistant_message` |
| `20261220_0013_assistant_actions` | ADR 0028 phase 2 | `assistant_action` |
| `20261226_0016_devices_and_bans` | ADR 0031 | phones (`device` columns, `device_session`, `device_pairing`), `intrusion`, `address_watch`, `app_user.last_totp_step`; drops `refresh_token` and revokes devices created with a password |

Revision ids are placeholders; their dates follow the day each one is written.

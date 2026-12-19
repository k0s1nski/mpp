# Bank Aggregation, Security and Mobile Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Turn the portfolio app into a private aggregator of the owner's
BNP Paribas, Revolut, Trade Republic and Amundi accounts, shared with a few
invited users, safe to reach from the internet on the web and on Android.

**Architecture:** Five phases, each shippable on its own: (1) authentication
and column encryption, (2) Trade Republic and Amundi file imports, (3) Enable
Banking for BNP Paribas and Revolut, (4) versioned API and PWA, (5) encrypted
backups. Phase 1 must ship before the edge nginx opens the public URL.

**Tech Stack:** Python 3.11, FastAPI, SQLAlchemy 2, Alembic, PostgreSQL 16
(SQLite in tests), `cryptography` (AES-GCM), `argon2-cffi`, `pyotp`,
`PyJWT[crypto]`, `pyxlsb`, React/Vite, Playwright.

**Spec:** `docs/architecture/target.md`, `docs/architecture/database.md`,
ADRs 0020, 0021 and 0022.

## Global Constraints

- Run Python through `make` targets or `uv --project app/backend`; single test files with
  `PYTHONPATH=app/backend/src uv run --project app/backend -- pytest -c app/backend/pytest.ini <path> -q`.
- Backend tests never touch the network; Enable Banking, Yahoo and the LLM are faked.
- Never return or log secrets, IBANs, labels, counterparties, tokens or cookies.
- Money is `Decimal` / `NUMERIC`, serialised as strings.
- Data keys come only from files: `DATA_ENCRYPTION_KEY_FILE`, `DATA_INDEX_KEY_FILE`, `SETTINGS_ENCRYPTION_KEY_FILE`. Provider API keys and the Enable Banking private key come from a file if set, else from the admin screen, write-only and encrypted (ADR 0023).
- UI follows ADR 0023 (Océan look, light and dark); every new page ships in both themes.
- Owner samples in `samples/` are never committed or read by tests; fixtures are anonymised copies under `app/backend/tests/fixtures/`.
- UI copy is French; code, docs and ADRs are English.
- Every phase updates `docs/architecture/overview.md`, the README and the ADR index, and moves its ADR to `accepted`.
- Web session: idle 30 min, absolute 12 h. Access token 15 min. Refresh token 90 days of inactivity. Sensitive actions: TOTP within 5 min. Lockout: 5 failures in 15 min → 15 min.

## Review Focus

- A query on account data that skips `readable_accounts` leaks another user's accounts → the two-user test in Task 4 runs against every router.
- A route added later without the auth dependency stays public → a test walks `app.routes` and asserts 401 for every route except `/api/health` and `/api/auth/*`.
- The same Trade Republic file imported twice, or an overlapping newer export → zero new rows the second time.
- An Amundi history shorter than the holdings → opening positions proposed, never negative units.
- A data key file with a rotated key id → old rows still decrypt, new rows use the newest id.
- Enable Banking consent expired mid-run → the `banks` stage marks the connection `expired`, other stages still run.
- A secret setting read back through the API → never returned; `test_settings_secret_is_write_only` in Task 18 asserts the value is absent from every settings response and log line.
- Reverting an import whose bought units were later sold → refused with the blocking row named, nothing deleted (`test_revert_blocked_by_later_sale` in Task 19).
- A pocket whose parent is later linked through Enable Banking with that same pocket exposed → the owner is asked to merge, never counted twice (test in Task 12: `test_linked_pocket_replaces_manual_pocket`).

---

## Phase 1: Authentication and column encryption (ADR 0021)

### Task 1: Data encryption and blind index

**Files:**
- Create: `app/backend/src/security/__init__.py`, `app/backend/src/security/crypto.py`, `app/backend/src/security/columns.py`
- Modify: `app/backend/src/config.py` (key file paths), `app/backend/tests/conftest.py` (test keys), `.env.example`, `compose.yaml`, Helm `secret.yaml`
- Test: `app/backend/tests/test_crypto.py`

**Interfaces:**
- Produces: `encrypt(plaintext: str, *, context: str) -> str`, `decrypt(token: str, *, context: str) -> str`,
  `blind_index(value: str) -> str` (64 hex chars, value normalised with NFKC, casefold, collapsed spaces),
  `class EncryptedText(TypeDecorator)` taking `context="table.column"`, `rotate_rows(session, model, column) -> int`.
- Token format `v1:<key_id>:<b64 nonce>:<b64 ciphertext>`; key file lines `key_id:base64(32 bytes)`, last line is current.

- [ ] **Step 1: Write the failing tests**

```python
def test_round_trip_and_random_nonce():
    a = encrypt("FR7612345", context="account.iban")
    assert decrypt(a, context="account.iban") == "FR7612345"
    assert a != encrypt("FR7612345", context="account.iban")

def test_wrong_context_fails():
    token = encrypt("x", context="account.iban")
    with pytest.raises(DecryptionError):
        decrypt(token, context="cash_movement.label")

def test_old_key_still_decrypts(key_file_with_two_keys):
    # token made with key "k1", file now lists k1 then k2
    assert decrypt(OLD_TOKEN, context="t.c") == "secret"
    assert encrypt("y", context="t.c").startswith("v1:k2:")

def test_blind_index_normalises():
    assert blind_index("  Carrefour  MARKET ") == blind_index("carrefour market")
    assert len(blind_index("a")) == 64

def test_missing_key_file_fails_closed():
    with pytest.raises(KeyConfigurationError):
        load_data_keys(path=None)
```

- [ ] **Step 2: Run `app/backend/tests/test_crypto.py`, expect FAIL (module missing)**
- [ ] **Step 3: Implement with `cryptography.hazmat.primitives.ciphers.aead.AESGCM`, 12-byte nonce, `context` as associated data; `hmac.new(key, value, sha256)` for the index**
- [ ] **Step 4: Run the tests, expect PASS; run `make lint`**
- [ ] **Step 5: Commit** `git commit -m "Add AES-GCM column encryption and blind index"`

### Task 2: Owner, sessions, devices and audit tables

**Files:**
- Create: `app/backend/src/models/auth.py`, `app/backend/migrations/versions/<date>_0002_auth.py`
- Modify: `app/backend/src/models/__init__.py`, `app/backend/src/models/schema.py` (encrypt `transaction.note`)
- Test: `app/backend/tests/test_schema.py`

**Interfaces:**
- Produces: models `AppUser`, `Invitation`, `WebSession`, `Device`, `RefreshToken`, `AuthEvent` with the columns of `docs/architecture/database.md`.

- [ ] **Step 1: Extend `test_schema.py`: `test_auth_tables_exist` (inspector lists the six tables) and `test_user_totp_is_ciphertext` (raw SQL read of `app_user.totp_secret` starts with `v1:`)**
- [ ] **Step 2: Run, expect FAIL**
- [ ] **Step 3: Add models and the Alembic revision (upgrade and downgrade); re-encrypt existing `transaction.note` values in the upgrade**
- [ ] **Step 4: Run `test_schema.py`, expect PASS**
- [ ] **Step 5: Commit** `git commit -m "Add authentication tables"`

### Task 3: Admin setup, invitations and login service

**Files:**
- Create: `app/backend/src/auth/__init__.py`, `auth/passwords.py`, `auth/totp.py`, `auth/service.py`, `auth/users.py`, `auth/setup_admin.py`
- Modify: `app/backend/pyproject.toml` (`argon2-cffi`, `pyotp`), `uv.lock`, `Makefile` (`setup-admin` target)
- Test: `app/backend/tests/test_auth_service.py`

**Interfaces:**
- Produces: `create_admin(session, username: str, password: str) -> tuple[str, list[str]]` (otpauth URI, 10 recovery codes),
  `invite_user(session, actor: AppUser, username: str, display_name: str, role: str) -> str` (one-time link token, 48 h),
  `accept_invitation(session, token: str, password: str) -> str` (otpauth URI), `confirm_totp(session, user: AppUser, code: str) -> list[str]`,
  `authenticate(session, username: str, password: str, code: str, ip: str) -> AppUser` raising `AuthError("invalid" | "locked" | "disabled" | "totp_not_enrolled")`,
  `disable_user`, `reset_totp`, `set_role(session, actor, user, role)` refusing to remove the last active admin,
  `verify_recent_totp(web_session, code: str | None) -> None`.

- [ ] **Step 1: Write tests** `test_login_needs_password_and_totp`, `test_lockout_after_five_failures` (6th attempt raises `locked` even with right credentials; pass `now`), `test_recovery_code_works_once`, `test_invitation_single_use_and_expires_after_48h`, `test_login_refused_until_totp_enrolled`, `test_disable_user_revokes_sessions_and_devices`, `test_last_admin_cannot_be_demoted_or_disabled`, `test_events_recorded` (`login_failed` ×5 then `login_ok` after lock expiry; `user_created` carries `actor_id`)
- [ ] **Step 2: Run, expect FAIL**
- [ ] **Step 3: Implement; `python -m auth.setup_admin` prompts for the password, prints the otpauth URI as text and the recovery codes once; it refuses to run when an active admin exists unless `--reset <username>` is given**
- [ ] **Step 4: Run, expect PASS**
- [ ] **Step 5: Commit** `git commit -m "Add owner setup and login service"`

### Task 4: Web sessions, mobile tokens and the global auth dependency

**Files:**
- Create: `app/backend/src/auth/sessions.py`, `auth/tokens.py`, `auth/dependency.py`, `app/backend/src/api/auth.py`
- Modify: `app/backend/src/main.py` (dependency on every router except health and auth; `--forwarded-allow-ips` from `TRUSTED_PROXIES`), `api/settings.py` (`require_same_origin` only for cookie requests), `config.py`
- Test: `app/backend/tests/test_auth_api.py`, `app/backend/tests/test_routes_protected.py`

**Interfaces:**
- Produces routes: `POST /api/auth/login` {username, password, code} → sets cookie `mpp_session`; `POST /api/auth/logout`;
  `GET /api/auth/me`; `POST /api/auth/token` {username, password, code, device_name} → {access_token, refresh_token, expires_in: 900};
  `POST /api/auth/refresh` {refresh_token}; `GET /api/auth/sessions`; `DELETE /api/auth/devices/{id}`.
- Produces: `require_user(request) -> AppUser` and `require_role(*roles)` FastAPI dependencies; `readable_accounts(session, user) -> Select` and `writable_accounts(...)` used by every account-data query.
- Produces routes: `GET/POST /api/users`, `PATCH /api/users/{id}` (role, disabled), `POST /api/users/{id}/reset-totp`, `POST /api/auth/invitations/{token}` (set password), `POST /api/auth/totp/confirm`; `GET/PUT /api/accounts/{id}/access`.

- [ ] **Step 1: Write tests**
  - `test_every_route_requires_auth`: iterate `app.routes`, call each method without credentials, assert 401 except `/api/health` and `/api/auth/login|token|refresh`.
  - `test_cookie_flags`: `HttpOnly`, `SameSite=Strict`, `Secure` when `X-Forwarded-Proto: https` from a trusted proxy.
  - `test_session_idle_expiry` (31 min) and `test_session_absolute_expiry` (12 h 1 min).
  - `test_refresh_rotates_and_reuse_revokes_family`.
  - `test_bearer_mutation_needs_no_origin`, `test_cookie_mutation_needs_origin`.
  - `test_viewer_cannot_mutate` (403 on every POST/PUT/PATCH/DELETE), `test_member_cannot_manage_users`.
  - `test_user_sees_only_shared_accounts`: two users, one shared account → portfolio, signals, transactions, imports and news filters return only readable accounts (one test per router).
- [ ] **Step 2: Run, expect FAIL**
- [ ] **Step 3: Implement; access tokens are random opaque strings stored hashed (no JWT), looked up per request**
- [ ] **Step 4: Run the new tests, then `make test` (existing API tests get an authenticated client fixture `owner_client` in `conftest.py`)**
- [ ] **Step 5: Commit** `git commit -m "Require authentication on every API route"`

### Task 5: Login, invitation and TOTP enrolment screens, users and sessions in Réglages, security headers

**Files:**
- Create: `app/frontend/src/pages/LoginPage.tsx`, `pages/InvitationPage.tsx` (password + QR code for TOTP + recovery codes), `pages/UsersSettings.tsx`, `app/frontend/e2e/login.spec.ts`, `e2e/users.spec.ts`
- Modify: `app/frontend/src/api.ts` (401 → login route), `App.tsx`, `SettingsPage.tsx` (Sécurité: sessions, devices, **Révoquer**), `app/frontend/nginx.conf` (CSP `default-src 'self'`, `frame-ancestors 'none'`, `Referrer-Policy: no-referrer`), `e2e/fixtures.ts` (mock auth routes)
- Test: `app/frontend/e2e/login.spec.ts`

- [ ] **Step 1: Write `login.spec.ts`: unauthenticated visit shows "Connexion"; wrong code shows "Code incorrect"; success lands on `#/`; locked shows "Compte verrouillé, réessayez dans 15 minutes". Write `users.spec.ts`: admin invites "Camille" as Lecture seule and sees the link once; disabling a user asks for confirmation; a viewer sees no "Utilisateurs" section and no edit buttons**
- [ ] **Step 2: Run `make frontend-e2e E2E_ARGS=login`, expect FAIL**
- [ ] **Step 3: Implement**
- [ ] **Step 4: Run `make frontend-e2e`, expect PASS**
- [ ] **Step 5: Commit** `git commit -m "Add login screen and session management"`

### Task 6: Edge nginx sample and docs

**Files:**
- Create: `deploy/edge-nginx/mpp.conf`, `deploy/edge-nginx/README.md`
- Modify: `README.md`, `docs/architecture/overview.md`, `docs/adr/0021-*.md` (status accepted), `docs/adr/README.md`

- [ ] **Step 1: Write the sample: HTTP→HTTPS redirect, Let's Encrypt paths for certbot, HSTS `max-age=31536000`, `limit_req_zone` 5 r/min on `/api/auth/`, `client_max_body_size 10m`, `location ~ ^/(api/docs|openapi.json)` → 404, proxy to the internal frontend over HTTP with `X-Forwarded-*`**
- [ ] **Step 2: Validate with `docker run --rm -v $PWD/deploy/edge-nginx:/etc/nginx/conf.d:ro nginx:stable nginx -t` (with a dummy certificate)**
- [ ] **Step 3: Commit** `git commit -m "Document edge nginx exposure"`

## Phase 2: File imports (ADR 0020 steps 1–2)

### Task 7: Accounts, institutions and import batches

**Files:**
- Create: `app/backend/migrations/versions/<date>_0003_accounts.py`
- Modify: `models/schema.py` (`Institution`, account columns and kinds incl. `pea`, `current`, `savings`; transaction `origin`, `tax`, `external_id`, `import_batch_id`, kinds `transfer_in`/`transfer_out`; `ImportBatch` with the journal columns of ADR 0024, `ImportIssue`, `EmployeeSavingsPosition`), `services/accounting.py` (PEA tax rate setting 17.2 %, `transfer_*` keep PMP), `api/accounts.py`, `api.ts`
- Test: `test_schema.py`, `test_accounting.py`

- [ ] **Step 1: Tests** `test_import_keeps_hash_not_file` (no column holds the file content; the name is encrypted), `test_unique_external_id_per_source`, `test_pea_after_tax_uses_social_charges`, `test_transfer_moves_cost_basis` (switch 10 units at PMP 100 from fund A to B → B PMP keeps total cost 1000)
- [ ] **Step 2–4: Fail, implement, pass**
- [ ] **Step 5: Commit** `git commit -m "Add institutions, PEA and import batches"`

### Task 7b: Owner-defined groupings and pockets

**Files:**
- Create: `app/backend/src/api/groups.py`, `app/backend/src/services/groups.py`, `app/frontend/src/pages/GroupsSettings.tsx`
- Modify: `models/schema.py` (`AssetGroup`, `account.asset_group_id`, `parent_account_id`, `balance_source`, kind `pocket`), revision `0003_accounts` (seed five groups, map existing accounts), `services/accounting.py` (totals per group), `api/portfolio.py`, `SettingsPage.tsx` (Regroupements section), `api.ts`
- Test: `app/backend/tests/test_groups.py`, `app/frontend/e2e/groups.spec.ts`

**Interfaces:**
- Produces routes: `GET/POST /api/groups`, `PATCH/DELETE /api/groups/{id}` (delete refused with 409 while an account uses it), `PATCH /api/accounts/{id}` gains `asset_group_id`, `parent_account_id`, `manual_balance`.
- Produces: `totals_by_group(session, as_of: date) -> list[GroupTotal]` with `GroupTotal(group_id, name, role, amount: Decimal, accounts: list[int])`.

- [ ] **Step 1: Tests**
  - `test_default_group_from_kind`: a new `current` account lands in Liquidités, `employee_savings` PERECO in Retraite.
  - `test_pocket_not_double_counted`: parent 1 000 €, manual pocket 300 € in "Projets" → Liquidités 700 €, Projets 300 €, net worth 1 000 €.
  - `test_group_excluded_from_net_worth`: `in_net_worth=false` group counted in its own total, not in net worth.
  - `test_delete_used_group_refused`: 409.
  - e2e: rename "Liquidités", move a Revolut pocket to a new group, home totals update.
- [ ] **Step 2–4: Fail, implement, pass**
- [ ] **Step 5: Commit** `git commit -m "Let the owner define account groupings and pockets"`

### Task 8: Trade Republic CSV parser

**Files:**
- Create: `app/backend/src/services/imports/__init__.py`, `imports/base.py`, `imports/trade_republic.py`, `tests/fixtures/trade_republic_sample.csv` (anonymised)
- Test: `app/backend/tests/test_import_trade_republic.py`

**Interfaces:**
- Produces: `@dataclass ImportPreview(rows: list[ParsedRow], warnings: list[ImportWarning])`;
  `parse_trade_republic(data: bytes) -> ImportPreview`; `ParsedRow` has `target` (`"transaction"` | `"cash_movement"`), `account_type` (`"cto"` | `"pea"` | `"cash"`), `external_id`, and the target's fields.

- [ ] **Step 1: Tests on the fixture**
  - `test_buy_includes_fee_and_tax`: ACME 10 @ 5.00, fee 1.00, tax 0.15 → `quantity=10`, `fees=1.15`.
  - `test_free_receipt_pairs_skipped`: two opposite `FREE_RECEIPT` rows same ISIN and date → no row, no warning.
  - `test_dividend_gross_and_withholding`: amount 2.54, tax −0.76.
  - `test_cash_rows_go_to_cash_movement`: `INTEREST_PAYMENT` → `cash_movement` kind `interest`.
  - `test_pea_account_type`, `test_unknown_header_refused`, `test_unknown_type_is_warning`.
- [ ] **Step 2–4: Fail, implement with `csv.DictReader`, pass**
- [ ] **Step 5: Commit** `git commit -m "Parse Trade Republic transaction exports"`

### Task 9: Amundi operations and positions parsers

**Files:**
- Create: `imports/amundi.py`, `tests/fixtures/amundi_operations_sample.xlsb`, `tests/fixtures/amundi_positions_sample.xlsb` (anonymised)
- Modify: `pyproject.toml` (`pyxlsb`)
- Test: `app/backend/tests/test_import_amundi.py`

**Interfaces:**
- Produces: `parse_amundi_operations(data: bytes) -> ImportPreview` (sheet `OpeJournal`, technical headers),
  `parse_amundi_positions(data: bytes, as_of: date) -> list[PositionLine]`,
  `reconcile(ops: ImportPreview, positions: list[PositionLine]) -> list[OpeningPosition]`.

- [ ] **Step 1: Tests**
  - `test_excel_serial_dates`: 46359 → 2026-12-03; 73051 → `unlock_date=None` (retirement).
  - `test_type_mapping`: `SOUS/VVP` → buy origin `voluntary`; `SOUS/INT` → `profit_sharing`; `OST/CAPIT` → buy origin `reinvested_dividend`; `ARB` negative units → `transfer_out`.
  - `test_row_key_is_stable`: same row parsed twice → same `external_id`.
  - `test_reconcile_proposes_opening_positions`: history 50.0000 units, snapshot 62.5000 → one opening line of 12.5000 units per differing unlock date, none where they match.
- [ ] **Step 2–4: Fail, implement, pass**
- [ ] **Step 5: Commit** `git commit -m "Parse Amundi operation and position exports"`

### Task 10: Import API and Importer UI

**Files:**
- Create: `app/backend/src/api/imports.py`, `services/imports/apply.py`, `app/frontend/src/pages/ImportPage.tsx`, `e2e/import.spec.ts`
- Modify: `main.py`, `services/ledger.py` (reuse holdings check), `App.tsx`, `router.ts`
- Test: `app/backend/tests/test_imports_api.py`

**Interfaces:**
- Produces routes: `POST /api/imports/preview` (multipart `file`, `source`, optional `as_of`) → `{batch_id, new, duplicates, warnings, openings}`;
  `POST /api/imports/{batch_id}/confirm` {account mapping, opening costs}; `DELETE /api/imports/{batch_id}`.

- [ ] **Step 1: Tests** `test_preview_writes_nothing`, `test_confirm_is_atomic` (a negative-quantity row rolls back all), `test_second_import_creates_nothing`, `test_file_not_stored` (no blob column, no temp file left)
- [ ] **Step 2–4: Fail, implement, pass; e2e covers drop file → preview table → confirm**
- [ ] **Step 5: Commit** `git commit -m "Add statement import flow"`; update docs, ADR 0020 steps 1–2

## Phase 3: Enable Banking (ADR 0020 step 3)

### Task 11: Banking tables and Enable Banking client

**Files:**
- Create: `migrations/versions/<date>_0004_banking.py`, `services/banking/__init__.py`, `services/banking/enable_banking.py`
- Modify: `models/schema.py` (`BankConnection`, `CashMovement`, `Category`, `BalanceSnapshot`), `pyproject.toml` (`PyJWT[crypto]`)
- Test: `app/backend/tests/test_enable_banking.py` (httpx `MockTransport`)

**Interfaces:**
- Produces: `class EnableBankingClient(app_id: str, private_key_pem: bytes, transport=None)` with
  `start_authorization(aspsp_name: str, country: str, redirect_url: str, state: str, valid_until: datetime) -> str` (URL),
  `create_session(code: str) -> SessionInfo`, `balances(account_uid: str) -> list[Balance]`,
  `transactions(account_uid: str, date_from: date, psu_headers: dict | None) -> Iterator[BankTransaction]` (follows `continuation_key`).
- JWT: RS256, header `kid=app_id`, claims `iss="enablebanking.com"`, `aud="api.enablebanking.com"`, `exp` ≤ 1 h.

- [ ] **Step 1: Tests** `test_jwt_claims`, `test_pagination_follows_continuation_key`, `test_rate_limit_error_raises_retry_later`, `test_session_id_never_logged` (caplog)
- [ ] **Step 2–4: Fail, implement, pass**
- [ ] **Step 5: Commit** `git commit -m "Add Enable Banking client"`

### Task 12: Consent flow and `banks` collector stage

**Files:**
- Create: `app/backend/src/api/banking.py`, `jobs/stages/banks.py` (or a function in `jobs/daily_collection.py`, following its pattern)
- Modify: `jobs/daily_collection.py` (opens a `job_execution`, links each `job_run`, writes `bank_sync_run`; stage order `banks → prices → benchmark → news → signals → explanations`), `main.py`
- Test: `app/backend/tests/test_banking_flow.py`, `test_collection.py`

**Interfaces:**
- Produces routes: `POST /api/banking/connect` {institution_id} (TOTP-recent) → {url}; `GET /api/banking/callback?code&state` → redirect `#/accounts`; `GET /api/banking/connections`; `DELETE /api/banking/connections/{id}`.

- [ ] **Step 1: Tests** `test_linked_pocket_replaces_manual_pocket`, `test_callback_rejects_unknown_state`, `test_accounts_matched_by_iban_hash`, `test_stage_dedupes_by_entry_reference`, `test_expired_consent_marks_connection_and_continues`, `test_warning_14_days_before_expiry`, `test_bank_sync_run_recorded_per_connection` (one row per connection with counts and `consent_days_left`, no response body stored)
- [ ] **Step 2–4: Fail, implement, pass**
- [ ] **Step 5: Commit** `git commit -m "Sync BNP Paribas and Revolut through Enable Banking"`

### Task 13: Accounts page and cash views

**Files:**
- Create: `app/frontend/src/pages/AccountsPage.tsx`, `pages/CashflowPage.tsx`, `e2e/accounts.spec.ts`
- Modify: `api/portfolio.py` (net worth includes cash), `App.tsx`, `router.ts`, `api.ts`

- [ ] **Step 1: e2e tests: net worth equals sum of accounts; expiring consent shows "Renouveler l'accès" banner; movement labels displayed decrypted**
- [ ] **Step 2–4: Fail, implement, pass**
- [ ] **Step 5: Commit** `git commit -m "Add accounts and cash flow pages"`; ADR 0020 accepted

## Phase 4: Versioned API and PWA (ADR 0022)

### Task 14: `/api/v1` and OpenAPI contract

- Modify: `main.py` (mount every router under `/api/v1`, keep `/api` aliases), `.github/workflows/ci.yml` (export and diff `docs/api/openapi-v1.json`)
- Test: `test_api_v1_aliases` (same response on both prefixes)
- [ ] Steps: test, fail, implement, pass, commit `"Version the API under /api/v1"`

### Task 15: PWA

- Create: `app/frontend/public/manifest.webmanifest`, icons, `src/sw.ts`
- Test: `e2e/pwa.spec.ts`: manifest served; service worker cache keys contain no `/api/`
- [ ] Steps: test, fail, implement, pass, commit `"Make the dashboard installable"`

## Phase 5: Encrypted backups

### Task 16: Backup job and restore drill

- Create: `deploy/backup/backup.sh` (`pg_dump -Fc | age -r <recipient>`), Compose profile `backup`, Helm CronJob, `docs/operations/backup.md` (restore steps, key list)
- [ ] Steps: script, run against Compose, restore into a scratch database, compare row counts, commit `"Add encrypted database backups"`

## Phase 6: Océan design and administration settings (ADR 0023)

### Task 17: Océan theme layer

**Files:**
- Create: `app/frontend/src/theme/ocean.css` (light and dark variable sets, overrides from ADR 0023), `src/theme/useTheme.ts`, `e2e/theme.spec.ts`
- Modify: `app/frontend/src/main.tsx`, `index.html` (Bricolage Grotesque, self-hosted), `api/auth.py` (`app_user.theme`)

- [ ] **Step 1: e2e tests:** `data-theme` follows `prefers-color-scheme` when the user choice is `system`; choosing `dark` in Réglages persists after reload; axe contrast check passes on Accueil in both themes
- [ ] **Steps 2–4: Fail, implement, pass**
- [ ] **Step 5: Commit** `git commit -m "Add the Océan theme in light and dark"`

### Task 18: Administration settings screen and write-only secrets

**Files:**
- Create: `app/frontend/src/pages/AdminSettingsPage.tsx`, `e2e/admin-settings.spec.ts`
- Modify: `app/backend/src/trading_back/api/settings.py`, `services/settings.py` (secret keys on `EncryptedText`, file override, `hint`), revision `20270101_0005_settings` (re-encrypt Fernet secrets, add `app_user.theme`)
- Test: `app/backend/tests/test_settings_secrets.py`

**Interfaces:**
- Produces: `GET /api/v1/settings` → for secret keys `{"set": bool, "set_at": str|null, "hint": str|null, "source": "app"|"file"}`; `PUT /api/v1/settings/{key}` (admin, TOTP within 5 min) → 204

- [ ] **Step 1: Tests:** `test_settings_secret_is_write_only`; `test_file_secret_overrides_and_locks` (PUT returns 409 when the file is set); `test_secret_change_requires_recent_totp` (403 after 5 min); `test_secret_change_is_audited` (one `auth_event`, key name only); `test_member_cannot_read_settings` (403)
- [ ] **Steps 2–4: Fail, implement, pass**; e2e: the AI key field shows "enregistrée le … · se termine par …" and never the value; "Tester" calls the fake provider
- [ ] **Step 5: Commit** `git commit -m "Add the administration settings screen with write-only secrets"`; ADR 0023 noted in `docs/architecture/overview.md`

## Phase 7: History of imports and runs (ADR 0024)

Tasks 7, 10 and 12 already create the tables and fill them; this phase adds
revert, retention and the screens.

### Task 19: Import journal, revert and run history

**Files:**
- Create: `app/backend/src/services/import_history.py`, `app/backend/src/api/history.py`, `app/frontend/src/pages/ImportHistoryPage.tsx`, `pages/RunHistoryPage.tsx`, `e2e/history.spec.ts`
- Modify: `jobs/daily_collection.py` (purge stage: runs older than 24 months)
- Test: `app/backend/tests/test_import_history.py`, `test_run_history.py`

**Interfaces:**
- Produces: `GET /api/v1/imports` (filters `source`, `status`), `GET /api/v1/imports/{id}` (counts, issues), `POST /api/v1/imports/{id}/revert` → 204 or 409 `{blocking: [...]}`; `GET /api/v1/runs`, `GET /api/v1/runs/{id}` (stages and bank syncs)

- [ ] **Step 1: Tests:** `test_every_imported_row_has_batch_id` (each importer); `test_revert_removes_only_that_batch`; `test_revert_blocked_by_later_sale`; `test_history_hides_other_users_accounts`; `test_purge_keeps_24_months_of_runs`; `test_issue_messages_contain_no_values`
- [ ] **Steps 2–4: Fail, implement, pass**; e2e: Historique lists imports with counts, "Annuler l'import" shows the blocking reason, Journal des exécutions expands a failed bank sync
- [ ] **Step 5: Commit** `git commit -m "Add import and run history with import revert"`; ADR 0024 accepted

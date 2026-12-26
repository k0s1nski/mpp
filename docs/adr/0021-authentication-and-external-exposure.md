# ADR 0021: Authenticate every request and expose the app through an edge proxy

- Title: Authenticate every request and expose the app through an edge proxy
- Status: accepted (owner, 2026-12-19); implemented in Phase 1. The **Mobile** token flow below is replaced by ADR 0031.
- Date: 2026-12-19
- Supersedes when accepted: the "no login, private network only" boundary of ADR 0008, ADR 0012 and ADR 0017

## Context

The app has no login. Its only guard is an `Origin` allowlist on mutating
routes, documented as defense in depth. That was acceptable for share prices
on a private network. Two things change it:

- ADR 0020 adds bank balances, card payments, IBANs and counterparties.
- The owner will reach the app from outside their network, from a browser and
  an Android app (ADR 0022), through their own nginx with a Let's Encrypt
  certificate. Inside the network the app stays on plain HTTP.

## Problem

Make the app safe to publish on the internet for a few known people (the
owner and, for example, their household), from web and mobile clients,
without a heavy identity stack.

## Decision

### Topology

```
Internet ──HTTPS──▶ edge nginx (Let's Encrypt, owner's host)
                         │ HTTP, private network
                         ▼
                   frontend nginx :8080 ──▶ backend :8000 ──▶ PostgreSQL (no port published)
```

- TLS terminates at the owner's edge nginx. Internal hops stay HTTP on the
  private network or the Docker/Kubernetes network.
- The edge sets `X-Forwarded-Proto`/`X-Forwarded-For`. The backend trusts them
  only from `TRUSTED_PROXIES` (Uvicorn `--forwarded-allow-ips`), so cookies get
  `Secure` and logs keep the real client address.
- The edge adds HSTS, `limit_req` on `/api/auth/`, a request body limit sized
  for statement uploads, and blocks `/api/docs` and `/openapi.json` from
  outside. A sample edge configuration ships in `docs/operations/external-access.md`.
- PostgreSQL, Ollama and the MCP server are never exposed. The MCP server stays
  local stdio.

### Authentication (built into the backend)

- **Users and roles.** A `app_user` table with Argon2id password hashes and
  mandatory TOTP for everyone (decision confirmed by the owner on
  2026-12-19). The first administrator is created on a first-start screen
  (owner request, 2026-12-19): `POST /api/auth/setup` answers only while no
  account exists at all and only to a trusted origin, then TOTP enrolment
  follows as for an invitation; the setup command (`python -m auth.setup_admin`)
  does the same from the host and resets a lost admin. There is no other
  public sign-up route. Roles:
  - `admin`: everything, plus users, settings, bank links and keys.
  - `member`: reads the accounts shared with them, imports files and edits
    operations on those accounts, links their own banks.
  - `viewer`: read only on the accounts shared with them.
- **Invitations.** An admin creates a user, which yields a single-use
  invitation link valid 48 hours. The invitee sets a password and enrols TOTP
  before the first session; recovery codes are shown once.
- **Data visibility.** Every account has an owner user. Each account is
  shared explicitly (`account_access`: user, `read` or `write`); totals,
  signals, the MCP server and exports only include accounts the caller can
  read. Settings, institutions and market data are global.
- **Administration.** An admin can disable a user (all sessions and devices
  revoked at once), reset their TOTP (a new enrolment on next login) and
  change roles. The last active admin cannot be disabled or demoted.
- **Web:** an opaque session id in an `HttpOnly; Secure; SameSite=Strict`
  cookie (`Secure` dropped only for `http://localhost` development). Sessions
  idle out after 30 minutes and expire after 12 hours. Server-side session rows
  can be revoked.
- **Mobile:** `POST /api/auth/token` exchanges password + TOTP for a 15-minute
  access token and a rotating refresh token bound to a named device. Refresh
  tokens are stored hashed, rotate on every use, expire after 90 days of
  inactivity and are revoked together if a used token is replayed.
- Every route except `/api/health` and the auth routes requires a session or a
  bearer token, enforced by one FastAPI dependency on all routers. A second
  dependency checks the role, and every query on account data goes through one
  helper that filters by `account_access`, so a route cannot forget it.
- Sensitive actions (changing provider keys, linking a bank, deleting data,
  rotating keys) need a TOTP check from the last five minutes.
- The `Origin` allowlist stays for cookie-authenticated mutations as CSRF
  protection; bearer requests do not need it.
- An `auth_event` table records logins, failures, token refreshes and
  revocations; Réglages → Sécurité lists sessions and devices with **Révoquer**.
- After five failed logins in 15 minutes the account waits 15 minutes; the edge
  rate limit applies first.

### Data protection

Three layers, so that a copy of the database alone (a stolen dump, volume or
backup) does not reveal who the owner banks with or how they spend:

1. **Encrypted storage:** the PostgreSQL data directory sits on an encrypted
   disk or volume (LUKS), and backups are encrypted (`age` or `restic`).
2. **Application-level column encryption** for sensitive text, done in the
   backend before anything reaches PostgreSQL:
   - Encrypted columns: full IBANs and account numbers, counterparty names,
     movement labels and descriptions, payment references, Enable Banking
     session ids, the TOTP seed and recovery codes, provider API keys (already
     encrypted today), and free-text notes.
   - Algorithm: AES-256-GCM through `cryptography`, with a random nonce per
     value and the table and column name as associated data, so a value cannot
     be moved to another column. Values are stored as
     `v1:<key id>:<nonce>:<ciphertext>`.
   - Keys: a new data key file `DATA_ENCRYPTION_KEY_FILE`, separate from the
     settings key, mounted like the other secrets and never stored in the
     database. Several key ids can be active, so a rotation command
     re-encrypts rows in the background and the old key is then removed.
   - Searching and de-duplication use a **blind index**: an HMAC-SHA256 of the
     normalised value with a third key (`DATA_INDEX_KEY_FILE`), stored next to
     the ciphertext. It lets the importer find duplicates and the app group
     movements by counterparty without decrypting the table.
   - A SQLAlchemy `EncryptedText` column type does this transparently; the
     MCP server and the collector load the same keys.
3. **Clear columns, on purpose:** dates, amounts, currencies, account and
   instrument ids, ISINs, units and NAVs stay in clear, because totals,
   performance and signals filter and add them in SQL. They say little
   without the encrypted labels and IBANs. Masked IBANs (`FR76 •••• 1184`)
   are kept in clear for display.

Provider API keys and the Enable Banking private key may also be entered by an
admin in the app, write-only and encrypted with the data key; a mounted file
still takes precedence (ADR 0023). The data, index and settings keys stay
file-only.

Logs never contain IBANs, amounts with counterparties, tokens or cookies.
- Logs never contain IBANs, amounts with counterparties, tokens or cookies.
- Security headers on the frontend: CSP `default-src 'self'`, `frame-ancestors
  'none'`, `Referrer-Policy: no-referrer`.

## Alternatives considered

- **Basic auth at the edge nginx only:** simple, but no 2FA, no per-device
  revocation, credentials on every request and poor mobile support. Rejected
  as the only layer; acceptable as a temporary gate before this ships.
- **Self-hosted identity provider (Authelia, Authentik, Keycloak) with OIDC:**
  strong, but one more service to run, patch and back up for one user.
  Deferred; the token design keeps OIDC possible later.
- **VPN only (WireGuard, Tailscale):** very safe, but the owner wants a public
  URL. Recommended as an option for an even smaller attack surface.
- **Passkeys (WebAuthn):** best phishing resistance; planned as a later
  addition beside TOTP.
- **PostgreSQL transparent data encryption:** not available in community
  PostgreSQL 16; forks (Percona `pg_tde`, EDB) would replace the official
  image, and the server would still hold the key. Rejected; disk encryption
  covers the same threat.
- **`pgcrypto` in SQL:** the key would travel in queries and could land in
  PostgreSQL logs. Rejected in favour of encryption in the backend.
- **Encrypting every column:** amounts and dates in ciphertext would move all
  totals and filters into Python and make the database opaque to backups
  checks and migrations, for little gain. Rejected.

## Consequences

- The app can be reached from outside without exposing data to anyone else.
- Every frontend call and every browser test needs a session; Playwright
  fixtures mock the auth routes.
- The MCP server keeps reading the database directly and needs no login,
  because it is local.

## Risks

- A lost TOTP device locks a user out: recovery codes are shown at enrolment,
  an admin can reset another user's TOTP, and the setup command can reset an
  admin from the host.
- A missing access filter would leak one user's accounts to another: one
  shared query helper and a test per route with two users guard against it.
- A misconfigured `TRUSTED_PROXIES` lets clients spoof their address.
- Losing the data key makes encrypted columns unreadable: back up the three
  key files separately from the database, and test a restore with them.
- Exposure brings scans and brute force: keep the edge patched and the rate
  limits on.

## Migration or rollout plan

1. Ship authentication while the app is still private; create the first
   admin, then invite other users.
2. Add the edge nginx configuration and certificate; check headers and limits.
3. Only then open the port on the router, and link banks (ADR 0020).

## Validation plan

- Tests: every router rejects an anonymous request (one test walks all routes).
- Token rotation, replay revocation, idle and absolute expiry tests.
- An external check of the public URL (TLS grade, headers, `/api/docs` hidden).

## Related code

`app/backend/src/main.py`, `api/settings.py` (`require_same_origin`), new
`auth/` package, `app/frontend/src/api.ts`, `app/frontend/nginx.conf`,
`deploy/helm/`, `docs/operations/external-access.md`.

## Related issues or pull requests

None yet.

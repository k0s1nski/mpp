# Target architecture (proposed, 2026-12-19)

This document describes where the app is heading. It is a proposal: the
current, implemented design stays in [overview.md](overview.md). Decisions:
[ADR 0020](../adr/0020-bank-aggregation-and-statement-imports.md) (bank
aggregation and imports), [ADR 0021](../adr/0021-authentication-and-external-exposure.md)
(authentication and exposure), [ADR 0022](../adr/0022-android-client-and-versioned-api.md)
(Android client and versioned API). Planned tables: [database.md](database.md).

## Goal

One private place for all of the owner's money (BNP Paribas, Revolut, Trade
Republic, Amundi), reachable securely from outside the home network on the web
and on Android, keeping today's portfolio accounting and signals.

## Overview

```mermaid
flowchart LR
  subgraph Clients
    W[Browser / PWA]
    A[Android app, phase 2]
    C[Claude Desktop, local]
  end
  subgraph Home network
    E[Edge nginx<br/>Let's Encrypt, HSTS, rate limits]
    F[Frontend nginx :8080<br/>React dashboard]
    B[Backend FastAPI :8000<br/>auth, /api/v1]
    J[Collector job<br/>daily 18:30 Paris]
    P[(PostgreSQL 16<br/>encrypted disk)]
    M[MCP server, stdio, read-only]
    K[Backups<br/>encrypted, off-site]
  end
  subgraph External
    EB[Enable Banking<br/>BNP Paribas, Revolut]
    Y[Yahoo Finance, Google News RSS]
    L[LLM provider<br/>OpenAI, Mistral or Ollama]
  end
  W -- HTTPS --> E
  A -- HTTPS + bearer token --> E
  E -- HTTP --> F --> B --> P
  J --> P
  J --> EB
  J --> Y
  J --> L
  B -- consent redirect --> EB
  C --> M --> P
  P --> K
  U[Trade Republic CSV<br/>Amundi .xlsb x2] -. upload .-> W
```

## Components

| Component | Change from today |
|---|---|
| Edge nginx | New, owned by the owner: TLS with Let's Encrypt, HSTS, rate limits on `/api/auth/`, hides `/api/docs`. Sample config in `docs/operations/external-access.md`. |
| Frontend nginx | Unchanged role; adds CSP and security headers, PWA manifest and service worker (app shell only). |
| Backend | Adds `auth/` (users and roles, invitations, sessions, device tokens, TOTP), `/api/v1` prefix, import routes, banking routes (`/api/v1/banking/connect`, `/callback`, `/connections`). |
| Collector | New `banks` stage before `signals`: Enable Banking balances and transactions; consent expiry check. |
| PostgreSQL | Only production database; new tables from ADR 0020 and ADR 0021. |
| MCP server | Unchanged, local only; gains read tools for accounts and cash. |
| Android | PWA, then a Kotlin/Compose app linked by hardware keys through a mutual-TLS gateway (ADR 0031). |

## Data sources

| Institution | Mechanism | Frequency | Data |
|---|---|---|---|
| BNP Paribas | Enable Banking (PSD2) | Daily + on demand | Balances, transactions |
| Revolut | Enable Banking (PSD2) | Daily + on demand | Balances, transactions |
| Trade Republic | CSV export upload | When the owner imports | Trades, dividends, cash movements, CTO and PEA |
| Amundi | `.xlsb` operations history + positions upload | After each statement | Payments, intéressement, reinvested dividends, switches; units, NAV, unlock dates by plan and fund |
| Markets | Yahoo Finance, Google News RSS | Daily | Unchanged |

## Storage evaluation

**Keep PostgreSQL 16 as the single production database.** The data volume is
tiny (a few thousand rows a year), so no time-series or document store is
needed. PostgreSQL gives transactions for all-or-nothing imports, `NUMERIC`
for money, unique constraints for idempotent imports and mature backup tools.
SQLite stays for tests and quick local runs only.

| Topic | Decision |
|---|---|
| Money | `NUMERIC`, decimal strings in JSON (unchanged). |
| Idempotency | Unique `(account_id, source, external_id)` on `transaction` and `cash_movement`; `import_batch` keeps the file hash. |
| Raw files | Not kept: the import journal keeps the file name (encrypted), size and hash (ADR 0024, owner's choice). |
| History | Import journal with per-row issues and revert; `job_execution`, `job_run` and `bank_sync_run` per run (ADR 0024). |
| Minimisation | Own IBANs encrypted, masked for display; counterparty IBANs not stored. |
| Secrets | Fernet-encrypted columns (provider keys, bank session ids, TOTP seed) with the key outside the database (ADR 0012). |
| At rest | Host disk encryption (LUKS) or an encrypted volume for the PostgreSQL data directory. |
| Column encryption | AES-256-GCM in the backend for IBANs, counterparties, labels, references, notes, bank session ids, TOTP seed and API keys, with a data key outside the database (`DATA_ENCRYPTION_KEY_FILE`) and rotation by key id (ADR 0021). Blind HMAC index (`DATA_INDEX_KEY_FILE`) for duplicates and grouping. Dates, amounts, ISINs and units stay clear for SQL totals. |
| Backups | Nightly `pg_dump` encrypted with `age` or `restic`, copied off the host; the settings, data and index keys and the `age` key backed up separately; a restore test each quarter. |
| Groupings | Owner-defined `asset_group` per account and pocket (see `database.md`); totals and allocation are computed per group, never from hard-coded account kinds. |
| Retention | Bank movements kept indefinitely (owner's history); `auth_event` kept 12 months; import journal kept with its rows; `job_execution`, `job_run` and `bank_sync_run` 24 months. |
| Migrations | Still Alembic at API startup (ADR 0015); one revision per ADR step. |

## Security summary

| Threat | Control |
|---|---|
| Anyone on the internet reads the data | Login on every route (password + TOTP for every user), sessions and device tokens (ADR 0021). |
| One user sees another's accounts | Roles (`admin`, `member`, `viewer`), explicit sharing per account (`account_access`), one query helper that filters every account read. |
| Brute force | Edge `limit_req`, account lockout, `auth_event` audit. |
| Session theft (web) | `HttpOnly; Secure; SameSite=Strict` cookie, idle and absolute expiry, CSRF Origin check. |
| Stolen phone | Keys that never leave the phone, a biometric check per unlock, 15-minute tokens tied to its certificate, revoke it from Réglages (ADR 0031). |
| Database or backup leak | Encrypted disk and backups; sensitive columns encrypted in the backend with keys kept outside the database; masked IBANs for display. |
| Leaked API keys or bank sessions | Never returned by the API or logged; rotate with the existing key-rotation command. |
| Personal sample files in git | `/samples/` ignored by git; parser tests use anonymised fixtures. |
| LLM sees bank data | Only portfolio inputs go to the LLM, as today; bank movements are never sent to a hosted model. |
| Third-party outage | Each source fails on its own stage (`job_run`); stored data stays usable. |

## Phases

1. **Authentication and edge** (ADR 0021): users, roles, invitations, TOTP, sessions, tokens,
   edge nginx sample, security headers. Then open the public URL.
2. **Imports** (ADR 0020 steps 1–2): account kinds including PEA, Trade
   Republic CSV, Amundi operations history and positions, multi-fund
   employee savings.
3. **Bank aggregation** (ADR 0020 step 3): Enable Banking for BNP Paribas and
   Revolut, cash views, consent reminders.
4. **Mobile** (ADR 0022): `/api/v1`, OpenAPI contract, PWA; native app only if
   needed.
5. **Backups**: encrypted nightly dumps and a restore test (can start any time,
   required before phase 3).

UI and runtime settings: see ADR 0023 (Océan look in light and dark, admin screen with write-only encrypted secrets).

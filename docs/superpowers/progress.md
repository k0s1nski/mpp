# Implementation progress: aggregation, security, mobile, Océan

Working journal for `docs/superpowers/plans/2026-12-19-aggregation-security-mobile.md`.
Update it at the end of every task: tick the task, add the commit, write the
next action. Read it first when resuming work.

- Branches: one per phase, each with its own PR (owner reviews and merges).
  Design PR #5 merged. Phase 1: `feature/phase-1-auth-encryption`, which also
  carries Task 17 (Océan theme) because Task 5 builds its screens on it.
  Task 18: `feature/phase-6-admin-settings`, stacked on Phase 1.
- Execution: native, task by task with TDD (superpowers:executing-plans),
  then one whole-branch review (superpowers:requesting-code-review)
- Never commit `samples/`, `secrets/`, `.gitignore` or
  `deploy/helm/trading-back/values.yaml` changes made by the owner
- Design reference: canvas "Nouveau design mpp", section Océan (ADR 0023)

## Next action

Phase 2 merged (PR #8). Phase 3 (Tasks 11–13) done on `feature/phase-3-enable-banking`, PR open for review. Next: Phase 4 (Task 14, `/api/v1`).

## Phases and tasks

| # | Task | ADR | Depends on | Status | Commit |
|---|---|---|---|---|---|
| **Phase 1** | **Authentication and column encryption** | 0021 | | | |
| 1 | Data encryption (`EncryptedText`) and blind index | 0021 | | done | 2e4b560 |
| 2 | Users, sessions, devices, audit tables | 0021 | 1 | done | see journal |
| 3 | Admin setup, invitations, login service, TOTP | 0021 | 2 | done | see journal |
| 4 | Web sessions, mobile tokens, global auth dependency | 0021 | 3 | done | see journal |
| 5 | Login, invitation, TOTP enrolment, users screens, security headers | 0021 | 4, 17 | done | see journal |
| 6 | Edge nginx sample and docs | 0021 | 4 | done | see journal |
| **Phase 2** | **File imports** | 0020, 0024 | 1–4 | | |
| 7 | Accounts, institutions, import journal (`import_batch`, `import_issue`) | 0020, 0024 | 4 | done | be42043 |
| 7b | Owner-defined groupings and pockets | 0020 | 7 | done | 590015e |
| 8 | Trade Republic CSV parser | 0020 | 7 | done | 029c109 |
| 9 | Amundi operations and positions parsers, opening positions | 0020 | 7 | done | e0e7a58 |
| 10 | Import API and Importer screen | 0020 | 8, 9, 17 | done | see journal |
| **Phase 3** | **Enable Banking** | 0020, 0024 | 7 | | |
| 11 | Banking tables and Enable Banking client | 0020 | 7, 18 | done | e94aa00 |
| 12 | Consent flow, `banks` stage, `job_execution`, `bank_sync_run` | 0020, 0024 | 11 | done | f43d40a |
| 13 | Comptes and Opérations screens | 0020 | 12, 17 | done | see journal |
| **Phase 4** | **Versioned API and PWA** | 0022 | 4 | | |
| 14 | `/api/v1` and OpenAPI contract | 0022 | 4 | todo | |
| 15 | PWA | 0022 | 14, 17 | todo | |
| **Phase 5** | **Encrypted backups** | 0021 | 1 | | |
| 16 | Backup job and restore drill | 0021 | 1 | todo | |
| **Phase 6** | **Océan design and admin settings** | 0023 | | | |
| 17 | Océan theme layer, light and dark | 0023 | | done | see journal (Phase 1 branch) |
| 18 | Admin settings screen, write-only secrets | 0023 | 4 | done | fb9c856 |
| **Phase 7** | **History** | 0024 | | | |
| 19 | Import journal screens, revert, run history | 0024 | 10, 12 | todo | |

Suggested order: 1 → 2 → 3 → 4 → 17 → 5 → 6 → 18 → 7 → 7b → 8 → 9 → 10 →
11 → 12 → 13 → 19 → 14 → 15 → 16. Task 17 moves early so every new screen is
built once, directly in the Océan look.

## Decisions log

| Date | Decision | Where |
|---|---|---|
| 2026-12-19 | Enable Banking in restricted mode; Trade Republic and Amundi by file import | ADR 0020 |
| 2026-12-19 | Built-in auth, mandatory TOTP, roles admin/member/viewer, per-account sharing | ADR 0021 |
| 2026-12-19 | AES-256-GCM column encryption, blind index, keys in files | ADR 0021 |
| 2026-12-19 | Owner-defined groupings and manual pockets | ADR 0020 |
| 2026-12-19 | Android: `/api/v1` and PWA first | ADR 0022 |
| 2026-12-19 | Océan look, light and dark; admin settings; AI and Enable Banking keys entered in app, write-only, encrypted, file overrides | ADR 0023 |
| 2026-12-19 | Import and run history; raw import files not kept (hash only) | ADR 0024 |

## Journal

- 2026-12-19: ADRs 0020–0024, database design, plan and Océan mock-ups done.
  Commits on the branch: 132ea0f, 6108268, 892655f, a28aed3, 2249fae.
- 2026-12-19: PR #5 merged. Task 1 done (2e4b560): `security.crypto`, `EncryptedText`,
  `rotate_rows`, key files in Compose, Helm and README. Key paths read from env lazily.
- 2026-12-19: Task 2 done: `models/auth.py` (six tables), revision `20261219_0002`,
  `transaction.note` encrypted (upgrade encrypts, downgrade decrypts).
- 2026-12-19: Task 3 done: `auth` package (Argon2id, TOTP, recovery codes, lockout,
  invitations, roles), `make setup-admin`. Added `app_user.totp_enrolled_at`.
- 2026-12-19: Task 4 done: `/api/auth/*`, `/api/users`, account sharing, every route behind
  `require_user`, data filtered by `account_scope`. Revision `20261219_0003` (account owners, sharing).
- 2026-12-19: Task 17 done: `theme/ocean.css`, `useTheme`, Réglages › Apparence,
  `PATCH /api/auth/me`; axe contrast check on Accueil in both themes.
- 2026-12-19: Task 5 done: Connexion, invitation and TOTP enrolment (local QR code), Réglages ›
  Utilisateurs and Sécurité, sensitive-action code prompt, viewer read-only UI, nginx security headers.
- 2026-12-19: Task 6 done: `deploy/edge-nginx/` (validated with `nginx -t`), README first login,
  ADR 0021 accepted, frontend nginx keeps the edge's `X-Forwarded-Proto` (Compose and Helm).
- 2026-12-19: Phase 2 Tasks 7–10 done: account kinds and import journal (0005), groupings and
  pockets (0006), Trade Republic CSV and Amundi parsers, `/api/imports` preview/confirm/discard
  and the Importer screen. The file is read in memory only; confirm re-sends it and the hash must
  match. Amundi opening positions are one `amundi_opening` row per fund and unlock date, re-sized
  on each import and dated the day before the first operation.
- 2026-12-19: Phase 3 Tasks 11–13 done: Enable Banking client (RS256 JWT, pagination, codes only,
  httpx URL logging silenced), banking tables (0007), job executions and bank sync runs plus seeded
  institutions (0008), consent flow with a public one-time-state callback, `banks` stage first in the
  daily run, Réglages › Banques (public address, app id, write-only PEM), Comptes and Mouvements pages.
- 2026-12-19: Fix PR #10: Enable Banking 403 reported as a configuration problem (`access_refused`),
  bank list read from Enable Banking `/aspsps` per country.
- 2026-12-19: Phase 4 Tasks 14–15 done: every route also under `/api/v1` (path-rewriting middleware),
  contract `docs/api/openapi-v1.json` (`make openapi`, `make openapi-check` in CI); installable PWA
  (manifest, Océan icons, `/sw.js` caching the app shell only, never `/api`). ADR 0022 accepted.
- 2026-12-19: Phase 5 Task 16 done: backup image (`deploy/backup/`, postgres 16 client + age 1.2.1
  pinned by SHA-256), `make compose-backup` / `make compose-restore-check`, Helm backup CronJob
  (opt-in, public keys only), `docs/operations/backup.md`. Drill on Compose: backup, restore into a
  scratch database, 33 tables with matching row counts; a deleted row is reported; full restore OK.
- 2026-12-19: Task 19 done: `/api/imports` list/detail/revert (blocked when a later sale needs the
  units), `/api/runs` (admins), `purge` stage (24 months), Historique under Importer and Journal des
  exécutions in Réglages. ADR 0024 implemented. Next: final whole-branch review.
- 2026-12-19: ADR 0025 done (owner asked for proposals 1 to 8): scheduler in the API with catch-up
  (collection 18:45, banks 07:00 and 13:00), one background queue, refresh after imports, transactions,
  rules and bank consents, Accueil « À faire » with data freshness, Web Push (own VAPID + aes128gcm),
  import auto-detection with remembered accounts, spending categories with learned rules, daily
  backup without cron, Compose restart policies. Revision `20261219_0010`. Item 7 came with PR #17.
- 2026-12-19: ADR 0026 (owner asked for aggressive CI security): `security.yml` (Trivy repo + images, Gitleaks,
  CodeQL, Bandit, pip-audit, npm audit, zizmor, actionlint, dependency review), `quality.yml` (SonarQube Cloud,
  needs `SONAR_TOKEN`), `scorecard.yml`, signed images with SBOM/provenance, actions and images pinned, Dependabot.
  Fixed first findings: Vite RCE, anyio, urllib3, soupsieve, RSS via defusedxml, nginx 1.31, image users.
- 2026-12-20: ADR 0027 (owner: "Ajoute toutes les fonctionnalités en priorité haute" from the functional review):
  dividends and passive income (`/api/income`), fees paid and fund ongoing charges (`/api/fees`, TER per fund),
  target allocation per grouping with rebalancing and contribution split (`/api/portfolio/allocation`), monthly
  report (`/api/reports/monthly`, monthly push without figures). Tabs Revenus et frais and Bilan. Revision `20261220_0011`.
- 2026-12-20: ADR 0028 phase 1 (owner asked for a conversational agent; validated the proposal with: bank labels never
  sent, a model per usage set in the app, phase 2 actions as listed, 30-day retention set in the app): read tools over
  the existing services under the caller's scope, direct tool calling, number guard with one retry, encrypted
  conversations purged after `ASSISTANT_RETENTION_DAYS`, `/api/assistant/*` with server-sent events, page Assistant,
  `LLM_MODEL_ASSISTANT/EXPLANATIONS/NEWS`. Revision `20261220_0012`. Next: phase 2 (actions with confirmation).
- 2026-12-20: ADR 0028 phase 2: action tools that only propose (`assistant_action`, 10 minutes, encrypted), a card per
  proposal under the answer, Confirmer runs the same route function with the caller's scope (claimed once), Annuler.
  Transaction, filing movements, fund NAV, holding levels, grouping target (admins), collection. Revision `20261220_0013`.
- 2026-12-26: ADR 0029 lot 1 (owner chose "Les quatre lots à la suite" after a review of every screen): evolution of
  each account and of the net worth (`/api/accounts/history`), typed balances recorded (revision `20261226_0014`),
  Comptes reworked (« Ajouter un compte », account detail, Synchroniser, Délier). Next: lot 2 (Accueil and menu).
- 2026-12-26: PR #32 (lot 1) merged. ADR 0029 lot 2: Accueil on the net worth, Placements page (`#/portfolio`) with
  Opérations, Revenus et frais and Actualités as sections, five menu entries, « Ajouter » menu, one to-do list, holding
  chart with periods, trades and average cost. No migration. Next: lot 3 (Budget and Bilan).
- 2026-12-26: PR #33 (lot 2) merged. ADR 0029 lot 3 = ADR 0030: Budget with search, comparison, twelve-month chart,
  limits per category (revision `20261226_0015`), recurring payments, yearly Bilan, CSV exports. Next: lot 4 (finishing touches).
- 2026-12-26: PR #34 (lot 3) merged. ADR 0029 lot 4: French dates, one look for fields, tables as cards on phones,
  Réglages in five parts, shorter import, news by holding, amount of trades. No migration. The redesign is complete.
- 2026-12-26: `deploy/` reduced to the Helm chart (owner's request): chart moved from `deploy/helm/trading-back/` to
  `deploy/helm/` (chart and resource names unchanged), standalone CronJob removed, edge nginx sample moved to
  `docs/operations/external-access.md`. Default image tags moved from `sha-4cdcc29` (before the login) to `sha-9b40db3`.
- 2026-12-26: ADR 0031 (owner: a real Android app, phones accepted only from the internal address, fail2ban with alerts,
  "un véritable bunker"; chose access from everywhere through the encrypted tunnel). Lot 1: device authority, pairing,
  unlock, gate, bans (revision `20261226_0016`), gateway in the chart, Réglages, attack tests against a real nginx
  (`tests/test_gateway_nginx.py`). `/api/auth/token` and `/refresh` removed. Next: lot 2, the app in `app/android/`.
- 2026-12-26: PR #37 (ADR 0031 lot 1) merged. ADR 0032 (owner: cert-manager and an internal authority for the home
  domain, installed on their devices): chart `deploy/authority`, HTTPS on the gateway's internal address, `/autorite.crt`,
  `docs/operations/internal-https.md`. Next: ADR 0031 lot 2, the app in `app/android/`.
- 2026-12-26: ADR 0031 lot 2: the Android app in `app/android/` (pairing, fingerprint, net worth, accounts, holdings,
  movements, alerts), checksums of every build dependency, tests on virtual phones, signed releases by
  `.github/workflows/android.yml` (needs the owner's key in the `android-release` environment).
- 2026-12-26: PRs #38 and #39 merged. Default image tags moved from `sha-9b40db3` to `sha-983ae16`, which brings
  revision `20261226_0016` (phones and bans). Next: turn the gateway on in the owner's cluster.

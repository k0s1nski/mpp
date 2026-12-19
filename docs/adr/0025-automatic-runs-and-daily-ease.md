# ADR 0025: Run everything on its own and remove daily chores

- Status: accepted (owner, 2026-12-19: "Applique les propositions de 1 à 8"), implemented
- Related: ADR 0011 and 0016 (background tasks), ADR 0015 (only the API migrates),
  ADR 0020 (imports, Enable Banking), ADR 0022 (PWA), ADR 0023 (write-only secrets),
  ADR 0024 (run history)

## Context

The owner had to start the collector by hand (`docker compose --profile
collector run`), schedule backups with a host cron, wait until the next run to
see the prices of shares bought through an import, find expiring bank consents
on the Comptes page, pick the import format and the accounts at every import,
type fund values, and read bank movements without any grouping.

## Decision

1. **Built-in scheduler** (`jobs/scheduler.py`). The API process runs the daily
   collection at `COLLECTION_TIME` (18:45, `SCHEDULER_TIMEZONE` Europe/Paris)
   and a banks-only run (`job_execution.job = bank_sync`) at `BANK_SYNC_TIMES`
   (07:00 and 13:00; PSD2 allows four unattended reads a day, the evening run
   is the third). `SCHEDULER_ENABLED=false` turns it off. Compose and the Helm
   chart enable it; the Helm collector CronJob is now off by default. Compose
   services restart `unless-stopped`.
2. **Catch-up and freshness.** Every minute the scheduler compares the latest
   slot with the latest `job_execution` of that job, so a slot missed while the
   server was off runs at the next start, and a run made elsewhere (CronJob,
   Compose collector, the "Actualiser" button) counts for its slot. Runs left
   `running` for more than 6 hours by a stopped process are marked failed at
   start-up. `GET /api/todo` returns `freshness` (last full collection, latest
   close, `stale` after 30 hours, `running`).
3. **One background queue** (`jobs/background.py`): the manual run, the
   scheduler and the automatic refreshes share one worker; a job with the same
   key that is waiting or running is not queued twice. After an import, a new,
   changed or deleted transaction: prices, benchmark and signals for those
   instruments (a full run, news and explanation included, for an instrument
   never collected). After saving levels: signals. After a bank consent: the
   banks stage, so balances and 89 days of movements arrive at once.
4. **To-do list on Accueil** (`GET /api/todo`): bank access expired or ending
   within 14 days, a source imported before but not for 30 days, a fund without
   value, a share without a close, a signal in a buy or sell zone, and for
   admins a failed or late collection. Items carry a code, words, a link, no
   amount. The home page polls it while a background run works and reloads the
   figures when it ends.
5. **Notifications** (Web Push, `services/webpush.py`, `services/notifications.py`,
   `/api/push/*`). No third-party library or service: VAPID (RFC 8292, ES256
   with PyJWT) and aes128gcm (RFC 8291) with `cryptography`. The VAPID private
   key is created on first use and kept as the write-only setting
   `WEB_PUSH_VAPID_PRIVATE_KEY` (encrypted with the data key, rotated with the
   others, never shown). Subscriptions keep the endpoint and keys encrypted with
   a blind index of the endpoint. After each scheduled run: a signal entering a
   buy or sell zone (holders only), a consent at 14, 7, 3 and 1 days and when
   expired (its owner, else admins), a failed collection and the weekly digest
   (admins). `notification_sent` sends each once per user. Texts name an
   instrument or a bank, never an amount; the service worker opens only pages of
   this origin.
6. **Import without settings.** `source` defaults to `auto`: a workbook is
   Amundi operations or positions by its columns, anything else the Trade
   Republic CSV (`unknown_format` otherwise); "Mes avoirs" without a date is
   dated today and the page lets the owner change it. `import_batch.mapping`
   keeps the account chosen per line type; the next import of that source by
   the same user suggests it, and `ready` says that one click confirms. The page
   previews as soon as a file is chosen.
7. **Fund values from Amundi files** were added separately (revision
   `20261219_0009`, fund NAVs recorded at import).
8. **Spending categories** (`services/categories.py`). Fifteen seeded categories
   (`category.seed_key`; savings and own transfers are `is_transfer`, left out
   of spending). On arrival a movement is filed by, in order: a learned rule of
   the account owner (`category_rule`: blind index of the counterparty, or of
   the label without dates and numbers), the card merchant code, keywords of the
   label. `category_source` is `auto`, `rule` or `user`; a hand choice is never
   overwritten. `PATCH /api/cash-movements/{id}` files one movement and, by
   default, learns the rule and files the owner's similar movements.
   `GET /api/cash-movements/summary?month=` gives income, spending and amounts
   per category; Mouvements shows the month's budget.
9. **Backups without cron.** The backup image runs `backup-scheduler.sh` with
   `restart: unless-stopped`: one backup a day after `BACKUP_HOUR` (3), or at
   once when the last one is older than 26 hours. It starts with `docker compose
   up -d` when `.env` holds `COMPOSE_PROFILES=backup`.

Revision `20261219_0010` adds `push_subscription`, `notification_sent`,
`category_rule`, `category.seed_key`/`position` with the seeds,
`cash_movement.category_source` and `import_batch.mapping`.

## Consequences

- With several API replicas, run the scheduler on one only (Helm keeps one
  replica by default); the run history still prevents most duplicates.
- The API process does the daily work, so it needs the same memory as the
  collector had (Helm defaults unchanged; raise `backend.resources` if needed).
- Push needs HTTPS (the edge nginx of ADR 0021) and the installed PWA on
  iPhone. Endpoints point at Google, Mozilla or Apple push services; they see
  only ciphertext and the timing.
- Keyword rules are French-bank oriented and will misfile some movements; one
  correction teaches a rule for that counterparty.

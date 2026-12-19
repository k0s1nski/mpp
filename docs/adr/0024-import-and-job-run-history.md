# ADR 0024: Keep a history of imports and job runs

- Status: accepted (owner, 2026-12-19), implemented (`api/history.py`, `services/import_history.py`, `purge` stage)
- Related: ADR 0011 (collection task API), ADR 0017 (`job_run` stages),
  ADR 0020 (imports, Enable Banking), ADR 0021 (encryption, audit)

## Context

The owner wants to keep a trace of every import and every batch run: what was
imported, by whom, what it created or skipped, and what each collector run
did, bank by bank. Today `import_batch` only keeps counts, `job_run` keeps one
row per stage with a free-form `detail` and is purged after 90 days, and the
imported file is deleted after parsing.

## Decision

### Imports

- `import_batch` becomes the import journal: who (`user_id`), which source and
  accounts, file name (🔒), size and SHA-256, the period covered by the file,
  status (`previewed`, `confirmed`, `discarded`, `failed`, `reverted`), counts
  per outcome (created, duplicate, ignored, to review, error), duration, and
  the confirm or revert time and user.
- Each row an import creates (`transaction`, `cash_movement`,
  `employee_savings_position`, `balance_snapshot`) keeps `import_batch_id`.
  This shows where any row came from and allows **reverting an import**: the
  rows of that batch are removed when no later row depends on them (a later
  sale using the bought units blocks the revert and says why).
- `import_issue` lists per-row findings (row number, code, severity, resolved
  flag and who resolved it). Messages use codes and row numbers only; the
  values they refer to stay in the encrypted ledger.
- Raw files are **not kept** (owner's choice): only the file name (🔒), size
  and SHA-256 stay in the journal. Re-reading an import after a parser fix
  needs the owner to supply the export again; the hash then confirms it is
  the same file.

### Job runs

- New `job_execution`: one row per run of the collector or of a manual task,
  with trigger (`schedule`, `manual`, `api`), the user for manual runs, start,
  end, status (`running`, `success`, `partial`, `failed`) and a summary.
- `job_run` stays one row per stage and gains `execution_id`, counts
  (`items_ok`, `items_failed`) and an `error_code`.
- New `bank_sync_run`: one row per bank connection per run, with accounts
  updated, new and duplicate movements, the balance date, the Enable Banking
  HTTP status and error code, and the consent days left.
- Errors keep codes and provider status codes; never tokens, IBANs, labels or
  amounts with counterparties.

### Retention

- Import journal and issues: kept as long as the rows they created.
- `job_execution`, `job_run`, `bank_sync_run`: 24 months (was 90 days for
  `job_run`), purged by the collector's last stage.

### Screens

- Imports › Historique: list of imports with outcome counts, filters by source
  and status, detail with issues and "Annuler l'import".
- Réglages › Administration › Journal des exécutions: runs with stages, bank
  syncs and errors; a failed stage links to its error.

## Consequences

- More rows, but small: a run or an import is a few rows.
- Reverting needs every created row to carry `import_batch_id`, enforced by a
  test on each importer.

## Alternatives considered

- **Logs only:** easy, but not queryable from the app, rotated, and must not
  hold personal values. Rejected as the only trace.
- **Raw files kept, encrypted with the data key:** would allow re-reading an
  import after a parser fix. Rejected by the owner to keep less personal data
  at rest.
- **Raw files kept in clear on disk:** rejected.

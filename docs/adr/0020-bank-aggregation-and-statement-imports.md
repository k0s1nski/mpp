# ADR 0020: Aggregate bank accounts with Enable Banking and broker statement imports

- Title: Aggregate bank accounts with Enable Banking and broker statement imports
- Status: accepted (2026-12-19; implemented in Phases 2 and 3)
- Date: 2026-12-19
- Revisits: ADR 0017 ("no broker import"), ADR 0007/0017 account model

## Context

The app tracks a Trade Republic compte-titres and an Amundi FCPE whose
transactions are typed by hand (ADR 0017). The owner now wants one place for
all their money: a BNP Paribas current account, Revolut, Trade Republic (CTO,
PEA and cash account) and Amundi employee savings (PEE, PEG, PERECO).

The owner chose Enable Banking, a licensed PSD2 account-information provider.
Its free "restricted" production mode is meant for individual non-commercial
use and only returns accounts the owner linked in its Control Panel. Findings
from the 2026-12-19 feasibility check and from the owner's sample files:

| Institution | Enable Banking (PSD2 AIS) | Best source |
|---|---|---|
| BNP Paribas | Supported (balances, transactions) | Enable Banking |
| Revolut | Supported, read-only | Enable Banking |
| Trade Republic | Cash account only, consent capped at 90 days; no securities | Official CSV export (app → Relevés → Export des transactions): securities and cash, ISIN, quantity, price, fee, tax, unique `transaction_id` |
| Amundi ESR | Not a payment account: no PSD2 API | Two `.xlsb` exports: the operations history (sheet `OpeJournal`, 6 years at most: date, label, plan, fund, NAV, units, gross amount, unlock date, type codes) and "Mes avoirs par échéance" (current units per plan, fund and unlock date) |

PSD2 constraints: consent lasts at most 180 days (90 for Trade Republic) and
then needs strong customer authentication again; banks allow about four
background fetches per day; many return only 90 days of history after the
first hour following consent.

## Problem

Ingest balances and movements from four institutions with three different
mechanisms, without double counting, without weakening the existing PMP
ledger, and while keeping data that is far more sensitive than share prices
(IBANs, card payments, counterparties).

## Decision

### Sources

1. **Enable Banking** for BNP Paribas and Revolut. A new collector stage
   `banks` runs before `signals` and fetches balances and new transactions
   once a day. A user-initiated refresh sends PSU headers so it does not count
   against the background quota.
2. **Trade Republic CSV import** for every Trade Republic account. It is richer
   than PSD2 (securities included), so Trade Republic is not linked through
   Enable Banking; this avoids two sources for one account.
3. **Amundi imports** from two `.xlsb` files:
   - The **operations history** (sheet `OpeJournal`, one row per plan, fund
     and unlock date) becomes `transaction` rows. The sample holds 201
     operations from 2021-04 to 2026-12 across PEE, PEG and PERECO and eight
     funds. Type codes map as follows: `SOUS` (voluntary payment `VVP`/`VVIND`,
     intéressement `INT`, participation `RSP`) → buy, with the source of funds
     kept; `OST/CAPIT` (reinvested dividends) → buy at zero cash cost, recorded
     as a reinvested dividend; `ARB` (switch), `OST/FUSFONDS` (fund merger),
     `OST/REAJUS` (adjustment) and `TRSF` (transfers, share sales) → paired
     sell and buy at the stated NAV, so the plan's cost basis moves with the
     units. Dates are Excel serial numbers; `31/12/2099` means "retirement"
     (PERECO). There is no unique id: the import key is a hash of date, plan,
     fund, unlock date, type and units.
   - The **positions snapshot** ("Mes avoirs par échéance") is used to check
     the history. The history only covers about six years, so older units are
     missing for the oldest holdings (in the owner's sample, some funds matched
     exactly and others did not). For each plan, fund
     and unlock date that differs, the import proposes an **opening position**
     dated the day before the first operation, with a cost the owner enters
     or leaves unknown. The snapshot's NAV is stored in `fund_nav`, and the
     owner confirms its date at import.

### Data model (one new Alembic revision)

- `account.kind` gains `current`, `savings` and `pea`; employee-savings
  accounts gain a `plan` (`pee`, `peg`, `pereco`). Each account gets
  `institution`, a masked IBAN for display and the full IBAN encrypted.
- Labels, descriptions, counterparty names and references in the tables
  below are encrypted columns with a blind index (ADR 0021).
- `asset_group`: groupings the owner defines (name, role `cash`, `savings`,
  `investment`, `retirement` or `other`, counted in net worth or not). Every
  account belongs to one group, defaulted from its kind and changeable in
  Réglages. "Liquidités" is just a seeded group, not a hard-coded rule:
  a Revolut pocket kept for a trip can sit in "Projets" while the main
  account stays in "Liquidités".
- Pockets: an account may have a `parent_account_id`. A pocket the bank
  exposes through PSD2 is a normal linked account; one it does not expose is
  added by hand with a manual balance that is subtracted from its parent, so
  totals never count it twice.
- `cash_movement` (account, booking date, value date, signed amount, currency,
  description, counterparty name, category, `source`, `external_id`): bank
  and card movements that are not securities trades. Unique on
  `(account_id, source, external_id)`.
- `transaction` keeps the securities ledger and gains `external_id`, with the
  same uniqueness rule, so re-importing a file is idempotent.
- `balance_snapshot` (account, date, amount, source) for reported balances,
  used to check computed balances.
- `bank_connection` (institution, Enable Banking session id encrypted with the
  data key of ADR 0021, `valid_until`, status, last success, last error).
- `import_batch` (source, file SHA-256, row counts, created, skipped, warnings,
  created_at). Raw files are not stored.
- `employee_savings_position` (account, fund instrument, unlock date or
  `retraite`, units, NAV, as-of date) for the Amundi snapshots, used to
  check the ledger built from the operations history.
- `transaction` gains `origin` for employee savings (voluntary payment,
  intéressement, participation, abondement, reinvested dividend).

### Trade Republic mapping

- `TRADING/BUY|SELL` → `transaction` buy/sell; `fee` and `tax` (French TTF)
  are added to the acquisition cost, as PMP requires.
- `DIVIDEND` → dividend with gross `amount` and withholding from `tax`.
- `DELIVERY/FREE_RECEIPT` pairs with opposite quantities on the same date and
  ISIN cancel out and are skipped; an unpaired delivery is a warning.
- `account_type` `DEFAULT` → CTO, `PEA` → PEA.
- Other `CASH` rows (interest, card, transfers, top-ups) → `cash_movement` of
  the Trade Republic cash account.
- Instruments are matched by ISIN (`symbol` column), then mapped to the Yahoo
  symbol through the existing search; unknown ISINs are listed for the owner.

### Import flow

Upload → parse → preview (new, duplicates, warnings, holdings check) →
confirm. Confirmation runs in one database transaction through the same
negative-quantity check as manual entry (`services/ledger.py`).

### Credentials

The Enable Banking application id is a setting; its PEM private key is a
secret file (`ENABLE_BANKING_PRIVATE_KEY_FILE`), mounted like the other
secrets and never returned by the API. The redirect URL is the public HTTPS
URL from ADR 0021 (`https://<domain>/api/banking/callback`).

## Alternatives considered

- Trade Republic through Enable Banking: cash only, 90-day consent, and no
  positions. Kept as a possible later addition for the cash account only.
- Unofficial Trade Republic API clients (for example `pytr`): need the
  owner's phone login and break without notice. Rejected.
- Parsing Trade Republic or Amundi PDF statements: the CSV supersedes the
  Trade Republic PDF (which only holds cash balances); Amundi PDFs may be
  added if they hold the missing operation history.
- Other aggregators (GoCardless Bank Account Data, Powens, Tink): no free
  personal tier comparable to Enable Banking's restricted mode, and Amundi
  remains out of PSD2 scope for all of them.

## Consequences

- The app becomes a personal finance aggregator; portfolio signals are one
  feature among others.
- The database now holds bank data. ADR 0021 makes authentication and
  encrypted backups mandatory before any external exposure.
- The owner must renew bank consent every 180 days; the dashboard warns 14
  days before `valid_until`.
- Imports are manual for Trade Republic and Amundi (a file every few weeks).

## Risks

- The Trade Republic CSV format is new (April 2026) and may change; the parser
  checks the header and refuses unknown columns or types rather than guessing.
  Known quirks: duplicated "corrected" dividends, missing fees on some rows.
- The Amundi files are Excel binaries built from a JSON feed; the parser reads
  the technical column names (`instNomFonds`, `instEchNombreDeParts`, …) of
  the `OpeJournal` sheet rather than the printed page, and refuses unknown
  type codes. Their layout may still change without notice.
- Enable Banking restricted mode terms may change.

## Migration or rollout plan

1. Account kinds, `external_id`, `import_batch`, Trade Republic CSV import.
   Done (Phase 2).
2. Amundi operations and snapshot imports, opening positions and multi-fund
   employee savings. Done (Phase 2): the operations journal and "Mes avoirs
   par échéance" are read from xlsb or xlsx with columns found by title; the
   snapshot holdings beyond the imported history become one opening
   `transfer_in` (`source = amundi_opening`) per fund and unlock date, dated
   the day before the first operation, with a cost the owner confirms. Cash
   rows of the Trade Republic export are counted as ignored until the cash
   tables of step 3 exist.
3. Enable Banking connection, `banks` stage and cash views, after ADR 0021
   authentication ships. Done (Phase 3): consent with a one-time hashed state
   on a public callback, accounts linked by IBAN blind index, a manual pocket
   of a linked parent taken over by name, Comptes (net worth by grouping,
   consent renewal banner) and Mouvements pages.

## Validation plan

- Parser tests on anonymised fixtures derived from the owner's samples
  (never the samples themselves, which stay out of git).
- Re-importing the same file creates nothing.
- Computed cash balances match `balance_snapshot` values.
- Enable Banking client tested against its sandbox; no live call in CI.

## Related code

`app/backend/src/models/schema.py`, `services/ledger.py`,
`services/accounting.py`, `jobs/daily_collection.py`, new `services/imports/`
and `services/banking/`, `app/frontend/src/pages/TransactionsPage.tsx`.

## Related issues or pull requests

PR #8 (Phase 2, imports); Phase 3 PR (`feature/phase-3-enable-banking`).

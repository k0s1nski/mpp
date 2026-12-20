# ADR 0027: Dividends, fees, target allocation and the monthly report

- Status: accepted (owner, 2026-12-20: "Ajoute toutes les fonctionnalités en priorité haute"), implemented
- Related: ADR 0020 (imports), ADR 0025 (notifications, spending categories), ADR 0026 (CI gates)

## Context

The functional review of 2026-12-19 compared the app with Finary, Snowball,
Ghostfolio, Wealthfolio, Copilot and Monarch. Four features rated "high
priority" were missing: passive income (dividends received and expected),
what the portfolio costs (fees paid and the hidden ongoing charges of funds),
a target allocation with rebalancing help, and a monthly report.

## Decision

All four are deterministic computations over rows already stored; no new
provider, no network call, no LLM text (so no number to guard).

1. **Dividends** (`services/income.py`, `GET /api/income?year=`). Every
   `dividend` transaction counts gross (`amount`), withholding (`tax`) and net;
   Amundi `buy` rows with origin `reinvested_dividend` count as reinvested
   income. The quantity held on the payment date (ledger replay) gives a
   per-share amount; the next 12 months are estimated as each payment of the
   last 12 months, one year later, times the quantity held today. Per holding:
   year, last 12 months, next 12 months, yield on cost (last 12 months ÷
   invested) and current yield (÷ value). Upcoming ex-dividend and payment
   dates come from `corporate_event`.
2. **Fees** (`services/fees.py`, `GET /api/fees?year=`). Paid: brokerage
   (`fees` of buys, sells and dividends), transaction tax (`tax` of buys and
   sells), withholding (`tax` of dividends), account fees (`fee`
   transactions) and bank fees (cash movements of kind `fee`), per account.
   Estimated: each fund's ongoing charges (`instrument.ongoing_charges_pct`,
   the TER from the fund's KID, entered by a member or admin with `PATCH
   /api/instruments/{id}`, 0–10 % with 4 decimals) times its current value,
   per year and over 10 years. Funds without a rate are listed as missing.
3. **Target allocation** (`services/allocation.py`, `GET
   /api/portfolio/allocation?contribution=&as_of=`). An admin sets
   `asset_group.target_pct` per grouping in Réglages › Regroupements (the sum
   cannot exceed 100 %, 422 otherwise). For each grouping counted in net
   worth: amount, current share, gap, the amount to add or remove to reach the
   target (with the contribution included), and how a new contribution splits:
   proportionally to what each grouping misses, never selling; what is left
   once every target is met is `unallocated`.
4. **Monthly report** (`services/monthly_report.py`, `GET
   /api/reports/monthly?month=YYYY-MM`, previous month by default). Net worth
   at the start and end of the month (manual balances are today's, flagged
   `manual_balances`), securities value, net contributions and market effect
   (change minus contributions), dividends, fees, bank income, spending,
   savings and savings rate (internal transfers left out, ADR 0025), top five
   spending categories, and the three best and worst held shares. After the
   first scheduled run of a month each user gets one push "Votre bilan de
   novembre 2026 est prêt" with a link to `#/report?mois=2026-11`; like the
   other notifications it carries no figure (lock screen).

Members and viewers see only their readable accounts (`account_scope`).
Revision `20261220_0011` adds `asset_group.target_pct` (numeric 5,2) and
`instrument.ongoing_charges_pct` (numeric 6,4), both nullable.

Frontend: tabs "Revenus et frais" (`#/income`) and "Bilan" (`#/report`,
printable), an "Allocation cible" panel at the bottom of Portefeuille, and a
"Cible" column in Réglages › Regroupements.

## Consequences

- The expected dividends are a simple projection (last year's payment, same
  date); a cut or a special dividend shows up only once paid.
- Ongoing charges depend on the owner typing the TER; until then the fees
  view says which funds are missing.
- The report's start-of-month net worth uses today's manual balances, so a
  pocket changed by hand during the month moves both ends equally.
- Not done: tax report (IFU), dividend calendar for shares not held, goals.

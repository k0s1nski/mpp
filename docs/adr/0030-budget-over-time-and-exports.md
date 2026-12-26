# ADR 0030: Budget over time, limits, yearly report and exports

- Status: accepted (owner, 2026-12-26: "Les quatre lots à la suite"); this is lot 3 of ADR 0029
- Related: ADR 0021 (encrypted labels), ADR 0025 (categories, notifications), ADR 0027 (monthly report)

## Context

Budget showed one month at a time. A movement could not be found without knowing its month, a
month with more than 200 movements was cut without a word, nothing said whether spending was
rising, and no figure could leave the application.

## Decision

- **Search** (`POST /api/cash-movements/search`): every word must be in the label, the
  counterparty or the amount, ignoring case and accents, over all months. Labels are encrypted, so
  rows are decrypted and matched in memory. It is a POST so that the words stay out of access logs;
  viewers may use it because it changes nothing.
- **Pages**: lists take `offset`, and the screen offers « Afficher la suite ».
- **Comparison**: the summary carries the month before. While the month is running, only the same
  first days of the month before count, or the start of a month would always look cheap.
- **Trend** (`GET /api/cash-movements/trend`): income and spending of the last twelve months.
- **Limits** (`category_limit`, `PUT /api/categories/{id}/limit`): one amount per user and category,
  each month, over all the accounts the user can read. Going over shows on Budget, in « À faire »
  and in one notification per category and month, which gives no amount. Transfers cannot have one.
- **Recurring payments** (`GET /api/cash-movements/recurring`): found on read, not stored. Three
  payments of a close amount to the same counterparty at a monthly or quarterly pace, or two a
  year apart. A payment that has not come back when due is left out.
- **Yearly report** (`GET /api/reports/yearly`): the monthly report over a year, up to today, plus
  its months. No generated text.
- **CSV** (`/api/cash-movements/export`, `/api/transactions/export`): semicolons, decimal commas,
  French dates and a UTF-8 mark, so that a French spreadsheet opens it directly. Text cells
  that start like a formula are neutralised. Responses are not cached.

## Alternatives considered

- **A blind index per word for search:** faster, but it leaks word frequencies and needs a
  backfill; one household's movements are few enough to decrypt.
- **Asking the language model for subscriptions:** labels are never sent to it (ADR 0028).
- **One limit shared by the household:** users do not all read the same accounts, so the same limit
  would be measured on different spending.

## Consequences

- Search and recurring payments cost time in proportion to the number of movements.
- A subscription whose amount changes a lot, or whose label changes each month, is not found.
- An exported file is in clear: the user is responsible for it once downloaded.
- Revision `20261226_0015` adds `category_limit`; the API applies it when it starts.

## Validation plan

`tests/test_budget.py` covers each rule, including what a viewer may read; `e2e/budget.spec.ts` and
`e2e/insights.spec.ts` cover the screens on desktop and phone, in both themes.

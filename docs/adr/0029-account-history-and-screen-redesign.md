# ADR 0029: Account history and screen redesign

- Status: accepted (owner, 2026-12-26: "Les quatre lots à la suite"); the four lots are implemented (lot 3: ADR 0030)
- Related: ADR 0020 (balances and movements), ADR 0023 (Océan look), ADR 0025 (automatic runs), ADR 0027 (reports)

## Context

The owner found the permanent "link a bank" row on Comptes in the way and could not
see how bank accounts evolve. `balance_snapshot` already kept each reported balance,
but no route or screen read it. A review of every screen, with invented data, found
more: the home page swaps its wide and narrow columns so the positions table is cut,
ten menu entries scroll on a phone, movements cannot be searched or compared over
months, and tables, dates and fields are styled unevenly.

## Decision

Four lots, one pull request each, in this order:

1. **Comptes.** A button « Ajouter un compte » opens a dialog with three
   paths: link a bank, create an account by hand, import a statement. The page shows the
   net worth over time, a trend line per account, and opens an account on its chart,
   latest movements and settings. Linked banks show their last sync and can be
   synchronised or unlinked.
2. **Accueil and menu.** Net worth first, investments on their own page, one to-do list,
   five menu entries (Accueil, Comptes, Budget, Placements, Bilan). Assistant, Réglages and
   « Ajouter » are in the top bar. Every former address still works except `#/`, which now
   opens Accueil: the investments moved to `#/portfolio`. A holding chart has periods and
   shows the owner's trades and average cost.
3. **Budget and Bilan.** Search, 12-month comparison, limits per category, recurring
   payments, yearly report, CSV export.
4. **Finishing touches.** French dates everywhere, stored texts included (formatted when shown,
   never rewritten); one look for fields and lists; on a phone each table row becomes a card
   (`CardTable.tsx`); Réglages in five parts with their own address (`#/settings?partie=ia`),
   unsaved changes kept from one to another; import reads the file as soon as it is chosen and
   folds the format away; news gathered by holding; a trade without a recorded amount shows
   quantity × price, fees apart.

The history is computed on read (`services/balance_history.py`), not stored:

- **Securities:** transactions replayed over stored closes and fund values, plus cash. A
  holding counts at cost until its first price.
- **Linked bank accounts:** reported balances, carried forward. For the 89 days the first
  sync asked for, the first reported balance minus the movements booked since.
- **Typed balances:** recorded in `balance_snapshot` (`source = manual`) at each change from
  now on. Revision `20261226_0014` records the current ones as the starting point.

Amounts worked out rather than reported are flagged `estimated` and the screen says so.
The net worth starts on the first day all counted accounts are known.

## Alternatives considered

- **A daily snapshot of every account:** simple to read, but empty at first, and wrong
  after a late import or a corrected transaction.
- **Net worth from the first known account:** longer, but linking a bank would look like a gain.

## Consequences

- Linking a new bank shortens the net worth chart to the 89 days before that link.
- The past uses today's groupings and list of accounts.
- Bilan now uses the recorded value of a typed balance for past days.

## Validation plan

`tests/test_balance_history.py` checks each source and that the last point equals the
current balance; `e2e/accounts.spec.ts` covers the page on desktop and phone.

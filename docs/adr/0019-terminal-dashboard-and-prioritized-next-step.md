# ADR 0019: Use a terminal-style portfolio dashboard with a prioritized next step

- Title: Use a terminal-style portfolio dashboard with a prioritized next step
- Status: accepted
- Date: 2026-12-19

## Context

The React dashboard already exposes portfolio value, performance, holdings,
deterministic signals, transactions, news, and manual fund NAV entry. Users
approved a denser market-terminal visual direction with a prominent
portfolio-specific follow-up action.

## Problem

The existing page presented its sections in a long sequence. Missing valuation
data was visible in the holdings table but did not offer a direct route to the
existing corrective workflow.

## Decision

Use a responsive left navigation rail on desktop and a horizontal navigation
bar on narrow screens. On the portfolio page, show a prominent next-step panel
using this priority:

1. A fund with a missing NAV opens the existing NAV-entry dialog.
2. A holding without a market price can start the existing collection task.
3. Otherwise, a non-neutral rule signal links to the holding detail for review.
4. If none apply, explain that there is no priority action.

Keep the sidebar focused on application sections rather than duplicating
holding links; users can open holdings from the portfolio view.

Keep the existing portfolio metrics, performance chart, positions, exposure,
accounts, signals, weekly digest, and theme preference. Signals remain
explanatory decision support, not investment advice. Reuse existing API
contracts and workflows; add no persistence or backend routes.

## Alternatives considered

- Keep the long-form page and add a passive warning: rejected because it would
  not connect missing data to its existing resolution flow.
- Build a new task or recommendation service: deferred because the current
  APIs already support NAV entry, collection, and signal detail.
- Turn signals into recommended trades: rejected because signals are rule
  explanations and must not be presented as advice.

## Consequences

- Missing NAV and price states lead directly to supported actions.
- The primary dashboard has a clearer information hierarchy while retaining
  the current portfolio data and routes.
- The sidebar and dense layout require deliberate small-screen and keyboard
  accessibility checks.
- Collection can fail to obtain a quote; the existing task feedback remains the
  source of its outcome.

## Risks

- A collection retry cannot guarantee that a provider will return a missing
  quote.
- Priority ordering may need revision if users identify a more useful next
  action.

## Migration or rollout plan

Ship as a frontend-only update. No database migration or API rollout is needed.

## Validation plan

- Build the React/Vite frontend.
- Run dashboard browser tests for route navigation, keyboard order, missing
  NAV entry, missing-price collection, and horizontal overflow.
- Review the dashboard in both themes and on narrow viewports.

## Related code

- `app/frontend/src/App.tsx`
- `app/frontend/src/pages/PortfolioPage.tsx`
- `app/frontend/src/style.css`
- `app/frontend/e2e/portfolio.spec.ts`
- `app/frontend/e2e/navigation.spec.ts`
- `docs/architecture/overview.md`

## Related issues or pull requests

N/A.

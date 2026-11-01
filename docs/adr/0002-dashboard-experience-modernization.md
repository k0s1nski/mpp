# ADR 0002: Modernize the trading dashboard experience

- Title: Modernize the trading dashboard experience
- Status: accepted
- Date: 2026-10-04

## Context

The repository includes a browser dashboard used to manage stocks, inspect price history, and create new tracked positions. The dashboard originally used a basic, low-contrast layout with minimal spacing and weak visual hierarchy, which made the app harder to review and operate.

## Problem

The current UI did not clearly communicate information hierarchy or action priority. Stock names were difficult to read, the create-stock workflow lacked stronger visual affordances, and the dashboard looked more like a prototype than an operational trading console.

## Decision

Modernize the dashboard styling with a more readable trading-console aesthetic while preserving the existing FastAPI and WebSocket behavior. The refactor focuses on visual legibility, spacing, accessible contrast, stronger action buttons, and clearer modal and card design without changing the backend contract.

## Alternatives considered

- leave the existing minimalist styling and accept the usability issues
- perform a full framework rewrite to React or another front-end stack
- introduce a fully custom design system before stabilizing the actual workflow

The chosen approach keeps the application lightweight and incremental while still improving the actual end-user experience. A framework rewrite would add scope risk without solving the present usability issue.

## Consequences

Positive impacts:

- clearer stock list scanning
- stronger action visibility
- better readability for stock names and metadata
- improved form and modal usability

Negative impacts:

- some visual polish changes will need periodic review as the dashboard evolves
- UI styling remains embedded in the FastAPI HTML and may need further cleanup if the dashboard grows

## Risks

- the app is still a single-page, embedded UI with limited component structure
- future access patterns may require additional state handling for large data sets

## Migration or rollout plan

Apply the visual updates incrementally while preserving backend behavior and validation. Review any new user flows with the same checklist used for stock lookup, form validation, and empty/error states.

## Validation plan

- confirm the dashboard still renders and loads stock lists
- confirm the create-stock form still works with filtered search lookup
- run the automated test suite after UI changes
- review the app visually for spacing, contrast, and clarity

## Related code

- `app/backend/src/main.py`
- `README.md`
- `docs/architecture/overview.md`

## Related issues or pull requests

N/A for the initial dashboard refinement pass.
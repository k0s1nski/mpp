---
description: "Use when changing the React/Vite dashboard, browser interactions, frontend assets, or user-facing states."
applyTo:
  - "app/frontend/src/**"
---

# Frontend instructions

## Scope

Applies to the browser UI served by the frontend container and its same-origin API proxy.

## Requirements

- Keep the frontend readable and responsive.
- Separate UX review from visual implementation responsibilities.
- Ensure empty, loading, error, and stale-data states are handled.
- Maintain accessibility for keyboard and screen-reader users.
- Prefer targeted UI improvements over broad rewrites.
- Treat `app/frontend/src/` as the active dashboard source; do not add a duplicate dashboard to the FastAPI backend.
- Use same-origin, deployment-safe API and WebSocket URLs; do not hardcode localhost or a fixed WebSocket scheme/port.
- Render provider/news content as untrusted text. Do not inject it as raw HTML.
- Keep frontend API error handling explicit and preserve typed contracts with backend endpoints.

## Documentation requirement

If the visual behavior or user flow changes, update the supporting docs and architecture notes.

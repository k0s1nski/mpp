# ADR 0022: Serve an Android client through a versioned API, PWA first

- Title: Serve an Android client through a versioned API, PWA first
- Status: accepted (2026-12-19; phase 1 implemented: `/api/v1` with its OpenAPI contract checked in CI, and the PWA. The native app stays a later option.)
- Date: 2026-12-19

## Context

The owner may want an Android app that reads their accounts, portfolio and
signals away from home. ADR 0021 makes the backend reachable over HTTPS with
per-device tokens. Today the only client is the React dashboard, and the API
has no version prefix or published contract.

## Problem

Choose how an Android client is built and how the API stays stable for a
client that cannot be redeployed with the backend.

## Decision

1. **Versioned contract.** Routes move under `/api/v1/` (the current `/api/`
   paths stay as aliases for one release). FastAPI's OpenAPI schema is
   exported to `docs/api/openapi-v1.json` in CI, and a check fails if a change
   breaks it without a version bump. Money stays as decimal strings.
2. **Phase 1, Progressive Web App.** The React dashboard gets a web app
   manifest, icons and a service worker that caches only the app shell, never
   API responses, so no financial data persists on the phone. Android installs
   it from Chrome on the public URL. It uses the web session cookie.
3. **Phase 2, native app if needed.** Kotlin with Jetpack Compose, a client
   generated from the OpenAPI file, and the mobile token flow of ADR 0021:
   - The refresh token lives in the Android Keystore (encrypted storage); the
     app asks for biometric unlock before using it.
   - Screens are read-mostly: totals, accounts, holdings, signals, consent
     expiry. Imports and settings stay on the web.
   - Screenshots are blocked on sensitive screens (`FLAG_SECURE`); no data
     backup to Google (`allowBackup=false`).
   - Normal certificate validation against public roots, without pinning,
     because Let's Encrypt certificates rotate every 90 days or less.
   - Optional notifications (buy or sell zone, consent about to expire) through
     a self-hosted ntfy topic or Firebase Cloud Messaging with no financial
     content in the payload; the app fetches details after authenticating.
   - Distributed by sideloading or a private track; no public store listing.

## Alternatives considered

- **Native app first:** better offline and widget support, but a second
  codebase before the need is proven. Deferred to phase 2.
- **React Native or Capacitor wrapper:** reuses web skills, but adds a toolchain
  without much over a PWA for a read-mostly app. Rejected for now.
- **Direct database access from the phone:** rejected; the API is the only
  entry point.

## Consequences

- One API contract serves the dashboard, the PWA and a later native app.
- The PWA costs little: a manifest, icons and a small service worker.
- A breaking API change now needs a new version.

## Risks

- A PWA cannot use the Keystore or biometrics; it relies on the browser
  session, so the idle timeout of ADR 0021 matters on a phone.
- A stolen unlocked phone with a live session: mitigated by short sessions,
  biometric unlock in phase 2 and device revocation in Réglages.

## Migration or rollout plan

After ADR 0021: add `/api/v1` aliases and the OpenAPI export, then the PWA
manifest and service worker. Start the native app only if the PWA falls short.

## Validation plan

- Lighthouse PWA check; the service worker cache contains no `/api/` entry.
- Contract check in CI against `docs/api/openapi-v1.json`.

## Related code

`app/backend/src/main.py` (routers), `app/frontend/index.html`,
`app/frontend/public/`, `app/frontend/vite.config.ts`, new `docs/api/`.

## Related issues or pull requests

None yet.

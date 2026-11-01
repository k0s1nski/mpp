# 12. Database-backed application settings and bootstrap configuration

* Status: Accepted
* Date: 2026-10-31

## Context

The application needs a private UI to configure providers and runtime behavior, while keeping credentials out of API responses and browser storage. Settings are requested to persist in the database, but the application needs a database URL before it can read database-stored settings. The scheduled collector is a separate process with its own environment configuration.

## Decision

- Persist editable settings in an `application_settings` table reached through `CONFIG_DATABASE_URL`. It defaults to the existing `DATABASE_URL` so current installations bootstrap without an immediate environment migration.
- Keep `DATABASE_URL` editable as a pending-restart value. On startup, initialize/read the stable configuration database first, then select the saved application database target. Do not reconnect the current process when this value is edited.
- Keep the operator-managed `CONFIG_DATABASE_URL` stable and available. It is process configuration, not editable in the UI. Fail startup if it is unavailable or if saved encrypted credentials cannot be decrypted.
- Persist saved credential values encrypted with Fernet. Keep `SETTINGS_ENCRYPTION_KEY` outside the settings database; expose only configured state. Blank updates preserve credentials; an explicit clear operation removes a saved override.
- Apply safe provider, model, retry, summary, and timeout settings by reading their current database values at use time. Require restart for application database and server bind settings.
- Make connection tests operate only on saved settings, test the configured database URL (including a pending-restart target), return sanitized status, use bounded timeouts, and accept mutation/test requests only from explicitly configured `TRUSTED_SETTINGS_ORIGINS`.
- Restrict the Settings UI/API to private trusted deployments. No login is introduced. Scheduled collector processes use their own environment defaults and do not consume dashboard live settings.

## Consequences

- The settings database is a durable bootstrap dependency. Operators changing `DATABASE_URL` must pin `CONFIG_DATABASE_URL` to the current settings database first. Changing only `DATABASE_URL` in process environment may otherwise cause the bootstrap URL to follow it.
- The encryption key is a recovery dependency; loss prevents startup when encrypted credentials exist. Rotation requires an offline re-encryption operation with both keys available.
- Dashboard settings and the independently scheduled collector can differ until the collector environment is updated and it is restarted.
- Private-network exposure remains a requirement because there is no authentication. Same-origin checks are defense-in-depth, not identity verification.
- The origin allowlist is configured outside the settings database so it cannot be weakened through the unauthenticated settings UI. It must match the dashboard's browser origin; allowed origins do not grant identity or authorization.
- A database connection test checks connectivity only. Changing the application database URL does not copy data or perform a general schema migration.
- Settings are managed with SQLAlchemy metadata creation on the existing startup path; no application-data migration is needed for the separate settings table.

## Alternatives considered

- Store settings only in process environment: rejected because the requested page must persist changes.
- Store `DATABASE_URL` in the application database itself: rejected because it cannot be read before connecting to that same database.
- Treat changing `DATABASE_URL` as live: rejected because existing sessions, connection pools, and application data access would remain bound to the old target.
- Add full authentication: rejected for this explicitly private/trusted app scope; network isolation is documented instead.

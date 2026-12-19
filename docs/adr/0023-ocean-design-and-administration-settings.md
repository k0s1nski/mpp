# ADR 0023: Océan visual design and an administration settings screen

- Status: accepted (owner, 2026-12-19)
- Related: ADR 0012 (database-backed settings), ADR 0020, ADR 0021, ADR 0022

## Context

The aggregation work adds new screens (accounts, operations, imports, groupings,
users, settings). The owner compared three looks (editorial, bento, terminal),
then three colour sets of the bento look, and chose **B1 "Océan"**, in a light
and a dark theme. The owner also wants to enter the AI configuration, the
Enable Banking credentials and the other runtime parameters from the app,
instead of only through mounted files.

Mock-ups: design canvas "Nouveau design mpp", section "Look retenu : Océan"
(private Claude artifact owned by the maintainer).

## Decision

### Look

- Bento layout: rounded cards (radii 12 / 18 / 28 px), pill navigation and
  buttons, no borders or shadows on cards, Bricolage Grotesque for all text.
- The existing Mon Pti’Pécule component styles stay; the theme only overrides
  their CSS variables and a small set of rules, so both themes share markup.
- Tokens:

| Token | Light | Dark |
|---|---|---|
| `--page` | `#eef3f6` | `#071520` |
| `--panel` | `#ffffff` | `#0e2231` |
| `--panel-muted` | `#e4edf2` | `#0b1c29` |
| `--text` / `--muted` | `#0d2433` / `#4a6070` | `#e6f1f6` / `#93abb9` |
| `--accent` (buttons, links) | `#0b6e78` | `#3cc7c0` |
| hero card | `#0d2b3e` | `#0f3a52` |
| `--positive` / `--negative` / `--warn` | `#0a7a52` / `#b42318` / `#8a5300` | `#5fe0a8` / `#ff8a7a` / `#f5c26b` |
| card tints (sand, coral, mint, blue) | `#fde4c4` `#ffd9d4` `#c9efe9` `#d5e5fb` | `#3a2a14` `#3d1a1a` `#0f3a35` `#16294a` |

- Text contrast is at least 4.5:1 on every surface in both themes; bars and
  other non-text marks at least 3:1.
- Theme follows the system by default; Réglages › Apparence lets each user
  force light or dark (stored per user).

### Screens

Accueil (bento), Patrimoine détaillé, Comptes, Portefeuille, Opérations,
Imports, Réglages (hub), Réglages › Regroupements, Réglages › Utilisateurs,
Réglages › Intégrations et paramètres (admin only), Connexion, mobile home.

### Administration settings ("Intégrations et paramètres")

Admin-only screen with sections: AI (provider, model, API key, Ollama URL,
daily call cap, test button; the number guard cannot be switched off), Enable
Banking (environment, app id, private key, redirect URL shown read-only,
syncs per day, test button), market collection (daily time, history, Yahoo
and news toggles), signal thresholds, security and exposure (public URL,
trusted proxies, session lengths, lockout; 2FA cannot be switched off),
backups and the MCP server.

Secrets entered there (AI API keys, Enable Banking private key):

- are **write-only**: the API never returns them; the screen shows only the
  date set and the last 4 characters (API keys) or a SHA-256 fingerprint (PEM);
- are stored in `application_settings` (ADR 0012), encrypted with the data
  key through `EncryptedText` (ADR 0021), table and key name as associated data;
- can only be changed by an admin with a TOTP check in the last 5 minutes, and
  each change writes an `auth_event` (`setting_secret_changed`, key name only);
- are overridden by a mounted file when one is configured
  (`ENABLE_BANKING_PRIVATE_KEY_FILE`, provider key files): the field is then
  locked and says "fourni par le serveur".

The data encryption, blind index and settings keys themselves stay file-only
and are never editable in the app.

## Consequences

- The frontend gains a theme layer (`theme/ocean.css` with light and dark
  variable sets) and the pages listed above.
- `GET /api/settings` returns `{set: bool, set_at, hint, source}` for secret keys;
  `PUT /api/settings/{key}` accepts a new value (or `null` to clear), answers
  204 and never echoes it; `source: "file"` keys answer 409.
- `SETTINGS_ENCRYPTION_KEY` (Fernet, ADR 0012) is read only by the upgrade that
  re-encrypts previously saved keys under the data key.
- A stolen admin session plus a valid TOTP could replace a key but never read
  it; replacing is audited.

## Alternatives considered

- **Secrets from files only** (previous wording of ADR 0021): smaller attack
  surface, but every key change needs shell access and a restart. Kept as an
  override, not as the only path.
- **Looks A (editorial) and C (terminal), and bento colour sets Terre and
  Néon:** shown to the owner, not chosen.

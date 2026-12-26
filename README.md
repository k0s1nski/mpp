# Trading Back

A private portfolio app for Euronext Paris shares (a Trade Republic compte-titres) and an employee-savings fund (FCPE) at Amundi. For each holding it answers one question with facts you can check: **is now a good moment to buy more, or to sell?** It is a decision aid, not investment advice.

- **Fast:** pages read only the local database. One daily job (after the Paris close) collects free Yahoo Finance data and Google News RSS.
- **Accounting:** buys, sells, dividends, fees and deposits per account; weighted-average cost (PMP) with fees; gain after the 31.4 % flat tax (CTO) or 18.6 % social charges (PEE), the 2026 rates, editable in Réglages; XIRR, time-weighted return and the CAC 40 over the same period.
- **Signals:** fixed rules over a months-to-years horizon (trend vs 200/50-day averages, drop from the 52-week high, stretch above the average, valuation vs its own history, your buy/sell/stop levels, concentration including combined Sopra Steria exposure, upcoming earnings and dividend dates). Every signal lists its reasons.
- **AI only where it helps:** OpenAI, Mistral or Ollama writes a short French explanation per holding, a weekly digest and filters news relevance. Any number it writes that is not in its input causes the text to be thrown away.
- **MCP the other way round:** a read-only MCP server lets Claude Desktop query your portfolio.
- **Private by default:** every page and API call needs a login (password and a TOTP code, mandatory). Admins invite people as members (their own accounts plus those shared with them) or read-only viewers. Sensitive columns are encrypted (AES-256-GCM). See [ADR 0021](docs/adr/0021-authentication-and-external-exposure.md).

Design: [ADR 0017](docs/adr/0017-direct-yahoo-data-and-deterministic-signals.md) and `docs/architecture/overview.md`.

## Project Structure

```
trading-back
├── app/
│   ├── backend/                 # Python package, uv project/lock/config, Dockerfile
│   │   ├── src/                 # Backend Python modules and packages
│   │   ├── migrations/          # Alembic environment and revisions
│   │   └── tests/               # Backend tests
│   └── frontend/                # React/Vite app, npm lock/config, Dockerfile, Nginx
├── deploy/helm/                 # Helm chart: the whole stack on Kubernetes
├── deploy/backup/               # Backup image used by the chart's backup CronJob (and Compose)
├── docs/                        # Product, architecture, and ADR documentation
├── .github/                     # CI and repository guidance
├── .env.example                 # Environment variable reference
├── Makefile                     # Root development/build/DB commands
├── compose.yaml                 # Local PostgreSQL + API + frontend stack
└── README.md
```

## Settings and secrets

The **Réglages** page edits the signal thresholds, the tax rates and the LLM provider (OpenAI, Mistral or Ollama, ADR 0013), in that order. Percentages are typed as percentages (`31,4`), each field shows its default and allowed range with a **Rétablir** link, and invalid values are flagged in the field before anything is sent. Only the selected provider's fields are shown. Changes collect in a save bar at the bottom (**Annuler** / **Enregistrer**), only changed values are sent, and leaving the page with unsaved changes asks first. **Tester la connexion** sends a short request to the saved model, saving pending AI changes first. Only admins see these settings. Settings are stored in the application database. Provider API keys are write-only (ADR 0023): each is saved on its own with **Enregistrer la clé**, which asks for a fresh security code when the last one is more than 5 minutes old; it is encrypted with the data key and never shown again. The page shows only *Enregistrée le … · se termine par …* with **Remplacer** and **Supprimer**, and every change is recorded in the audit log by key name. A key provided by the server (`OPENAI_API_KEY_FILE`, `MISTRAL_API_KEY_FILE`, or the variable) takes precedence and is shown as *Fournie par le serveur*, locked.

Compose mounts secret files under `/run/secrets`. Before starting Compose, create them:

```sh
mkdir -p secrets
chmod 700 secrets
openssl rand -hex 32 > secrets/postgres_password
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())" > secrets/settings_encryption_key
echo "k1:$(openssl rand -base64 32)" > secrets/data_encryption_key
echo "k1:$(openssl rand -base64 32)" > secrets/data_index_key
touch secrets/openai_api_key secrets/mistral_api_key
chmod 600 secrets/*
```

Relative `*_FILE` paths (such as `./secrets/...` in `.env`) resolve against the repository root. Back up the data key files separately from the database: a missing or changed key makes startup fail closed. `SETTINGS_ENCRYPTION_KEY` (Fernet) is only needed once, by the upgrade that moves keys saved by older versions under the data key; after that it can be removed. To rotate the data key, add a new last line `k2:<base64>` to `data_encryption_key` (keep the old line), restart the API, then run `python -m database.rotate_settings_key` from `app/backend/src`; remove the old line only once every encrypted column has been rotated.

The column-encryption keys (`DATA_ENCRYPTION_KEY_FILE`, `DATA_INDEX_KEY_FILE`, ADR 0021) hold one `key_id:base64` line per key; the last line is the current key. To rotate the data key, append a new line (for example `k2:...`), restart, and re-encrypt old rows with `security.columns.rotate_rows`; remove the old line only once no row uses it. Back these files up apart from the database, like the settings key.

Every route needs a login (see [First login](#first-login)). Cookie requests that change data must also carry an exact `Origin` from `TRUSTED_SETTINGS_ORIGINS`; the mobile app's bearer tokens are exempt.

## Local development

1. **Clone the repository:**
   ```
   git clone <repository-url>
   cd trading-back
   ```

2. **Install the `uv` package manager:**
   ```
   pip install uv
   ```

3. **Create a `.env` file:**
   ```
   cp .env.example .env
   ```

4. **Install locked backend dependencies** (Python 3.11, pinned in `app/backend/.python-version` to match CI and the Docker image, and `uv`; `uv python install 3.11` provides it if missing):
   ```
make sync
   ```

5. **Install frontend dependencies (Node.js 22+):**
   ```
make frontend-install
   ```

6. **Start the FastAPI server** (default host `127.0.0.1`, port `8000`):
   ```
make run
   ```

7. **Run the React/Vite development server** in another terminal:
   ```
npm --prefix app/frontend run dev
   ```
Open `http://127.0.0.1:5173`; Vite proxies `/api` to FastAPI.

8. **Check the health endpoint:** `http://127.0.0.1:8000/api/health`

Make targets run Python commands with `uv --project app/backend`; the API applies database migrations at startup (ADR 0015): a database not yet tracked by Alembic is created from the models and stamped at the single revision `20261129_0001`; a tracked database is upgraded. Only the API migrates; the scheduled collector checks that the schema is current and fails with a clear message otherwise, so start the API before the collector after an upgrade. `make db-upgrade` applies the revisions manually to `DATABASE_URL`. The schema was reset for ADR 0017: delete any database created by an older version (`stocks.db`, `src/stocks.db`, the Compose volume) before starting.

### Local Docker Compose

From the repository root, start the interactive local stack:

```sh
cp .env.example .env
```

Edit `.env` for non-secret settings, then create and populate the secret files
as described above. Back up the encryption key separately from the database;
losing it prevents decrypting saved credentials. Then run:

```sh
docker compose up --build
```

Compose starts PostgreSQL 16 (`postgres:16-alpine`), the FastAPI backend, and
the React frontend served by unprivileged Nginx on container port 8080. The
frontend is available at `http://127.0.0.1:8080` (set `FRONTEND_BIND=0.0.0.0` in `.env` to publish it on every interface, for an edge nginx on another machine) and proxies `/api/` to the
backend, also published at `http://127.0.0.1:8000`. Both
published ports bind to localhost only; PostgreSQL has no host-published port.
It has a healthcheck and stores data in the named `postgres_data` volume. The
API runs the daily collection (18:45 Paris) and the bank syncs (07:00, 13:00)
itself and catches up a run missed while the host was off (ADR 0025;
`COLLECTION_TIME`, `BANK_SYNC_TIMES`, `SCHEDULER_ENABLED`). Services restart
after a reboot. The one-shot collector stays available with
`docker compose --profile collector run --rm collector`.

Compose requires the PostgreSQL password and settings encryption key files; there are no fallback credentials or encryption keys. Non-secret settings are interpolated from the invoking environment or root `.env` into backend and collector configuration. The `.env` file is not automatically copied into containers. On first backend startup, the resolved editable settings are seeded into `application_settings`; saved values are not overwritten on later starts. Secret values are encrypted with the mounted settings encryption key.

The Compose database is separate from the local SQLite databases. Compose passes the database host, name, and username separately, mounts the password file, and the backend constructs an encoded SQLAlchemy `DATABASE_URL`; password characters requiring URI escaping are supported. PostgreSQL uses its password file only to initialize a new volume, so changing the file for an existing volume requires an explicit database-role password rotation. `DATABASE_URL` in `.env` is for local Python runs and is ignored by Compose. Compose does not copy or migrate data from either existing SQLite file (`stocks.db` or `src/stocks.db`). Both files remain preserved and separate, as do the existing root `.env` and `logs/`. Local Python runs use `DATABASE_URL` from the root `.env` when present. Without it, the application fallback points to `src/stocks.db`; `.env.example` instead sets `sqlite:///./stocks.db`, relative to the process working directory (the repository root for the documented Make commands). Check your own `.env` before choosing a database.

**Security and persistence:** Compose is for local development; to expose it, follow [docs/operations/external-access.md](docs/operations/external-access.md) and never publish the API port itself. Its backend and frontend ports bind only to `127.0.0.1`; PostgreSQL is not host-published. Do not commit `.env` or files in `secrets/`. File-backed secrets are still accessible to Docker-daemon users and host users with file access; use a dedicated secrets manager for shared or production deployments. The PostgreSQL named volume persists container data across ordinary container recreation; it is not a backup, and removing the volume removes that Compose database's persisted contents. No production deployment or backup configuration is supplied by this Compose setup.

## First login

On the first start, once the API has created the tables, the app opens on
**Premier lancement**: choose the owner's username, display name and password
(12 characters or more), scan the QR code with your authenticator app, type its
first code, and keep the 10 recovery codes. That account is the admin; it
invites the others from Réglages › Utilisateurs. The screen closes for good as
soon as one account exists, and it only accepts a page from a trusted origin
(`TRUSTED_SETTINGS_ORIGINS`). Create this account before exposing the app on
the internet (see [docs/operations/external-access.md](docs/operations/external-access.md)).

The command line does the same, and resets a lost password or phone. It works on
the database the app really uses, once the API has started on it:

```sh
make compose-setup-admin                      # Docker Compose: runs inside the backend container
make compose-setup-admin ARGS="--reset admin" # new password, TOTP and recovery codes
make setup-admin                              # API run on the host (DATABASE_URL from .env)
make setup-admin ARGS="--reset admin"
```

`make setup-admin` on the host never reaches the Compose database; if the tables are
missing it says which database it looked at and stops.

It asks for a password (12 characters or more), prints an `otpauth://` link to
add to an authenticator app (Aegis, Google Authenticator, 1Password…) and 10
single-use recovery codes, then checks a first code. Sign in at
`http://127.0.0.1:8080`. Invite other people from **Réglages › Utilisateurs**:
the one-time link is valid 48 hours. A web session ends after 30 minutes of
inactivity and after 12 hours at most; five wrong attempts lock an account for
15 minutes.

To reach the app from outside your network, put the sample edge nginx in
[docs/operations/external-access.md](docs/operations/external-access.md) in front of it (HTTPS with
Let's Encrypt, HSTS, rate limit on login); inside, the app stays plain HTTP.

## Using the app

1. **Accounts:** in the transaction dialog, create your accounts — e.g. *Trade Republic* (`Compte-titres (CTO)`) and *Amundi PEE* (`Épargne salariale`).
2. **History:** enter past buys, sells, dividends and fees with **Ajouter une opération**; **Enregistrer et ajouter un autre** keeps the account and type for fast entry. A buy accepts either a quantity or an invested amount. For the FCPE, use **Nouveau fonds** once (it follows `SOP.PA`), set each purchase's unlock date, and record the unit value from each Amundi statement with **Valeur liquidative** on the Opérations page. Between statements the fund is valued from Sopra Steria's share price and labelled *estimation*.
3. **Imports:** **Importer** reads a Trade Republic transaction export (CSV) or the Amundi "journal des opérations" and "Mes avoirs par échéance" workbooks (xlsb or xlsx). Pick the format, drop the file, check the preview and the account for each kind of line, then confirm. Nothing is saved before the confirmation and the file itself is never kept. Importing the same file again adds nothing. For Amundi, import "Mes avoirs" first when the journal does not go back to your first purchase: the units it does not explain become opening positions, whose cost you confirm. The **Historique** below lists every import with its counts and the lines to review; **Annuler l'import** removes what one import added, unless a later sale uses those units (the app names it). Admins find the evening runs in **Réglages › Journal des exécutions**, kept 24 months.
4. **Banks:** BNP Paribas and Revolut are read through [Enable Banking](https://enablebanking.com) (free restricted mode for your own accounts). Create an application there with the redirect URL `https://<your public address>/api/banking/callback`, then fill **Réglages › Banques**: the public address, the application id and the private key (`.pem`, write-only). On the Comptes page, **Ajouter un compte › Relier une banque** sends you to the bank to agree; the accounts come back linked (an account with the same IBAN, or a manual Revolut pocket with the same name, is reused). Each evening run fetches balances and booked movements; the consent lasts 90 days and the app warns 14 days before it ends.
5. **Data:** adding a share fetches its history in the background; **Actualiser les données** on the Opérations page runs the whole job and lists each stage's result. The API runs it every evening after the close and after each import, new transaction or bank link; Accueil lists what needs you (« À faire ») and Réglages › Notifications sends signals and bank renewals to your phone. To run everything on Kubernetes with one `helm install` (PostgreSQL, API, dashboard, collector, optional ingress with cert-manager TLS), see [deploy/helm/README.md](deploy/helm/README.md).
6. **Decide:** the home page lists holdings in a buy zone first, then sell zone, then *Rien à faire*, each with its strongest reason. A holding page shows the price with its 50/200-day averages, every reason, the after-tax figure if sold today, upcoming events, the AI explanation (with **Régénérer** to rewrite it now) and recent news. On the home page, **Régénérer les analyses IA** rewrites every explanation and the weekly digest without waiting for the evening run. Set your own buy, sell and stop levels or a target weight there; the signal updates immediately.

Valuation rules stay neutral until a year of daily fundamentals has been collected, because Yahoo's free data has no history of its own.

## Android and other phones

Open the public HTTPS address in Chrome on Android and choose **Installer l'application** (or **Ajouter à l'écran d'accueil**): the dashboard then opens full screen from its own icon. It uses the same login and TOTP as the web. Only the app shell (pages, scripts, icons) is kept on the phone; balances, positions and movements are always fetched from your server and never cached. Installation needs HTTPS (the edge nginx of ADR 0021) or `http://localhost`.

Other clients can use the versioned API under `/api/v1/`, described by `docs/api/openapi-v1.json`.

## Backups

Bank movements and imports live only in your database, so back it up. `make compose-backup` writes an encrypted dump (`pg_dump` + [age](https://age-encryption.org)) to `./backups/`; it needs your age public key in `secrets/backup_age_recipients`. Add `COMPOSE_PROFILES=backup` to `.env` and `docker compose up -d` makes one a day by itself; copy `./backups/` off the host, and keep the age private key and the `secrets/data_*` and `settings_encryption_key` files somewhere safe, apart from the dumps. `make compose-restore-check AGE_IDENTITY=~/mpp-backup.key` proves a backup restores. Details, Helm and full restore: [docs/operations/backup.md](docs/operations/backup.md).

## MCP server for Claude Desktop

`make mcp` starts a read-only stdio MCP server with four tools: `list_positions`, `get_holding(symbol)`, `get_signals`, `get_performance`. It never migrates or writes. Add it to Claude Desktop's `claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "trading-back": {
      "command": "make",
      "args": ["-s", "-C", "/path/to/trading-back", "mcp"]
    }
  }
}
```

It reads the database configured by `.env` (`DATABASE_URL`, or the PostgreSQL settings); start the API once first so the schema exists.

## Build and CI

Use the Makefile to run the same checks and builds as GitHub Actions:

```sh
make sync
make lint
make test
make build
make docker-build
make coverage
make security
```

`make openapi` regenerates the versioned API contract `docs/api/openapi-v1.json` (every route is served under both `/api/` and `/api/v1/`), and `make openapi-check` fails when the code and the contract differ; commit the regenerated file with any API change. `make lint` runs ruff over the backend sources, tests, and migrations. `make frontend-e2e` runs the dashboard's Playwright browser tests (desktop and mobile, API mocked) in the pinned `mcr.microsoft.com/playwright` image, so it needs only Docker; pass `E2E_ARGS` to filter, or `SCREENSHOTS=1` to save review screenshots under `app/frontend/screenshots/`. `make build` builds the Vite dashboard and the Python distribution (it needs Node.js/npm). `make docker-build` builds the backend image from `app/backend/Dockerfile` using the repository root as context, tagged `trading-back:local`; the image installs exactly the dependencies locked in `app/backend/uv.lock` (`uv sync --frozen --no-dev`), and `.dockerignore` keeps `.env`, `secrets/`, virtual environments, and local databases out of the build context. GitHub Actions runs lint, the build, backend tests, the API contract check, and the browser tests on pull requests and pushes to `main` or `master`. Security and quality gates (Trivy, Gitleaks, CodeQL, Bandit, pip-audit, npm audit, zizmor, dependency review, SonarQube Cloud, OpenSSF Scorecard) run on every pull request and daily, and fail on any finding that is not accepted with a reason; `make security` runs the Python, dependency and secret checks locally. Images are published to GHCR from `main` only after a Trivy scan, signed with cosign and shipped with an SBOM and provenance. See [docs/operations/security-ci.md](docs/operations/security-ci.md) and ADR 0026.

For the local Compose stack, `make compose-up` builds and starts the services,
`make compose-logs` follows their logs, and `make compose-down` stops them while
preserving the PostgreSQL volume. `make compose-collector` runs the opt-in
collector once. `docker compose down --volumes` removes the persisted Compose
database and should only be used when that data is intentionally disposable.

## License

This project is licensed under the MIT License. See the LICENSE file for details.

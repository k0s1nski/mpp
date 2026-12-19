PYTHON ?= python3
UV ?= uv
NPM ?= npm
DOCKER ?= docker
COMPOSE ?= docker compose
APP_MODULE ?= main:app
HOST ?= 127.0.0.1
PORT ?= 8000
DEBUG_PORT ?= 5678

.PHONY: run mcp setup-admin test lint frontend-e2e build sync debug frontend-install frontend-build docker-build db-upgrade compose-up compose-down compose-logs compose-collector compose-setup-admin openapi openapi-check compose-backup compose-restore-check

run:
	@echo "Starting Trading Back..."
	UVICORN_RELOAD=true WEBSOCKET_HOST=$(HOST) WEBSOCKET_PORT=$(PORT) PYTHONPATH=app/backend/src $(UV) run --project app/backend -- python -m main

mcp:
	@# Read-only MCP server over stdio (for Claude Desktop); logs go to stderr.
	PYTHONPATH=app/backend/src $(UV) run --project app/backend -- python -m mcp_server.server

setup-admin:
	@# First admin account, or --reset: make setup-admin ARGS="--reset admin" (ADR 0021).
	PYTHONPATH=app/backend/src $(UV) run --project app/backend -- python -m auth.setup_admin $(ARGS)

test:
	@echo "Running tests..."
	PYTHONPATH=app/backend/src $(UV) run --project app/backend -- pytest -c app/backend/pytest.ini -q

openapi:
	@# Regenerate the /api/v1 client contract (ADR 0022); commit docs/api/openapi-v1.json.
	PYTHONPATH=app/backend/src $(UV) run --project app/backend -- python -m api_contract export

openapi-check:
	PYTHONPATH=app/backend/src $(UV) run --project app/backend -- python -m api_contract check

lint:
	$(UV) run --project app/backend -- ruff check app/backend/src app/backend/tests app/backend/migrations

PLAYWRIGHT_IMAGE ?= mcr.microsoft.com/playwright:v1.65.1-noble
# Browser tests for the dashboard, with the API mocked; runs in the pinned
# Playwright image (matches @playwright/test in app/frontend/package.json).
frontend-e2e:
	$(DOCKER) run --rm --ipc=host -u "$$(id -u):$$(id -g)" -e HOME=/tmp -e npm_config_cache=/tmp/.npm -e CI=1 -e SCREENSHOTS \
		-v "$(CURDIR)/app/frontend:/work" -w /work $(PLAYWRIGHT_IMAGE) \
		sh -c 'npm ci --no-audit --no-fund && npx playwright test $(E2E_ARGS)'

build:
	@echo "Building frontend and Python distribution..."
	$(MAKE) frontend-build
	$(UV) build --project app/backend --out-dir dist

sync:
	@echo "Installing locked Python dependencies..."
	$(UV) sync --project app/backend --locked

debug:
	@echo "Starting debug session on port $(DEBUG_PORT)..."
	WEBSOCKET_HOST=$(HOST) WEBSOCKET_PORT=$(PORT) PYTHONPATH=app/backend/src $(UV) run --project app/backend --with debugpy -- $(PYTHON) -m debugpy --listen 0.0.0.0:$(DEBUG_PORT) --wait-for-client -m main

frontend-install:
	$(NPM) ci --prefix app/frontend --no-audit --no-fund

frontend-build: frontend-install
	$(NPM) --prefix app/frontend run build

docker-build:
	$(DOCKER) build -f app/backend/Dockerfile -t trading-back:local .

db-upgrade:
	PYTHONPATH=app/backend/src $(UV) run --project app/backend -- alembic -c app/backend/alembic.ini upgrade head

compose-up:
	$(COMPOSE) up --build

compose-down:
	$(COMPOSE) down

compose-logs:
	$(COMPOSE) logs -f

compose-backup:
	@# Encrypted dump into $${BACKUP_HOST_DIR:-./backups}, written as the calling user.
	mkdir -p $${BACKUP_HOST_DIR:-./backups}
	BACKUP_UID=$$(id -u) BACKUP_GID=$$(id -g) $(COMPOSE) --profile backup run --rm backup backup.sh

compose-restore-check:
	@# Restore drill into a scratch database: make compose-restore-check AGE_IDENTITY=~/mpp-backup.key [FILE=/backups/mpp-....dump.age]
	@test -n "$(AGE_IDENTITY)" || { echo "set AGE_IDENTITY to the age private key file"; exit 2; }
	BACKUP_UID=$$(id -u) BACKUP_GID=$$(id -g) $(COMPOSE) --profile backup run --rm \
		-v "$(abspath $(AGE_IDENTITY))":/run/age-identity:ro backup restore-check.sh $(FILE)

compose-setup-admin:
	@# First admin in the Compose stack (after compose-up): make compose-setup-admin ARGS="--reset admin".
	$(COMPOSE) exec backend python -m auth.setup_admin $(ARGS)

compose-collector:
	# Uses the same Compose database and SETTINGS_ENCRYPTION_KEY_FILE as the API.
	$(COMPOSE) --profile collector run --rm collector

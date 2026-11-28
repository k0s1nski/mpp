PYTHON ?= python3
UV ?= uv
NPM ?= npm
DOCKER ?= docker
COMPOSE ?= docker compose
APP_MODULE ?= main:app
HOST ?= 127.0.0.1
PORT ?= 8000
DEBUG_PORT ?= 5678

.PHONY: run test lint build sync debug frontend-install frontend-build docker-build db-upgrade compose-up compose-down compose-logs compose-collector

run:
	@echo "Starting Trading Back..."
	UVICORN_RELOAD=true WEBSOCKET_HOST=$(HOST) WEBSOCKET_PORT=$(PORT) PYTHONPATH=app/backend/src $(UV) run --project app/backend -- python -m main

test:
	@echo "Running tests..."
	PYTHONPATH=app/backend/src $(UV) run --project app/backend -- pytest -c app/backend/pytest.ini -q

lint:
	$(UV) run --project app/backend -- ruff check app/backend/src app/backend/tests app/backend/migrations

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

compose-collector:
	# Uses the same Compose database and SETTINGS_ENCRYPTION_KEY_FILE as the API.
	$(COMPOSE) --profile collector run --rm collector

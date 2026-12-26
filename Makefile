PYTHON ?= python3
UV ?= uv
NPM ?= npm
DOCKER ?= docker
COMPOSE ?= docker compose
APP_MODULE ?= main:app
HOST ?= 127.0.0.1
PORT ?= 8000
DEBUG_PORT ?= 5678

.PHONY: run mcp setup-admin test coverage lint security security-sast security-deps security-secrets frontend-e2e build sync debug frontend-install frontend-build docker-build db-upgrade compose-up compose-down compose-logs compose-collector compose-setup-admin openapi openapi-check android-test android-link-test android-device-test android-smoke android-lock compose-backup compose-restore-check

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

coverage:
	@# Tests with branch coverage; writes app/backend/coverage.xml for SonarQube Cloud.
	PYTHONPATH=app/backend/src $(UV) run --project app/backend -- pytest -c app/backend/pytest.ini -q \
		--cov=app/backend/src --cov-branch --cov-report=term --cov-report=xml:app/backend/coverage.xml

# Security tools are pinned here and in .github/workflows/security.yml (ADR 0026).
BANDIT_VERSION ?= 1.9.4
PIP_AUDIT_VERSION ?= 2.10.1
GITLEAKS ?= gitleaks

security: security-sast security-deps security-secrets

security-sast:
	@# Python SAST: fails on any finding, low severity included, of medium confidence or more.
	$(UV) tool run --python 3.11 bandit==$(BANDIT_VERSION) -c app/backend/pyproject.toml -r app/backend/src \
		--severity-level low --confidence-level medium -q

security-deps:
	@# Known vulnerabilities in every locked Python package (runtime and dev) and npm package.
	$(UV) export --project app/backend --frozen --all-groups --no-emit-project --no-hashes -q -o /tmp/mpp-requirements.txt
	$(UV) tool run --python 3.11 pip-audit==$(PIP_AUDIT_VERSION) --strict --disable-pip --no-deps -r /tmp/mpp-requirements.txt
	$(NPM) audit --prefix app/frontend --audit-level=low

security-secrets:
	@# Whole git history, with the reviewed false positives in .gitleaksignore.
	$(GITLEAKS) git . --redact --no-banner

openapi:
	@# Regenerate the /api/v1 client contract (ADR 0022); commit docs/api/openapi-v1.json.
	PYTHONPATH=app/backend/src $(UV) run --project app/backend -- python -m api_contract export

openapi-check:
	PYTHONPATH=app/backend/src $(UV) run --project app/backend -- python -m api_contract check

# Android app (ADR 0031). The Android SDK is needed for everything but android-link-test.
GRADLE = app/android/gradlew -p app/android --console=plain
ANDROID_HARNESS = PYTHONPATH=app/backend/src:app/backend/tests $(UV) run --project app/backend -- python app/backend/tests/android_harness.py

android-test:
	@# Android lint and JVM tests of the app, with coverage for SonarQube Cloud.
	$(GRADLE) :link:test :app:lintRelease :app:testDebugUnitTest koverXmlReport

android-link-test:
	@# The app's link code against the chart's nginx and the real API: pairing, unlock, reads, renewal, revocation.
	PECULE_ANDROID_TEST="./gradlew --console=plain :link:test --tests *RealGatewayTest" $(ANDROID_HARNESS)

ANDROID_LOCK_HOME ?= $(CURDIR)/app/android/build/lock-home
android-lock:
	@# After changing a version: records the exact versions in the APK and the checksum of every build dependency.
	@# An empty Gradle home: a file that Gradle already knows would be left out, and refused on another computer.
	rm -rf $(ANDROID_LOCK_HOME)/caches app/android/gradle/verification-metadata.xml
	GRADLE_USER_HOME=$(ANDROID_LOCK_HOME) $(GRADLE) --no-daemon :app:dependencies --write-locks -q > /dev/null
	cp app/android/gradle/verification-seed.xml app/android/gradle/verification-metadata.xml
	GRADLE_USER_HOME=$(ANDROID_LOCK_HOME) $(GRADLE) --no-daemon --write-verification-metadata sha256 --no-build-cache --rerun-tasks :link:test :app:lintRelease :app:testDebugUnitTest :app:assembleRelease :app:assembleDebugAndroidTest koverXmlReport

android-smoke:
	@# The release build, shrunk as the owner installs it, starts on the connected virtual phone.
	app/android/smoke.sh

android-device-test:
	@# The app on the connected virtual phone (10.0.2.2 is this computer), against the same nginx and API.
	PECULE_PHONE_HOST=10.0.2.2 PECULE_CONTROL_PORT=8765 \
	PECULE_ANDROID_TEST="./gradlew --console=plain :app:connectedDebugAndroidTest -Pandroid.testInstrumentationRunnerArguments.harness=10.0.2.2:8765" $(ANDROID_HARNESS)

lint:
	$(UV) run --project app/backend -- ruff check app/backend/src app/backend/tests app/backend/migrations

PLAYWRIGHT_IMAGE ?= mcr.microsoft.com/playwright:v1.66.0-noble
# Browser tests for the dashboard, with the API mocked; runs in the pinned
# Playwright image (matches @playwright/test in app/frontend/package.json).
frontend-e2e:
	$(DOCKER) run --rm --ipc=host -u "$$(id -u):$$(id -g)" -e HOME=/tmp -e npm_config_cache=/tmp/.npm -e CI=1 -e SCREENSHOTS -e E2E_COVERAGE \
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

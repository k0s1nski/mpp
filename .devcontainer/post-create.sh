#!/usr/bin/env bash
# Installs the backend and frontend toolchains used by the make targets.
set -euo pipefail

command -v uv >/dev/null || pipx install uv
uv sync --project app/backend
(cd app/frontend && npm ci && npx playwright install --with-deps chromium)

echo "Ready: make test, make e2e, make up (see README)."

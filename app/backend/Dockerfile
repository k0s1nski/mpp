# Base images are pinned by digest; Dependabot proposes updates (ADR 0026).
FROM python:3.11-slim@sha256:d53230baf257e695b3d3096b8bfe47bb24ebde171eb74b9d3c5164cf017849cf

# Pinned uv binary; dependencies are installed exactly as locked in uv.lock.
COPY --from=ghcr.io/astral-sh/uv:0.11.14@sha256:1025398289b62de8269e70c45b91ffa37c373f38118d7da036fb8bb8efc85d97 /uv /usr/local/bin/uv

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_NO_CACHE=1 \
    UV_PYTHON=/usr/local/bin/python \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/app/backend/.venv \
    PATH=/app/backend/.venv/bin:$PATH \
    LOG_DIR=/tmp/trading-back-logs \
    TRADING_REPOSITORY_ROOT=/app/backend \
    WEBSOCKET_HOST=0.0.0.0 \
    WEBSOCKET_PORT=8000

# Take the Debian security fixes released since the base image was built, and drop the
# system pip/setuptools/wheel: the app runs from its own uv virtual environment.
RUN apt-get update \
    && apt-get -y upgrade \
    && rm -rf /var/lib/apt/lists/* \
    && python -m pip uninstall -y pip setuptools wheel

WORKDIR /app/backend

# Dependencies first so this layer is cached across source-only changes.
COPY app/backend/pyproject.toml app/backend/uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

COPY app/backend/src ./src
COPY app/backend/alembic.ini ./
COPY app/backend/migrations ./migrations
COPY app/backend/docker-entrypoint.py ./

# uv is only needed to build: removed afterwards, with its Rust dependencies.
RUN uv sync --frozen --no-dev --no-editable \
    && rm -f /usr/local/bin/uv \
    && groupadd --system app \
    && useradd --system --gid app --home-dir /app app \
    && chown -R app:app /app/backend/src

# The entrypoint starts as root only to copy the mounted secrets into a private
# directory, then drops to the `app` user before exec (docker-entrypoint.py);
# Kubernetes bypasses it and runs the pod as non-root. Accepted in .trivyignore.yaml.
USER root

EXPOSE 8000
ENTRYPOINT ["python", "docker-entrypoint.py"]
CMD ["python", "-m", "main"]

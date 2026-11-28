FROM python:3.11-slim

# Pinned uv binary; dependencies are installed exactly as locked in uv.lock.
COPY --from=ghcr.io/astral-sh/uv:0.11.14 /uv /usr/local/bin/uv

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON=/usr/local/bin/python \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/app/backend/.venv \
    PATH=/app/backend/.venv/bin:$PATH \
    LOG_DIR=/tmp/trading-back-logs \
    TRADING_REPOSITORY_ROOT=/app/backend \
    WEBSOCKET_HOST=0.0.0.0 \
    WEBSOCKET_PORT=8000

WORKDIR /app/backend

# Dependencies first so this layer is cached across source-only changes.
COPY app/backend/pyproject.toml app/backend/uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

COPY app/backend/src ./src
COPY app/backend/alembic.ini ./
COPY app/backend/migrations ./migrations
COPY app/backend/docker-entrypoint.py ./

RUN uv sync --frozen --no-dev --no-editable \
    && groupadd --system app \
    && useradd --system --gid app --home-dir /app app \
    && chown -R app:app /app/backend/src

USER root

EXPOSE 8000
ENTRYPOINT ["python", "docker-entrypoint.py"]
CMD ["python", "-m", "main"]

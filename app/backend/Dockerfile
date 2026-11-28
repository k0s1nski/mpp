FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    LOG_DIR=/tmp/trading-back-logs \
    TRADING_REPOSITORY_ROOT=/app/backend \
    WEBSOCKET_HOST=0.0.0.0 \
    WEBSOCKET_PORT=8000

WORKDIR /app/backend

COPY app/backend/pyproject.toml ./
COPY app/backend/src ./src
COPY app/backend/alembic.ini ./
COPY app/backend/migrations ./migrations
COPY app/backend/docker-entrypoint.py ./

RUN pip install --no-cache-dir . \
    && groupadd --system app \
    && useradd --system --gid app --home-dir /app app \
    && chown -R app:app /app/backend/src

USER root

EXPOSE 8000
ENTRYPOINT ["python", "docker-entrypoint.py"]
CMD ["python", "-m", "main"]

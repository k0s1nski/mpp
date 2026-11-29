#!/usr/bin/env python3
"""FastAPI application entry point."""

from contextlib import asynccontextmanager
import os

import uvicorn
from fastapi import FastAPI

from api.accounts import router as accounts_router
from api.collection import router as collection_router
from api.health import router as health_router
from api.holdings import router as holdings_router
from api.instruments import router as instruments_router
from api.news import router as news_router
from api.portfolio import router as portfolio_router
from api.settings import router as settings_router
from api.signals import router as signals_router
from api.transactions import router as transactions_router
from config import WEBSOCKET_HOST, WEBSOCKET_PORT
from database.init_db import init_database
from utils.logger import get_logger

logger = get_logger("main")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    logger.info("Starting up Trading Backend application...")
    try:
        init_database()
        logger.info("Database initialized successfully")
    except Exception:
        # Driver exceptions can contain database URLs and credentials.
        logger.error("Application startup failed during database initialization.")
        raise
    yield


app = FastAPI(
    title="Trading Back",
    description="Portfolio tracking and decision support API",
    lifespan=lifespan,
)
app.include_router(health_router)
app.include_router(settings_router)
app.include_router(collection_router)
app.include_router(accounts_router)
app.include_router(instruments_router)
app.include_router(transactions_router)
app.include_router(portfolio_router)
app.include_router(holdings_router)
app.include_router(signals_router)
app.include_router(news_router)


@app.get("/")
def root():
    """Return API service metadata; the React UI is served by the frontend."""
    return {"service": "Trading Back API"}


if __name__ == "__main__":
    uvicorn.run(
        "main:app",
        host=WEBSOCKET_HOST,
        port=WEBSOCKET_PORT,
        reload=os.getenv("UVICORN_RELOAD", "false").lower() == "true",
    )

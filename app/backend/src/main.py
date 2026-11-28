#!/usr/bin/env python3
"""FastAPI application entry point."""

import os

import uvicorn
from fastapi import FastAPI

from agents import update_stocks_workflow
from api.collection import router as collection_router
from api.mcp_settings import router as mcp_settings_router
from api.news import router as news_router
from api.portfolio import router as portfolio_router
from api.settings import router as settings_router
from api.websocket_handler import router
import database.init_db as database
from database.init_db import init_database
from utils.logger import get_logger

logger = get_logger("main")

app = FastAPI(title="Trading Back", description="FastAPI trading backend with WebSocket support")
app.include_router(router)
app.include_router(portfolio_router)
app.include_router(collection_router)
app.include_router(settings_router)
app.include_router(mcp_settings_router)
app.include_router(news_router)


@app.on_event("startup")
def startup_event():
    logger.info("Starting up Trading Backend application...")
    try:
        init_database()
        logger.info("Database initialized successfully")
    except Exception:
        # Driver exceptions can contain database URLs and credentials.
        logger.error("Application startup failed during database initialization.")
        raise


@app.get("/")
def root():
    """Return API service metadata; the React UI is served by the frontend."""
    return {"service": "Trading Back API"}


@app.post("/run-agent")
def run_agent():
    try:
        update_stocks_workflow()
        return {"status": "success", "message": "Agent workflow completed"}
    except Exception as error:
        return {"status": "error", "message": str(error)}


if __name__ == "__main__":
    init_database()
    uvicorn.run(
        "main:app",
        host=database.ACTIVE_WEBSOCKET_HOST,
        port=database.ACTIVE_WEBSOCKET_PORT,
        reload=os.getenv("UVICORN_RELOAD", "false").lower() == "true",
    )

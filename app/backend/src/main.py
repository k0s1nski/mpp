#!/usr/bin/env python3
"""FastAPI application entry point."""

from contextlib import asynccontextmanager
import os

import uvicorn
from fastapi import Depends, FastAPI

from api.accounts import router as accounts_router
from api.assistant import router as assistant_router
from api.devices import gate_router, pairing_router, phone_router, security_router
from api.groups import router as groups_router
from api.auth import router as auth_router
from api.banking import public_router as banking_callback_router
from api.banking import router as banking_router
from api.cash import categories_router
from api.cash import router as cash_router
from api.collection import router as collection_router
from api.health import router as health_router
from api.imports import router as imports_router
from api.history import imports_router as history_imports_router
from api.history import runs_router
from api.holdings import router as holdings_router
from api.instruments import router as instruments_router
from api.insights import router as insights_router
from api.news import router as news_router
from api.portfolio import router as portfolio_router
from api.settings import router as settings_router
from api.signals import router as signals_router
from api.transactions import router as transactions_router
from api.users import router as users_router
from api.todo import router as todo_router
from api.push import router as push_router
from api_version import ApiVersionMiddleware
from auth.dependency import require_user
from auth.mobile_door import MobileDoorMiddleware
from config import TRUSTED_PROXIES, WEBSOCKET_HOST, WEBSOCKET_PORT
from database.init_db import init_database
from jobs import intrusion_alerts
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
    # ADR 0025: the API runs the daily collection and the bank syncs itself, and catches up after downtime.
    from jobs import scheduler as scheduler_module

    scheduler = scheduler_module.Scheduler() if scheduler_module.enabled() else None
    if scheduler is not None:
        scheduler.start()
    yield
    if scheduler is not None:
        scheduler.stop()


# Before the first request: a refused attempt must never go unannounced (ADR 0031).
intrusion_alerts.install()

app = FastAPI(
    title="Trading Back",
    description="Portfolio tracking and decision support API",
    lifespan=lifespan,
)
app.include_router(health_router)
# Login, tokens and enrolment decide per route which of them need a user.
app.include_router(auth_router)
# The bank's redirect back after consent: no session cookie arrives with it (api/banking.py).
app.include_router(banking_callback_router)
# Phones (ADR 0031): each route checks the gateway, the certificate or the pairing secret by itself.
for _router in (gate_router, pairing_router, phone_router):
    app.include_router(_router)
# Everything else needs a signed-in user (ADR 0021); tests/test_routes_protected.py walks app.routes.
_signed_in = [Depends(require_user)]
for _router in (users_router, settings_router, collection_router, accounts_router, groups_router, instruments_router,
                transactions_router, portfolio_router, holdings_router, signals_router, news_router, history_imports_router, imports_router,
                banking_router, cash_router, categories_router, runs_router, todo_router, push_router, insights_router, assistant_router,
                security_router):
    app.include_router(_router, dependencies=_signed_in)


# What a phone may ask at all, whatever the route decides (ADR 0031). Added first, so it sees unversioned paths.
app.add_middleware(MobileDoorMiddleware)
# /api/v1/... is served by the same routes (ADR 0022); /api stays as its alias.
app.add_middleware(ApiVersionMiddleware)


@app.get("/", dependencies=_signed_in)
def root():
    """Return API service metadata; the React UI is served by the frontend."""
    return {"service": "Trading Back API"}


if __name__ == "__main__":
    uvicorn.run(
        "main:app",
        host=WEBSOCKET_HOST,
        port=WEBSOCKET_PORT,
        reload=os.getenv("UVICORN_RELOAD", "false").lower() == "true",
        # Believe X-Forwarded-For/Proto only from the frontend and edge nginx.
        proxy_headers=True,
        forwarded_allow_ips=",".join(TRUSTED_PROXIES),
    )

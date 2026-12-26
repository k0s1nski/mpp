"""What the phones' door serves (ADR 0031): a short list, whatever each route would decide.

The app reads; it changes nothing on the server but its own session. Login,
users, settings, imports and exports do not exist on this door, so a stolen
phone or a flaw in one of those routes gives nothing there.
"""

from __future__ import annotations

import re

from starlette.concurrency import run_in_threadpool
from starlette.requests import HTTPConnection
from starlette.responses import JSONResponse

from auth.gateway import MOBILE_ZONES, door

_READ = (
    "/api/auth/me", "/api/accounts", "/api/accounts/balances", "/api/accounts/history", "/api/groups",
    "/api/portfolio", "/api/portfolio/performance", "/api/portfolio/allocation", "/api/portfolio/digest",
    "/api/cash-movements", "/api/cash-movements/summary", "/api/cash-movements/trend", "/api/categories",
    "/api/todo", "/api/signals", "/api/income", "/api/device/alerts",
)
_READ_PATTERNS = (re.compile(r"/api/holdings/\d{1,9}"),)
_WRITE = (
    "/api/pairing/enrol", "/api/pairing/collect",
    "/api/device/challenge", "/api/device/unlock", "/api/device/lock", "/api/device/renew",
)


def served(method: str, path: str) -> bool:
    if method == "GET":
        return path in _READ or any(pattern.fullmatch(path) for pattern in _READ_PATTERNS)
    return method == "POST" and path in _WRITE


class MobileDoorMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] in ("http", "websocket"):
            here = door(HTTPConnection(scope))
            if here.zone in MOBILE_ZONES and scope["path"] != "/internal/gate" and not (
                    scope["type"] == "http" and served(scope["method"], scope["path"])):
                await run_in_threadpool(_record, here)
                if scope["type"] == "http":
                    await JSONResponse({"detail": "Not Found"}, status_code=404)(scope, receive, send)
                else:
                    await send({"type": "websocket.close", "code": 1008})
                return
        await self.app(scope, receive, send)


def _record(here) -> None:
    from database.init_db import SessionLocal
    from services import intrusion

    with SessionLocal() as session:
        intrusion.record(session, here.address, "forbidden_route", here.zone)

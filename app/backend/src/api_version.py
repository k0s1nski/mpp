"""``/api/v1`` (ADR 0022): the versioned prefix of the API.

Routes are declared once under ``/api``; this ASGI wrapper serves ``/api/v1/...``
as the same route, so both prefixes answer alike while ``/api`` stays as the
alias of the current version for the web dashboard.
"""

from __future__ import annotations

VERSION_PREFIX = "/api/v1"
UNVERSIONED_PREFIX = "/api"


class ApiVersionMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] in ("http", "websocket"):
            path = scope.get("path", "")
            if path == VERSION_PREFIX or path.startswith(VERSION_PREFIX + "/"):
                scope = dict(scope)
                scope["path"] = UNVERSIONED_PREFIX + path[len(VERSION_PREFIX):]
                raw = scope.get("raw_path")
                if raw is not None and raw.startswith(VERSION_PREFIX.encode()):
                    scope["raw_path"] = UNVERSIONED_PREFIX.encode() + raw[len(VERSION_PREFIX):]
        await self.app(scope, receive, send)

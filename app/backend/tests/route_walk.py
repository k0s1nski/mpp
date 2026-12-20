"""Every API route of the app as (method, path), whatever FastAPI's route tree looks like.

FastAPI up to 0.13x copies included routes into ``app.routes`` as ``APIRoute``s; newer
releases keep each included router as one entry whose ``effective_route_contexts()``
yields its routes with the prefix applied.
"""

from __future__ import annotations

from collections.abc import Iterator

from fastapi.routing import APIRoute


def http_routes(app) -> Iterator[tuple[set[str], str]]:
    for route in app.routes:
        if isinstance(route, APIRoute):
            yield set(route.methods), route.path
        elif hasattr(route, "effective_route_contexts"):
            for context in route.effective_route_contexts():
                if isinstance(getattr(context, "original_route", None), APIRoute):
                    yield set(context.methods or ()), context.path


def route_paths(app) -> set[str]:
    return {path for _, path in http_routes(app)}

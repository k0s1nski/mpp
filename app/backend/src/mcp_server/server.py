"""Read-only stdio MCP server: lets Claude Desktop read positions, signals and performance.

Run with `make mcp` (or `python -m mcp_server.server` from app/backend/src). No tool writes anything.
"""

from __future__ import annotations

import os
from datetime import date

from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations
from sqlalchemy import func, select

from database.init_db import SessionLocal, init_database
from models.schema import Instrument
from services import holdings
from services.accounting import positions
from services.performance import performance
from services.serialize import serialize_position

READ_ONLY = ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False)

mcp = MCPServer(
    name="Trading Back",
    instructions=(
        "Portefeuille personnel (Euronext Paris, EUR) en lecture seule. Les montants sont des chaînes décimales en euros. "
        "Les signaux sont des règles déterministes avec leurs raisons, pas des conseils en investissement."
    ),
)


def _today() -> date:
    return date.today()


def list_positions() -> list[dict]:
    """Current positions per account: quantity, average cost (PMP), value, unrealised gain and after-tax figures."""
    with SessionLocal() as session:
        return [serialize_position(p) for p in positions(session, _today()) if p.quantity > 0]


def get_holding(symbol: str) -> dict:
    """Everything about one holding by symbol (e.g. SOP.PA): positions, signal with reasons, levels, events, prices."""
    with SessionLocal() as session:
        instrument = session.scalar(select(Instrument).where(func.upper(Instrument.symbol) == symbol.strip().upper()))
        detail = holdings.holding_detail(session, instrument.id, _today()) if instrument else None
    if detail is None:
        raise ValueError(f"Valeur inconnue : {symbol}")
    return detail


def get_signals() -> list[dict]:
    """Buy / sell / neutral signal for every held instrument, buy and sell zones first, with every reason."""
    with SessionLocal() as session:
        return holdings.signals(session, _today())


def get_performance() -> dict:
    """Annualised return (XIRR), time-weighted return (TWR) and the CAC 40 over the same period."""
    with SessionLocal() as session:
        result = performance(session, _today())
    series = result.pop("series")
    result["last_value"] = series[-1]["value"] if series else None
    result["last_invested"] = series[-1]["invested"] if series else None
    return result


for _tool in (list_positions, get_holding, get_signals, get_performance):
    mcp.tool(annotations=READ_ONLY)(_tool)


def main() -> None:
    # Never migrate from here; the API owns the schema. Logs go to stderr, stdout carries the protocol.
    os.environ.setdefault("TRADING_PROCESS_ROLE", "collector")
    init_database()
    mcp.run("stdio")


if __name__ == "__main__":
    main()

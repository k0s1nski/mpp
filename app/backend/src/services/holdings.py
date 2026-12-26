"""Everything the holding page (and the MCP server) shows for one instrument; database reads only."""

from __future__ import annotations

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from models.schema import CorporateEvent, FundamentalSnapshot, HoldingRule, Instrument, PriceDaily
from services import indicators
from services.accounting import positions
from services.explanations import latest_holding_explanation
from services.serialize import serialize_position
from services.signals import Thresholds, evaluate_holdings, serialize_signal

PRICE_POINTS = 400
# The dashboard chart goes back further, so older purchases show on the curve (about five years).
CHART_PRICE_POINTS = 1300
STATUS_ORDER = {"buy_zone": 0, "sell_zone": 1, "neutral": 2}


def _today() -> date:
    return date.today()


def serialize_rule(rule: HoldingRule | None) -> dict | None:
    if rule is None:
        return None
    return {"target_weight_pct": rule.target_weight_pct, "buy_below": rule.buy_below,
            "sell_above": rule.sell_above, "stop": rule.stop, "note": rule.note}


def signals(session: Session, as_of: date | None = None, account_ids: set[int] | None = None) -> list[dict]:
    as_of = as_of or _today()
    items = [serialize_signal(instrument, result, as_of)
             for instrument, result in evaluate_holdings(session, as_of, account_ids=account_ids)]
    return sorted(items, key=lambda item: (STATUS_ORDER[item["status"]], -abs(item["score"]), item["symbol"]))


def _prices(session: Session, instrument_id: int, as_of: date, t: Thresholds, limit: int) -> list[dict]:
    rows = session.execute(select(PriceDaily.date, PriceDaily.close).where(
        PriceDaily.instrument_id == instrument_id, PriceDaily.date <= as_of).order_by(PriceDaily.date)).all()
    closes = [row.close for row in rows]
    start = max(0, len(rows) - limit)
    return [{"date": row.date.isoformat(), "close": row.close,
             "sma50": indicators.sma(closes[: index + 1], t.sma_short),
             "sma200": indicators.sma(closes[: index + 1], t.sma_long)}
            for index, row in enumerate(rows) if index >= start]


def holding_detail(session: Session, instrument_id: int, as_of: date | None = None,
                   account_ids: set[int] | None = None, price_points: int = PRICE_POINTS) -> dict | None:
    """None when unknown, an index, or (with ``account_ids``) not held in any of those accounts."""
    as_of = as_of or _today()
    instrument = session.get(Instrument, instrument_id)
    if instrument is None or instrument.kind == "index":
        return None
    mine = [p for p in positions(session, as_of, include_closed=True, account_ids=account_ids)
            if p.instrument_id == instrument_id]
    if account_ids is not None and not mine:
        return None
    priced = session.get(Instrument, instrument.tracks_instrument_id) if instrument.tracks_instrument_id else instrument
    thresholds = Thresholds.from_settings()
    evaluated = evaluate_holdings(session, as_of, instrument_id, thresholds, account_ids=account_ids)
    snapshot = session.scalar(select(FundamentalSnapshot).where(FundamentalSnapshot.instrument_id == priced.id)
                              .order_by(FundamentalSnapshot.date.desc()).limit(1))
    events = session.scalars(select(CorporateEvent).where(CorporateEvent.instrument_id == priced.id,
                                                          CorporateEvent.date >= as_of).order_by(CorporateEvent.date))
    return {
        "as_of": as_of.isoformat(),
        "instrument": {"id": instrument.id, "symbol": instrument.symbol, "name": instrument.name, "kind": instrument.kind,
                       "isin": instrument.isin, "sector": priced.sector, "industry": priced.industry},
        "price_symbol": priced.symbol,
        "positions": [serialize_position(p) for p in mine if p.quantity > 0],
        "signal": serialize_signal(*evaluated[0], as_of) if evaluated else None,
        "explanation": latest_holding_explanation(session, instrument_id, as_of),
        "rule": serialize_rule(session.scalar(select(HoldingRule).where(HoldingRule.instrument_id == instrument_id))),
        "events_upcoming": [{"kind": e.kind, "date": e.date.isoformat(), "amount": e.amount} for e in events],
        "prices": _prices(session, priced.id, as_of, thresholds, price_points),
        "fundamentals_latest": None if snapshot is None else {
            "date": snapshot.date.isoformat(), "pe": snapshot.pe, "dividend_yield": snapshot.dividend_yield,
            "high_52w": snapshot.high_52w, "low_52w": snapshot.low_52w},
    }

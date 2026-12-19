"""Deterministic buy/sell signals for a months-to-years horizon (spec §5.4).

Every rule returns a Reason with a signed effect; the score is their sum.
score ≥ 2 → buy_zone, score ≤ −2 → sell_zone, otherwise neutral.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import date, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from models.schema import CorporateEvent, FundamentalSnapshot, HoldingRule, Instrument, PriceDaily, Signal
from runtime_settings import get_setting
from services import indicators
from services.accounting import Position, exposure_by_group, positions

BUY_ZONE, SELL_ZONE = 2, -2
STATUS_LABELS = {"buy_zone": "Zone d'achat", "sell_zone": "Zone de vente", "neutral": "Rien à faire"}
DRAWDOWN_TREND_LOOKBACK = 60
EVENT_LABELS = {"earnings": "Résultats", "ex_dividend": "Détachement du dividende",
                "dividend_payment": "Paiement du dividende"}


@dataclass
class Reason:
    rule: str
    value: float | str | None
    threshold: float | str | None
    effect: int
    text: str


@dataclass
class SignalResult:
    status: str
    score: int
    reasons: list[Reason] = field(default_factory=list)

    def reasons_json(self) -> list[dict[str, Any]]:
        return [asdict(reason) for reason in self.reasons]


@dataclass(frozen=True)
class Thresholds:
    sma_long: int = 200
    sma_short: int = 50
    slope_lookback: int = 20
    drawdown: float = 0.20
    extension: float = 0.30
    concentration: float = 0.15
    event_days: int = 14
    valuation_min_days: int = 365

    @classmethod
    def from_settings(cls) -> "Thresholds":
        defaults = cls()
        return cls(
            sma_long=int(get_setting("SIGNAL_SMA_LONG", defaults.sma_long)),
            sma_short=int(get_setting("SIGNAL_SMA_SHORT", defaults.sma_short)),
            drawdown=float(get_setting("SIGNAL_DRAWDOWN", defaults.drawdown)),
            extension=float(get_setting("SIGNAL_EXTENSION", defaults.extension)),
            concentration=float(get_setting("SIGNAL_CONCENTRATION", defaults.concentration)),
            event_days=int(get_setting("SIGNAL_EVENT_DAYS", defaults.event_days)),
        )


@dataclass
class SignalContext:
    closes: list[float]
    highs: list[float]
    today: date
    fundamentals_history: list[tuple[date, float | None, float | None]]  # (date, pe, dividend_yield)
    events: list[tuple[str, date]]
    rule: Any  # HoldingRule-like: target_weight_pct, buy_below, sell_above, stop
    weight: float | None  # fraction of the portfolio (group-wide for Sopra Steria)
    locked_all: bool
    next_unlock: date | None


def _pct(value: float) -> str:
    return f"{value * 100:.0f} %"


def _price_rules(ctx: SignalContext, t: Thresholds) -> list[Reason]:
    close = ctx.closes[-1] if ctx.closes else None
    long_sma = indicators.sma(ctx.closes, t.sma_long)
    if close is None or long_sma is None:
        return [Reason(rule, None, t.sma_long, 0, "Historique de prix insuffisant")
                for rule in ("trend", "drawdown", "extension")]
    reasons = []
    slope = indicators.sma_slope(ctx.closes, t.sma_short, t.slope_lookback)
    if close > long_sma and slope is not None and slope > 0:
        reasons.append(Reason("trend", close, long_sma, 1,
                              f"Cours au-dessus de la moyenne {t.sma_long} jours, moyenne {t.sma_short} jours en hausse"))
    elif close < long_sma and slope is not None and slope < 0:
        reasons.append(Reason("trend", close, long_sma, -1,
                              f"Cours sous la moyenne {t.sma_long} jours, moyenne {t.sma_short} jours en baisse"))
    else:
        reasons.append(Reason("trend", close, long_sma, 0, "Tendance sans direction nette"))

    high = indicators.high_52w(ctx.highs)
    fall = indicators.drawdown(close, high) if high else 0.0
    long_slope = indicators.sma_slope(ctx.closes, t.sma_long, DRAWDOWN_TREND_LOOKBACK)
    if fall >= t.drawdown and long_slope is not None and long_slope >= 0:
        reasons.append(Reason("drawdown", round(fall, 4), t.drawdown, 1,
                              f"{_pct(fall)} sous le plus haut sur un an, tendance de fond intacte"))
    else:
        reasons.append(Reason("drawdown", round(fall, 4), t.drawdown, 0, f"{_pct(fall)} sous le plus haut sur un an"))

    stretch = close / long_sma - 1
    if stretch >= t.extension:
        reasons.append(Reason("extension", round(stretch, 4), t.extension, -1,
                              f"Cours {_pct(stretch)} au-dessus de sa moyenne {t.sma_long} jours"))
    else:
        reasons.append(Reason("extension", round(stretch, 4), t.extension, 0,
                              f"Écart de {_pct(stretch)} avec la moyenne {t.sma_long} jours"))
    return reasons


def _valuation_rule(ctx: SignalContext, t: Thresholds) -> Reason:
    history = sorted(ctx.fundamentals_history)
    if not history or (history[-1][0] - history[0][0]).days < t.valuation_min_days:
        return Reason("valuation", None, t.valuation_min_days, 0, "Historique de valorisation insuffisant")
    _, pe_now, yield_now = history[-1]
    pes = [pe for _, pe, _ in history if pe is not None]
    if pe_now is not None and pes:
        rank = indicators.percentile_rank(pe_now, pes)
        if rank <= 1 / 3:
            return Reason("valuation", pe_now, round(rank, 2), 1, f"PER de {pe_now:.1f}, bas par rapport à son historique")
        if rank >= 2 / 3:
            return Reason("valuation", pe_now, round(rank, 2), -1, f"PER de {pe_now:.1f}, élevé par rapport à son historique")
        return Reason("valuation", pe_now, round(rank, 2), 0, f"PER de {pe_now:.1f}, dans sa moyenne")
    yields = [value for _, _, value in history if value is not None]
    if yield_now is not None and yields:
        rank = indicators.percentile_rank(yield_now, yields)
        if rank >= 2 / 3:
            return Reason("valuation", yield_now, round(rank, 2), 1, f"Rendement de {_pct(yield_now)}, haut pour ce titre")
        if rank <= 1 / 3:
            return Reason("valuation", yield_now, round(rank, 2), -1, f"Rendement de {_pct(yield_now)}, bas pour ce titre")
        return Reason("valuation", yield_now, round(rank, 2), 0, f"Rendement de {_pct(yield_now)}, dans sa moyenne")
    return Reason("valuation", None, None, 0, "Pas de données de valorisation")


def _owner_rules(ctx: SignalContext) -> list[Reason]:
    rule, close = ctx.rule, ctx.closes[-1] if ctx.closes else None
    if rule is None or close is None:
        return []
    reasons = []
    if rule.buy_below is not None:
        hit = close <= rule.buy_below
        reasons.append(Reason("buy_below", close, rule.buy_below, 2 if hit else 0,
                              f"{'Sous' if hit else 'Au-dessus de'} votre seuil d'achat de {rule.buy_below:g} €"))
    if rule.sell_above is not None:
        hit = close >= rule.sell_above
        reasons.append(Reason("sell_above", close, rule.sell_above, -2 if hit else 0,
                              f"{'Au-dessus de' if hit else 'Sous'} votre objectif de vente de {rule.sell_above:g} €"))
    if rule.stop is not None:
        hit = close <= rule.stop
        reasons.append(Reason("stop", close, rule.stop, -2 if hit else 0,
                              f"Stop de {rule.stop:g} € {'atteint' if hit else 'non atteint'}"))
    return reasons


def _concentration_rule(ctx: SignalContext, t: Thresholds) -> Reason | None:
    if ctx.weight is None:
        return None
    limit = ctx.rule.target_weight_pct / 100 if ctx.rule is not None and ctx.rule.target_weight_pct else t.concentration
    if ctx.weight > limit:
        return Reason("concentration", round(ctx.weight, 4), limit, -1,
                      f"{_pct(ctx.weight)} du portefeuille, au-dessus de la limite de {_pct(limit)}")
    return Reason("concentration", round(ctx.weight, 4), limit, 0, f"{_pct(ctx.weight)} du portefeuille")


def _event_rules(ctx: SignalContext, t: Thresholds) -> list[Reason]:
    horizon = ctx.today + timedelta(days=t.event_days)
    return [Reason("event", day.isoformat(), t.event_days, 0, f"{EVENT_LABELS.get(kind, kind)} le {day.isoformat()}")
            for kind, day in sorted(ctx.events, key=lambda item: item[1]) if ctx.today <= day <= horizon]


def evaluate(ctx: SignalContext, t: Thresholds) -> SignalResult:
    reasons = _price_rules(ctx, t) + [_valuation_rule(ctx, t)] + _owner_rules(ctx)
    concentration = _concentration_rule(ctx, t)
    if concentration is not None:
        reasons.append(concentration)
    reasons += _event_rules(ctx, t)
    score = sum(reason.effect for reason in reasons)
    status = "buy_zone" if score >= BUY_ZONE else "sell_zone" if score <= SELL_ZONE else "neutral"
    if status == "sell_zone" and ctx.locked_all:
        status = "neutral"
        unlock = ctx.next_unlock.isoformat() if ctx.next_unlock else "date inconnue"
        reasons.append(Reason("locked", unlock, None, 0, f"Parts bloquées jusqu'au {unlock}"))
    return SignalResult(status, score, reasons)


# --- database side ------------------------------------------------------------------------------------------------


def _context(session: Session, instrument: Instrument, held: list[Position], weight: float | None,
             as_of: date) -> SignalContext:
    priced_id = instrument.tracks_instrument_id or instrument.id
    rows = session.execute(select(PriceDaily.close, PriceDaily.high).where(
        PriceDaily.instrument_id == priced_id, PriceDaily.date <= as_of).order_by(PriceDaily.date)).all()
    snapshots = session.execute(select(FundamentalSnapshot.date, FundamentalSnapshot.pe,
                                       FundamentalSnapshot.dividend_yield)
                                .where(FundamentalSnapshot.instrument_id == priced_id,
                                       FundamentalSnapshot.date <= as_of)).all()
    events = session.execute(select(CorporateEvent.kind, CorporateEvent.date).where(
        CorporateEvent.instrument_id == priced_id, CorporateEvent.date >= as_of)).all()
    rule = session.scalar(select(HoldingRule).where(HoldingRule.instrument_id == instrument.id))
    locked_all = bool(held) and all(p.locked_quantity >= p.quantity for p in held)
    next_unlock = min((p.next_unlock for p in held if p.next_unlock), default=None)
    return SignalContext(
        closes=[row.close for row in rows], highs=[row.high for row in rows], today=as_of,
        fundamentals_history=[(row.date, row.pe, row.dividend_yield) for row in snapshots],
        events=[(row.kind, row.date) for row in events], rule=rule, weight=weight,
        locked_all=locked_all, next_unlock=next_unlock,
    )


def evaluate_holdings(session: Session, as_of: date, instrument_id: int | None = None,
                      thresholds: Thresholds | None = None,
                      account_ids: set[int] | None = None) -> list[tuple[Instrument, SignalResult]]:
    """Signals for every held instrument (one per instrument, across accounts); reads the database only."""
    thresholds = thresholds or Thresholds.from_settings()
    held = [p for p in positions(session, as_of, account_ids=account_ids) if p.quantity > 0]
    exposure = exposure_by_group(held)
    results = []
    for held_id in sorted({p.instrument_id for p in held}):
        if instrument_id is not None and held_id != instrument_id:
            continue
        mine = [p for p in held if p.instrument_id == held_id]
        group_weight = exposure.get(mine[0].group)
        weight = float(group_weight) / 100 if group_weight is not None else None
        instrument = session.get(Instrument, held_id)
        results.append((instrument, evaluate(_context(session, instrument, mine, weight, as_of), thresholds)))
    return results


def compute_signals(session: Session, as_of: date, instrument_id: int | None = None) -> int:
    count = 0
    for instrument, result in evaluate_holdings(session, as_of, instrument_id):
        row = session.scalar(select(Signal).filter_by(instrument_id=instrument.id, date=as_of))
        if row is None:
            row = Signal(instrument_id=instrument.id, date=as_of)
            session.add(row)
        row.status, row.score, row.reasons = result.status, result.score, result.reasons_json()
        count += 1
    session.flush()
    return count


def serialize_signal(instrument: Instrument, result: SignalResult, as_of: date) -> dict:
    return {"instrument_id": instrument.id, "symbol": instrument.symbol, "name": instrument.name,
            "date": as_of.isoformat(), "status": result.status, "score": result.score,
            "reasons": result.reasons_json()}

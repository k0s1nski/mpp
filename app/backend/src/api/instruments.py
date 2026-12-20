from __future__ import annotations

import datetime as dt
from datetime import date
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from api.settings import require_same_origin
from database.init_db import get_session
from jobs.daily_collection import run_collection
from models.schema import FundNav, Instrument
from services.market_data import ProviderError, get_market_data_provider
from utils.logger import get_logger

router = APIRouter(prefix="/api/instruments", tags=["instruments"])
logger = get_logger("instruments_api")


class InstrumentIn(BaseModel):
    symbol: str = Field(min_length=1, max_length=32)
    name: str = Field(min_length=1, max_length=200)
    kind: Literal["share", "fund"] = "share"
    tracks_symbol: str | None = Field(default=None, max_length=32)


class InstrumentPatch(BaseModel):
    # Yearly ongoing charges (TER) in % of the amount held; null clears it (ADR 0027).
    ongoing_charges_pct: Decimal | None = Field(default=None, ge=0, le=10, max_digits=6, decimal_places=4)


class NavIn(BaseModel):
    date: dt.date
    nav: Decimal = Field(gt=0)


def serialize_instrument(instrument: Instrument) -> dict:
    return {
        "id": instrument.id, "symbol": instrument.symbol, "name": instrument.name, "isin": instrument.isin,
        "kind": instrument.kind, "sector": instrument.sector, "industry": instrument.industry,
        "tracks_instrument_id": instrument.tracks_instrument_id,
        "ongoing_charges_pct": None if instrument.ongoing_charges_pct is None else str(instrument.ongoing_charges_pct),
    }


def _collect(instrument_id: int) -> None:
    try:
        run_collection(instrument_id=instrument_id, trigger="api")
    except Exception:
        logger.exception("Background collection failed for instrument %s", instrument_id)


def _get_or_create(db: Session, symbol: str, name: str, kind: str) -> tuple[Instrument, bool]:
    instrument = db.scalar(select(Instrument).where(Instrument.symbol == symbol))
    if instrument is not None:
        return instrument, False
    instrument = Instrument(symbol=symbol, name=name, kind=kind)
    db.add(instrument)
    db.flush()
    return instrument, True


@router.get("/search")
def search_instruments(query: str = Query(min_length=1, max_length=80)) -> list[dict]:
    try:
        matches = get_market_data_provider().search(query.strip())
    except ProviderError:
        raise HTTPException(status_code=502, detail="La recherche Yahoo Finance a échoué.") from None
    return [{"symbol": m.symbol, "name": m.name, "exchange": m.exchange, "kind": m.kind} for m in matches]


@router.get("")
def list_instruments(db: Session = Depends(get_session)) -> list[dict]:
    rows = db.scalars(select(Instrument).where(Instrument.kind != "index").order_by(Instrument.id))
    return [serialize_instrument(instrument) for instrument in rows]


@router.post("", dependencies=[Depends(require_same_origin)])
def create_instrument(payload: InstrumentIn, response: Response, background_tasks: BackgroundTasks,
                      db: Session = Depends(get_session)) -> dict:
    symbol = payload.symbol.strip().upper()
    if payload.kind == "fund" and not payload.tracks_symbol:
        raise HTTPException(status_code=422, detail="Un fonds doit indiquer l'action qu'il suit.")
    instrument, created = _get_or_create(db, symbol, payload.name.strip(), payload.kind)
    if payload.kind == "fund" and created:
        tracked_symbol = payload.tracks_symbol.strip().upper()
        tracked, _ = _get_or_create(db, tracked_symbol, tracked_symbol, "share")
        instrument.tracks_instrument_id = tracked.id
    db.commit()
    response.status_code = status.HTTP_201_CREATED if created else status.HTTP_200_OK
    if created:
        background_tasks.add_task(_collect, instrument.id)
    return serialize_instrument(instrument)


@router.patch("/{instrument_id}", dependencies=[Depends(require_same_origin)])
def update_instrument(instrument_id: int, payload: InstrumentPatch, db: Session = Depends(get_session)) -> dict:
    instrument = db.get(Instrument, instrument_id)
    if instrument is None:
        raise HTTPException(status_code=404, detail="Instrument introuvable.")
    if "ongoing_charges_pct" in payload.model_fields_set:
        instrument.ongoing_charges_pct = payload.ongoing_charges_pct
    db.commit()
    return serialize_instrument(instrument)


def _fund(db: Session, instrument_id: int) -> Instrument:
    instrument = db.get(Instrument, instrument_id)
    if instrument is None:
        raise HTTPException(status_code=404, detail="Instrument introuvable.")
    if instrument.kind != "fund":
        raise HTTPException(status_code=422, detail="Une valeur liquidative ne s'applique qu'à un fonds.")
    return instrument


@router.get("/{instrument_id}/nav")
def list_navs(instrument_id: int, db: Session = Depends(get_session)) -> list[dict]:
    _fund(db, instrument_id)
    rows = db.scalars(select(FundNav).where(FundNav.instrument_id == instrument_id).order_by(FundNav.date))
    return [{"date": row.date.isoformat(), "nav": str(row.nav)} for row in rows]


@router.post("/{instrument_id}/nav", status_code=status.HTTP_201_CREATED,
             dependencies=[Depends(require_same_origin)])
def record_nav(instrument_id: int, payload: NavIn, db: Session = Depends(get_session)) -> dict:
    _fund(db, instrument_id)
    if payload.date > date.today():
        raise HTTPException(status_code=422, detail="La date ne peut pas être dans le futur.")
    row = db.scalar(select(FundNav).filter_by(instrument_id=instrument_id, date=payload.date))
    if row is None:
        row = FundNav(instrument_id=instrument_id, date=payload.date, nav=payload.nav, source="manual")
        db.add(row)
    else:
        row.nav = payload.nav
    db.commit()
    return {"date": row.date.isoformat(), "nav": str(row.nav)}

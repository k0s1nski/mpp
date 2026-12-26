"""Dividends, fees and the monthly report (ADR 0027): read-only views over the caller's accounts."""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query

from auth.dependency import AccountScope, account_scope
from database.init_db import get_session
from services.fees import fees
from services.income import income
from services.monthly_report import monthly_report, previous_month, yearly_report
from services.serialize import jsonable
from sqlalchemy.orm import Session

router = APIRouter(tags=["insights"])
Year = Query(None, ge=2000, le=2100)


@router.get("/api/income")
def read_income(year: int | None = Year, db: Session = Depends(get_session),
                scope: AccountScope = Depends(account_scope)) -> dict:
    today = date.today()
    return jsonable(income(db, year or today.year, today, scope.readable))


@router.get("/api/fees")
def read_fees(year: int | None = Year, db: Session = Depends(get_session),
              scope: AccountScope = Depends(account_scope)) -> dict:
    today = date.today()
    return jsonable(fees(db, year or today.year, today, scope.readable))


@router.get("/api/reports/monthly")
def read_monthly_report(month: str | None = Query(None, pattern=r"^\d{4}-(0[1-9]|1[0-2])$"),
                        db: Session = Depends(get_session), scope: AccountScope = Depends(account_scope)) -> dict:
    """``month`` as YYYY-MM; the previous month by default (the current one is not over)."""
    chosen = date(int(month[:4]), int(month[5:7]), 1) if month else previous_month(date.today())
    return jsonable(monthly_report(db, chosen, scope.readable))


@router.get("/api/reports/yearly")
def read_yearly_report(year: int | None = Year, db: Session = Depends(get_session),
                       scope: AccountScope = Depends(account_scope)) -> dict:
    """The current year by default, up to today (ADR 0030)."""
    today = date.today()
    if year is not None and year > today.year:
        raise HTTPException(status_code=422, detail="Cette année n'a pas commencé.")
    return jsonable(yearly_report(db, year or today.year, today, scope.readable))

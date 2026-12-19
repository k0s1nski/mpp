"""Enable Banking API client (ADR 0020): consent, session, balances, transactions.

Every call is signed with a short RS256 JWT (header ``kid`` = application id).
Errors carry a code only. Nothing here logs a session id, account uid, IBAN,
authorisation code or bank label: log lines name the endpoint kind and status.
"""

from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Iterator

import httpx
import jwt
from cryptography.hazmat.primitives import serialization

from utils.logger import get_logger

API_URL = "https://api.enablebanking.com"
TOKEN_LIFETIME = 3600
TIMEOUT = httpx.Timeout(30.0, connect=10.0)
MAX_PAGES = 200
logger = get_logger(__name__)
# httpx logs every request URL at INFO, and Enable Banking URLs carry session ids and account uids.
for _name in ("httpx", "httpcore"):
    logging.getLogger(_name).setLevel(logging.WARNING)


class EnableBankingError(RuntimeError):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


class RetryLater(EnableBankingError):
    """Rate limit, timeout or network failure: try again on the next run."""


class SessionExpired(EnableBankingError):
    """The consent ended or was revoked: the owner must reconnect the bank."""


class AccessRefused(EnableBankingError):
    """Enable Banking refused the application itself (not activated, wrong key or id, bank not allowed)."""


# Enable Banking error names are upper-case identifiers; anything else in a body is never logged.
_ERROR_NAME = re.compile(r"^[A-Z][A-Z0-9_]{2,63}$")


def _error_name(response: httpx.Response) -> str | None:
    try:
        body = response.json()
    except ValueError:
        return None
    name = body.get("error") if isinstance(body, dict) else None
    return name if isinstance(name, str) and _ERROR_NAME.match(name) else None


@dataclass(frozen=True)
class Aspsp:
    name: str
    country: str


@dataclass(frozen=True)
class SessionAccount:
    uid: str
    iban: str | None
    name: str | None
    currency: str | None
    cash_account_type: str | None = None


@dataclass(frozen=True)
class SessionInfo:
    session_id: str
    valid_until: datetime | None
    accounts: list[SessionAccount]


@dataclass(frozen=True)
class Balance:
    amount: Decimal
    currency: str
    balance_type: str | None
    reference_date: date | None


@dataclass(frozen=True)
class BankTransaction:
    entry_reference: str | None
    transaction_id: str | None
    amount: Decimal  # signed: + credit, - debit
    currency: str
    booking_date: date | None
    value_date: date | None
    status: str  # booked | pending | other
    label: str | None
    counterparty: str | None
    reference: str | None
    mcc: str | None
    bank_code: str | None


def _date(value) -> date | None:
    try:
        return date.fromisoformat(str(value)[:10]) if value else None
    except ValueError:
        return None


def _datetime(value) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None


def _amount(value) -> Decimal:
    try:
        result = Decimal(str((value or {}).get("amount")))
    except (InvalidOperation, AttributeError):
        raise EnableBankingError("invalid_response") from None
    if not result.is_finite():
        raise EnableBankingError("invalid_response")
    return result


_STATUS = {"BOOK": "booked", "PDNG": "pending"}


def _transaction(item: dict) -> BankTransaction:
    amount = abs(_amount(item.get("transaction_amount")))
    if item.get("credit_debit_indicator") == "DBIT":
        amount = -amount
    parties = item.get("creditor") if amount < 0 else item.get("debtor")
    remittance = item.get("remittance_information") or []
    code = item.get("bank_transaction_code") or {}
    return BankTransaction(
        entry_reference=item.get("entry_reference"),
        transaction_id=item.get("transaction_id"),
        amount=amount,
        currency=(item.get("transaction_amount") or {}).get("currency") or "EUR",
        booking_date=_date(item.get("booking_date")),
        value_date=_date(item.get("value_date")),
        status=_STATUS.get(item.get("status"), "other"),
        label=" ".join(str(part) for part in remittance).strip() or None,
        counterparty=(parties or {}).get("name"),
        reference=item.get("reference_number"),
        mcc=item.get("merchant_category_code"),
        bank_code=code.get("code") if isinstance(code, dict) else None,
    )


class EnableBankingClient:
    def __init__(self, app_id: str, private_key_pem: bytes, transport: httpx.BaseTransport | None = None,
                 base_url: str = API_URL):
        try:
            self._key = serialization.load_pem_private_key(private_key_pem, password=None)
        except (ValueError, TypeError):
            raise EnableBankingError("invalid_private_key") from None
        self._app_id = app_id
        self._http = httpx.Client(base_url=base_url, transport=transport, timeout=TIMEOUT)

    def _token(self) -> str:
        now = int(time.time())
        claims = {"iss": "enablebanking.com", "aud": "api.enablebanking.com", "iat": now, "exp": now + TOKEN_LIFETIME}
        return jwt.encode(claims, self._key, algorithm="RS256", headers={"kid": self._app_id, "typ": "JWT"})

    def _call(self, method: str, path: str, kind: str, *, json: dict | None = None, params: dict | None = None,
              headers: dict | None = None) -> dict:
        request_headers = {"Authorization": f"Bearer {self._token()}", **(headers or {})}
        try:
            response = self._http.request(method, path, json=json, params=params, headers=request_headers)
        except httpx.TimeoutException:
            logger.warning("Enable Banking %s timed out", kind)
            raise RetryLater("timeout") from None
        except httpx.HTTPError:
            logger.warning("Enable Banking %s network error", kind)
            raise RetryLater("network_error") from None
        status = response.status_code
        error_name = _error_name(response) if status >= 400 else None
        if error_name:
            logger.warning("Enable Banking %s -> %s %s", kind, status, error_name)
        else:
            logger.info("Enable Banking %s -> %s", kind, status)
        if status == 429:
            raise RetryLater("rate_limited")
        if status in (408, 502, 503, 504):
            raise RetryLater("unavailable")
        if status == 401 and kind in ("authorization", "aspsps"):
            raise AccessRefused("access_refused")
        if status == 401:
            raise SessionExpired("session_expired")
        if status == 403:
            raise AccessRefused("access_refused")
        if status == 404:
            raise EnableBankingError("not_found")
        if status == 422 or status == 400:
            raise EnableBankingError("rejected")
        if status >= 400:
            raise EnableBankingError("server_error")
        try:
            body = response.json()
        except ValueError:
            raise EnableBankingError("invalid_response") from None
        if not isinstance(body, dict):
            raise EnableBankingError("invalid_response")
        return body

    def aspsps(self, country: str) -> list[Aspsp]:
        """Banks Enable Banking offers for personal accounts in ``country``."""
        body = self._call("GET", "/aspsps", "aspsps", params={"country": country, "psu_type": "personal"})
        result = []
        for item in body.get("aspsps") or []:
            if isinstance(item, dict) and isinstance(item.get("name"), str) and isinstance(item.get("country"), str):
                result.append(Aspsp(item["name"], item["country"]))
        return result

    def start_authorization(self, aspsp_name: str, country: str, redirect_url: str, state: str,
                            valid_until: datetime) -> str:
        body = {"access": {"valid_until": valid_until.isoformat()}, "aspsp": {"name": aspsp_name, "country": country},
                "state": state, "redirect_url": redirect_url, "psu_type": "personal"}
        url = self._call("POST", "/auth", "authorization", json=body).get("url")
        if not isinstance(url, str) or not url.startswith("https://"):
            raise EnableBankingError("invalid_response")
        return url

    def create_session(self, code: str) -> SessionInfo:
        body = self._call("POST", "/sessions", "session", json={"code": code})
        session_id = body.get("session_id")
        if not isinstance(session_id, str) or not session_id:
            raise EnableBankingError("invalid_response")
        accounts = []
        for item in body.get("accounts") or []:
            if not isinstance(item, dict) or not item.get("uid"):
                continue
            accounts.append(SessionAccount(uid=str(item["uid"]), iban=(item.get("account_id") or {}).get("iban"),
                                           name=item.get("name"), currency=item.get("currency"),
                                           cash_account_type=item.get("cash_account_type")))
        return SessionInfo(session_id, _datetime((body.get("access") or {}).get("valid_until")), accounts)

    def delete_session(self, session_id: str) -> None:
        self._call("DELETE", f"/sessions/{session_id}", "session close")

    def balances(self, account_uid: str) -> list[Balance]:
        body = self._call("GET", f"/accounts/{account_uid}/balances", "balances")
        return [Balance(_amount(item.get("balance_amount")), (item.get("balance_amount") or {}).get("currency") or "EUR",
                        item.get("balance_type"), _date(item.get("reference_date")))
                for item in body.get("balances") or [] if isinstance(item, dict)]

    def transactions(self, account_uid: str, date_from: date, psu_headers: dict | None = None
                     ) -> Iterator[BankTransaction]:
        params: dict = {"date_from": date_from.isoformat()}
        for _ in range(MAX_PAGES):
            body = self._call("GET", f"/accounts/{account_uid}/transactions", "transactions", params=params,
                              headers=psu_headers)
            for item in body.get("transactions") or []:
                if isinstance(item, dict):
                    yield _transaction(item)
            key = body.get("continuation_key")
            if not key:
                return
            params = {"date_from": date_from.isoformat(), "continuation_key": key}
        raise EnableBankingError("too_many_pages")

    def close(self) -> None:
        self._http.close()

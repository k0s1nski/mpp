"""Enable Banking client (ADR 0020). No network: httpx MockTransport answers every call."""

import json
import logging
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from services.banking.enable_banking import (
    BankTransaction,
    EnableBankingClient,
    EnableBankingError,
    RetryLater,
    SessionExpired,
)
from services.banking.enable_banking import AccessRefused

APP_ID = "00000000-aaaa-bbbb-cccc-000000000000"
SESSION_ID = "sess-7f3e-secret"
ACCOUNT_UID = "acc-uid-91"


@pytest.fixture(autouse=True)
def _capture_module_logs(caplog):
    """The app logger does not propagate to the root logger: hand caplog's handler to it directly."""
    from services.banking import enable_banking

    enable_banking.logger.addHandler(caplog.handler)
    yield
    enable_banking.logger.removeHandler(caplog.handler)


@pytest.fixture(scope="module")
def key():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture(scope="module")
def pem(key):
    return key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())


def _client(pem, handler):
    return EnableBankingClient(APP_ID, pem, transport=httpx.MockTransport(handler))


def _tx(ref, amount, indicator="DBIT", status="BOOK", **extra):
    return {"entry_reference": ref, "transaction_amount": {"currency": "EUR", "amount": amount},
            "credit_debit_indicator": indicator, "status": status, "booking_date": "2026-11-02",
            "value_date": "2026-11-03", "remittance_information": ["CARTE 01/11 BOULANGERIE"],
            "creditor": {"name": "Boulangerie Exemple"}, "merchant_category_code": "5462", **extra}


def test_jwt_claims(pem, key):
    seen = {}

    def handler(request):
        seen["auth"] = request.headers["Authorization"]
        return httpx.Response(200, json={"url": "https://tilisy.example/start"})

    url = _client(pem, handler).start_authorization("BNP Paribas", "FR", "https://mpp.example/api/banking/callback",
                                                    "state-1", datetime.now(timezone.utc) + timedelta(days=90))
    assert url == "https://tilisy.example/start"
    token = seen["auth"].removeprefix("Bearer ")
    header = jwt.get_unverified_header(token)
    assert header["alg"] == "RS256" and header["kid"] == APP_ID
    claims = jwt.decode(token, key.public_key(), algorithms=["RS256"], audience="api.enablebanking.com")
    assert claims["iss"] == "enablebanking.com"
    assert 0 < claims["exp"] - claims["iat"] <= 3600


def test_authorization_body(pem):
    seen = {}

    def handler(request):
        seen["path"], seen["body"] = request.url.path, json.loads(request.content)
        return httpx.Response(200, json={"url": "https://tilisy.example/start"})

    until = datetime(2027, 3, 1, tzinfo=timezone.utc)
    _client(pem, handler).start_authorization("Revolut", "FR", "https://mpp.example/cb", "s", until)
    assert seen["path"] == "/auth"
    assert seen["body"] == {"access": {"valid_until": until.isoformat()}, "aspsp": {"name": "Revolut", "country": "FR"},
                            "state": "s", "redirect_url": "https://mpp.example/cb", "psu_type": "personal"}


def test_create_session(pem):
    def handler(request):
        assert json.loads(request.content) == {"code": "code-1"}
        return httpx.Response(200, json={
            "session_id": SESSION_ID, "access": {"valid_until": "2027-03-01T00:00:00+00:00"},
            "accounts": [{"uid": ACCOUNT_UID, "account_id": {"iban": "FR7600000000000000000000001"},
                          "name": "Compte chèques", "currency": "EUR", "cash_account_type": "CACC"}]})

    session = _client(pem, handler).create_session("code-1")
    assert session.session_id == SESSION_ID
    assert session.valid_until == datetime(2027, 3, 1, tzinfo=timezone.utc)
    assert [(a.uid, a.iban, a.name, a.currency) for a in session.accounts] == [
        (ACCOUNT_UID, "FR7600000000000000000000001", "Compte chèques", "EUR")]


def test_balances(pem):
    def handler(request):
        assert request.url.path == f"/accounts/{ACCOUNT_UID}/balances"
        return httpx.Response(200, json={"balances": [
            {"name": "x", "balance_amount": {"currency": "EUR", "amount": "1234.56"}, "balance_type": "CLBD",
             "reference_date": "2026-11-30"}]})

    [balance] = _client(pem, handler).balances(ACCOUNT_UID)
    assert (balance.amount, balance.currency, balance.balance_type, balance.reference_date) == (
        Decimal("1234.56"), "EUR", "CLBD", date(2026, 11, 30))


def test_pagination_follows_continuation_key(pem):
    calls = []

    def handler(request):
        calls.append(dict(request.url.params))
        if "continuation_key" not in request.url.params:
            return httpx.Response(200, json={"transactions": [_tx("r1", "12.40"), _tx("r2", "8.00", status="PDNG")],
                                             "continuation_key": "next-1"})
        return httpx.Response(200, json={"transactions": [_tx("r3", "1500.00", "CRDT")], "continuation_key": None})

    rows = list(_client(pem, handler).transactions(ACCOUNT_UID, date(2026, 9, 1), {"Psu-Ip-Address": "203.0.113.4"}))
    assert calls == [{"date_from": "2026-09-01"}, {"date_from": "2026-09-01", "continuation_key": "next-1"}]
    assert [(r.entry_reference, r.amount, r.status) for r in rows] == [
        ("r1", Decimal("-12.40"), "booked"), ("r2", Decimal("-8.00"), "pending"), ("r3", Decimal("1500.00"), "booked")]
    first = rows[0]
    assert isinstance(first, BankTransaction)
    assert (first.label, first.counterparty, first.mcc, first.value_date) == (
        "CARTE 01/11 BOULANGERIE", "Boulangerie Exemple", "5462", date(2026, 11, 3))


def test_psu_headers_are_sent(pem):
    seen = {}

    def handler(request):
        seen.update(request.headers)
        return httpx.Response(200, json={"transactions": []})

    list(_client(pem, handler).transactions(ACCOUNT_UID, date(2026, 9, 1), {"Psu-Ip-Address": "203.0.113.4"}))
    assert seen["psu-ip-address"] == "203.0.113.4"


def test_rate_limit_error_raises_retry_later(pem):
    def handler(request):
        return httpx.Response(429, json={"error": "ASPSP_RATE_LIMIT_EXCEEDED", "message": "slow down"})

    with pytest.raises(RetryLater) as error:
        _client(pem, handler).balances(ACCOUNT_UID)
    assert error.value.code == "rate_limited"


def test_expired_session_raises_session_expired(pem):
    def handler(request):
        return httpx.Response(401, json={"error": "EXPIRED_SESSION"})

    with pytest.raises(SessionExpired):
        _client(pem, handler).balances(ACCOUNT_UID)


def test_other_errors_carry_a_code_only(pem):
    def handler(request):
        return httpx.Response(500, json={"message": f"session {SESSION_ID} broke"})

    with pytest.raises(EnableBankingError) as error:
        _client(pem, handler).balances(ACCOUNT_UID)
    assert error.value.code == "server_error" and SESSION_ID not in str(error.value)


def test_network_error_is_retry_later(pem):
    def handler(request):
        raise httpx.ConnectError("down")

    with pytest.raises(RetryLater):
        _client(pem, handler).balances(ACCOUNT_UID)


def test_session_id_never_logged(pem, caplog):
    def handler(request):
        if request.method == "POST":
            return httpx.Response(200, json={"session_id": SESSION_ID, "access": {"valid_until": "2027-03-01T00:00:00Z"},
                                             "accounts": [{"uid": ACCOUNT_UID, "account_id": {"iban": "FR76X"}}]})
        if request.method == "DELETE":
            return httpx.Response(200, json={"message": "OK"})
        return httpx.Response(429, json={"error": "x"})

    caplog.set_level(logging.DEBUG)
    client = _client(pem, handler)
    client.create_session("code-1")
    client.delete_session(SESSION_ID)
    with pytest.raises(RetryLater):
        client.balances(ACCOUNT_UID)
    text = caplog.text + "".join(str(r.args) for r in caplog.records)
    assert SESSION_ID not in text and ACCOUNT_UID not in text and "FR76X" not in text and "code-1" not in text


def test_bad_private_key_is_refused():
    with pytest.raises(EnableBankingError) as error:
        EnableBankingClient(APP_ID, b"not a key")
    assert error.value.code == "invalid_private_key"


def test_pem_pasted_on_one_line_is_rebuilt(pem):
    from services.banking.keys import fingerprint, normalise_pem

    one_line = pem.decode().replace("\n", " ")
    rebuilt = normalise_pem(one_line)
    assert rebuilt.startswith("-----BEGIN PRIVATE KEY-----\n") and rebuilt.endswith("-----END PRIVATE KEY-----\n")
    assert serialization.load_pem_private_key(rebuilt.encode(), password=None)
    assert fingerprint(one_line) == fingerprint(pem.decode()) and len(fingerprint(rebuilt)) == 23


@pytest.mark.parametrize("text", ["", "hello", "-----BEGIN PRIVATE KEY-----!!!-----END PRIVATE KEY-----",
                                  "-----BEGIN PUBLIC KEY-----QUJD-----END PUBLIC KEY-----"])
def test_anything_else_is_refused_without_echo(text):
    from services.banking.keys import normalise_pem

    with pytest.raises(ValueError) as error:
        normalise_pem(text)
    assert text not in str(error.value) or not text


def test_refused_application_says_so_and_logs_only_the_error_name(pem, caplog):
    def handler(request):
        return httpx.Response(403, json={"error": "APPLICATION_NOT_ACTIVE", "message": f"app {APP_ID} for FR7612345"})

    caplog.set_level(logging.DEBUG)
    with pytest.raises(AccessRefused) as error:
        _client(pem, handler).start_authorization("BNP Paribas", "FR", "https://x.example/cb", "s",
                                                  datetime.now(timezone.utc))
    assert error.value.code == "access_refused"
    assert "APPLICATION_NOT_ACTIVE" in caplog.text and "FR7612345" not in caplog.text


def test_a_name_that_is_not_an_identifier_is_not_logged(pem, caplog):
    def handler(request):
        return httpx.Response(403, json={"error": "session sess-7f3e-secret"})

    caplog.set_level(logging.DEBUG)
    with pytest.raises(AccessRefused):
        _client(pem, handler).balances(ACCOUNT_UID)
    assert "sess-7f3e" not in caplog.text


def test_aspsps_lists_personal_banks(pem):
    def handler(request):
        assert request.url.path == "/aspsps" and dict(request.url.params) == {"country": "FR", "psu_type": "personal"}
        return httpx.Response(200, json={"aspsps": [{"name": "BNP Paribas", "country": "FR", "logo": "x"},
                                                    {"name": "Revolut", "country": "FR"}, {"bad": 1}]})

    assert [(a.name, a.country) for a in _client(pem, handler).aspsps("FR")] == [("BNP Paribas", "FR"), ("Revolut", "FR")]

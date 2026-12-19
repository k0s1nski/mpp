"""Trade Republic CSV export parser (ADR 0020). The fixture is invented, not owner data."""

from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from services.imports import ImportFormatError
from services.imports.trade_republic import parse_trade_republic

FIXTURE = Path(__file__).parent / "fixtures" / "trade_republic_sample.csv"
D = Decimal


@pytest.fixture(scope="module")
def preview():
    return parse_trade_republic(FIXTURE.read_bytes())


def _row(preview, external_id):
    return next(row for row in preview.rows if row.external_id == external_id)


def test_buy_includes_fee_and_tax(preview):
    buy = _row(preview, "tr-0002")
    assert (buy.target, buy.account_type, buy.kind) == ("transaction", "cto", "buy")
    assert (buy.isin, buy.quantity, buy.unit_price) == ("FR0000000001", D("10"), D("5"))
    # Fee and TTF both join the cost basis (fees + tax = 1.15).
    assert (buy.fees, buy.tax) == (D("1.00"), D("0.15"))
    assert buy.date == date(2026, 3, 3) and buy.name == "ACME SA"


def test_sell_quantity_is_positive(preview):
    sell = _row(preview, "tr-0003")
    assert (sell.kind, sell.quantity, sell.unit_price, sell.fees) == ("sell", D("4"), D("6"), D("1.00"))


def test_free_receipt_pairs_skipped(preview):
    assert not any(row.external_id in {"tr-0007", "tr-0008"} for row in preview.rows)
    assert not any(warning.row_number in {8, 9} for warning in preview.warnings)


def test_unpaired_delivery_is_a_warning(preview):
    assert not any(row.external_id == "tr-0011" for row in preview.rows)
    assert any(w.row_number == 12 and w.code == "unpaired_delivery" for w in preview.warnings)


def test_dividend_gross_and_withholding(preview):
    dividend = _row(preview, "tr-0004")
    assert (dividend.target, dividend.kind, dividend.amount, dividend.tax) == ("transaction", "dividend", D("2.54"), D("0.76"))
    assert dividend.isin == "FR0000000001"


def test_cash_rows_go_to_cash_movement(preview):
    interest = _row(preview, "tr-0005")
    assert (interest.target, interest.account_type, interest.kind, interest.amount) == ("cash_movement", "cash", "interest", D("1.23"))
    card = _row(preview, "tr-0006")
    assert (card.kind, card.amount, card.mcc, card.counterparty) == ("card", D("-12.40"), "5462", "Boulangerie Test")
    deposit = _row(preview, "tr-0001")
    assert (deposit.kind, deposit.amount, deposit.label) == ("transfer", D("500.00"), "Virement entrant")


def test_pea_account_type(preview):
    etf = _row(preview, "tr-0009")
    assert (etf.account_type, etf.kind, etf.quantity) == ("pea", "buy", D("2"))


def test_unknown_type_is_warning(preview):
    assert not any(row.external_id == "tr-0010" for row in preview.rows)
    assert any(w.row_number == 11 and w.code == "unknown_type" for w in preview.warnings)


def test_period_covers_the_file(preview):
    assert (preview.period_start, preview.period_end) == (date(2026, 3, 2), date(2026, 7, 3))
    assert preview.rows_total == 11


def test_unknown_header_refused():
    with pytest.raises(ImportFormatError) as error:
        parse_trade_republic(b'"Datum","Betrag"\n"2026-01-01","1"\n')
    assert error.value.code == "unknown_header"


def test_bom_file_still_parses():
    data = FIXTURE.read_bytes()
    assert parse_trade_republic(b"\xef\xbb\xbf" + data).rows_total == 11


def test_bad_number_is_a_row_error():
    lines = FIXTURE.read_text(encoding="utf-8").splitlines()
    broken = lines[2].replace('"10.0000000000"', '"dix"')
    preview = parse_trade_republic(("\n".join([lines[0], broken]) + "\n").encode())
    assert preview.rows == [] and preview.warnings[0].code == "invalid_number"
    assert preview.warnings[0].severity == "error"

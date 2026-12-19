"""Amundi employee savings exports (ADR 0020). All rows below are invented."""

from datetime import date, datetime
from decimal import Decimal
from io import BytesIO

import pytest
from openpyxl import Workbook

from services.imports import ImportFormatError
from services.imports.amundi import (
    PositionLine,
    excel_date,
    parse_amundi_operations,
    parse_amundi_positions,
    reconcile,
)

D = Decimal
OPERATION_HEADER = [
    "Date de comptabilisation de l'opération", "Libellé du mouvement", "Entreprise", "Dispositif d'épargne",
    "Nature* d'épargne", "Support de placement", "Prix unitaire / Valeur liquidative", "Quantité",
    "Montant net (2)", "Date de disponibilité",
]
# Header given by the owner; the empty second column comes from merged cells.
POSITION_HEADER = ["Libellé dispositif", None, "Libellé FCPE", "Échéance", "nombre de parts", "VL",
                   "Montant évalué", "Montant Total de l'échéance"]


def _xlsx(rows, title="Feuil1", preamble=()):
    book = Workbook()
    sheet = book.active
    sheet.title = title
    for row in (*preamble, *rows):
        sheet.append(list(row))
    buffer = BytesIO()
    book.save(buffer)
    return buffer.getvalue()


OPERATIONS = [
    OPERATION_HEADER,
    [46359, "SOUS/VVP Versement volontaire", "Exemple SA", "PEE", "Libre", "FCPE ACTIONS EXEMPLE", 40.5, 10, 405, 47818],
    [datetime(2026, 4, 2), "Intéressement", "Exemple SA", "PEE", "Intéressement", "FCPE MONETAIRE", 10, 25.5, 255, "01/04/2031"],
    ["15/05/2026", "OST/CAPIT Réinvestissement", "Exemple SA", "PEE", "", "FCPE ACTIONS EXEMPLE", 41, 0.25, 10.25, 47818],
    ["20/06/2026", "ARB Arbitrage", "Exemple SA", "PERECO", "", "FCPE MONETAIRE", 10.2, -5, -51, 73051],
    ["20/06/2026", "ARB Arbitrage", "Exemple SA", "PERECO", "", "FCPE DIVERSIFIE", 25.5, 2, 51, 73051],
    ["21/06/2026", "Abondement", "Exemple SA", "PEG", "", "FCPE ACTIONS EXEMPLE", 41, 1, 41, 47818],
    ["22/06/2026", "Remboursement", "Exemple SA", "PEE", "", "FCPE MONETAIRE", 10.3, -3, -30.9, None],
    ["23/06/2026", "Frais de tenue de compte", "Exemple SA", "PEE", "", "", None, None, -12, None],
]


@pytest.fixture(scope="module")
def operations():
    return parse_amundi_operations(_xlsx(OPERATIONS, "OpeJournal", preamble=[["Mes opérations"], []]))


def test_excel_serial_dates():
    assert excel_date(46359) == date(2026, 12, 3)
    assert excel_date(73051) is None  # far-future sentinel: retirement
    assert excel_date("01/04/2031") == date(2031, 4, 1)
    assert excel_date(None) is None


def test_type_mapping(operations):
    rows = {row.row_number: row for row in operations.rows}
    assert (rows[4].kind, rows[4].origin, rows[4].quantity, rows[4].unit_price) == ("buy", "voluntary", D("10"), D("40.5"))
    assert rows[4].plan == "pee" and rows[4].name == "FCPE ACTIONS EXEMPLE"
    assert rows[4].unlock_date == date(2030, 12, 1) and rows[4].date == date(2026, 12, 3)
    assert (rows[5].kind, rows[5].origin, rows[5].date) == ("buy", "profit_sharing", date(2026, 4, 2))
    assert (rows[6].kind, rows[6].origin) == ("buy", "reinvested_dividend")
    assert (rows[7].kind, rows[7].quantity, rows[7].unlock_date, rows[7].plan) == ("transfer_out", D("5"), None, "pereco")
    assert (rows[8].kind, rows[8].amount) == ("transfer_in", D("51"))
    assert (rows[9].kind, rows[9].origin, rows[9].plan) == ("buy", "employer_match", "peg")
    assert (rows[10].kind, rows[10].quantity) == ("sell", D("3"))
    assert [w.code for w in operations.warnings if w.row_number == 11] == ["unknown_type"]


def test_row_key_is_stable(operations):
    again = parse_amundi_operations(_xlsx(OPERATIONS, "OpeJournal", preamble=[["Mes opérations"], []]))
    assert [row.external_id for row in again.rows] == [row.external_id for row in operations.rows]
    assert len({row.external_id for row in operations.rows}) == len(operations.rows)
    # The key does not depend on where the row sits in the file.
    moved = parse_amundi_operations(_xlsx(OPERATIONS))
    assert {row.external_id for row in moved.rows} == {row.external_id for row in operations.rows}


def test_operations_header_is_found_or_refused():
    with pytest.raises(ImportFormatError) as error:
        parse_amundi_operations(_xlsx([["Date", "Montant"], ["01/01/2026", 1]]))
    assert error.value.code == "unknown_header"
    with pytest.raises(ImportFormatError) as error:
        parse_amundi_operations(b"not a workbook")
    assert error.value.code == "not_a_workbook"


def test_positions_snapshot():
    lines = parse_amundi_positions(_xlsx([
        POSITION_HEADER,
        ["PEE", None, "FCPE ACTIONS EXEMPLE", 47818, 62.5, 41.2, 2575, 2830],
        [None, None, "FCPE MONETAIRE", "01/12/2030", 25, 10.2, 255, None],  # merged plan cell
        ["Plan d'Epargne pour la Retraite COllectif", None, "FCPE DIVERSIFIE", "Retraite", 2, 25.6, 51.2, 51.2],
        ["Total", None, None, None, None, None, 2881.2, None],
    ], preamble=[["Mes avoirs par échéance"]]), as_of=date(2026, 12, 18))
    assert lines == [
        PositionLine(plan="pee", name="FCPE ACTIONS EXEMPLE", unlock_date=date(2030, 12, 1), units=D("62.5"), nav=D("41.2"), as_of=date(2026, 12, 18)),
        PositionLine(plan="pee", name="FCPE MONETAIRE", unlock_date=date(2030, 12, 1), units=D("25"), nav=D("10.2"), as_of=date(2026, 12, 18)),
        PositionLine(plan="pereco", name="FCPE DIVERSIFIE", unlock_date=None, units=D("2"), nav=D("25.6"), as_of=date(2026, 12, 18)),
    ]


def test_positions_header_is_refused_when_unknown():
    with pytest.raises(ImportFormatError) as error:
        parse_amundi_positions(_xlsx([["Fonds", "Parts"], ["X", 1]]), as_of=date(2026, 12, 18))
    assert error.value.code == "unknown_header"


def test_reconcile_proposes_opening_positions():
    history = parse_amundi_operations(_xlsx([
        OPERATION_HEADER,
        ["01/02/2026", "SOUS/VVP", "Exemple SA", "PEE", "", "FCPE A", 40, 50, 2000, 47818],
        ["01/02/2026", "SOUS/VVP", "Exemple SA", "PEE", "", "FCPE A", 40, 30, 1200, "01/06/2031"],
    ]))
    snapshot = [
        PositionLine("pee", "FCPE A", date(2030, 12, 1), D("62.5000"), D("41"), date(2026, 12, 18)),
        PositionLine("pee", "FCPE A", date(2031, 6, 1), D("30"), D("41"), date(2026, 12, 18)),
        PositionLine("pereco", "FCPE B", None, D("4"), D("20"), date(2026, 12, 18)),
    ]
    openings = reconcile(history, snapshot)
    assert [(o.plan, o.name, o.unlock_date, o.units) for o in openings] == [
        ("pee", "FCPE A", date(2030, 12, 1), D("12.5000")),
        ("pereco", "FCPE B", None, D("4")),
    ]


def test_reconcile_never_proposes_negative_units():
    history = parse_amundi_operations(_xlsx([
        OPERATION_HEADER, ["01/02/2026", "SOUS/VVP", "Exemple SA", "PEE", "", "FCPE A", 40, 50, 2000, 47818],
    ]))
    openings = reconcile(history, [PositionLine("pee", "FCPE A", date(2030, 12, 1), D("45"), D("41"), date(2026, 12, 18))])
    assert openings == []
    assert any(w.code == "history_exceeds_snapshot" for w in history.warnings)

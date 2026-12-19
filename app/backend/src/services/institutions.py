"""The institutions the app knows (ADR 0020); revision 20261219_0008 inserts the same rows."""

from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.engine import Connection

INSTITUTIONS = (
    # name, country, access, Enable Banking ASPSP name
    ("BNP Paribas", "FR", "enable_banking", "BNP Paribas"),
    ("Revolut", "FR", "enable_banking", "Revolut"),
    ("Trade Republic", "DE", "csv_trade_republic", None),
    ("Amundi", "FR", "xlsb_amundi", None),
)


def seed_institutions(connection: Connection) -> None:
    existing = {row[0] for row in connection.execute(text("SELECT name FROM institution"))}
    for name, country, access, aspsp in INSTITUTIONS:
        if name not in existing:
            connection.execute(text("INSERT INTO institution (name, country, access, aspsp_name) "
                                    "VALUES (:name, :country, :access, :aspsp)"),
                               {"name": name, "country": country, "access": access, "aspsp": aspsp})

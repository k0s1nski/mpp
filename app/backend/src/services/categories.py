"""Spending categories of bank movements (ADR 0025).

Order of precedence: a category chosen by hand is never changed; then the
owner's learned rules (same counterparty, or same label once dates and numbers
are taken out); then the card merchant code (MCC); then keywords of the label.
Labels and counterparties are decrypted only in this process; rules hold a
blind index, never the text.
"""

from __future__ import annotations

import re
import unicodedata
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy import insert, select
from sqlalchemy.orm import Session

from models.schema import Account, BankConnection, CashMovement, Category, CategoryRule
from security.crypto import blind_index, normalise

# Same rows as revision 20261219_0010: seed_key, name, is_transfer (left out of spending).
SEEDS = (
    ("groceries", "Alimentation", False),
    ("restaurants", "Restaurants et cafés", False),
    ("transport", "Transport", False),
    ("housing", "Logement et énergie", False),
    ("subscriptions", "Abonnements et télécoms", False),
    ("health", "Santé", False),
    ("leisure", "Loisirs et voyages", False),
    ("shopping", "Shopping", False),
    ("fees", "Frais bancaires", False),
    ("taxes", "Impôts et taxes", False),
    ("cash", "Retraits d'espèces", False),
    ("income", "Revenus", False),
    ("savings", "Épargne et placements", True),
    ("transfers", "Virements internes", True),
    ("other", "Autres dépenses", False),
)


def seed_categories(connection) -> None:
    connection.execute(insert(Category), [
        {"seed_key": key, "name": name, "is_transfer": transfer, "position": index}
        for index, (key, name, transfer) in enumerate(SEEDS, start=1)
    ])


# Card merchant codes (ISO 18245) for the built-in categories.
MCC: dict[str, tuple[str, ...]] = {
    "groceries": ("5411", "5422", "5441", "5451", "5462", "5499"),
    "restaurants": ("5812", "5813", "5814"),
    "transport": ("4011", "4111", "4112", "4121", "4131", "4784", "4789", "5541", "5542", "5172", "7523", "7512"),
    "housing": ("4900", "5200", "5211", "5712", "5722"),
    "subscriptions": ("4814", "4899", "5815", "5816", "5817", "5818"),
    "health": ("5912", "8011", "8021", "8042", "8043", "8062", "8071", "8099"),
    "leisure": ("3000", "4411", "4511", "4722", "7011", "7832", "7922", "7991", "7997", "7999"),
    "shopping": ("5310", "5311", "5651", "5691", "5699", "5732", "5734", "5942", "5945", "5999"),
    "cash": ("6010", "6011"),
}

# Words of the label or counterparty, already folded (no accents, lower case).
KEYWORDS: dict[str, tuple[str, ...]] = {
    "income": ("salaire", "paie", "remuneration", "caf ", "pole emploi", "france travail", "pension", "cpam",
               "remboursement", "dividende"),
    "taxes": ("dgfip", "impot", "tresor public", "taxe", "urssaf", "amende"),
    "fees": ("frais", "commission", "cotisation carte", "agios", "cotis "),
    "cash": ("retrait dab", "retrait", "dab "),
    "savings": ("trade republic", "amundi", "boursorama", "livret", "assurance vie", "epargne", "degiro", "pea "),
    "groceries": ("carrefour", "leclerc", "auchan", "intermarche", "lidl", "aldi", "monoprix", "franprix",
                  "casino", "super u", "hyper u", "picard", "biocoop", "grand frais", "netto", "naturalia"),
    "restaurants": ("restaurant", "mcdonald", "burger king", "kfc", "starbucks", "boulangerie", "deliveroo",
                    "uber eats", "just eat", "brasserie", "cafe "),
    "transport": ("sncf", "ratp", "uber", "bolt", "blablacar", "total", "esso", "shell", "bp ", "peage", "vinci",
                  "sanef", "aprr", "navigo", "parking", "indigo", "air france", "easyjet", "ryanair", "transavia"),
    "housing": ("loyer", "edf", "engie", "totalenergies", "veolia", "suez", "eau ", "gaz", "syndic", "ikea",
                "leroy merlin", "castorama", "assurance habitation"),
    "subscriptions": ("free mobile", "free telecom", "orange", "sfr", "bouygues", "sosh", "netflix", "spotify",
                      "deezer", "disney", "canal+", "amazon prime", "apple.com", "google", "youtube", "openai"),
    "health": ("pharmacie", "docteur", "medecin", "dentiste", "kine", "mutuelle", "hopital", "laboratoire",
               "doctolib", "opticien"),
    "leisure": ("cinema", "ugc", "pathe", "fnac", "decathlon", "airbnb", "booking", "hotel", "voyage", "musee",
                "theatre", "steam", "playstation", "nintendo"),
    "shopping": ("amazon", "zalando", "vinted", "cdiscount", "darty", "boulanger", "h&m", "zara", "uniqlo",
                 "sephora", "action ", "la poste"),
}

_NUMBERS = re.compile(r"[0-9][0-9/.:,-]*")


def fold(text: str | None) -> str:
    folded = unicodedata.normalize("NFKD", normalise(text or ""))
    return "".join(character for character in folded if not unicodedata.combining(character))


def match_text(label: str | None, counterparty: str | None) -> str:
    """What a learned rule matches: the counterparty, else the label without dates, amounts and card numbers."""
    if counterparty and counterparty.strip():
        return fold(counterparty)
    return " ".join(_NUMBERS.sub(" ", fold(label)).split())


def match_hash(label: str | None, counterparty: str | None) -> str | None:
    text = match_text(label, counterparty)
    return blind_index(text) if text else None


def built_in(label: str | None, counterparty: str | None, mcc: str | None, amount: Decimal, kind: str) -> str | None:
    """The seed key of a built-in category, or None when nothing is clear enough."""
    if kind == "fee":
        return "fees"
    if mcc:
        for key, codes in MCC.items():
            if mcc in codes:
                return key
    words = f" {fold(label)} {fold(counterparty)} "
    for key, keys in KEYWORDS.items():
        if key == "income" and amount <= 0:
            continue
        if any(word in words for word in keys):
            return key
    if amount > 0 and kind in ("transfer", "interest"):
        return "income"
    return None


@dataclass
class Categoriser:
    """Rules and built-in categories loaded once for many movements of one owner."""

    seeds: dict[str, int]
    rules: dict[str, int]

    @classmethod
    def load(cls, db: Session, owner_user_id: int | None) -> "Categoriser":
        seeds = {row.seed_key: row.id for row in db.scalars(select(Category).where(Category.seed_key.is_not(None)))}
        rules = {} if owner_user_id is None else {
            row.match_hash: row.category_id
            for row in db.scalars(select(CategoryRule).where(CategoryRule.owner_user_id == owner_user_id))}
        return cls(seeds, rules)

    def apply(self, movement: CashMovement) -> bool:
        """Set the category unless chosen by hand; True when it changed."""
        if movement.category_source == "user":
            return False
        found, source = None, None
        key = match_hash(movement.label, movement.counterparty)
        if key is not None and key in self.rules:
            found, source = self.rules[key], "rule"
        else:
            seed = built_in(movement.label, movement.counterparty, movement.mcc, Decimal(movement.amount),
                            movement.kind)
            if seed is not None and seed in self.seeds:
                found, source = self.seeds[seed], "auto"
        if found is None or (found == movement.category_id and source == movement.category_source):
            return False
        movement.category_id, movement.category_source = found, source
        return True


def owner_of(db: Session, account: Account) -> int | None:
    """Whose learned rules apply to an account's movements: its owner, else its bank connection's."""
    owner = getattr(account, "owner_user_id", None)
    if owner is None and account.bank_connection_id is not None:
        connection = db.get(BankConnection, account.bank_connection_id)
        owner = connection.owner_user_id if connection else None
    return owner


def categorise_account(db: Session, account: Account, movements: list[CashMovement] | None = None) -> int:
    categoriser = Categoriser.load(db, owner_of(db, account))
    if movements is None:
        movements = list(db.scalars(select(CashMovement).where(CashMovement.account_id == account.id)))
    return sum(categoriser.apply(movement) for movement in movements)


def learn(db: Session, owner_user_id: int, movement: CashMovement, category_id: int | None,
          writable: set[int] | None) -> int:
    """Set a movement's category by hand; with a category, apply it to the owner's similar movements.

    Returns how many other movements changed.
    """
    movement.category_id = category_id
    movement.category_source = "user" if category_id is not None else None
    key = match_hash(movement.label, movement.counterparty)
    if category_id is None or key is None:
        return 0
    rule = db.scalar(select(CategoryRule).where(CategoryRule.owner_user_id == owner_user_id,
                                                CategoryRule.match_hash == key))
    if rule is None:
        db.add(CategoryRule(owner_user_id=owner_user_id, match_hash=key, category_id=category_id))
    else:
        rule.category_id = category_id
    statement = select(CashMovement).where(CashMovement.id != movement.id,
                                           (CashMovement.category_source.is_(None))
                                           | (CashMovement.category_source != "user"))
    if writable is not None:
        statement = statement.where(CashMovement.account_id.in_(writable))
    changed = 0
    for other in db.scalars(statement):
        if match_hash(other.label, other.counterparty) == key and other.category_id != category_id:
            other.category_id, other.category_source = category_id, "rule"
            changed += 1
    return changed


def monthly_summary(db: Session, month: date, readable: set[int] | None, account_id: int | None = None) -> dict:
    """Spending and income of one month by category; transfers and savings stay apart."""
    start = month.replace(day=1)
    end = date(start.year + (start.month == 12), start.month % 12 + 1, 1)
    return {"month": start.isoformat()[:7], **period_summary(db, start, end, readable, account_id)}


def period_summary(db: Session, start: date, end: date, readable: set[int] | None, account_id: int | None = None) -> dict:
    """Same as ``monthly_summary`` from ``start`` to the day before ``end``."""
    statement = select(CashMovement).where(CashMovement.booking_date >= start, CashMovement.booking_date < end)
    if readable is not None:
        statement = statement.where(CashMovement.account_id.in_(readable))
    if account_id is not None:
        statement = statement.where(CashMovement.account_id == account_id)
    categories = {row.id: row for row in db.scalars(select(Category))}
    totals: dict[int | None, Decimal] = defaultdict(Decimal)
    counts: dict[int | None, int] = defaultdict(int)
    income = spending = Decimal(0)
    for row in db.scalars(statement):
        category = categories.get(row.category_id)
        amount = Decimal(row.amount)
        totals[row.category_id] += amount
        counts[row.category_id] += 1
        if category is not None and category.is_transfer:
            continue
        if amount > 0:
            income += amount
        else:
            spending += amount
    lines = []
    for category_id, amount in totals.items():
        category = categories.get(category_id)
        lines.append({"category_id": category_id, "name": category.name if category else None,
                      "is_transfer": bool(category and category.is_transfer), "amount": amount,
                      "count": counts[category_id]})
    lines.sort(key=lambda line: line["amount"])
    return {"income": income, "spending": spending, "categories": lines}


__all__ = ["SEEDS", "seed_categories", "Categoriser", "built_in", "categorise_account", "learn", "match_hash", "monthly_summary", "period_summary"]

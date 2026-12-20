"""The assistant's action tools (ADR 0028, phase 2): they validate and record a proposal, never write.

The user's click on the card (``confirm``) runs the same route function as the screen, with the
rights checked again at that moment. A proposal lives 10 minutes.
"""

from __future__ import annotations

import datetime as dt
import json
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Callable, Literal

from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from auth.dependency import AccountScope
from models.schema import AssetGroup, AssistantAction, CashMovement, Category, HoldingRule
from services.assistant.tools import Tool, ToolContext, ToolError, _find_account, _find_instrument
from utils.logger import get_logger

logger = get_logger("assistant")

PROPOSAL_MINUTES = 10
SECURITIES_KINDS = ("cto", "pea", "employee_savings")
MAX_MOVEMENTS = 50
KIND_LABELS = {"buy": "Achat", "sell": "Vente", "dividend": "Dividende", "fee": "Frais", "deposit": "Dépôt",
               "withdrawal": "Retrait"}


def _now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def _money(value: Decimal | float | None) -> str:
    return "—" if value is None else f"{Decimal(str(value)):.2f} €"


def _number(value: Decimal | float) -> str:
    return format(Decimal(str(value)).normalize(), "f")


def _http(call: Callable[[], Any]) -> Any:
    try:
        return call()
    except HTTPException as error:
        detail = error.detail
        if isinstance(detail, dict):
            detail = detail.get("message")
        raise ToolError(detail if isinstance(detail, str) and detail else "Requête refusée.") from None


@dataclass(frozen=True)
class ActionSpec:
    name: str
    description: str
    args: type[BaseModel]
    label: str
    # Validate and describe: returns (summary, payload) or raises ToolError.
    prepare: Callable[[ToolContext, Any], tuple[str, dict]]
    # Run on confirmation with the confirmer's scope: returns a short French result.
    execute: Callable[[Session, AccountScope, dict], str]
    admin_only: bool = False


# --- add a transaction ----------------------------------------------------------------------------------------

class TransactionArgs(BaseModel):
    compte: str = Field(description="Nom du compte titres (CTO, PEA, épargne salariale).")
    type: Literal["buy", "sell", "dividend", "fee", "deposit", "withdrawal"] = Field(
        description="buy achat, sell vente, dividend dividende, fee frais, deposit dépôt, withdrawal retrait.")
    date: dt.date = Field(description="Date de l'opération (AAAA-MM-JJ), jamais dans le futur.")
    valeur: str | None = Field(None, description="Valeur concernée (achat, vente, dividende).")
    quantite: float | None = Field(None, gt=0, description="Nombre de titres (achat, vente).")
    prix_unitaire: float | None = Field(None, gt=0, description="Prix d'un titre en euros (achat, vente).")
    frais: float = Field(0, ge=0, description="Frais de courtage en euros.")
    montant: float | None = Field(None, gt=0, description="Montant en euros (dividende, frais, dépôt, retrait).")
    note: str | None = Field(None, max_length=500)


def _prepare_transaction(ctx: ToolContext, args: TransactionArgs) -> tuple[str, dict]:
    from api.transactions import TransactionIn, _normalise

    account = _find_account(ctx, args.compte)
    if account.kind not in SECURITIES_KINDS:
        raise ToolError(f"{account.name} n'est pas un compte titres : ses mouvements viennent de la banque.")
    _http(lambda: ctx.scope.check_write(account.id))
    instrument = _find_instrument(ctx, args.valeur) if args.valeur else None
    payload = TransactionIn(
        account_id=account.id, instrument_id=instrument.id if instrument else None, kind=args.type, date=args.date,
        quantity=Decimal(str(args.quantite)) if args.quantite is not None else None,
        unit_price=Decimal(str(args.prix_unitaire)) if args.prix_unitaire is not None else None,
        fees=Decimal(str(args.frais)), amount=Decimal(str(args.montant)) if args.montant is not None else None,
        note=args.note)
    values = _http(lambda: _normalise(ctx.db, payload.model_dump()))
    parts = [KIND_LABELS[args.type]]
    if values.get("quantity") is not None:
        parts.append(f"de {_number(values['quantity'])} {instrument.name if instrument else ''}".rstrip())
        parts.append(f"à {_money(values['unit_price'])}")
    elif instrument is not None:
        parts.append(f"{instrument.name}")
    if values.get("amount") is not None and values.get("quantity") is None:
        parts.append(f"de {_money(values['amount'])}")
    parts.append(f"le {args.date.strftime('%d/%m/%Y')} sur {account.name}")
    if values.get("fees"):
        parts.append(f"(frais {_money(values['fees'])})")
    return " ".join(parts), payload.model_dump(mode="json")


def _execute_transaction(db: Session, scope: AccountScope, payload: dict) -> str:
    from api.transactions import TransactionIn, create_transaction

    created = create_transaction(TransactionIn.model_validate(payload), db=db, scope=scope)
    return f"Opération enregistrée (n° {created['id']})."


# --- file movements in a category -----------------------------------------------------------------------------

class FileArgs(BaseModel):
    mouvements: list[int] = Field(min_length=1, max_length=MAX_MOVEMENTS,
                                  description="Identifiants des mouvements (champ id de l'outil mouvements).")
    categorie: str = Field(description="Nom de la catégorie, par exemple Restaurants et cafés.")
    semblables: bool = Field(False, description="Classer aussi les autres mouvements de la même contrepartie "
                                                "et retenir la règle.")


def _prepare_file(ctx: ToolContext, args: FileArgs) -> tuple[str, dict]:
    wanted = args.categorie.strip().casefold()
    categories = list(ctx.db.scalars(select(Category)))
    found = [row for row in categories if row.name.casefold() == wanted] or \
        [row for row in categories if wanted in row.name.casefold()]
    if len(found) != 1:
        names = ", ".join(sorted(row.name for row in categories))
        raise ToolError(f"Catégorie introuvable ou ambiguë : « {args.categorie} ». Catégories : {names}.")
    ids = sorted(set(args.mouvements))
    rows = [row for row in ctx.db.scalars(select(CashMovement).where(CashMovement.id.in_(ids))
                                       .order_by(CashMovement.booking_date, CashMovement.id))
            if ctx.scope.can_read(row.account_id)]
    if len(rows) != len(ids):
        raise ToolError("Certains mouvements sont introuvables : relis-les avec l'outil mouvements.")
    for row in rows:
        _http(lambda row=row: ctx.scope.check_write(row.account_id))
    lines = ", ".join(f"{row.booking_date.strftime('%d/%m')} {_money(row.amount)}" for row in rows[:5])
    more = f" et {len(rows) - 5} autres" if len(rows) > 5 else ""
    similar = " et les mouvements semblables" if args.semblables else ""
    summary = f"Classer {len(rows)} mouvement{'s' if len(rows) > 1 else ''} ({lines}{more}){similar} en {found[0].name}"
    return summary, {"movement_ids": ids, "category_id": found[0].id, "apply_to_similar": args.semblables}


def _execute_file(db: Session, scope: AccountScope, payload: dict) -> str:
    from api.cash import CategoryChoice, categorise_movement

    similar = 0
    for movement_id in payload["movement_ids"]:
        result = categorise_movement(movement_id, CategoryChoice(category_id=payload["category_id"],
                                                                 apply_to_similar=payload["apply_to_similar"]),
                                     db=db, scope=scope)
        similar += result["similar_updated"]
    count = len(payload["movement_ids"])
    extra = f", {similar} semblable{'s' if similar > 1 else ''} aussi" if similar else ""
    return f"{count} mouvement{'s' if count > 1 else ''} classé{'s' if count > 1 else ''}{extra}."


# --- a fund's unit value --------------------------------------------------------------------------------------

class NavArgs(BaseModel):
    fonds: str = Field(description="Nom ou symbole du fonds d'épargne salariale.")
    date: dt.date = Field(description="Date de la valeur liquidative (AAAA-MM-JJ).")
    vl: float = Field(gt=0, description="Valeur liquidative d'une part, en euros.")


def _held(ctx_db: Session, scope: AccountScope, instrument_id: int, today: dt.date) -> bool:
    from services.holdings import holding_detail

    return holding_detail(ctx_db, instrument_id, today, account_ids=scope.readable) is not None


def _prepare_nav(ctx: ToolContext, args: NavArgs) -> tuple[str, dict]:
    fund = _find_instrument(ctx, args.fonds)
    if fund.kind != "fund":
        raise ToolError(f"{fund.name} n'est pas un fonds : son cours vient de la collecte.")
    if not _held(ctx.db, ctx.scope, fund.id, ctx.today):
        raise ToolError(f"{fund.name} n'est détenu dans aucun de tes comptes.")
    if args.date > ctx.today:
        raise ToolError("La date ne peut pas être dans le futur.")
    summary = f"Enregistrer la valeur liquidative de {fund.name} : {_money(args.vl)} au {args.date.strftime('%d/%m/%Y')}"
    return summary, {"instrument_id": fund.id, "date": args.date.isoformat(), "nav": str(Decimal(str(args.vl)))}


def _execute_nav(db: Session, scope: AccountScope, payload: dict) -> str:
    from api.instruments import NavIn, record_nav

    if not _held(db, scope, payload["instrument_id"], dt.date.today()):
        raise HTTPException(status_code=404, detail="Fonds introuvable dans vos comptes.")
    record_nav(payload["instrument_id"], NavIn(date=payload["date"], nav=Decimal(payload["nav"])), db=db)
    return "Valeur liquidative enregistrée."


# --- a holding's levels ---------------------------------------------------------------------------------------

_RULE_FIELDS = {"poids_cible_pct": "target_weight_pct", "acheter_sous": "buy_below", "vendre_au_dessus": "sell_above",
                "stop": "stop"}
_RULE_LABELS = {"target_weight_pct": "poids cible", "buy_below": "achat sous", "sell_above": "vente au-dessus de",
                "stop": "stop"}


class RuleArgs(BaseModel):
    valeur: str = Field(description="Valeur détenue.")
    poids_cible_pct: float | None = Field(None, gt=0, le=100, description="Poids cible dans le portefeuille, en %.")
    acheter_sous: float | None = Field(None, gt=0, description="Cours sous lequel acheter, en euros.")
    vendre_au_dessus: float | None = Field(None, gt=0, description="Cours au-dessus duquel vendre, en euros.")
    stop: float | None = Field(None, gt=0, description="Cours de stop, en euros.")
    effacer: list[Literal["poids_cible_pct", "acheter_sous", "vendre_au_dessus", "stop"]] = Field(
        default_factory=list, description="Niveaux à retirer.")


def _prepare_rule(ctx: ToolContext, args: RuleArgs) -> tuple[str, dict]:
    instrument = _find_instrument(ctx, args.valeur)
    if not _held(ctx.db, ctx.scope, instrument.id, ctx.today):
        raise ToolError(f"{instrument.name} n'est détenu dans aucun de tes comptes.")
    rule = ctx.db.scalar(select(HoldingRule).where(HoldingRule.instrument_id == instrument.id))
    values = {field: getattr(rule, field) if rule else None for field in _RULE_LABELS}
    values["note"] = rule.note if rule else None
    changes = []
    for name, field in _RULE_FIELDS.items():
        value = getattr(args, name)
        if name in args.effacer:
            values[field] = None
            changes.append(f"retirer {_RULE_LABELS[field]}")
        elif value is not None:
            values[field] = value
            unit = " %" if field == "target_weight_pct" else " €"
            changes.append(f"{_RULE_LABELS[field]} {_number(value)}{unit}")
    if not changes:
        raise ToolError("Indique au moins un niveau à régler ou à retirer.")
    return f"Régler {instrument.name} : {', '.join(changes)}", {"instrument_id": instrument.id, "rule": values}


def _execute_rule(db: Session, scope: AccountScope, payload: dict) -> str:
    from api.holdings import RuleIn, save_rule

    save_rule(payload["instrument_id"], RuleIn.model_validate(payload["rule"]), db=db, scope=scope)
    return "Niveaux enregistrés ; le signal sera recalculé."


# --- a grouping's target --------------------------------------------------------------------------------------

class TargetArgs(BaseModel):
    regroupement: str = Field(description="Nom du regroupement (Liquidités, Bourse, Retraite…).")
    cible_pct: float | None = Field(None, ge=0, le=100, description="Part cible du patrimoine net en % ; "
                                                                     "vide pour retirer la cible.")


def _prepare_target(ctx: ToolContext, args: TargetArgs) -> tuple[str, dict]:
    groups = list(ctx.db.scalars(select(AssetGroup)))
    wanted = args.regroupement.strip().casefold()
    found = [group for group in groups if group.name.casefold() == wanted] or \
        [group for group in groups if wanted in group.name.casefold()]
    if len(found) != 1:
        names = ", ".join(sorted(group.name for group in groups))
        raise ToolError(f"Regroupement introuvable ou ambigu : « {args.regroupement} ». Regroupements : {names}.")
    group = found[0]
    target = Decimal(str(args.cible_pct)).quantize(Decimal("0.01")) if args.cible_pct is not None else None
    if target is not None:
        others = sum((item.target_pct or Decimal(0)) for item in groups if item.id != group.id)
        if others + target > 100:
            raise ToolError(f"Les cibles dépasseraient 100 % : les autres regroupements totalisent {others} %.")
    summary = (f"Fixer la cible de {group.name} à {_number(target)} % du patrimoine net" if target is not None
               else f"Retirer la cible de {group.name}")
    return summary, {"group_id": group.id, "target_pct": str(target) if target is not None else None}


def _execute_target(db: Session, scope: AccountScope, payload: dict) -> str:
    from api.groups import GroupPatch, update_group

    if scope.user.role != "admin":
        raise HTTPException(status_code=403, detail="Seul un administrateur règle les cibles.")
    update_group(payload["group_id"], GroupPatch(target_pct=payload["target_pct"]), db=db)
    return "Cible enregistrée."


# --- run the collection ---------------------------------------------------------------------------------------

class CollectArgs(BaseModel):
    pass


def _prepare_collect(_ctx: ToolContext, _args: CollectArgs) -> tuple[str, dict]:
    return "Lancer maintenant la collecte (banques, cours, actualités, signaux, textes)", {}


def _execute_collect(_db: Session, _scope: AccountScope, _payload: dict) -> str:
    from api.collection import start_collection

    start_collection(None)
    return "Collecte lancée ; « À faire » indique quand elle est terminée."


ACTIONS: tuple[ActionSpec, ...] = (
    ActionSpec("ajouter_transaction", "Prépare l'ajout d'une opération sur un compte titres (achat, vente, dividende, "
               "frais, dépôt, retrait). L'utilisateur confirme sur une carte.", TransactionArgs, "l'opération",
               _prepare_transaction, _execute_transaction),
    ActionSpec("classer_mouvements", "Prépare le classement de mouvements bancaires dans une catégorie. "
               "L'utilisateur confirme sur une carte.", FileArgs, "le classement", _prepare_file, _execute_file),
    ActionSpec("saisir_vl", "Prépare l'enregistrement de la valeur liquidative d'un fonds d'épargne salariale. "
               "L'utilisateur confirme sur une carte.", NavArgs, "la valeur liquidative", _prepare_nav, _execute_nav),
    ActionSpec("regler_niveaux", "Prépare les niveaux d'une valeur (poids cible, achat sous, vente au-dessus, stop). "
               "L'utilisateur confirme sur une carte.", RuleArgs, "les niveaux", _prepare_rule, _execute_rule),
    ActionSpec("cible_regroupement", "Prépare la part cible d'un regroupement dans le patrimoine net. "
               "L'utilisateur confirme sur une carte.", TargetArgs, "la cible", _prepare_target, _execute_target,
               admin_only=True),
    ActionSpec("lancer_collecte", "Prépare le lancement immédiat de la collecte des données. "
               "L'utilisateur confirme sur une carte.", CollectArgs, "la collecte", _prepare_collect, _execute_collect),
)
SPECS = {spec.name: spec for spec in ACTIONS}


def _propose(spec: ActionSpec) -> Callable[[ToolContext, Any], dict]:
    def run(ctx: ToolContext, args: Any) -> dict:
        if ctx.conversation_id is None:
            raise ToolError("Les actions ne sont possibles que dans une conversation.")
        summary, payload = spec.prepare(ctx, args)
        action = AssistantAction(user_id=ctx.scope.user.id, conversation_id=ctx.conversation_id, tool=spec.name,
                                 payload=json.dumps(payload, ensure_ascii=False), summary=summary, status="proposed",
                                 expires_at=_now() + dt.timedelta(minutes=PROPOSAL_MINUTES))
        ctx.db.add(action)
        ctx.db.commit()  # kept even if a later tool of this turn fails and rolls back
        ctx.proposals.append(action.id)
        return {"action_id": action.id, "status": "en attente de confirmation", "carte": summary}

    return run


def action_tools(scope: AccountScope) -> tuple[Tool, ...]:
    """Viewers get none; the grouping target is for admins, as on its screen."""
    if scope.user.role == "viewer":
        return ()
    return tuple(Tool(spec.name, spec.description, spec.args, _propose(spec), spec.label, writes=True)
                 for spec in ACTIONS if not spec.admin_only or scope.user.role == "admin")


def effective_status(action: AssistantAction, now: dt.datetime | None = None) -> str:
    expires = action.expires_at if action.expires_at.tzinfo else action.expires_at.replace(tzinfo=dt.timezone.utc)
    if action.status == "proposed" and expires <= (now or _now()):
        return "expired"
    return action.status


def serialize_action(action: AssistantAction) -> dict:
    return {"id": action.id, "tool": action.tool, "summary": action.summary, "status": effective_status(action),
            "result": action.result, "expires_at": action.expires_at.isoformat()}


class ActionRefused(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status, self.message = status, message


def confirm(db: Session, scope: AccountScope, action: AssistantAction) -> str:
    """Run a proposed action with the confirmer's scope; returns the result or raises ActionRefused."""
    state = effective_status(action)
    if state != "proposed":
        raise ActionRefused(409, "Cette action n'est plus en attente." if state != "expired"
                            else "Cette proposition a expiré : redemande-la à l'assistant.")
    spec = SPECS.get(action.tool)
    if spec is None or scope.user.role == "viewer" or (spec.admin_only and scope.user.role != "admin"):
        raise ActionRefused(403, "Action non autorisée pour votre rôle.")
    payload = json.loads(action.payload)
    # Claim it first: a double click or a second tab cannot run the same action twice.
    claimed = db.query(AssistantAction).filter(AssistantAction.id == action.id, AssistantAction.status == "proposed") \
        .update({AssistantAction.status: "confirmed", AssistantAction.decided_at: _now()}, synchronize_session=False)
    db.commit()
    if not claimed:
        raise ActionRefused(409, "Cette action n'est plus en attente.")
    try:
        result = spec.execute(db, scope, payload)
    except HTTPException as error:
        db.rollback()
        detail = error.detail.get("message") if isinstance(error.detail, dict) else error.detail
        raise ActionRefused(error.status_code, detail if isinstance(detail, str) and detail else "Action refusée.") from None
    except Exception as error:  # never leave a claimed action without an outcome
        db.rollback()
        logger.warning("Assistant action %s failed: %s", action.tool, type(error).__name__)
        raise ActionRefused(500, "L'action a échoué ; rien n'a été enregistré.") from None
    return result

"""Conversations and messages of the assistant (ADR 0028): one user's own, text encrypted at rest."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from models.schema import AssistantAction, AssistantConversation, AssistantMessage
from runtime_settings import get_setting

DEFAULT_RETENTION_DAYS, MIN_RETENTION_DAYS, MAX_RETENTION_DAYS = 30, 1, 365
MESSAGES_PER_HOUR = 30
HISTORY_MESSAGES = 20
TITLE_LENGTH = 60
QUESTION_MAX_LENGTH = 2000


def _now() -> datetime:
    return datetime.now(timezone.utc)


def enabled() -> bool:
    value = get_setting("ASSISTANT_ENABLED", True)
    if isinstance(value, str):
        return value.strip().lower() != "false"
    return bool(value)


def retention_days() -> int:
    try:
        days = int(get_setting("ASSISTANT_RETENTION_DAYS", DEFAULT_RETENTION_DAYS))
    except (TypeError, ValueError):
        return DEFAULT_RETENTION_DAYS
    return min(max(days, MIN_RETENTION_DAYS), MAX_RETENTION_DAYS)


def title_for(question: str) -> str:
    text = " ".join(question.split())
    return text if len(text) <= TITLE_LENGTH else text[: TITLE_LENGTH - 1].rstrip() + "…"


def conversations(db: Session, user_id: int) -> list[AssistantConversation]:
    return list(db.scalars(select(AssistantConversation).where(AssistantConversation.user_id == user_id)
                           .order_by(AssistantConversation.updated_at.desc(), AssistantConversation.id.desc())))


def conversation(db: Session, user_id: int, conversation_id: int) -> AssistantConversation | None:
    """The conversation if it is this user's; None otherwise (an admin cannot read others' either)."""
    found = db.get(AssistantConversation, conversation_id)
    return found if found is not None and found.user_id == user_id else None


def messages(db: Session, conversation_id: int, limit: int | None = None) -> list[AssistantMessage]:
    statement = (select(AssistantMessage).where(AssistantMessage.conversation_id == conversation_id)
                 .order_by(AssistantMessage.id.desc()))
    if limit is not None:
        statement = statement.limit(limit)
    return list(reversed(list(db.scalars(statement))))


def create(db: Session, user_id: int, question: str) -> AssistantConversation:
    found = AssistantConversation(user_id=user_id, title=title_for(question))
    db.add(found)
    db.flush()
    return found


def add_message(db: Session, found: AssistantConversation, role: str, content: str, *,
                tools: list[str] | None = None, links: list[dict] | None = None,
                outcome: str | None = None) -> AssistantMessage:
    """``tools`` are tool names and ``links`` screen links, never what the tools returned."""
    used = {"used": tools or [], "links": links or []} if role == "assistant" else None
    message = AssistantMessage(conversation_id=found.id, role=role, content=content, tools=used, outcome=outcome)
    found.updated_at = _now()
    db.add(message)
    db.flush()
    return message


def delete(db: Session, found: AssistantConversation) -> None:
    db.query(AssistantAction).filter(AssistantAction.conversation_id == found.id).delete()
    db.query(AssistantMessage).filter(AssistantMessage.conversation_id == found.id).delete()
    db.delete(found)


def questions_last_hour(db: Session, user_id: int, now: datetime | None = None) -> int:
    since = (now or _now()) - timedelta(hours=1)
    return db.scalar(select(func.count(AssistantMessage.id)).join(
        AssistantConversation, AssistantConversation.id == AssistantMessage.conversation_id).where(
        AssistantConversation.user_id == user_id, AssistantMessage.role == "user",
        AssistantMessage.created_at >= since)) or 0


def serialize_conversation(found: AssistantConversation) -> dict:
    return {"id": found.id, "title": found.title, "created_at": found.created_at.isoformat(),
            "updated_at": found.updated_at.isoformat()}


def attach_actions(db: Session, message: AssistantMessage, action_ids: list[int]) -> None:
    """The actions proposed during this answer show as cards under it."""
    if action_ids:
        db.query(AssistantAction).filter(AssistantAction.id.in_(action_ids),
                                         AssistantAction.conversation_id == message.conversation_id).update(
            {AssistantAction.message_id: message.id}, synchronize_session=False)


def actions_by_message(db: Session, conversation_id: int) -> dict[int, list[AssistantAction]]:
    grouped: dict[int, list[AssistantAction]] = {}
    for action in db.scalars(select(AssistantAction).where(AssistantAction.conversation_id == conversation_id,
                                                           AssistantAction.message_id.is_not(None))
                             .order_by(AssistantAction.id)):
        grouped.setdefault(action.message_id, []).append(action)
    return grouped


def action(db: Session, user_id: int, action_id: int) -> AssistantAction | None:
    found = db.get(AssistantAction, action_id)
    return found if found is not None and found.user_id == user_id else None


def serialize_message(message: AssistantMessage, actions: list[AssistantAction] | None = None) -> dict:
    from services.assistant.actions import serialize_action

    used = message.tools or {}
    return {"id": message.id, "role": message.role, "content": message.content, "tools": used.get("used", []),
            "links": used.get("links", []), "outcome": message.outcome, "created_at": message.created_at.isoformat(),
            "actions": [serialize_action(item) for item in actions or []]}

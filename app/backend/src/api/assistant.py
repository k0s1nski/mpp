"""Conversational assistant (ADR 0028): the caller's conversations and a streamed answer per question."""

from __future__ import annotations

import json
from datetime import date
from typing import Iterator

from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from api.settings import require_same_origin
from auth.dependency import account_scope, require_user
from database.init_db import SessionLocal, get_session
from models.auth import AppUser
from models.schema import AssistantConversation
from services.assistant import store
from services.assistant.actions import ActionRefused, confirm, serialize_action
from services.assistant.agent import run_turn
from services.assistant.tools import ToolContext

router = APIRouter(prefix="/api/assistant", tags=["assistant"])
_changes = [Depends(require_same_origin)]


class Question(BaseModel):
    question: str = Field(min_length=1, max_length=store.QUESTION_MAX_LENGTH)


def _require_enabled() -> None:
    if not store.enabled():
        raise HTTPException(status_code=503, detail={"code": "assistant_disabled",
                                                     "message": "L'assistant est désactivé dans les réglages."})


def _conversation(db: Session, user: AppUser, conversation_id: int):
    found = store.conversation(db, user.id, conversation_id)
    if found is None:
        raise HTTPException(status_code=404, detail="Conversation introuvable.")
    return found


@router.get("/status")
def status(_user: AppUser = Depends(require_user)) -> dict:
    return {"enabled": store.enabled(), "retention_days": store.retention_days()}


@router.get("/conversations")
def list_conversations(user: AppUser = Depends(require_user), db: Session = Depends(get_session)) -> list[dict]:
    return [store.serialize_conversation(item) for item in store.conversations(db, user.id)]


@router.post("/conversations", status_code=201, dependencies=_changes)
def create_conversation(payload: Question, user: AppUser = Depends(require_user),
                        db: Session = Depends(get_session)) -> dict:
    """A new conversation titled after its first question; the question itself is sent to /messages."""
    _require_enabled()
    found = store.create(db, user.id, payload.question)
    db.commit()
    return store.serialize_conversation(found)


@router.get("/conversations/{conversation_id}")
def read_conversation(conversation_id: int, user: AppUser = Depends(require_user),
                      db: Session = Depends(get_session)) -> dict:
    found = _conversation(db, user, conversation_id)
    actions = store.actions_by_message(db, found.id)
    return {**store.serialize_conversation(found),
            "messages": [store.serialize_message(item, actions.get(item.id)) for item in store.messages(db, found.id)]}


@router.delete("/conversations/{conversation_id}", status_code=204, dependencies=_changes)
def delete_conversation(conversation_id: int, user: AppUser = Depends(require_user),
                        db: Session = Depends(get_session)) -> Response:
    store.delete(db, _conversation(db, user, conversation_id))
    db.commit()
    return Response(status_code=204)


def _event(payload: dict) -> str:
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"


@router.post("/conversations/{conversation_id}/messages", dependencies=_changes,
             responses={200: {"content": {"text/event-stream": {}},
                              "description": "Server-sent events: `step` per tool, then one `answer`."}})
def ask(conversation_id: int, payload: Question, user: AppUser = Depends(require_user),
        db: Session = Depends(get_session)) -> StreamingResponse:
    """Stream ``{"type": "step", "label"}`` while tools run, then ``{"type": "answer", "message"}``."""
    _require_enabled()
    _conversation(db, user, conversation_id)
    if store.questions_last_hour(db, user.id) >= store.MESSAGES_PER_HOUR:
        raise HTTPException(status_code=429, detail={"code": "assistant_rate_limited",
                                                     "message": "Trop de questions en une heure : réessayez plus tard."})
    user_id, question = user.id, payload.question.strip()

    def stream() -> Iterator[str]:
        # Its own session: the request's one may be closed before the response is fully sent.
        with SessionLocal() as session:
            caller = session.get(AppUser, user_id)
            found = store.conversation(session, user_id, conversation_id)
            if caller is None or found is None:
                yield _event({"type": "error", "message": "Conversation introuvable."})
                return
            history = [(item.role, item.content) for item in store.messages(session, found.id, store.HISTORY_MESSAGES)]
            store.add_message(session, found, "user", question)
            session.commit()
            ctx = ToolContext(session, account_scope(caller, session), date.today(), conversation_id=found.id)
            for event in run_turn(ctx, history, question):
                if event["type"] == "step":
                    yield _event({"type": "step", "tool": event["tool"], "label": event["label"],
                                  "writes": event["writes"]})
                    continue
                turn = event["turn"]
                session.rollback()  # read tools change nothing; proposals were committed when made
                found = store.conversation(session, user_id, conversation_id)
                if found is None:  # deleted while the answer was being written
                    yield _event({"type": "error", "message": "Conversation introuvable."})
                    return
                message = store.add_message(session, found, "assistant", turn.text, tools=turn.tools,
                                            links=turn.links, outcome=turn.outcome)
                store.attach_actions(session, message, ctx.proposals)
                session.commit()
                actions = store.actions_by_message(session, found.id).get(message.id)
                yield _event({"type": "answer", "message": store.serialize_message(message, actions)})

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})


def _action(db: Session, user: AppUser, action_id: int):
    found = store.action(db, user.id, action_id)
    if found is None:
        raise HTTPException(status_code=404, detail="Action introuvable.")
    return found


def _decided(db: Session, action, status: str, result: str) -> dict:
    """Record the decision and say it in the conversation, so the next answer knows."""
    from datetime import datetime, timezone

    action.status, action.result, action.decided_at = status, result, datetime.now(timezone.utc)
    conversation = db.get(AssistantConversation, action.conversation_id)
    note = {"confirmed": f"C'est fait : {action.summary}. {result}", "failed": f"Action refusée : {result}",
            "cancelled": f"Action annulée : {action.summary}."}[status]
    message = store.add_message(db, conversation, "assistant", note, outcome="ok")
    db.commit()
    return {"action": serialize_action(action), "message": store.serialize_message(message)}


@router.post("/actions/{action_id}/confirm", dependencies=_changes)
def confirm_action(action_id: int, user: AppUser = Depends(require_user), db: Session = Depends(get_session)) -> dict:
    """Run a proposed action with the caller's rights checked now (ADR 0028). A refusal marks it failed."""
    found = _action(db, user, action_id)
    scope = account_scope(user, db)
    try:
        result = confirm(db, scope, found)
    except ActionRefused as refused:
        if refused.status in (403, 409):
            raise HTTPException(status_code=refused.status, detail=refused.message) from None
        found = _action(db, user, action_id)
        return _decided(db, found, "failed", refused.message)
    found = _action(db, user, action_id)
    return _decided(db, found, "confirmed", result)


@router.post("/actions/{action_id}/cancel", dependencies=_changes)
def cancel_action(action_id: int, user: AppUser = Depends(require_user), db: Session = Depends(get_session)) -> dict:
    found = _action(db, user, action_id)
    if found.status != "proposed":
        raise HTTPException(status_code=409, detail="Cette action n'est plus en attente.")
    return _decided(db, found, "cancelled", "")

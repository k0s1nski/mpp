import inspect
import json
from datetime import date
from typing import Any, Callable, Optional

from fastapi import APIRouter, Depends, HTTPException, WebSocket, WebSocketDisconnect, status
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, ConfigDict, ValidationError, create_model
from sqlalchemy.exc import NoResultFound
from sqlalchemy.orm import Session

from api.settings import require_same_origin
from api.crud import (
    CrudValidationError,
    create_stock,
    get_stock,
    update_stock,
    delete_stock,
    create_stock_value,
    get_stock_value,
    update_stock_value,
    delete_stock_value,
    create_stock_news,
    get_stock_news,
    update_stock_news,
    delete_stock_news,
    create_stock_resume,
    get_stock_resume,
    update_stock_resume,
    delete_stock_resume,
    get_all_stocks,
    get_stock_values,
    get_stock_news_list,
    get_stock_resumes_list,
    model_to_dict,
)
from database.init_db import SessionLocal, get_session
from models.stocks import MARKETAUX_INDUSTRIES, NewsArticle, NewsReport
from services.market_data import get_market_data_provider
from services.mcp_remote import MCPConfigurationError, MCPRemoteError, MCPToolRequestError
from utils.logger import get_logger

logger = get_logger("websocket_handler")

router = APIRouter(prefix="/api", tags=["trading"])

_GENERIC_ERROR = "The request failed. Check server logs for details."


def _action_response(action: str, data=None, error: str = None):
    return {
        "action": action,
        "status": "error" if error else "success",
        "data": data,
        "error": error,
    }


def _payload_model(function: Callable) -> type[BaseModel]:
    """Build a strict payload model from a CRUD function signature (minus ``db``)."""
    fields: dict[str, Any] = {}
    parameters = list(inspect.signature(function).parameters.values())[1:]
    for parameter in parameters:
        annotation = Any if parameter.annotation is inspect.Parameter.empty else parameter.annotation
        if parameter.default is inspect.Parameter.empty:
            fields[parameter.name] = (annotation, ...)
        else:
            if parameter.default is None:
                annotation = Optional[annotation]
            fields[parameter.name] = (annotation, parameter.default)
    return create_model(
        f"{function.__name__}_payload",
        __config__=ConfigDict(extra="forbid"),
        **fields,
    )


class _Action:
    def __init__(self, function: Callable, deleted_id_field: str | None = None):
        self.function = function
        self.payload_model = _payload_model(function)
        self.deleted_id_field = deleted_id_field


_ACTIONS: dict[str, _Action] = {
    "create_stock": _Action(create_stock),
    "read_stock": _Action(get_stock),
    "update_stock": _Action(update_stock),
    "delete_stock": _Action(delete_stock, "stock_id"),
    "create_stock_value": _Action(create_stock_value),
    "read_stock_value": _Action(get_stock_value),
    "update_stock_value": _Action(update_stock_value),
    "delete_stock_value": _Action(delete_stock_value, "stock_value_id"),
    "create_stock_news": _Action(create_stock_news),
    "read_stock_news": _Action(get_stock_news),
    "update_stock_news": _Action(update_stock_news),
    "delete_stock_news": _Action(delete_stock_news, "stock_news_id"),
    "create_stock_resume": _Action(create_stock_resume),
    "read_stock_resume": _Action(get_stock_resume),
    "update_stock_resume": _Action(update_stock_resume),
    "delete_stock_resume": _Action(delete_stock_resume, "stock_resume_id"),
}


def _validation_message(error: ValidationError) -> str:
    # Field locations and messages only; never echo submitted values.
    details = "; ".join(
        f"{'.'.join(str(part) for part in item['loc']) or 'payload'}: {item['msg']}"
        for item in error.errors(include_input=False, include_url=False)
    )
    return f"Invalid payload: {details}"


def _handle_message(message: Any) -> dict:
    """Validate and execute one WebSocket action. Runs in a worker thread."""
    if not isinstance(message, dict):
        return _action_response(None, error="Message must be a JSON object")
    action_name = message.get("action")
    action = _ACTIONS.get(action_name) if isinstance(action_name, str) else None
    if action is None:
        return _action_response(action_name, error="Unknown action")

    payload = message.get("payload")
    try:
        arguments = action.payload_model.model_validate(payload if payload is not None else {})
    except ValidationError as error:
        return _action_response(action_name, error=_validation_message(error))

    keyword_arguments = arguments.model_dump(exclude_unset=True)
    try:
        with SessionLocal() as db:
            result = action.function(db, **keyword_arguments)
            if action.deleted_id_field is not None:
                data = {action.deleted_id_field: keyword_arguments.get(action.deleted_id_field)}
            else:
                data = model_to_dict(result)
    except (NoResultFound, CrudValidationError) as error:
        # CRUD lookups and validators raise these with safe, input-free messages.
        return _action_response(action_name, error=str(error))
    except Exception:
        logger.exception("WebSocket action failed action=%s", action_name)
        return _action_response(action_name, error=_GENERIC_ERROR)
    return _action_response(action_name, data)


@router.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    # Browsers do not apply CORS to WebSockets: check the handshake Origin so a
    # foreign page in the operator's browser cannot read or modify data.
    try:
        require_same_origin(websocket)
    except HTTPException:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return
    await websocket.accept()
    try:
        while True:
            text = await websocket.receive_text()
            try:
                message = json.loads(text)
            except json.JSONDecodeError:
                await websocket.send_json(_action_response(None, error="Message must be valid JSON"))
                continue
            # CRUD calls are synchronous; keep them off the event loop.
            response = await run_in_threadpool(_handle_message, message)
            await websocket.send_json(response)
    except WebSocketDisconnect:
        pass


@router.get("/health")
def health_check():
    return {"status": "ok", "message": "Trading backend is running"}


@router.get("/news/reports/{report_date}")
def get_news_reports(report_date: date, db: Session = Depends(get_session)):
    reports = db.query(NewsReport).filter_by(report_date=report_date).order_by(NewsReport.scope_key).all()

    def serialize_report(report):
        article_ids = json.loads(report.article_ids_json)
        article_by_id = {
            article.id: article
            for article in db.query(NewsArticle).filter(NewsArticle.id.in_(article_ids)).all()
        } if article_ids else {}
        return {
            "scope_key": report.scope_key,
            "scope_label": report.scope_label,
            "title": report.title,
            "article_count": report.article_count,
            "status": report.status,
            "articles": [
                {
                    "id": article_id,
                    "title": article_by_id[article_id].title,
                    "description": article_by_id[article_id].description,
                    "url": article_by_id[article_id].canonical_url,
                    "source": article_by_id[article_id].source_name,
                    "published_at": article_by_id[article_id].published_at.isoformat()
                    if article_by_id[article_id].published_at else None,
                    "sentiment_score": article_by_id[article_id].sentiment_score,
                }
                for article_id in article_ids if article_id in article_by_id
            ],
        }

    return {
        "report_date": report_date.isoformat(),
        "stock_reports": [serialize_report(report) for report in reports if report.report_type == "stock"],
        "industry_reports": [serialize_report(report) for report in reports if report.report_type == "industry"],
    }


@router.get("/stocks")
def get_stocks(db: Session = Depends(get_session)):
    stocks = get_all_stocks(db)
    return [model_to_dict(stock) for stock in stocks]


@router.get("/marketaux/industries")
def get_marketaux_industries():
    return list(MARKETAUX_INDUSTRIES)


@router.get("/stocks/{stock_id}/values")
def get_values(stock_id: int, db: Session = Depends(get_session)):
    values = get_stock_values(db, stock_id)
    return [model_to_dict(value) for value in values]


@router.get("/stocks/{stock_id}/news")
def get_news(stock_id: int, db: Session = Depends(get_session)):
    news = get_stock_news_list(db, stock_id)
    return [model_to_dict(news_item) for news_item in news]


@router.get("/stocks/{stock_id}/resumes")
def get_resumes(stock_id: int, db: Session = Depends(get_session)):
    resumes = get_stock_resumes_list(db, stock_id)
    return [model_to_dict(resume) for resume in resumes]


@router.get("/stocks/search")
def search_stocks(query: str, db: Session = Depends(get_session)):
    if not query or not query.strip():
        return []

    service = get_market_data_provider()
    # Same mapping as /api/news/search: configuration problems are the operator's
    # to fix (400); remote failures are upstream errors (502).
    try:
        return service.search_symbols(query)
    except MCPConfigurationError as error:
        raise HTTPException(status_code=400, detail=str(error)) from None
    except MCPToolRequestError as error:
        raise HTTPException(status_code=502, detail=str(error)) from None
    except MCPRemoteError:
        raise HTTPException(status_code=502, detail="The symbol search request failed.") from None

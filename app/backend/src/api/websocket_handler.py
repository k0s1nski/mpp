import json
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, WebSocket, WebSocketDisconnect
from sqlalchemy.orm import Session

from api.crud import (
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
from database.init_db import get_session
from models.stocks import MARKETAUX_INDUSTRIES, NewsArticle, NewsReport
from agents import update_stocks_workflow
from services.market_data import get_market_data_provider
from services.mcp_remote import MCPToolRequestError
from utils.logger import get_logger

logger = get_logger("websocket_handler")

router = APIRouter(prefix="/api", tags=["trading"])


def _action_response(action: str, data=None, error: str = None):
    return {
        "action": action,
        "status": "error" if error else "success",
        "data": data,
        "error": error,
    }


@router.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket, db: Session = Depends(get_session)):
    await websocket.accept()
    try:
        while True:
            message = await websocket.receive_json()
            action = message.get("action")
            payload = message.get("payload", {})

            try:
                if action == "create_stock":
                    result = create_stock(db, **payload)
                elif action == "read_stock":
                    result = get_stock(db, payload.get("stock_id"))
                elif action == "update_stock":
                    result = update_stock(db, **payload)
                elif action == "delete_stock":
                    delete_stock(db, payload.get("stock_id"))
                    result = {"stock_id": payload.get("stock_id")}
                elif action == "create_stock_value":
                    result = create_stock_value(db, **payload)
                elif action == "read_stock_value":
                    result = get_stock_value(db, payload.get("stock_value_id"))
                elif action == "update_stock_value":
                    result = update_stock_value(db, **payload)
                elif action == "delete_stock_value":
                    delete_stock_value(db, payload.get("stock_value_id"))
                    result = {"stock_value_id": payload.get("stock_value_id")}
                elif action == "create_stock_news":
                    result = create_stock_news(db, **payload)
                elif action == "read_stock_news":
                    result = get_stock_news(db, payload.get("stock_news_id"))
                elif action == "update_stock_news":
                    result = update_stock_news(db, **payload)
                elif action == "delete_stock_news":
                    delete_stock_news(db, payload.get("stock_news_id"))
                    result = {"stock_news_id": payload.get("stock_news_id")}
                elif action == "create_stock_resume":
                    result = create_stock_resume(db, **payload)
                elif action == "read_stock_resume":
                    result = get_stock_resume(db, payload.get("stock_resume_id"))
                elif action == "update_stock_resume":
                    result = update_stock_resume(db, **payload)
                elif action == "delete_stock_resume":
                    delete_stock_resume(db, payload.get("stock_resume_id"))
                    result = {"stock_resume_id": payload.get("stock_resume_id")}
                else:
                    await websocket.send_json(_action_response(action, error="Unknown action"))
                    continue

                await websocket.send_json(_action_response(action, model_to_dict(result)))
            except Exception as exc:
                await websocket.send_json(_action_response(action, error=str(exc)))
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
    try:
        return service.search_symbols(query)
    except Exception as error:
        if isinstance(error, MCPToolRequestError):
            raise HTTPException(status_code=502, detail=str(error)) from None
        raise


@router.post("/run-agent")
def run_agent_endpoint():
    """Run the news gathering and summarization agent workflow."""
    logger.info("=" * 50)
    logger.info("AGENT WORKFLOW STARTED")
    logger.info("=" * 50)
    
    try:
        logger.info("Initiating news gathering and summarization workflow...")
        result = update_stocks_workflow()
        logger.info("Agent workflow completed successfully")
        logger.info(f"Result: {result}")
        logger.info("=" * 50)
        
        return {
            "status": "success",
            "message": "Agent workflow completed successfully",
            "data": result
        }
    except Exception as e:
        logger.error(f"Error during agent workflow: {str(e)}", exc_info=True)
        logger.error("=" * 50)
        
        return {
            "status": "error",
            "message": f"Error running agent: {str(e)}",
            "data": None
        }

"""Stateless general-news search through an explicitly assigned MCP tool."""

from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, Query

from services.mcp_remote import MCPConfigurationError, MCPRemoteError, MCPToolRequestError, get_news

router = APIRouter(prefix="/api/news", tags=["news"])


@router.get("/search")
def search_general_news(
    query: str = Query(min_length=1, max_length=200),
    published_after: str | None = Query(default=None, max_length=10),
    published_before: str | None = Query(default=None, max_length=10),
    limit: int = Query(default=10, ge=1, le=20),
):
    """Search general news; results are returned without creating database records."""
    normalized = query.strip()
    if not normalized:
        raise HTTPException(status_code=422, detail="A non-empty search query is required.")
    today = datetime.now(timezone.utc).date().isoformat()
    try:
        return get_news(
            "general_news",
            normalized,
            published_after or today,
            published_before or today,
            limit,
        )
    except MCPConfigurationError as error:
        raise HTTPException(status_code=400, detail=str(error)) from None
    except MCPToolRequestError as error:
        raise HTTPException(status_code=502, detail=str(error)) from None
    except MCPRemoteError:
        raise HTTPException(status_code=502, detail="The general-news search request failed.") from None

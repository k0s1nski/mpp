from typing import List, Optional
from datetime import datetime

from pydantic import BaseModel, Field, HttpUrl
from pydantic_extra_types.language_code import LanguageAlpha2


class Source(BaseModel):
    id: Optional[str] = Field(None, description="Source identifier, if available")
    name: Optional[str] = Field(None, description="Source display name")
    url: Optional[HttpUrl] = Field(None, description="Source homepage URL")
    country: Optional[str] = Field(None, description="Source country code")


class Article(BaseModel):
    id: str = Field(..., description="Unique article id")
    title: Optional[str] = Field(None, description="Article title")
    description: Optional[str] = Field(None, description="Short description or summary")
    content: Optional[str] = Field(None, description="Full article content (may be truncated)")
    url: Optional[HttpUrl] = Field(None, description="Article URL")
    image: Optional[HttpUrl] = Field(None, description="Image URL for the article")
    publishedAt: Optional[datetime] = Field(None, description="Publication timestamp (ISO 8601)")
    lang: Optional[LanguageAlpha2] = Field(None, description="Language code")
    source: Optional[Source] = Field(None, description="Article source metadata")


class RealTimeArticles(BaseModel):
    message: Optional[str] = Field(None, description="Message about real-time availability or limits")


class Information(BaseModel):
    realTimeArticles: Optional[RealTimeArticles] = Field(None)


class NewsResponse(BaseModel):
    information: Optional[Information] = Field(None)
    totalArticles: int = Field(..., ge=0, description="Total number of articles available")
    articles: List[Article] = Field(default_factory=list, description="List of returned articles")


__all__ = ["Source", "Article", "RealTimeArticles", "Information", "NewsResponse"]

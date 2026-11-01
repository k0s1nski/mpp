from typing import List, Optional, Literal
from pydantic import BaseModel, Field, HttpUrl

class CrawlRequest(BaseModel):
    start_url: HttpUrl = Field(description="The first URL to crawl")
    max_pages: int = Field(default=10, ge=1, le=50, description="Maximum number of pages to crawl")
    max_depth: int = Field(default=2, ge=0, le=5, description="Maximum link depth from the start page")
    include_patterns: List[str] = Field(default_factory=list, description="Optional URL substrings that pages must contain")
    exclude_patterns: List[str] = Field(default_factory=list, description="Optional URL substrings to skip")
    output_format: Literal["markdown", "text", "json"] = Field(default="markdown", description="How cleaned page content should be returned")
    extract_selector: Optional[str] = Field(default=None, description="Optional CSS selector to focus extraction on a page section")

class CrawledPage(BaseModel):
    url: str
    title: Optional[str] = None
    markdown: Optional[str] = None
    text: Optional[str] = None
    links: List[str] = []
    status: Literal["ok", "error"]
    error: Optional[str] = None

class CrawlResponse(BaseModel):
    start_url: str
    pages: List[CrawledPage]
    visited_count: int
    success_count: int
    failed_count: int


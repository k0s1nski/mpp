from utils.crawlService import WebsiteCrawlerService, CrawlRequest
from langchain.tools import tool
import json

crawler_service = WebsiteCrawlerService()

@tool
def crawl_website(url: str) -> str:
    """Get website content."""
    req = CrawlRequest(
        start_url=url,
        max_pages=2,
        max_depth=1,
        # include_patterns=include_patterns or [],
        # exclude_patterns=exclude_patterns or [],
        output_format="text"
        # extract_selector=extract_selector,
    )
    result = crawler_service.crawl(req)
    return json.dumps(result, indent=4)
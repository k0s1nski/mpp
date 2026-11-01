from collections import deque
from urllib.parse import urljoin, urlparse, urldefrag
import requests
from bs4 import BeautifulSoup
from models.crawl import CrawlRequest, CrawlResponse, CrawledPage
from utils.logger import get_logger

logger = get_logger("crawl_service")

class WebsiteCrawlerService:
    def __init__(self, user_agent: str = "MyAgentCrawler/1.0", timeout: int = 15):
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": user_agent})
        self.timeout = timeout

    def _normalize_url(self, base_url: str, href: str) -> str:
        absolute = urljoin(base_url, href)
        absolute, _fragment = urldefrag(absolute)
        return absolute

    def _allowed_url(self, url: str, req: CrawlRequest) -> bool:
        parsed = urlparse(url)
        if parsed.scheme not in {"http", "https"}:
            return False
        if req.include_patterns and not any(p in url for p in req.include_patterns):
            return False
        if any(p in url for p in req.exclude_patterns):
            return False
        return True

    def _extract_content(self, soup: BeautifulSoup, req: CrawlRequest) -> str:
        root = soup.select_one(req.extract_selector) if req.extract_selector else soup
        if root is None:
            return ""

        for tag in root.select("script, style, noscript"):
            tag.decompose()

        if req.output_format == "html":
            return str(root)

        logger.debug("Extracting text content from page...")
        text = root.get_text(separator="\n", strip=True)
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        return "\n".join(lines)

    def _extract_links(self, soup: BeautifulSoup, current_url: str) -> list[str]:
        links = []
        for a in soup.select("a[href]"):
            href = a.get("href")
            if not href:
                continue
            normalized = self._normalize_url(current_url, href)
            links.append(normalized)
        return links

    def crawl(self, req: CrawlRequest) -> CrawlResponse:
        queue = deque([(str(req.start_url), 0)])
        visited = set()
        pages = []

        while queue and len(visited) < req.max_pages:
            current_url, depth = queue.popleft()

            if current_url in visited:
                continue
            if depth > req.max_depth:
                continue
            if not self._allowed_url(current_url, req):
                continue

            visited.add(current_url)

            try:
                response = self.session.get(current_url, timeout=self.timeout)
                response.raise_for_status()

                content_type = response.headers.get("Content-Type", "")
                if "html" not in content_type.lower():
                    pages.append(CrawledPage(
                        url=current_url,
                        status="error",
                        error=f"Unsupported content type: {content_type}"
                    ))
                    continue

                soup = BeautifulSoup(response.text, "html.parser")

                title_tag = soup.find("title")
                title = title_tag.get_text(strip=True) if title_tag else None

                content = self._extract_content(soup, req)
                links = self._extract_links(soup, current_url)
                # TODO: add markdown conversion if req.output_format == "markdown"
                pages.append(CrawledPage(
                    url=current_url,
                    title=title,
                    text=content,
                    links=links,
                    status="ok"
                ))

                if depth < req.max_depth:
                    for link in links:
                        if link not in visited and self._allowed_url(link, req):
                            queue.append((link, depth + 1))

            except Exception as e:
                pages.append(CrawledPage(
                    url=current_url,
                    status="error",
                    error=str(e)
                ))

        return CrawlResponse(
            start_url=str(req.start_url),
            pages=pages,
            visited_count=len(visited),
            success_count=sum(1 for p in pages if p.status == "ok"),
            failed_count=sum(1 for p in pages if p.status == "error"),
        )

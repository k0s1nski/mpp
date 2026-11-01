from langchain_community.tools import tool
from langchain_community.tools.ddg_search import DuckDuckGoSearchRun
import json

@tool
def search_web(query: str) -> str:
    """Perform a web search using DuckDuckGo and return results."""
    search_tool = DuckDuckGoSearchRun()
    results = search_tool.run(query)
    return json.dumps(results)
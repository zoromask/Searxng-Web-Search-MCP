"""
SearXNG Web Search MCP Server

Web search via a SearXNG instance (JSON API), matching the tool surface of
`mcp-searxng` / SearXNG MCP Server: `searxng_web_search` and `web_url_read`.

HTTP/SSE mode (DatumBridge hub): uvicorn app.mcp_server:http_app --host 0.0.0.0 --port 8005
Stdio: python -m app.mcp_server
"""

from __future__ import annotations

import logging
import os
from typing import Literal, Optional

from dotenv import load_dotenv
from fastmcp import FastMCP
from pydantic import Field
from starlette.applications import Starlette
from starlette.responses import JSONResponse, PlainTextResponse, Response
from starlette.routing import Mount, Route

from app.core.exceptions import SearxngError
from app.schemas.mcp_models import UrlReadResponse, WebSearchResponse
from app.services.searxng_client import forward_search_get, searxng_search
from app.services.url_reader import fetch_url_as_markdown, slice_content

load_dotenv()

logger = logging.getLogger(__name__)
logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"))

mcp = FastMCP(
    name="searxng-web-search",
    instructions="""
    SearXNG Web Search MCP provides:
    - searxng_web_search: query the public web through your SearXNG instance (privacy-respecting metasearch).
    - web_url_read: fetch a page and return main content as Markdown-oriented text.

    Requires SEARXNG_URL pointing to a SearXNG base URL (e.g. http://searxng:8080/).
    Ensure the instance allows JSON output for the search API.
    """,
)


@mcp.tool()
async def searxng_web_search(
    query: str = Field(..., description="Search query"),
    pageno: int = Field(default=1, description="Result page number (1-based)"),
    time_range: Optional[Literal["day", "week", "month", "year"]] = Field(
        default=None,
        description="Optional time filter supported by SearXNG",
    ),
    language: str = Field(
        default="all",
        description='Language code (e.g. "en", "en-US") or "all"',
    ),
    safesearch: Optional[int] = Field(
        default=None,
        description="0 = off, 1 = moderate, 2 = strict (omit to use instance default)",
    ),
) -> WebSearchResponse:
    """
    Run a web search through SearXNG (same parameters as the reference SearXNG MCP server).
    Returns structured results and a formatted_text block for quick reading.
    """
    logger.info("MCP: searxng_web_search query=%r page=%s", query, pageno)
    try:
        hits, formatted = await searxng_search(
            query=query,
            pageno=pageno,
            time_range=time_range,
            language=language,
            safesearch=safesearch,
        )
        return WebSearchResponse(
            success=True,
            query=query,
            results=hits,
            formatted_text=formatted,
        )
    except SearxngError as exc:
        logger.warning("searxng_web_search failed: %s", exc.message)
        return WebSearchResponse(
            success=False,
            query=query,
            results=[],
            error=exc.to_dict(),
        )


@mcp.tool()
async def web_url_read(
    url: str = Field(..., description="HTTP(S) URL to fetch"),
    start_char: int = Field(
        default=0,
        description="Start offset in the extracted text",
    ),
    max_length: Optional[int] = Field(
        default=None,
        description="Max characters to return after start_char (omit for full remainder)",
    ),
) -> UrlReadResponse:
    """
    Download a URL and extract main article text as Markdown (via trafilatura).
    Useful after search to read a result page without rendering in a browser.
    """
    logger.info("MCP: web_url_read url=%r", url)
    try:
        body = await fetch_url_as_markdown(url)
        body = slice_content(body, start_char=start_char, max_length=max_length)
        return UrlReadResponse(success=True, url=url, markdown=body)
    except SearxngError as exc:
        logger.warning("web_url_read failed: %s", exc.message)
        return UrlReadResponse(success=False, url=url, error=exc.to_dict())


_base_app = mcp.http_app()


async def health(request):
    return JSONResponse({"status": "ok", "service": "searxng-web-search-mcp"})


async def live(request):
    """Minimal liveness probe: no dependencies on SearXNG or MCP session state."""
    return PlainTextResponse("ok", status_code=200)


def _proxy_error_status(exc: SearxngError) -> int:
    """HTTP status for failed /search proxy (502 = bad gateway to SearXNG, 503 = not configured)."""
    if exc.error_code == "CONFIG_ERROR":
        return 503
    return 502


async def proxy_search(request):
    """
    Forward GET /search to SEARXNG (same query string). Lets you curl this MCP port to
    verify JSON search without hitting SearXNG's host/port directly.
    """
    try:
        upstream = await forward_search_get(request.url.query)
    except SearxngError as exc:
        status = _proxy_error_status(exc)
        logger.warning(
            "GET /search proxy failed: %s [%s] -> HTTP %s",
            exc.message,
            exc.error_code,
            status,
        )
        return JSONResponse(
            {"error": "search proxy failed", **exc.to_dict()},
            status_code=status,
        )
    ct = upstream.headers.get("content-type")
    media = ct.split(";")[0].strip() if ct else None
    return Response(
        content=upstream.content,
        status_code=upstream.status_code,
        media_type=media,
    )


http_app = Starlette(
    routes=[
        Route("/live", live),
        Route("/health", health),
        Route("/search", proxy_search, methods=["GET"]),
        Mount("/", _base_app),
    ],
    lifespan=getattr(_base_app, "lifespan", None),
)

if __name__ == "__main__":
    logger.info("Starting SearXNG Web Search MCP Server (stdio mode)")
    mcp.run()

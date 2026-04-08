"""Pydantic models for SearXNG Web Search MCP tools."""

from typing import List, Optional

from pydantic import BaseModel, Field


class SearchHit(BaseModel):
    """Single search result from SearXNG."""

    title: str = Field(default="", description="Result title")
    url: str = Field(default="", description="Result URL")
    content: str = Field(
        default="",
        description="Snippet or excerpt",
    )
    score: float = Field(default=0.0, description="Relevance score when provided by SearXNG")


class WebSearchResponse(BaseModel):
    """Response from searxng_web_search."""

    success: bool = Field(..., description="Whether the search completed successfully")
    query: str = Field(default="", description="Query that was executed")
    results: List[SearchHit] = Field(default_factory=list, description="Search hits")
    formatted_text: Optional[str] = Field(
        default=None,
        description="Human-readable block of results (title, description, URL, score)",
    )
    error: Optional[dict] = Field(default=None, description="Error details if success=False")


class UrlReadResponse(BaseModel):
    """Response from web_url_read."""

    success: bool = Field(..., description="Whether the URL was fetched and converted")
    url: str = Field(default="", description="Fetched URL")
    markdown: Optional[str] = Field(
        default=None,
        description="Main article content as Markdown-oriented text",
    )
    error: Optional[dict] = Field(default=None, description="Error details if success=False")

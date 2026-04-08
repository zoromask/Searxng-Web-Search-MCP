"""Fetch a URL and extract readable text (Markdown-oriented), aligned with mcp-searxng web_url_read."""

from __future__ import annotations

import os
from typing import Optional

import httpx
import trafilatura

from app.core.exceptions import SearxngError


async def fetch_url_as_markdown(
    url: str,
    max_download_bytes: int = 2_000_000,
) -> str:
    headers: dict[str, str] = {}
    ua = os.environ.get("USER_AGENT")
    if ua:
        headers["User-Agent"] = ua
    timeout = httpx.Timeout(60.0)
    try:
        async with httpx.AsyncClient(timeout=timeout, trust_env=True, follow_redirects=True) as client:
            resp = await client.get(url, headers=headers)
    except httpx.RequestError as exc:
        raise SearxngError(
            message=f"Failed to fetch URL: {exc}",
            error_code="NETWORK_ERROR",
            retryable=True,
            original_error=exc,
        ) from exc

    if resp.status_code >= 400:
        raise SearxngError(
            message=f"URL returned HTTP {resp.status_code}",
            error_code="UPSTREAM_ERROR",
            retryable=resp.status_code >= 500,
        )

    raw = resp.content
    if len(raw) > max_download_bytes:
        raw = raw[:max_download_bytes]
    try:
        html = raw.decode(resp.encoding or "utf-8", errors="replace")
    except Exception:
        html = raw.decode("utf-8", errors="replace")

    extracted = trafilatura.extract(
        html,
        url=url,
        output_format="markdown",
        include_comments=False,
        include_tables=True,
    )
    if not extracted or not extracted.strip():
        raise SearxngError(
            message="Could not extract main text from the page.",
            error_code="EXTRACTION_FAILED",
            retryable=False,
        )
    return extracted.strip()


def slice_content(
    text: str,
    start_char: int = 0,
    max_length: Optional[int] = None,
) -> str:
    start = max(0, start_char)
    if max_length is None or max_length < 1:
        return text[start:]
    return text[start : start + max_length]

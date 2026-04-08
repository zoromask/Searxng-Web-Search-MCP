"""HTTP client for SearXNG JSON search API (same contract as mcp-searxng)."""

from __future__ import annotations

import os
from typing import Any, List, Literal, Optional, Tuple
from urllib.parse import urljoin, urlparse

import httpx

from app.core.exceptions import SearxngError
from app.schemas.mcp_models import SearchHit

TimeRange = Optional[Literal["day", "week", "month", "year"]]


def _base_url() -> str:
    raw = (os.environ.get("SEARXNG_URL") or "").strip()
    if not raw:
        raise SearxngError(
            message="SEARXNG_URL is not set. Point it at your SearXNG instance (e.g. http://searxng:8080).",
            error_code="CONFIG_ERROR",
            retryable=False,
        )
    return raw if raw.endswith("/") else raw + "/"


def _explain_connect_failure(request_url: str, exc: Exception) -> str:
    """Human-readable message when the HTTP client cannot reach SearXNG."""
    try:
        p = urlparse(request_url)
        if p.scheme and p.netloc:
            target = f"{p.scheme}://{p.netloc}{p.path or ''}"
        else:
            target = request_url[:160] + ("…" if len(request_url) > 160 else "")
    except Exception:
        target = request_url[:160] + ("…" if len(request_url) > 160 else "")

    parts = [f"Cannot reach SearXNG ({target}): {exc}."]
    base = (os.environ.get("SEARXNG_URL") or "").strip().lower()
    if "localhost" in base or "127.0.0.1" in base:
        parts.append(
            "SEARXNG_URL uses localhost/127.0.0.1 — from inside Docker that refers to this container, "
            "not your host. Use http://host.docker.internal:<port> (Docker Desktop), "
            "http://172.17.0.1:<port> (common Linux bridge), or your Kubernetes Service DNS name."
        )
    else:
        parts.append(
            "Check that SearXNG is up, listens on 0.0.0.0 (not only 127.0.0.1), "
            "and that this container shares a Docker network / DNS name with SearXNG when applicable."
        )
    return " ".join(parts)


def _search_auth_headers() -> Tuple[Optional[httpx.BasicAuth], dict[str, str]]:
    headers: dict[str, str] = {}
    user = os.environ.get("AUTH_USERNAME")
    pw = os.environ.get("AUTH_PASSWORD")
    auth = httpx.BasicAuth(user, pw) if user and pw else None
    ua = os.environ.get("USER_AGENT")
    if ua:
        headers["User-Agent"] = ua
    # SearXNG botdetection logs ERROR if neither header is set (common for server-to-server calls).
    # Set SEARXNG_CLIENT_IP="" to skip sending these (e.g. if a reverse proxy adds them).
    if os.environ.get("SEARXNG_CLIENT_IP", "127.0.0.1").strip():
        client_ip = os.environ.get("SEARXNG_CLIENT_IP", "127.0.0.1").strip()
        first = client_ip.split(",")[0].strip()
        headers.setdefault("X-Forwarded-For", client_ip)
        headers.setdefault("X-Real-IP", first)
    return auth, headers


def _build_search_url(
    query: str,
    pageno: int,
    time_range: TimeRange,
    language: str,
    safesearch: Optional[int],
) -> str:
    base = _base_url()
    endpoint = urljoin(base, "search")
    params: dict[str, Any] = {
        "q": query,
        "format": "json",
        "pageno": str(max(1, pageno)),
    }
    if time_range:
        params["time_range"] = time_range
    if language and language != "all":
        params["language"] = language
    if safesearch is not None and safesearch in (0, 1, 2):
        params["safesearch"] = str(safesearch)
    return str(httpx.Request("GET", endpoint, params=params).url)


def _parse_results(data: dict[str, Any]) -> List[SearchHit]:
    raw_list = data.get("results")
    if not isinstance(raw_list, list):
        return []
    hits: List[SearchHit] = []
    for item in raw_list:
        if not isinstance(item, dict):
            continue
        try:
            score = float(item.get("score") or 0)
        except (TypeError, ValueError):
            score = 0.0
        hits.append(
            SearchHit(
                title=str(item.get("title") or ""),
                content=str(item.get("content") or ""),
                url=str(item.get("url") or ""),
                score=score,
            )
        )
    return hits


def _format_hits(hits: List[SearchHit]) -> str:
    blocks = []
    for r in hits:
        blocks.append(
            f"Title: {r.title}\n"
            f"Description: {r.content}\n"
            f"URL: {r.url}\n"
            f"Relevance Score: {r.score:.3f}"
        )
    return "\n\n".join(blocks)


async def searxng_search(
    query: str,
    pageno: int = 1,
    time_range: TimeRange = None,
    language: str = "all",
    safesearch: Optional[int] = None,
) -> Tuple[List[SearchHit], Optional[str]]:
    """
    Call SearXNG /search?format=json and return structured hits plus formatted text.
    Raises SearxngError on transport or HTTP errors.
    """
    url = _build_search_url(query, pageno, time_range, language, safesearch)
    auth, headers = _search_auth_headers()
    timeout = httpx.Timeout(60.0)
    try:
        async with httpx.AsyncClient(timeout=timeout, trust_env=True) as client:
            resp = await client.get(url, auth=auth, headers=headers)
    except httpx.RequestError as exc:
        raise SearxngError(
            message=_explain_connect_failure(url, exc),
            error_code="NETWORK_ERROR",
            retryable=True,
            original_error=exc,
        ) from exc

    if resp.status_code >= 400:
        body = resp.text[:2000] if resp.text else ""
        raise SearxngError(
            message=f"SearXNG returned HTTP {resp.status_code}: {body}",
            error_code="UPSTREAM_ERROR",
            retryable=resp.status_code >= 500,
            original_error=body,
        )

    try:
        data = resp.json()
    except ValueError as exc:
        raise SearxngError(
            message="SearXNG response was not valid JSON. Enable JSON format on the instance.",
            error_code="INVALID_RESPONSE",
            retryable=False,
            original_error=exc,
        ) from exc

    if not isinstance(data, dict):
        raise SearxngError(
            message="Unexpected SearXNG JSON shape (expected object).",
            error_code="INVALID_RESPONSE",
            retryable=False,
        )

    hits = _parse_results(data)
    if not hits:
        return [], f'No results found for query: "{query}"'

    return hits, _format_hits(hits)


async def forward_search_get(query_string: str) -> httpx.Response:
    """
    Raw GET {SEARXNG_URL}/search?{query_string} (pass-through for HTTP debug proxy).
    Raises SearxngError on missing config or network failure only; upstream HTTP status is returned as-is.
    """
    endpoint = urljoin(_base_url(), "search")
    url = f"{endpoint}?{query_string}" if query_string else endpoint
    auth, headers = _search_auth_headers()
    timeout = httpx.Timeout(60.0)
    try:
        async with httpx.AsyncClient(timeout=timeout, trust_env=True) as client:
            return await client.get(url, auth=auth, headers=headers)
    except httpx.RequestError as exc:
        raise SearxngError(
            message=_explain_connect_failure(url, exc),
            error_code="NETWORK_ERROR",
            retryable=True,
            original_error=exc,
        ) from exc

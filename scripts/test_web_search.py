#!/usr/bin/env python3
"""
Smoke-test searxng_web_search (and optionally web_url_read) against a running MCP server.

Prerequisites:
  - SearXNG reachable from the MCP container/host (SEARXNG_URL set where the server runs)
  - MCP server: uvicorn app.mcp_server:http_app --host 0.0.0.0 --port 8005
  - Dependencies: pip install -r requirements_mcp.txt

Usage:
  python scripts/test_web_search.py
  python scripts/test_web_search.py --url http://localhost:8005/mcp/ --query "python asyncio"
  python scripts/test_web_search.py --read-url "https://example.com"
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

# Project root on path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

try:
    from fastmcp import Client
except ImportError:
    print("Install dependencies: pip install -r requirements_mcp.txt", file=sys.stderr)
    sys.exit(1)

DEFAULT_MCP_URL = "http://localhost:8005/mcp/"


def _print_tool_result(label: str, data: object) -> None:
    if hasattr(data, "model_dump"):
        payload = data.model_dump()
    elif isinstance(data, dict):
        payload = data
    else:
        payload = {"repr": repr(data)}
    print(f"\n=== {label} ===")
    print(json.dumps(payload, indent=2, default=str))


async def main() -> int:
    p = argparse.ArgumentParser(description="Test SearXNG web search MCP tools")
    p.add_argument("--url", default=DEFAULT_MCP_URL, help=f"MCP HTTP URL (default: {DEFAULT_MCP_URL})")
    p.add_argument("--query", default="Model Context Protocol", help="Search query for searxng_web_search")
    p.add_argument(
        "--read-url",
        default=None,
        help="If set, also call web_url_read with this URL",
    )
    args = p.parse_args()

    url = args.url
    if not url.endswith("/"):
        url += "/"

    async with Client(url) as client:
        tools = await client.list_tools()
        names = sorted(t.name for t in tools)
        print("Tools:", names)
        expected = {"searxng_web_search", "web_url_read"}
        missing = expected - set(names)
        if missing:
            print("FAIL: missing tools:", missing, file=sys.stderr)
            return 1

        result = await client.call_tool(
            "searxng_web_search",
            {"query": args.query, "pageno": 1},
            raise_on_error=False,
        )
        data = result.data if hasattr(result, "data") else result
        _print_tool_result("searxng_web_search", data)

        if isinstance(data, dict):
            if not data.get("success"):
                print(
                    "\nSearch failed (check SEARXNG_URL on the server and that SearXNG returns JSON).",
                    file=sys.stderr,
                )
                return 1
        elif hasattr(data, "success") and not data.success:
            print(
                "\nSearch failed (check SEARXNG_URL on the server and that SearXNG returns JSON).",
                file=sys.stderr,
            )
            return 1

        if args.read_url:
            r2 = await client.call_tool(
                "web_url_read",
                {"url": args.read_url},
                raise_on_error=False,
            )
            d2 = r2.data if hasattr(r2, "data") else r2
            _print_tool_result("web_url_read", d2)

    print("\nPASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))

#!/bin/bash
# Entrypoint for SearXNG Web Search MCP Server (HTTP/SSE)
# Usage: ./mcp_server_entrypoint.sh

cd "$(dirname "$0")"
uvicorn app.mcp_server:http_app --host 0.0.0.0 --port 8005

# Design: SearXNG Web Search MCP

## Purpose

HTTP MCP server that exposes **web search** and **URL text extraction** to the DatumBridge platform. It is a **tool provider** (FastMCP), same class of service as `google-drive-mcp` and `social-listening`: Studio / execution engines call **`POST {baseURL}/mcp`** with Streamable HTTP JSON-RPC (`initialize`, `tools/list`, `tools/call`).

## Architecture

```
┌─────────────────────┐         ┌──────────────────────────┐         ┌─────────────┐
│ DatumBridge Studio  │  HTTP   │ searxng-web-search-mcp   │  HTTP   │  SearXNG    │
│ / execution engine  │────────▶│ FastMCP :8005 /health    │────────▶│ /search     │
│                     │         │ searxng_web_search       │         │ JSON API    │
└─────────────────────┘         └──────────────────────────┘         └─────────────┘
```

- **SearXNG** is a **separate workload** (its own Deployment/Service). This MCP only holds `SEARXNG_URL` and calls it over the cluster network.
- No search state is stored in the MCP process; credentials for Google-style OAuth are N/A (optional Basic auth to SearXNG via env).

## Alignment with DatumBridge MCP services

Same conventions as `google-drive-mcp`, `datumbridge-mcp-ws-hub` (for HTTP MCP contract), and `social-listening`:

| Area | Convention |
|------|------------|
| Container | Multi-stage `Dockerfile`, non-root user, `HEALTHCHECK` on `/health` |
| Listen port | **8005** (container and Service targetPort) |
| Liveness | `GET /live` → plain text `ok` (minimal; suitable for `startupProbe` / `livenessProbe`) |
| Health | `GET /health` → `{"status":"ok","service":"searxng-web-search-mcp"}` |
| MCP | FastMCP Streamable HTTP under `/` (e.g. `POST /mcp/`) |
| Config | Environment variables (see `.env.example`); entrypoint fails fast if `SEARXNG_URL` missing |
| Deploy | **Kubernetes**: build image from this repo; roll out with **`datumbridge-deploy-service`** (same flow as hub / other MCP images). See repo `README.md` → *Kubernetes (production)*. |

## Kubernetes deployment model

- **Do not rely on Docker Compose** in production; DatumBridge uses **Kubernetes**.
- **MCP image**: `docker build` from repository root `Dockerfile`; deploy service creates **Deployment + Service** with **`server_port` = `8005`** (match `CMD` / `EXPOSE`).
- **SearXNG**: deploy separately (official `searxng/searxng` image or equivalent). Mount **`deploy/searxng-settings.yml`** at `/etc/searxng/settings.yml` (ConfigMap or similar) so **`json`** is enabled under `search.formats`.
- **`SEARXNG_URL`**: must be reachable from the **MCP pod**. Prefer in-cluster DNS, e.g. `http://<searxng-service>.<namespace>.svc.cluster.local:8080`, or short name `http://searxng:8080` when **same namespace**.

## Security notes

- Replace **`server.secret_key`** in `deploy/searxng-settings.yml` for non-dev SearXNG.
- `web_url_read` fetches arbitrary URLs; restrict at network policy / egress if required.
- Optional `AUTH_*` and `SEARXNG_CLIENT_IP` documented in `.env.example`.

## Error shape

Tool responses use Pydantic models with `success`, structured fields, and `error` dicts compatible with DatumBridge patterns (`error_code`, `error_message`, `retryable`, `original_provider_error`).

# SearXNG Web Search MCP

MCP server for **web search** using a **SearXNG** instance. Tool definitions and HTTP behavior align with the reference [SearXNG MCP server](https://github.com/ihor-sokoliuk/MCP-searxng) (`searxng_web_search`, `web_url_read`), implemented in Python with **FastMCP** like `google-drive-mcp` and `social-listening`.

## Prerequisites

- A running [SearXNG](https://github.com/searxng/searxng) instance with **`json` enabled under `search.formats`** in settings. The official `searxng/searxng` image defaults to **HTML only**, so `?format=json` returns **403 Forbidden** until you add `json` (see `deploy/searxng-settings.yml`; mount it via ConfigMap in Kubernetes).
- Set `SEARXNG_URL` on the **MCP** workload to the SearXNG base URL **as seen from the MCP pod** (e.g. in-cluster `http://searxng:8080` or FQDN `http://searxng.mcp-tools.svc.cluster.local:8080`).

## Tools

| Tool | Description |
|------|-------------|
| `searxng_web_search` | Search via SearXNG JSON API (`q`, `format=json`, pagination, time range, language, safesearch). |
| `web_url_read` | Fetch a URL and extract main content as Markdown-oriented text (trafilatura). |

## Configuration

See `.env.example`. Supported environment variables:

- `SEARXNG_URL` (required for search)
- `SEARXNG_CLIENT_IP` — optional; sent as `X-Forwarded-For` / `X-Real-IP` to SearXNG (default 
`127.0.0.1`). Set empty to omit.
- `AUTH_USERNAME` / `AUTH_PASSWORD` — optional Basic auth toward SearXNG
- `USER_AGENT` — optional outbound User-Agent
- `HTTP_PROXY` / `HTTPS_PROXY` — respected by `httpx` (`trust_env=True`)

## Run locally

```bash
pip install -r requirements_mcp.txt
export SEARXNG_URL=http://localhost:8080
uvicorn app.mcp_server:http_app --host 0.0.0.0 --port 8005
```

Stdio (Claude Desktop / local MCP):

```bash
python -m app.mcp_server
```

- Liveness: `GET /live` → plain text `ok` (use for probes right after pod start)
- Health: `GET /health` → `{"status":"ok","service":"searxng-web-search-mcp"}`
- Debug proxy: `GET /search?...` forwards to `{SEARXNG_URL}/search?...` (same query string), so you can `curl "http://localhost:8005/search?q=test&format=json"` without calling SearXNG’s port directly.
- MCP streamable HTTP is mounted at `/` like other DatumBridge MCP services.

## Docker (image build)

The repo ships a **`Dockerfile`** for CI and for **`datumbridge-deploy-service`** (same pattern as `google-drive-mcp` and `datumbridge-mcp-ws-hub`). The container listens on **8005**; health checks use **`/health`**.

```bash
docker build -t searxng-web-search-mcp .
```

For a **local** smoke test (not Kubernetes):

```bash
docker run -p 8005:8005 -e SEARXNG_URL=http://<host-reachable-from-container>:8080 searxng-web-search-mcp
```

If you omit `SEARXNG_URL`, the entrypoint exits and prints a hint in `docker logs`.

**Note:** `http://127.0.0.1` / `localhost` inside the container is **the MCP container itself**, not another pod or the node. Use a Service DNS name, node IP, or whatever your environment exposes.

## Kubernetes (production)

DatumBridge deploys MCP services on **Kubernetes**, not Docker Compose (same approach as **`datumbridge-mcp-ws-hub`**).

### 1. Deploy this MCP server

**Production:** use **`datumbridge-deploy-service`** to build from this Git repository, push the image, and create the **Deployment** and **Service**. See **`dtb-agent-kit/datumbridge-deploy-service/DEPLOY.md`** for `POST /api/v1/deploy` fields (`repository_url`, `dockerfile_path`, **`server_port`: `8005`**, etc.). Set environment variables on the Deployment (at minimum **`SEARXNG_URL`**).

**Manual / dev:** apply your own **Deployment + Service** with:

- **containerPort / targetPort:** `8005`
- **liveness/readiness:** `GET /health` (HTTP 200, JSON `status: ok`)

Note the **Service** name and **namespace** (Helm often suffixes the name, e.g. `searxng-web-search-mcp-main` in `mcp-tools`). DatumBridge Studio or the tool registry should use the in-cluster base URL, for example:

`http://<mcp-service>.<mcp-namespace>.svc.cluster.local:8005`

A short name like `http://searxng-web-search-mcp:8005` only works when the caller is in the **same** namespace.

### 2. Deploy SearXNG (separate workload)

Run SearXNG as its **own** Deployment/Service (e.g. image `searxng/searxng`). Mount **`deploy/searxng-settings.yml`** as **`/etc/searxng/settings.yml`** using a **ConfigMap** (or Secret) so the JSON API is enabled and optional engines are trimmed:

```bash
kubectl -n <namespace> create configmap searxng-settings \
  --from-file=settings.yml=deploy/searxng-settings.yml
```

Mount the key `settings.yml` at **`/etc/searxng/settings.yml`** (e.g. `subPath: settings.yml`). Expose port **8080** (or the port your SearXNG image uses) behind a **ClusterIP Service** named e.g. `searxng`.

**Change `server.secret_key`** in `deploy/searxng-settings.yml` for non-dev clusters.

### 3. Point the MCP at SearXNG

Set on the **MCP** Deployment:

| Variable | Example (same namespace as SearXNG) | Example (cross-namespace) |
|----------|--------------------------------------|---------------------------|
| `SEARXNG_URL` | `http://searxng:8080` | `http://searxng.mcp-tools.svc.cluster.local:8080` |
| `SEARXNG_CLIENT_IP` | `127.0.0.1` | `127.0.0.1` |

Optional: `SEARXNG_CLIENT_IP`, `AUTH_USERNAME` / `AUTH_PASSWORD`, `USER_AGENT`, `HTTP_PROXY` / `HTTPS_PROXY` (see `.env.example`).

### 4. Verify

From a debug pod or the MCP pod (**wait until the Deployment is Ready**; the app needs a short moment after the process starts):

```bash
curl -fsS "http://<mcp-service>.<ns>.svc.cluster.local:8005/live"
curl -fsS "http://<mcp-service>.<ns>.svc.cluster.local:8005/health"
curl -fsS "http://<mcp-service>.<ns>.svc.cluster.local:8005/search?q=test&format=json" | head -c 200
kubectl -n <mcp-ns> exec deploy/<mcp-deployment> -- wget -qO- "http://127.0.0.1:8005/live"
kubectl -n <mcp-ns> exec deploy/<mcp-deployment> -- wget -qO- "http://searxng:8080/search?q=test&format=json" | head -c 200
```

If **`curl: (52) Empty reply from server`**, see **`k8s/README.md`** (wrong port, pod not ready, missing Endpoints, or mesh). Confirm **`kubectl exec ... http://127.0.0.1:8005/live`** inside the MCP pod first.

### Troubleshooting: `NETWORK_ERROR` / “All connection attempts failed”

The MCP pod cannot open TCP to `SEARXNG_URL`. Typical causes on Kubernetes:

1. **Wrong URL** — `http://localhost:8080` from the MCP pod targets **the MCP pod**, not SearXNG. Use **Service DNS**.
2. **Wrong namespace / Service name** — typo in FQDN; confirm `kubectl get svc -n <ns>`.
3. **NetworkPolicy** — egress from MCP namespace to SearXNG Service/port blocked.
4. **Port mismatch** — `SEARXNG_URL` port must match the SearXNG Service **targetPort**.

Debug:

```bash
kubectl -n <mcp-ns> exec deploy/<mcp-deployment> -- wget -qO- "http://<same-as-SEARXNG_URL>/search?q=test&format=json" | head -c 200
```

### Troubleshooting: DatumBridge Studio **Run Test** → `404` and URL contains **`tools/undefined/execute`**

Studio was calling the MCP registry with a missing tool key. The execute path must use the tool’s Mongo **`oid`**, registry **`id`**, or **`name`** (in that order). Use an updated **datumbridge-studio** build, or re-import/sync the tool so registry documents include `oid` / `id`. The request shape is `POST {MCP_BASE}/api/v1/tools/{toolKey}/execute` with body `{ "parameters": { ... } }`.

### Troubleshooting: **403 Forbidden** on `/search?...&format=json`

Usually means **`json` is not listed in** `search.formats` in SearXNG settings. The stock Docker template only allows `html`. Fix by merging in `json` (see `deploy/searxng-settings.yml`) or follow [SearXNG settings: use default settings](https://docs.searxng.org/admin/settings/settings.html#use-default-settings).

### SearXNG log lines you might see

| Message | Meaning |
|--------|---------|
| `loading engine ahmia failed` / `torch` | Optional engines (Tor / special) could not load; SearXNG marks them inactive. Harmless. `deploy/searxng-settings.yml` **removes** some of these when mounted so they are not loaded at all. |
| `missing config file: ... limiter.toml` | Bot-detection limiter has no extra TOML; **warning only** while `server.limiter` is off. |
| `X-Forwarded-For nor X-Real-IP header is set!` | Bot-detection expected a client IP. This MCP now sends **`X-Forwarded-For`** / **`X-Real-IP`** by default (`127.0.0.1`; override with **`SEARXNG_CLIENT_IP`**). |
| `karmasearch` … **HTTP 403** / `SearxEngineAccessDenied` | The **KarmaSearch API** blocked the instance (rate limit, region, etc.). SearXNG suspends that engine temporarily. The bundled `deploy/searxng-settings.yml` **removes** KarmaSearch engines so these lines stop; other engines still return results. |

## Testing web search

You need a **reachable SearXNG** instance and **`SEARXNG_URL`** set in the environment of the MCP process (Kubernetes Deployment env, or your local shell for dev).

### 1. Sanity-check search JSON

Either hit SearXNG directly:

```bash
curl -sS "${SEARXNG_URL}/search?q=test&format=json" | head -c 500
```

Or, with the MCP server running and `SEARXNG_URL` set **for that process**, use the built-in proxy on port 8005:

```bash
curl -sS "http://localhost:8005/search?q=test&format=json" | head -c 500
```

You should see JSON with a `results` array. If you get HTML or an error, fix SearXNG or JSON settings before testing MCP.

### 2. Run the MCP server

```bash
export SEARXNG_URL=http://localhost:8080   # your instance
pip install -r requirements_mcp.txt
uvicorn app.mcp_server:http_app --host 127.0.0.1 --port 8005
```

### 3. Health

```bash
curl -sS http://127.0.0.1:8005/health
```

### 4. Call `searxng_web_search` via the test script

From the repo root (`searxng-web-search-mcp/`):

```bash
python scripts/test_web_search.py --url http://127.0.0.1:8005/mcp/ --query "python asyncio"
```

Optional second tool:

```bash
python scripts/test_web_search.py --read-url "https://example.com"
```

The script uses the FastMCP HTTP client (same idea as `google-drive-mcp/scripts/test_mcp_tools.py`). Stdio mode (`python -m app.mcp_server`) is for desktop MCP hosts; use HTTP + `scripts/test_web_search.py` for quick integration tests.

## Layout

- `k8s/` — reference Service/Deployment (**port 8005**, probes, `SEARXNG_URL`) and smoke-test notes
- `design.md` — architecture and Kubernetes alignment with other DatumBridge MCP services
- `app/mcp_server.py` — FastMCP tools, `http_app` with `/health`
- `app/services/searxng_client.py` — SearXNG `/search?format=json` client
- `app/services/url_reader.py` — URL fetch + extraction
- `app/schemas/mcp_models.py` — Pydantic response models
- `deploy/searxng-settings.yml` — SearXNG overlay (JSON format + engine tweaks); mount in K8s via ConfigMap

# Deploying IronTax on Ubuntu Linux with Docker & NVIDIA RTX 6000 Ada (48 GB VRAM)

This guide covers running IronTax as a hardened REST + Streamable HTTP MCP tax intelligence server on Ubuntu Linux alongside a local GPU LLM server (vLLM or Ollama) on an NVIDIA RTX 6000 Ada (48 GB VRAM).

## Architecture Overview

```
AI Agent / MCP Client / Reverse Proxy (TLS)
                │  HTTPS + Authorization: Bearer <IRONTAX_API_KEY>
                ▼
┌──────────────────────────────────────────────────────────┐
│ Docker: irontax (Gunicorn WSGI, uid 10001, read-only FS) │
│   • REST API:          /api/*  (port 8765)               │
│   • Streamable MCP:    POST /mcp (Bearer authenticated)  │
│   • Liveness probe:    GET /api/health (unauthenticated) │
│   • Readiness + SHA:   GET /api/ready  (authenticated)   │
│   • Live KB reload:    POST /api/admin/reload            │
│   • Encrypted volume:  /data (home, clients, watch)      │
└─────────────────────────┬────────────────────────────────┘
                          │ http://host.docker.internal:8000/v1 (or :11434/v1)
                          ▼
┌──────────────────────────────────────────────────────────┐
│ Ubuntu Host + NVIDIA RTX 6000 Ada (48 GB VRAM)           │
│   • vLLM or Ollama (OpenAI-compatible /v1 API)           │
│   • Zero taxpayer data ever leaves your Ubuntu server    │
└──────────────────────────────────────────────────────────┘
```

- **Zero external LLM dependency for math:** IronTax's tax engine is 100% deterministic Python standard library. The local RTX 6000 Ada LLM is strictly optional (used only when you invoke text fact-extraction, issue discovery, reviewer challenge, or research synthesis).
- **Compact fact-extraction prompts:** `Assistant.extract_facts()` scopes facts to the target `return_type`, `jurisdiction`, and `question` / `topics` (rather than dumping all 2,291 cross-return inputs), keeping prompts well within local vLLM/Ollama structured-output grammar limits.
- **Worker memory sizing:** The packaged knowledge base takes ~32 MB per Gunicorn worker; warming `irontax_research` (the 711-snapshot BM25 index) adds ~450–650 MB per worker. The default `GUNICORN_CMD_ARGS="--workers 2 --threads 4 --timeout 180 --graceful-timeout 30 --error-logfile -"` keeps RAM around ~1.0–1.4 GB under heavy research load while providing 8 concurrent request slots and 180s headroom for local GPU LLM calls. Adjust `--workers` in `.env` based on host RAM.

---

## 1. Prerequisites on Ubuntu

```bash
# Docker Engine + Compose plugin
sudo apt-get update && sudo apt-get install -y ca-certificates curl gnupg
# (Follow official Docker Engine install for Ubuntu if not already installed)
docker --version
docker compose version

# Verify NVIDIA RTX 6000 Ada driver (48 GB VRAM)
nvidia-smi
```

---

## 2. Configure Secrets & Environment

```bash
cp .env.example .env
chmod 600 .env
```

Generate a strong Bearer API key, put it in `.env` first (Compose requires a non-empty `IRONTAX_API_KEY`), and then generate a Fernet workspace encryption key:

```bash
# 1) Generate IRONTAX_API_KEY and set it in .env
openssl rand -hex 32

# 2) Build image and generate IRONTAX_KEY (Fernet master key)
docker compose build
docker compose run --rm irontax irontax client keygen
```

Edit `.env`:
- Set `IRONTAX_API_KEY=<hex token>`
- Set `IRONTAX_KEY=<fernet key>`
- Set `IRONTAX_ALLOWED_HOSTS=localhost,127.0.0.1,irontax,tax.yourdomain.internal`
- Keep `IRONTAX_REQUIRE_AUTH=1`, `IRONTAX_REQUIRE_ENCRYPTION=1`, and `IRONTAX_ZERO_DATA_RETENTION=1`.

---

## 3. Start the IronTax Server

```bash
docker compose up -d irontax
docker compose ps
docker compose logs -f irontax
```

### Verify Liveness, Readiness, Auth & KB Provenance

```bash
source .env

# Unauthenticated liveness probe (200 OK)
curl -fsS http://127.0.0.1:8765/api/health

# Protected endpoint without token MUST return 401 Unauthorized
curl -i http://127.0.0.1:8765/api/ready

# Authenticated readiness + KB SHA-256 fingerprint
curl -fsS -H "Authorization: Bearer ${IRONTAX_API_KEY}" \
  http://127.0.0.1:8765/api/ready

# OpenAPI 3.1 discovery schema
curl -fsS -H "Authorization: Bearer ${IRONTAX_API_KEY}" \
  http://127.0.0.1:8765/api/openapi.json | head -c 200

# Container diagnostics (KB health, fingerprint, extras, env)
docker compose exec irontax irontax doctor

# Deterministic tax calculation (2024 Single $50,000 wages -> $4,019)
curl -fsS -X POST http://127.0.0.1:8765/api/calculate \
  -H "Authorization: Bearer ${IRONTAX_API_KEY}" \
  -H "Content-Type: application/json" \
  -d '{"tax_year": 2024, "facts": {"filing_status": "single", "wages": 50000}, "targets": ["regular_tax"]}'
```

### Live Knowledge Base Reload

After updating rule/authority snapshots on a mounted KB or upgrading rules in place, clear the cached knowledge base across all Gunicorn workers without dropping connections:

```bash
curl -fsS -X POST http://127.0.0.1:8765/api/admin/reload \
  -H "Authorization: Bearer ${IRONTAX_API_KEY}" \
  -H "Content-Type: application/json" \
  -d '{}'
```

`POST /api/admin/reload` reloads the handling worker immediately and atomically updates `${IRONTAX_HOME}/.kb_reload_stamp` so every other Gunicorn worker invalidates its KB and research caches automatically on its next REST or `/mcp` request. For a full Gunicorn worker respawn (e.g. after upgrading Python code), send `SIGHUP`:

```bash
docker compose kill -s HUP irontax
```

---

## 4. Connect AI Agents via Streamable HTTP MCP (`POST /mcp`)

IronTax exposes all **20 MCP tools** (plus read-only `resources` and workflow `prompts`) over authenticated Streamable HTTP at `POST /mcp`: `irontax_fact_schema`, `irontax_calculate`, `irontax_resolve`, `irontax_plan`, `irontax_extract`, `irontax_simulate`, `irontax_payroll`, `irontax_multiyear`, `irontax_rollforward`, `irontax_rules`, `irontax_explain`, `irontax_constraints`, `irontax_authority`, `irontax_capabilities`, `irontax_kb_status`, `irontax_sources`, `irontax_research`, `irontax_authorities_verify`, `irontax_watch`, and `irontax_newlaw`.

> **Agent context tip:** Filter `irontax_fact_schema` by `return_type`/`search`/`limit` and pass `compact: true` to `irontax_resolve` so responses stay compact (~35–40 KB instead of ~785 KB) inside local 32K-context RTX 6000 Ada models.
>
> **Watch timeout note:** When calling `irontax_watch` over `POST /mcp`, pass `only: ["<source-id>", ...]` to check targeted sources well within Gunicorn's `--timeout 180` worker timeout. Use the dedicated `irontax-watch` background service (`docker compose --profile watch up -d`) for full 711-source sweeps.

### Test `POST /mcp` with `curl`

```bash
# 1) Initialize handshake
curl -fsS -X POST http://127.0.0.1:8765/mcp \
  -H "Authorization: Bearer ${IRONTAX_API_KEY}" \
  -H "Content-Type: application/json" \
  -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{}}'

# 2) List all 20 tools
curl -fsS -X POST http://127.0.0.1:8765/mcp \
  -H "Authorization: Bearer ${IRONTAX_API_KEY}" \
  -H "Content-Type: application/json" \
  -d '{"jsonrpc":"2.0","id":2,"method":"tools/list","params":{}}'

# 3) Call irontax_calculate
curl -fsS -X POST http://127.0.0.1:8765/mcp \
  -H "Authorization: Bearer ${IRONTAX_API_KEY}" \
  -H "Content-Type: application/json" \
  -d '{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"irontax_calculate","arguments":{"tax_year":2024,"facts":{"filing_status":"single","wages":50000},"targets":["regular_tax"]}}}'
```

### Concrete MCP Client Configurations (Streamable HTTP)

#### Claude Code
```bash
claude mcp add --transport http irontax https://tax.yourdomain.internal/mcp \
  --header "Authorization: Bearer ${IRONTAX_API_KEY}"
```

#### Claude Desktop (`claude_desktop_config.json`)
Use either remote HTTP support or `mcp-remote` as a lightweight bridge:
```json
{
  "mcpServers": {
    "irontax": {
      "command": "npx",
      "args": [
        "-y",
        "mcp-remote",
        "https://tax.yourdomain.internal/mcp",
        "--header",
        "Authorization: Bearer YOUR_IRONTAX_API_KEY"
      ]
    }
  }
}
```

#### Cursor (`.cursor/mcp.json`)
```json
{
  "mcpServers": {
    "irontax": {
      "type": "http",
      "url": "https://tax.yourdomain.internal/mcp",
      "headers": {
        "Authorization": "Bearer YOUR_IRONTAX_API_KEY"
      }
    }
  }
}
```

#### Antigravity (`mcp_config.json`)
```json
{
  "mcpServers": {
    "irontax": {
      "serverUrl": "https://tax.yourdomain.internal/mcp",
      "headers": {
        "Authorization": "Bearer YOUR_IRONTAX_API_KEY"
      }
    }
  }
}
```

#### OpenWebUI (External MCP or OpenAPI Tool Server)
- **MCP (Streamable HTTP):** Admin Panel → Settings → External Tools → Add Server → Type `MCP (Streamable HTTP)`, URL `https://tax.yourdomain.internal/mcp`, Auth `Bearer`, Token `<IRONTAX_API_KEY>`.
- **OpenAPI Tool Server:** Add OpenAPI server pointing to `https://tax.yourdomain.internal/api/openapi.json` with Bearer token `<IRONTAX_API_KEY>`.

### Safe Remote PDF Extraction over MCP

In Docker (`IRONTAX_SERVER_MODE=1`), local filesystem `path` reads in `irontax_extract` are **disabled by default** to prevent arbitrary file reads across tenants. Send base64-encoded fillable IRS PDFs instead:

```json
{
  "name": "irontax_extract",
  "arguments": {
    "documents": [
      {
        "name": "w2-2025.pdf",
        "content_base64": "<base64 PDF bytes>",
        "owner": "taxpayer"
      }
    ]
  }
}
```

If you intentionally mount a dedicated drop folder for local paths, bind-mount it read-only to `/data/extract` and set `IRONTAX_EXTRACT_ROOT=/data/extract`.

---

## 5. Pairing with Local vLLM or Ollama on the NVIDIA RTX 6000 Ada (48 GB VRAM)

With 48 GB of VRAM on an RTX 6000 Ada, you can serve high-accuracy 32B (BF16/FP8) or 70B (AWQ/FP8) models completely on-premise with zero external data transfer.

### Option A: vLLM on Ubuntu Host (Recommended for Concurrency & JSON-Schema Grammar)

```bash
# Example: Qwen2.5-32B-Instruct (FP8) with API key auth on port 8000
vllm serve Qwen/Qwen2.5-32B-Instruct \
  --quantization fp8 \
  --host 0.0.0.0 \
  --port 8000 \
  --api-key "${IRONTAX_LLM_API_KEY}" \
  --max-model-len 32768 \
  --gpu-memory-utilization 0.90
```

Configure `.env`:
```ini
IRONTAX_ALLOW_REMOTE=1
IRONTAX_VLLM_URL=http://host.docker.internal:8000/v1
IRONTAX_LLM_API_KEY=your-vllm-api-key
IRONTAX_LLM_TIMEOUT=120
IRONTAX_LLM_MAX_TOKENS=4096
```

Use `--model vllm:Qwen/Qwen2.5-32B-Instruct` when running LLM-assisted CLI commands inside the container.

### Option B: Ollama on Ubuntu Host

By default, Ollama binds only to `127.0.0.1:11434`, which is unreachable from inside Docker containers. Expose it on the host bridge interface (gated by UFW below):

```bash
sudo systemctl edit ollama
# Add:
# [Service]
# Environment="OLLAMA_HOST=0.0.0.0:11434"

sudo systemctl daemon-reload && sudo systemctl restart ollama
ollama pull qwen2.5:32b
```

Configure `.env`:
```ini
IRONTAX_ALLOW_REMOTE=1
IRONTAX_OLLAMA_URL=http://host.docker.internal:11434/v1
```

Use `--model ollama:qwen2.5:32b`.

### Firewall Rules (UFW) for Docker Compose Custom Bridges (`br-+`)

Docker Compose creates project bridge interfaces named `br-<hash>` (typically in `172.16.0.0/12`), NOT only `docker0`. Allow only Docker bridge subnets to reach host ports `8000` (vLLM) / `11434` (Ollama) and deny external access:

```bash
# Allow container-to-host LLM calls from docker0 and Compose br-+ bridges
sudo ufw allow in on docker0 to any port 8000 proto tcp
sudo ufw allow in on br-+ from 172.16.0.0/12 to any port 8000 proto tcp
sudo ufw allow in on docker0 to any port 11434 proto tcp
sudo ufw allow in on br-+ from 172.16.0.0/12 to any port 11434 proto tcp
```

### Container-to-Host Connectivity Smoke Test

Verify the running `irontax` container can reach your host GPU server before relying on LLM extraction:

```bash
# Check vLLM /v1/models from inside the container
docker compose exec irontax python -c "import os, urllib.request; req=urllib.request.Request(os.environ['IRONTAX_VLLM_URL']+'/models', headers={'Authorization': 'Bearer '+os.environ.get('IRONTAX_LLM_API_KEY','')}); print(urllib.request.urlopen(req, timeout=5).read().decode()[:300])"

# Or run built-in diagnostics with LLM reachability probe
docker compose exec irontax irontax doctor --check-llm
```

---

## 6. Scheduled US Tax-Law Watch Service

Enable the optional watchdog container so your AI server stays alerted to IRS form revisions, final releases of drafts, Internal Revenue Bulletins, and Title 26 public laws:

```bash
docker compose --profile watch up -d
docker compose logs -f irontax-watch
```

Reports (`<YYYY-MM-DD>.json`/`.md` and `new-law-<YYYY-MM-DD>.json`/`.md`) are written into `/data/watch` inside the `irontax-data` volume. The watchdog is strictly **read-only** against the packaged knowledge base — a qualified reviewer inspects alerts and ingests official updates via `irontax sources add` + `irontax authorities verify`.

---

## 7. Reverse Proxy (TLS) & Production Hardening Checklist

Always terminate TLS in front of IronTax (do not expose plain HTTP on the public internet).

### Example Caddyfile

```caddyfile
tax.yourdomain.internal {
    reverse_proxy 127.0.0.1:8765 {
        header_up Host {host}
        header_up X-Real-IP {remote_host}
    }
}
```

### Example Nginx TLS Reverse Proxy

Set `client_max_body_size 30m;` to accommodate 25 MB base64-encoded PDF uploads to `/api/extract` and `/mcp`, `proxy_read_timeout 180s;` to match Gunicorn's worker timeout, and `proxy_buffering off;` for low-latency MCP responses:

```nginx
server {
    listen 443 ssl http2;
    server_name tax.yourdomain.internal;

    ssl_certificate     /etc/letsencrypt/live/tax.yourdomain.internal/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/tax.yourdomain.internal/privkey.pem;

    client_max_body_size 30m;

    location / {
        proxy_pass         http://127.0.0.1:8765;
        proxy_http_version 1.1;
        proxy_set_header   Host $host;
        proxy_set_header   X-Real-IP $remote_addr;
        proxy_set_header   X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header   X-Forwarded-Proto $scheme;
        proxy_read_timeout 180s;
        proxy_buffering    off;
    }
}
```

### Encryption Key Rotation (`MultiFernet`)

IronTax derives a per-tenant HKDF-SHA256 Fernet key per client workspace and binds ciphertext to `(client_id, kind, name)`. To rotate the master key without downtime:

1. Generate a new Fernet key (`new_key`) via `docker compose run --rm irontax irontax client keygen`.
2. Update `.env`: `IRONTAX_KEY=<new_key>,<old_key>` and restart `irontax` (`docker compose up -d irontax`).
3. Re-encrypt each tenant workspace under `<new_key>`:
   ```bash
   # CLI command (per client)
   docker compose exec irontax irontax client rotate <client_id>

   # Or rotate every client workspace in Python
   docker compose exec irontax python -c "from irontax.workspace import Workspace, list_clients; [print(c['id'], len(Workspace(c['id']).rotate_keys())) for c in list_clients()]"
   ```
4. Remove `<old_key>` from `IRONTAX_KEY` once all workspaces are rotated and restart `irontax`.

### Security Checklist (IRC §7216 / Taxpayer Confidentiality)

- [ ] `IRONTAX_BIND_IP=127.0.0.1` behind a TLS reverse proxy (or private WireGuard/VPN interface).
- [ ] Strong 256-bit `IRONTAX_API_KEY` set; `IRONTAX_REQUIRE_AUTH=1`.
- [ ] `IRONTAX_ALLOWED_HOSTS` lists only exact hostnames (no wildcard `*` unless behind a trusted proxy).
- [ ] `IRONTAX_KEY` set and backed up securely outside `/data`; `IRONTAX_REQUIRE_ENCRYPTION=1`.
- [ ] Local RTX 6000 Ada vLLM/Ollama preferred; if a cloud provider is ever enabled, keep `IRONTAX_ZERO_DATA_RETENTION=1` (refuses 30-day retention models).
- [ ] Regular encrypted backups of the `irontax-data` Docker volume.

---

## 8. Troubleshooting

| Symptom | Root Cause | Fix |
|---|---|---|
| `403 Forbidden` (`non-local Host header`) | Reverse-proxy hostname or LAN IP not in `IRONTAX_ALLOWED_HOSTS` | Add your hostname to `IRONTAX_ALLOWED_HOSTS` in `.env` and run `docker compose up -d irontax` |
| `401 Unauthorized` on `/api/*` or `/mcp` | Missing or mismatched `Authorization: Bearer <IRONTAX_API_KEY>` header | Send exact `IRONTAX_API_KEY` from `.env`; `/api/health` is the only unauthenticated endpoint |
| `415 Unsupported Media Type` on `POST` | Missing `Content-Type: application/json` header | Always send `-H "Content-Type: application/json"` on REST and `/mcp` POST requests |
| Container cannot reach vLLM/Ollama (`Connection refused` / timeout) | Ollama bound to `127.0.0.1` or UFW blocking Compose `br-+` bridge | Set `OLLAMA_HOST=0.0.0.0:11434`, add UFW `br-+` rules (`172.16.0.0/12`), and test with `irontax doctor --check-llm` |
| LLM call refused (`remote provider disabled`) | `host.docker.internal` is non-loopback and `IRONTAX_ALLOW_REMOTE=0` | Set `IRONTAX_ALLOW_REMOTE=1` in `.env` when calling host-side vLLM/Ollama from Docker |
| Workspace init/save fails (`IRONTAX_KEY is required`) | `IRONTAX_REQUIRE_ENCRYPTION=1` with empty `IRONTAX_KEY` | Generate a Fernet key via `docker compose run --rm irontax irontax client keygen` and set `IRONTAX_KEY` in `.env` |
| `irontax_watch` times out over `POST /mcp` | Full 711-source sweep exceeds Gunicorn's `--timeout 180` | Pass `only: ["<source-id>"]` over MCP, or run `docker compose --profile watch up -d` for full background sweeps |
| High RAM usage under concurrent research | Each Gunicorn worker holds a ~450–650 MB BM25 index once warmed | Keep `GUNICORN_CMD_ARGS` at `--workers 2 --threads 4` (or reduce `--workers 1 --threads 8` on memory-constrained hosts) |

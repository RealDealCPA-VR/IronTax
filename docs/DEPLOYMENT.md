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
- **Compact fact-extraction prompts:** `Assistant.extract_facts()` scopes facts to the target `return_type` and optional `topics` (rather than dumping all 2,289 cross-return inputs), keeping prompts well within local vLLM/Ollama structured-output grammar limits.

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

Generate a strong Bearer API key and a Fernet workspace encryption key:

```bash
# 1) Generate IRONTAX_API_KEY
openssl rand -hex 32

# 2) Build image and generate IRONTAX_KEY (Fernet master key)
docker compose build
docker compose run --rm --no-deps --entrypoint python irontax -m irontax client keygen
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

IronTax exposes all **17 MCP tools** over authenticated Streamable HTTP at `POST /mcp` (including `irontax_resolve`, `irontax_calculate`, `irontax_plan`, `irontax_extract`, `irontax_simulate`, `irontax_payroll`, `irontax_multiyear`, `irontax_rollforward`, `irontax_watch`, `irontax_newlaw`, `irontax_sources`, `irontax_research`, and `irontax_authorities_verify`).

> **Watch timeout note:** When calling `irontax_watch` over `POST /mcp`, pass `only: ["<source-id>", ...]` to check targeted sources well within Gunicorn's `--timeout 120` worker timeout. Use the dedicated `irontax-watch` background service (`docker compose --profile watch up -d`) for full 711-source sweeps.

### Test `POST /mcp` with `curl`

```bash
# 1) Initialize handshake
curl -fsS -X POST http://127.0.0.1:8765/mcp \
  -H "Authorization: Bearer ${IRONTAX_API_KEY}" \
  -H "Content-Type: application/json" \
  -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{}}'

# 2) List all 17 tools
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

### Example MCP Client Configuration (Streamable HTTP)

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
```

Use `--model vllm:Qwen/Qwen2.5-32B-Instruct` when running LLM-assisted CLI commands inside the container.

### Option B: Ollama on Ubuntu Host

```bash
# Configure Ollama to listen on the Docker bridge (e.g. OLLAMA_HOST=0.0.0.0:11434 behind firewall)
ollama pull qwen2.5:32b
```

Configure `.env`:
```ini
IRONTAX_ALLOW_REMOTE=1
IRONTAX_OLLAMA_URL=http://host.docker.internal:11434/v1
```

Use `--model ollama:qwen2.5:32b`.

> **Firewall note (UFW):** Allow traffic from the Docker bridge subnet (`docker0` / `br-*`) to port `8000` (vLLM) or `11434` (Ollama), and block those ports from the public internet!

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

Always terminate TLS in front of IronTax (do not expose plain HTTP on the public internet). Example **Caddyfile**:

```caddyfile
tax.yourdomain.internal {
    reverse_proxy 127.0.0.1:8765 {
        header_up Host {host}
        header_up X-Real-IP {remote_host}
    }
}
```

### Encryption Key Rotation (`MultiFernet`)

IronTax derives a per-tenant HKDF-SHA256 Fernet key per client workspace and binds ciphertext to `(client_id, kind, name)`. To rotate the master key without downtime:

1. Generate a new Fernet key (`new_key`).
2. Update `.env`: `IRONTAX_KEY=<new_key>,<old_key>` and restart `irontax`.
3. Re-encrypt existing tenant files under `<new_key>` using `Workspace(client_id).rotate_keys()`.
4. Remove `<old_key>` from `IRONTAX_KEY` once all workspaces are rotated.

### Security Checklist (IRC §7216 / Taxpayer Confidentiality)

- [ ] `IRONTAX_BIND_IP=127.0.0.1` behind a TLS reverse proxy (or private WireGuard/VPN interface).
- [ ] Strong 256-bit `IRONTAX_API_KEY` set; `IRONTAX_REQUIRE_AUTH=1`.
- [ ] `IRONTAX_ALLOWED_HOSTS` lists only exact hostnames (no wildcard `*` unless behind a trusted proxy).
- [ ] `IRONTAX_KEY` set and backed up securely outside `/data`; `IRONTAX_REQUIRE_ENCRYPTION=1`.
- [ ] Local RTX 6000 Ada vLLM/Ollama preferred; if a cloud provider is ever enabled, keep `IRONTAX_ZERO_DATA_RETENTION=1` (refuses 30-day retention models).
- [ ] Regular encrypted backups of the `irontax-data` Docker volume.

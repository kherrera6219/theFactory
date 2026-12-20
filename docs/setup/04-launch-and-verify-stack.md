# Step 04 — Launching the Stack, Health Checks and Topology Management

Document version: 2026.12.18  
Last updated: 2026-12-18  
Status: Canonical  
Audience: Operators, DevOps engineers, and developers

This step builds and starts the containerized theFactory control plane, verifies readiness and the 43-agent Gemini 4 tier distribution, and shows how to inspect topologies or stop safely without wiping persistent data.

---

## 1. Launch Option A — Condensed Topology *(Recommended Default)*

In Condensed mode (`TOPOLOGY_MODE=condensed`), shared Pod Workers A/B/C/D run all 20 specialist languages alongside the API Gateway, Orchestrator, Audit Worker, Protocol Bus MCP, Sandbox Runner, Dependency Provisioner, Mission Control UI, PostgreSQL + PgBouncer, Redis, Qdrant, Milvus, Neo4j, SeaweedFS, and Jaeger.

**Direct CLI (Windows PowerShell / Linux / macOS):**
```powershell
docker compose --env-file .env -f deploy/docker-compose.yaml up -d --build --wait
```

**Or via `Makefile`:**
```bash
make up-condensed
```

---

## 2. Launch Option B — Full-Dedicated 43-Agent Fleet *(High Isolation)*

Use Full-Dedicated mode only when testing isolated per-agent containers (requires 32–64 GB RAM):

```powershell
# First ensure TOPOLOGY_MODE=full-dedicated in .env, then run:
docker compose --env-file .env -f deploy/docker-compose.yaml -f deploy/docker-compose.full-dedicated-agents.yaml --profile full-dedicated-agents up -d --build --wait
```

Or via `Makefile`:
```bash
make up
```

---

## 3. Service Port Map & Health Verification

All host-published bindings default to loopback (`127.0.0.1`) so services are not exposed externally.

| Service | Host URL | Purpose | Health Check |
|---|---|---|---|
| **Mission Control UI** | `http://localhost:3100` | Next.js 16 Operator UI & PM Chat | `GET /api/health` |
| **API Gateway** | `http://127.0.0.1:8100` | Public/authenticated mission intake & SSE proxy | `GET /readyz` |
| **Orchestrator** | `http://127.0.0.1:8101` | Mission Flow v2 engine & 43-agent state machine | `GET /livez` |
| **Protocol Bus MCP** | `http://127.0.0.1:8102` | Redis 6-lane protocol bus server | `GET /health` |
| **Dashboard (Legacy/Ops)** | `http://127.0.0.1:8180` | Telemetry overview service | Container healthcheck |
| **PostgreSQL / PgBouncer** | `127.0.0.1:5433` (direct) / `127.0.0.1:5432` (pooled) | System-of-record DB (`ulr`) + TLS `verify-full` | Container healthcheck |
| **Redis** | `127.0.0.1:6380` | 6 Protocol streams & ephemeral out-of-band Vault | Container healthcheck |
| **Qdrant / Milvus / Neo4j** | `:6334`, `:19530`, `:7474`/`:7687` | Knowledge Lake vectors & structural graph | Container healthchecks |
| **SeaweedFS Object Store** | `127.0.0.1:9000` | S3-compatible artifact & legal-hold store | Container healthcheck |
| **Jaeger Tracing UI** | `http://127.0.0.1:16686` | Distributed OpenTelemetry traces across all services | Browser / `:16686` |

### Verify Gateway Readiness & Live 70-Agent Model Distribution

**Windows (PowerShell):**
```powershell
Invoke-RestMethod -Uri "http://127.0.0.1:8100/readyz" -Method Get | ConvertTo-Json -Compress

$intKey = ((Get-Content ".env" | Where-Object { $_ -match '^INTERNAL_SERVICE_API_KEY=' }) -replace '^INTERNAL_SERVICE_API_KEY=', '').Trim()
$agents = Invoke-RestMethod -Uri "http://127.0.0.1:8101/internal/operations/agent-integrations" -Headers @{ "x-api-key" = $intKey } -Method Get
[PSCustomObject]@{
  llm_strategy_version = $agents.llm_strategy_version
  llm_provider_counts  = $agents.llm_provider_counts
  llm_model_counts     = $agents.llm_model_counts
} | ConvertTo-Json -Depth 4
```

**macOS / Linux (Bash):**
```bash
curl -fsS http://127.0.0.1:8100/readyz
echo ""
INT_KEY="$(grep -E '^INTERNAL_SERVICE_API_KEY=' .env | cut -d= -f2-)"
curl -fsS -H "x-api-key: $INT_KEY" http://127.0.0.1:8101/internal/operations/agent-integrations | python3 -c "import json,sys; d=json.load(sys.stdin); print(json.dumps({'version':d.get('llm_strategy_version'),'models':d.get('llm_model_counts')}, indent=2))"
```

Expected output for default `GEMINI_MODEL=gemini-4-tiered` across the 70-agent fleet:
```json
{
  "llm_strategy_version": "2026-12-20",
  "llm_provider_counts": { "gemini": 70 },
  "llm_model_counts": {
    "gemini-4-carbon": 13,
    "gemini-4-helium": 7,
    "gemini-4-hydrogen": 12,
    "gemini-4-neon": 38
  }
}
```

### Verify All 6 Always-On Data Stores & Protocol Bus Lanes

All six data stores stay always-on in Condensed mode (`db_ready`, `redis_healthy`, `qdrant_ready`, `milvus_ready`, `neo4j_ready`, `object_storage_ready`), and `AGENT-03-BROKER` subscribes to `lanes=['delta', 'rho', 'sigma']` (`ProtocolBusConsumer`):

```powershell
docker exec thefactory-app-orchestrator-1 python -c "import urllib.request, json; d=json.loads(urllib.request.urlopen('http://127.0.0.1:8001/health', timeout=10).read()); print({k: d.get(k) for k in ('ok','db_ready','redis_healthy','qdrant_ready','milvus_ready','neo4j_ready','object_storage_ready','agents_total')})"
docker logs --tail 40 thefactory-app-orchestrator-1 2>&1 | Select-String "ProtocolBusConsumer"
```

Inspect active topology status at any time:
```powershell
.\.venv\Scripts\python scripts/manage_topology.py --status
```

---

## 4. Optional Observability Stack (Prometheus, Grafana, Loki)

To start Grafana dashboards alongside the running core stack:

```powershell
docker compose -f deploy/docker-compose.monitoring.yaml up -d
# Or: make monitor-up
```

---

## 5. Stopping the Stack Safely (Preserving Data vs. Wiping)

Ordinary `down` commands **preserve all persistent volumes** (`postgres-data`, `redis-data`, `qdrant-data`, `neo4j-data`, `milvus-data`, `object-store-data`, `mission-control-vault`):

```powershell
# Safe stop (Condensed) — keeps all missions, artifacts, and vault keys:
docker compose --env-file .env -f deploy/docker-compose.yaml down
# Or: make down-condensed

# Safe stop (Full-Dedicated):
docker compose --env-file .env -f deploy/docker-compose.yaml -f deploy/docker-compose.full-dedicated-agents.yaml --profile full-dedicated-agents down
```

Only add `-v` (`make down-condensed-wipe` / `make down-wipe`) when you intentionally want to destroy all local database rows, knowledge stores, and encrypted vault entries.

---

**Next step:** [Step 05 — Mission Control Configuration, First Build & QC Workflows](05-first-mission-and-operator-workflows.md)

# Step 04 — Launching the Stack, Health Checks and Topology Management

Document version: 2026.12.21
Last updated: 2026-12-21
Status: Canonical  
Audience: Operators, DevOps engineers, and developers

[Document ID TF-02-006](../MASTER_INDEX.md#section-02)

Start one deployment, then verify the console, gateway and orchestrator separately. The registry has 70 roles. The number of containers depends on the topology.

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

## 2. Launch option B — dedicated worker profile

For dedicated workers, use the explicit service selection in [the Makefile](../../Makefile). Review the plan from the repository root before launch. These targets invoke Windows PowerShell for certificate generation.

```powershell
make -n up
make up
```

The `full-dedicated-agents` overlay adds dedicated managers and individual workers for a subset of the roster. Enabling a Compose profile alone can also start the shared workers. The `TOPOLOGY_MODE` variable does not select Compose files or filter services. Check for running shared pods before switching and verify which heartbeats are synthesized. Treat the 70 roles as routing entries.

---

## 3. Service Port Map & Health Verification

The sample environment and base Compose file default published bindings to loopback (`127.0.0.1`) so services are not exposed externally.

| Service | Host URL | Purpose | Health Check |
|---|---|---|---|
| **Mission Control UI** | `http://localhost:3100` | Next.js 16 Operator UI & PM Chat | `GET /api/health` and open `/` |
| **API Gateway** | `http://127.0.0.1:8100` | Public/authenticated mission intake & SSE proxy | `GET /readyz` |
| **Orchestrator** | `http://127.0.0.1:8101` | Mission Flow v2 engine & mission state machine | `GET /readyz` |
| **Protocol Bus MCP** | `http://127.0.0.1:8102` | Redis 6-lane protocol bus server | `GET /health` |
| **Dashboard (Legacy/Ops)** | `http://127.0.0.1:8180` | Telemetry overview service | `GET /readyz` |
| **PostgreSQL / PgBouncer** | `127.0.0.1:5433` (direct) / `127.0.0.1:5432` (pooled with sample environment, Compose fallback 5434) | System-of-record DB (`ulr`). See [TLS boundaries](03-tls-certificates-and-sandbox-images.md) | Container healthcheck |
| **Redis** | `127.0.0.1:6380` | 6 Protocol streams & ephemeral out-of-band Vault | Container healthcheck |
| **Qdrant / Milvus / Neo4j** | `:6334`, `:19530`, `:7474`/`:7687` | Knowledge Lake vectors & structural graph | Container healthchecks |
| **SeaweedFS Object Store** | `127.0.0.1:9000` | S3-compatible artifact & legal-hold store | Container healthcheck |
| **Jaeger Tracing UI** | `http://127.0.0.1:16686` | Distributed OpenTelemetry traces across all services | Browser / `:16686` |

### Verify readiness and the default role distribution

Use the actual published ports. The [Mission Control health route](../../apps/mission-control/app/api/health/route.ts) returns a static service response. A healthy web process does not verify backend dependencies. For the gateway, orchestrator and dashboard, require a successful HTTP response and `ready: true` from each `/readyz`. Inspect failed dependencies before launching work. Older UI builds may lack the health route. Confirm the image revision when you see a 404.

The commands below assume a condensed source checkout using the sample ports. The agent summary requires authorized access to that checkout’s `.env`. Keep the key and any diagnostic output private.

**Windows (PowerShell):**
```powershell
$ui = Invoke-RestMethod "http://127.0.0.1:3100/api/health"
if ($ui.ok -ne $true -or $ui.service -ne "mission-control") { throw "Unexpected web console" }
foreach ($port in 8100, 8101, 8180) {
  $state = Invoke-RestMethod "http://127.0.0.1:$port/readyz"
  if ($state.ready -ne $true) { throw "Service on port $port is not ready" }
  $state | Select-Object service, ready
}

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
curl -fsS http://127.0.0.1:3100/api/health
for port in 8100 8101 8180; do
  curl -fsS "http://127.0.0.1:$port/readyz" | python3 -c 'import json,sys; d=json.load(sys.stdin); print(d.get("service"),d.get("ready")); sys.exit(0 if d.get("ready") is True else 1)' || break
done
INT_KEY="$(grep -E '^INTERNAL_SERVICE_API_KEY=' .env | cut -d= -f2-)"
printf 'x-api-key: %s\n' "$INT_KEY" | curl -fsS -H @- http://127.0.0.1:8101/internal/operations/agent-integrations | python3 -c "import json,sys; d=json.load(sys.stdin); print(json.dumps({'version':d.get('llm_strategy_version'),'models':d.get('llm_model_counts')}, indent=2))"
unset INT_KEY
```

Example integration map with `GEMINI_MODEL=gemini-4-tiered` and no effective overrides. The strategy version identifies the routing policy. Actual calls and registered assignments are separate metrics.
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

### Verify the six data stores and protocol bus

Use the same project, environment and Compose files used at launch. These examples assume the condensed source stack. For an installed desktop deployment, identify its separate project before inspecting status. Missing fields are unknown. Verify a matching record in each store before claiming end-to-end operation.

```powershell
docker compose --env-file .env -f deploy/docker-compose.yaml exec -T orchestrator python -c "import urllib.request, json; d=json.loads(urllib.request.urlopen('http://127.0.0.1:8001/health', timeout=10).read()); print({k: d.get(k) for k in ('ok','db_ready','redis_healthy','qdrant_ready','milvus_ready','neo4j_ready','object_storage_ready','agents_total')})"
docker compose --env-file .env -f deploy/docker-compose.yaml logs --tail 40 orchestrator 2>&1 | Select-String "ProtocolBusConsumer"
```

The topology helper counts the default source Compose project `deploy`. For the app use `docker compose ls` to identify the project and `docker ps --filter label=com.docker.compose.project=thefactory-app` for running containers.
```powershell
.\.venv\Scripts\python scripts/manage_topology.py --status
```

---

## 4. Optional Observability Stack (Prometheus, Grafana, Loki)

To start Grafana dashboards alongside the running core stack:

```powershell
docker compose --env-file .env -f deploy/docker-compose.monitoring.yaml up -d
# Or: make monitor-up
```

---

## 5. Stop the stack after evaluation

**Skip this section during setup.** Continue to Step 05 while the stack is running. Once all active work has finished, the commands below remove the selected containers and network while retaining named volumes. Confirm project identity and backups first.

```powershell
# Condensed source stack
docker compose --env-file .env -f deploy/docker-compose.yaml down
# Or: make down-condensed

# Safe stop (Full-Dedicated):
docker compose --env-file .env -f deploy/docker-compose.yaml -f deploy/docker-compose.full-dedicated-agents.yaml --profile full-dedicated-agents down
```

Only add `-v` (`make down-condensed-wipe` / `make down-wipe`) when you intentionally want to destroy all local database rows, knowledge stores, and encrypted vault entries.

---

**Next step:** [Step 05 — Mission Control Configuration, First Build & QC Workflows](05-first-mission-and-operator-workflows.md)

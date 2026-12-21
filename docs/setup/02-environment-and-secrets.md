# Step 02 — Environment Configuration, Secrets and Model Fleet Setup

Document version: 2026.12.21
Last updated: 2026-12-21
Status: Canonical  
Audience: Operators, DevOps engineers, and developers

[Document ID TF-02-004](../MASTER_INDEX.md#section-02)

This step creates `.env` from `.env.example`, replaces every `CHANGE_ME_*` placeholder with cryptographically random 32-byte (64-hex-character) values, wires matching credential pairs correctly, and configures your LLM provider route.

---

## 1. Critical `.env` Formatting Rule (Read Before Editing)

**Never add inline `#` comments on variable lines inside `.env`.**

The repository validator treats inline comments as part of most assignment values. Put explanations on their own lines. Keep validation output private because an error can include the value that failed the check.

Leave `SANDBOX_WORKSPACE_HOST_ROOT` commented out to use the source checkout’s `.sandbox-workspace` directory. If you override the path, use an absolute host path shared by Docker and keep the orchestrator and runner mounts consistent.

---

## 2. Create `.env` and Auto-Populate Cryptographic Secrets

These commands are for a new source installation only. If an environment file or data volumes already exist, preserve the original credentials and compare the file with the template manually. Replacing the encryption key can make stored slots unreadable. For the desktop app, use the [first-run wizard](06-windows-desktop-build-and-install.md) instead.

On Windows, create the file once. On Linux and macOS, skip this PowerShell block and use the Bash script below.

```powershell
if (Test-Path -LiteralPath .env) { throw "Preserve the existing .env" }
Copy-Item -LiteralPath .env.example -Destination .env
```

Now generate unique random 32-byte (`64` hex character) secrets. Crucially, several variables form **secret families** that **must match each other** across connection strings and callers:

| Secret Family | Variables That Must Share the Exact Same Value | Why |
|---|---|---|
| **Postgres Password** | `POSTGRES_PASSWORD`, password inside `POSTGRES_URL`, password inside `MIGRATION_POSTGRES_URL`, password inside `LANGGRAPH_CHECKPOINTER_POSTGRES_URL` | PostgreSQL container, PgBouncer (`:5432`), and direct Alembic/schema migrations must authenticate identically |
| **Redis Password** | `REDIS_PASSWORD`, password inside `REDIS_URL` | Redis server (`requirepass`) and `rediss://` clients must match |
| **Internal Service / Operator Key** | `INTERNAL_SERVICE_API_KEY`, primary key prefix in `ORCHESTRATOR_API_KEYS=<key>=mutate,read` | Mission Control & API Gateway call Orchestrator with `INTERNAL_SERVICE_API_KEY` and Orchestrator checks `ORCHESTRATOR_API_KEYS` |
| **Protocol Bus Key** | `MCP_API_KEY` (and `PROTOCOL_BUS_API_KEY` if set explicitly) | `protocol-bus-mcp` enforces `MCP_API_KEY`; Orchestrator falls back to `MCP_API_KEY` automatically if `PROTOCOL_BUS_API_KEY` is blank |
| **Object Store Credentials** | `OBJECT_STORAGE_ACCESS_KEY=factory-object-store` and `OBJECT_STORAGE_SECRET_KEY` | SeaweedFS (`object-store`) and Orchestrator read the same env pair |
| **Mission Control AES-256 Vault Key** | `MISSION_CONTROL_ADMIN_KEY` | Must be **exactly 64 hex characters** (32 bytes) because Mission Control also uses it to AES-256-GCM encrypt `.thefactory/vault.json` |
| **Grafana Password** | `GRAFANA_ADMIN_PASSWORD` (and non-default `GRAFANA_ADMIN_USER`, e.g., `factory-admin`) | Required by optional monitoring compose stack |

You can populate **every** `CHANGE_ME_*` placeholder safely in one pass using this self-contained script (matching all secret families automatically while leaving your LLM keys blank for Section 3):

**Windows (PowerShell):**
```powershell
$envPath = (Resolve-Path -LiteralPath ".env").Path
if ((Get-FileHash -LiteralPath $envPath).Hash -ne (Get-FileHash -LiteralPath ".env.example").Hash) {
  throw "Generate secrets only from an unmodified template"
}
$content = Get-Content $envPath -Raw

function New-Hex32 {
  $bytes = New-Object byte[] 32
  [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
  ([System.BitConverter]::ToString($bytes)).Replace("-", "").ToLowerInvariant()
}

$families = @{
  pg       = New-Hex32
  redis    = New-Hex32
  neo4j    = New-Hex32
  obj      = New-Hex32
  grafana  = New-Hex32
  internal = New-Hex32
  mcAdmin  = New-Hex32
  mcSess   = New-Hex32
  vault    = New-Hex32
  orchAdm  = New-Hex32
  orchRo   = New-Hex32
  podA     = New-Hex32
  podB     = New-Hex32
  podC     = New-Hex32
  podD     = New-Hex32
  audit    = New-Hex32
  mcp      = New-Hex32
  hmac     = New-Hex32
  rateHmac = New-Hex32
}

$lines = $content -split "`r?`n" | ForEach-Object {
  $line = $_
  if ($line -match '^\s*#' -or $line -notmatch '=') { return $line }
  $k, $v = $line -split '=', 2
  switch ($k) {
    'POSTGRES_PASSWORD'                  { "POSTGRES_PASSWORD=$($families.pg)" }
    'POSTGRES_URL'                       { "POSTGRES_URL=postgresql://postgres:$($families.pg)@postgres:5432/ulr?sslmode=verify-full&sslrootcert=deploy/.local/postgres-certs/ca.crt" }
    'MIGRATION_POSTGRES_URL'             { "MIGRATION_POSTGRES_URL=postgresql://postgres:$($families.pg)@postgres:5432/ulr?sslmode=verify-full&sslrootcert=deploy/.local/postgres-certs/ca.crt" }
    'LANGGRAPH_CHECKPOINTER_POSTGRES_URL'{ "LANGGRAPH_CHECKPOINTER_POSTGRES_URL=postgresql://postgres:$($families.pg)@postgres:5432/ulr?sslmode=verify-full&sslrootcert=deploy/.local/postgres-certs/ca.crt" }
    'REDIS_PASSWORD'                     { "REDIS_PASSWORD=$($families.redis)" }
    'REDIS_URL'                          { "REDIS_URL=rediss://:$($families.redis)@redis:6380/0?ssl_cert_reqs=required&ssl_ca_certs=deploy/.local/redis-certs/ca.crt" }
    'NEO4J_PASSWORD'                     { "NEO4J_PASSWORD=$($families.neo4j)" }
    'OBJECT_STORAGE_SECRET_KEY'          { "OBJECT_STORAGE_SECRET_KEY=$($families.obj)" }
    'GRAFANA_ADMIN_USER'                 { "GRAFANA_ADMIN_USER=factory-admin" }
    'GRAFANA_ADMIN_PASSWORD'             { "GRAFANA_ADMIN_PASSWORD=$($families.grafana)" }
    'MISSION_CONTROL_ADMIN_KEY'          { "MISSION_CONTROL_ADMIN_KEY=$($families.mcAdmin)" }
    'MISSION_CONTROL_SESSION_SECRET'     { "MISSION_CONTROL_SESSION_SECRET=$($families.mcSess)" }
    'VAULT_ADMIN_KEY'                    { "VAULT_ADMIN_KEY=$($families.vault)" }
    'ORCHESTRATOR_ADMIN_API_KEY'         { "ORCHESTRATOR_ADMIN_API_KEY=$($families.orchAdm)" }
    'ORCHESTRATOR_READONLY_API_KEY'      { "ORCHESTRATOR_READONLY_API_KEY=$($families.orchRo)" }
    'INTERNAL_SERVICE_API_KEY'           { "INTERNAL_SERVICE_API_KEY=$($families.internal)" }
    'ORCHESTRATOR_API_KEYS'              { "ORCHESTRATOR_API_KEYS=$($families.internal)=mutate,read" }
    'POD_A_SERVICE_API_KEY'              { "POD_A_SERVICE_API_KEY=$($families.podA)" }
    'POD_B_SERVICE_API_KEY'              { "POD_B_SERVICE_API_KEY=$($families.podB)" }
    'POD_C_SERVICE_API_KEY'              { "POD_C_SERVICE_API_KEY=$($families.podC)" }
    'POD_D_SERVICE_API_KEY'              { "POD_D_SERVICE_API_KEY=$($families.podD)" }
    'AUDIT_SERVICE_API_KEY'              { "AUDIT_SERVICE_API_KEY=$($families.audit)" }
    'MCP_API_KEY'                        { "MCP_API_KEY=$($families.mcp)" }
    'APPROVAL_HMAC_SECRET'               { "APPROVAL_HMAC_SECRET=$($families.hmac)" }
    'RATE_LIMIT_HMAC_KEY'                { "RATE_LIMIT_HMAC_KEY=$($families.rateHmac)" }
    default                              { $line }
  }
}

[System.IO.File]::WriteAllText($envPath, ($lines -join "`n") + "`n", (New-Object System.Text.UTF8Encoding $false))
```

**macOS / Linux (Bash):**
Use Python cleanly via `.venv/bin/python`:
```bash
umask 077
.venv/bin/python - <<'PY'
import secrets
from pathlib import Path

fam = {k: secrets.token_hex(32) for k in [
    "pg", "redis", "neo4j", "obj", "grafana", "internal", "mcAdmin",
    "mcSess", "vault", "orchAdm", "orchRo", "podA", "podB", "podC",
    "podD", "audit", "mcp", "hmac", "rateHmac"
]}
overrides = {
    "POSTGRES_PASSWORD": fam["pg"],
    "POSTGRES_URL": f"postgresql://postgres:{fam['pg']}@postgres:5432/ulr?sslmode=verify-full&sslrootcert=deploy/.local/postgres-certs/ca.crt",
    "MIGRATION_POSTGRES_URL": f"postgresql://postgres:{fam['pg']}@postgres:5432/ulr?sslmode=verify-full&sslrootcert=deploy/.local/postgres-certs/ca.crt",
    "LANGGRAPH_CHECKPOINTER_POSTGRES_URL": f"postgresql://postgres:{fam['pg']}@postgres:5432/ulr?sslmode=verify-full&sslrootcert=deploy/.local/postgres-certs/ca.crt",
    "REDIS_PASSWORD": fam["redis"],
    "REDIS_URL": f"rediss://:{fam['redis']}@redis:6380/0?ssl_cert_reqs=required&ssl_ca_certs=deploy/.local/redis-certs/ca.crt",
    "NEO4J_PASSWORD": fam["neo4j"],
    "OBJECT_STORAGE_SECRET_KEY": fam["obj"],
    "GRAFANA_ADMIN_USER": "factory-admin",
    "GRAFANA_ADMIN_PASSWORD": fam["grafana"],
    "MISSION_CONTROL_ADMIN_KEY": fam["mcAdmin"],
    "MISSION_CONTROL_SESSION_SECRET": fam["mcSess"],
    "VAULT_ADMIN_KEY": fam["vault"],
    "ORCHESTRATOR_ADMIN_API_KEY": fam["orchAdm"],
    "ORCHESTRATOR_READONLY_API_KEY": fam["orchRo"],
    "INTERNAL_SERVICE_API_KEY": fam["internal"],
    "ORCHESTRATOR_API_KEYS": f"{fam['internal']}=mutate,read",
    "POD_A_SERVICE_API_KEY": fam["podA"],
    "POD_B_SERVICE_API_KEY": fam["podB"],
    "POD_C_SERVICE_API_KEY": fam["podC"],
    "POD_D_SERVICE_API_KEY": fam["podD"],
    "AUDIT_SERVICE_API_KEY": fam["audit"],
    "MCP_API_KEY": fam["mcp"],
    "APPROVAL_HMAC_SECRET": fam["hmac"],
    "RATE_LIMIT_HMAC_KEY": fam["rateHmac"],
}
env_path = Path(".env")
out = []
for raw in Path(".env.example").read_text(encoding="utf-8").splitlines():
    if "=" in raw and not raw.lstrip().startswith("#"):
        k, _ = raw.split("=", 1)
        if k.strip() in overrides:
            out.append(f"{k.strip()}={overrides[k.strip()]}")
            continue
    out.append(raw)
with env_path.open("x", encoding="utf-8") as output:
    output.write("\n".join(out) + "\n")
PY
```

---

## 3. Configure Your LLM Provider & Gemini 4 Role-Tiered Fleet

Edit `.env` to add your API key(s) for your chosen provider (or configure them later in Mission Control **Settings → API Key Vault Slots**, where persistence depends on the configured backend):

### Option A — Default: Google Gemini 4 Role-Tiered Routing (`gemini-4-tiered`)

```env
LLM_PROVIDER=gemini
GEMINI_API_KEY=AIza...your-google-ai-studio-key...
GEMINI_MODEL=gemini-4-tiered
GEMINI_THINKING_LEVEL=high
LLM_CODEGEN_MAX_OUTPUT_TOKENS=65536
LLM_CODEGEN_THINKING_LEVEL=medium
KNOWLEDGE_EMBEDDING_PROVIDER=gemini
```

With the Gemini tiered preset and no effective override, the integration map assigns the 70 registered roles as follows. An assignment is not a running worker.
- **`gemini-4-carbon`** (`13` T1 flagship agents): `AGENT-02-CEO`, `05-SECURITY`, `08-COMPLIANCE`, `41-RQCA`, `42-DESIGNER`, `44-ARCHITECT`, `46-MIGRATION`, `50-REVIEWER`, `56-PRIVACY`, `60-VALIDATOR`, `61-PODE-MGR`, `62-PODE-AUDIT`, `68-ASSEMBLY` (32,768 output cap, deepest reasoning)
- **`gemini-4-neon`** (`38` T2 advanced agents): `PM`, `TESTER`, `DEPABS`, `AUDIO`, 4 Pod Managers, 19 Language Specialists, `DATABASE`, `DATA-MIGRATION`, `PERFORMANCE`, `NETWORK`, `SRE`, `GAME`, `COBOL`, `FORTRAN`, `RPG`, `ADA`, `MAINFRAME` (65,536 output cap)
- **`gemini-4-helium`** (`7` T3 production agents): `PLATFORM`, `ACCESSIBILITY`, `LOCALIZATION`, `MOBILE`, `INTEGRATION`, `VB`, `PASCAL` (65,536 output cap, efficient medium reasoning)
- **`gemini-4-hydrogen`** (`12` T4 economy agents): 4 Pod QC/Auditors *(auto-escalate to Carbon on `FAIL`/`WARN`)*, `BROKER`, `ACCOUNTANT`, `IS`, `VC`, `HW`, `DEPLOY`, `TESTDATA`, `DOCUMENTATION` (65,536 output cap, fast/low cost)

### Option B — OpenAI or Anthropic

```env
LLM_PROVIDER=openai
OPENAI_API_KEY=sk-...
OPENAI_MODEL=gpt-6.1-terrea
OPENAI_REASONING_EFFORT=high
```
Or for Anthropic Claude:
```env
LLM_PROVIDER=anthropic
ANTHROPIC_API_KEY=sk-ant-...
ANTHROPIC_MODEL=claude-opus-5-5
```

### Option C — Local inference for a source deployment

```env
LLM_PROVIDER=ollama
OLLAMA_BASE_URL=http://host.docker.internal:11434
KNOWLEDGE_EMBEDDING_PROVIDER=none
```

> The provider reads `OLLAMA_BASE_URL` inside the calling service. The base Compose file does not forward this name explicitly. Verify the effective endpoint before relying on this example. On Docker Desktop, the host may be reachable as `host.docker.internal`. Validate embeddings, research, downloads and updates separately using the [network inventory](../engineering-drafts/DATA_FLOWS.md#network-destinations-to-inventory).

---

## 4. Validate `.env` Before Building Containers

Review the generated assignments for unresolved placeholders and matching credentials. Run the built-in formatting and configuration checks. A successful check alone cannot prove that the database or a provider accepts the supplied credentials.

**Windows:**
```powershell
.\.venv\Scripts\python scripts/check_env.py
```

**macOS / Linux:**
```bash
.venv/bin/python scripts/check_env.py
```

If `scripts/check_env.py` exits non-zero, fix the reported line in `.env` before continuing. You can also pass `--check-deps` to check host Python dependency versions (`./.venv/Scripts/python scripts/check_env.py --check-deps`).

---

## Checklist Before Proceeding

- [ ] `.env` created from `.env.example` with unique random 64-hex secrets (zero `CHANGE_ME_*` left)
- [ ] Postgres, Redis, and Internal Service (`INTERNAL_SERVICE_API_KEY` ↔ `ORCHESTRATOR_API_KEYS`) secret families match
- [ ] Desired `LLM_PROVIDER` and API key (or Ollama local route) configured
- [ ] `scripts/check_env.py` exits `0`

**Next step:** [Step 03 — TLS Certificates & Offline Sandbox Test-Runner Images](03-tls-certificates-and-sandbox-images.md)

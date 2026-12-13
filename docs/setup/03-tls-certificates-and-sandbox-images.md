# Step 03 — Mutual-TLS Certificates and Offline Sandbox Images

Document version: 2026.12.12  
Last updated: 2026-12-12  
Status: Canonical  
Audience: Operators, DevOps engineers, and security engineers

Before starting the Docker stack, complete two one-time host preparation steps:
1. Generate local **X.509 v3 mutual-TLS (mTLS) certificates** for PostgreSQL and Redis.
2. Build the **10 digest-pinned offline sandbox test-runner images** (`deploy/sandbox-images/`) used by `AGENT-41-RQCA`, `browser-smoke`, and Contract-Oracle equivalence checks.

---

## 1. Generate Local TLS Certificates

Services require encrypted TLS links to PostgreSQL (`sslmode=verify-full`) and Redis (`rediss://...ssl_cert_reqs=required`). Both scripts invoke an ephemeral `alpine:3.21` OpenSSL container so OpenSSL does not need to be installed on your Windows host.

**Windows (PowerShell):**
```powershell
powershell -ExecutionPolicy Bypass -File scripts/generate_dev_tls_certs.ps1
```

**macOS / Linux (Bash):**
```bash
sh scripts/generate_dev_tls_certs.sh
# or via Make:
make tls-certs
```

Verify the generated certificate bundles exist under `deploy/.local/`:
- `deploy/.local/postgres-certs/` (`ca.crt`, `server.crt`, `server.key`, `client.crt`, `client.key`)
- `deploy/.local/redis-certs/` (`ca.crt`, `redis.crt`, `redis.key`, `client.crt`, `client.key`)

> **Never commit `deploy/.local/`**: it is excluded in `.gitignore`. If you regenerate certificates later with `--force` (`-Force` on Windows), restart `postgres`, `pgbouncer`, and `redis` so all containers reload matching keys.

---

## 2. Build the 10 Digest-Pinned Offline Sandbox Images

Generated code from any mission is executed **inside ephemeral `--network=none --read-only` containers** orchestrated solely through `sandbox-runner` (`orchestrator/sandbox_exec.py`). None of those containers download packages during tests; all runtimes and test frameworks (`pytest`, `vitest`, `jsdom`, `vite`, `typescript`, `junit5`, `.NET 10`, `Zig 0.13.0`, `Mathics3`, etc.) are vendored directly inside `deploy/sandbox-images/`.

Build all 10 sandbox images (`--profile sandbox-images`):

```powershell
docker compose -f deploy/docker-compose.yaml --profile sandbox-images build `
  sandbox-test-python sandbox-test-java sandbox-test-kotlin sandbox-test-scala `
  sandbox-test-php sandbox-test-r sandbox-test-node sandbox-csharp `
  sandbox-zig sandbox-mathematica
```

Or on Linux/macOS / with GNU Make:
```bash
make sandbox-images
```

Verify that the expected `thefactory/sandbox-*:1` images built cleanly:

```powershell
docker images "thefactory/sandbox-*" --format "table {{.Repository}}\t{{.Tag}}\t{{.Size}}"
```

You should see 10 images:
- `thefactory/sandbox-test-python:1`
- `thefactory/sandbox-test-node:1` *(includes Node 22 + Vitest + jsdom + TypeScript + Vite + deterministic `browser-smoke`)*
- `thefactory/sandbox-test-java:1`
- `thefactory/sandbox-test-kotlin:1`
- `thefactory/sandbox-test-scala:1`
- `thefactory/sandbox-test-php:1`
- `thefactory/sandbox-test-r:1`
- `thefactory/sandbox-csharp:1`
- `thefactory/sandbox-zig:1`
- `thefactory/sandbox-mathematica:1`

> **Governance Gate:** Run the supply-chain pinning verifier if you modify any Dockerfile under `deploy/sandbox-images/`:
> ```powershell
> .\.venv\Scripts\python scripts/verify_sandbox_images.py
> ```
> Every base image must be pinned by `sha256` digest and every downloaded binary verified by checksum.

---

## Checklist Before Proceeding

- [ ] `deploy/.local/postgres-certs/` and `deploy/.local/redis-certs/` generated
- [ ] All 10 `thefactory/sandbox-*:1` images built locally
- [ ] `scripts/verify_sandbox_images.py` exits `0`

**Next step:** [Step 04 — Launching the Stack, Health Checks & Topology Management](04-launch-and-verify-stack.md)

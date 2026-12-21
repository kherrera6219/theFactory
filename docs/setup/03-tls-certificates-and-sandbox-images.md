# Step 03 — Server TLS Certificates and Offline Sandbox Images

Document version: 2026.12.21
Last updated: 2026-12-21
Status: Canonical  
Audience: Operators, DevOps engineers, and security engineers

[Document ID TF-02-005](../MASTER_INDEX.md#section-02)

Before starting the Docker stack, complete two one-time host preparation steps:
1. Generate local **server certificates and CA trust files** for PostgreSQL and Redis.
2. Build the **12 sandbox images** specified by the [Makefile](../../Makefile), including Go and the browser runner.

---

## 1. Generate Local TLS Certificates

The [base Compose configuration](../../deploy/docker-compose.yaml) uses server-authenticated TLS for Redis and for PgBouncer’s connection to PostgreSQL. Direct migrations also use `verify-full`. The orchestrator connects to PgBouncer on the internal network with `sslmode=disable`. The scripts do not issue client certificates or establish mutual TLS.

For a source checkout, the [PowerShell wrapper](../../scripts/generate_dev_tls_certs.ps1) runs Alpine in Docker and installs OpenSSL there. The [shell script](../../scripts/generate_dev_tls_certs.sh) calls OpenSSL directly on the host. The desktop app generates its own bundles under the [Windows user profile](06-windows-desktop-build-and-install.md).

**Windows (PowerShell):**
```powershell
powershell -File scripts/generate_dev_tls_certs.ps1
```

**macOS / Linux (Bash):**
```bash
sh scripts/generate_dev_tls_certs.sh
```

Verify the generated certificate bundles exist under `deploy/.local/`:
- `deploy/.local/postgres-certs/` (`ca.crt`, `server.crt`, `server.key`)
- `deploy/.local/redis-certs/` (`ca.crt`, `redis.crt`, `redis.key`)

> Keep `deploy/.local/` private and out of Git. If one bundle is incomplete, the shell script can regenerate both. Preserve existing bundles first. Coordinate rotations with all clients, reload the affected services and verify readiness. The Makefile target `make tls-certs` invokes Windows PowerShell.

---

## 2. Build the 12 sandbox images

Runtime checks use temporary containers. Prepare images and dependencies before running generated code. See [the execution boundary](../engineering-drafts/SECURITY_ARCHITECTURE.md#generated-code-execution) for how the runner contacts Docker.

From the repository root, build the same image set as `make sandbox-images`. Use PowerShell line continuation exactly as shown.

```powershell
docker compose --env-file .env -f deploy/docker-compose.yaml --profile sandbox-images build `
  sandbox-test-python sandbox-test-java sandbox-test-kotlin sandbox-test-scala `
  sandbox-test-php sandbox-test-r sandbox-test-node sandbox-csharp `
  sandbox-zig sandbox-mathematica sandbox-test-go sandbox-browser
```

Or on Linux/macOS / with GNU Make:
```bash
make sandbox-images
```

Verify that the expected `thefactory/sandbox-*:1` images built cleanly:

```powershell
docker images "thefactory/sandbox-*" --format "table {{.Repository}}\t{{.Tag}}\t{{.Size}}"
```

Confirm the following 12 tags. Additional cached images may also appear.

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
- `thefactory/sandbox-test-go:1`
- `thefactory/sandbox-browser:1`

> **Governance Gate:** Run the supply-chain pinning verifier if you modify any Dockerfile under `deploy/sandbox-images/`:
> ```powershell
> .\.venv\Scripts\python scripts/verify_sandbox_images.py
> ```
> Every base image must be pinned by `sha256` digest and every downloaded binary verified by checksum.

---

## Checklist Before Proceeding

- [ ] `deploy/.local/postgres-certs/` and `deploy/.local/redis-certs/` generated
- [ ] All 12 `thefactory/sandbox-*:1` images built locally
- [ ] `scripts/verify_sandbox_images.py` exits `0`

**Next step:** [Step 04 — Launching the Stack, Health Checks & Topology Management](04-launch-and-verify-stack.md)

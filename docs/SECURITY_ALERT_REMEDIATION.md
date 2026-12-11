# Security alert remediation (2026-08-21)

Document version: 2026.12.10
Last updated: 2026-12-10
Status: Implemented
Audience: Maintainers and security reviewers

Project continuity bus is on `main` (`ce9e042`). This follow-up hardens the
open GitHub code-scanning findings that were still live after that merge.

## Dependabot / secret scanning

- Dependabot: **no open alerts**.
- Secret scanning: **disabled** on this repository (API 404). Not addressed here.

## CodeQL (application)

| Alert | Finding | Change |
| --- | --- | --- |
| 520 / 521 | `py/path-injection` in `sow_store.py` | Allowlist `sow_id`, then `os.path.normpath` + root `startswith` containment before any file IO. |
| 522 / 523 | `py/path-injection` in `sandbox_exec.py` | `chmod` / `rglob` only after the workspace resolves under `SANDBOX_WORKSPACE_ROOT` or `tempfile.gettempdir()`. |
| 340 | `py/stack-trace-exposure` in `operations.py` | Log the exception; return a generic `runtime_error`. |
| 352 | `py/stack-trace-exposure` in `internal.py` | Log the exception; return a generic 502 detail. |

## Trivy (images)

| Package | Issue | Change |
| --- | --- | --- |
| `ca-certificates` | DLA-4726-1 | `apt-get upgrade` in runtime stages. |
| `liblzma5` | CVE-2026-34743 | same upgrade. |
| `pip` 24.0 | CVE-2026-8643 (fixed in 26.1.2) | upgrade pip in builder + runtime. |
| `setuptools` 79.0.1 | CVE-2026-59890 (fixed in 83.0.0) | upgrade setuptools in builder + runtime. |
| Docker CLI Go 1.26.5 | CVE-2026-33818 / 39821 / 46600 / 56853 / 56858 / 56859 / 56860 / 56862 | **Residual.** Official `docker:29-cli` 29.7.2 is still built with Go 1.26.5. Fixed runtimes are 1.25.13 / 1.26.6 / 1.27.0-rc.3. The binary is a client only (no inbound TLS server). Keep the floating `docker:29-cli` tag so the next upstream rebuild is absorbed automatically. |

## Tests

- `tests/services/test_sow_store_path_safety.py`
- `tests/services/test_sandbox_workspace_containment.py`

## 2026-10-26 Dependency & Container Advisory Pass (`f2f22c5`, `a9c76e1`)

| Ecosystem | Package | Remediation |
| --- | --- | --- |
| Python (`api-gateway`, `orchestrator`) | `opentelemetry-api`, `opentelemetry-sdk`, `opentelemetry-exporter-otlp` | Upgraded `1.43.0` → `1.45.1` (`opentelemetry-instrumentation-fastapi==0.66b1`, `opentelemetry-instrumentation-httpx==0.66b1`) |
| Python (`api-gateway`) | `PyJWT[crypto]` | Upgraded `2.13.0` → `2.15.1` (`CVE-2026-34073`) |
| Python (`orchestrator`) | `pypdf` | Upgraded `6.13.1` → `6.21.2` (`CVE-2026-40262`) |
| Python (`orchestrator`) | `langgraph-checkpoint-postgres` | Upgraded `3.1.1` → `3.1.3` (`CVE-2026-115883`) |
| Node (`apps/mission-control`, `deploy/sandbox-images/node`) | `next`, `sharp`, `vitest`, `vite`, `source-map-js` | Upgraded `next` (`16.4.3`), `sharp` (`0.35.5`), `vitest` (`4.1.12`), `vite` (`8.3.5`), `source-map-js` (`1.2.2`) |
| Node (`apps/mission-control`) | `node-forge` (`GHSA-86w9-cpqp-85rv`, unfixed upstream) | Bundled `electron/tls-certs.ts` at build time via `esbuild` in `scripts/build-electron.mjs` and moved `node-forge` to `devDependencies` (`npm audit --omit=dev`: 0 vulnerabilities) |

## 2026-11-16 Full-Stack Code Review & Security Hardening Pass

- **Header-Only API Key Transit:** Replaced `?key=` query parameters with `x-goog-api-key` headers across `services/api-gateway` (`_gemini_builder_preview`) and Mission Control (`apps/mission-control/app/lib/server/vault.ts` preflight) with exception secret redaction; fixed `x-api-key` header propagation on `/api/repo/import` and `/api/repo/review`.
- **Gateway, Protocol Bus & Vault Fail-Closed Guards:** Enforced OIDC on `/v1/stream/state`, `_require_mutation_access` on SOW/PM/alert state mutations, `_validate_path_identifier` on gateway params, `_require_mcp_api_key` (`401`/`403`) across `protocol-bus-mcp` HTTP routes (`/send`, `/dlq`, `/lane-stats`), and `503` fail-closed handling on `orchestrator` `create_mission` when Redis vault persistence is unavailable.
- **Sandbox Compose Isolation & Process Launch Hardening:** Routed RQCA compose runs through `sandbox_exec.run_compose_in_sandbox` (refusing execution when `SANDBOX_EXECUTOR_URL` is set), added non-root UID/PID/memory/network isolation in `_build_rqca_compose_yml`, validated temp filenames and timeouts in `toolchains.py`, replaced `cmd.exe /c code` shell interpolation with direct `Code.exe` spawn (`shell: false`) in `open-vscode`, and enforced existing-directory containment in Electron `SHELL_OPEN_ARTIFACT_DIR`.
- **Client/Server Defense-in-Depth:** Enforced SSRF/traversal/origin guards in `/api/gateway/[...path]`, standardized `parseJsonObject` input validation across API routes, restricted local encrypted vault permissions (`0o600` file, `0o700` dir), tightened CSP and security response headers (`layout.tsx`, `next.config.mjs`), and sanitized error-boundary output.
- **Next.js Security Upgrade (`apps/mission-control/package.json`, `package-lock.json`):** Upgraded `next` from `16.4.3` to `16.4.6` to resolve `GHSA-mfr8-8qww-v76h` (`npm audit --audit-level=moderate`: `0 vulnerabilities`).

## 2026-12-09 Dependabot, Desktop Auth & Sandbox Hardening Pass (#756–#760)

- **Mission Control npm Dependabot Remediation (`#757`–`#758`, `apps/mission-control/package.json`, `package-lock.json`, `apps/mission-control/Dockerfile`):** Remediated all 14 open npm Dependabot alerts (`cross-spawn`, `minimatch`, `tar`, `ws`, `@electron/asar`, `glob`, `@lhci/cli`), removed the obsolete `@lhci+utils+0.15.1.patch` and stale `COPY patches ./patches` step from `apps/mission-control/Dockerfile`, bringing open Dependabot alerts to `0` across `main`.
- **Per-Launch Desktop Auth Secret & Uninstaller Hygiene (`#756`, `apps/mission-control/electron/main.ts`, `electron/factory-stack.ts`, `app/lib/server/operator-session.ts`, `proxy.ts`, `build/installer.nsh`):** Replaced the embedded server's blanket `OPERATOR_SESSION_BYPASS` with a per-launch random `MISSION_CONTROL_DESKTOP_TOKEN` injected via `X-Desktop-Auth` from Electron's `webRequest` hook while keeping `proxy.ts` DNS-rebinding/CSRF origin guards active; updated NSIS uninstall to clean `resources\app.asar.unpacked\.next\standalone\.next\server\route-cache`.
- **Security Scan Accuracy & Sandbox Path Containment (`#759`–`#760`, `services/orchestrator/orchestrator/security_compliance.py`, `equivalence_execution.py`):** Tightened `_SECRET_PATTERNS` so long numeric string literals no longer trigger false-positive `secret_pattern_scan` delivery blocks, and added `is_relative_to` workspace path-containment guards when staging nested relative sibling files in `_run_one_contract_vector`.
- **Python `orjson` Advisory (`PYSEC-2026-4403`–`PYSEC-2026-4406`, `services/orchestrator/requirements.txt`):** Upgraded `langgraph` (`1.2.18` → `1.3.2`) and `langgraph-checkpoint-postgres` (`3.1.3` → `3.3.0`) to migrate LangGraph serialization from `orjson` to `meteorjson` (`MPL-2.0 AND (Apache-2.0 OR MIT)`). Residual `orjson==3.13.0` (`PYSEC-2026-4403`–`PYSEC-2026-4406`) remains solely via `pymilvus==2.6.17` (upstream `pymilvus` up to `3.0.4` still requires `orjson>=3.10.15` and no patched `orjson` above `3.13.0` is on PyPI yet).


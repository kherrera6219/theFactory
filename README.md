<div align="center">

# 🏭 theFactory

**An AI software factory — not a code-completion tool.**

*theFactory is an enterprise-grade, event-driven, local-first AI software manufacturing system. It builds, modernizes, debugs, secures, ports, and validates complex multi-file software applications through task-activated specialist agents, multi-provider model routing, dependency absorption, isolated workspaces, ephemeral runtime test environments, AI runtime QC, and audit-ready cryptographic evidence.*

[![CI](https://github.com/kherrera6219/theFactory/actions/workflows/ci.yml/badge.svg)](https://github.com/kherrera6219/theFactory/actions/workflows/ci.yml)
[![Security](https://github.com/kherrera6219/theFactory/actions/workflows/security.yml/badge.svg)](https://github.com/kherrera6219/theFactory/actions/workflows/security.yml)
[![Coverage Gate](https://img.shields.io/badge/coverage%20gate-80%25%2B-blue)](docs/TESTING_QUALITY_GATES.md)
[![Audit](https://img.shields.io/badge/repo%20audit-hygiene%20script-blue)](scripts/production_review_audit.py)
[![Python](https://img.shields.io/badge/python-3.11%2B-blue)](pyproject.toml)
[![Next.js](https://img.shields.io/badge/Next.js-16-black)](apps/mission-control/package.json)
[![License](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

<br/>

<img src="docs/screenshots/16-mission-detail.png" alt="Mission Control detail view showing a delivered Scala mission at 100% with its Live Progress card and full phase stepper" width="900">

<sub><a href="#mission-control-views--operator-console">Explore all 16 Mission Control views →</a></sub>

</div>

---

> **Key Architecture & Operational Highlights:**
> - **Supervised Beta Console, Requirement Receipts & Preflight Readiness (2026-12-16)**: Upgraded Mission Control with SOW Requirement Receipts (`RequirementReceiptsPane`, `requirement-receipts.ts`) and revision-digest-bound `Accept Code` on `/missions/output`, pre-generation Repo Preflight Readiness checks (`repo-readiness.ts`) on `/repo`, and Decision-First Launch Pad quick actions, typed blocker recovery buttons (`recovery-options.ts`), and a 20-language Maturity Scorecard (`launch-pad.tsx`), backed by complete December audit closure (`A01`–`A16`: path-safe `pii_guard.py`, `.blocked/` delivery quarantine, `/tmp/work` compiled sandbox staging, atomic pre-call spend reservations, shared QC/spend gates, and `ASYNC240` async cleanup) and **`0` open CodeQL & Dependabot security alerts**.
> - **Autonomous QC Blocker Research, Multi-Turn Repair & PM Chat Escalation (2026-12-12)**: Cross-slice `.ts`/`.tsx`/`.js` export/method symbol indexing (`cross_file_check.py`), vendored sandbox `tsc --noEmit` verification (`rqca_agent.py`), `AGENT-41-RQCA` root-cause diagnosis (`research_qc_blocker`), `fault in {"test", "both"}` test correction, post-repair artifact re-export, and automatic PM Chat escalation with SOW-style selectable option cards (`/chat?resolveBlockedMissionId=<id>`, `POST /v1/missions/{id}/resolve-qc-block`) — validated live on 12-file **Lunar Tactics** (`mission-8b072857`, autonomously repaired in 3 turns to `COMPLETE`, `tsc --noEmit` / `vitest` `6/6` / `vite build` exit `0`, live Chromium playtest `0` console/page errors) and preservation-blocked `mission-46132fb2`.
> - **20 Language Toolchains & 20/20 Validated Specialists**: Automated syntax parsing, comment-stripped structural & AST extraction (`ast`, `esprima`, `javalang`, `go`, `haskell`, `ocaml`, `julia`, `treesitter_extractor`), and isolated test execution across all 20 supported languages ([`docs/LANGUAGE_MATURITY.md`](docs/LANGUAGE_MATURITY.md)). Live specialist validation across both Tier 1 (2026-12-09) and Tier 2/3 (2026-12-10) achieved **20/20 `COMPLETE`** and **20/20 contract-oracle behavioural equivalence `passed`** — `11/11` Tier 1 ([`docs/evidence/tier1_specialist_rerun6_20261209.json`](docs/evidence/tier1_specialist_rerun6_20261209.json)) plus `9/9` Tier 2/3 (`r`, `julia`, `matlab`, `cpp`, `zig`, `mathematica`, `ocaml`, `c`, `haskell`; [`docs/evidence/tier23_specialist_validation_20261210.json`](docs/evidence/tier23_specialist_validation_20261210.json) through [`rerun3` (`tier23_specialist_rerun3_20261210.json`)](docs/evidence/tier23_specialist_rerun3_20261210.json)).
> - **Live Human-User Desktop, Full-App QC & Brownfield Sweep (2026-12-11..12)**: End-to-end human-operator testing through Mission Control verified multi-slice HTML5 **Dungeon Chomp** (`mission-7f75d04d`, `COMPLETE` via `browser-smoke PASS` after 1-attempt surgical repair, 5 files + `.patch` on disk) alongside live `/repo` ZIP brownfield flows (`c_buffer_lib` `DEBUG_REPAIR` `COMPLETE` with `PRESERVED`, `flask_legacy_py` `FEATURE_ADD` preservation-gate block + rollback, and `port_cli_py_to_go` Python → Go `PORT` `COMPLETE` with `10/10` behavioural equivalence), plus a full 22-route QC & live mutation/multimodal/benchmark sweep shipping whitelisted `PATCH /v1/missions/{id}` inline rename, `.patch` & signed CycloneDX SBOM export buttons, `ORCHESTRATOR_ADMIN_API_KEY` + writable-root diagnostics export (`HTTP 200`), multimodal `data:*;base64,...` image/PDF preservation (`pii_guard.py`), `_SECRET_LIKE_PATTERN` boundary hardening, `BUG_FIX`/`FEATURE_ADD`/`MODERNIZATION` aliases + strict `DRY_RUN` scoring in `run_brownfield_benchmark.py` (with first live `maven_legacy_java8` `REFACTOR` `COMPLETE` & `honest_pass: true`), and `Edit Feature Contract` modal layout fixes.
> - **41 Specialist Agents & Role-Scoped Harness**: Multi-agent architecture spanning conversational PM Studio (`AGENT-01-PM`), fast-path SOW routing, paradigm pods, language specialists, and bounded multi-turn `AgentHarness` tool execution.
> - **Brownfield Workspaces, Sliced Execution & Preservation Gates**: Git-backed mission workspaces (`baseline` -> `thefactory/mission-<id>`), AST symbol/call indexing, baseline characterisation tests, enforced `PRESERVED`/`REGRESSED` gates, PORT dual-run equivalence, topological slice commits with `MIGRATION_NOTES.md`, and opt-in vaulted GitHub PR delivery.
> - **Hardened Container Sandbox & Offline Dependency Provisioner**: Untrusted code executes in unprivileged, `--network=none`, `--read-only` Docker containers (with hardened RQCA compose isolation via `run_compose_in_sandbox`, `pids_limit: 64`, and non-root UID `65534:65534`), deterministic jsdom `browser-smoke` + `cross_file_check.py` browser app gates, test-vs-code failure triage, `/deps:ro` offline dependency caches, surgical file-level self-repair (`rqca_repair.py`), and polyglot behavioral equivalence.
> - **Native Desktop & Web UI**: Mission Control desktop/web console with Split-Screen PM Studio, Multi-File IDE Workspace & LCS Diff Viewer, Slice Timeline, live intra-phase mission progress indicators, viewport-pinned `ShellFooter`, 4x spend cap with operator continuation, and 1-click `.zip`, `.patch`, and `ECDSA-P256-SHA256`-signed CycloneDX `1.5` SBOM exports, protected by strict JSON/path validation, per-launch desktop authentication (`X-Desktop-Auth`), hardened Chromium CSP (`'unsafe-eval'` dev-only, `frame-ancestors 'none'`), and Electron artifact-dir containment.
> - **Out-of-Band Credential Vault & Gemini 4 Role-Tiered Model Fleet**: Ephemeral Redis vault (`mission-vault:<id>`, failing closed if unavailable) keeps provider API keys and GitHub tokens out of Postgres and intake streams, with header-based API key preflight (`x-goog-api-key`, `x-api-key`), `0o600` local vault storage permissions, and role-tiered **Gemini 4** routing (`gemini-4-tiered`: `4 Carbon` · `26 Neon` · `11 Hydrogen` with per-model output caps and blended SOW cost estimation, replacing deprecated `gemini-4-argon`), alongside `gpt-6.1-terrea`, `claude-opus-5-5`, local Ollama models, and multi-tenant OIDC & mTLS.
> - **Dynamic Deployment Topologies**: One-command scaling between lightweight condensed mode and a 41-container dedicated fleet.

---

## Table of Contents

1. [What Makes theFactory Different](#what-makes-thefactory-different)
2. [High-Level Architecture](#high-level-architecture)
3. [The Six Redis Protocol Lanes](#the-six-redis-protocol-lanes)
4. [The 7-Phase Smelt Cycle](#the-7-phase-smelt-cycle)
5. [The 41-Agent Registry & Paradigm Pods](#the-41-agent-registry--paradigm-pods)
6. [20 Supported Languages & Offline Test Runners](#20-supported-languages--offline-test-runners)
7. [Hardened Sandbox & Security Model](#hardened-sandbox--security-model)
8. [Zero-Trust Multi-Tenant OIDC & mTLS](#zero-trust-multi-tenant-oidc--mtls)
9. [Windows Desktop Application](#windows-desktop-application)
10. [Dynamic Topology Orchestration](#dynamic-topology-orchestration)
11. [LLM Provider Support & Egress Controls](#llm-provider-support--egress-controls)
12. [3-Step Quick Start](#3-step-quick-start)
13. [Makefile & Operational CLI Reference](#makefile--operational-cli-reference)
14. [Mission Control Views & Operator Console](#mission-control-views--operator-console)
15. [How theFactory Works: In-Depth Walkthrough](#how-thefactory-works-in-depth-walkthrough)
16. [Documentation Index & License](#documentation-index--license)

---

## What Makes theFactory Different

theFactory is not an inline autocomplete widget, chat tab, or "vibe coding" assistant. It is a **governed software refinery**. It takes natural language business requirements, establishes a binding Statement of Work (SOW) contract, maps architectural requirements to specialized paradigm pods, generates modular source code across 20 languages, and subjects every line to offline sandbox execution and implementation-blind behavioral equivalence testing before delivery.

| Dimension | Ordinary AI Code Assistants / Vibe Coding | theFactory Enterprise AI Software Refinery |
|---|---|---|
| **Execution Flow** | Single prompt-to-code loop without state guarantees | Formal 11-phase state machine (Mission Flow v2) with idempotent recovery |
| **Contract Governance** | Vague chat prompts with no boundary agreements | Split-screen PM Studio with structured clarification option pills, full SOW editor, and loss-free SOW-to-codegen pipeline |
| **Agent Architecture** | 1 general-purpose model attempting everything | 41 certified specialists organized into 4 paradigm pods and support rings with fast-path SOW routing |
| **Sandbox Isolation** | Code executes directly on user host or privileged VM | Non-root sandbox (`--user=65534`, `--pids-limit=256`, `--network=none`) |
| **Quality Verification** | Assumes code is functional if LLM generates it | Multi-turn surgical file-level self-repair, contract-driven boundary/adversarial testdata, and polyglot behavioral equivalence |
| **Inter-Service Bus** | Unstructured REST calls or tight couplings | 6 typed Redis protocol streams with W3C distributed tracing context and out-of-band vault transit |
| **Data Integrity** | Vector-only semantic search prone to hallucinations | Reciprocal Rank Fusion (RRF) combining dense vectors and sparse lexical search |
| **Security & Identity** | Static API keys or developer-mode defaults | Strict multi-tenant OIDC claim validation and inter-service mutual TLS |
| **Audit Readiness** | Missing or ephemeral chat histories | Digitally signed cryptographic audit ledgers, SHA-256 `.zip` bundles, unified `.patch` diffs, and `ECDSA-P256-SHA256`-signed CycloneDX 1.5 SBOMs |
| **Deployment Modes** | Monolithic local dev only | Dynamic switching between lightweight condensed and 41-container dedicated stacks |

---

## High-Level Architecture

theFactory is built as a modular microservice monorepo coordinated by typed Redis Streams, asynchronous background workers, and persistent PostgreSQL and vector storage:

```mermaid
flowchart TD
    subgraph INTAKE["1. Intake & Identity Boundary"]
        User["Operator / Engineer"] --> MC["Mission Control (Next.js 16 / Electron)"]
        MC --> GW["API Gateway (FastAPI :8100)"]
        GW --> PG["PII Guard & OWASP LLM01 Prompt Guard"]
        PG --> OIDC["Zero-Trust OIDC & mTLS Validation"]
    end

    subgraph ORCHESTRATION["2. Orchestration & Event Plane"]
        OIDC --> ORCH["Orchestrator Core (Mission Flow v2 :8101)"]
        ORCH --> PB["Protocol Bus MCP (:8102)\nRedis Streams (α, β, δ, σ, ω, ρ)"]
        ORCH --> KL["Knowledge Lake (PostgreSQL + Qdrant RRF)"]
    end

    subgraph PODS["3. Paradigm Pods & Language Specialists"]
        PB --> PodA["Pod A: Dynamic\n(Python, JS, TS, Ruby, PHP)"]
        PB --> PodB["Pod B: Systems\n(C, C++, Rust, Go, Zig)"]
        PB --> PodC["Pod C: Enterprise\n(Java, C#, Scala, Kotlin)"]
        PB --> PodD["Pod D: Math & Functional\n(R, MATLAB, Julia, Mathematica, Haskell, OCaml)"]
    end

    subgraph SANDBOX["4. Execution & Verification Boundary"]
        PodA & PodB & PodC & PodD --> SR["Sandbox Runner (:8020)"]
        SR --> Proxy["Docker Socket Proxy (tecnativa)"]
        Proxy --> Box["Hardened Sandbox Containers\n(--user=65534, --network=none, --read-only)"]
        Box --> QC["Runtime QC & Contract-Oracle Behavioral Equivalence"]
    end

    subgraph AUDIT["5. Attestation & Delivery"]
        QC --> AW["Audit Worker (:8104)"]
        AW --> Ledger["Cryptographic Audit Ledger & S3/SeaweedFS"]
        AW --> SOW["Delivered Software Bundle & SOW Completion"]
    end
```

---

## The Six Redis Protocol Lanes

All internal inter-service and inter-agent communication flows across **six isolated Redis protocol streams**. Every message envelope conforms to `schemas/event.envelope.schema.json` and carries W3C OpenTelemetry distributed tracing headers (`traceparent`, `tracestate`) for full end-to-end observability:

| Protocol Lane | Greek Key | Channel Pattern | Purpose & Payload |
|---|:---:|---|---|
| **Alpha (α)** | `α` | `protocol.alpha.directive` | **Executive Directives**: Commands, state transitions, mission cancel/pause, and SOW approvals issued by CEO and PM agents. |
| **Beta (β)** | `β` | `protocol.beta.production` | **Production Artifacts**: Code synthesis batches, AST symbol trees, Refined-IR nodes, and build scripts transmitted between specialists and pod managers. |
| **Delta (δ)** | `δ` | `protocol.delta.audit` | **Audit & Verification**: Cryptographic signatures, verification evidence hashes, test results, and compliance gate receipts handled by the Audit Worker. |
| **Sigma (σ)** | `σ` | `protocol.sigma.knowledge` | **Knowledge Plane**: Reciprocal Rank Fusion hybrid search queries, bootstrap language documentation, and embeddings synced between PostgreSQL and Qdrant. |
| **Omega (ω)** | `ω` | `protocol.omega.user` | **Operator Telemetry**: Server-Sent Events (SSE), live agent health telemetry, live terminal logs, and progress indicators streamed to Mission Control. |
| **Rho (ρ)** | `ρ` | `protocol.rho.traffic` | **Traffic Control**: Rate limits, dead-letter queue (DLQ) ingestion, service circuit-breaker triggers, and backpressure signals. |

---

## The 7-Phase Smelt Cycle

Every mission progresses through the factory's deterministic **Smelt Cycle (MVP v1.3 / Mission Flow v2)**:

```
[ INTAKE ] ➔ [ FETCH ] ➔ [ SMELT ] ➔ [ GATING ] ➔ [ FUSION ] ➔ [ SQUEEZE ] ➔ [ DELIVERY ]
```

1. **INTAKE**: Natural language user requirements are parsed by the PM Agent (`AGENT-01-PM`). The input is screened by PII Guard and OWASP LLM01 Prompt Injection detectors. A binding **Statement of Work (SOW)** feature contract with acceptance criteria is established.
2. **FETCH**: The system queries the Knowledge Lake using **Reciprocal Rank Fusion (RRF)** hybrid search, pulling both dense vector semantic embeddings and exact symbol keyword matches (e.g. `MISRA-C:2012`, framework idioms).
3. **SMELT**: The targeted Pod Manager routes tasks to certified language specialists. Code is synthesized according to professional domain groundings (RAII for Pod B, SOLID for Pod C, OWASP for Pod A).
4. **GATING**: Synthesized code undergoes toolchain preflight syntax verification across AST extractors and native compilers. Syntax defects trigger immediate self-healing loops.
5. **FUSION**: Multi-file artifacts, directory structures, and dependencies are unified into isolated project workspaces with immutable change ledgers.
6. **SQUEEZE**: Hardened Docker test execution. The artifact is mounted read-only into an ephemeral sandbox without network access. Offline test runners execute generated unit tests; implementation-blind contract oracles evaluate behavioral equivalence.
7. **DELIVERY**: The Audit Worker signs the delivery manifest with digital HMAC/ed25519 signatures, archives the evidence bundle to SeaweedFS Object Lock storage, and transitions the mission to `COMPLETE`.

---

## The 41-Agent Registry & Paradigm Pods

theFactory organizes its autonomous workforce into an audited **41-agent registry**. Every agent runs real health probes measuring process RSS memory, round-trip probe latency, and contract integrity:

```
├── Executive & Interface
│   ├── AGENT-01-PM           (Product Manager — Intake, SOW Contract, Feature Boundary)
│   └── AGENT-02-CEO          (Chief Executive — Strategic Planning, Global Allocations)
├── Pod Managers & Sub-Managers
│   ├── AGENT-12-PODA-MGR     (Pod A Manager — Dynamic & Scripting Languages)
│   ├── AGENT-18-PODB-MGR     (Pod B Manager — Systems & Compiled Languages)
│   ├── AGENT-24-PODC-MGR     (Pod C Manager — Enterprise & Managed Virtual Machine)
│   └── AGENT-30-PODD-MGR     (Pod D Manager — Mathematical & Functional Languages)
├── Pod Audit & Quality Control
│   ├── AGENT-13-PODA-AUDIT   (Pod A Audit & Static Analysis)
│   ├── AGENT-19-PODB-AUDIT   (Pod B Audit & MISRA/Buffer Safety)
│   ├── AGENT-25-PODC-AUDIT   (Pod C Audit & JVM/CLR Hygiene)
│   └── AGENT-31-PODD-AUDIT   (Pod D Audit & Type-Theoretic Proofs)
├── Support Ring (Cross-Cutting Specialists)
│   ├── AGENT-03-BROKER       (API & Integration Broker)
│   ├── AGENT-04-ACCOUNTANT   (Token Cost & Spend-Cap Estimator)
│   ├── AGENT-05-SECURITY     (OWASP, Secret Scanning & Threat Modeling)
│   ├── AGENT-06-IS           (Information Systems & Knowledge Curator)
│   ├── AGENT-07-VC           (Version Control & Git Lineage Coordinator)
│   ├── AGENT-08-COMPLIANCE   (License Attestation & Regulatory Auditing)
│   ├── AGENT-09-HW           (Hardware Architecture & Target Mapping)
│   ├── AGENT-10-TESTER       (System Integration & Test Suite Author)
│   ├── AGENT-11-DEPLOY       (Deployment & Containerization Engineer)
│   ├── AGENT-39-DEPABS       (Dependency Absorption Specialist)
│   ├── AGENT-40-TESTDATA     (Mock Data & Boundary Vector Generator)
│   └── AGENT-41-RQCA         (Runtime Quality Control & Verdict Authority)
└── Language Specialists (19 Specialists covering 20 Languages)
    ├── Pod A: AGENT-14-PYTHON, AGENT-15-JAVASCRIPT, AGENT-16-RUBY, AGENT-17-PHP
    ├── Pod B: AGENT-20-C, AGENT-21-CPP, AGENT-22-RUST, AGENT-23-ZIG, AGENT-36-GO
    ├── Pod C: AGENT-26-JAVA, AGENT-27-CSHARP, AGENT-28-SCALA, AGENT-29-KOTLIN
    └── Pod D: AGENT-32-MATLAB, AGENT-33-R, AGENT-34-JULIA, AGENT-35-MATHEMATICA, AGENT-37-HASKELL, AGENT-38-OCAML
```

---

## 20 Supported Languages & Offline Test Runners

Every language in theFactory is backed by a certified specialist agent, a toolchain syntax validator, and an offline vendored test runner:

| Paradigm Pod | Language | Specialist Agent | Extraction Engine | Vendored Offline Test Runner | Grounding Standard |
|---|---|---|---|---|---|
| **Pod A (Dynamic)** | **Python** | `PythonAgent` | Python native `ast` | `pytest 9.1.1` (hash-pinned) | PEP 8 / PEP 604, Type Hints |
| **Pod A (Dynamic)** | **JavaScript** | `JavascriptAgent` | `esprima` AST parser | `vitest 4.1.11` (Node 20 slim) | ECMAScript 2024, Node.js LTS |
| **Pod A (Dynamic)** | **TypeScript** | `JavascriptAgent` | `esprima` (type-stripped) | `vitest 4.1.11` + `tsc 5.9.3` | Strict TypeScript, Zero `any` |
| **Pod A (Dynamic)** | **Ruby** | `RubyAgent` | Regex concept detection | `minitest` / `rake test` | Idiomatic Ruby 3.x, RuboCop |
| **Pod A (Dynamic)** | **PHP** | `PhpAgent` | Regex concept detection | `PHPUnit 11.5.39` (phar) | PSR-12, Strict typing |
| **Pod B (Systems)** | **C** | `CAgent` | Regex concept detection | GCC 13 / Clang test runner | MISRA C:2012, Safe memory |
| **Pod B (Systems)** | **C++** | `CppAgent` | Regex concept detection | GCC 13 / Clang Catch2 runner | Modern C++20, RAII, Smart ptrs |
| **Pod B (Systems)** | **Rust** | `RustAgent` | Regex concept detection | `cargo test` (Rust 1.78) | Zero unsafe, Clippy clean |
| **Pod B (Systems)** | **Go** | `GoAgent` | Concrete SpecialistAgent | `go test` (Go 1.22) | Uber Go Style Guide, Error checks |
| **Pod B (Systems)** | **Zig** | `ZigAgent` | Regex concept detection | `zig test` (Pinned Zig 0.13.0) | Explicit allocations, Comptime |
| **Pod C (Enterprise)** | **Java** | `JavaAgent` | `javalang` AST parser | `JUnit 5 Platform 1.11.4` | Java 21 LTS, SOLID patterns |
| **Pod C (Enterprise)** | **C#** | `CsharpAgent` | Regex concept detection | `.NET 10 LTS` + `xUnit 2.9.3` | Modern C# 13, Async hygiene |
| **Pod C (Enterprise)** | **Scala** | `ScalaAgent` | Regex concept detection | `ScalaTest 3.2.19` (17-jar BOM) | Scala 3.4.0, Functional purity |
| **Pod C (Enterprise)** | **Kotlin** | `KotlinAgent` | Regex concept detection | `Kotlin 2.4.20` + `JUnit 5` | Idiomatic Kotlin, Coroutine safety |
| **Pod D (Math/Func)** | **R** | `RAgent` | Regex concept detection | `testthat` (CRAN snapshot) | Tidyverse, Vectorized operations |
| **Pod D (Math/Func)** | **MATLAB** | `MatlabAgent` | Regex concept detection | MATLAB test harness runner | Vectorized matrix operations |
| **Pod D (Math/Func)** | **Julia** | `JuliaAgent` | Regex concept detection | Julia native `Test` package | Multiple dispatch, Type stability |
| **Pod D (Math/Func)** | **Mathematica** | `MathematicaAgent` | Regex concept detection | Mathics3 Wolfram-subset runner | Pure functional transformations |
| **Pod D (Math/Func)** | **Haskell** | `HaskellAgent` | Concrete SpecialistAgent | `HUnit` / GHC test runner | Total functions, Strong types |
| **Pod D (Math/Func)** | **OCaml** | `OcamlAgent` | Concrete SpecialistAgent | `OUnit2` / Dune test runner | Pattern matching, Functor hygiene |

---

## Hardened Sandbox & Security Model

Generated code execution is treated as **hostile by default**. Runtime QC and behavioral equivalence share a single, hardened execution path in `sandbox_exec.py`:

```python
SANDBOX_SECURITY_FLAGS: tuple[str, ...] = (
    "--user=65534:65534",                     # Non-root unprivileged nobody user
    "--pids-limit=256",                        # Fork-bomb protection
    "--ulimit=nofile=1024:2048",               # File descriptor exhaustion prevention
    "--ulimit=nproc=512:512",                  # Process spawn cap
    "--network=none",                          # Zero network egress; no data exfiltration
    "--memory-swap=0",                         # No disk thrashing or swap exhaustion
    "--cpus=1",                                # Strict CPU core ceiling
    "--read-only",                             # Immutable root filesystem
    "--tmpfs=/tmp:size=64m,mode=1777,exec",     # Ephemeral memory tmpfs for compilations
    "--security-opt=no-new-privileges:true",   # No privilege escalation via setuid
    "--cap-drop=ALL",                          # Strips all Linux capabilities
)
```

- **Socket Proxying**: The orchestrator does not mount `/var/run/docker.sock`. Only the dedicated `sandbox-runner` service mounts the socket via `tecnativa/docker-socket-proxy`, with container creation restricted to allowed sandbox images.
- **Local Image-Tag Cache & Timeout Reaper**: Tracks locally cached sandbox runner images at `/internal/sandbox/warm-pool` (`mode="image_tag_cache"`) and spawns unique `--name=sbx-<id>` containers with deterministic `docker kill` / `rm -f` timeout cleanup.

---

## Zero-Trust Multi-Tenant OIDC & mTLS

theFactory supports seamless enterprise single sign-on (SSO) and inter-service transport security alongside local developer administration:

- **Strict OIDC Token Validation**: Configured via `OIDC_STRICT_CLAIMS=true` in `services/api-gateway/api_gateway/middleware.py`. Enforces non-empty subjects (`sub`), issuer checking (`iss`), audience authorization (`aud`), and multi-tenant isolation (`tenant_id` or `tid`).
- **Flexible Role Extraction**: Extracts authorization roles across Keycloak (`realm_access.roles`), Azure AD / Okta (`groups`), and OAuth `scope`.
- **Inter-Service Mutual TLS (mTLS)**: Mutual TLS certificate chains (`INTERNAL_MTLS_ENABLED=true`, `INTERNAL_MTLS_CA_CERT`, `INTERNAL_MTLS_CLIENT_CERT`, `INTERNAL_MTLS_CLIENT_KEY`) encrypt and authenticate internal communication between `api-gateway`, `orchestrator`, and `sandbox-runner`.
- **Local Console Origin Guard**: In Compose local-dev mode Mission Control runs unlocked on localhost (`OPERATOR_SESSION_BYPASS=true`), while the Windows desktop app authenticates requests to its embedded server with a per-launch random `MISSION_CONTROL_DESKTOP_TOKEN` (`X-Desktop-Auth`). In both modes [`apps/mission-control/proxy.ts`](apps/mission-control/proxy.ts) refuses DNS-rebound `Host` headers (`421`) and cross-site or foreign-`Origin` requests (`403`) before any route runs. Set `MISSION_CONTROL_ALLOWED_HOSTS` to reach the console by a LAN or reverse-proxy hostname.
- **Hardened Configuration**: Detailed enterprise settings are documented in [`.env.enterprise.example`](.env.enterprise.example).

---

## Windows Desktop Application

For operators preferring a dedicated desktop interface, theFactory ships a complete Windows desktop application packaged via Electron and native NSIS:

- **Setup Installer**: `theFactory-MissionControl-Setup-0.1.0.exe` installs the full standalone operator console per-user. It is not committed; build it with `npm run electron:package` in `apps/mission-control` (output: `apps/mission-control/dist/installers/`) or take it from a GitHub release.
- **Pure Native Preflight**: Built using pure-native NSIS `FileExists` instructions, avoiding SysWOW64 child-process hangs during setup.
- **Local Pre-Cached Image Detection**: Automatically inspects local Docker Desktop images (`deploy-*:latest`, `thefactory-*:latest`) and pre-warmed sandbox runners, skipping multi-gigabyte downloads.
- **Live Throughput Progress UX**: Real-time download speed in MB/s (`45.2 MB / 180.0 MB • 14.2 MB/s`) rendered in `starting.html`.
- **Standalone Embedded Server**: Spawns an internal Next.js standalone server on a stable persisted localhost port (`%APPDATA%\theFactory Mission Control\embedded-port.json`, default `47631`) with mission output stored in `%APPDATA%\theFactory Mission Control\output`, per-launch `MISSION_CONTROL_DESKTOP_TOKEN` / `X-Desktop-Auth` header authentication, automatic tray controller, keep-data uninstallation (with `route-cache` cleanup), strict `SHELL_OPEN_ARTIFACT_DIR` directory containment, direct `Code.exe` IDE launch without shell interpolation, security response headers (`X-Frame-Options`, `X-Content-Type-Options`, tightened CSP), and a DNS-rebinding / CSRF guard (`proxy.ts`) that refuses non-loopback `Host` headers and cross-site requests.
- **Automatic Release Model Synchronization**: `releaseModelDefaults()` in [`apps/mission-control/electron/env-generator.ts`](apps/mission-control/electron/env-generator.ts) refreshes `GEMINI_MODEL`, `OPENAI_MODEL`, `ANTHROPIC_MODEL`, and `GEMINI_TIMEOUT_SECONDS` in `%APPDATA%\theFactory Mission Control\backend.env` on every startup while preserving all generated secrets and API keys.

---

## Dynamic Topology Orchestration

theFactory allows switching between deployment topologies with a single command via [`scripts/manage_topology.py`](scripts/manage_topology.py):

```bash
# Check current topology and active container census
python scripts/manage_topology.py --status

# Scale down to lightweight Condensed Mode (Shared Pod Workers)
python scripts/manage_topology.py --mode condensed

# Scale up to Full Dedicated Mode (41 Isolated Container Workers)
python scripts/manage_topology.py --mode dedicated

# Dry-run validation without mutating live containers
python scripts/manage_topology.py --mode dedicated --dry-run
```

- **Zero Data Loss**: Volume mounts (`postgres-data`, `redis-data`, `qdrant-data`, `object-store-data`, `vault`) are never removed during transitions.
- **UI Toggle**: Configurable directly within Mission Control Runtime Preferences (`settings/page.tsx`).

---

## LLM Provider Support & Egress Controls

theFactory provides seamless provider flexibility with strict data leakage guards:

- **Cloud Multi-Provider (41-Agent Fleet Defaults)**:
  - **Google Gemini (`gemini-4-tiered` default)**: Role-tiered routing across all 41 agents — **`gemini-4-carbon`** (`4` agents: `AGENT-02-CEO`, `AGENT-05-SECURITY`, `AGENT-08-COMPLIANCE`, `AGENT-41-RQCA`, `32K` max output), **`gemini-4-neon`** (`26` agents: `AGENT-01-PM`, `AGENT-10-TESTER`, `AGENT-39-DEPABS`, 4 Pod Managers, and all 19 Language Specialists, `65K` max output), and **`gemini-4-hydrogen`** (`11` agents: 4 Pod Audits, `AGENT-03-BROKER`, `AGENT-04-ACCOUNTANT`, `AGENT-06-IS`, `AGENT-07-VC`, `AGENT-09-HW`, `AGENT-11-DEPLOY`, `AGENT-40-TESTDATA`, `65K` max output) — with 180s general / 600s codegen timeouts, blended SOW estimation, Vault migration from `gemini-4-argon`, and explicit single-model overrides (`Gemini 4 Carbon`, `Neon`, or `Hydrogen`) in Mission Control Settings.
  - **Anthropic Claude**: Full support for `claude-opus-5-5` (with `claude-ops-5.5` and `claude-opus-5.5` compatibility aliases, plus legacy `claude-opus-4-8` support).
  - **OpenAI GPT**: Support for `gpt-6.1-terrea` (and legacy `gpt-5.6`).
- **100% Air-Gapped Local LLMs**:
  - Native **Ollama** and **vLLM** integration via `LLM_PROVIDER=ollama` and `OLLAMA_BASE_URL=http://localhost:11434`.
  - Any Ollama / vLLM chat model works; the built-in default is `qwen2.5-coder:7b` (`llm_delegation/capabilities.py`). Knowledge Lake embeddings default to Gemini, so set `KNOWLEDGE_EMBEDDING_PROVIDER=none` (PostgreSQL keyword search only) for a fully offline install.
- **Fail-Closed Egress Protection**: Unconfigured or invalid LLM providers raise immediate `ValueError` exceptions, guaranteeing no prompt data ever escapes to unintended external APIs.

---

## 3-Step Quick Start

> **New Installation?** Follow the full step-by-step GitHub setup guide in [**`docs/setup/README.md`**](docs/setup/README.md) (`01` Prerequisites & Clone → `02` Secrets & Gemini 4 Tiered Models → `03` TLS & Sandbox Images → `04` Stack Launch → `05` First Mission → `06` Windows Desktop App → `07` CI Gates & Troubleshooting).

### 1. Clone, Configure `.env` & Generate Local TLS Certificates
```bash
git clone https://github.com/kherrera6219/theFactory.git
cd theFactory
cp .env.example .env
# Replace all CHANGE_ME_* values (see docs/setup/02-environment-and-secrets.md)
python scripts/check_env.py
make tls-certs
make sandbox-images
```

### 2. Launch the Stack
Choose between condensed or dedicated topology:
```bash
# Recommended default: Condensed mode (shared pod workers, lower RAM)
make up-condensed

# Or: Dedicated mode (41 isolated agent containers)
make up-full-dedicated
```

### 3. Open Mission Control
- **Web App**: Navigate to [http://localhost:3100](http://localhost:3100) (both the Docker stack and `npm run dev` in `apps/mission-control` serve on port 3100).
- **Desktop App**: Run `theFactory-MissionControl-Setup-0.1.0.exe` to install and launch natively on Windows.

---

## Makefile & Operational CLI Reference

| Command | Action |
|---|---|
| `make up-condensed` | Launch local stack in condensed mode (shared pod workers). |
| `make up-full-dedicated` | Launch local stack in full dedicated mode (41 containers). |
| `make down` | Stop containers cleanly while **preserving all volumes and databases**. |
| `make down-wipe` | Teardown stack and purge all persistent databases (explicit wipe). |
| `make validate` | Full pre-merge gate: lint + schema checks + pytest + Vitest UI tests. |
| `make test` | Run backend pytest suite with 80%+ line and 70%+ branch coverage gates. |
| `make test-ui` | Run Mission Control TypeScript checks (`tsc --noEmit`) and Vitest unit tests. |
| `make audit` | Run production review audit script across 23 security & hygiene dimensions. |
| `make sweep` | Execute comprehensive schema, health, readiness, and metrics debug sweep. |
| `make sandbox-images` | Build vendored offline test-runner images for all 20 languages. |
| `python scripts/manage_topology.py` | CLI orchestrator for switching between condensed and dedicated topologies. |
| `python scripts/preload_desktop_images.py` | Scan Docker Desktop cache and pre-warm backend images ahead of time. |
| `python scripts/test_20_languages_verification.py` | Execute automated functional verification across all 20 language toolchains. |
| `python scripts/test_all_agents_validation.py` | Validate operational lifecycle and health telemetry for all 41 agents. |

---

## Mission Control Views & Operator Console

Mission Control is the unified operator console for theFactory, available as both a web console (`http://localhost:3100`) and a native Windows desktop application. Below is a comprehensive visual walkthrough illustrating the core operator workflow:

### 1. Operations Dashboard & Real-Time Factory Overview
The central mission control dashboard provides high-level observability over total factory throughput, active mission queues, pod allocations, quick-launch actions (`New App in PM Chat`, `Import Existing Repo`, `Latest Output`), typed recovery actions inside Needs Attention, and a live 20-language Maturity Scorecard driven by `language-maturity.generated.json`.

<p align="center">
  <img src="docs/screenshots/01-home.png" alt="Operations Dashboard and Factory Health Overview" width="850">
</p>

---

### 2. Requirements Intake & PM Agent Consultation
The operator initiates work through natural language. The PM Agent negotiates scope, clarifies ambiguities, and produces an immutable, binding Statement of Work (SOW) feature contract with acceptance criteria and resource boundaries.

<p align="center">
  <img src="docs/screenshots/02-chat.png" alt="PM Agent Requirements Negotiation and SOW Intake Console" width="850">
</p>

---

### 3. Active Missions Pipeline & Queue State
Track all active, queued, and completed software manufacturing missions. Each mission card displays target language, assigned pod, phase progression, elapsed wall-clock time, and live execution status.

<p align="center">
  <img src="docs/screenshots/04-missions.png" alt="Active Missions Pipeline and Queue Overview" width="850">
</p>

---

### 4. Live Smelt Cycle Progress & Sandbox Execution
Every mission progresses through formal lifecycle gates. The mission detail view presents a real-time stepper tracking phase progression, container sandbox execution status, and live output logs.

<p align="center">
  <img src="docs/screenshots/16-mission-detail.png" alt="Mission Control Phase Stepper and Real-Time Execution Detail" width="850">
</p>

---

### 5. Multi-Project Workspaces & Delivered Repositories
Browse generated multi-file software projects, structural directory trees, and delivery manifests across all completed missions.

<p align="center">
  <img src="docs/screenshots/06-projects.png" alt="Workspace Projects and Multi-File Repository Browser" width="850">
</p>

---

### 6. Specialist Agent Fleet & Health Telemetry
The fleet monitor displays live operational status across all 41 specialized agents—including Executive, Interface, Pod Managers, Language Specialists, and Audit QC workers—with real-time heartbeat status, round-trip latency, and host resource utilization.

<p align="center">
  <img src="docs/screenshots/07-agents.png" alt="41 Specialist Agent Fleet Telemetry and Status Grid" width="850">
</p>

---

### 7. Semantic Engine & LogicNodes AST Extraction
During language ingestion and smelting, code structures are extracted into paradigm-independent LogicNodes and Refined-IR data flows, allowing structural analysis and type inference before codegen. Only missions that read existing source produce them, so the LogicNode explorer is opened from a mission's detail page rather than the sidebar.

<p align="center">
  <img src="docs/screenshots/08-logicnodes.png" alt="LogicNodes Structural AST and Refined-IR Inspector" width="850">
</p>

---

### 8. Multi-Protocol Bus Event Mesh
All inter-agent communication is mediated through 6 typed Redis protocol streams (Alpha, Beta, Delta, Sigma, Omega, Rho). The bus monitor provides real-time event inspection, payload payload verification, and W3C distributed tracing context tracking.

<p align="center">
  <img src="docs/screenshots/09-protocol-bus.png" alt="Protocol Bus Real-Time Stream Event Inspector" width="850">
</p>

---

### 9. Brownfield Codebase & ZIP Ingestion
Import existing legacy repositories or ZIP archives. The ingestion pipeline maps directory structures, indexes symbols into the Knowledge Lake, and extracts AST definitions for refactoring and porting missions.

<p align="center">
  <img src="docs/screenshots/13-repo-import.png" alt="Brownfield Repository and ZIP Ingestion Interface" width="850">
</p>

---

### 10. Code Review, Diffs & Human Approval Gates
Before synthesized source code is finalized for delivery, operators can inspect multi-file side-by-side diffs, review unit tests and test oracle outputs, and provide cryptographic sign-off. Day to day this happens in Mission Output (`/missions/output?id=…`, **Accept Code**); the screenshot shows the older Builder review page, which is no longer in the sidebar.

<p align="center">
  <img src="docs/screenshots/03-builder.png" alt="Code Builder Multi-File Diff Review and Human Approval Interface" width="850">
</p>

---

### 11. Performance Observability & DORA Metrics
Factory health telemetry tracks global throughput, deployment frequency, change failure rates, and p95 latency percentiles with drill-downs across worker queues and model provider response times.

<p align="center">
  <img src="docs/screenshots/11-performance.png" alt="Performance Observability and DORA System Metrics" width="850">
</p>

---

### 12. Security Guardrails, Prompt Defense & Alerts
Integrated security monitors log prompt injection defense triggers, PII detection events, and container egress attempts, while the audit console provides an immutable, hash-chained compliance audit trail.

<p align="center">
  <img src="docs/screenshots/10-alerts.png" alt="Security Alerts and Guardrail Trigger Dashboard" width="850">
</p>

---

### 13. Cryptographic Audit Trail & Compliance Verification
Inspect digitally signed verification certificates, hash-chained event logs, and offline sandbox execution evidence bundles for regulatory and legal compliance.

<p align="center">
  <img src="docs/screenshots/14-audit-log.png" alt="Cryptographic Audit Trail and Compliance Verification Console" width="850">
</p>

---

### 14. Encrypted Credential Vault & Runtime Settings
Manage encrypted API keys locally without cloud leakage, configure model provider fallbacks, run live preflight validation, and dynamically toggle between condensed and dedicated deployment topologies.

<p align="center">
  <img src="docs/screenshots/15-settings.png" alt="Encrypted Credential Vault and Runtime Preferences Settings" width="850">
</p>

---

### Complete Index of Mission Control Views

Sidebar pages:

1. **Home** (`/`): mission totals, in-progress / complete / needs-attention counts, a list of blocked or failed missions with the gate that stopped each one, and runtime health.
2. **Chat** (`/chat`): requirements conversation with the PM Agent, which drafts the Statement of Work (scope, acceptance criteria, cost estimate) and asks clarifying questions with recommended defaults. Nothing starts until you accept the SOW.
3. **Missions** (`/missions`): launch form and the latest missions.
4. **Projects** (`/projects`): per-project audit timeline.
5. **Mission History** (`/missions/history`): every mission with In progress / Blocked / Complete / Failed filters, search by name, prompt, ID, type or language, and CSV/JSON export.
6. **Agents** (`/agents`): the 41-agent roster; synthesized agents are labelled as such and show work only for missions that are actually moving.
7. **Protocol Bus** (`/protocol-bus`): per-lane bus counters and mission-state events (agent heartbeats hidden by default).
8. **Alerts** (`/alerts`): operational alerts; the completion-blocked alert links each affected mission.
9. **Performance** (`/performance`): delivered per day/week, delivery rate, median and p90 duration, slowest pipeline steps, and LLM spend.
10. **Databases** (`/databases`): data-plane health, migration state, and exact row counts.
11. **Repo Import** (`/repo`): ZIP / folder / Git import into a baseline workspace, scope review, then hand-off to the PM.
12. **Audit Log** (`/audit`): mission, alert, and event activity with links to each mission.
13. **Settings** (`/settings`): live runtime values, API key vault slots (one key can be applied to every agent slot), primary LLM provider, embeddings, version, and maintenance.

Reached from a mission: **Mission Detail** (`/missions/detail?id=…`) with phases, agents, artifacts, contracts, events and cost, and **Mission Output** (`/missions/output?id=…`) with the generated code and delivery acceptance.

Not in the sidebar (2026-11-23): **LogicNodes** (`/logicnodes`) is an engine view that is empty for most missions; Mission Detail links to it when a mission has extracted LogicNodes. **Builder** (`/builder`) duplicated Chat with a weaker plan and no SOW. Both routes still work.

---

## How theFactory Works: In-Depth Walkthrough

theFactory is engineered to solve the fundamental failure modes of generative AI coding assistants: hallucinated APIs, broken multi-file refactors, missing test suites, and unverified code execution. Below is a detailed technical walkthrough of how the system executes a mission from initial user prompt to tested, verified delivery.

### 1. Requirements Negotiation & The Statement of Work (SOW)
Unlike inline autocomplete plugins that generate code from incomplete single-line prompts, theFactory begins every project with an interactive intake session in the **Split-Screen PM Studio** led by the **Product Manager Agent (`AGENT-01-PM`)**:

- **Conversational Consultation & Structured Option Pills**: The PM Agent replies with a natural conversational explanation alongside structured clarification cards (`{id, question, recommended_default, options, impact}`). Operators can click 1-click option pills (with the `★ Recommended` default highlighted), enter custom answers, or proceed with defaults.
- **Full Statement of Work (SOW) Editor**: The right-hand SOW Document Inspector stays pinned in real time and allows operators to directly edit **Functional Requirements**, **Acceptance Criteria**, **Deliverables**, **Out of Scope**, and **Assumptions** before locking the contract.
- **Loss-Free SOW-to-Codegen Pipeline**: Once approved, the complete SOW (`functional_requirements`, `non_functional_requirements`, `deliverables`, `out_of_scope`, `acceptance_criteria`, and `specialist_plan`) flows untruncated into specialist codegen, `AGENT-40-TESTDATA` boundary synthesis, `AGENT-10-TESTER` integration tests, and Pod Audit deliverable completeness verification.

### 2. Knowledge Retrieval via Reciprocal Rank Fusion (RRF)
During the **FETCH** phase, the factory enriches agent prompts with relevant domain context from its persistent **Knowledge Lake**:

- **Hybrid Search Engine**: The factory uses Reciprocal Rank Fusion (RRF) combining:
  1. **Dense Vector Embeddings** (Qdrant) for conceptual similarity and architectural patterns.
  2. **Sparse Lexical Search** (PostgreSQL full-text) with exact symbol bonuses for library idioms, compiler flags, and coding standards (e.g., MISRA-C rules, JVM concurrency hygiene).
- **Context Injection**: Retrieved code examples and official documentation are dynamically injected into specialist agent prompts, eliminating hallucinated function calls and outdated dependency usage.

### 3. Specialized Routing to Paradigm Pods
theFactory avoids "one generalist model does everything" bottlenecks. Work items are routed to one of **four specialized paradigm pods**:

- **Pod A (Dynamic & Scripting)**: Python, JavaScript, TypeScript, Ruby, PHP. Enforces PEP 8/PEP 604, ECMAScript 2024 standards, and OWASP web safety.
- **Pod B (Systems & Compiled)**: C, C++, Rust, Go, Zig. Grounded in RAII resource management, buffer-safety checks, memory ownership semantics, and MISRA C:2012 compliance.
- **Pod C (Enterprise & Managed VM)**: Java, C#, Scala, Kotlin. Implements SOLID architecture patterns, modern JVM/CLR async correctness, and strict type encapsulation.
- **Pod D (Mathematical & Functional)**: R, MATLAB, Julia, Mathematica, Haskell, OCaml. Enforces functional purity, immutability, multiple dispatch, and vectorized matrix computations.

### 4. Syntax Preflight & LogicNode Extraction
Before executing code, theFactory validates structural integrity using native AST extractors:

- **Structural Parsers**: Python uses native `ast`, JavaScript/TypeScript uses `esprima`, and Java uses `javalang` to construct abstract syntax trees directly from synthesized code.
- **LogicNode Representation**: Code entities (functions, structs, classes, dependencies) are converted into language-agnostic **LogicNodes**. This allows the factory to inspect type signatures, call graphs, and architectural cohesion prior to compilation.
- **Syntax Self-Healing**: If a syntax error or invalid import is detected during AST parsing, the error is immediately returned to the language specialist agent with compiler diagnostic messages for automated correction.

### 5. Hardened Sandbox Test Execution ("The Squeeze Phase")
Generated software cannot be certified as working simply because an LLM claims it works. theFactory subjects every build to **automated runtime execution** in an isolated Docker container:

- **Host Defense-in-Depth**:
  - Sandboxes run with `--user=65534:65534` (unprivileged `nobody` user) and `--cap-drop=ALL`.
  - Network access is completely disabled (`--network=none`), preventing credential exfiltration or phone-home beacons.
  - The root filesystem is mounted read-only (`--read-only`), with only a 64MB RAM tmpfs mounted at `/tmp` for temporary compiler scratch files.
  - Strict process caps (`--pids-limit=256`) and CPU ceilings (`--cpus=1`) prevent fork bombs and host CPU exhaustion.
- **Vendored Offline Test Runners**: The factory maintains pre-built, hash-pinned runner images for every supported language (e.g., `pytest`, `cargo test`, `vitest`, `PHPUnit`, `go test`, `dotnet test`, `ScalaTest`).
- **Contract-Oracle Behavioral Equivalence**: Tests evaluate not only that the code runs, but that its behavior strictly matches the acceptance criteria defined in the initial SOW contract.
- **Local Image-Tag Cache (`/internal/sandbox/warm-pool`)**: Reports locally cached sandbox runner images (`mode="image_tag_cache"`) rather than warm long-lived containers, ensuring every verification run starts in a clean ephemeral container with timeout reaper cleanup.

### 6. Multi-File IDE Workspace, Brownfield Diffs & Signed Exports
All generated files, documentation, and test suites are presented in Mission Control's **Multi-File IDE Workspace** (`/missions/output` and `GeneratedOutputPanel`):

- **Multi-File Tree & File Tabs**: Multi-file `## FILE` bundles are unpacked into a VS Code-style file tree with per-file language badges, line counts, byte sizes, and syntax highlighting.
- **Side-by-Side & Unified LCS Diffs**: For brownfield/refactor missions, operators can toggle **Code / Diff vs Source** to inspect line-by-line additions and removals against `source_code`, or export a `git apply`-ready unified patch (`/v1/missions/{id}/export/patch`).
- **Signed CycloneDX 1.5 SBOM & ZIP Archive**: Download the complete multi-file `.zip` bundle with `manifest.json` (`/v1/missions/{id}/artifact?format=zip`) or export an authenticated `ECDSA-P256-SHA256`-signed CycloneDX 1.5 Software Bill of Materials (`/v1/missions/{id}/export/sbom`, backed by `cryptography==50.0.2` and `shared_runtime/crypto_signing.py`).

### 7. Delivery, Archival & Audit Ledger
Once approved, the **Audit Worker (`AGENT-13` through `AGENT-41-RQCA`)** finalizes the mission:

- **Immutable Evidence Packaging**: All artifacts, SOW contracts, test execution outputs, and inter-agent messages are packaged into a timestamped evidence bundle.
- **Cryptographic Provenance**: Every deliverable is hashed with SHA-256 and recorded into the local audit ledger and S3/SeaweedFS Object Lock storage.
- **Clean Project Workspace**: The complete source code, configuration files, and runnable tests are placed into the designated output folder, ready for immediate developer use.

---

## Documentation Index & License

### Latest Release & Status
- **Latest Validation & Role-Tiered Fleet Upgrade (2026-12-12)**:
  - **Autonomous QC Research, Multi-Turn Repair & PM Chat Escalation (`mission-8b072857` Lunar Tactics)**: Added cross-slice TS/JS export/method indexing (`cross_file_check.py`), vendored sandbox `tsc --noEmit` checking (`rqca_agent.py`), `AGENT-41-RQCA` blocker diagnosis + bidirectional repair dossiers, `fault in {"test", "both"}` test correction, post-repair artifact re-export, and SOW-style PM Chat option cards (`/chat?resolveBlockedMissionId=<id>`, `POST /v1/missions/{id}/resolve-qc-block`). Live-validated on 12-file **Lunar Tactics** (`COMPLETE` in 3 autonomous agent turns, `tsc --noEmit` / `vitest` `6/6` / `vite build` exit `0`, Chromium playtest `0` console/page errors) and preservation-blocked `mission-46132fb2`.
  - **Gemini 4 Role-Tiered Fleet (`gemini-4-tiered`: `4 Carbon / 26 Neon / 11 Hydrogen`)**: Replaced deprecated `gemini-4-argon` with role-tiered `gemini-4-carbon`, `gemini-4-neon`, and `gemini-4-hydrogen` routing, per-model `maxOutputTokens` clamping, updated `llm_cost_ledger.py` & blended `sow_estimator.py`, Vault auto-migration, and Settings UI tier presets.
- **Latest Validation & Hardening (2026-12-10)**:
  - **20-Language All-Specialist Live Validation (20/20 Complete & Equivalence Passed)**: Validated all 9 remaining Tier 2/3 specialist languages (`r`, `julia`, `matlab`, `cpp`, `zig`, `mathematica`, `ocaml`, `c`, `haskell`) after resolving native build manifest filtering (`Makefile`, `CMakeLists.txt`, `build.zig`, `dune-project`, `.cabal`), PascalCase/folder test filtering (`TestMain.hs`), C/C++/Haskell/OCaml multi-file compile/link and `-v0` stdout isolation, `libc`/stdlib + local `.cabal` self-package dependency filtering, cross-file `_SECRET_PATTERNS` false positives, and adding pinned `thefactory/sandbox-zig:1` (Zig `0.13.0`) and `thefactory/sandbox-mathematica:1` (Mathics3 non-root permissions) images. Combined with the `11/11` Tier 1 run (`#759`–`#760`), all **20/20** specialist languages now pass `COMPLETE` and `contract_oracle` behavioural equivalence live ([`docs/evidence/tier23_specialist_validation_20261210.json`](docs/evidence/tier23_specialist_validation_20261210.json), [`rerun` (`tier23_specialist_rerun_20261210.json`)](docs/evidence/tier23_specialist_rerun_20261210.json), [`rerun2` (`tier23_specialist_rerun2_20261210.json`)](docs/evidence/tier23_specialist_rerun2_20261210.json), [`rerun3` (`tier23_specialist_rerun3_20261210.json`)](docs/evidence/tier23_specialist_rerun3_20261210.json)), alongside `0` blocked-completion alerts.
  - **11-Language Tier 1 Specialist Validation (11/11 Complete & Equivalence Passed)**: Executed live LLM builds (`sum_integers` CLI + unit tests) across all 11 Tier 1 languages (`python`, `javascript`, `typescript`, `ruby`, `php`, `rust`, `go`, `java`, `csharp`, `kotlin`, `scala`), resolved specialist/RQCA/security/codegen/equivalence edge cases (false-positive numeric literal secret match in Rust, entrypoint scoring and primary-source vs test/config filename selection across single-shot and multi-slice codegen, Kotlin/Scala Maven and bare stdlib resolution, test-only dependency filtering in equivalence, Scala 3 object/`@main` detection, TypeScript ESM + Deno `--sloppy-imports` + Vitest `node:fs`/stdin guidance, Go 64MB tmpfs handling), rebuilt and reinstalled the Windows desktop app, and verified **11/11 `COMPLETE`** and **11/11 contract-oracle equivalence `passed`** (`9/11` also passing Runtime QC unit tests, `rust`/`go` passing compiled build + equivalence; [`docs/evidence/tier1_specialist_validation_20261209.json`](docs/evidence/tier1_specialist_validation_20261209.json), [`rerun` (`tier1_specialist_rerun_20261209.json`)](docs/evidence/tier1_specialist_rerun_20261209.json), [`rerun2` (`tier1_specialist_rerun2_20261209.json`)](docs/evidence/tier1_specialist_rerun2_20261209.json), [`rerun3` (`tier1_specialist_rerun3_20261209.json`)](docs/evidence/tier1_specialist_rerun3_20261209.json), [`rerun4` (`tier1_specialist_rerun4_20261209.json`)](docs/evidence/tier1_specialist_rerun4_20261209.json), [`rerun6` (`tier1_specialist_rerun6_20261209.json`)](docs/evidence/tier1_specialist_rerun6_20261209.json)).
  - **Zero Open Security/Dependency Alerts & Refreshed UI Screenshots**: Remediated all 14 Mission Control npm Dependabot alerts (`0` open alerts across `main`, PRs `#756`–`#758`), tightened per-launch desktop auth (`MISSION_CONTROL_DESKTOP_TOKEN` / `X-Desktop-Auth`), added live intra-phase progress indicators and `ShellFooter`, and refreshed all 16 live operator screenshots (`docs/screenshots/01-home.png`–`16-mission-detail.png`).
  - **Latest Application Capabilities**: Git-backed brownfield workspaces, role-scoped `AgentHarness`, offline dependency provisioning, AST repo indexing ([`docs/LANGUAGE_MATURITY.md`](docs/LANGUAGE_MATURITY.md)), baseline preservation gates & PORT dual-run equivalence, sliced execution with `MIGRATION_NOTES.md`, opt-in vaulted GitHub PR export, role-tiered Gemini 4 fleet (`gemini-4-carbon`, `gemini-4-neon`, `gemini-4-hydrogen`), `gpt-6.1-terrea`, `claude-opus-5-5`, and full-stack security hardening.
- **Release History & Engineering Status**: See [`CHANGELOG.md`](CHANGELOG.md), [`docs/CURRENT_TODO.md`](docs/CURRENT_TODO.md), [`docs/HANDOFF_CURRENT.md`](docs/HANDOFF_CURRENT.md), and [`docs/SECURITY_ALERT_REMEDIATION.md`](docs/SECURITY_ALERT_REMEDIATION.md).

### Documentation & Specifications
- **Step-by-Step Setup Suite (From GitHub Clone)**: [`docs/setup/README.md`](docs/setup/README.md)
- **Full Documentation Index**: [`docs/DOCUMENTATION_INDEX.md`](docs/DOCUMENTATION_INDEX.md)
- **Architecture Overview**: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md)
- **Mission Flow v2 Lifecycle**: [`docs/MISSION_FLOW_V2.md`](docs/MISSION_FLOW_V2.md)
- **Architectural Decision Records (ADR)**: [`docs/ADR_DESIGN_RECONCILIATION_2026-08-01.md`](docs/ADR_DESIGN_RECONCILIATION_2026-08-01.md)
- **Quality Gates & Coverage Policy**: [`docs/TESTING_QUALITY_GATES.md`](docs/TESTING_QUALITY_GATES.md)
- **Local-First Compliance Guide**: [`docs/LOCAL_FIRST_COMPLIANCE_PLAN.md`](docs/LOCAL_FIRST_COMPLIANCE_PLAN.md)
- **Windows Desktop Installer Guide**: [`docs/ELECTRON_INSTALLER.md`](docs/ELECTRON_INSTALLER.md)
- **Change History**: [`CHANGELOG.md`](CHANGELOG.md)

### License

theFactory is free and open-source software licensed under the **[MIT License](LICENSE)**.

---

<div align="center">
<sub>Built with precision by the Holy Grail Refinery Team · 2026</sub>
</div>

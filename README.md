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

> **Key Capabilities:**
> - **Conversational SOW-to-App Manufacturing**: Describe what you want in plain language in PM Studio Chat, pick a target build tier (**Prototype / MVP**, **Full Working v1**, or **Enterprise-Grade**), align on a structured Statement of Work (SOW), and let **70** coordinated specialist agents (zero idle token spend — unselected roles receive no prompt or worker; **70/70** live `IDLE` condensed heartbeats on `/agents`) research industry standards, architect security & cryptography, pass verbatim contract directories (`/types/`, `/contracts/`, `/interfaces/`, `/models/`, `/schemas/`, `.d.ts`) to downstream slices, build heavy multi-file slices directly in parallel DAG waves (`per_file_parallel`) with explicit incremental wave-boundary TypeScript gates (`PASS` / `FAIL` / `BLOCKED` / `NOT_EXECUTED`), test, document, and package the complete multi-file application.
> - **Existing Repository Imports & Preflight Checks**: Import an existing codebase via ZIP archive, local folder, or Git URL into an isolated Git workspace with preflight language readiness checks, AST symbol indexing, baseline preservation tests (ensuring existing behavior never silently regresses), and cross-language porting support.
> - **Autonomous Sandbox Verification & Multi-Turn Self-Repair**: Every generated build runs in unprivileged, offline (`--network=none`, `--read-only`) Docker sandboxes with vendored test runners, Node/`npm` + Python dependency provisioning into `/deps` (`dependency-provisioner`, zero lifecycle scripts), `tsconfig.json`-extending ephemeral stubs for uninstalled external packages (honestly tagged `typecheck_with_external_stubs`), untruncated diagnostic error counting (`diagnostic_error_count` + per-file breakdown), baseline-safe file preservation (never deletes imported customer files), evidence-based `AGENT-60-VALIDATOR` verification, fail-closed behavioral equivalence on `PORT`/`IMPORT_MODERNIZE` migrations, and contract-oracle behavioral verification. Failed builds automatically research root causes (`qc_diagnose`), run targeted multi-file repairs (`qc_repair`), persist failure signatures across resumes, retain strictly error-reducing partial progress instead of discarding fixes on rollback, and escalate cleanly to PM Chat (`qc_escalation`) with selectable recovery options when your input is needed.
> - **20 Supported Languages**: Dedicated specialists, syntax validation, and offline test runners across Dynamic (`Python`, `JavaScript`, `TypeScript`, `Ruby`, `PHP`), Systems (`C`, `C++`, `Rust`, `Go`, `Zig`), Enterprise (`Java`, `C#`, `Scala`, `Kotlin`), and Mathematical/Functional (`R`, `MATLAB`, `Julia`, `Mathematica`, `Haskell`, `OCaml`) ecosystems ([Language Maturity Matrix](docs/LANGUAGE_MATURITY.md)).
> - **Mission Control Desktop & Web Console (`v2.4.0`)**: Review multi-file code trees, line-by-line diffs, live pipeline progress, **Requirement Receipts** (`QC`, `Baseline`, and `Behaviour` verdicts), **Prompt Cache Savings** (`V014`), workflow replay comparisons, **Project Decisions & Accepted Versions** (pin/export decisions, restore prior versions to isolated workspaces, and instantiate **Validated Starter Kits**), and export 1-click `.zip` bundles, unified `.patch` diffs, or `ECDSA-P256-SHA256`-signed CycloneDX `1.5` SBOMs.
> - **Multi-Provider Model Routing & Encrypted Local Vault**: Supports Gemini, OpenAI, Anthropic, and local Ollama models with out-of-band credential vault isolation, optional spend caps, real-time `rho` traffic throttling, multi-tenant OIDC, and inter-service mTLS.
> - **Full 6-Store Knowledge & Evidence Plane**: PostgreSQL (source of truth + digest-chained audit ledger), Redis (6-lane Protocol Bus), Qdrant + mirrored Milvus (hybrid RRF vector search with failover), Neo4j (returning-project mission graph), and SeaweedFS/S3 (visual QC screenshots & signed artifacts).
> - **Flexible Topologies**: Run locally as a standalone Windows desktop app or Docker Compose stack, or scale from lightweight condensed workers to dedicated per-language containers.
---

## Table of Contents

1. [What Makes theFactory Different](#what-makes-thefactory-different)
2. [High-Level Architecture](#high-level-architecture)
3. [The Six Redis Protocol Lanes](#the-six-redis-protocol-lanes)
4. [The 7-Phase Smelt Cycle](#the-7-phase-smelt-cycle)
5. [The 70-Agent Registry & Paradigm Pods](#the-70-agent-registry--paradigm-pods)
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
| **Agent Architecture** | 1 general-purpose model attempting everything | 70 certified specialists organized into 4 execution pods (Pods A–D), read-only legacy discovery Pod E, and expanded support rings with deterministic zero-idle activation |
| **Sandbox Isolation** | Code executes directly on user host or privileged VM | Non-root sandbox (`--user=65534`, `--pids-limit=256`, `--network=none`) |
| **Quality Verification** | Assumes code is functional if LLM generates it | Direct parallel DAG waves with explicit `PASS`/`FAIL`/`BLOCKED`/`NOT_EXECUTED` incremental `tsc` wave gates, untruncated diagnostic error tracking, monotonic partial repair retention, `tsconfig`-safe external stubs (`typecheck_with_external_stubs`), and polyglot behavioral equivalence |
| **Inter-Service Bus** | Unstructured REST calls or tight couplings | 6 typed Redis protocol streams with W3C distributed tracing context and out-of-band vault transit |
| **Data Integrity** | Vector-only semantic search prone to hallucinations | Reciprocal Rank Fusion (RRF) combining dense vectors and sparse lexical search |
| **Security & Identity** | Static API keys or developer-mode defaults | Strict multi-tenant OIDC claim validation and inter-service mutual TLS |
| **Audit Readiness** | Missing or ephemeral chat histories | Digitally signed cryptographic audit ledgers, SHA-256 `.zip` bundles, unified `.patch` diffs, and `ECDSA-P256-SHA256`-signed CycloneDX 1.5 SBOMs |
| **Deployment Modes** | Monolithic local dev only | Dynamic switching between lightweight condensed and full-dedicated container stacks (`70`-agent registry in code) |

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
        PB --> PodE["Pod E: Read-Only Legacy Discovery\n(COBOL, Fortran, VB, Pascal, RPG, ASM, Ada, JCL)"]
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

## The 70-Agent Registry & Paradigm Pods

theFactory organizes its autonomous workforce into an audited **70-agent registry** (`services/orchestrator/orchestrator/agent_registry.py`) with frozen `RoleContract` schemas, full 8-part persona profiles (`agent_personas.py`), role-specific protocols/topics, and **deterministic zero-idle activation** (`expanded_roles.py` — unselected roles receive no prompt, no tokens, and no worker):

```
├── Executive & Interface (2)
│   ├── AGENT-01-PM              (Product Manager — Intake, SOW Contract, Build Maturity Tier)
│   └── AGENT-02-CEO             (Chief Executive — Strategic Planning, Global Allocations)
├── Pod Managers & Sub-Managers (4)
│   ├── AGENT-12-PODA-MGR        (Pod A Manager — Dynamic & Scripting Languages)
│   ├── AGENT-18-PODB-MGR        (Pod B Manager — Systems & Compiled Languages)
│   ├── AGENT-24-PODC-MGR        (Pod C Manager — Enterprise & Managed Virtual Machine)
│   └── AGENT-30-PODD-MGR        (Pod D Manager — Mathematical & Functional Languages)
├── Pod Audit & Quality Control (4)
│   ├── AGENT-13-PODA-AUDIT      (Pod A Audit & Static Analysis)
│   ├── AGENT-19-PODB-AUDIT      (Pod B Audit & MISRA/Buffer Safety)
│   ├── AGENT-25-PODC-AUDIT      (Pod C Audit & JVM/CLR Hygiene)
│   └── AGENT-31-PODD-AUDIT      (Pod D Audit & Type-Theoretic Proofs)
├── Support Ring & Expanded Specialties (31)
│   ├── Core Ring (14):          AGENT-03-BROKER, 04-ACCOUNTANT, 05-SECURITY, 06-IS, 07-VC,
│   │                            08-COMPLIANCE, 09-HW, 10-TESTER, 11-DEPLOY, 39-DEPABS,
│   │                            40-TESTDATA, 41-RQCA, 42-DESIGNER, 43-AUDIO
│   ├── Architecture/Acceptance: AGENT-44-ARCHITECT, AGENT-60-VALIDATOR (digest-bound matrix)
│   ├── Modernization/Ops:       AGENT-45-DATABASE, 46-MIGRATION, 47-DATA-MIGRATION,
│   │                            48-PLATFORM, 49-PERFORMANCE, 50-REVIEWER, 51-DOCUMENTATION, 55-SRE
│   └── Product Specialties:     AGENT-52-ACCESSIBILITY, 53-LOCALIZATION, 54-NETWORK,
│                                56-PRIVACY, 57-GAME, 58-MOBILE, 59-INTEGRATION
├── Language Specialists (19 Specialists covering 20 Languages)
│   ├── Pod A: AGENT-14-PYTHON, AGENT-15-JAVASCRIPT, AGENT-16-RUBY, AGENT-17-PHP
│   ├── Pod B: AGENT-20-C, AGENT-21-CPP, AGENT-22-RUST, AGENT-23-ZIG, AGENT-36-GO
│   ├── Pod C: AGENT-26-JAVA, AGENT-27-CSHARP, AGENT-28-SCALA, AGENT-29-KOTLIN
│   └── Pod D: AGENT-32-MATLAB, AGENT-33-R, AGENT-34-JULIA, AGENT-35-MATHEMATICA, AGENT-37-HASKELL, AGENT-38-OCAML
└── Pod E — Read-Only Legacy Discovery (10; strictly bypasses modern C/C++/Rust/Python/TS/Go)
    ├── AGENT-61-PODE-MGR        (Legacy Discovery Manager)
    ├── AGENT-62-PODE-AUDIT      (Legacy Traceability Auditor; isolated Delta verdicts)
    └── Analysts (8):            AGENT-63-COBOL, 64-FORTRAN, 65-VB, 66-PASCAL,
                                 67-RPG, 68-ASSEMBLY, 69-ADA, 70-MAINFRAME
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

- **Setup Installer**: `theFactory-MissionControl-Setup-2.4.0.exe` installs the full standalone operator console per-user. It is not committed; build it with `npm run electron:package` in `apps/mission-control` (output: `apps/mission-control/dist/installers/`) or take it from a GitHub release.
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

# Scale up to Full Dedicated Mode (Isolated Container Workers)
python scripts/manage_topology.py --mode dedicated

# Dry-run validation without mutating live containers
python scripts/manage_topology.py --mode dedicated --dry-run
```

- **Zero Data Loss**: Volume mounts (`postgres-data`, `redis-data`, `qdrant-data`, `object-store-data`, `vault`) are never removed during transitions.
- **UI Toggle**: Configurable directly within Mission Control Runtime Preferences (`settings/page.tsx`).

---

## LLM Provider Support & Egress Controls

theFactory provides seamless provider flexibility with strict data leakage guards:

- **Cloud Multi-Provider (70-Agent Fleet Defaults — Gemini 4 Only)**:
  - **Google Gemini (`gemini-4-tiered` default — 70/70 agents)**: 4-tier role-tiered routing across all 70 agents — **`gemini-4-carbon`** (`13` T1 flagship agents: `AGENT-02-CEO`, `05-SECURITY`, `08-COMPLIANCE`, `41-RQCA`, `42-DESIGNER`, `44-ARCHITECT`, `46-MIGRATION`, `50-REVIEWER`, `56-PRIVACY`, `60-VALIDATOR`, `61-PODE-MGR`, `62-PODE-AUDIT`, `68-ASSEMBLY`; `32K` max output), **`gemini-4-neon`** (`38` T2 advanced agents: `PM`, `TESTER`, `DEPABS`, `AUDIO`, Pods A–D Managers, 19 Language Specialists, DB/Data-Migration/Perf/Network/SRE/Game, and COBOL/Fortran/RPG/Ada/Mainframe; `65K` max output), **`gemini-4-helium`** (`7` T3 production agents: `PLATFORM`, `ACCESSIBILITY`, `LOCALIZATION`, `MOBILE`, `INTEGRATION`, `VB`, `PASCAL`; `65K` max output), and **`gemini-4-hydrogen`** (`12` T4 economy agents: 4 Pod Audits, `BROKER`, `ACCOUNTANT`, `IS`, `VC`, `HW`, `DEPLOY`, `TESTDATA`, `DOCUMENTATION`; `65K` max output) — with **Unified Prompt Caching (`V014`)** placing immutable mission dossiers in canonical camelCase `systemInstruction` (`_build_codegen_prompt_parts()` + defensive `_extract_gemini_cached_tokens()`), Pod Auditor auto-escalation on complex findings, and explicit single-model overrides in Mission Control Settings.
  - **Anthropic Claude & OpenAI GPT (Dormant Catalog Options)**: Full 4-tier selectable catalog when enabled (`claude-tiered`: `fable-5-2` / `opus-5-5` / `sonnet-5-5` / `haiku-5-5`; `openai-tiered`: `gpt-6.3-astra` / `gpt-6.2-sol` / `gpt-6.1-terra` / `gpt-6-luna`). Default fleet stays **100% Gemini 4**.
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

# Or: Dedicated mode (isolated agent containers)
make up-full-dedicated
```

### 3. Open Mission Control
- **Web App**: Navigate to [http://localhost:3100](http://localhost:3100) (both the Docker stack and `npm run dev` in `apps/mission-control` serve on port 3100).
- **Desktop App**: Run `theFactory-MissionControl-Setup-2.4.0.exe` to install and launch natively on Windows.

---

## Makefile & Operational CLI Reference

| Command | Action |
|---|---|
| `make up-condensed` | Launch local stack in condensed mode (shared pod workers). |
| `make up-full-dedicated` | Launch local stack in full dedicated mode (isolated agent containers). |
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
| `python scripts/test_all_agents_validation.py` | Validate operational lifecycle and health telemetry for all 70 agents. |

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
The fleet monitor displays live operational status across all **70** specialized agents—including Executive, Interface, Pod Managers, Language Specialists, Expanded Specialties, Read-Only Pod E Legacy Analysts, and Audit QC workers—with real-time heartbeat status, round-trip latency, and host resource utilization.

<p align="center">
  <img src="docs/screenshots/07-agents.png" alt="70 Specialist Agent Fleet Telemetry and Status Grid" width="850">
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
6. **Agents** (`/agents`): the 70-agent roster; synthesized agents are labelled as such and show work only for missions that are actually moving.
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
Once approved, the **Audit Worker (`AGENT-13` through `AGENT-70-MAINFRAME`)** finalizes the mission:

- **Immutable Evidence Packaging**: All artifacts, SOW contracts, test execution outputs, and inter-agent messages are packaged into a timestamped evidence bundle.
- **Cryptographic Provenance**: Every deliverable is hashed with SHA-256 and recorded into the local audit ledger and S3/SeaweedFS Object Lock storage.
- **Clean Project Workspace**: The complete source code, configuration files, and runnable tests are placed into the designated output folder, ready for immediate developer use.

---

## Documentation Index & License

### Documentation & Specifications
- **Step-by-Step Setup Suite (From GitHub Clone)**: [`docs/setup/README.md`](docs/setup/README.md)
- **Full Documentation Index**: [`docs/DOCUMENTATION_INDEX.md`](docs/DOCUMENTATION_INDEX.md)
- **Architecture Overview**: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md)
- **Mission Flow v2 Lifecycle**: [`docs/MISSION_FLOW_V2.md`](docs/MISSION_FLOW_V2.md)
- **Architectural Decision Records (ADR)**: [`docs/ADR_DESIGN_RECONCILIATION_2026-08-01.md`](docs/ADR_DESIGN_RECONCILIATION_2026-08-01.md)
- **Quality Gates & Coverage Policy**: [`docs/TESTING_QUALITY_GATES.md`](docs/TESTING_QUALITY_GATES.md)
- **Local-First Compliance Guide**: [`docs/LOCAL_FIRST_COMPLIANCE_PLAN.md`](docs/LOCAL_FIRST_COMPLIANCE_PLAN.md)
- **Windows Desktop Installer Guide**: [`docs/ELECTRON_INSTALLER.md`](docs/ELECTRON_INSTALLER.md)
- **Language Maturity Matrix**: [`docs/LANGUAGE_MATURITY.md`](docs/LANGUAGE_MATURITY.md)
- **Release History & Engineering Status**: [`CHANGELOG.md`](CHANGELOG.md), [`docs/CURRENT_TODO.md`](docs/CURRENT_TODO.md), [`docs/HANDOFF_CURRENT.md`](docs/HANDOFF_CURRENT.md), and [`docs/SECURITY_ALERT_REMEDIATION.md`](docs/SECURITY_ALERT_REMEDIATION.md)

### License

theFactory is free and open-source software licensed under the **[MIT License](LICENSE)**.

---

<div align="center">
<sub>Built with precision by the Holy Grail Refinery Team · 2026</sub>
</div>

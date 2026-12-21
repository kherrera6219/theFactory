<div align="center">

# 🏭 theFactory

**Build, change and port software from a reviewed statement of work.**

Import a ZIP or start with a request. Review the scope, choose a model provider and inspect the generated files and test evidence before accepting delivery. The v2.5.0 registry defines 70 roles, 20 target languages, and a governed 500-playbook Knowledge Lake across 33 packs.

[![Release](https://img.shields.io/badge/release-v2.5.0-7c3aed)](CHANGELOG.md)
[![CI](https://github.com/kherrera6219/theFactory/actions/workflows/ci.yml/badge.svg)](https://github.com/kherrera6219/theFactory/actions/workflows/ci.yml)
[![Security](https://github.com/kherrera6219/theFactory/actions/workflows/security.yml/badge.svg)](https://github.com/kherrera6219/theFactory/actions/workflows/security.yml)
[![Coverage](https://img.shields.io/badge/coverage%20gate-80%25%2B-2563eb)](docs/TESTING_QUALITY_GATES.md)
[![Agents](https://img.shields.io/badge/agents-70%20zero--idle-0d9488)](#the-70-agent-fleet--4-tier-model-routing)
[![Languages](https://img.shields.io/badge/languages-20%20verified-0d9488)](docs/LANGUAGE_MATURITY.md)
[![Knowledge Lake](https://img.shields.io/badge/Knowledge%20Lake-500%20playbooks%20%C2%B7%2033%20packs-0284c7)](#governed-knowledge-lake--500-playbook-library)
[![Python](https://img.shields.io/badge/python-3.11%2B-3776ab)](pyproject.toml)
[![Next.js](https://img.shields.io/badge/Next.js-16-000000)](apps/mission-control/package.json)
[![License](https://img.shields.io/badge/license-PolyForm%20Noncommercial%201.0.0-blue)](LICENSE)

**[Engineering handbook](docs/HANDBOOK.md)** · **[Install](docs/engineering-drafts/INSTALL.md)** · **[Run a first mission](docs/engineering-drafts/OPERATE.md)** · **[Troubleshoot](docs/engineering-drafts/TROUBLESHOOTING.md)**

<br/>

**[Quick Start](#quick-start)** · **[Benchmarks](#benchmarks-and-verification)** · **[Knowledge Lake](#governed-knowledge-lake--500-playbook-library)** · **[Architecture](#architecture--execution-pipeline)** · **[70-Agent Fleet](#the-70-agent-fleet--4-tier-model-routing)** · **[20 Languages](#20-languages--sandbox-security)** · **[Mission Control](#mission-control-operator-console)** · **[Docs](#documentation-index)**

<br/>

<img src="docs/screenshots/16-mission-detail.png" alt="theFactory Mission Control showing a delivered C brownfield repair mission with live token ticker, expanded role activation, and honest verification status" width="920">

<sub>Mission Control — Live progress, token &amp; thinking-token telemetry, on-demand expanded roles, and honest verification badges (<code>v2.5.0</code> adds the Knowledge Lake Packs console on <code>/databases</code>).</sub>

</div>

---

## Why theFactory

Most AI coding tools optimize for single-file autocomplete. **theFactory** is engineered as a governed software refinery that turns requirements or legacy repositories into verified, auditable, multi-file deliverables:

- **Contract-first manufacturing** — Scope work in plain language in PM Studio Chat, choose a build tier (**Prototype / MVP**, **Full Working v1**, or **Enterprise-Grade**), and lock an editable Statement of Work (SOW) before a single token is spent on code generation.
- **70-agent organization, zero idle spend** — Work routes deterministically through Pods A–D (execution), Pod E (read-only legacy discovery), and specialized support roles; unselected agents consume zero prompts and zero tokens.
- **Brownfield & legacy modernization ready** — Import ZIP archives, local folders, or Git repos into isolated Git workspaces with preflight readiness checks, AST indexing, baseline preservation tests, and cross-language porting.
- **Isolated tests** — The sandbox runner can execute generated projects in non-root containers with networking disabled. Inspect the reported verification scope for the chosen language and dependencies.
- **Autonomous self-repair & honest verification** — Failed builds diagnose root causes, apply targeted multi-file fixes while retaining strictly error-reducing partial progress, and escalate cleanly to PM Chat with selectable recovery options when human judgment is needed.
- **Deployment choices** — Run the service stack locally with Docker and select a provider. Provider calls can incur charges and transmit selected content. Review [data flows](docs/engineering-drafts/DATA_FLOWS.md) before importing private source.

| Dimension | Typical AI Code Assistant | theFactory `v2.5.0` |
|---|---|---|
| **Workflow** | Ad-hoc prompt → edit loop | 11-phase idempotent state machine (`Mission Flow v2`) + 7-phase Smelt Cycle |
| **Scoping** | Implicit chat context | Pinned, editable SOW feature contract with acceptance criteria & spend cap |
| **Workforce** | One generalist model | 70 specialized roles with 4-tier routing & deterministic on-demand activation |
| **Execution Safety** | Runs on host or privileged VM | Non-root `--network=none`, `--read-only`, `--cap-drop=ALL` via `docker-socket-proxy` |
| **Verification** | Trusts model claims | Vendored offline test suites, incremental wave `tsc` gates, preservation & behavioral equivalence |
| **Auditability** | Ephemeral chat history | Digest-chained PostgreSQL ledger, SeaweedFS artifacts, signed CycloneDX 1.5 SBOM |
| **Deployment** | Cloud IDE lock-in | Windows desktop app, Docker Compose stack, or a separately configured local model endpoint |

---

## Benchmarks and verification

The results below describe specific runs. See [benchmark methodology](docs/engineering-drafts/BENCHMARKS.md) for the distinction between a fixture check, a scored mission and a usable export.

| Benchmark / Gate | Recorded result or scope | Evidence |
|---|---|---|
| **20-Language Live Specialist Validation** | **`20/20`** languages `COMPLETE` with contract-oracle equivalence `PASS` | [`docs/LANGUAGE_MATURITY.md`](docs/LANGUAGE_MATURITY.md) |
| **Brownfield modernization** | **`7/7`** honest live passes (`2026-12-21`, incl. `12/12` Go port equivalence and `7/7` Express/Node `npm` provisioning). | [Dated scorecard](docs/evidence/brownfield_benchmark_2026-12-21.json) |
| **Complex multi-file regression** | The 58-file TypeScript/Phaser fixture preserves a prior blocked mission for regression testing. | [Fixture and limitations](tests/fixtures/sovereigns_61de505c/README.md) |
| **Automated Test & Coverage Gates** | **`2,916`** Python tests (`86.1%` line / `73.0%` branch, **`29/29`** critical-module gates) + **`307+`** Mission Control Vitest + Playwright & Electron E2E + Lighthouse CI | [`docs/TESTING_QUALITY_GATES.md`](docs/TESTING_QUALITY_GATES.md) |
| **Release checks** | Review the candidate evidence for tests, packaging, recovery and delivery. | [Acceptance worksheet](docs/engineering-drafts/QUALIFICATION.md) |

> [!NOTE]
> A recorded score is only as broad as the checks performed. Review missing dependencies, skipped work and reported failures alongside each result.

---

## Quick Start

### Option A — Windows Desktop App (Recommended)

1. Start Docker Desktop with Linux containers. Use a trusted installer for the intended release or follow the [Windows build guide](docs/setup/06-windows-desktop-build-and-install.md).
2. For v2.5.0, run `theFactory-MissionControl-Setup-2.5.0.exe`. Complete first-run setup with an approved provider key.
3. In **Settings**, verify the provider and any slot overrides. Open **Chat** and follow the [first mission example](docs/engineering-drafts/OPERATE.md#first-mission).

> [!TIP]
> See [`docs/ELECTRON_INSTALLER.md`](docs/ELECTRON_INSTALLER.md) for installer options, certificate preservation, and upgrade behavior.

### Option B — Docker Compose Stack (From Source)

For a fresh checkout, follow [prerequisites](docs/setup/01-prerequisites-and-clone.md) and [secret initialization](docs/setup/02-environment-and-secrets.md) before starting services. The Bash example assumes Docker, Make and a supported Python installation.

```bash
# 1. Clone and configure environment
git clone https://github.com/kherrera6219/theFactory.git
cd theFactory
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt -r services/api-gateway/requirements.txt -r services/orchestrator/requirements.txt
cp -n .env.example .env
```

Complete [environment setup](docs/setup/02-environment-and-secrets.md) now. Replace placeholders and choose the provider before continuing. Stop if validation fails. The Make targets include certificate and image preparation.

```bash
python scripts/check_env.py

# 2. Launch in condensed mode (default: shared pod workers, lower RAM)
make up-condensed
# Or full dedicated mode (isolated per-language worker containers):
# make up-full-dedicated
```

Open **[http://localhost:3100](http://localhost:3100)** once containers report healthy.

---

## Governed Knowledge Lake & 500-Playbook Library

theFactory `v2.5.0` ships an additive, immutable **Knowledge Lake Pack** system (`V015_knowledge_packs.sql`) alongside the existing `mission_knowledge` store. All **500 curated engineering playbooks** live inside the repository across **33 versioned packs** (`phase-01`–`phase-33`) and follow a strict local-first review workflow before agents can retrieve them.

| Series | Packs | Focus | Playbooks |
|---|---:|---|---:|
| **V1 · Core Foundations** | `phase-01`–`phase-07` | Planning, build reliability, vector retrieval & caching, legacy modernization, enterprise security/compliance, UX/game dev, specialist languages | `96` |
| **V2 · Operations, Legacy & Governance** | `phase-08`–`phase-18` | Expanded operational, migration, equivalence, cutover, integration, governance, and orchestration guides | `154` |
| **V3 · Enterprise Engineering** | `phase-19`–`phase-33` | Architecture patterns, frameworks/SDKs, DB optimization, enterprise apps (ERP/CRM/multitenancy), cybersecurity, NIST/FedRAMP/STIGs, COBOL/Fortran modernization, cloud/networking, UI/UX, game dev, mobile, performance, AI orchestration, PM/BA, enterprise docs | `250` |
| **Total Catalog** | **`33` packs** | Full-lifecycle engineering guidance across all 70 roles | **`500`** |

- **Governed publication lifecycle:** `preview` (offline, 0 DB writes, `$0.00`) → `stage` draft → `approve` exact SHA-256 digest → `publish` with optimistic generation locking, plus `rollback` and instant `revoke` (bumps `auth_epoch` and flags pinned mission snapshots).
- **Active codegen & repair injection:** PM intake and CEO delegation pin an immutable `knowledge_snapshot` prior to `FETCH`, injecting complete playbooks into specialist codegen (`stable_prefix` / `systemInstruction`) and autonomous QC/security repair prompts without mid-document clipping.
- **Durable multi-store mirroring & chunked full-text search:** Heading-aware Markdown chunking feeds PostgreSQL `search_tsv` GIN full-text search alongside Qdrant, Milvus, Neo4j, and Sigma mirrors. Background workers claim jobs atomically with `FOR UPDATE SKIP LOCKED` (`state='leased'`), reclaim expired leases, reuse precomputed `gemini-embedding-2` vectors via `EmbeddingReuseCache` across Qdrant and Milvus, and verify read-back before marking jobs `verified`.
- **Hybrid failover & custom `.zip` pack uploads:** Retrieval serves through `ScopedResultCache` with Qdrant → Milvus → PostgreSQL RRF fallback (and configurable `KNOWLEDGE_LAKE_KEYWORD_SCAN_LIMIT`, default `2000`, for legacy keyword fallback). Upload custom `.zip` packs directly from **Mission Control → `/databases`** (`POST /v1/knowledge-packs/upload`) into the persistent `knowledge-packs-data` volume, and manage scope (`organization` / `project`), owner, preview diffs, revisions, mirror jobs, and test queries in one console.

Browse all 500 playbooks in [`docs/knowledge/README.md`](docs/knowledge/README.md) or inspect the architecture in [`knowledge/INGESTION_DESIGN.md`](knowledge/INGESTION_DESIGN.md).

---

## Architecture & Execution Pipeline

theFactory is a modular microservice monorepo connected by typed Redis Streams, isolated execution sandboxes, and a 6-store persistence plane:

```mermaid
flowchart TD
    subgraph INTAKE["1. Intake & Identity Boundary"]
        User["Operator / Engineer"] --> MC["Mission Control\n(Next.js 16 / Electron)"]
        MC --> GW["API Gateway (FastAPI :8100)"]
        GW --> Guard["PII Guard · OWASP LLM01 · Origin Guard"]
        Guard --> Auth["Zero-Trust OIDC & mTLS"]
    end

    subgraph ORCHESTRATION["2. Orchestration & 6-Store Data Plane"]
        Auth --> ORCH["Orchestrator\n(Mission Flow v2 :8001)"]
        ORCH --> PB["Protocol Bus MCP (:8102)\nRedis Streams (α, β, δ, σ, ω, ρ)"]
        ORCH --> Data["PostgreSQL · Redis · Qdrant + Milvus RRF\nNeo4j · SeaweedFS"]
    end

    subgraph PODS["3. Paradigm Pods & Specialist Ring"]
        PB --> PodA["Pod A — Dynamic\nPython · JS · TS · Ruby · PHP"]
        PB --> PodB["Pod B — Systems\nC · C++ · Rust · Go · Zig"]
        PB --> PodC["Pod C — Enterprise\nJava · C# · Scala · Kotlin"]
        PB --> PodD["Pod D — Math & Functional\nR · MATLAB · Julia · Mathematica · Haskell · OCaml"]
        PB --> PodE["Pod E — Legacy Discovery (Read-Only)\nCOBOL · Fortran · VB · Pascal · RPG · ASM · Ada · JCL"]
    end

    subgraph SANDBOX["4. Hardened Sandbox Boundary"]
        PodA & PodB & PodC & PodD --> SR["Sandbox Runner + Dep Provisioner"]
        SR --> Proxy["Docker Socket Proxy"]
        Proxy --> Box["Offline Containers\n--user=65534 · --network=none · --read-only"]
        Box --> QC["Runtime QC · Incremental tsc · Equivalence"]
    end

    subgraph DELIVERY["5. Attestation & Delivery"]
        QC --> AW["Audit Worker & Pod Audits"]
        AW --> Ledger["Digest-Chained Ledger · SeaweedFS\nSigned CycloneDX 1.5 SBOM · ZIP / Patch"]
    end
```

### The 7-Phase Smelt Cycle

| Phase | What Happens |
|---|---|
| **1. INTAKE** | `AGENT-01-PM` screens input (PII Guard + prompt-injection checks), clarifies ambiguities with recommended defaults, and locks a binding SOW feature contract. |
| **2. FETCH** | Hybrid **Reciprocal Rank Fusion (RRF)** retrieves domain standards, lessons learned, and library idioms from Qdrant/Milvus + PostgreSQL full-text search. |
| **3. SMELT** | The target Pod Manager routes work to the language specialist; heavy multi-file slices execute directly in parallel DAG waves with verbatim contract propagation. |
| **4. GATING** | Native AST parsers and toolchain validators verify syntax and modularity before commit; incremental TypeScript wave gates emit explicit `PASS`/`FAIL`/`BLOCKED`/`NOT_EXECUTED` verdicts. |
| **5. FUSION** | Outputs merge into an isolated Git-backed workspace with offline dependency provisioning (`/deps`) and baseline file preservation guarantees. |
| **6. SQUEEZE** | Hardened offline Docker sandboxes run vendored test suites, browser smoke + visual/audio QC, security audits, and contract-oracle behavioral equivalence. Defects trigger targeted multi-turn self-repair. |
| **7. DELIVERY** | Audit verification signs the evidence manifest, archives screenshots/bundles in SeaweedFS, writes the digest-chained audit ledger, and delivers `.zip`, `.patch`, and signed CycloneDX 1.5 SBOM exports. |

### The Six Redis Protocol Lanes

Every message conforms to `schemas/event.envelope.schema.json` and propagates W3C OpenTelemetry trace headers (`traceparent`, `tracestate`):

| Lane | Channel | Responsibility |
|:---:|---|---|
| **Alpha (α)** | `protocol.alpha.directive` | Executive commands, state transitions, SOW approvals, pause/cancel directives. |
| **Beta (β)** | `protocol.beta.production` | Code synthesis slices, AST/Refined-IR payloads, build manifests, worker hand-offs. |
| **Delta (δ)** | `protocol.delta.audit` | Isolated Pod Audit verdicts, Audit Worker signatures, verification hashes, compliance gates. |
| **Sigma (σ)** | `protocol.sigma.knowledge` | Knowledge Lake RRF queries, repair lessons, dual-mirrored vector updates. |
| **Omega (ω)** | `protocol.omega.user` | SSE live progress, active agent telemetry, token ticker, operator alerts. |
| **Rho (ρ)** | `protocol.rho.traffic` | Adaptive concurrency throttling, rate-limit backoff, circuit breakers, DLQ signals. |

### 6-Store Data Plane (All Always-On)

`PostgreSQL` (source of truth + digest-chained audit ledger) · `Redis` (6-lane Protocol Bus) · `Qdrant` + mirrored `Milvus` (hybrid RRF vector search with failover) · `Neo4j` (returning-project mission graph) · `SeaweedFS` (S3-compatible artifacts & visual QC screenshots).

---

## The 70-Agent Fleet & 4-Tier Model Routing

The [role directory](docs/engineering-drafts/ROLES.md) covers 70 registered roles. Roles 44–70 also declare explicit `RoleContract` metadata. [Activation](docs/engineering-drafts/ACTIVATION.md) depends on scope, settings and available evidence. The table summarizes the repository presets. Check provider availability and the effective model for each call.

| Tier | Role Profile | Count | Gemini 4 (Default) | OpenAI (Optional) | Anthropic (Optional) |
|---|---|:---:|---|---|---|
| **T1 — Flagship** | Executive, Security, Compliance, RQCA, Design, Architect, Migration, Review, Privacy, Validator, Pod E Mgr/Audit, Assembly | `13` | `gemini-4-carbon` | `gpt-6.3-astra` | `claude-fable-5-2` |
| **T2 — Advanced** | PM, Tester, DepAbs, Audio, Pods A–D Mgrs, 19 Lang Specialists, DB/Perf/Net/SRE/Game, Legacy Analysts | `38` | `gemini-4-neon` | `gpt-6.2-sol` | `claude-opus-5-5` |
| **T3 — Production** | Platform, Accessibility, Localization, Mobile, Integration, VB, Pascal | `7` | `gemini-4-helium` | `gpt-6.1-terra` | `claude-sonnet-5-5` |
| **T4 — Economy** | 4 Pod Audits, Broker, Accountant, IS, VC, HW, Deploy, TestData, Documentation | `12` | `gemini-4-hydrogen` | `gpt-6-luna` | `claude-haiku-5-5` |

> **Local inference** requires a model endpoint reachable from the calling service. Verify the effective provider and separate embedding, research, update and dependency settings before making an offline claim. See [configuration](docs/engineering-drafts/CONFIGURATION.md).

<details>
<summary><b>Inspect the full 70-agent organization (Pods A–E &amp; Support Ring)</b></summary>

```text
├── Executive & Interface (2)
│   ├── AGENT-01-PM              Product Manager (Intake, SOW Contract, Build Tier)
│   └── AGENT-02-CEO             Chief Executive (Planning, DAG Decomposition, Allocations)
├── Pod Managers (4)
│   └── AGENT-12-PODA-MGR · 18-PODB-MGR · 24-PODC-MGR · 30-PODD-MGR
├── Pod Audits (4 — isolated Delta verdicts, auto-escalate complex findings to T1)
│   └── AGENT-13-PODA-AUDIT · 19-PODB-AUDIT · 25-PODC-AUDIT · 31-PODD-AUDIT
├── Support Ring & Expanded Specialties (31)
│   ├── Core Ring (14):          03-BROKER · 04-ACCOUNTANT · 05-SECURITY · 06-IS · 07-VC
│   │                            08-COMPLIANCE · 09-HW · 10-TESTER · 11-DEPLOY · 39-DEPABS
│   │                            40-TESTDATA · 41-RQCA · 42-DESIGNER · 43-AUDIO
│   ├── Architecture/Verify (2): 44-ARCHITECT · 60-VALIDATOR (evidence-bound matrix)
│   ├── Modernization/Ops (8):   45-DATABASE · 46-MIGRATION · 47-DATA-MIGRATION · 48-PLATFORM
│   │                            49-PERFORMANCE · 50-REVIEWER · 51-DOCUMENTATION · 55-SRE
│   └── Product Specialties (7): 52-ACCESSIBILITY · 53-LOCALIZATION · 54-NETWORK · 56-PRIVACY
│                                57-GAME · 58-MOBILE · 59-INTEGRATION
├── Language Specialists (19 covering 20 languages)
│   ├── Pod A (Dynamic):         14-PYTHON · 15-JAVASCRIPT (JS/TS) · 16-RUBY · 17-PHP
│   ├── Pod B (Systems):         20-C · 21-CPP · 22-RUST · 23-ZIG · 36-GO
│   ├── Pod C (Enterprise):      26-JAVA · 27-CSHARP · 28-SCALA · 29-KOTLIN
│   └── Pod D (Math/Functional): 32-MATLAB · 33-R · 34-JULIA · 35-MATHEMATICA · 37-HASKELL · 38-OCAML
└── Pod E — Read-Only Legacy Discovery (10; bypasses modern language routing)
    ├── AGENT-61-PODE-MGR        Legacy Discovery Manager
    ├── AGENT-62-PODE-AUDIT      Legacy Traceability Auditor
    └── Analysts (8):            63-COBOL · 64-FORTRAN · 65-VB · 66-PASCAL
                                 67-RPG · 68-ASSEMBLY · 69-ADA · 70-MAINFRAME
```

</details>

---

## 20 Languages & Sandbox Security

Generated code is treated as **hostile by default**. All runtime QC and behavioral equivalence runs share a single hardened invocation in `services/orchestrator/orchestrator/sandbox_exec.py`, proxied through `tecnativa/docker-socket-proxy` so the orchestrator never mounts `/var/run/docker.sock`:

```python
SANDBOX_SECURITY_FLAGS: tuple[str, ...] = (
    "--user=65534:65534",                   # Unprivileged nobody user
    "--pids-limit=256",                     # Fork-bomb cap
    "--ulimit=nofile=1024:2048",            # FD exhaustion cap
    "--ulimit=nproc=512:512",               # Process spawn cap
    "--network=none",                       # Zero network egress
    "--memory-swap=0",                      # No swap thrashing
    "--cpus=1",                             # CPU ceiling
    "--read-only",                          # Immutable root filesystem
    "--tmpfs=/tmp:size=64m,mode=1777,exec", # Ephemeral scratch tmpfs
    "--security-opt=no-new-privileges:true",# Block privilege escalation
    "--cap-drop=ALL",                       # Drop all Linux capabilities
)
```

<details>
<summary><b>View all 20 supported languages &amp; vendored offline test runners</b></summary>

| Pod | Language | Specialist | Vendored Offline Runner | Grounding Standard |
|---|---|---|---|---|
| **Pod A** | Python | `PythonAgent` | `pytest 9.1.1` (hash-pinned) | PEP 8 / PEP 604, Type Hints |
| **Pod A** | JavaScript | `JavascriptAgent` | `vitest 4.1.11` (Node 20 slim) | ECMAScript 2024, Node LTS |
| **Pod A** | TypeScript | `JavascriptAgent` | `vitest 4.1.11` + `tsc 5.9.3` | Strict TypeScript, Zero `any` |
| **Pod A** | Ruby | `RubyAgent` | `minitest` / `rake test` | Idiomatic Ruby 3.x |
| **Pod A** | PHP | `PhpAgent` | `PHPUnit 11.5.39` (phar) | PSR-12, Strict typing |
| **Pod B** | C | `CAgent` | GCC 13 / Clang test runner | MISRA C:2012, Safe memory |
| **Pod B** | C++ | `CppAgent` | GCC 13 / Clang Catch2 runner | Modern C++20, RAII |
| **Pod B** | Rust | `RustAgent` | `cargo test` (Rust 1.78) | Zero unsafe, Clippy clean |
| **Pod B** | Go | `GoAgent` | `go test` (Go 1.22, pre-warmed `GOCACHE`) | Uber Go Style Guide |
| **Pod B** | Zig | `ZigAgent` | `zig test` (pinned Zig 0.13.0) | Explicit allocations |
| **Pod C** | Java | `JavaAgent` | `JUnit 5 Platform 1.11.4` | Java 21 LTS, SOLID |
| **Pod C** | C# | `CsharpAgent` | `.NET 10 LTS` + `xUnit 2.9.3` | Modern C# 13, Async hygiene |
| **Pod C** | Scala | `ScalaAgent` | `ScalaTest 3.2.19` (17-jar BOM) | Scala 3.4.0, Functional purity |
| **Pod C** | Kotlin | `KotlinAgent` | `Kotlin 2.4.20` + `JUnit 5` | Coroutine safety |
| **Pod D** | R | `RAgent` | `testthat` (CRAN snapshot) | Tidyverse, Vectorized |
| **Pod D** | MATLAB | `MatlabAgent` | MATLAB/Octave test harness | Vectorized matrix ops |
| **Pod D** | Julia | `JuliaAgent` | Julia native `Test` | Multiple dispatch, Type stability |
| **Pod D** | Mathematica | `MathematicaAgent` | Mathics3 Wolfram-subset runner | Pure functional transforms |
| **Pod D** | Haskell | `HaskellAgent` | `HUnit` / GHC test runner | Total functions, Strong types |
| **Pod D** | OCaml | `OcamlAgent` | `OUnit2` / Dune test runner | Pattern matching, Functors |

</details>

---

## Mission Control Operator Console

Available as both the standalone Windows desktop app and web console at `http://localhost:3100`. Screenshots below reflect the core Mission Control UI views (captured on `v2.4.0`; `v2.5.0` extends `/databases` with the Knowledge Lake Packs console).

<table>
  <tr>
    <td width="50%">
      <img src="docs/screenshots/02-chat.png" alt="PM Studio Chat and SOW Intake">
      <p align="center"><sub><b>PM Studio Chat</b> (<code>/chat</code>) — Requirements intake, ZIP/folder/Git attach &amp; live SOW editor</sub></p>
    </td>
    <td width="50%">
      <img src="docs/screenshots/17-mission-output.png" alt="Mission Output Code Tree and Requirement Receipts">
      <p align="center"><sub><b>Mission Output</b> (<code>/missions/output</code>) — Multi-file tree, diffs, ZIP/patch/SBOM &amp; Requirement Receipts</sub></p>
    </td>
  </tr>
  <tr>
    <td width="50%">
      <img src="docs/screenshots/07-agents.png" alt="70-Agent Fleet Control Grid">
      <p align="center"><sub><b>70-Agent Fleet</b> (<code>/agents</code>) — Active runtime dependencies, pod filters &amp; live health grid</sub></p>
    </td>
    <td width="50%">
      <img src="docs/screenshots/15-settings.png" alt="Settings and Encrypted API Key Vault">
      <p align="center"><sub><b>Settings &amp; Vault</b> (<code>/settings</code>) — Encrypted API key slots, 4-tier presets &amp; topology controls</sub></p>
    </td>
  </tr>
</table>

<details>
<summary><b>Explore all remaining Mission Control views (9 screenshots + route index)</b></summary>

<br/>

<table>
  <tr>
    <td width="50%"><img src="docs/screenshots/01-home.png" alt="Launch Pad"><p align="center"><sub><b>Home</b> (<code>/</code>) — Health snapshot &amp; Needs Attention</sub></p></td>
    <td width="50%"><img src="docs/screenshots/04-missions.png" alt="Missions"><p align="center"><sub><b>Missions</b> (<code>/missions</code>) — Launch form &amp; active queue</sub></p></td>
  </tr>
  <tr>
    <td width="50%"><img src="docs/screenshots/05-mission-history.png" alt="Mission History"><p align="center"><sub><b>Mission History</b> (<code>/missions/history</code>) — Filters, search &amp; CSV/JSON export</sub></p></td>
    <td width="50%"><img src="docs/screenshots/06-projects.png" alt="Projects"><p align="center"><sub><b>Projects</b> (<code>/projects</code>) — Decisions, accepted versions &amp; audit trail</sub></p></td>
  </tr>
  <tr>
    <td width="50%"><img src="docs/screenshots/09-protocol-bus.png" alt="Protocol Bus"><p align="center"><sub><b>Protocol Bus</b> (<code>/protocol-bus</code>) — 6-lane Redis stream inspector</sub></p></td>
    <td width="50%"><img src="docs/screenshots/10-alerts.png" alt="Alerts"><p align="center"><sub><b>Alerts</b> (<code>/alerts</code>) — Guardrails &amp; blocked-mission links</sub></p></td>
  </tr>
  <tr>
    <td width="50%"><img src="docs/screenshots/11-performance.png" alt="Performance"><p align="center"><sub><b>Performance</b> (<code>/performance</code>) — Delivery rate, latency &amp; spend</sub></p></td>
    <td width="50%"><img src="docs/screenshots/12-databases.png" alt="Databases"><p align="center"><sub><b>Databases</b> (<code>/databases</code>) — 6-store health &amp; row counts</sub></p></td>
  </tr>
  <tr>
    <td width="50%"><img src="docs/screenshots/13-repo-import.png" alt="Repo Import"><p align="center"><sub><b>Repo Import</b> (<code>/repo</code>) — ZIP/folder/Git baseline import</sub></p></td>
    <td width="50%"><img src="docs/screenshots/14-audit-log.png" alt="Audit Log"><p align="center"><sub><b>Audit Log</b> (<code>/audit</code>) — Hash-chained activity log</sub></p></td>
  </tr>
</table>

<sub>Legacy/contextual routes retained off the sidebar: <code>/logicnodes</code> (linked from Mission Detail when LogicNodes exist) and <code>/builder</code>.</sub>

</details>

---

## Enterprise Security, Resilience & Topologies

- **Standardized Local-First Error Handling & Recovery:** Shared [`shared_runtime/http_errors.py`](shared_runtime/http_errors.py) handlers across all **9 FastAPI services** propagate `X-Correlation-Id`, redact recognized `PROVIDER_API_KEY`/PII tokens (`pii_guard.py`), hide stack traces behind `FACTORY-UNEXPECTED-001`, and preserve structured errors through `api-gateway`. Mission Control adds `global-error.tsx`/`error.tsx` boundaries, `GET /api/health`, `504` non-SSE proxy timeouts, normalized network error cards, and Electron renderer/child-process crash recovery alongside `sandbox-browser` desktop packaging.
- **Zero-Trust OIDC & mTLS:** Strict claims (`sub`, `iss`, `aud`, `tenant_id`/`tid`) via `OIDC_STRICT_CLAIMS=true` and optional mutual TLS between `api-gateway`, `orchestrator`, and `sandbox-runner`. See [`.env.enterprise.example`](.env.enterprise.example).
- **Local Console Origin Guard:** [`apps/mission-control/proxy.ts`](apps/mission-control/proxy.ts) rejects DNS-rebound `Host` headers (`421`) and cross-site/foreign-`Origin` requests (`403`). The Windows desktop app enforces a per-launch `MISSION_CONTROL_DESKTOP_TOKEN` (`X-Desktop-Auth`).
- **Signed Artifacts:** Export `git apply`-ready `.patch` diffs, SHA-256 `.zip` bundles, and `ECDSA-P256-SHA256`-signed CycloneDX 1.5 SBOMs bound to the artifact digest.
- **Topology changes** — Preview the intended service set with `python scripts/manage_topology.py --mode dedicated --dry-run`. Record the current project and verify backup coverage before switching. See [operations](docs/engineering-drafts/OPERATIONS.md).

---

<details>
<summary><b>Makefile &amp; Operational CLI Reference</b></summary>

<br/>

| Command | Action |
|---|---|
| `make up-condensed` | Launch stack in condensed mode (shared pod workers). |
| `make up-full-dedicated` | Launch stack in full dedicated mode (isolated agent containers). |
| `make down` | Stop containers while preserving all volumes and databases. |
| `make down-wipe` | Stop stack and wipe all persistent data (explicit destructive wipe). |
| `make validate` | Full pre-merge gate: lint + schemas + pytest + Vitest UI tests. |
| `make test` | Backend pytest suite with 80%+ line and 70%+ branch coverage gates. |
| `make test-ui` | Mission Control `tsc --noEmit` and Vitest suite. |
| `make audit` | 23-dimension production review hygiene & security audit. |
| `make sweep` | Schema, health, readiness, and metrics debug sweep. |
| `make sandbox-images` | Build digest-pinned offline test-runner images for all 20 languages. |
| `python scripts/manage_topology.py --status` | Inspect active topology and container census. |
| `python scripts/preview_knowledge_pack.py --pack knowledge/packs/phase-01` | Offline Knowledge Lake pack validation & diff preview (`0` DB writes, `$0.00`). |
| `python scripts/manage_knowledge_packs.py --help` | Stage, approve, publish, rollback, revoke, and drain Knowledge Lake mirror jobs. |
| `python scripts/validate_documentation.py` | Verify documentation metadata headers, internal links, and diagram sets. |
| `python scripts/run_brownfield_benchmark.py --mode offline` | Validate the 7-project MIT brownfield corpus offline. |
| `python scripts/test_20_languages_verification.py` | Functional verification across all 20 language toolchains. |
| `python scripts/test_all_agents_validation.py` | Validate lifecycle and telemetry across all 70 agents. |

</details>

## Documentation Index

### Structured Documentation Framework

theFactory now uses a **task-oriented, CI-validated documentation framework** designed so operators, evaluators, contributors, and AI agents share a single verified source of truth:

- **[`docs/HANDBOOK.md`](docs/HANDBOOK.md)** — Primary entry point organized by operator task (*"I want to…"*) and a 17-area engineering reference matrix.
- **[`docs/engineering-drafts/`](docs/engineering-drafts/)** — Modular, source-anchored guides covering installation, operation, architecture, 70 roles, routing, data flows, security, benchmarks, configuration, and troubleshooting.
- **[`docs/setup/README.md`](docs/setup/README.md)** — Linear 7-guide onboarding path from fresh clone and secrets through stack verification and Windows packaging.
- **[`docs/knowledge/README.md`](docs/knowledge/README.md)** — Catalog of all 500 Knowledge Lake playbooks across 33 packs sharing one Markdown source with the pack importer.
- **Automated quality gate** — `scripts/validate_documentation.py` runs in CI to validate metadata headers, internal Markdown links, docstring coverage, migration guides, and architecture diagrams.

### Core Guides

| Guide | Description |
|---|---|
| [**Engineering handbook**](docs/HANDBOOK.md) | Choose a task, review architecture, follow a mission or troubleshoot an installation |
| [**`docs/setup/README.md`**](docs/setup/README.md) | Step-by-step setup guide from GitHub clone to first mission |
| [**`docs/knowledge/README.md`**](docs/knowledge/README.md) | Catalog of all 500 curated Knowledge Lake playbooks across 33 packs |
| [**`docs/ARCHITECTURE.md`**](docs/ARCHITECTURE.md) | System architecture, data stores, and service boundaries |
| [**`docs/MISSION_FLOW_V2.md`**](docs/MISSION_FLOW_V2.md) | 11-phase lifecycle state machine & recovery semantics |
| [**`docs/LANGUAGE_MATURITY.md`**](docs/LANGUAGE_MATURITY.md) | 20-language live verification & maturity scorecard |
| [**`docs/ADR_DESIGN_RECONCILIATION_2026-08-01.md`**](docs/ADR_DESIGN_RECONCILIATION_2026-08-01.md) | Governing architecture decision records (ADR) |
| [**`docs/TESTING_QUALITY_GATES.md`**](docs/TESTING_QUALITY_GATES.md) | Test suites, coverage thresholds, and CI gates |
| [**`docs/ELECTRON_INSTALLER.md`**](docs/ELECTRON_INSTALLER.md) | Windows desktop app packaging, TLS certs & upgrade guide |
| [**`docs/DOCUMENTATION_INDEX.md`**](docs/DOCUMENTATION_INDEX.md) | Complete index of specs, runbooks, and evidence reports |
| [**`CHANGELOG.md`**](CHANGELOG.md) | Release notes through `v2.5.0` |

---

## License

theFactory is **source-available** under the [PolyForm Noncommercial License 1.0.0](LICENSE). Public inspection, noncommercial use, modification, and distribution are welcome within the license terms. Uses outside those permissions require a separate written license from the copyright holder.

For commercial evaluation, licensing, enterprise integration, OEM or partnership inquiries, contact [Kevin Herrera](mailto:kherrera3250@gmail.com). See the [licensing strategy](docs/LICENSE_STRATEGY.md) for scope, permitted organizations, and earlier releases. Third-party components retain their own licenses.

<div align="center">
<sub>Built by the Holy Grail Refinery Team · 2026</sub>
</div>

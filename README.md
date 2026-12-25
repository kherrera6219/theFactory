<div align="center">

# theFactory

**Build, change and port software from a reviewed statement of work.**

Start with a request or import an existing repository. Agree on the scope, choose a provider and inspect the proposed changes and test evidence before accepting delivery.

[![Release](https://img.shields.io/badge/release-v2.7.0-7c3aed)](CHANGELOG.md)
[![CI](https://github.com/kherrera6219/theFactory/actions/workflows/ci.yml/badge.svg)](https://github.com/kherrera6219/theFactory/actions/workflows/ci.yml)
[![Security](https://github.com/kherrera6219/theFactory/actions/workflows/security.yml/badge.svg)](https://github.com/kherrera6219/theFactory/actions/workflows/security.yml)
[![Coverage](https://img.shields.io/badge/coverage%20gate-80%25%2B-2563eb)](docs/TESTING_QUALITY_GATES.md)
[![Agents](https://img.shields.io/badge/agents-70%20roles-0d9488)](#the-70-agent-fleet--4-tier-model-routing)
[![Languages](https://img.shields.io/badge/languages-20%20targets-0d9488)](docs/LANGUAGE_MATURITY.md)
[![Knowledge Lake](https://img.shields.io/badge/Knowledge%20Lake-500%20playbooks%20%C2%B7%2033%20draft%20packs-0284c7)](#governed-knowledge-lake--500-playbook-library)
[![Python](https://img.shields.io/badge/python-3.11%2B-3776ab)](pyproject.toml)
[![Next.js](https://img.shields.io/badge/Next.js-16-000000)](apps/mission-control/package.json)
[![License](https://img.shields.io/badge/license-PolyForm%20Noncommercial%201.0.0-blue)](LICENSE)

**[Download Windows Installer (v2.7.0)](https://github.com/kherrera6219/theFactory/releases/latest)** · **[Master index](docs/MASTER_INDEX.md)** · **[Install](docs/setup/README.md)** · **[First mission](docs/user/GETTING_STARTED.md)** · **[Implementation status](docs/IMPLEMENTATION_STATUS.md)**

**[Quick Start](#quick-start)** · **[Benchmarks](#benchmarks-and-verification)** · **[Knowledge Lake](#governed-knowledge-lake--500-playbook-library)** · **[Architecture](#architecture--execution-pipeline)** · **[70 roles](#the-70-agent-fleet--4-tier-model-routing)** · **[20 Languages](#20-languages--sandbox-security)** · **[Mission Control](#mission-control-operator-console)** · **[Docs](#documentation-index)**

<br/>

<img src="docs/screenshots/16-mission-detail.png" alt="theFactory Mission Control showing a delivered C brownfield repair mission with live token ticker, expanded role activation, and honest verification status" width="920">

<sub>Mission Control displays the mission state, checks and delivery evidence. Screenshots show v2.4.0.</sub>

</div>

## Why theFactory

Use theFactory when a reviewer needs to see what changed, which checks ran and what still needs a decision.

| Goal | Start here | Review before accepting |
|---|---|---|
| Build a new application | Open **Chat**, specify the target language and choose Prototype / MVP, Full Working v1 or Enterprise-Grade. | Review the statement of work (SOW), acceptance criteria, spend estimate and cap. Build tiers select workflows. They carry no compliance certification. |
| Repair or extend an existing application | Open **Repository Intake**, select the source and review the proposed file scope. | Compare the patch with the Git baseline. Identify which baseline tests passed and whether those tests still pass. |
| Port software | Identify the source language, target and representative inputs. | Check whether both implementations actually ran. A test against expected answers and a direct comparison of two programs answer different questions. |
| Resolve a blocked mission | Inspect the last gate and any attempted repairs in Mission Detail. | Look for missing dependencies, an unresolved requirement, a failed check or a budget decision before resuming. |

The Windows desktop app manages a local Docker stack. Selected source, attachments and prompts can leave the machine when using remote services. Model calls and embeddings can incur charges, including during planning. Review the [data flows](docs/engineering-drafts/DATA_FLOWS.md) before importing sensitive code.

## Benchmarks and verification

| Evidence | What the records show |
|---|---|
| [Specialist runs and reruns](docs/IMPLEMENTATION_STATUS.md#current-proof-points) | All 20 target languages eventually passed the integer-sum contract oracle. Of those, 11 also recorded runtime test `PASS`. Nine recorded `DRY_RUN` with `started_only` scope on the oracle-passing run. |
| [Brownfield scorecard, 2026-12-21](docs/evidence/brownfield_benchmark_2026-12-21.json) | The live evaluator counted 7/7 fixture passes. Six missions were `COMPLETE` and one was `VERIFIED` at capture. |
| [Complex multi-file regression](tests/fixtures/sovereigns_61de505c/README.md) | A blocked 58-file TypeScript/Phaser mission supplies a regression fixture. Successful fixture checks alone cannot establish playability. |
| [Quality gates](docs/TESTING_QUALITY_GATES.md) | Coverage thresholds and test procedures define what to check. Review results tied to the commit you intend to deploy. |

Treat `ADVISORY`, `DRY_RUN`, `SKIPPED` and `NOT_EXECUTED` separately from `PASS`. A successful check applies to the named files, inputs and environment.

## Quick Start

### Option A — Windows Desktop App (Recommended)

1. Start Docker Desktop with Linux containers. Download `theFactory-MissionControl-Setup-2.7.0.exe` (and `SHA256SUMS.txt` to verify integrity) from [GitHub Releases (v2.7.0)](https://github.com/kherrera6219/theFactory/releases/latest), or build from source with the [Windows build guide](docs/setup/06-windows-desktop-build-and-install.md).
2. Run `theFactory-MissionControl-Setup-2.7.0.exe` and complete first-run setup with an approved provider key. Because this build is not Authenticode-signed, Windows SmartScreen may show **More info → Run anyway**; verify the SHA-256 checksum against `SHA256SUMS.txt` first.
3. In **Settings**, verify the provider and any slot overrides. Open **Chat** and follow the [first mission example](docs/user/GETTING_STARTED.md).
4. **Uninstalling:** Use the **Uninstall theFactory Mission Control** shortcut on your Desktop, run `Uninstall theFactory Mission Control.exe` in the install folder, or open Windows **Settings → Apps → Installed apps** (with an option to keep or remove your local app data and vault).

> [!TIP]
> See [`docs/ELECTRON_INSTALLER.md`](docs/ELECTRON_INSTALLER.md) for installer options, certificate preservation, and upgrade behavior.

### Option B - Docker Compose Stack (From Source)

1. Follow [prerequisites and clone](docs/setup/01-prerequisites-and-clone.md), [environment and secrets](docs/setup/02-environment-and-secrets.md) and [TLS and sandbox image setup](docs/setup/03-tls-certificates-and-sandbox-images.md).
2. Choose **one** topology. The base Compose file and desktop use shared workers. With the repository Makefile, `make up-condensed` selects those shared workers, while `make up` and `make up-full-dedicated` select the dedicated overlay. These Make targets call PowerShell for TLS setup.
3. [Verify the stack](docs/setup/04-launch-and-verify-stack.md) before opening [Mission Control](http://localhost:3100). A successful console response alone cannot establish backend readiness.

## Governed Knowledge Lake & 500-Playbook Library

The [repository inventory](docs/knowledge/README.md) contains **500 playbooks across 33 draft packs**. The count describes files in this checkout. Check publication records in **Databases** to determine what a deployment can retrieve.

| Series | Packs | Focus | Playbooks |
|---|---:|---|---:|
| **V1 · Core Foundations** | `phase-01`–`phase-07` | Planning, build reliability, vector retrieval & caching, legacy modernization, enterprise security/compliance, UX/game dev, specialist languages | `96` |
| **V2 · Operations, Legacy & Governance** | `phase-08`–`phase-18` | Expanded operational, migration, equivalence, cutover, integration, governance, and orchestration guides | `154` |
| **V3 · Enterprise Engineering** | `phase-19`–`phase-33` | Architecture patterns, frameworks/SDKs, DB optimization, enterprise apps (ERP/CRM/multitenancy), cybersecurity, NIST/FedRAMP/STIGs, COBOL/Fortran modernization, cloud/networking, UI/UX, game dev, mobile, performance, AI orchestration, PM/BA, enterprise docs | `250` |
| **Total catalog** | **33 draft packs** | Source material for review | **500** |

Preview a pack locally with `python scripts/preview_knowledge_pack.py --pack knowledge/packs/phase-01`. Staging, approval, publication and mirror jobs are separate operations. Use the [pack API](services/orchestrator/orchestrator/routes/knowledge_packs.py) or inspect `python scripts/manage_knowledge_packs.py --help` for operator actions.

[Planning retrieval](services/orchestrator/orchestrator/knowledge_pack_planning.py) uses a snapshot and a context budget. A playbook may be included, summarized or omitted. A failed optional lookup can return no context. Online research requires its own configuration.

## Architecture & Execution Pipeline

```mermaid
flowchart LR
    UI["Mission Control"] --> API["API gateway"]
    API --> ORCH["Orchestrator"]
    ORCH --> ROUTE["Selected specialist"]
    ORCH --> QC["Sandbox runner"]
    ORCH --> DATA["Mission records and artifacts"]
```

### The 7-Phase Smelt Cycle

The Smelt Cycle is a product overview. Its seven labels (intake, fetch, smelt, gating, fusion, squeeze and delivery) summarize work that can overlap or repeat. For progress, recovery and integration, use the [Mission Flow v2 reference](docs/MISSION_FLOW_V2.md) and [state transitions](services/orchestrator/orchestrator/mission_flow_v2/transitions.py).

### The Six Redis Protocol Lanes

The Protocol Bus carries Alpha, Beta, Delta, Sigma, Omega and Rho messages. Mission intake and persisted state changes have their own streams. Follow [protocol envelopes](docs/PROTOCOL_ENVELOPES.md) for the producers, consumers, message identifiers and routing rules.

### 6-Store Data Plane

The [base stack](deploy/docker-compose.yaml) includes PostgreSQL for durable records, Redis for streams, Qdrant and Milvus for vector retrieval, Neo4j for graph data and SeaweedFS for object storage. Check the [architecture guide](docs/ARCHITECTURE.md) and effective configuration before relying on a particular store or mirror.

## The 70-Agent Fleet & 4-Tier Model Routing

The [registry](services/orchestrator/orchestrator/agent_registry.py) defines **70 roles**. A mission selects one target-language specialist. Independent slices may run concurrently under that assignment. Roles can share workers and the orchestrator can synthesize heartbeats. Use mission events and model-call records to identify actual work and spend.

| Responsibility | Roles | Scope |
|---|---:|---|
| Executive and interface | 2 | Intake and planning |
| Pod managers and auditors A–D | 8 | Assignment and review |
| Language specialists A–D | 19 | 20 target languages, with JavaScript and TypeScript sharing one specialist |
| Support and expanded specialties | 31 | Testing, design, security, migration and other work selected by mission scope |
| Pod E | 10 | Read-only legacy discovery, including a manager, auditor and eight analysts |

The four model tiers are routing presets. Provider availability and per-slot overrides determine the effective selection. See the [role directory](docs/engineering-drafts/ROLES.md) and [routing guide](docs/engineering-drafts/ROUTING.md) for details.

## 20 Languages & Sandbox Security

Consult the [language maturity matrix](docs/LANGUAGE_MATURITY.md) for per-language extraction, dependency caches, test runners and comparison methods. The [sandbox execution policy](services/orchestrator/orchestrator/sandbox_exec.py) restricts generated-code runs, including a non-root user, disabled container networking and a read-only root filesystem. Dependency provisioning and provider calls are separate operations. Verify the actual runner, verdict and scope in the mission record.

## Mission Control Operator Console

Available as both the Windows desktop app and the Compose web console at `http://localhost:3100`. Screenshots below reflect the core Mission Control UI views (captured on `v2.4.0`; `v2.5.0` added the Knowledge Lake Packs console on `/databases`; `v2.6.0` added the **Gap & Live Error Sweep** scorecard, opt-in **Live App Preview** with runtime console drawer alongside **Open Folder** on `/missions/output`, and automatic prior-workspace resume in **Chat**; `v2.7.0` adds Electron OS `safeStorage`/DPAPI vault-key protection & strict URL/scheme containment, full baseline CSP, OWASP LLM/agentic adversarial safety, `@sha256:` digest-pinned Compose with explicit memory caps across all 6 always-on databases + sandbox seccomp/runtime + SLSA provenance, 53-file CI `mypy` + expanded Ruff error-handling rules + WCAG 2.1 AA `@axe-core/playwright` E2E + opt-in release update checker, bounded Mission Control upstream API timeouts, styled CSS live preview, slim ~191 MB Windows installer, and 14 decomposed backend/frontend monoliths behind dynamic façades).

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
      <img src="docs/screenshots/07-agents.png" alt="Agent roles Control Grid">
      <p align="center"><sub><b>Agent roles</b> (<code>/agents</code>) — Active runtime dependencies, pod filters &amp; live health grid</sub></p>
    </td>
    <td width="50%">
      <img src="docs/screenshots/15-settings.png" alt="Settings and Encrypted API Key Vault">
      <p align="center"><sub><b>Settings &amp; Vault</b> (<code>/settings</code>) — Provider slots, 4-tier presets &amp; topology controls</sub></p>
    </td>
  </tr>
</table>

<details>
<summary><b>Explore all remaining Mission Control views (10 screenshots + route index)</b></summary>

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

## Enterprise Security, Resilience & Topologies

- **Identity and network access.** The base Compose defaults include API-key gateway authentication and a local operator session bypass. Review [Mission Control origin checks](apps/mission-control/proxy.ts) and disable the bypass before configuring shared access. Validate identity, transport and tenant controls in your deployment.
- **Artifact verification.** Inspect the [exporter](services/orchestrator/orchestrator/deploy_exporter.py) and the exported software bill of materials (SBOM). Signing failures can produce an unsigned export. Require and verify the signature against your trusted key if your policy calls for signed artifacts. CI signing of release files is a separate process.
- **Deployment readiness.** Check the [operations runbook](docs/OPERATIONS_RUNBOOK.md), [recovery playbook](docs/DEPLOYMENT_DR_PLAYBOOK.md) and [release gate](docs/RELEASE_TRUST_PROMOTION_GATE.md). Retain evidence from your environment and the precise revision evaluated.

<details>
<summary>Source checkout commands</summary>

Run the following from the repository root after completing setup. Check the [Makefile](Makefile) for prerequisites and platform requirements.

| Command | Action |
|---|---|
| `make up-condensed` | Build and start the shared-worker stack. |
| `make up-full-dedicated` | Build and start the dedicated services listed in the Makefile. |
| `python scripts/manage_topology.py --status` | Inspect the selected topology and running containers. |
| `make sandbox-images` | Build the vendored test runners and browser image. |
| `python scripts/export_openapi.py --check` | Identify differences between the gateway and orchestrator APIs and their checked-in specifications. |
| `python scripts/validate_documentation.py` | Check documentation metadata, links and diagram sets. |
| `python scripts/run_brownfield_benchmark.py --mode offline` | Check fixture integrity without submitting live missions. |
| `make audit` | Run the repository production review checks. |

Run integration tests only against a dedicated test environment. A configured live stack can launch real missions and incur provider charges.

</details>

## Documentation Index

Start with the **[numbered master index](docs/MASTER_INDEX.md)** for document identifiers and revisions. The [handbook](docs/HANDBOOK.md) provides task-based navigation. The [implementation status](docs/IMPLEMENTATION_STATUS.md) distinguishes implemented capabilities, measured results and open release checks.

| Task | Reference |
|---|---|
| Run a mission | [Operator guide](docs/user/OPERATOR_GUIDE.md) |
| Contribute or verify changes | [Development guide](docs/engineering-drafts/DEVELOP.md) and [quality gates](docs/TESTING_QUALITY_GATES.md) |
| Understand a design decision | [Design reconciliation](docs/ADR_DESIGN_RECONCILIATION_2026-08-01.md) |
| Review release changes | [Changelog](CHANGELOG.md) |

## License

theFactory is **source-available** under the [PolyForm Noncommercial License 1.0.0](LICENSE). Public inspection, noncommercial use, modification, and distribution are welcome within the license terms. Uses outside those permissions require a separate written license from the copyright holder.

For commercial evaluation, licensing, enterprise integration, OEM or partnership inquiries, contact [Kevin Herrera](mailto:kherrera3250@gmail.com). See the [licensing strategy](docs/LICENSE_STRATEGY.md) for scope, permitted organizations, and earlier releases. Third-party components retain their own licenses.

<div align="center">
<sub>Built by the Holy Grail Refinery Team · 2026</sub>
</div>

# theFactory Enterprise Setup Guide

Document version: 2026.12.21
Last updated: 2026-12-21
Status: Canonical  
Audience: Operators, DevOps engineers, application developers, and security reviewers

[Document ID TF-02-001](../MASTER_INDEX.md#section-02)

Welcome to the official end-to-end setup guide for **theFactory (Holy Grail Refinery)** — starting from the moment you clone or pull the repository from GitHub (`git clone https://github.com/kherrera6219/theFactory.git`).

Choose one deployment. The desktop app can reuse a gateway already serving its configured address. For an independent installation test, use a clean host or confirm the ports are free before launch. This guide tracks the reviewed v2.5.0 source. Clean-machine qualification is recorded separately in the [acceptance worksheet](../engineering-drafts/QUALIFICATION.md).

---

## Choose Your Deployment Track

| Track | Topology / Packaging | Agents & Execution | Recommended Use Case | Planning estimates |
|---|---|---|---|---|
| **Track A: Docker Condensed Stack** *(Recommended Default)* | `deploy/docker-compose.yaml` (`TOPOLOGY_MODE=condensed`) | 1 shared Pod Worker per paradigm (`Pod A/B/C/D`), synthesized ring heartbeats, full data plane & sandbox runner | Local engineering, live evaluation, CI/staging, single-workstation manufacturing | 16 GB RAM (32 GB recommended), 8 CPU cores, 40 GB disk |
| **Track B: Windows Desktop App** | Electron 42 + NSIS Installer (`theFactory-MissionControl-Setup-2.5.0.exe`) | Bundled Mission Control + automatic `backend.env` secret generation + tray orchestration over Docker Desktop | End-user / operator workstation on Windows 10/11 | Windows 10/11 x64, 16 GB RAM, Docker Desktop (WSL 2) |
| **Track C: Full-Dedicated Agent Fleet** | `deploy/docker-compose.yaml` + `deploy/docker-compose.full-dedicated-agents.yaml` (`--profile full-dedicated-agents`) | Dedicated worker overlay plus shared services. Verify the actual service count. | High-isolation enterprise topology validation & scale testing | 32–64 GB RAM, 12+ CPU cores, 60 GB disk |
| **Track D: Local inference** | Source deployment with an approved local inference endpoint | Review embedding and other outbound paths separately | Environments requiring local model evaluation | Size compute and memory for the chosen model |

> The time estimates below are planning aids. Record actual timings separately. The default tiered Gemini assignment is 13 Carbon, 38 Neon, 7 Helium and 12 Hydrogen roles. See [configuration](../engineering-drafts/CONFIGURATION.md) for overrides and [routing](../engineering-drafts/ROUTING.md) for activation. Local inference does not establish network isolation.

---

## Sequential Setup Steps

**Already have a Windows installer?** Start with [Step 06, installation](06-windows-desktop-build-and-install.md#3-install-on-windows-per-user-default-vs-silent-upgrade). **Building from source?** Follow 01–05. Use 06 only to package the desktop app and 07 for verification. Keep the stack running between 04 and 05.

| Step | Guide | What You Will Accomplish | Typical Time |
|---|---|---|---|
| **01** | [01 — Prerequisites & Clone from GitHub](01-prerequisites-and-clone.md) | Verify OS/Docker/Python/Node tooling, clone `kherrera6219/theFactory`, initialize `.venv`, install Python & Next.js dependencies | 5–10 min |
| **02** | [02 — Environment & Secrets Configuration](02-environment-and-secrets.md) | Create `.env`, generate 32-byte (64-hex) secrets, wire matched credential families, configure Gemini 4 Tiered / OpenAI / Anthropic / Ollama keys, pass `check_env.py` | 5 min |
| **03** | [03 — TLS Certificates & Sandbox Images](03-tls-certificates-and-sandbox-images.md) | Generate server TLS certificates for PostgreSQL & Redis and build the 12 sandbox images (`--profile sandbox-images`) | 5–15 min |
| **04** | [04 — Launch & Verify the Stack](04-launch-and-verify-stack.md) | Start Condensed or Full-Dedicated containers, verify `/readyz`, inspect the 70-role routing configuration (`13/38/7/12`), check topology, and safely stop without losing volumes | 3–8 min |
| **05** | [05 — First Mission & Operator Workflows](05-first-mission-and-operator-workflows.md) | Configure Mission Control **Settings** & **Vault**, run your first greenfield build, import/port brownfield repos via `/repo`, and handle QC blocker escalation | 5–10 min |
| **06** | [06 — Windows Desktop App Build & Install](06-windows-desktop-build-and-install.md) | Package `theFactory-MissionControl-Setup-2.5.0.exe`, perform clean per-user NSIS install, inspect `%APPDATA%` layout, and upgrade safely | 5–10 min |
| **07** | [07 — Verification Gates & Troubleshooting](07-verification-gates-and-troubleshooting.md) | Run enterprise CI/quality checks (`ruff`, `pytest`, `validate_documentation.py`, `export_openapi.py`, Vitest, Playwright) and diagnose common issues | Reference |

---

## Companion Canonical Documentation

- **System Architecture & Service Map**: [`../ARCHITECTURE.md`](../ARCHITECTURE.md)
- **Developer Onboarding & Contribution Rules**: [`../DEVELOPER_ONBOARDING_GUIDE.md`](../DEVELOPER_ONBOARDING_GUIDE.md) and [`../../CONTRIBUTING.md`](../../CONTRIBUTING.md)
- **Model Routing Matrix & Promotion Governance**: [`../AGENT_LLM_PROVIDER_MODEL_MATRIX_2026-03-02.md`](../AGENT_LLM_PROVIDER_MODEL_MATRIX_2026-03-02.md) and [`../MODEL_PROMOTION_GOVERNANCE.md`](../MODEL_PROMOTION_GOVERNANCE.md)
- **Production Operations & DR Playbooks**: [`../OPERATIONS_RUNBOOK.md`](../OPERATIONS_RUNBOOK.md) and [`../DEPLOYMENT_DR_PLAYBOOK.md`](../DEPLOYMENT_DR_PLAYBOOK.md)

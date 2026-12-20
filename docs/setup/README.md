# theFactory Enterprise Setup Guide

Document version: 2026.12.20  
Last updated: 2026-12-20  
Status: Canonical  
Audience: Operators, DevOps engineers, application developers, and security reviewers

Welcome to the official end-to-end setup guide for **theFactory (Holy Grail Refinery)** — starting from the moment you clone or pull the repository from GitHub (`git clone https://github.com/kherrera6219/theFactory.git`).

Every step in this folder is derived directly from live runtime configuration (`.env.example`, `deploy/docker-compose.yaml`, `Makefile`, `scripts/`, and `apps/mission-control/`) and validated against both the containerized Docker stack and the packaged Windows desktop application.

---

## Choose Your Deployment Track

| Track | Topology / Packaging | Agents & Execution | Recommended Use Case | Minimum Specs |
|---|---|---|---|---|
| **Track A: Docker Condensed Stack** *(Recommended Default)* | `deploy/docker-compose.yaml` (`TOPOLOGY_MODE=condensed`) | 1 shared Pod Worker per paradigm (`Pod A/B/C/D`), synthesized ring heartbeats, full data plane & sandbox runner | Local engineering, live evaluation, CI/staging, single-workstation manufacturing | 16 GB RAM (32 GB recommended), 8 CPU cores, 40 GB disk |
| **Track B: Windows Desktop App** | Electron 42 + NSIS Installer (`theFactory-MissionControl-Setup-2.4.0.exe`) | Bundled Mission Control + automatic `backend.env` secret generation + tray orchestration over Docker Desktop | End-user / operator workstation on Windows 10/11 | Windows 10/11 x64, 16 GB RAM, Docker Desktop (WSL 2) |
| **Track C: Full-Dedicated Agent Fleet** | `deploy/docker-compose.yaml` + `deploy/docker-compose.full-dedicated-agents.yaml` (`--profile full-dedicated-agents`) | Dedicated isolated container per agent (worker/specialist/audit/manager containers + infra) | High-isolation enterprise topology validation & scale testing | 32–64 GB RAM, 12+ CPU cores, 60 GB disk |
| **Track D: 100% Air-Gapped Local LLM** | Track A or Track C with `LLM_PROVIDER=ollama` & `KNOWLEDGE_EMBEDDING_PROVIDER=none` | Local Ollama / vLLM inference (`qwen2.5-coder:7b` default), zero external LLM egress | Regulated / offline networks with no external API access | Same + GPU / local VRAM for Ollama/vLLM |

> **LLM Default Across All Tracks (`2026-12-20`, `v2.4.0`):** **Gemini 4 4-Tier Role-Tiered Routing (`GEMINI_MODEL=gemini-4-tiered`)** routes all **70 agents** (`100%` Gemini): **`gemini-4-carbon`** (`13` T1 flagship agents), **`gemini-4-neon`** (`38` T2 advanced coding/testing/PM/pod-manager/legacy agents, 65K output), **`gemini-4-helium`** (`7` T3 production checklist/portability/a11y/i18n/mobile/integration/VB/Pascal agents), and **`gemini-4-hydrogen`** (`12` T4 fast audit/knowledge/docs/ops agents). OpenAI (`openai-tiered`) and Anthropic (`claude-tiered`) 4-tier catalogs plus Ollama remain dormant opt-in choices.

---

## Sequential Setup Steps

Follow these guides in order from a clean GitHub checkout:

| Step | Guide | What You Will Accomplish | Typical Time |
|---|---|---|---|
| **01** | [01 — Prerequisites & Clone from GitHub](01-prerequisites-and-clone.md) | Verify OS/Docker/Python/Node tooling, clone `kherrera6219/theFactory`, initialize `.venv`, install Python & Next.js dependencies | 5–10 min |
| **02** | [02 — Environment & Secrets Configuration](02-environment-and-secrets.md) | Create `.env`, generate 32-byte (64-hex) secrets, wire matched credential families, configure Gemini 4 Tiered / OpenAI / Anthropic / Ollama keys, pass `check_env.py` | 5 min |
| **03** | [03 — TLS Certificates & Sandbox Images](03-tls-certificates-and-sandbox-images.md) | Mint mutual-TLS certificates for PostgreSQL & Redis and build the 10 digest-pinned offline test-runner Docker images (`--profile sandbox-images`) | 5–15 min |
| **04** | [04 — Launch & Verify the Stack](04-launch-and-verify-stack.md) | Start Condensed or Full-Dedicated containers, verify `/readyz`, inspect live 70-agent 4-tier routing (`13/38/7/12`), check topology, and safely stop without losing volumes | 3–8 min |
| **05** | [05 — First Mission & Operator Workflows](05-first-mission-and-operator-workflows.md) | Configure Mission Control **Settings** & **Vault**, run your first greenfield build, import/port brownfield repos via `/repo`, and handle QC blocker escalation | 5–10 min |
| **06** | [06 — Windows Desktop App Build & Install](06-windows-desktop-build-and-install.md) | Package `theFactory-MissionControl-Setup-2.4.0.exe`, perform clean per-user NSIS install, inspect `%APPDATA%` layout, and upgrade safely | 5–10 min |
| **07** | [07 — Verification Gates & Troubleshooting](07-verification-gates-and-troubleshooting.md) | Run enterprise CI/quality checks (`ruff`, `pytest`, `validate_documentation.py`, `export_openapi.py`, Vitest, Playwright) and diagnose common issues | Reference |

---

## Companion Canonical Documentation

- **System Architecture & Service Map**: [`../ARCHITECTURE.md`](../ARCHITECTURE.md)
- **Developer Onboarding & Contribution Rules**: [`../DEVELOPER_ONBOARDING_GUIDE.md`](../DEVELOPER_ONBOARDING_GUIDE.md) and [`../../CONTRIBUTING.md`](../../CONTRIBUTING.md)
- **Model Routing Matrix & Promotion Governance**: [`../AGENT_LLM_PROVIDER_MODEL_MATRIX_2026-03-02.md`](../AGENT_LLM_PROVIDER_MODEL_MATRIX_2026-03-02.md) and [`../MODEL_PROMOTION_GOVERNANCE.md`](../MODEL_PROMOTION_GOVERNANCE.md)
- **Production Operations & DR Playbooks**: [`../OPERATIONS_RUNBOOK.md`](../OPERATIONS_RUNBOOK.md) and [`../DEPLOYMENT_DR_PLAYBOOK.md`](../DEPLOYMENT_DR_PLAYBOOK.md)

# Step 01 — Prerequisites and Cloning from GitHub

Document version: 2026.12.21
Last updated: 2026-12-21
Status: Canonical  
Audience: Operators, DevOps engineers, and developers

[Document ID TF-02-003](../MASTER_INDEX.md#section-02)

This step prepares your workstation, pulls a clean copy of `theFactory` from GitHub, and installs host-side Python and Node.js tooling used for environment checks, OpenAPI verification, Mission Control development, and quality gates.

---

## 1. Workstation sizing and platform assumptions

These are planning estimates. Verify the host architecture, image availability and Docker limits against the intended workload. The installer targets Windows. The source instructions also cover Linux and macOS.

| Component | Starting point (Condensed Track) | Recommended (Build + Sandbox + Desktop) |
|---|---|---|
| **OS** | Windows 11/10 (x64, WSL 2), Ubuntu 22.04+, or macOS 14+ (Apple Silicon / Intel) | Windows 11 x64 w/ WSL 2 backend or Ubuntu 24.04 LTS |
| **CPU** | 4 logical cores | 8+ logical cores (12+ for Full-Dedicated) |
| **RAM** | 16 GB | 32 GB (Docker Desktop allocated ≥12 GB) |
| **Free Disk Space** | 40 GB SSD | 60+ GB SSD (covers 12 offline sandbox images + service layers + workspaces) |
| **Docker Privileges** | Non-root user able to run `docker compose` (`docker-proxy` mounts `/var/run/docker.sock`) | Docker Desktop 4.30+ or Docker Engine 24+ + Compose v2 |

> **Linux / WSL 2 Memory Tip:** For Milvus, Neo4j, Qdrant, PostgreSQL, and concurrent builds in Docker Desktop on Windows, give WSL 2 at least **12 GB** in `%USERPROFILE%\.wslconfig` (`memory=12GB`).

---

## 2. Required Software Prerequisites

Verify each tool is installed and meets the minimum version before cloning:

| Tool | Minimum Version | Why It Is Needed | Quick Check |
|---|---|---|---|
| **Git** | `2.40+` | Repo checkout, brownfield mission workspaces, diff exports | `git --version` |
| **Docker & Compose v2** | Docker `24+` / Compose `v2.20+` | Running the data plane, microservices, and `--network=none` test sandboxes | `docker --version` and `docker compose version` |
| **Python** | `3.11+` (`3.11`–`3.13`) | Environment validator, backend services, CLI tooling, pytest | `python --version` (or `python3 --version`) |
| **Node.js & npm** | Node `22+` / npm `10+` | Mission Control Next.js 16 app, Vitest, Electron desktop packaging | `node --version` and `npm --version` |
| **GNU Make** *(optional on Windows)* | `3.8+` | Shorthand `make` targets in `Makefile`; some targets invoke Windows PowerShell, so use the direct CLI instructions for your platform | `make --version` |

> **Important (Windows):** Ensure **Docker Desktop is running** and switched to **Linux containers (WSL 2 backend)** before moving to Step 03.

---

## 3. Clone the Repository from GitHub

Choose a short, writable workspace where Docker can mount `.sandbox-workspace`. The Windows example uses a folder under your user profile.

**Windows (PowerShell):**
```powershell
New-Item -ItemType Directory -Force -Path "$HOME\source" | Out-Null
Set-Location -LiteralPath "$HOME\source"
git clone https://github.com/kherrera6219/theFactory.git
Set-Location -LiteralPath .\theFactory
git status -sb
git log -n 3 --oneline
```

**macOS / Linux (Bash):**
```bash
mkdir -p ~/workspace && cd ~/workspace
git clone https://github.com/kherrera6219/theFactory.git
cd theFactory
git status -sb
git log -n 3 --oneline
```

Verify you are on `main` and `.gitignore` hides untracked local files (`.env`, `.venv/`, `deploy/.local/`, `.sandbox-workspace/`, `apps/mission-control/node_modules/`).

---

## 4. Create the Python Virtual Environment & Install Host Tooling

Even though production services run inside Docker containers, creating `.venv` at the repo root lets you run environment checks (`scripts/check_env.py`), documentation checks (`scripts/validate_documentation.py`), OpenAPI schema verification (`scripts/export_openapi.py --check`), demo scripts, and `pytest`.

**Windows (PowerShell):**
```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install --upgrade pip
.\.venv\Scripts\pip install -r requirements-dev.txt
.\.venv\Scripts\pip install -r services/api-gateway/requirements.txt -r services/orchestrator/requirements.txt
```

**macOS / Linux (Bash):**
```bash
python3 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/pip install -r services/api-gateway/requirements.txt -r services/orchestrator/requirements.txt
```

> **Optional Full Host Service Deps:** If you plan to run `pod-worker`, `audit-worker`, or `protocol-bus-mcp` unit tests natively on the host without Docker, install their requirements files as well:
> ```bash
> .venv/bin/pip install -r services/pod-worker/requirements.txt -r services/audit-worker/requirements.txt -r services/protocol-bus-mcp/requirements.txt
> ```

---

## 5. Install Mission Control Node.js Dependencies

Install the exact pinned frontend/Electron dependencies using `npm ci`:

```powershell
npm --prefix apps/mission-control ci
```

Expected result:
- `apps/mission-control/node_modules/` created cleanly with `postinstall` (`patch-package`) completing at exit code `0`.

Verify Mission Control compiles and passes its TypeScript check right away:

```powershell
npm --prefix apps/mission-control run lint
```

---

## Checklist Before Proceeding

- [ ] Repository cloned from `https://github.com/kherrera6219/theFactory.git` on `main`
- [ ] Docker daemon is running (`docker info` exits `0`)
- [ ] `.venv` created and `ruff` / `pytest` / `check_env.py` runnable
- [ ] `npm --prefix apps/mission-control ci` and `npm --prefix apps/mission-control run lint` exited `0`

**Next step:** [Step 02 — Environment Configuration, Secret Generation & Model Fleet Setup](02-environment-and-secrets.md)

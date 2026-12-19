# Step 06 — Building, Installing and Upgrading the Windows Desktop Application

Document version: 2026.12.18  
Last updated: 2026-12-18  
Status: Canonical  
Audience: Windows operators, release engineers, and desktop maintainers

theFactory ships a native Windows desktop shell (**theFactory Mission Control**) built with Electron 42, a bundled Next.js 16 standalone server, and an NSIS installer (`theFactory-MissionControl-Setup-2.1.0.exe`).

> **Prerequisite:** Install and start **Docker Desktop (WSL 2 Linux containers)** before running the installed desktop application. See [`../ELECTRON_INSTALLER.md`](../ELECTRON_INSTALLER.md) for architecture details and preload sandbox rules.

---

## 1. Rebuild Local Docker Images Used by the Desktop App

The Electron desktop app manages its Compose project under `thefactory-app` using `v2.1.0` / `latest` image tags (`THEFACTORY_IMAGE_TAG=v2.1.0`). When building from a fresh GitHub checkout so the desktop app launches your exact local code rather than remote pulls, build the core images first:

```powershell
# From repository root:
docker build -f services/orchestrator/Dockerfile -t ghcr.io/kherrera6219/thefactory-orchestrator:v2.1.0 -t ghcr.io/kherrera6219/thefactory-orchestrator:latest .
docker build -f services/api-gateway/Dockerfile -t ghcr.io/kherrera6219/thefactory-api-gateway:v2.1.0 -t ghcr.io/kherrera6219/thefactory-api-gateway:latest .
docker build -f apps/mission-control/Dockerfile -t ghcr.io/kherrera6219/thefactory-mission-control:v2.1.0 -t ghcr.io/kherrera6219/thefactory-mission-control:latest apps/mission-control
docker compose --env-file .env -f deploy/docker-compose.yaml build pod-a-worker pod-b-worker pod-c-worker pod-d-worker audit-worker sandbox-runner dependency-provisioner protocol-bus-mcp dashboard
```

---

## 2. Package the Windows NSIS Installer

From the repo root (ensure `npm --prefix apps/mission-control ci` completed in Step 01):

```powershell
npm --prefix apps/mission-control run electron:package
```

What this executes:
1. Syncs CSS design tokens (`npm run tokens:sync`).
2. Builds the Next.js 16 production standalone server (`NEXT_BUILD_TARGET=docker next build`).
3. Bundles all sandboxed Electron preloads (`electron/main.ts`, preloads via esbuild) and maintenance worker (`build-electron.mjs`).
4. Compiles the Windows NSIS installer via `electron-builder` with `warningsAsErrors: true`.

Verify the artifact:
```powershell
Get-Item "apps\mission-control\dist\installers\theFactory-MissionControl-Setup-2.1.0.exe" | Select-Object FullName, Length, LastWriteTime
```

---

## 3. Install on Windows (Per-User Default vs. Silent Upgrade)

### Interactive Install (Recommended for Workstation Users)
Double-click `apps\mission-control\dist\installers\theFactory-MissionControl-Setup-2.1.0.exe`.
- Choose **Only for me** (`%LOCALAPPDATA%\Programs\theFactory Mission Control\`) so no UAC prompt is required when the app generates local TLS certificates or updates resources.
- Review the prerequisite check page (confirms Docker Desktop + WSL 2).
- Complete setup and launch **theFactory Mission Control**.

### Automated / Silent Per-User Install (PowerShell)
```powershell
$setup = "C:\software\Holygrail\theFactory\apps\mission-control\dist\installers\theFactory-MissionControl-Setup-2.1.0.exe"
Start-Process -FilePath $setup -ArgumentList "/CURRENTUSER /S" -Wait
```

> **Note:** Always include `/CURRENTUSER` when running `/S` from an Administrator PowerShell prompt; otherwise NSIS installs per-machine into `C:\Program Files\theFactory Mission Control`.

---

## 4. Persistent Desktop Runtime Layout (`%APPDATA%`)

All mutable desktop state is intentionally stored outside the install directory so **uninstall and reinstall preserve your missions, vault keys, and outputs by default**:

| Path | Purpose |
|---|---|
| `%APPDATA%\theFactory Mission Control\backend.env` | Auto-generated 32-byte secrets + LLM keys + `GEMINI_MODEL` / model defaults synced on every startup via `releaseModelDefaults()` |
| `%APPDATA%\theFactory Mission Control\output\<mission_id>\` | Mission output workspace trees & unified `.patch` diffs |
| `%APPDATA%\theFactory Mission Control\embedded-port.json` | Persisted localhost embedded Next.js port (default `47631`) |
| `%APPDATA%\theFactory Mission Control\vault\` (or `~/.thefactory/vault.json`) | AES-256-GCM encrypted operator API key slots |
| `%APPDATA%\theFactory Mission Control\logs\` | Electron lifecycle logs (`factory.log`) |

---

## 5. Clean Uninstall & Reinstall Procedure (Upgrading Local Builds)

When rebuilding the desktop app after code edits:

```powershell
# 1. Stop any running Mission Control process
Stop-Process -Name "theFactory Mission Control" -Force -ErrorAction SilentlyContinue

# 2. Run the NSIS uninstaller silently (preserves %APPDATA% data and Docker volumes)
$uninstaller = "$env:LOCALAPPDATA\Programs\theFactory Mission Control\Uninstall theFactory Mission Control.exe"
if (Test-Path $uninstaller) {
  Start-Process -FilePath $uninstaller -ArgumentList "/S" -Wait
}

# 3. Rebuild & reinstall silently per-user
npm --prefix apps/mission-control run electron:package
Start-Process -FilePath "apps\mission-control\dist\installers\theFactory-MissionControl-Setup-2.1.0.exe" -ArgumentList "/CURRENTUSER /S" -Wait
```

On first start after reinstall, Mission Control verifies Docker Desktop, refreshes `GEMINI_MODEL=gemini-4-tiered` / release defaults in `backend.env` (keeping your API keys and generated secrets untouched), mints TLS certs if needed, and starts the `thefactory-app` stack cleanly.

---

**Next step:** [Step 07 — Verification Gates, CI Checks & Troubleshooting Runbook](07-verification-gates-and-troubleshooting.md)

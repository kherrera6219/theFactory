# Step 06 — Building, Installing and Upgrading the Windows Desktop Application

Document version: 2026.12.20
Last updated: 2026-12-20
Status: Canonical  
Audience: Windows operators, release engineers, and desktop maintainers

theFactory ships a native Windows desktop shell (**theFactory Mission Control**) built with Electron 42, a bundled Next.js 16 standalone server, and an NSIS installer (`theFactory-MissionControl-Setup-2.4.0.exe`).

> **Prerequisite:** Install and start **Docker Desktop (WSL 2 Linux containers)** before running the installed desktop application. See [`../ELECTRON_INSTALLER.md`](../ELECTRON_INSTALLER.md) for architecture details and preload sandbox rules.

---

## 1. Rebuild Local Docker Images Used by the Desktop App

The Electron desktop app manages its Compose project under `thefactory-app` using `v2.4.0` image tags (`FACTORY_IMAGE_TAG=v2.4.0`). When building from a fresh GitHub checkout so the desktop app launches your exact local code rather than remote pulls, build the 7 app images first:

```powershell
# From repository root:
$env:FACTORY_IMAGE_TAG = "v2.4.0"
docker compose -f deploy/docker-compose.yaml -f deploy/docker-compose.installer.yaml build orchestrator api-gateway pod-a-worker audit-worker protocol-bus-mcp dashboard mission-control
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
Get-Item "apps\mission-control\dist\installers\theFactory-MissionControl-Setup-2.4.0.exe" | Select-Object FullName, Length, LastWriteTime
```

---

## 3. Install on Windows (Per-User Default vs. Silent Upgrade)

### Interactive Install (Recommended for Workstation Users)
Double-click `apps\mission-control\dist\installers\theFactory-MissionControl-Setup-2.4.0.exe`.
- Choose **Only for me** (`%LOCALAPPDATA%\Programs\theFactory Mission Control\`) so no UAC prompt is required when the app generates local TLS certificates or updates resources.
- Review the prerequisite check page (confirms Docker Desktop + WSL 2).
- Complete setup and launch **theFactory Mission Control**.

- On first launch, provide an approved key in the setup wizard. Verify the provider and effective model before starting a mission.
### Automated / Silent Per-User Install (PowerShell)
```powershell
$setup = (Resolve-Path -LiteralPath "apps\mission-control\dist\installers\theFactory-MissionControl-Setup-2.4.0.exe").Path
Start-Process -FilePath $setup -ArgumentList "/CURRENTUSER /S" -Wait
```

> **Note:** Always include `/CURRENTUSER` when running `/S` from an Administrator PowerShell prompt; otherwise NSIS installs per-machine into `C:\Program Files\theFactory Mission Control`.

---

## 4. Persistent Desktop Runtime Layout (`%APPDATA%`)

The desktop stores mutable data outside the installation directory. The default removal option keeps data. **Remove everything** requests a purge. Verify a separate backup before any removal.

| Path | Purpose |
|---|---|
| `%APPDATA%\theFactory Mission Control\backend.env` | Auto-generated 32-byte secrets + LLM keys + `GEMINI_MODEL` / model defaults synced on every startup via `releaseModelDefaults()` |
| `%APPDATA%\theFactory Mission Control\output\<mission_id>\` | Mission output workspace trees & unified `.patch` diffs |
| `%APPDATA%\theFactory Mission Control\embedded-port.json` | Persisted localhost embedded Next.js port (default `47631`) |
| `%APPDATA%\theFactory Mission Control\vault\` (or `~/.thefactory/vault.json`) | AES-256-GCM encrypted operator API key slots |
| `%APPDATA%\theFactory Mission Control\logs\` | Electron lifecycle logs (`factory.log`) |

---

## 5. Upgrade or reinstall a local build

1. Complete or safely pause active work. Confirm a recoverable backup and keep the previous installer.
2. Quit Mission Control from its tray menu. Closing the window may leave it running.
3. Use the installer for the target release. A normal upgrade does not require a forced process stop or a data purge. If testing removal on a disposable profile, select **Keep my data (recommended)**.
4. Reopen the app under the same account. Confirm startup, provider settings and a known mission and its files. If history is missing, follow [recovery checks](../engineering-drafts/OPERATIONS.md#decide-what-to-do-next) before creating new projects.

Record the version pair and observed data retention in the [acceptance worksheet](../engineering-drafts/QUALIFICATION.md).

---

**Next step:** [Step 07 — Verification Gates, CI Checks & Troubleshooting Runbook](07-verification-gates-and-troubleshooting.md)

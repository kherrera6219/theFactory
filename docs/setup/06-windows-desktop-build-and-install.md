# Step 06 — Building, Installing and Upgrading the Windows Desktop Application

Document version: 2026.12.21
Last updated: 2026-12-21
Status: Canonical  
Audience: Windows operators, release engineers, and desktop maintainers

[Document ID TF-20-002](../MASTER_INDEX.md#section-20)

theFactory ships a native Windows desktop shell (**theFactory Mission Control**) built with Electron 42, a bundled Next.js 16 standalone server, and an NSIS installer (`theFactory-MissionControl-Setup-2.5.0.exe`).

> **Prerequisite:** Install and start **Docker Desktop (WSL 2 Linux containers)** before running the installed desktop application. See [`../ELECTRON_INSTALLER.md`](../ELECTRON_INSTALLER.md) for architecture details and preload sandbox rules.

---

## 1. Rebuild Local Docker Images Used by the Desktop App

Skip the local build steps if you already have the installer. To test local changes, build the [12 sandbox images](03-tls-certificates-and-sandbox-images.md) and the seven service images from the same source revision. The [desktop stack contract](../../apps/mission-control/electron/factory-stack.ts) derives the published image tag from the application version.

Run from a clean test checkout prepared in Steps 01 and 02. Building under a tag that exists locally can replace the tag used by another deployment. Record the original image identifiers or use a separate Docker environment.

```powershell
$version = (Get-Content -Raw apps/mission-control/package.json | ConvertFrom-Json).version
$env:FACTORY_IMAGE_TAG = "v$version"
docker compose --env-file .env -f deploy/docker-compose.yaml -f deploy/docker-compose.installer.yaml build orchestrator api-gateway pod-a-worker audit-worker protocol-bus-mcp dashboard mission-control
if ($LASTEXITCODE -ne 0) { throw "Image build failed" }
```

The installed app uses the `thefactory-app` project. It checks for a ready gateway before starting that project. A source stack on port 8100 can therefore mask a failed or skipped installation. Before a clean test, finish active work and use a host with the configured ports free. Check `docker ps --filter label=com.docker.compose.project=thefactory-app` after launch. Compare actual image IDs with the expected build, especially when reusing a release tag or cached sandbox images.

---

## 2. Package the Windows NSIS Installer

From the repo root (ensure `npm --prefix apps/mission-control ci` completed in Step 01):

```powershell
npm --prefix apps/mission-control run electron:package
```

What this executes:
1. Syncs CSS design tokens (`npm run tokens:sync`).
2. Builds the Next.js 16 production standalone server (`NEXT_BUILD_TARGET=electron next build`).
3. Bundles all sandboxed Electron preloads (`electron/main.ts`, preloads via esbuild) and maintenance worker (`build-electron.mjs`).
4. Compiles the Windows NSIS installer via `electron-builder` with `warningsAsErrors: true`.

Verify the artifact:
```powershell
Get-Item "apps\mission-control\dist\installers\theFactory-MissionControl-Setup-2.5.0.exe" | Select-Object FullName, Length, LastWriteTime
```

---

## 3. Install on Windows (Per-User Default vs. Silent Upgrade)

### Interactive Install (Recommended for Workstation Users)
Double-click `apps\mission-control\dist\installers\theFactory-MissionControl-Setup-2.5.0.exe`.
- Choose **Only for me** for a per-user installation under `%LOCALAPPDATA%\Programs\`. A previous machine-wide installation may influence the proposed selection.
- Review the prerequisite check page (confirms Docker Desktop + WSL 2).
- Complete setup and launch **theFactory Mission Control**.

When initializing a new backend, the wizard requires at least one provider key. If several are entered, the generator chooses Gemini first, then OpenAI, then Anthropic. Verify the effective provider and model in Settings. The desktop startup check polls gateway `/readyz`. Run the [service checks](04-launch-and-verify-stack.md) using the desktop ports for independent verification.

### Automated / Silent Per-User Install (PowerShell)
```powershell
$setup = (Resolve-Path -LiteralPath "apps\mission-control\dist\installers\theFactory-MissionControl-Setup-2.5.0.exe").Path
$result = Start-Process -FilePath $setup -ArgumentList "/CURRENTUSER /S" -Wait -PassThru
if ($result.ExitCode -ne 0) { throw "Installer returned $($result.ExitCode)" }
```

> Confirm the installer exit code, installed version and target profile. The silent switch does not complete the first-run provider wizard.

---

## 4. Persistent Desktop Runtime Layout (`%APPDATA%`)

The desktop stores mutable data outside the installation directory. The default removal option keeps data. **Remove everything** requests a purge. Verify a separate backup before any removal.

| Path | Purpose |
|---|---|
| `%APPDATA%\theFactory Mission Control\backend.env` | Private configuration including generated secrets and provider keys. The backend configuration step refreshes release model defaults, image tag and host paths. |
| `%APPDATA%\theFactory Mission Control\tls\` | PostgreSQL and Redis server bundles in `postgres-certs` and `redis-certs`. Electron supplies `FACTORY_POSTGRES_CERTS` and `FACTORY_REDIS_CERTS` for read-only container mounts. |
| `%APPDATA%\theFactory Mission Control\sandbox-workspace\` | Workspaces and the dependency cache under `dep-cache` |
| `%APPDATA%\theFactory Mission Control\output\` | Delivered mission files by mission ID |
| `%APPDATA%\theFactory Mission Control\embedded-port.json` | Persisted port for the embedded Next.js server, starting at 47631. The separate Compose web console defaults to 3100. |
| `%APPDATA%\theFactory Mission Control\vault\vault.json` | Embedded UI’s local encrypted vault when selected. The Compose UI has separate storage. |
| `%APPDATA%\theFactory Mission Control\Logs\factory.log` | Electron startup and lifecycle messages |

Protect `backend.env` separately from exported artifacts. Keep its encryption key with the matching protected backup. The file itself contains secrets. Named Docker volumes hold additional state, so the Windows profile alone is insufficient for complete recovery.

---

## 5. Upgrade or reinstall a local build

1. Complete or safely pause active work. Confirm a recoverable backup and keep the previous installer.
2. Quit Mission Control from its tray menu. Closing the window may leave it running.
3. Use the installer for the target release. A normal upgrade does not require a forced process stop or a data purge. If testing removal on a disposable profile, select **Keep my data (recommended)**.
4. Reopen the app under the same account. Confirm startup, provider settings and a known mission and its files. If history is missing, follow [recovery checks](../engineering-drafts/OPERATIONS.md#decide-what-to-do-next) before creating new projects.

When upgrading from an older build that kept TLS files under the install directory, check for new user-profile bundles and confirm the container mount paths. A fresh set of certificates changes trust material. Verify readiness after a managed restart before resuming work.

Record the version pair and observed data retention in the [acceptance worksheet](../engineering-drafts/QUALIFICATION.md).

---

**Next step:** [Step 07 — Verification Gates, CI Checks & Troubleshooting Runbook](07-verification-gates-and-troubleshooting.md)

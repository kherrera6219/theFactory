# Installation paths and first launch

Document version: 2026.12.21
Last updated: 2026-12-21
Status: Draft
Audience: Windows operators and source maintainers

[Document ID TF-02-002](../MASTER_INDEX.md#section-02)

[Reader guide](README.md) · [Work plan](../ENTERPRISE_DOCUMENTATION_PLAN.md) | Applies to 2.5.0 at `4af89844`

## Choose one route

| Starting point | Route | First check |
|---|---|---|
| You have a trusted Windows installer | Desktop | Docker Desktop can run Linux containers and the wizard can reach your chosen provider. |
| You have a checkout and need to develop or run the web console | Source | The checkout, environment file, certificates and images belong to the same deployment. |
| You want to produce an installer | Packaging | Follow the [Windows build guide](../setup/06-windows-desktop-build-and-install.md) for the target release. |

Use a clean machine or an isolated profile for qualification. Avoid running both stacks on the same ports. Do not run these setup commands against an active benchmark. This walkthrough has been checked against source. A clean-machine run is pending.

## Desktop

The reviewed first-run wizard enables **Continue** when a Gemini, OpenAI or Anthropic field contains a nonblank value. This only enables submission. It does not prove the key works. A local-only deployment needs separate verification before relying on it for a network-isolated installation.

The desktop shell checks a saved port, then 47631, then an available loopback port in [the startup code](../../apps/mission-control/electron/main.ts). Port 3100 below is the default web console address. See [health checks](OPERATIONS.md#first-response) if the two interfaces behave differently.

1. Start Docker Desktop. In PowerShell, run `docker version` and `docker compose version`. Expect a server section as well as a client and a working Compose v2 command. If the server is unavailable, resolve that before continuing.
2. For this snapshot the expected file is `theFactory-MissionControl-Setup-2.5.0.exe`. Check the release and source of your copy. The [package manifest](../../apps/mission-control/package.json) defines the filename. Its presence in the build configuration does not establish that an installer has been published.
3. Run the installer for the intended user and open Mission Control. On first launch, the [wizard](../../apps/mission-control/electron/setup-wizard.html) asks for at least one supported provider key. Enter it in the password field and choose **Continue**. The wizard describes automatic local database credentials and certificates. Never paste a key into a mission.
4. Wait for the [desktop startup checks](../../apps/mission-control/electron/factory-stack.ts) to complete. If startup stops, record the failing stage and review Docker status before attempting a reinstall.
5. Open **Settings** and confirm the intended provider. Use the [first mission](OPERATE.md) only when you are prepared for API charges.

Desktop startup writes [certificate bundles](../../apps/mission-control/electron/tls-certs.ts) beneath `tls/postgres-certs` and `tls/redis-certs` in Electron user data and supplies both paths to Compose. A read-only installation directory should not require manual certificate edits. Verify startup as the intended non-administrator on the packaged build.

## Source checkout

Start in the repository root. These commands assume Windows PowerShell and an initialized project environment. Each numbered link leads to the detailed procedure.

1. [Prepare tools and clone](../setup/01-prerequisites-and-clone.md). Create the project virtual environment and install the pinned dependencies. Use `npm ci` in `apps/mission-control` for frontend development.
2. [Prepare secrets](../setup/02-environment-and-secrets.md). Only on a fresh checkout, copy `.env.example` to `.env`, replace placeholders and align paired credentials. Preserve an existing configuration. Run `.\.venv\Scripts\python.exe scripts/check_env.py` and resolve every error.
3. [Generate TLS material and build sandbox images](../setup/03-tls-certificates-and-sandbox-images.md). Check all 12 image tags, including Go and the browser runner, against the source deployment. A healthy UI alone cannot demonstrate that a language runner is available.
4. [Launch the default stack](../setup/04-launch-and-verify-stack.md). From the repository root run the following commands in sequence, stopping on failure.

```powershell
docker compose --env-file .env -f deploy/docker-compose.yaml up -d --build --wait
docker compose --env-file .env -f deploy/docker-compose.yaml ps
Invoke-RestMethod http://127.0.0.1:8100/readyz
```

5. Open [Mission Control](http://localhost:3100) with the configured host port. If prompted, unlock with the operator credential for this installation. Follow [operator setup](../setup/05-first-mission-and-operator-workflows.md). Desktop packaging in step 06 is optional for web use.
6. Check [verification and troubleshooting](../setup/07-verification-gates-and-troubleshooting.md). Record the checkout revision, engine version, effective port overrides, service state and result. Redact credentials before sharing diagnostics.

## Interpreting startup

| Observation | Next action |
|---|---|
| UI opens but gateway readiness fails | Review the gateway and dependent service states in Compose. Stop before submitting work. |
| A host port is occupied | Check the host mapping in [Compose](../../deploy/docker-compose.yaml) and your environment. PgBouncer uses 5432 in the [example](../../.env.example) and falls back to 5434 when unset in Compose. |
| An agent count differs from 70 | Compare the registry, deployment profile, reported heartbeats and active workers separately. |
| A build cannot find its compiler or dependency | Inspect the target sandbox and dependency preparation before authorizing another repair. |

## Upgrade or removal

Review the [uninstall choices](OPERATIONS.md#uninstall-choices) before proceeding. **Keep my data (recommended)** is the default. **Remove everything** requests destructive cleanup.

Record the installed version, project location, volume names and backup location first. Use the [recovery playbook](../DEPLOYMENT_DR_PLAYBOOK.md) to plan restoration. Verify that a separate copy is readable before an upgrade. For desktop removal use Windows Installed apps for the intended installation. Do not assume that removing the shell also removes or preserves every volume. Avoid volume deletion until retention behavior has been tested. Upgrade, rollback and retained-data behavior need a separate clean-machine rehearsal.

# Troubleshooting by symptom

Document version: 2026.12.21
Last updated: 2026-12-21
Status: Draft
Audience: Operators, support engineers and contributors

[Document ID TF-21-002](../MASTER_INDEX.md#section-21)

[Reader guide](README.md) · [Work plan](../ENTERPRISE_DOCUMENTATION_PLAN.md) | Applies to 2.5.0 at `4af89844`

## Before retrying

Record the mission ID, project, application version, UTC timestamp, last successful action, failing stage and remaining authorization to spend. Preserve the original ZIP and the current workspace. Separate a display refresh from a paid retry. Do not wipe volumes, change gates or start a duplicate mission to clear a blocked screen.

| You are blocked at | Start here |
|---|---|
| Desktop, Docker, web UI or sign-in | [Startup and access](#startup-and-access) |
| Provider selection, spend or waiting | [Inference and progress](#inference-and-progress) |
| Source import, porting or tests | [Repository and runtime](#repository-and-runtime) |
| Output, evidence or retained data | [Delivery and recovery](#delivery-and-recovery) |

## Startup and access

| Symptom | First safe check | Recovery and proof |
|---|---|---|
| Installer filename differs from the guide | Compare the package version and artifact name with the supplied release. | Use the matching trusted installer. Confirm the displayed version after startup. |
| Desktop wizard cannot continue | Check whether a supported provider field has a value. No key should appear in a ticket. | Use an approved provider through the wizard. If local-only operation is required, stop and qualify that path separately. |
| Docker client works but services cannot start | Check whether `docker version` shows a server and whether the intended Windows user can access Docker Desktop. | Restore access through the system owner. Confirm the intended project before changing anything. |
| Port conflict or wrong application opens | Compare the web mapping, selected embedded port and project identity. | Use the correct console. Confirm the expected mission history before starting work. |
| UI health URL returns 404 | Check the host, port, reverse proxy and revision against the [current handler](../../apps/mission-control/app/api/health/route.ts). | Compare [independent probes](OPERATIONS.md#first-response) before classifying a backend outage. |
| Sign-in differs between desktop and browser | Check the effective session mode and gateway policy separately. | Verify an authorized session in the intended profile. Do not disable access controls as a workaround. |
| Database or Redis connection fails | Identify the failing service and whether the error names credentials, TLS, DNS or a port. | Compare matching settings and certificate paths using the [setup guide](../setup/02-environment-and-secrets.md). Preserve existing credentials and certificates while investigating. |

## Inference and progress

| Symptom | First safe check | Recovery and proof |
|---|---|---|
| Provider or model differs from the preset | Compare the active provider, saved slot override, deployment values and last recorded call. | Review [configuration sources](CONFIGURATION.md). Confirm the effective model on the next authorized request. |
| Saved key disappears after restart | Identify the vault backend and active desktop account. | Check persistence with an approved test credential on a separate profile. See [credential lifetimes](SECURITY_ARCHITECTURE.md#two-credential-lifetimes). |
| PM rejects a request or returns 400 | Confirm the session, request format and trimmed prompt length. | Follow the [request trace](DEVELOP.md). Distinguish input rejection from a server configuration message. |
| PM reports an upstream error after a provider response | Compare timestamps for the UI, gateway and charter validation. | Record the failing boundary. A valid model response can still produce an invalid contract. Preserve it only in an approved location. |
| Mission looks frozen | Check whether monitoring is paused. Compare the last event timestamp and spend activity. | Resume the monitor or refresh the view. If no stage advances, collect timeline evidence before resubmission. |
| Only one worker is active | Inspect dependency order, overlapping files, effective cap and throttle state. | Look for independent ready slices. A linear dependency chain cannot occupy three workers. |
| Rate limit or repeated timeout | Check the provider response class, cooldown, configured timeout and in-flight work. | Allow existing recovery to finish. Check for duplicate billable requests before retrying. |
| Mission is paused at the cap | Compare estimated cost, actual usage, reservations and remaining work. | Continue only within an approved budget. Record additional authorization separately. |

## Repository and runtime

| Symptom | First safe check | Recovery and proof |
|---|---|---|
| ZIP rejected or incomplete | Inspect the repository root, size, file selection, symlinks and **Max files**. | Prepare a clean copy with intended dependencies. Compare included entry points, manifests and tests before approving. |
| Review approval no longer applies | Compare the current scope, target and selected paths with the approved review. | Regenerate the review after changes, apply the gate and review the SOW separately. |
| Legacy files recognized but no original execution | Inspect `pod_e_analysis` and unsupported constructs. | Supply trusted reference cases. Report parity as unverified until the target is compared. |
| TypeScript cannot resolve a dependency | Check the manifest, lockfile, import path, runner and dependency provisioner. | Verify the actual dependency in the intended environment. A stubbed type check does not prove runtime loading. |
| Dry run, advisory or no runner | Compare the selected image with the source or desktop image list and runner readiness. | Requalify the appropriate runner in isolation. Record an executed test and exit status before counting success. |
| VERIFIED but delivery is blocked | Inspect the first failed gate, preservation verdict, spend decision and outstanding audit evidence. | Follow [operator recovery](OPERATE.md#when-progress-stops). Keep the gate intact and resolve its cause. |
| Same error after multiple repairs | Compare before and after artifact digests, diagnostics and environment. | Stop identical retries. Require a specific change and a bounded verification plan. |
| Agent passes while expected files are absent | Inspect actual file count, relevant extensions, requirement rows and report scope. | Review the [empty-input control](ACTIVATION.md#empty-input-control). Require proof that the requested behavior was exercised. |

## Delivery and recovery

| Symptom | First safe check | Recovery and proof |
|---|---|---|
| Downloaded ZIP differs from the reviewed result | Compare workspace revision, tested artifact and exported inventory. | Hold the archive. Confirm the exact revision and reconcile differences before sharing. |
| Requirements appear verified after content changes | Compare current and previous digests and the scope of each test. | Request fresh evidence for the affected files. Do not reuse a previous pass blindly. |
| Search, graph or object references are missing | Find one known mission record and check that specific downstream read. | Follow the [store inventory](DATA_FLOWS.md#storage-and-recovery-inventory). A green health indicator does not prove a successful write. |
| History missing after a reinstall | Check user profile, project name, mounted volumes and workspace location. | Avoid overwriting the previous project. Use the [recovery rehearsal](OPERATIONS.md#rehearse-restoration-separately). |

## Escalation record

Send a redacted summary to the deployment owner or maintainer through the approved support process. Include the candidate revision, expected behavior, observed state, first error, what changed, checks already attempted, remaining cost limit and decision needed. Exclude keys, full environment files, customer archives and unfiltered logs. If private content may have been disclosed, stop sharing artifacts and follow the [credential response guidance](SECURITY_ARCHITECTURE.md#two-credential-lifetimes).

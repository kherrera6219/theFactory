# Review findings and verification queue

Document version: 2026.12.21
Last updated: 2026-12-21
Status: Draft
Audience: Documentation maintainers and release reviewers

[Document ID TF-28-005](../MASTER_INDEX.md#section-28)

[Reader guide](README.md) · [Work plan](../ENTERPRISE_DOCUMENTATION_PLAN.md) | Applies to 2.5.0 at `4af89844`

## Recheck at `4af89844` on 21 December 2026

The dated tables below preserve the original observations. Use this recheck for the current source and the [qualification worksheet](QUALIFICATION.md) for installation-specific evidence.

| Item | New evidence | Remaining check |
|---|---|---|
| D01, D03 | The package manifest specifies 2.5.0. The [desktop image list](../../apps/mission-control/electron/factory-stack.ts) now includes both sandbox-browser and sandbox-test-go. | Confirm the packaged image set on a clean machine and run both workloads. |
| D06 | [Pytest configuration](../../pyproject.toml) now discovers both test roots. | Compare actual collected and executed cases, including skips. |
| D07 | The [health handler](../../apps/mission-control/app/api/health/route.ts) now exists. The local console returned HTTP 200 in the 21 December recheck. | Record image identity and verify dependencies separately. |
| D10 | The [empty input control](ACTIVATION.md#empty-input-control) now yields NOT_EXECUTED for roles 50, 52 and 56. | Test the complete delivery decision with missing and partial inputs. |

D02, D04, D05, D08 and D09 still require checking the chosen deployment. The [security architecture](SECURITY_ARCHITECTURE.md) identifies transport boundaries, credential handling and release evidence.

## Security and activation review · 20 December 2026

The [security review](SECURITY_ARCHITECTURE.md) and [activation checks](ACTIVATION.md) add three items for the release reviewer. These extend the seven installation and onboarding items below.

| ID | Evidence | Reviewer action |
|---|---|---|
| D08 | Compose points the runner at a socket proxy. [Setup prerequisites](../setup/01-prerequisites-and-clone.md) now identify the proxy. Some source comments still describe a direct mount. | Platform owner checks the effective deployment and updates the architecture diagram and setup wording together. |
| D09 | [Compose](../../deploy/docker-compose.yaml) defaults the web console to loopback with a session bypass fallback. | Deployment owner verifies actual session policy, bindings and gateway settings before describing shared access. |
| D10 | [Empty input control](ACTIVATION.md#empty-input-control) produced PASS for roles 50, 52 and 56 with no files. | QA owner verifies file coverage and investigates how the complete delivery path treats absent input. No end-to-end false delivery was demonstrated. |

## Second review · 20 December 2026

D01–D07 are reflected in the shared setup guides and handbook. D08 and D09 are reflected in the prerequisites and access guidance. Their deployment-specific checks remain open. D10 requires a separate end-to-end engineering check.

| ID | Draft resolution | Remaining check |
|---|---|---|
| D01 | [Desktop setup](INSTALL.md#desktop) uses the versioned package manifest. | Install on a fresh profile. |
| D02 | [Routing guide](ROUTING.md) separates 70 roles, 20 targets and 19 specialists from worker counts. | Compare with the chosen runtime profile. |
| D03 | [Source setup](INSTALL.md#source-checkout) includes Go and browser image steps. The desktop [service image list](../../apps/mission-control/electron/factory-stack.ts) includes Go but does not list sandbox-browser. | Verify browser support separately on each deployment. |
| D04 | [Startup interpretation](INSTALL.md#interpreting-startup) documents the two PgBouncer defaults. | Confirm the effective host mapping with the operator. |
| D05 | [Desktop setup](INSTALL.md#desktop) documents the three first-run key fields. | Qualify local-only inference and outbound traffic independently. |
| D06 | [Contributor checks](DEVELOP.md#choose-checks-by-scope) name both test roots. | Compare collected and executed IDs in release CI. |
| D07 | [Local probes](OPERATIONS.md#first-response) returned 404 at the documented health URL while the console root and both backend checks returned 200. | Confirm the exact packaged revision and repeat on a clean host. |

Use the [acceptance worksheet](QUALIFICATION.md) to record independent results. Historical evaluations are summarized in the [benchmark guide](BENCHMARKS.md).

## Original discrepancies at `24ea79b0`

This table preserves findings against the original snapshot before integration. Links now open the revised pages. Use the remaining checks above to distinguish documentation changes from release evidence.

| ID | Finding and evidence | Action and acceptance |
|---|---|---|
| D01 | [Windows setup](../setup/06-windows-desktop-build-and-install.md) checks for 2.4.0 then uses 2.1.0 for interactive and silent install. The [manifest](../../apps/mission-control/package.json) constructs the artifact name from the version. | Desktop maintainer verifies one installer path across build, install and removal on a clean Windows user profile. Replace personal absolute paths with checkout-relative examples. |
| D02 | [Launch guide](../setup/04-launch-and-verify-stack.md) describes 43 agents in its introduction but verifies 70 roles later. [Registry](../../services/orchestrator/orchestrator/agent_registry.py) separates role IDs from runtime class. | Orchestration reviewer reconciles the role count and deployment-specific worker counts separately. Never substitute 70 for every occurrence of 43. |
| D03 | [Step 03](../setup/03-tls-certificates-and-sandbox-images.md) explicitly builds ten named images. The [Makefile](../../Makefile) builds twelve, adding sandbox-test-go and sandbox-browser from [Compose](../../deploy/docker-compose.yaml). | Runner maintainer aligns the PowerShell and Make sequences. Record Go and browser prerequisites independently. Validate the required images on a clean host. |
| D04 | [Launch guide](../setup/04-launch-and-verify-stack.md) lists host port 5432 for PgBouncer. The [sample environment](../../.env.example) supplies that value, while Compose falls back to 5434. | Operator guide should show both cases and ask readers to check the actual host mapping. |
| D05 | [Setup tracks](../setup/README.md) describe local inference as air-gapped. The [desktop wizard](../../apps/mission-control/electron/setup-wizard.html) asks for a provider key. | Deployment owner separates desktop onboarding from a source deployment. Verify inference, embeddings, research, updates and dependency access in isolation before making an offline claim. |
| D06 | [Step 07](../setup/07-verification-gates-and-troubleshooting.md) uses an unqualified pytest invocation. [Project settings](../../pyproject.toml) select only the root tests directory. | QA reviewer compares collected test IDs against both roots, including the [expanded roster suite](../../services/orchestrator/tests/test_v240_expanded_70_agent_roster.py). Record live exclusions separately. |
| D07 | [Step 04](../setup/04-launch-and-verify-stack.md) describes a Mission Control GET at `/api/health`. No matching App Router health handler was found in the reviewed tree. | UI maintainer checks proxy behavior and the real HTTP response before documenting this as a health probe. Until then use the gateway readiness check and a separate UI navigation test. |

## Navigation and history

Keep the root README as the short introduction, [setup](../setup/README.md) as the sequence, [operator guide](../user/OPERATOR_GUIDE.md) as the task reference and [developer onboarding](../DEVELOPER_ONBOARDING_GUIDE.md) as the contributor entry. Reconcile shared steps by linking to one procedure. Preserve the [governing decisions](../ADR_DESIGN_RECONCILIATION_2026-08-01.md) and historical evidence. The [inventory](INVENTORY.md) records proposed dispositions. Audit non-Markdown references before proposing a move.

## Verification record to complete after benchmarks

Use one row per tested revision and environment. Record date, reviewer, machine profile, source revision or installer version, steps attempted, result, evidence location and unresolved defects. Keep real credentials, source archives and private logs out of this record.

| Exercise | Evidence required | Status |
|---|---|---|
| Windows first launch, upgrade and removal | Correct artifact, startup checks, retained files, restore result | Pending clean profile |
| Source deployment | Environment validation, TLS, correct runner images, gateway readiness and console access | Pending clean host |
| First mission and ZIP port | Approved scope, included files, export, original and new outputs, total spend | Pending authorized evaluation |
| Benchmark publication | Revision, fixture, effective model, workers, timing, retries, costs, accepted and blocked attempts | [Dated results received](BENCHMARKS.md). Verify tested revision, costs, timing and PHP delivery separately. |
| Contributor review | Independent trace of a PM request and a blocked mission through relevant tests | Pending second reader |
| Deployment assurances | Outbound observations, backup inventory and recovery evidence for each enabled store | Unverified |

A failed or skipped check stays visible. Reconcile these drafts against the final benchmark revision before editing shared navigation or promoting a guide.

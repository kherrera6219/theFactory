# ADR-0004: Docker Retirement Scope (`08A` Shipped Product vs `08B` CI/OCI/Helm)

Document version: 1.0.0
Last updated: 2027-01-01
Status: Provisional
Audience: Maintainers, release/CI engineers, platform owners, and v4.0 implementation agents

- **Decision ID:** `AD-4` (`Gate D0-Provisional`)
- **Approver:** Owner
- **Hardware-Matrix Supplier:** Platform Owner
- **Date:** 2027-01-01
- **Tracking Reference:** [theFactory v4.0 Master Execution Plan (`TF-26-007`)](../theFactory_v4_Master_Plan.md)

## Context

The v4.0 product promise requires removing Docker completely from the shipped Windows desktop product, installer, runtime maintenance, and generated default project templates. A tracked-file audit via `git ls-files` measured the repository's full Docker/OCI footprint:

- **20 Dockerfiles:** 7 under `services/*/Dockerfile`, 1 `apps/mission-control/Dockerfile`, 12 under `deploy/sandbox-images/*/Dockerfile`.
- **8 Compose YAML files:** `deploy/docker-compose*.yaml`.
- **18 Helm/K8s files:** 16 under `deploy/helm/thefactory/`, `scripts/validate_helm_chart.py`, and `tests/services/test_phase4_helm_and_pss_validation.py` (gated at `.github/workflows/ci.yml:69` via `--require-helm`).
- **Workflow & script hits:** `deploy/` (`15/86` files), `scripts/` (`29/73` files), `.github/workflows/` (`5/8` files — `ci.yml`, `release.yml`, `dast.yml`, `live-stack-gate.yml`, `qualification.yml`; plus `dr-drill.yml` `services.postgres` and `security.yml` `trivy-action` `scan-type: fs`), `tests/` (`43/381` files), `Makefile` (`98` hits), `services/` (`48/398` files), `apps/mission-control/` (`36/451` files).

Standard GitHub-hosted `ubuntu-latest` and `windows-latest` runners do **not** provide Hyper-V/WHPX nested virtualization. Retiring `live-stack-gate.yml` and `qualification.yml` for the Windows v4 stack requires budgeted, `--ephemeral`, self-hosted Windows virtualization runners (`AUD-09`).

## Options & Tradeoffs

| Scope Option | What Gets Removed | Windows Customer Benefit | Cost & Infrastructure Impact |
|---|---|---|---|
| **A. `08A` only (mandatory for v4.0); defer `08B`** | Zero Docker CLI, Compose, WSL2, Moby, `docker.sock`, or GHCR image pulls in the **shipped Windows desktop app, installer, maintenance utility, runtime diagnostics, and generated default project templates**. Retains `full-dedicated-agents` outside `08A` (`GAP-37`). | **100%** — satisfies the core product promise and Microsoft review criteria. | Moderate; keeps `dr-drill.yml`, `dast.yml`, `security.yml`, and Linux/K8s Helm builds intact while adding self-hosted Windows virtualization runners for v4 qualification. |
| **B. `08A` + `08B` combined** | **Also** removes Docker/OCI from **internal Linux CI artifact builders** (`docker-build`, `publish-images`, `dr-drill.yml` `postgres:16`, `dast.yml` `zaproxy/action-baseline`, `qualification.yml`, `NEXT_BUILD_TARGET: docker`, and all 18 Helm/K8s files). | **0%** additional benefit for Windows desktop customers (unless Linux/K8s server deployments are permanently retired). | High — requires replacing 20-language CI builders, ZAP DAST container, and Postgres DR service container with native/self-hosted runners and dropping Helm support. |

## Provisional Default

**Option A — `08A` mandatory for v4.0 GA; defer `08B`.**

- Do **not** schedule `08B` removal unless the Owner explicitly retires Linux/Kubernetes/Helm server deployments **and** approves the self-hosted runner replacement budget (`GAP-38`).
- Retain `origin/backup/main` (`d701c8c9`), tag `v3.0.0`, and frozen `backup/v3.1.1-docker` / tag `v3.1.1` (`768027d2`) permanently for rollback, comparison, and Phase `05` migration recovery.
- Retire `full-dedicated-agents` (37 `agent-*` containers) from v4 desktop (`08A`), serving all 70 registry roles via the condensed 4-pod worker model (`GAP-37`).

## Ratification / Tie-Breaker Criteria

To transition from `Provisional` (`D0-Provisional`) to `Accepted` (`D0-Ratified`) at Gate `D0-Ratified` (and re-confirm prior to Phase `08` execution):

| Criterion | Pass Threshold | Owner / Gate |
|---|---|---|
| `08A` exit independence | Zero Docker/WSL/Compose binaries, CLI calls, sockets, or GHCR pulls on clean Windows PC and PC with unrelated Docker installed (`Q09`) | Release Lead (`08A`) |
| Replacement CI runner readiness | Self-hosted `--ephemeral` Windows virtualization runner(s) budgeted and green before retiring `live-stack-gate.yml` / `qualification.yml` (`AUD-09`, `GAP-38`) | Platform Owner (`08`) |
| `08B` trigger (if reopened) | Explicit written Owner decision retiring Linux/K8s/Helm server target + approved CI replacement budget, recorded via superseding ADR | Owner (`08B`) |

## Consequences

- **Positive:** Delivers 100% of the Windows customer-facing Docker-free promise without taking on unbudgeted CI/Helm churn or losing `dr-drill.yml` / `dast.yml` / `security.yml` coverage during the v4 transition.
- **Negative / Risks:** Repo retains `08B` Dockerfiles/Helm/OCI workflows temporarily, requiring clear `08A` vs `08B` labeling in contributor docs (`GAP-36`) and static audits so Docker does not leak back into shipped Windows paths.
- **Scope:** Authorizes scoping Phase `08` around `08A` only; requires `D0-Ratified` (and runner budget approval) before retiring legacy CI gates.

## Non-Conflict Check (`docs/ADR_DESIGN_RECONCILIATION_2026-08-01.md`)

Confirmed **no conflict** with canonical decisions `D1–D3` in [ADR_DESIGN_RECONCILIATION_2026-08-01.md](../ADR_DESIGN_RECONCILIATION_2026-08-01.md):

- **`D1` (Single-specialist routing & contract-oracle behavioural equivalence):** Unchanged. `08A` removes Docker from shipped runtime and defaults; single-specialist routing and condensed 4-pod execution stay intact.
- **`D2` (Binary/LLVM synthesis retired; source + cryptographic evidence chain):** Unchanged. Customer project Dockerfiles are never deleted, and delivered artifacts remain source bundles plus signed evidence.
- **`D3` (EDCP bus-as-control-plane deferral):** Unchanged. Removing Docker from desktop packaging does not alter protocol-bus deferral or feature-flag gating.

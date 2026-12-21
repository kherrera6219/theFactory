# First-install and release acceptance worksheet

Document version: 2026.12.21
Last updated: 2026-12-21
Status: Draft
Audience: Independent reviewers and release maintainers

[Document ID TF-12-004](../MASTER_INDEX.md#section-12)

[Reader guide](README.md) · [Work plan](../ENTERPRISE_DOCUMENTATION_PLAN.md) | Applies to 2.5.0 at `4af89844`

Use a separate machine or clean profile for each deployment path. Preserve the original system. The checklist below is a test design. No clean installation, destructive operation or paid call is recorded as complete.

## Record before starting

- Candidate commit, installer filename and digest, OS build, Docker and Compose versions.
- Deployment path, project name, available disk, host ports and target runner images.
- Operator, date, authorization for any paid calls, spend limit and evidence location.
- Any pre-existing containers, user profiles, cached images or credentials that would affect first-launch results.

## Independent checks

Use PASS, FAIL, BLOCKED or NOT RUN for each row. Record the observed result alongside the expected one. If the reader needs undocumented help, record the missing step even if the product ultimately works.

| ID | Action | Acceptance evidence |
|---|---|---|
| WIN-01 | Follow [desktop installation](INSTALL.md#desktop) from a fresh profile. | Installer version matches the package, wizard opens, Docker checks finish, intended provider is selected and console opens. |
| WIN-02 | Close and reopen the shell. | Report tray state, retained settings and persisted project access. Do not include key values. |
| SRC-01 | Follow [source setup](INSTALL.md#source-checkout) with a new checkout. | Environment validation passes, TLS material is present and the required images exist. Record the Go and browser cases separately. |
| SRC-02 | Run [status checks](OPERATIONS.md#first-response) against the mapped ports. | Correct UI, gateway readiness and orchestrator liveness are confirmed separately. |
| USER-01 | Run the [minutes example](OPERATE.md#first-mission) with approved resources. | Record mission ID, cap, spend, extracted files and all four expected results. |
| USER-02 | Import a disposable ZIP and port it to another language. | Included files match the intended scope, both approvals are recorded and the same inputs produce equivalent behavior on both versions. |
| QC-01 | Review a recorded blocked mission without resuming it. | The reader identifies the first failing check, last tested revision, next safe action and potential cost. |
| DEV-01 | Follow the [request trace](DEVELOP.md) and compare collection from both test roots. | The reader identifies the three request boundaries, a validation error and the additional suites. Collection and execution are recorded separately. |
| DATA-01 | Rehearse recovery in isolation using the [operations guide](OPERATIONS.md). | Compare mission history, artifact digest, workspace and relevant store reads with the original. Record every untested dependency. |
| WIN-03 | On a disposable profile with a verified recovery copy, test the keep-data removal path and reinstall. | Previously created sample project and settings are available. Do not select the purge option. |
| NET-01 | For an offline claim, use an isolated deployment with approved staged resources. | Record provider, embedding, research, image, dependency and update behavior. Record attempted external access and any blocked workflow. |

## Source recheck on 21 December 2026

The [review queue](REVIEW.md) records changes since the previous observations. The console now has a health handler, both Python roots are in default discovery, the browser runner appears in the desktop image list and empty file sets produce explicit non-execution for three reviewers. The [benchmark summary](BENCHMARKS.md) distinguishes seven scorer passes from six COMPLETE states. Repeat the checks against the packaged candidate. The historical observations below do not qualify the current release.

## Local observations on 20 December 2026

These observations cover an existing workstation and a source checkout. They do not satisfy clean-machine or independent-review requirements.

| Observation | Result | Boundary |
|---|---|---|
| Windows installed file metadata | Mission Control executable 2.4.0.0 and uninstaller 2.4.0 | Installer origin, update and retention were not tested. |
| Four local HTTP requests | Console root, gateway readiness and orchestrator liveness returned 200. The old console health URL returned 404. | No authenticated task or container identity inferred. |
| Backend discovery | 2,852 tests collected across 199 files. The seven files under services/orchestrator/tests contributed 146 cases. | Collection only. No test verdicts are inferred. |
| Historical benchmark review | 42 outcomes across six dated reports matched the scoring function. | No replacement run was submitted. |
| Navigation and figures | README and handbook diagrams rendered offline. The linked setup sequence and handbook passed local link checks. | Check the final hosted presentation and full-resolution screenshot content before public release. |

## Release decision

Record the exact claim that each exercise supports. A web deployment result cannot qualify the Windows installer. A blocked test remains visible with a reason and a named reviewer. A clean run after a correction needs a new result linked to the earlier one. Publish only the conditions that were demonstrated.

| Check ID | Candidate and profile | Observed result | Verdict | Evidence reference | Reviewer and date |
|---|---|---|---|---|---|
| WIN-01 through NET-01 | Pending clean candidate | Awaiting independent review | NOT RUN | Use a separate row for each result | — |

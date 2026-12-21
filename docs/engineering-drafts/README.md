# theFactory | Reader guide

Document version: 2026.12.21
Last updated: 2026-12-21
Status: Draft
Audience: Technical evaluators, operators, contributors and maintainers

[Document ID TF-28-004](../MASTER_INDEX.md#section-28)

[Engineering handbook](../HANDBOOK.md) · [Work plan](../ENTERPRISE_DOCUMENTATION_PLAN.md) | Applies to 2.5.0 at `4af89844`

theFactory turns a software request or a selected repository snapshot into a mission. A product manager role drafts a statement of work (SOW). The operator approves the scope, the orchestrator assigns work and checks the result, and Mission Control exposes the output for review. A mission can stop for a decision before delivery. The operator still decides whether to use the result.

## Choose a starting point

| Your goal | Read first | Finish when |
|---|---|---|
| Evaluate the design | [System walkthrough](SYSTEM.md) and [role directory](ROLES.md) | You can explain what runs locally, what can leave the host and why delivery can stop. |
| Decide whether to import private source | [Security architecture](SECURITY_ARCHITECTURE.md) and [data flows](DATA_FLOWS.md) | You can identify the credential stores, execution boundary, outbound paths and evidence required for your installation. |
| Investigate an agent result | [Activation and failure handling](ACTIVATION.md) | You can distinguish a skipped role, a deterministic brief, a model response and a verified result. |
| Configure a deployment | [Configuration](CONFIGURATION.md) and [environment index](ENVIRONMENT.md) | You can locate the consumer and distinguish a sample value from an active setting. |
| Diagnose a failure | [Troubleshooting](TROUBLESHOOTING.md) | You know what to preserve and when to stop retrying. |
| Install a first copy | [Installation paths](INSTALL.md) | Mission Control opens and the intended services respond. |
| Make a small change | [First mission and repository import](OPERATE.md) | You have an exported copy, evidence and a comparison against the original. |
| Recover a blocked build | [Operator decisions](OPERATE.md#when-progress-stops) | You can distinguish a display issue, a spend decision and a failed check. |
| Join development | [Contributor walkthrough](DEVELOP.md) | You can trace a request and select tests for a change. |
| Review an assignment | [Language routing and agent activation](ROUTING.md) | You can distinguish expected roles, actual dispatch and model charges. |
| Operate or recover a stack | [Health and recovery](OPERATIONS.md) | You know which installation you are checking and what a database backup covers. |
| Assess published results | [Benchmark interpretation](BENCHMARKS.md) | You can distinguish fixture validity, task passes and exported software. |
| Qualify a new release | [Independent acceptance worksheet](QUALIFICATION.md) | You can report reproducible results with explicit limits. |
| Maintain the documentation | [Discrepancies](REVIEW.md) and [inventory](INVENTORY.md) | You can identify the controlling source and an owner for each open question. |

## Before using private source

The desktop shell, containers and project storage can run on your computer. An external model provider can still receive prompts and selected source. Embeddings, research, downloads and repository integrations have separate settings. Review the [data paths](SYSTEM.md#where-data-goes) before selecting a repository. A local inference endpoint alone does not establish an offline deployment.

## What the evidence means

A registered role describes a responsibility. A heartbeat describes availability. A recorded model call is evidence of inference. A successful provider response says nothing about whether the exported program works. Read the test result, its scope and the artifact it covers.

For an evaluation, compare two small tasks. First build a utility with known expected results. Then request a behavior-preserving port of that utility. Compare outputs, time, billed usage and the number of operator interventions. Record blocked attempts too. No performance claim is inferred from a planned benchmark.

Use the [master index](../MASTER_INDEX.md) to locate current controlled documents. These engineering notes remain drafts unless their own status says otherwise. The [review queue](REVIEW.md) separates earlier observations from current source checks and qualification still needed.

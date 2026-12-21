# Trace an agent assignment from request to evidence

Document version: 2026.12.21
Last updated: 2026-12-21
Status: Draft
Audience: Developers, support engineers and technical reviewers

[Document ID TF-10-004](../MASTER_INDEX.md#section-10)

[Reader guide](README.md) · [Work plan](../ENTERPRISE_DOCUMENTATION_PLAN.md) | Applies to 2.5.0 at `4af89844`

## Example — port Python to Go

Start with the **target** language on the approved contract. For a Python-to-Go port, the Go build route defaults to Pod B manager 18 and specialist 36. Python specialist 14 is the default for a Python target. The presence of Python files alone cannot tell you who wrote the output.

1. Compare the target with [the language map](../../services/orchestrator/orchestrator/mission_flow.py). Record the expected IDs below.
2. Inspect the CEO delegation and persisted assignment from [the build phase](../../services/orchestrator/orchestrator/mission_flow_v2/phases_build.py). Look for the assigned manager, specialist, source and rationale. Investigate overrides or fallback before calling this a routing failure.
3. Check whether the manager needed a model. An explicitly selected `prototype_mvp` with at most one logic cluster can return `deterministic_fast_path` and model `none`. A missing manager charge is expected in that case.
4. Trace the specialist to either single-shot generation or slice generation. Count actual provider calls, retries and accepted files. A later repair can invoke code generation again.
5. Check the [audit selector](../../services/orchestrator/orchestrator/llm_delegation/generators_artifacts.py) for the assigned pod. Compare its verdict with the distinct [runtime and delivery gates](SYSTEM.md#why-verified-can-still-be-blocked). For the Go example, verify behavior using the original program's inputs as well as the target's tests.

## Default language routing

Numbers refer to entries in the [role directory](ROLES.md). The 20 language keys map to 19 specialists. JavaScript and TypeScript share one. Pod E is a separate legacy discovery path, outside these target defaults.

| Pod | Manager | Auditor | Target → specialist |
|---|---:|---:|---|
| A | 12 | 13 | Python → 14, JavaScript and TypeScript → 15, Ruby → 16, PHP → 17 |
| B | 18 | 19 | C → 20, C++ → 21, Rust → 22, Zig → 23, Go → 36 |
| C | 24 | 25 | Java → 26, C# → 27, Scala → 28, Kotlin → 29 |
| D | 30 | 31 | MATLAB → 32, R → 33, Julia → 34, Mathematica → 35, Haskell → 37, OCaml → 38 |

The generic resolvers have Pod A and Python defaults for unknown inputs. Other call sites may reject an unsupported target or avoid fallback. A resolved ID alone cannot establish language support. Verify the normalized language, chosen runner and test scope.

## What causes work

| Role IDs | Where to look | What distinguishes execution from configuration |
|---|---|---|
| 01, 02 | [Intake](../../services/orchestrator/orchestrator/mission_flow_v2/phases_intake.py) | Compare approved SOW reuse with a newly generated feature contract. Check the CEO delegation separately. |
| 03 | [Throttle](../../services/orchestrator/orchestrator/broker_throttle.py) and slice generation | Compare requested parallel workers with the effective count during throttling. A concurrency calculation can run without inference. |
| 04 | [Ledger](../../services/orchestrator/orchestrator/llm_cost_ledger.py) and delivery summary | Reconcile reservations, calls and reported usage. A calculated report does not indicate a model call. |
| 05, 06, 09 | Build planning | Check output mode, stored hardware profile, scope flags for research and security, existing artifacts and enabled settings. An analysis-only request skips this pre-build path. |
| 07, 08 | [Delivery](../../services/orchestrator/orchestrator/mission_flow_v2/phases_delivery.py) | Look for existing VC strategy and compliance records before expecting new work. A strategy is distinct from a pushed commit. |
| 10, 39, 40, 41 | [Runtime](../../services/orchestrator/orchestrator/mission_flow_v2/phases_runtime.py) | Separate dependency execution, generated test data, authored tests and executed checks. Record any skip, corrected test, retry or cached result. |
| 11 | Delivery scaffold | Check for full v1 or enterprise, generated output, no existing scaffold and a mode other than analysis-only. Inspect the actual files before claiming deployment. |
| 42, 43 | Build planning and runtime review | Check visual and audio scope independently. A brief describes intended output. Inspect screenshots, test results and remaining limitations separately. |
| 44–70 | [Expanded role selection](../../services/orchestrator/orchestrator/expanded_roles.py) | Compare triggers, exclusions and feature flags with selected roles. Distinguish a deterministic brief from a paid response. |

## Verification boundary

The source review matched each of the original 43 directory entries to its named operation and checked all 20 default specialist and manager mappings. Some entries share a function. This verifies references and default routing. It does not establish execution, tool permissions or individual spend on a live mission.

For an actual investigation, retain one redacted row per action with mission ID, input revision, requested language, expected and assigned ID, activation reason, source, model if used, artifact reference, verdict and amount. Mark missing fields unknown. Do not estimate billed calls from the number of registered roles.

# theFactory engineering handbook

Document version: 2026.12.21
Last updated: 2026-12-21
Status: Reference
Audience: Evaluators, operators, contributors and maintainers

[Document ID TF-00-002](MASTER_INDEX.md#section-00)

**v2.5.0** · [Repository](../README.md) · [Master index](MASTER_INDEX.md) · [Glossary](GLOSSARY.md) · [Review status](engineering-drafts/REVIEW.md)

theFactory turns a request or a repository snapshot into a scoped software project. Review what the Product Manager proposes, approve a statement of work, monitor the build and inspect the delivered files. A blocked mission preserves a decision point. The operator decides whether to authorize more work or accept the result.

## Explore the architecture

[Open the offline explorer](atlas/index.html) or [browse the illustrated guides](atlas/README.md). Start with [system architecture](atlas/D01.md), follow [customer source code](atlas/D09.md), or inspect [all 70 roles](atlas/M02.md) and the [playbook library](atlas/M03.md). For a browser, open the local HTML file from a checkout or extracted documentation package.

## Choose a task

| I want to… | Start here | Check the result |
|---|---|---|
| Install on Windows | [Desktop installation](setup/06-windows-desktop-build-and-install.md) | Check Docker Desktop, complete setup and open the intended profile. |
| Run the source stack | [Seven setup guides](setup/README.md) | Confirm [three separate service checks](engineering-drafts/OPERATIONS.md#first-response). |
| Try a small build | [Minutes converter](engineering-drafts/OPERATE.md#first-mission) | Test normal, zero, negative and boundary inputs. |
| Change or port a ZIP | [Repository workflow](engineering-drafts/OPERATE.md#change-or-port-a-repository) | Compare the original and replacement with identical inputs. |
| Resolve a blocked mission | [Troubleshooting by symptom](engineering-drafts/TROUBLESHOOTING.md) | Identify the failed stage and the change that would justify another attempt. |
| Evaluate private deployment | [Security architecture](engineering-drafts/SECURITY_ARCHITECTURE.md) | Trace source, credentials and network destinations before importing private files. |
| Contribute to the application | [Developer walkthrough](engineering-drafts/DEVELOP.md) | Follow a PM request from UI to orchestrator and identify relevant tests. |

## What to expect

| Capability | What this version provides | What still needs proof |
|---|---|---|
| Model routing | Provider settings, role presets and overrides | Verify availability and cost with the configured provider. Planning can incur charges before a build starts. |
| Repository modernization | Scoped imports, language routing and checks against expected behavior | Access to a source dialect does not imply the original runs. Verify parity with fixtures or an executable baseline. |
| Local operation | Windows shell or web console backed by a container stack | Docker Desktop is still a Windows prerequisite for the documented desktop path. The embedded engine remains a proposal. |
| Quality control | Runtime checks, reports and blocked delivery states | Verify actual inputs, test scope and exported revision. A report alone cannot establish complete coverage. |

## Engineering reference

The [numbered index](MASTER_INDEX.md) lists every controlled guide. The walkthroughs under engineering-drafts are working references pending independent review.

| Area | Guide | Additional reference |
|---|---|---|
| Product | [Overview](00_PRODUCT_OVERVIEW.md) | [Scope and limits](WHAT_THEFACTORY_IS_AND_IS_NOT.md) |
| Getting started | [Installation paths](engineering-drafts/INSTALL.md) | [Source prerequisites](setup/01-prerequisites-and-clone.md) |
| Using the application | [Illustrated walkthrough](engineering-drafts/OPERATE.md) | [Operator manual](user/OPERATOR_GUIDE.md) |
| Architecture | [Mission lifecycle](engineering-drafts/SYSTEM.md) | [Service architecture](ARCHITECTURE.md) |
| Agents | [70 roles](engineering-drafts/ROLES.md) | [Routing](engineering-drafts/ROUTING.md) and [activation](engineering-drafts/ACTIVATION.md) |
| Development | [Contribution workflow](engineering-drafts/DEVELOP.md) | [Onboarding](DEVELOPER_ONBOARDING_GUIDE.md) |
| Interfaces | [API guide](API_INTEGRATION_GUIDE.md) | [API catalog](api/README.md) and [event envelopes](PROTOCOL_ENVELOPES.md) |
| Data | [Data flows](engineering-drafts/DATA_FLOWS.md) | [Storage](STORAGE_LAYER.md) |
| Security | [Trust boundaries](engineering-drafts/SECURITY_ARCHITECTURE.md) | [Sensitive source handling](SENSITIVE_CODE_HANDLING_POLICY.md) |
| Deployment | [Windows packaging](setup/06-windows-desktop-build-and-install.md) | [Stack profiles](setup/04-launch-and-verify-stack.md) |
| Operations | [Health and recovery](engineering-drafts/OPERATIONS.md) | [Operations runbook](OPERATIONS_RUNBOOK.md) |
| Testing | [Quality gates](TESTING_QUALITY_GATES.md) | [Independent acceptance worksheet](engineering-drafts/QUALIFICATION.md) |
| Benchmarks | [Evaluation method](engineering-drafts/BENCHMARKS.md) | [Dated scorecard](evidence/brownfield_benchmark_2026-12-21.json) |
| Troubleshooting | [Symptom guide](engineering-drafts/TROUBLESHOOTING.md) | [Error codes](ERROR_CODES.md) |
| Configuration | [Configuration guide](engineering-drafts/CONFIGURATION.md) | [Environment variables](engineering-drafts/ENVIRONMENT.md) |
| Decisions | [Governing decisions](ADR_DESIGN_RECONCILIATION_2026-08-01.md) | [Design traceability](DESIGN_TRACEABILITY.md) |
| Knowledge Lake | [Playbook inventory](knowledge/README.md) | [Ingestion design](../knowledge/INGESTION_DESIGN.md) |

## Evidence and maintenance

The linked engineering guides describe a reviewed source snapshot. Their draft status indicates pending independent qualification. Use the [acceptance worksheet](engineering-drafts/QUALIFICATION.md) for a specific release. Historical scores apply only to the recorded run.

For maintainers, the [baseline inventory](engineering-drafts/INVENTORY.md) records earlier paths. Keep benchmark artifacts and decisions at their existing locations. Update the affected guide when settings, installation steps, routing or checks change, then rerun documentation validation and record unresolved differences in the [review queue](engineering-drafts/REVIEW.md).

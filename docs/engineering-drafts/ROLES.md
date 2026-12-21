# Agent directory and declared responsibilities

Document version: 2026.12.21
Last updated: 2026-12-21
Status: Draft
Audience: Architects, operators and integration developers

[Document ID TF-05-001](../MASTER_INDEX.md#section-05)

[Reader guide](README.md) · [Work plan](../ENTERPRISE_DOCUMENTATION_PLAN.md) | Applies to 2.5.0 at `4af89844`

## Reading the roster

Each **Operator check** is recommended follow-up for the named role. It describes what to verify, not an automatic retry or a guaranteed capability. See [activation and failure handling](ACTIVATION.md) for tested examples and report limits.

A role describes a responsibility. Find its ID below and compare its declared contract with a mission trace before attributing work. For example, use AGENT-41-RQCA for a runtime block and AGENT-60-VALIDATOR for requirement evidence. For a legacy port, consult the Pod E analyst for the input dialect and a specialist for the output language.

The [registry](../../services/orchestrator/orchestrator/agent_registry.py) declares 70 roles. At this revision, 43 entries carry the `synthesized_heartbeat` label and 27 carry `shared_worker`. These are classifications, not process counts. The [integration map](../../services/orchestrator/orchestrator/agent_integrations.py) yields 13 flagship, 38 advanced, 7 production and 12 economy assignments under tiered selection. A saved override can change the effective model. A declared protocol does not establish that a message was sent.

[Persona tests](../../tests/services/test_agent_personas_registry.py) and [expanded roster tests](../../services/orchestrator/tests/test_v240_expanded_70_agent_roster.py) are starting points for a reviewer. Neither file alone demonstrates that a particular role ran on customer input.

## Find a role

| ID | Role | Group | Default tier |
|---|---|---|---|
| [AGENT-01-PM](#agent-01-pm) | PM Agent | User Interface | advanced |
| [AGENT-02-CEO](#agent-02-ceo) | CEO Agent | Executive | flagship |
| [AGENT-03-BROKER](#agent-03-broker) | API Broker | Support Ring | economy |
| [AGENT-04-ACCOUNTANT](#agent-04-accountant) | Accountant | Support Ring | economy |
| [AGENT-05-SECURITY](#agent-05-security) | Security Agent | Support Ring | flagship |
| [AGENT-06-IS](#agent-06-is) | IS Agent | Support Ring | economy |
| [AGENT-07-VC](#agent-07-vc) | Version Control Agent | Support Ring | economy |
| [AGENT-08-COMPLIANCE](#agent-08-compliance) | Compliance Agent | Support Ring | flagship |
| [AGENT-09-HW](#agent-09-hw) | Hardware-Mapping Injector | Support Ring | economy |
| [AGENT-10-TESTER](#agent-10-tester) | System Integration Tester | Support Ring | advanced |
| [AGENT-11-DEPLOY](#agent-11-deploy) | Deployment Agent | Support Ring | economy |
| [AGENT-12-PODA-MGR](#agent-12-poda-mgr) | Pod A Sub-Manager | Pod A | advanced |
| [AGENT-13-PODA-AUDIT](#agent-13-poda-audit) | Pod A QC/Audit | Pod A | economy |
| [AGENT-14-PYTHON](#agent-14-python) | Python Specialist | Pod A | advanced |
| [AGENT-15-JAVASCRIPT](#agent-15-javascript) | JavaScript Specialist | Pod A | advanced |
| [AGENT-16-RUBY](#agent-16-ruby) | Ruby Specialist | Pod A | advanced |
| [AGENT-17-PHP](#agent-17-php) | PHP Specialist | Pod A | advanced |
| [AGENT-18-PODB-MGR](#agent-18-podb-mgr) | Pod B Sub-Manager | Pod B | advanced |
| [AGENT-19-PODB-AUDIT](#agent-19-podb-audit) | Pod B QC/Audit | Pod B | economy |
| [AGENT-20-C](#agent-20-c) | C Specialist | Pod B | advanced |
| [AGENT-21-CPP](#agent-21-cpp) | C++ Specialist | Pod B | advanced |
| [AGENT-22-RUST](#agent-22-rust) | Rust Specialist | Pod B | advanced |
| [AGENT-23-ZIG](#agent-23-zig) | Zig Specialist | Pod B | advanced |
| [AGENT-24-PODC-MGR](#agent-24-podc-mgr) | Pod C Sub-Manager | Pod C | advanced |
| [AGENT-25-PODC-AUDIT](#agent-25-podc-audit) | Pod C QC/Audit | Pod C | economy |
| [AGENT-26-JAVA](#agent-26-java) | Java Specialist | Pod C | advanced |
| [AGENT-27-CSHARP](#agent-27-csharp) | C# Specialist | Pod C | advanced |
| [AGENT-28-SCALA](#agent-28-scala) | Scala Specialist | Pod C | advanced |
| [AGENT-29-KOTLIN](#agent-29-kotlin) | Kotlin Specialist | Pod C | advanced |
| [AGENT-30-PODD-MGR](#agent-30-podd-mgr) | Pod D Sub-Manager | Pod D | advanced |
| [AGENT-31-PODD-AUDIT](#agent-31-podd-audit) | Pod D QC/Audit | Pod D | economy |
| [AGENT-32-MATLAB](#agent-32-matlab) | MATLAB Specialist | Pod D | advanced |
| [AGENT-33-R](#agent-33-r) | R Specialist | Pod D | advanced |
| [AGENT-34-JULIA](#agent-34-julia) | Julia Specialist | Pod D | advanced |
| [AGENT-35-MATHEMATICA](#agent-35-mathematica) | Mathematica Specialist | Pod D | advanced |
| [AGENT-36-GO](#agent-36-go) | Go Specialist | Pod B | advanced |
| [AGENT-37-HASKELL](#agent-37-haskell) | Haskell Specialist | Pod D | advanced |
| [AGENT-38-OCAML](#agent-38-ocaml) | OCaml Specialist | Pod D | advanced |
| [AGENT-39-DEPABS](#agent-39-depabs) | Dependency Absorption Agent | Support Ring | advanced |
| [AGENT-40-TESTDATA](#agent-40-testdata) | Database and Test Data Agent | Support Ring | economy |
| [AGENT-41-RQCA](#agent-41-rqca) | Runtime QC Agent | Support Ring | flagship |
| [AGENT-42-DESIGNER](#agent-42-designer) | Frontend UI/UX & Graphics Agent | Support Ring | flagship |
| [AGENT-43-AUDIO](#agent-43-audio) | Sound, SFX & Music Agent | Support Ring | advanced |
| [AGENT-44-ARCHITECT](#agent-44-architect) | Principal Systems Architect | Support Ring | flagship |
| [AGENT-45-DATABASE](#agent-45-database) | Database Architect Agent | Support Ring | advanced |
| [AGENT-46-MIGRATION](#agent-46-migration) | Application Migration Agent | Support Ring | flagship |
| [AGENT-47-DATA-MIGRATION](#agent-47-data-migration) | Data Migration & Reconciliation Agent | Support Ring | advanced |
| [AGENT-48-PLATFORM](#agent-48-platform) | Cross-Platform Portability Agent | Support Ring | production |
| [AGENT-49-PERFORMANCE](#agent-49-performance) | Performance Engineering Agent | Support Ring | advanced |
| [AGENT-50-REVIEWER](#agent-50-reviewer) | Independent Code Reviewer Agent | Support Ring | flagship |
| [AGENT-51-DOCUMENTATION](#agent-51-documentation) | Technical Documentation & Runbook Agent | Support Ring | economy |
| [AGENT-52-ACCESSIBILITY](#agent-52-accessibility) | Accessibility (WCAG) Specialist Agent | Support Ring | production |
| [AGENT-53-LOCALIZATION](#agent-53-localization) | Localization (i18n/RTL) Agent | Support Ring | production |
| [AGENT-54-NETWORK](#agent-54-network) | Network & Disconnected Systems Agent | Support Ring | advanced |
| [AGENT-55-SRE](#agent-55-sre) | Site Reliability Engineering (SRE) Agent | Support Ring | advanced |
| [AGENT-56-PRIVACY](#agent-56-privacy) | Data Privacy & Governance Agent | Support Ring | flagship |
| [AGENT-57-GAME](#agent-57-game) | Game Simulation & Systems Design Agent | Support Ring | advanced |
| [AGENT-58-MOBILE](#agent-58-mobile) | Mobile Experience & Lifecycle Agent | Support Ring | production |
| [AGENT-59-INTEGRATION](#agent-59-integration) | External Systems Integration Agent | Support Ring | production |
| [AGENT-60-VALIDATOR](#agent-60-validator) | Independent Acceptance Validator | Support Ring | flagship |
| [AGENT-61-PODE-MGR](#agent-61-pode-mgr) | Pod E Legacy Discovery Manager | Pod E | flagship |
| [AGENT-62-PODE-AUDIT](#agent-62-pode-audit) | Pod E Legacy Traceability Auditor | Pod E | flagship |
| [AGENT-63-COBOL](#agent-63-cobol) | COBOL Legacy Analyst | Pod E | advanced |
| [AGENT-64-FORTRAN](#agent-64-fortran) | Fortran Legacy Analyst | Pod E | advanced |
| [AGENT-65-VB](#agent-65-vb) | VB6 / VBA Legacy Analyst | Pod E | production |
| [AGENT-66-PASCAL](#agent-66-pascal) | Pascal / Delphi Legacy Analyst | Pod E | production |
| [AGENT-67-RPG](#agent-67-rpg) | IBM RPG / RPGLE Legacy Analyst | Pod E | advanced |
| [AGENT-68-ASSEMBLY](#agent-68-assembly) | Assembly Legacy Analyst | Pod E | flagship |
| [AGENT-69-ADA](#agent-69-ada) | Ada Legacy Analyst | Pod E | advanced |
| [AGENT-70-MAINFRAME](#agent-70-mainframe) | Mainframe JCL / CICS Analyst | Pod E | advanced |

## Following the original roles

[Language routing](../../services/orchestrator/orchestrator/mission_flow.py) maps a target to its manager and specialist. The registry aliases TypeScript to JavaScript. For a TypeScript change check AGENT-12-PODA-MGR, AGENT-15-JAVASCRIPT and the [audit selector](../../services/orchestrator/orchestrator/llm_delegation/generators_artifacts.py) for AGENT-13-PODA-AUDIT. Review the assigned ID as well as the expected one because delegation and fallbacks can intervene.

For a support role, the function linked below identifies a relevant operation. It may be deterministic. For example, the broker can reduce parallelism without asking a model and the accountant can summarize existing ledger entries. To verify an invocation, correlate the mission ID with the recorded action, input revision, output and cost entry if applicable. Do not infer paid work from a function name.

## Contract boundaries

Roles 01–43 have no separate RoleContract object here. For those roles follow the source pointers and inspect the selected mission's dispatch, input, output and fallback logs. A missing contract does not imply unrestricted access, a fixed budget or a demonstrated tool invocation. For roles 44–70 compare contract metadata with [activation logic](../../services/orchestrator/orchestrator/expanded_roles.py). Budget and timeout entries describe declarations. Verify enforcement separately against the [spend ledger](../../services/orchestrator/orchestrator/llm_cost_ledger.py) and call site.

### AGENT-01-PM

**PM Agent** · Program manager and mission intake translation.

- Group: User Interface · interface · `synthesized_heartbeat` · advanced tier.
- Protocols: `alpha`, `omega`, `rho`.
- Consume bindings beyond heartbeat and agent state: `mission.state.complete`, `mission.state.failed`, `mission.state.queued`, `mission.state.running`, `mission.state.verified`.
- [generate_pm_feature_contract](../../services/orchestrator/orchestrator/mission_flow_v2/phases_intake.py) · request and scope → proposed feature contract. Check the actual selection and outcome in the mission record.
- **Operator check.** At scope intake, compare the returned charter with the approved SOW. Resolve missing criteria before accepting the build.

### AGENT-02-CEO

**CEO Agent** · Cross-pod orchestration and global state ownership.

- Group: Executive · executive · `synthesized_heartbeat` · flagship tier.
- Protocols: `alpha`, `beta`, `delta`, `omega`, `rho`, `sigma`.
- Publish bindings beyond heartbeat and agent state: `cluster.assigned.podA`, `cluster.assigned.podB`, `cluster.assigned.podC`, `cluster.assigned.podD`, `fusion.requested`.
- Consume bindings beyond heartbeat and agent state: `artifact.rir.rejected`, `artifact.rir.verified`, `mission.state.complete`, `mission.state.failed`, `mission.state.queued`, `mission.state.running`, `mission.state.verified`, `pod.standard.ready`.
- [generate_ceo_delegation](../../services/orchestrator/orchestrator/mission_flow_v2/phases_intake.py) · approved scope → pod delegation. Check the actual selection and outcome in the mission record.
- **Operator check.** When distributing work, check the requested target and ownership of shared files. Resolve conflicting assignments before generation.

### AGENT-03-BROKER

**API Broker** · API routing, key management, and rate-limit control.

- Group: Support Ring · support · `synthesized_heartbeat` · economy tier.
- Protocols: `omega`, `rho`.
- Publish bindings beyond heartbeat and agent state: `incident.runtime.errorlog`.
- Consume bindings beyond heartbeat and agent state: `mission.state.complete`, `mission.state.failed`, `mission.state.queued`, `mission.state.running`, `mission.state.verified`.
- [effective_parallel_workers](../../services/orchestrator/orchestrator/broker_throttle.py) · throttle state and requested workers → adjusted concurrency. Check the actual selection and outcome in the mission record.
- **Operator check.** When calls slow down, compare provider throttling with effective concurrency. Check cooldown status before increasing workers.

### AGENT-04-ACCOUNTANT

**Accountant** · Token-cost monitoring and budget enforcement.

- Group: Support Ring · support · `synthesized_heartbeat` · economy tier.
- Protocols: `omega`, `rho`, `sigma`.
- Consume bindings beyond heartbeat and agent state: `mission.state.complete`, `mission.state.failed`, `mission.state.queued`, `mission.state.running`, `mission.state.verified`.
- [build_cost_efficiency_report](../../services/orchestrator/orchestrator/mission_flow_v2/phases_delivery.py) · usage records → cost report. Check the actual selection and outcome in the mission record.
- **Operator check.** When spend pauses a mission, reconcile reservations with completed calls. Record budget approval before continuing.

### AGENT-05-SECURITY

**Security Agent** · Security scanning and threat detection.

- Group: Support Ring · support · `synthesized_heartbeat` · flagship tier.
- Protocols: `delta`, `omega`, `rho`, `sigma`.
- Consume bindings beyond heartbeat and agent state: `mission.state.complete`, `mission.state.failed`, `mission.state.queued`, `mission.state.running`, `mission.state.verified`.
- [generate_security_architecture_spec](../../services/orchestrator/orchestrator/mission_flow_v2/phases_build.py) · mission requirements → security design. Check the actual selection and outcome in the mission record.
- **Operator check.** For sensitive scope, compare the security specification with the latest runtime security report. Hold unresolved findings for review.

### AGENT-06-IS

**IS Agent** · Knowledge indexing and standards updates.

- Group: Support Ring · support · `synthesized_heartbeat` · economy tier.
- Protocols: `omega`, `rho`, `sigma`.
- Consume bindings beyond heartbeat and agent state: `artifact.rir.verified`, `mission.state.complete`, `mission.state.failed`, `mission.state.queued`, `mission.state.running`, `mission.state.verified`, `pod.standard.ready`.
- [generate_standards_dossier](../../services/orchestrator/orchestrator/mission_flow_v2/phases_build.py) · domain and scope → standards dossier. Check the actual selection and outcome in the mission record.
- **Operator check.** When standards research is requested, check the dossier's source and date. Mark unsupported statements unverified.

### AGENT-07-VC

**Version Control Agent** · Commit strategy, rollback, and provenance traceability.

- Group: Support Ring · support · `synthesized_heartbeat` · economy tier.
- Protocols: `omega`, `rho`, `sigma`.
- Consume bindings beyond heartbeat and agent state: `mission.state.complete`, `mission.state.failed`, `mission.state.queued`, `mission.state.running`, `mission.state.verified`.
- [generate_vc_commit_strategy](../../services/orchestrator/orchestrator/mission_flow_v2/phases_delivery.py) · workspace context → proposed commit strategy. Check the actual selection and outcome in the mission record.
- **Operator check.** For a delivery change, compare the proposed strategy with the actual diff. Do not infer a remote push from a changelog.

### AGENT-08-COMPLIANCE

**Compliance Agent** · License compatibility and legal provenance checks.

- Group: Support Ring · support · `synthesized_heartbeat` · flagship tier.
- Protocols: `delta`, `omega`, `rho`, `sigma`.
- Consume bindings beyond heartbeat and agent state: `mission.state.complete`, `mission.state.failed`, `mission.state.queued`, `mission.state.running`, `mission.state.verified`.
- [generate_compliance_assessment](../../services/orchestrator/orchestrator/mission_flow_v2/phases_delivery.py) · delivery evidence → compliance assessment. Check the actual selection and outcome in the mission record.
- **Operator check.** When reviewing obligations, identify the exact dependency and policy evidence. Refer unresolved license decisions to the owner.

### AGENT-09-HW

**Hardware-Mapping Injector** · Reserved: target-profile hints for generation (no compilation role).

- Group: Support Ring · support · `synthesized_heartbeat` · economy tier.
- Protocols: `omega`, `rho`, `sigma`.
- Consume bindings beyond heartbeat and agent state: `cluster.assigned.podB`, `mission.state.complete`, `mission.state.failed`, `mission.state.queued`, `mission.state.running`, `mission.state.verified`.
- [resolve_hw_target_profile](../../services/orchestrator/orchestrator/mission_flow_v2/phases_build.py) · target context → runtime profile. Check the actual selection and outcome in the mission record.
- **Operator check.** When applying the target profile, compare it with the user's deployment environment. Correct an incompatible target before tuning.

### AGENT-10-TESTER

**System Integration Tester** · End-to-end validation and performance benchmarking.

- Group: Support Ring · support · `synthesized_heartbeat` · advanced tier.
- Protocols: `delta`, `omega`, `rho`, `sigma`.
- Publish bindings beyond heartbeat and agent state: `incident.runtime.errorlog`.
- Consume bindings beyond heartbeat and agent state: `artifact.rir.rejected`, `artifact.rir.verified`, `mission.state.complete`, `mission.state.failed`, `mission.state.queued`, `mission.state.running`, `mission.state.verified`.
- [generate_integration_tests](../../services/orchestrator/orchestrator/mission_flow_v2/phases_runtime.py) · application contract → integration tests. Check the actual selection and outcome in the mission record.
- **Operator check.** When a test fails, separate a malformed test from an implementation error. Preserve the expected outcome through test repair.

### AGENT-11-DEPLOY

**Deployment Agent** · Artifact packaging, delivery, and environment setup.

- Group: Support Ring · support · `synthesized_heartbeat` · economy tier.
- Protocols: `omega`, `rho`, `sigma`.
- Consume bindings beyond heartbeat and agent state: `mission.state.complete`, `mission.state.failed`, `mission.state.queued`, `mission.state.running`, `mission.state.verified`, `pod.standard.ready`.
- [generate_deploy_scaffold](../../services/orchestrator/orchestrator/mission_flow_v2/phases_delivery.py) · project metadata → deployment scaffold. Check the actual selection and outcome in the mission record.
- **Operator check.** For a deployment scaffold, verify the actual entrypoint and generated paths. Test packaging independently before claiming deployment.

### AGENT-12-PODA-MGR

**Pod A Sub-Manager** · Coordinate dynamic-language extraction and fusion in Pod A.

- Group: Pod A · pod_manager · `shared_worker` · advanced tier.
- Protocols: `alpha`, `beta`, `delta`, `rho`.
- Publish bindings beyond heartbeat and agent state: `fusion.requested`, `pod.standard.ready`.
- Consume bindings beyond heartbeat and agent state: `artifact.rir.rejected`, `artifact.rir.verified`, `cluster.assigned.podA`.
- [generate_pod_manager_delegation](../../services/orchestrator/orchestrator/mission_flow_v2/phases_build.py) · routed requirements → specialist delegation. Check the actual selection and outcome in the mission record.
- **Operator check.** When routing scripts, confirm the normalized target and whether the prototype shortcut applied. Check that TypeScript maps to role 15.

### AGENT-13-PODA-AUDIT

**Pod A QC/Audit** · Verify Pod A LogicNodes before pod-level release.

- Group: Pod A · pod_audit · `shared_worker` · economy tier.
- Protocols: `delta`, `sigma`, `rho`.
- Publish bindings beyond heartbeat and agent state: `artifact.rir.rejected`, `artifact.rir.verified`.
- Consume bindings beyond heartbeat and agent state: `artifact.rir.submitted`, `cluster.assigned.podA`.
- [generate_pod_audit_verdict](../../services/orchestrator/orchestrator/mission_flow_v2/phases_build.py) · review context → pod verdict for Delta. Check the actual selection and outcome in the mission record.
- **Operator check.** For Pod A review, verify imports and runtime entrypoints against the selected interpreter. Request the matching audit verdict.

### AGENT-14-PYTHON

**Python Specialist** · Extract computational intent from Python workloads.

- Group: Pod A · specialist · `shared_worker` · advanced tier.
- Protocols: `beta`, `delta`, `sigma`, `rho`.
- Specialties: `python`.
- Publish bindings beyond heartbeat and agent state: `artifact.rir.submitted`.
- Consume bindings beyond heartbeat and agent state: `cluster.assigned.podA`, `mission.state.running`.
- [generate_code_from_contract](../../services/orchestrator/orchestrator/mission_flow_v2/phases_build.py) · assigned python contract → generated source for review. Check the actual selection and outcome in the mission record.
- **Operator check.** For Python output, compare the interpreter and installed dependencies with the manifest. Reproduce the first failed import.

### AGENT-15-JAVASCRIPT

**JavaScript Specialist** · Extract computational intent from JavaScript/TypeScript workloads.

- Group: Pod A · specialist · `shared_worker` · advanced tier.
- Protocols: `beta`, `delta`, `sigma`, `rho`.
- Specialties: `javascript`.
- Publish bindings beyond heartbeat and agent state: `artifact.rir.submitted`.
- Consume bindings beyond heartbeat and agent state: `cluster.assigned.podA`, `mission.state.running`.
- [generate_code_from_contract](../../services/orchestrator/orchestrator/mission_flow_v2/phases_build.py) · assigned javascript contract → generated source for review. Check the actual selection and outcome in the mission record.
- **Operator check.** For JavaScript or TypeScript, separate missing packages from type errors. Require a real dependency run after a stubbed check.

### AGENT-16-RUBY

**Ruby Specialist** · Extract computational intent from Ruby workloads.

- Group: Pod A · specialist · `shared_worker` · advanced tier.
- Protocols: `beta`, `delta`, `sigma`, `rho`.
- Specialties: `ruby`.
- Publish bindings beyond heartbeat and agent state: `artifact.rir.submitted`.
- Consume bindings beyond heartbeat and agent state: `cluster.assigned.podA`, `mission.state.running`.
- [generate_code_from_contract](../../services/orchestrator/orchestrator/mission_flow_v2/phases_build.py) · assigned ruby contract → generated source for review. Check the actual selection and outcome in the mission record.
- **Operator check.** For Ruby, verify the runtime and resolved gems before attributing a load error to source changes.

### AGENT-17-PHP

**PHP Specialist** · Extract computational intent from PHP workloads.

- Group: Pod A · specialist · `shared_worker` · advanced tier.
- Protocols: `beta`, `delta`, `sigma`, `rho`.
- Specialties: `php`.
- Publish bindings beyond heartbeat and agent state: `artifact.rir.submitted`.
- Consume bindings beyond heartbeat and agent state: `cluster.assigned.podA`, `mission.state.running`.
- [generate_code_from_contract](../../services/orchestrator/orchestrator/mission_flow_v2/phases_build.py) · assigned php contract → generated source for review. Check the actual selection and outcome in the mission record.
- **Operator check.** For PHP, check interpreter extensions and autoload configuration before retrying an entrypoint.

### AGENT-18-PODB-MGR

**Pod B Sub-Manager** · Coordinate systems-language extraction and fusion in Pod B.

- Group: Pod B · pod_manager · `shared_worker` · advanced tier.
- Protocols: `alpha`, `beta`, `delta`, `rho`.
- Publish bindings beyond heartbeat and agent state: `fusion.requested`, `pod.standard.ready`.
- Consume bindings beyond heartbeat and agent state: `artifact.rir.rejected`, `artifact.rir.verified`, `cluster.assigned.podB`.
- [generate_pod_manager_delegation](../../services/orchestrator/orchestrator/mission_flow_v2/phases_build.py) · routed requirements → specialist delegation. Check the actual selection and outcome in the mission record.
- **Operator check.** When assigning native code, match the requested compiler and target architecture to the chosen specialist.

### AGENT-19-PODB-AUDIT

**Pod B QC/Audit** · Verify Pod B LogicNodes before pod-level release.

- Group: Pod B · pod_audit · `shared_worker` · economy tier.
- Protocols: `delta`, `sigma`, `rho`.
- Publish bindings beyond heartbeat and agent state: `artifact.rir.rejected`, `artifact.rir.verified`.
- Consume bindings beyond heartbeat and agent state: `artifact.rir.submitted`, `cluster.assigned.podB`.
- [generate_pod_audit_verdict](../../services/orchestrator/orchestrator/mission_flow_v2/phases_build.py) · review context → pod verdict for Delta. Check the actual selection and outcome in the mission record.
- **Operator check.** For Pod B review, distinguish compilation, linking and runtime checks. Request evidence for whichever stage did not run.

### AGENT-20-C

**C Specialist** · Extract computational intent from C workloads.

- Group: Pod B · specialist · `shared_worker` · advanced tier.
- Protocols: `beta`, `delta`, `sigma`, `rho`.
- Specialties: `c`.
- Publish bindings beyond heartbeat and agent state: `artifact.rir.submitted`.
- Consume bindings beyond heartbeat and agent state: `cluster.assigned.podB`, `mission.state.running`.
- [generate_code_from_contract](../../services/orchestrator/orchestrator/mission_flow_v2/phases_build.py) · assigned c contract → generated source for review. Check the actual selection and outcome in the mission record.
- **Operator check.** For C, verify the language standard and headers. Compare boundary inputs with a known output before accepting a repair.

### AGENT-21-CPP

**C++ Specialist** · Extract computational intent from C++ workloads.

- Group: Pod B · specialist · `shared_worker` · advanced tier.
- Protocols: `beta`, `delta`, `sigma`, `rho`.
- Specialties: `cpp`.
- Publish bindings beyond heartbeat and agent state: `artifact.rir.submitted`.
- Consume bindings beyond heartbeat and agent state: `cluster.assigned.podB`, `mission.state.running`.
- [generate_code_from_contract](../../services/orchestrator/orchestrator/mission_flow_v2/phases_build.py) · assigned cpp contract → generated source for review. Check the actual selection and outcome in the mission record.
- **Operator check.** For C++, check compiler dialect and link inputs separately. A compiled object alone cannot demonstrate the final program runs.

### AGENT-22-RUST

**Rust Specialist** · Extract computational intent from Rust workloads.

- Group: Pod B · specialist · `shared_worker` · advanced tier.
- Protocols: `beta`, `delta`, `sigma`, `rho`.
- Specialties: `rust`.
- Publish bindings beyond heartbeat and agent state: `artifact.rir.submitted`.
- Consume bindings beyond heartbeat and agent state: `cluster.assigned.podB`, `mission.state.running`.
- [generate_code_from_contract](../../services/orchestrator/orchestrator/mission_flow_v2/phases_build.py) · assigned rust contract → generated source for review. Check the actual selection and outcome in the mission record.
- **Operator check.** For Rust, inspect toolchain and dependency availability before changing ownership or lifetime logic.

### AGENT-23-ZIG

**Zig Specialist** · Extract computational intent from Zig workloads.

- Group: Pod B · specialist · `shared_worker` · advanced tier.
- Protocols: `beta`, `delta`, `sigma`, `rho`.
- Specialties: `zig`.
- Publish bindings beyond heartbeat and agent state: `artifact.rir.submitted`.
- Consume bindings beyond heartbeat and agent state: `cluster.assigned.podB`, `mission.state.running`.
- [generate_code_from_contract](../../services/orchestrator/orchestrator/mission_flow_v2/phases_build.py) · assigned zig contract → generated source for review. Check the actual selection and outcome in the mission record.
- **Operator check.** For Zig, record the compiler version and target triple before comparing incompatible build APIs.

### AGENT-24-PODC-MGR

**Pod C Sub-Manager** · Coordinate enterprise-language extraction and fusion in Pod C.

- Group: Pod C · pod_manager · `shared_worker` · advanced tier.
- Protocols: `alpha`, `beta`, `delta`, `rho`.
- Publish bindings beyond heartbeat and agent state: `fusion.requested`, `pod.standard.ready`.
- Consume bindings beyond heartbeat and agent state: `artifact.rir.rejected`, `artifact.rir.verified`, `cluster.assigned.podC`.
- [generate_pod_manager_delegation](../../services/orchestrator/orchestrator/mission_flow_v2/phases_build.py) · routed requirements → specialist delegation. Check the actual selection and outcome in the mission record.
- **Operator check.** When assigning a managed-language project, confirm runtime family and build system against the selected target.

### AGENT-25-PODC-AUDIT

**Pod C QC/Audit** · Verify Pod C LogicNodes before pod-level release.

- Group: Pod C · pod_audit · `shared_worker` · economy tier.
- Protocols: `delta`, `sigma`, `rho`.
- Publish bindings beyond heartbeat and agent state: `artifact.rir.rejected`, `artifact.rir.verified`.
- Consume bindings beyond heartbeat and agent state: `artifact.rir.submitted`, `cluster.assigned.podC`.
- [generate_pod_audit_verdict](../../services/orchestrator/orchestrator/mission_flow_v2/phases_build.py) · review context → pod verdict for Delta. Check the actual selection and outcome in the mission record.
- **Operator check.** For Pod C review, check whether tests ran on the intended JVM or CLR version. Request test counts as well as build status.

### AGENT-26-JAVA

**Java Specialist** · Extract computational intent from Java workloads.

- Group: Pod C · specialist · `shared_worker` · advanced tier.
- Protocols: `beta`, `delta`, `sigma`, `rho`.
- Specialties: `java`.
- Publish bindings beyond heartbeat and agent state: `artifact.rir.submitted`.
- Consume bindings beyond heartbeat and agent state: `cluster.assigned.podC`, `mission.state.running`.
- [generate_code_from_contract](../../services/orchestrator/orchestrator/mission_flow_v2/phases_build.py) · assigned java contract → generated source for review. Check the actual selection and outcome in the mission record.
- **Operator check.** For Java, check JDK level, package layout and dependency cache before retrying the build.

### AGENT-27-CSHARP

**C# Specialist** · Extract computational intent from C# workloads.

- Group: Pod C · specialist · `shared_worker` · advanced tier.
- Protocols: `beta`, `delta`, `sigma`, `rho`.
- Specialties: `csharp`.
- Publish bindings beyond heartbeat and agent state: `artifact.rir.submitted`.
- Consume bindings beyond heartbeat and agent state: `cluster.assigned.podC`, `mission.state.running`.
- [generate_code_from_contract](../../services/orchestrator/orchestrator/mission_flow_v2/phases_build.py) · assigned csharp contract → generated source for review. Check the actual selection and outcome in the mission record.
- **Operator check.** For C#, compare target framework with the installed SDK. Check restore and test outcomes separately.

### AGENT-28-SCALA

**Scala Specialist** · Extract computational intent from Scala workloads.

- Group: Pod C · specialist · `shared_worker` · advanced tier.
- Protocols: `beta`, `delta`, `sigma`, `rho`.
- Specialties: `scala`.
- Publish bindings beyond heartbeat and agent state: `artifact.rir.submitted`.
- Consume bindings beyond heartbeat and agent state: `cluster.assigned.podC`, `mission.state.running`.
- [generate_code_from_contract](../../services/orchestrator/orchestrator/mission_flow_v2/phases_build.py) · assigned scala contract → generated source for review. Check the actual selection and outcome in the mission record.
- **Operator check.** For Scala, compare Scala and JVM versions with compiled dependencies before interpreting binary incompatibilities.

### AGENT-29-KOTLIN

**Kotlin Specialist** · Extract computational intent from Kotlin workloads.

- Group: Pod C · specialist · `shared_worker` · advanced tier.
- Protocols: `beta`, `delta`, `sigma`, `rho`.
- Specialties: `kotlin`.
- Publish bindings beyond heartbeat and agent state: `artifact.rir.submitted`.
- Consume bindings beyond heartbeat and agent state: `cluster.assigned.podC`, `mission.state.running`.
- [generate_code_from_contract](../../services/orchestrator/orchestrator/mission_flow_v2/phases_build.py) · assigned kotlin contract → generated source for review. Check the actual selection and outcome in the mission record.
- **Operator check.** For Kotlin, check the selected platform and JVM target before accepting results from another runtime.

### AGENT-30-PODD-MGR

**Pod D Sub-Manager** · Coordinate mathematical and functional language extraction and fusion in Pod D.

- Group: Pod D · pod_manager · `shared_worker` · advanced tier.
- Protocols: `alpha`, `beta`, `delta`, `rho`.
- Publish bindings beyond heartbeat and agent state: `fusion.requested`, `pod.standard.ready`.
- Consume bindings beyond heartbeat and agent state: `artifact.rir.rejected`, `artifact.rir.verified`, `cluster.assigned.podD`.
- [generate_pod_manager_delegation](../../services/orchestrator/orchestrator/mission_flow_v2/phases_build.py) · routed requirements → specialist delegation. Check the actual selection and outcome in the mission record.
- **Operator check.** For numerical or functional work, establish whether the expected result is exact or tolerance-based before delegating.

### AGENT-31-PODD-AUDIT

**Pod D QC/Audit** · Verify Pod D LogicNodes before pod-level release.

- Group: Pod D · pod_audit · `shared_worker` · economy tier.
- Protocols: `delta`, `sigma`, `rho`.
- Publish bindings beyond heartbeat and agent state: `artifact.rir.rejected`, `artifact.rir.verified`.
- Consume bindings beyond heartbeat and agent state: `artifact.rir.submitted`, `cluster.assigned.podD`.
- [generate_pod_audit_verdict](../../services/orchestrator/orchestrator/mission_flow_v2/phases_build.py) · review context → pod verdict for Delta. Check the actual selection and outcome in the mission record.
- **Operator check.** For Pod D review, verify representative inputs, precision and domain assumptions. Document any unavailable execution environment.

### AGENT-32-MATLAB

**MATLAB Specialist** · Extract computational intent from MATLAB workloads.

- Group: Pod D · specialist · `shared_worker` · advanced tier.
- Protocols: `beta`, `delta`, `sigma`, `rho`.
- Specialties: `matlab`.
- Publish bindings beyond heartbeat and agent state: `artifact.rir.submitted`.
- Consume bindings beyond heartbeat and agent state: `cluster.assigned.podD`, `mission.state.running`.
- [generate_code_from_contract](../../services/orchestrator/orchestrator/mission_flow_v2/phases_build.py) · assigned matlab contract → generated source for review. Check the actual selection and outcome in the mission record.
- **Operator check.** For MATLAB, record runtime and toolbox availability. Check array shapes and tolerances against a reference case.

### AGENT-33-R

**R Specialist** · Extract computational intent from R workloads.

- Group: Pod D · specialist · `shared_worker` · advanced tier.
- Protocols: `beta`, `delta`, `sigma`, `rho`.
- Specialties: `r`.
- Publish bindings beyond heartbeat and agent state: `artifact.rir.submitted`.
- Consume bindings beyond heartbeat and agent state: `cluster.assigned.podD`, `mission.state.running`.
- [generate_code_from_contract](../../services/orchestrator/orchestrator/mission_flow_v2/phases_build.py) · assigned r contract → generated source for review. Check the actual selection and outcome in the mission record.
- **Operator check.** For R, verify package versions and missing-value semantics. Record the seed for stochastic comparisons.

### AGENT-34-JULIA

**Julia Specialist** · Extract computational intent from Julia workloads.

- Group: Pod D · specialist · `shared_worker` · advanced tier.
- Protocols: `beta`, `delta`, `sigma`, `rho`.
- Specialties: `julia`.
- Publish bindings beyond heartbeat and agent state: `artifact.rir.submitted`.
- Consume bindings beyond heartbeat and agent state: `cluster.assigned.podD`, `mission.state.running`.
- [generate_code_from_contract](../../services/orchestrator/orchestrator/mission_flow_v2/phases_build.py) · assigned julia contract → generated source for review. Check the actual selection and outcome in the mission record.
- **Operator check.** For Julia, inspect the active project environment and numeric types before retrying a reproducibility failure.

### AGENT-35-MATHEMATICA

**Mathematica Specialist** · Extract computational intent from Mathematica workloads.

- Group: Pod D · specialist · `shared_worker` · advanced tier.
- Protocols: `beta`, `delta`, `sigma`, `rho`.
- Specialties: `mathematica`.
- Publish bindings beyond heartbeat and agent state: `artifact.rir.submitted`.
- Consume bindings beyond heartbeat and agent state: `cluster.assigned.podD`, `mission.state.running`.
- [generate_code_from_contract](../../services/orchestrator/orchestrator/mission_flow_v2/phases_build.py) · assigned mathematica contract → generated source for review. Check the actual selection and outcome in the mission record.
- **Operator check.** For Mathematica, confirm an executable kernel and required packages. Mark a source-only check as unexecuted behavior.

### AGENT-36-GO

**Go Specialist** · Extract computational intent from Go workloads.

- Group: Pod B · specialist · `shared_worker` · advanced tier.
- Protocols: `beta`, `delta`, `sigma`, `rho`.
- Specialties: `go`.
- Publish bindings beyond heartbeat and agent state: `artifact.rir.submitted`.
- Consume bindings beyond heartbeat and agent state: `cluster.assigned.podB`, `mission.state.running`.
- [generate_code_from_contract](../../services/orchestrator/orchestrator/mission_flow_v2/phases_build.py) · assigned go contract → generated source for review. Check the actual selection and outcome in the mission record.
- **Operator check.** For Go, distinguish a missing runner image or module cache from a source error. Check package tests on the target platform.

### AGENT-37-HASKELL

**Haskell Specialist** · Extract computational intent from Haskell workloads.

- Group: Pod D · specialist · `shared_worker` · advanced tier.
- Protocols: `beta`, `delta`, `sigma`, `rho`.
- Specialties: `haskell`.
- Publish bindings beyond heartbeat and agent state: `artifact.rir.submitted`.
- Consume bindings beyond heartbeat and agent state: `cluster.assigned.podD`, `mission.state.running`.
- [generate_code_from_contract](../../services/orchestrator/orchestrator/mission_flow_v2/phases_build.py) · assigned haskell contract → generated source for review. Check the actual selection and outcome in the mission record.
- **Operator check.** For Haskell, verify compiler and package set before diagnosing the first type error.

### AGENT-38-OCAML

**OCaml Specialist** · Extract computational intent from OCaml workloads.

- Group: Pod D · specialist · `shared_worker` · advanced tier.
- Protocols: `beta`, `delta`, `sigma`, `rho`.
- Specialties: `ocaml`.
- Publish bindings beyond heartbeat and agent state: `artifact.rir.submitted`.
- Consume bindings beyond heartbeat and agent state: `cluster.assigned.podD`, `mission.state.running`.
- [generate_code_from_contract](../../services/orchestrator/orchestrator/mission_flow_v2/phases_build.py) · assigned ocaml contract → generated source for review. Check the actual selection and outcome in the mission record.
- **Operator check.** For OCaml, check the compiler switch and build context before changing module references.

### AGENT-39-DEPABS

**Dependency Absorption Agent** · Dependency absorption: intent extraction, equivalence planning, and SBOM delta.

- Group: Support Ring · support · `synthesized_heartbeat` · advanced tier.
- Protocols: `delta`, `omega`, `rho`, `sigma`.
- Publish bindings beyond heartbeat and agent state: `dependency.absorption.plan`, `dependency.absorption.report`, `dependency.sbom.delta`.
- Consume bindings beyond heartbeat and agent state: `artifact.rir.submitted`, `mission.state.complete`, `mission.state.failed`, `mission.state.queued`, `mission.state.running`, `mission.state.verified`.
- [execute_absorption](../../services/orchestrator/orchestrator/mission_flow_v2/phases_runtime.py) · dependency plan → execution report. Check the actual selection and outcome in the mission record.
- **Operator check.** When absorption fails, identify the manifest, requested package version and approved provisioning source. Preserve the dependency report.

### AGENT-40-TESTDATA

**Database and Test Data Agent** · Ephemeral test environment provisioning, schema setup, and synthetic data generation.

- Group: Support Ring · support · `synthesized_heartbeat` · economy tier.
- Protocols: `omega`, `rho`, `sigma`.
- Publish bindings beyond heartbeat and agent state: `test.environment.ready`, `test.environment.torn_down`.
- Consume bindings beyond heartbeat and agent state: `mission.state.complete`, `mission.state.failed`, `mission.state.queued`, `mission.state.running`, `mission.state.verified`.
- [generate_testdata_manifest](../../services/orchestrator/orchestrator/mission_flow_v2/phases_runtime.py) · test context → input manifest. Check the actual selection and outcome in the mission record.
- **Operator check.** For missing boundary coverage, compare the test-data manifest with the actual cases consumed by the tester.

### AGENT-41-RQCA

**Runtime QC Agent** · AI-driven browser and CLI runtime quality control in ephemeral sandbox environments.

- Group: Support Ring · support · `synthesized_heartbeat` · flagship tier.
- Protocols: `delta`, `omega`, `rho`, `sigma`.
- Publish bindings beyond heartbeat and agent state: `runtime.qc.report`, `runtime.qc.verdict`.
- Consume bindings beyond heartbeat and agent state: `mission.state.complete`, `mission.state.failed`, `mission.state.queued`, `mission.state.running`, `mission.state.verified`.
- [run_runtime_qc](../../services/orchestrator/orchestrator/mission_flow_v2/phases_runtime.py) · generated project and tests → execution verdict. Check the actual selection and outcome in the mission record.
- **Operator check.** On a block, retain the first diagnostic, executed scope and tested revision. Avoid repeating unchanged failures.

### AGENT-42-DESIGNER

**Frontend UI/UX & Graphics Agent** · User stories, user journeys, UI/UX design systems, modern visual art direction, Canvas/SVG/CSS graphics specification, and multimodal screenshot visual/UX QC.

- Group: Support Ring · support · `synthesized_heartbeat` · flagship tier.
- Protocols: `omega`, `rho`, `sigma`.
- Consume bindings beyond heartbeat and agent state: `mission.state.complete`, `mission.state.failed`, `mission.state.queued`, `mission.state.running`, `mission.state.verified`.
- [generate_visual_design_brief](../../services/orchestrator/orchestrator/mission_flow_v2/phases_build.py) · design context → visual brief. Check the actual selection and outcome in the mission record.
- **Operator check.** When visual checks are requested, compare the design brief with rendered states and record the exact interaction that failed.

### AGENT-43-AUDIO

**Sound, SFX & Music Agent** · Procedural Web Audio synthesis, journey-mapped SFX palettes, adaptive background music, volume/mute UX, and runtime audio verification.

- Group: Support Ring · support · `synthesized_heartbeat` · advanced tier.
- Protocols: `beta`, `omega`, `rho`, `sigma`.
- Consume bindings beyond heartbeat and agent state: `mission.state.complete`, `mission.state.failed`, `mission.state.queued`, `mission.state.running`, `mission.state.verified`.
- [generate_audio_design_brief](../../services/orchestrator/orchestrator/mission_flow_v2/phases_build.py) · audio requirements → audio brief. Check the actual selection and outcome in the mission record.
- **Operator check.** For audio scope, verify actual playback after a user gesture and check mute behavior. A brief alone cannot validate sound.

### AGENT-44-ARCHITECT

**Principal Systems Architect** · Architecture decision records, component maps, shared schemas, dependency order, and slice file ownership before expensive builds.

- Group: Support Ring · support · `synthesized_heartbeat` · flagship tier.
- Protocols: `alpha`, `beta`, `sigma`, `rho`.
- Publish bindings beyond heartbeat and agent state: `architecture.blueprint.ready`.
- Consume bindings beyond heartbeat and agent state: `mission.state.complete`, `mission.state.failed`, `mission.state.queued`, `mission.state.running`, `mission.state.verified`.
- Triggers: `multi_component`, `port`, `import_modernize`, `multi_os`, `architecture_change`. Exclusions: `single_file_calculator`, `analyze_only`.
- Inputs: `feature_contract`, `prompt`. Allowed tools: `read_workspace`, `knowledge_lake`.
- Output: `architecture_blueprint.v1`. Authority: `interface_contracts_and_file_ownership`.
- Evidence: `component_map_and_dependency_dag`.
- Declared budget: USD 0.35 · timeout 120s · fallback `deterministic_structured_brief`.
- Rollout: phase 1 · `EXPANDED_ROSTER_ENABLED`. [Inspect selection](../../services/orchestrator/orchestrator/expanded_roles.py).
- **Operator check.** If ownership is ambiguous, resolve shared interfaces and file boundaries before allowing dependent slices to proceed.

### AGENT-45-DATABASE

**Database Architect Agent** · Relational/document schema design, keys, constraints, transaction boundaries, and index rationale.

- Group: Support Ring · support · `synthesized_heartbeat` · advanced tier.
- Protocols: `beta`, `delta`, `sigma`, `rho`.
- Publish bindings beyond heartbeat and agent state: `schema.contract.ready`.
- Consume bindings beyond heartbeat and agent state: `architecture.blueprint.ready`, `mission.state.complete`, `mission.state.failed`, `mission.state.queued`, `mission.state.running`, `mission.state.verified`.
- Triggers: `sql`, `sqlite`, `postgres`, `mysql`, `mongodb`, `schema`, `database`, `acid`, `persistence`. Exclusions: `stateless_cli`, `single_file_calculator`.
- Inputs: `feature_contract`, `prompt`. Allowed tools: `read_workspace`, `knowledge_lake`.
- Output: `specialty_brief.v1`. Authority: `schema_constraints_and_indexes`.
- Evidence: `integrity_check_specifications`.
- Declared budget: USD 0.25 · timeout 90s · fallback `deterministic_structured_brief`.
- Rollout: phase 2 · `EXPANDED_ROSTER_ENABLED`. [Inspect selection](../../services/orchestrator/orchestrator/expanded_roles.py).
- **Operator check.** If persistent data is in scope, compare the schema and migration order with a disposable store before applying changes.

### AGENT-46-MIGRATION

**Application Migration Agent** · Read-only source inventory, business-rule extraction, dependency replacements, preservation cases, and rollback checkpoints.

- Group: Support Ring · support · `synthesized_heartbeat` · flagship tier.
- Protocols: `beta`, `delta`, `sigma`, `rho`.
- Publish bindings beyond heartbeat and agent state: `migration.plan.ready`.
- Consume bindings beyond heartbeat and agent state: `legacy.discovery.ready`, `mission.state.complete`, `mission.state.failed`, `mission.state.queued`, `mission.state.running`, `mission.state.verified`.
- Triggers: `port`, `import_modernize`, `legacy_rewrite`. Exclusions: `greenfield_simple`, `single_file_calculator`.
- Inputs: `source_code`, `feature_contract`. Allowed tools: `read_workspace`, `knowledge_lake`.
- Output: `specialty_brief.v1`. Authority: `preservation_mapping_and_rollback_checkpoints`.
- Evidence: `source_rule_inventory`.
- Declared budget: USD 0.35 · timeout 90s · fallback `deterministic_structured_brief`.
- Rollout: phase 2 · `EXPANDED_ROSTER_ENABLED`. [Inspect selection](../../services/orchestrator/orchestrator/expanded_roles.py).
- **Operator check.** For a port, list preserved behaviors and approved differences. Obtain reference outputs for every unverified path.

### AGENT-47-DATA-MIGRATION

**Data Migration & Reconciliation Agent** · Historical data field mapping, restartable ETL import, reconciliation, rejected-record logging, and rollback rehearsal.

- Group: Support Ring · support · `synthesized_heartbeat` · advanced tier.
- Protocols: `delta`, `sigma`, `rho`.
- Publish bindings beyond heartbeat and agent state: `data.reconciliation.report`.
- Consume bindings beyond heartbeat and agent state: `mission.state.complete`, `mission.state.failed`, `mission.state.queued`, `mission.state.running`, `mission.state.verified`, `schema.contract.ready`.
- Triggers: `etl`, `data_migration`, `backup_restore`, `database_copy`, `import_reconcile`. Exclusions: `greenfield_stateless`, `single_file_calculator`.
- Inputs: `generated_output`, `feature_contract`. Allowed tools: `read_workspace`, `knowledge_lake`.
- Output: `specialty_report.v1`. Authority: `reconciliation_and_rollback_readiness`.
- Evidence: `reconciliation_counts_and_reject_log`.
- Declared budget: USD 0.25 · timeout 90s · fallback `deterministic_structured_brief`.
- Rollout: phase 3 · `EXPANDED_ROSTER_ENABLED`. [Inspect selection](../../services/orchestrator/orchestrator/expanded_roles.py).
- **Operator check.** If a migration is advisory, rehearse interruption and restart against a copy. Reconcile row counts and rejected records.

### AGENT-48-PLATFORM

**Cross-Platform Portability Agent** · Windows/macOS/Linux target matrix covering paths, permissions, line endings, native libraries, and packaging.

- Group: Support Ring · support · `synthesized_heartbeat` · production tier.
- Protocols: `beta`, `delta`, `sigma`, `rho`.
- Publish bindings beyond heartbeat and agent state: `platform.portability.matrix`.
- Consume bindings beyond heartbeat and agent state: `architecture.blueprint.ready`, `mission.state.complete`, `mission.state.failed`, `mission.state.queued`, `mission.state.running`, `mission.state.verified`.
- Triggers: `cross_platform`, `multi_os`, `windows_macos_linux`, `electron`, `native_lib`. Exclusions: `single_os_cli`, `single_file_calculator`.
- Inputs: `feature_contract`, `prompt`. Allowed tools: `read_workspace`, `knowledge_lake`.
- Output: `specialty_brief.v1`. Authority: `os_portability_matrix`.
- Evidence: `per_os_verification_status`.
- Declared budget: USD 0.25 · timeout 90s · fallback `deterministic_structured_brief`.
- Rollout: phase 2 · `EXPANDED_ROSTER_ENABLED`. [Inspect selection](../../services/orchestrator/orchestrator/expanded_roles.py).
- **Operator check.** For portability, record the failing OS, path convention and runtime. Reproduce on the intended platform.

### AGENT-49-PERFORMANCE

**Performance Engineering Agent** · Reproducible workload benchmarks, latency/throughput/memory/frame budget verification, and baseline comparisons.

- Group: Support Ring · support · `synthesized_heartbeat` · advanced tier.
- Protocols: `delta`, `sigma`, `rho`.
- Publish bindings beyond heartbeat and agent state: `performance.benchmark.report`.
- Consume bindings beyond heartbeat and agent state: `mission.state.complete`, `mission.state.failed`, `mission.state.queued`, `mission.state.running`, `mission.state.verified`, `runtime.qc.report`.
- Triggers: `latency_budget`, `throughput`, `fps_budget`, `memory_budget`, `benchmark`. Exclusions: `single_file_calculator`, `no_perf_sla`.
- Inputs: `generated_output`, `feature_contract`. Allowed tools: `read_workspace`, `knowledge_lake`.
- Output: `specialty_report.v1`. Authority: `performance_budget_advisory`.
- Evidence: `measured_baseline_vs_candidate`.
- Declared budget: USD 0.25 · timeout 90s · fallback `deterministic_structured_brief`.
- Rollout: phase 3 · `EXPANDED_ROSTER_ENABLED`. [Inspect selection](../../services/orchestrator/orchestrator/expanded_roles.py).
- **Operator check.** If timing hooks are detected, measure the target workload independently. A timing API reference cannot establish a latency target.

### AGENT-50-REVIEWER

**Independent Code Reviewer Agent** · Independent high-risk/cross-component diff review with file-level severity findings deduplicated against pod audits.

- Group: Support Ring · support · `synthesized_heartbeat` · flagship tier.
- Protocols: `delta`, `sigma`, `rho`.
- Publish bindings beyond heartbeat and agent state: `code.review.verdict`.
- Consume bindings beyond heartbeat and agent state: `artifact.rir.verified`, `mission.state.complete`, `mission.state.failed`, `mission.state.queued`, `mission.state.running`, `mission.state.verified`.
- Triggers: `high_complexity`, `enterprise_grade`, `cross_component_diff`. Exclusions: `single_file_calculator`, `prototype_small`.
- Inputs: `generated_output`, `pod_audit_verdicts`. Allowed tools: `read_workspace`, `knowledge_lake`.
- Output: `specialty_report.v1`. Authority: `independent_diff_review_gate`.
- Evidence: `deduplicated_findings_with_file_refs`.
- Declared budget: USD 0.30 · timeout 90s · fallback `deterministic_structured_brief`.
- Rollout: phase 3 · `EXPANDED_ROSTER_ENABLED`. [Inspect selection](../../services/orchestrator/orchestrator/expanded_roles.py).
- **Operator check.** If review reports no findings, confirm files were actually supplied. Inspect the affected diff and prior pod findings.

### AGENT-51-DOCUMENTATION

**Technical Documentation & Runbook Agent** · Verified operator runbooks, API references, workflow guides, and enterprise handoff documentation extensions.

- Group: Support Ring · support · `synthesized_heartbeat` · economy tier.
- Protocols: `sigma`, `omega`, `rho`.
- Publish bindings beyond heartbeat and agent state: `documentation.runbook.verified`.
- Consume bindings beyond heartbeat and agent state: `mission.state.complete`, `mission.state.failed`, `mission.state.queued`, `mission.state.running`, `mission.state.verified`.
- Triggers: `enterprise_grade`, `operator_handoff`, `complex_api`, `runbook_requested`. Exclusions: `prototype_mvp`, `single_file_calculator`.
- Inputs: `generated_output`, `documentation_pack`. Allowed tools: `read_workspace`, `knowledge_lake`.
- Output: `specialty_report.v1`. Authority: `documentation_completeness_review`.
- Evidence: `verified_workflow_and_runbook_refs`.
- Declared budget: USD 0.15 · timeout 90s · fallback `deterministic_structured_brief`.
- Rollout: phase 3 · `EXPANDED_ROSTER_ENABLED`. [Inspect selection](../../services/orchestrator/orchestrator/expanded_roles.py).
- **Operator check.** If generated paths are absent, inspect the delivered archive and confirm each required guide is readable.

### AGENT-52-ACCESSIBILITY

**Accessibility (WCAG) Specialist Agent** · WCAG keyboard navigation, focus traps, ARIA semantics, screen-reader support, and contrast verification.

- Group: Support Ring · support · `synthesized_heartbeat` · production tier.
- Protocols: `omega`, `beta`, `delta`, `sigma`.
- Publish bindings beyond heartbeat and agent state: `accessibility.wcag.brief`.
- Consume bindings beyond heartbeat and agent state: `mission.state.complete`, `mission.state.failed`, `mission.state.queued`, `mission.state.running`, `mission.state.verified`.
- Triggers: `accessibility`, `wcag`, `aria`, `screen_reader`, `keyboard_nav`. Exclusions: `cli_only`, `single_file_calculator`.
- Inputs: `feature_contract`, `prompt`. Allowed tools: `read_workspace`, `knowledge_lake`.
- Output: `specialty_brief.v1`. Authority: `accessibility_compliance_advisory`.
- Evidence: `keyboard_and_contrast_checks`.
- Declared budget: USD 0.25 · timeout 90s · fallback `deterministic_structured_brief`.
- Rollout: phase 5 · `EXPANDED_ROSTER_ENABLED`. [Inspect selection](../../services/orchestrator/orchestrator/expanded_roles.py).
- **Operator check.** If accessibility checks are clear, verify keyboard operation and focus order on a rendered screen.

### AGENT-53-LOCALIZATION

**Localization (i18n/RTL) Agent** · Multi-locale formatting, currency/date/pluralization rules, translation bundles, and right-to-left (RTL) layout checks.

- Group: Support Ring · support · `synthesized_heartbeat` · production tier.
- Protocols: `omega`, `beta`, `delta`, `sigma`.
- Publish bindings beyond heartbeat and agent state: `localization.i18n.brief`.
- Consume bindings beyond heartbeat and agent state: `mission.state.complete`, `mission.state.failed`, `mission.state.queued`, `mission.state.running`, `mission.state.verified`.
- Triggers: `i18n`, `l10n`, `localization`, `multi_locale`, `rtl`, `translation`. Exclusions: `single_locale_cli`, `single_file_calculator`.
- Inputs: `feature_contract`, `prompt`. Allowed tools: `read_workspace`, `knowledge_lake`.
- Output: `specialty_brief.v1`. Authority: `locale_and_rtl_advisory`.
- Evidence: `locale_fixture_coverage`.
- Declared budget: USD 0.25 · timeout 90s · fallback `deterministic_structured_brief`.
- Rollout: phase 5 · `EXPANDED_ROSTER_ENABLED`. [Inspect selection](../../services/orchestrator/orchestrator/expanded_roles.py).
- **Operator check.** If localization is selected, exercise a second locale and inspect formatting and text clipping.

### AGENT-54-NETWORK

**Network & Disconnected Systems Agent** · Distributed service topology, egress allowlists, private-network boundaries, and air-gapped/offline verification.

- Group: Support Ring · support · `synthesized_heartbeat` · advanced tier.
- Protocols: `beta`, `delta`, `sigma`, `rho`.
- Publish bindings beyond heartbeat and agent state: `network.boundary.spec`.
- Consume bindings beyond heartbeat and agent state: `architecture.blueprint.ready`, `mission.state.complete`, `mission.state.failed`, `mission.state.queued`, `mission.state.running`, `mission.state.verified`.
- Triggers: `distributed`, `air_gapped`, `offline_first`, `private_network`, `microservices`. Exclusions: `local_cli`, `single_file_calculator`.
- Inputs: `feature_contract`, `prompt`. Allowed tools: `read_workspace`, `knowledge_lake`.
- Output: `specialty_brief.v1`. Authority: `network_boundary_specification`.
- Evidence: `allowed_paths_and_egress_policy`.
- Declared budget: USD 0.25 · timeout 90s · fallback `deterministic_structured_brief`.
- Rollout: phase 5 · `EXPANDED_ROSTER_ENABLED`. [Inspect selection](../../services/orchestrator/orchestrator/expanded_roles.py).
- **Operator check.** For disconnected operation, reconcile declared endpoints with observed outbound attempts in a separate evaluation environment.

### AGENT-55-SRE

**Site Reliability Engineering (SRE) Agent** · Health probes, failure scenarios, SLO/RTO/RPO objectives, observability, alerting, and rollback evidence.

- Group: Support Ring · support · `synthesized_heartbeat` · advanced tier.
- Protocols: `rho`, `delta`, `sigma`.
- Publish bindings beyond heartbeat and agent state: `sre.readiness.report`.
- Consume bindings beyond heartbeat and agent state: `mission.state.complete`, `mission.state.failed`, `mission.state.queued`, `mission.state.running`, `mission.state.verified`, `runtime.qc.report`.
- Triggers: `long_running_service`, `slo`, `sla`, `high_availability`, `monitoring`, `alerting`. Exclusions: `one_shot_cli`, `single_file_calculator`.
- Inputs: `generated_output`, `feature_contract`. Allowed tools: `read_workspace`, `knowledge_lake`.
- Output: `specialty_report.v1`. Authority: `operational_readiness_advisory`.
- Evidence: `probes_and_rollback_evidence`.
- Declared budget: USD 0.25 · timeout 90s · fallback `deterministic_structured_brief`.
- Rollout: phase 3 · `EXPANDED_ROSTER_ENABLED`. [Inspect selection](../../services/orchestrator/orchestrator/expanded_roles.py).
- **Operator check.** If operational signals are missing, check readiness, shutdown, logs and timeouts individually. Test real service behavior.

### AGENT-56-PRIVACY

**Data Privacy & Governance Agent** · PII/PHI data-flow mapping, retention schedules, redaction verification, and GDPR/HIPAA/CCPA privacy controls.

- Group: Support Ring · support · `synthesized_heartbeat` · flagship tier.
- Protocols: `delta`, `sigma`, `rho`.
- Publish bindings beyond heartbeat and agent state: `privacy.governance.verdict`.
- Consume bindings beyond heartbeat and agent state: `mission.state.complete`, `mission.state.failed`, `mission.state.queued`, `mission.state.running`, `mission.state.verified`.
- Triggers: `pii`, `phi`, `gdpr`, `hipaa`, `ccpa`, `personal_data`, `data_retention`. Exclusions: `no_personal_data`, `single_file_calculator`.
- Inputs: `feature_contract`, `prompt`. Allowed tools: `read_workspace`, `knowledge_lake`.
- Output: `specialty_brief.v1`. Authority: `privacy_redaction_gate`.
- Evidence: `data_flow_and_redaction_verification`.
- Declared budget: USD 0.25 · timeout 90s · fallback `deterministic_structured_brief`.
- Rollout: phase 5 · `EXPANDED_ROSTER_ENABLED`. [Inspect selection](../../services/orchestrator/orchestrator/expanded_roles.py).
- **Operator check.** If privacy review is clear, inspect redacted sample logs and data destinations separately. Check how many files were reviewed.

### AGENT-57-GAME

**Game Simulation & Systems Design Agent** · Deterministic simulation state transitions, replay fixtures, combat/economy math, and tick/frame budgets.

- Group: Support Ring · support · `synthesized_heartbeat` · advanced tier.
- Protocols: `beta`, `delta`, `sigma`, `rho`.
- Publish bindings beyond heartbeat and agent state: `game.simulation.brief`.
- Consume bindings beyond heartbeat and agent state: `mission.state.complete`, `mission.state.failed`, `mission.state.queued`, `mission.state.running`, `mission.state.verified`.
- Triggers: `game`, `simulation`, `tactical`, `strategy_game`, `arcade`, `physics_loop`. Exclusions: `business_crud`, `cli_only`, `single_file_calculator`.
- Inputs: `feature_contract`, `prompt`. Allowed tools: `read_workspace`, `knowledge_lake`.
- Output: `specialty_brief.v1`. Authority: `simulation_rules_and_replay_invariants`.
- Evidence: `deterministic_replay_cases`.
- Declared budget: USD 0.25 · timeout 90s · fallback `deterministic_structured_brief`.
- Rollout: phase 5 · `EXPANDED_ROSTER_ENABLED`. [Inspect selection](../../services/orchestrator/orchestrator/expanded_roles.py).
- **Operator check.** For a game brief, verify a complete playable turn and state transition against acceptance criteria.

### AGENT-58-MOBILE

**Mobile Experience & Lifecycle Agent** · Mobile touch targets, app lifecycle/backgrounding, permissions, offline sync, and interrupted-session handling.

- Group: Support Ring · support · `synthesized_heartbeat` · production tier.
- Protocols: `omega`, `beta`, `delta`, `sigma`.
- Publish bindings beyond heartbeat and agent state: `mobile.lifecycle.brief`.
- Consume bindings beyond heartbeat and agent state: `mission.state.complete`, `mission.state.failed`, `mission.state.queued`, `mission.state.running`, `mission.state.verified`.
- Triggers: `mobile`, `ios`, `android`, `react_native`, `flutter`, `touch_ui`. Exclusions: `desktop_cli`, `single_file_calculator`.
- Inputs: `feature_contract`, `prompt`. Allowed tools: `read_workspace`, `knowledge_lake`.
- Output: `specialty_brief.v1`. Authority: `mobile_lifecycle_advisory`.
- Evidence: `touch_and_lifecycle_checklist`.
- Declared budget: USD 0.25 · timeout 90s · fallback `deterministic_structured_brief`.
- Rollout: phase 5 · `EXPANDED_ROSTER_ENABLED`. [Inspect selection](../../services/orchestrator/orchestrator/expanded_roles.py).
- **Operator check.** For mobile scope, verify touch interaction, orientation and resume behavior on the named target.

### AGENT-59-INTEGRATION

**External Systems Integration Agent** · Third-party API/webhook/queue interface contracts, idempotency, retry/backoff policies, and mock outage testing.

- Group: Support Ring · support · `synthesized_heartbeat` · production tier.
- Protocols: `beta`, `delta`, `sigma`, `rho`.
- Publish bindings beyond heartbeat and agent state: `integration.contract.brief`.
- Consume bindings beyond heartbeat and agent state: `architecture.blueprint.ready`, `mission.state.complete`, `mission.state.failed`, `mission.state.queued`, `mission.state.running`, `mission.state.verified`.
- Triggers: `webhook`, `third_party_api`, `message_queue`, `kafka`, `sqs`, `stripe`, `external_system`. Exclusions: `standalone_cli`, `single_file_calculator`.
- Inputs: `feature_contract`, `prompt`. Allowed tools: `read_workspace`, `knowledge_lake`.
- Output: `specialty_brief.v1`. Authority: `integration_contract_and_idempotency`.
- Evidence: `mock_outage_and_retry_checks`.
- Declared budget: USD 0.25 · timeout 90s · fallback `deterministic_structured_brief`.
- Rollout: phase 5 · `EXPANDED_ROSTER_ENABLED`. [Inspect selection](../../services/orchestrator/orchestrator/expanded_roles.py).
- **Operator check.** If an external integration fails, compare the request contract with a controlled test double before retrying side effects.

### AGENT-60-VALIDATOR

**Independent Acceptance Validator** · Requirement-to-evidence matrix bound to the current artifact digest; blocks unsupported mandatory claims without silent passes.

- Group: Support Ring · support · `synthesized_heartbeat` · flagship tier.
- Protocols: `delta`, `sigma`, `rho`.
- Publish bindings beyond heartbeat and agent state: `requirement.validation.verdict`.
- Consume bindings beyond heartbeat and agent state: `code.review.verdict`, `mission.state.complete`, `mission.state.failed`, `mission.state.queued`, `mission.state.running`, `mission.state.verified`, `runtime.qc.verdict`.
- Triggers: `multi_component`, `full_v1`, `enterprise_grade`, `port`, `import_modernize`. Exclusions: `single_file_prototype`, `analyze_only`.
- Inputs: `feature_contract`, `generated_output`, `runtime_qc_report`. Allowed tools: `read_workspace`, `knowledge_lake`.
- Output: `requirement_validation_report.v1`. Authority: `independent_requirement_acceptance_gate`.
- Evidence: `digest_bound_requirement_matrix`.
- Declared budget: USD 0.25 · timeout 90s · fallback `deterministic_structured_brief`.
- Rollout: phase 1 · `EXPANDED_ROSTER_ENABLED`. [Inspect selection](../../services/orchestrator/orchestrator/expanded_roles.py).
- **Operator check.** If criteria remain unverified, compare individual evidence rows with the current digest. Escalate missing mandatory checks.

### AGENT-61-PODE-MGR

**Pod E Legacy Discovery Manager** · Inventory legacy dialects and dependencies, select Pod E analysts, and resolve mixed-source boundaries (read-only discovery).

- Group: Pod E · legacy_analyst · `synthesized_heartbeat` · flagship tier.
- Protocols: `alpha`, `beta`, `delta`, `sigma`, `rho`.
- Publish bindings beyond heartbeat and agent state: `cluster.assigned.podE`, `legacy.discovery.ready`.
- Consume bindings beyond heartbeat and agent state: `legacy.discovery.submitted`, `mission.state.running`.
- Triggers: `legacy_source_detected`. Exclusions: `modern_only_source`, `c_to_rust_control`.
- Inputs: `source_code`. Allowed tools: `read_workspace`, `knowledge_lake`.
- Output: `pod_e_legacy_analysis.v1`. Authority: `legacy_dialect_routing_only`.
- Evidence: `dialect_inventory_and_boundaries`.
- Declared budget: USD 0.25 · timeout 90s · fallback `deterministic_structured_brief`.
- Rollout: phase 4 · `POD_E_LEGACY_ANALYSIS_ENABLED`. [Inspect selection](../../services/orchestrator/orchestrator/expanded_roles.py).
- **Operator check.** When a legacy dialect is suspected, reconcile the detected file list with the source inventory before planning a port.

### AGENT-62-PODE-AUDIT

**Pod E Legacy Traceability Auditor** · Trace extracted legacy rules to target verification tests and flag unsupported constructs or unexecuted originals.

- Group: Pod E · legacy_analyst · `synthesized_heartbeat` · flagship tier.
- Protocols: `delta`, `sigma`, `rho`.
- Publish bindings beyond heartbeat and agent state: `legacy.traceability.flagged`, `legacy.traceability.verified`.
- Consume bindings beyond heartbeat and agent state: `legacy.discovery.submitted`.
- Triggers: `legacy_source_detected`. Exclusions: `modern_only_source`, `c_to_rust_control`.
- Inputs: `source_code`, `pod_e_findings`. Allowed tools: `read_workspace`, `knowledge_lake`.
- Output: `pod_e_audit.v1`. Authority: `legacy_traceability_review`.
- Evidence: `rule_to_test_traceability_matrix`.
- Declared budget: USD 0.25 · timeout 90s · fallback `deterministic_structured_brief`.
- Rollout: phase 4 · `POD_E_LEGACY_ANALYSIS_ENABLED`. [Inspect selection](../../services/orchestrator/orchestrator/expanded_roles.py).
- **Operator check.** When traceability warns, preserve unsupported constructs and record which original paths have no executable baseline.

### AGENT-63-COBOL

**COBOL Legacy Analyst** · Read-only discovery of COBOL/copybook decimal formats (COMP-3), record layouts, control flow, and known-answer cases.

- Group: Pod E · legacy_analyst · `synthesized_heartbeat` · advanced tier.
- Protocols: `beta`, `delta`, `sigma`, `rho`.
- Specialties: `cobol`.
- Publish bindings beyond heartbeat and agent state: `legacy.discovery.submitted`.
- Consume bindings beyond heartbeat and agent state: `cluster.assigned.podE`, `mission.state.running`.
- Triggers: `cobol`. Exclusions: `modern_only_source`.
- Inputs: `source_code`. Allowed tools: `read_workspace`.
- Output: `legacy_dialect_analysis.v1`. Authority: `read_only_discovery`.
- Evidence: `unsupported_construct_and_fixture_report`.
- Declared budget: USD 0.25 · timeout 90s · fallback `deterministic_structured_brief`.
- Rollout: phase 4 · `POD_E_LEGACY_ANALYSIS_ENABLED`. [Inspect selection](../../services/orchestrator/orchestrator/expanded_roles.py).
- **Operator check.** For COBOL discovery, include copybooks and representative decimal fields. Obtain fixtures for sign and scale handling.

### AGENT-64-FORTRAN

**Fortran Legacy Analyst** · Read-only discovery of fixed/free-form Fortran numeric precision, array bounds, COMMON/EQUIVALENCE blocks, and implicit types.

- Group: Pod E · legacy_analyst · `synthesized_heartbeat` · advanced tier.
- Protocols: `beta`, `delta`, `sigma`, `rho`.
- Specialties: `fortran`.
- Publish bindings beyond heartbeat and agent state: `legacy.discovery.submitted`.
- Consume bindings beyond heartbeat and agent state: `cluster.assigned.podE`, `mission.state.running`.
- Triggers: `fortran`. Exclusions: `modern_only_source`.
- Inputs: `source_code`. Allowed tools: `read_workspace`.
- Output: `legacy_dialect_analysis.v1`. Authority: `read_only_discovery`.
- Evidence: `numeric_precision_and_fixture_report`.
- Declared budget: USD 0.25 · timeout 90s · fallback `deterministic_structured_brief`.
- Rollout: phase 4 · `POD_E_LEGACY_ANALYSIS_ENABLED`. [Inspect selection](../../services/orchestrator/orchestrator/expanded_roles.py).
- **Operator check.** For Fortran discovery, confirm source form and array indexing. Compare numeric results within agreed tolerances.

### AGENT-65-VB

**VB6 / VBA Legacy Analyst** · Read-only discovery of VB6/VBA forms, event handlers, type conversions, and COM/ActiveX dependencies.

- Group: Pod E · legacy_analyst · `synthesized_heartbeat` · production tier.
- Protocols: `beta`, `delta`, `sigma`, `rho`.
- Specialties: `vb6`, `vba`.
- Publish bindings beyond heartbeat and agent state: `legacy.discovery.submitted`.
- Consume bindings beyond heartbeat and agent state: `cluster.assigned.podE`, `mission.state.running`.
- Triggers: `vb`. Exclusions: `modern_only_source`.
- Inputs: `source_code`. Allowed tools: `read_workspace`.
- Output: `legacy_dialect_analysis.v1`. Authority: `read_only_discovery`.
- Evidence: `event_and_com_dependency_report`.
- Declared budget: USD 0.25 · timeout 90s · fallback `deterministic_structured_brief`.
- Rollout: phase 4 · `POD_E_LEGACY_ANALYSIS_ENABLED`. [Inspect selection](../../services/orchestrator/orchestrator/expanded_roles.py).
- **Operator check.** For Visual Basic discovery, identify form events and external component dependencies before translating workflows.

### AGENT-66-PASCAL

**Pascal / Delphi Legacy Analyst** · Read-only discovery of Pascal/Delphi unit maps, component events, VCL bindings, and numeric behavior.

- Group: Pod E · legacy_analyst · `synthesized_heartbeat` · production tier.
- Protocols: `beta`, `delta`, `sigma`, `rho`.
- Specialties: `pascal`, `delphi`.
- Publish bindings beyond heartbeat and agent state: `legacy.discovery.submitted`.
- Consume bindings beyond heartbeat and agent state: `cluster.assigned.podE`, `mission.state.running`.
- Triggers: `pascal`. Exclusions: `modern_only_source`.
- Inputs: `source_code`. Allowed tools: `read_workspace`.
- Output: `legacy_dialect_analysis.v1`. Authority: `read_only_discovery`.
- Evidence: `unit_map_and_behavior_report`.
- Declared budget: USD 0.25 · timeout 90s · fallback `deterministic_structured_brief`.
- Rollout: phase 4 · `POD_E_LEGACY_ANALYSIS_ENABLED`. [Inspect selection](../../services/orchestrator/orchestrator/expanded_roles.py).
- **Operator check.** For Pascal discovery, pair source units with form resources. Record missing dependencies before estimating the port.

### AGENT-67-RPG

**IBM RPG / RPGLE Legacy Analyst** · Read-only discovery of RPG/RPGLE record layouts, indicators, date rules, and IBM i database operations.

- Group: Pod E · legacy_analyst · `synthesized_heartbeat` · advanced tier.
- Protocols: `beta`, `delta`, `sigma`, `rho`.
- Specialties: `rpg`, `rpgle`.
- Publish bindings beyond heartbeat and agent state: `legacy.discovery.submitted`.
- Consume bindings beyond heartbeat and agent state: `cluster.assigned.podE`, `mission.state.running`.
- Triggers: `rpg`. Exclusions: `modern_only_source`.
- Inputs: `source_code`. Allowed tools: `read_workspace`.
- Output: `legacy_dialect_analysis.v1`. Authority: `read_only_discovery`.
- Evidence: `record_layout_and_indicator_report`.
- Declared budget: USD 0.25 · timeout 90s · fallback `deterministic_structured_brief`.
- Rollout: phase 4 · `POD_E_LEGACY_ANALYSIS_ENABLED`. [Inspect selection](../../services/orchestrator/orchestrator/expanded_roles.py).
- **Operator check.** For RPG discovery, map record formats and external file definitions. Flag absent schemas for the source owner.

### AGENT-68-ASSEMBLY

**Assembly Legacy Analyst** · Read-only discovery of processor register widths, status flags, overflow semantics, and memory-mapped assumptions.

- Group: Pod E · legacy_analyst · `synthesized_heartbeat` · flagship tier.
- Protocols: `beta`, `delta`, `sigma`, `rho`.
- Specialties: `assembly`.
- Publish bindings beyond heartbeat and agent state: `legacy.discovery.submitted`.
- Consume bindings beyond heartbeat and agent state: `cluster.assigned.podE`, `mission.state.running`.
- Triggers: `assembly`. Exclusions: `modern_only_source`.
- Inputs: `source_code`. Allowed tools: `read_workspace`.
- Output: `legacy_dialect_analysis.v1`. Authority: `read_only_discovery`.
- Evidence: `register_flag_and_memory_report`.
- Declared budget: USD 0.25 · timeout 90s · fallback `deterministic_structured_brief`.
- Rollout: phase 4 · `POD_E_LEGACY_ANALYSIS_ENABLED`. [Inspect selection](../../services/orchestrator/orchestrator/expanded_roles.py).
- **Operator check.** For assembly discovery, identify processor family, calling convention and external routines before comparing outputs.

### AGENT-69-ADA

**Ada Legacy Analyst** · Read-only discovery of Ada range constraints, fixed-point types, exceptions, generics, and tasking semantics.

- Group: Pod E · legacy_analyst · `synthesized_heartbeat` · advanced tier.
- Protocols: `beta`, `delta`, `sigma`, `rho`.
- Specialties: `ada`.
- Publish bindings beyond heartbeat and agent state: `legacy.discovery.submitted`.
- Consume bindings beyond heartbeat and agent state: `cluster.assigned.podE`, `mission.state.running`.
- Triggers: `ada`. Exclusions: `modern_only_source`.
- Inputs: `source_code`. Allowed tools: `read_workspace`.
- Output: `legacy_dialect_analysis.v1`. Authority: `read_only_discovery`.
- Evidence: `range_and_tasking_semantics_report`.
- Declared budget: USD 0.25 · timeout 90s · fallback `deterministic_structured_brief`.
- Rollout: phase 4 · `POD_E_LEGACY_ANALYSIS_ENABLED`. [Inspect selection](../../services/orchestrator/orchestrator/expanded_roles.py).
- **Operator check.** For Ada discovery, match package specifications and bodies. Record tasking or platform assumptions that need runtime evidence.

### AGENT-70-MAINFRAME

**Mainframe JCL / CICS Analyst** · Read-only discovery of JCL batch sequences, datasets, CICS transaction boundaries, and external mainframe dependencies.

- Group: Pod E · legacy_analyst · `synthesized_heartbeat` · advanced tier.
- Protocols: `beta`, `delta`, `sigma`, `rho`.
- Specialties: `jcl`, `cics`.
- Publish bindings beyond heartbeat and agent state: `legacy.discovery.submitted`.
- Consume bindings beyond heartbeat and agent state: `cluster.assigned.podE`, `mission.state.running`.
- Triggers: `mainframe`. Exclusions: `modern_only_source`.
- Inputs: `source_code`. Allowed tools: `read_workspace`.
- Output: `legacy_dialect_analysis.v1`. Authority: `read_only_discovery`.
- Evidence: `job_sequence_and_dataset_report`.
- Declared budget: USD 0.25 · timeout 90s · fallback `deterministic_structured_brief`.
- Rollout: phase 4 · `POD_E_LEGACY_ANALYSIS_ENABLED`. [Inspect selection](../../services/orchestrator/orchestrator/expanded_roles.py).
- **Operator check.** For mainframe discovery, trace job steps, datasets and transaction boundaries. Request reference results for external jobs.

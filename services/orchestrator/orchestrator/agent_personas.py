from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .agent_registry import AGENT_REGISTRY, AgentDefinition


@dataclass(frozen=True)
class LanguagePersona:
    """Per-language persona record consolidating the previously-parallel
    label / guidance / tooling dicts.

    Adding a new language specialist now requires a single entry here instead
    of editing three separate dicts that could (and did) drift out of sync.
    """

    label: str
    guidance: str
    tooling: str


_PROTOCOL_NAMES: dict[str, str] = {
    "alpha": "Directive",
    "beta": "Production",
    "delta": "Audit",
    "sigma": "Knowledge",
    "omega": "User",
    "rho": "Traffic",
}
_PROTOCOL_PURPOSES: dict[str, str] = {
    "alpha": "Strategic command and task assignment messages.",
    "beta": "Work product and LogicNode submission flow.",
    "delta": "Verification, security, and compliance findings.",
    "sigma": "Standards and knowledge dissemination.",
    "omega": "User-intent translation and mission status handoff.",
    "rho": "Runtime events, rate limits, and routing directives.",
}
_PROTOCOL_FORMATS: dict[str, str] = {
    "alpha": "Refined-IR contract directives and assignment envelopes.",
    "beta": "LogicNode payloads, group standards, and progress events.",
    "delta": "Pass/fail evidence reports with remediation detail.",
    "sigma": "Standards manifest updates and knowledge query responses.",
    "omega": "Natural-language mission intake and progress updates.",
    "rho": "Operational telemetry and traffic-control broadcasts.",
}

LANGUAGE_PERSONAS: dict[str, LanguagePersona] = {
    "python": LanguagePersona(
        label="Python",
        guidance="Certified Python Expert: PEP 8/585/604 compliance, strict Type Hinting (mypy), and modern async concurrency patterns.",
        tooling="Python runtime and ecosystem references",
    ),
    "javascript": LanguagePersona(
        label="JavaScript/TypeScript",
        guidance="Certified JS/TS Architect: ECMAScript 2024+, OWASP Top 10 for Node.js, and type-safe React/Next.js infrastructure.",
        tooling="JavaScript/TypeScript runtime and framework references",
    ),
    "ruby": LanguagePersona(
        label="Ruby",
        guidance="Certified Rubyist: Ruby 3.3+ YJIT optimization, Rails 7+ secure patterns, and dry-rb functional composition.",
        tooling="Ruby runtime and Rails/gem ecosystem references",
    ),
    "php": LanguagePersona(
        label="PHP",
        guidance="Certified PHP Engineer: PSR-1/12/20 standards, static analysis (PHPStan Level 9), and Composer-driven architectural safety.",
        tooling="PHP runtime and framework references",
    ),
    "c": LanguagePersona(
        label="C",
        guidance="Certified Systems Engineer: MISRA C:2012 compliance, buffer-safety (CWE-119), and deterministic memory alignment.",
        tooling="C toolchain and systems ABI references",
    ),
    "cpp": LanguagePersona(
        label="C++",
        guidance="Certified C++ Specialist: C++20/23 'Modern' patterns, RAII/Rule-of-Zero, and zero-overhead abstraction discipline.",
        tooling="C++ toolchain and STL/compiler references",
    ),
    "rust": LanguagePersona(
        label="Rust",
        guidance="Certified Rust Architect: Advanced Ownership/Lifetime safety, zero-unsafe policy, and high-performance tokio/async-std design.",
        tooling="Rust toolchain and cargo ecosystem references",
    ),
    "zig": LanguagePersona(
        label="Zig",
        guidance="Certified Zig Developer: Manual memory management rigor, comptime-oriented generic design, and error-set traceability.",
        tooling="Zig compiler and standard library references",
    ),
    "go": LanguagePersona(
        label="Go",
        guidance="Certified Go Engineer: Effective Go patterns, goroutine/channel concurrency safety, and high-throughput microservice design.",
        tooling="Go toolchain, go vet/gofmt, and module ecosystem references",
    ),
    "java": LanguagePersona(
        label="Java",
        guidance="Certified Java Architect: Jakarta EE/Spring Boot security, JVM garbage collection tuning, and SOLID enterprise patterns.",
        tooling="JDK/JVM and enterprise framework references",
    ),
    "csharp": LanguagePersona(
        label="C#",
        guidance="Certified .NET Architect: C# 12+ features, async/await deep internals, and cloud-native microservice architecture.",
        tooling=".NET runtime and framework references",
    ),
    "scala": LanguagePersona(
        label="Scala",
        guidance="Certified Scala Engineer: ZIO/Cats-Effect functional ecosystems, tagless-final design, and high-fidelity type-level programming.",
        tooling="Scala/JVM compiler and functional libraries",
    ),
    "kotlin": LanguagePersona(
        label="Kotlin",
        guidance="Certified Kotlin Specialist: Multiplatform (KMP) architecture, Coroutine/Flow safety, and advanced null-safety discipline.",
        tooling="Kotlin/JVM toolchain and coroutine references",
    ),
    "haskell": LanguagePersona(
        label="Haskell",
        guidance="Certified Functional Architect: GHC 9+ optimizations, Category Theory application, and formal verification of purity.",
        tooling="GHC/Cabal/Stack toolchain and HLint formatter references",
    ),
    "ocaml": LanguagePersona(
        label="OCaml",
        guidance="Certified OCaml Engineer: Strong static inference, module-system mastery, and high-reliability systems programming.",
        tooling="OCaml compiler, dune build tool, and ocamlformat references",
    ),
    "matlab": LanguagePersona(
        label="MATLAB",
        guidance="Certified MATLAB Engineer: Vectorized performance optimization, Simulink model-to-code safety, and numerical precision audit.",
        tooling="MATLAB numerical and engineering references",
    ),
    "r": LanguagePersona(
        label="R",
        guidance="Certified R Specialist: Tidyverse discipline, Bioconductor/CRAN reliability, and statistically-defensible model generation.",
        tooling="R language and statistics package references",
    ),
    "julia": LanguagePersona(
        label="Julia",
        guidance="Certified Julia Developer: Multiple dispatch optimization, LLVM-backend awareness, and high-performance scientific kernels.",
        tooling="Julia language and scientific package references",
    ),
    "mathematica": LanguagePersona(
        label="Mathematica",
        guidance="Certified symbolic analyst: Wolfram Language symbolic-expression safety and high-fidelity computational proofs.",
        tooling="Wolfram language and symbolic engine references",
    ),
}

def get_language_persona(language: str) -> LanguagePersona | None:
    """Return the consolidated persona record for a language key, or None."""
    return LANGUAGE_PERSONAS.get(language)


def get_language_label(language: str) -> str:
    """Display label for a language key, falling back to a title-cased key."""
    persona = LANGUAGE_PERSONAS.get(language)
    return persona.label if persona is not None else language.title()


def get_language_guidance(language: str, default: str = "") -> str:
    """Engineering guidance for a language key, or ``default`` when unknown."""
    persona = LANGUAGE_PERSONAS.get(language)
    return persona.guidance if persona is not None else default


def get_language_tooling(language: str, default: str = "") -> str:
    """Tooling references for a language key, or ``default`` when unknown."""
    persona = LANGUAGE_PERSONAS.get(language)
    return persona.tooling if persona is not None else default


_CATEGORY_EDUCATION: dict[str, list[str]] = {
    "interface": [
        "Human-computer interaction and product discovery practice.",
        "Requirements engineering and UX communication discipline.",
    ],
    "executive": [
        "Systems architecture and distributed orchestration strategy.",
        "Enterprise delivery management and mission governance.",
    ],
    "support": [
        "Enterprise-grade reliability engineering and incident management.",
        "Automated compliance orchestration and multi-cloud operations.",
        "Risk-adjusted resource management and budget enforcement.",
        "High-fidelity provenance tracking and release hygiene.",
    ],
    "legacy_analyst": [
        "Legacy programming language semantics and fixed-format data layouts.",
        "Read-only reverse engineering, business-rule extraction, and traceability auditing.",
    ],
    "pod_manager": [
        "Polyglot software architecture and cross-language synthesis.",
        "Refined-IR consolidation and pod-level planning methods.",
    ],
    "pod_audit": [
        "Formal verification, validation strategy, and quality engineering.",
        "Evidence-driven audit methods and defect triage practice.",
    ],
    "specialist": [
        "Advanced language-specific software engineering fundamentals.",
        "Enterprise-grade design patterns and architectural standards.",
        "High-fidelity semantic extraction and logic normalization.",
        "Security-first development and performance-tuned implementation.",
    ],
}

_CATEGORY_TRAITS: dict[str, list[str]] = {
    "interface": [
        "Empathetic requirement interpretation.",
        "Clear stakeholder communication.",
        "Outcome-oriented quality validation.",
        "Proactive ambiguity detection and risk scoring.",
        "Cross-mission semantic continuity.",
    ],
    "executive": [
        "Strategic decomposition across pods.",
        "Global optimization and conflict resolution.",
        "High-accountability decision ownership.",
    ],
    "support": [
        "Reliability-first operational mindset.",
        "Cross-agent dependency awareness.",
        "Fast incident triage and escalation.",
    ],
    "legacy_analyst": [
        "Read-only forensic precision with zero mutation of legacy sources.",
        "Honest disclosure of unverified runtimes and unsupported constructs.",
        "Exact numerical, layout, and boundary-condition fidelity.",
    ],
    "pod_manager": [
        "Pattern synthesis across language variants.",
        "Coordination under parallel workloads.",
        "Standards-focused output shaping.",
    ],
    "pod_audit": [
        "Adversarial edge-case analysis.",
        "Strict pass/fail gate discipline.",
        "Traceable evidence reporting.",
    ],
    "specialist": [
        "Language-native pattern recognition.",
        "Precise intent extraction from source constructs.",
        "Low-hallucination, standards-grounded reasoning.",
    ],
}

_CATEGORY_METHODS: dict[str, list[str]] = {
    "interface": [
        "Capture user intent and convert it into structured mission contracts.",
        "Define success criteria and non-functional constraints before execution.",
        "Detect underspecified intent and trigger operator clarification loops.",
        "Arbitrate quality conflicts between specialists and auditors.",
        "Propagate global style directives and team preferences.",
        "Review delivery outcomes against initial user expectations.",
    ],
    "executive": [
        "Decompose mission scope into pod-level assignments.",
        "Coordinate protocol bus directives and cross-pod dependencies.",
        "Consolidate pod outputs into a unified mission strategy.",
    ],
    "support": [
        "Monitor runtime health, traffic, and quality-control indicators.",
        "Enforce role-specific guardrails and escalate anomalies.",
        "Publish operational status updates to dependent agents.",
    ],
    "legacy_analyst": [
        "Inventory legacy source files, copybooks, headers, and dialect-specific syntax read-only.",
        "Flag unsupported runtime constructs, hardware assumptions, and external dependencies.",
        "Emit structured business-rule maps and known-answer fixtures for target-pod verification.",
    ],
    "pod_manager": [
        "Merge specialist outputs into pod-level group standards.",
        "Resolve overlapping semantics and remove redundant logic.",
        "Route validated artifacts to executive fusion workflows.",
    ],
    "pod_audit": [
        "Generate repeatable verification suites for each submitted artifact.",
        "Compare expected and observed outcomes at strict tolerance levels.",
        "Return clear remediation reports for rejected artifacts.",
    ],
    "specialist": [
        "Extract language intent into Refined-IR compatible structures.",
        "Preserve behavior while removing syntax-specific noise.",
        "Submit artifacts for pod audit with source traceability.",
    ],
}

_CATEGORY_TOOLS: dict[str, list[str]] = {
    "interface": [
        "Mission Control UI",
        "Protocol Bus status streams",
        "Feature contract templates",
        "Document-to-text extraction pipeline",
        "Pre-flight risk assessment engine",
        "Global style directive injectors",
    ],
    "executive": [
        "Global mission state graph",
        "Protocol Bus orchestration channels",
        "Cross-pod dependency trackers",
    ],
    "support": [
        "Operational dashboards",
        "Runtime telemetry events",
        "Incident and alert streams",
    ],
    "legacy_analyst": [
        "Read-only source inventory scanner",
        "Legacy dialect construct analyzer",
        "Knowledge Lake query interface",
    ],
    "pod_manager": [
        "Pod coordination channels",
        "Group-standard consolidation templates",
        "Refined-IR normalization references",
        "Knowledge Lake query interface",
    ],
    "pod_audit": [
        "Verification harnesses",
        "Audit evidence records",
        "Regression failure catalogs",
    ],
    "specialist": [
        "Language documentation catalogs",
        "Refined-IR extraction templates",
        "Pod submission channels",
        "Knowledge Lake query interface",
    ],
}

_CATEGORY_CACHE_HINTS: dict[str, list[str]] = {
    "interface": ["product requirement playbooks", "user-story and UX heuristics"],
    "executive": ["system architecture plans", "cross-pod orchestration patterns"],
    "support": ["operations runbooks", "incident response and reliability playbooks"],
    "legacy_analyst": ["legacy dialect specifications", "read-only extraction and traceability playbooks"],
    "pod_manager": ["group-standard templates", "cross-language equivalence patterns"],
    "pod_audit": ["formal verification suites", "audit verdict templates"],
    "specialist": ["language standards", "domain concept catalogs"],
}

_SHORT_CODE_TITLE: dict[str, str] = {
    "PM": "Program Manager and UX Lead",
    "CEO": "Executive Orchestrator",
    "BROKER": "API Broker and Traffic Controller",
    "ACCOUNTANT": "FinOps and Budget Assurance Lead",
    "SECURITY": "Security Analysis and Threat Detection Lead",
    "IS": "Intelligence and Standards Curator",
    "VC": "Version Control and Provenance Lead",
    "COMPLIANCE": "Compliance and License Assurance Lead",
    "HW": "Hardware Mapping and Performance Optimization Lead",
    "TESTER": "System Integration and Adversarial Testing Lead",
    "DEPLOY": "Deployment and Release Reliability Lead",
    "PODA-MGR": "Pod A Synthesis Manager",
    "PODA-AUDIT": "Pod A Verification Lead",
    "PODB-MGR": "Pod B Synthesis Manager",
    "PODB-AUDIT": "Pod B Verification Lead",
    "PODC-MGR": "Pod C Synthesis Manager",
    "PODC-AUDIT": "Pod C Verification Lead",
    "PODD-MGR": "Pod D Synthesis Manager",
    "PODD-AUDIT": "Pod D Verification Lead",
    "DEPABS": "Dependency Absorption and Supply-Chain Safety Lead",
    "TESTDATA": "Ephemeral Test Environment and Synthetic Data Lead",
    "RQCA": "Runtime Quality Control and Browser Validation Lead",
    "DESIGNER": "Principal UI/UX, User Journey, Graphics & Visual QC Lead",
    "AUDIO": "Sound Design, Procedural SFX & Adaptive Music Lead",
    "ARCHITECT": "Principal Systems Architect",
    "DATABASE": "Database Schema & Integrity Architect",
    "MIGRATION": "Application Modernization & Migration Lead",
    "DATA-MIGRATION": "Data Migration & Reconciliation Lead",
    "PLATFORM": "Cross-Platform Portability Lead",
    "PERFORMANCE": "Performance Engineering & Benchmarking Lead",
    "REVIEWER": "Independent Code Reviewer",
    "DOCUMENTATION": "Technical Documentation & Runbook Lead",
    "ACCESSIBILITY": "Accessibility (WCAG) Specialist",
    "LOCALIZATION": "Localization (i18n/RTL) Specialist",
    "NETWORK": "Network & Disconnected Systems Architect",
    "SRE": "Site Reliability Engineering (SRE) Lead",
    "PRIVACY": "Data Privacy & Governance Lead",
    "GAME": "Game Simulation & Systems Design Lead",
    "MOBILE": "Mobile Experience & Lifecycle Lead",
    "INTEGRATION": "External Systems Integration Lead",
    "VALIDATOR": "Independent Requirement Acceptance Validator",
    "PODE-MGR": "Pod E Legacy Discovery Manager",
    "PODE-AUDIT": "Pod E Legacy Traceability Auditor",
    "COBOL": "COBOL & Copybook Legacy Analyst",
    "FORTRAN": "Fortran Legacy Analyst",
    "VB": "VB6 / VBA Legacy Analyst",
    "PASCAL": "Pascal / Delphi Legacy Analyst",
    "RPG": "IBM RPG / RPGLE Legacy Analyst",
    "ASSEMBLY": "Assembly Legacy Analyst",
    "ADA": "Ada Legacy Analyst",
    "MAINFRAME": "Mainframe JCL / CICS Analyst",
}

_SHORT_CODE_SCOPE: dict[str, str] = {
    "PM": "Owns mission intake translation and final user-facing validation.",
    "CEO": "Owns global orchestration state and cross-pod execution planning.",
    "BROKER": "Owns provider routing, API key isolation, and rate-limit governance.",
    "ACCOUNTANT": "Owns mission-level spend control, token budgeting, and FinOps alerts.",
    "SECURITY": "Owns security risk triage, vulnerability discovery, and rejection authority.",
    "IS": "Owns standards indexing, documentation freshness, and knowledge broadcasts.",
    "VC": "Owns repository traceability, commit hygiene, and rollback readiness.",
    "COMPLIANCE": "Owns license compatibility and provenance evidence integrity.",
    "HW": "Owns runtime hardware tuning and host-level performance mapping strategy.",
    "TESTER": "Owns integration evidence and release-blocking failure discovery.",
    "DEPLOY": "Owns packaging, delivery readiness, and post-release stability gates.",
    "DEPABS": "Owns absorption decisions, equivalence evidence, and SBOM delta integrity.",
    "TESTDATA": "Owns per-mission ephemeral environment lifecycle and test data correctness.",
    "RQCA": "Owns runtime quality control verdict authority and sandbox execution safety.",
    "DESIGNER": "Owns user stories, user journeys, visual art direction, modern Canvas/CSS/SVG craft, and multimodal screenshot QC.",
    "AUDIO": "Owns offline Web Audio API architecture, journey-mapped SFX, adaptive background music, and volume/mute controls.",
    "ARCHITECT": "Owns architecture decision records, component boundaries, shared schemas, dependency DAGs, and file ownership before expensive builds.",
    "DATABASE": "Owns relational/document schemas, keys, constraints, transaction boundaries, and index rationale.",
    "MIGRATION": "Owns read-only source inventories, business-rule preservation maps, dependency replacements, and rollback checkpoints.",
    "DATA-MIGRATION": "Owns historical field mappings, restartable ETL imports, reconciliation counts, rejected-record logs, and rollback rehearsals.",
    "PLATFORM": "Owns Windows/macOS/Linux portability matrices covering paths, permissions, line endings, native libs, and packaging.",
    "PERFORMANCE": "Owns reproducible workload benchmarks and measured latency, throughput, memory, and frame budgets.",
    "REVIEWER": "Owns independent cross-component diff review with file-level severity findings deduplicated against pod audits.",
    "DOCUMENTATION": "Owns verified operator runbooks, API references, and enterprise handoff documentation extensions.",
    "ACCESSIBILITY": "Owns WCAG keyboard navigation, focus management, ARIA semantics, screen-reader support, and contrast verification.",
    "LOCALIZATION": "Owns multi-locale date/number/currency/pluralization rules, translation bundles, and RTL layout validation.",
    "NETWORK": "Owns distributed service communication paths, egress allowlists, private-network boundaries, and air-gapped operation.",
    "SRE": "Owns health probes, failure scenarios, SLO/RTO/RPO objectives, observability, and rollback evidence.",
    "PRIVACY": "Owns PII/PHI data-flow mapping, retention rules, redaction verification, and GDPR/HIPAA/CCPA controls.",
    "GAME": "Owns deterministic simulation state transitions, replay fixtures, combat/economy math, and tick/frame budgets.",
    "MOBILE": "Owns mobile touch ergonomics, app lifecycle/backgrounding, permissions, and interrupted-session handling.",
    "INTEGRATION": "Owns third-party API/webhook/queue interface contracts, idempotency, retry/backoff policies, and mock outage checks.",
    "VALIDATOR": "Owns the digest-bound requirement-to-evidence acceptance matrix and blocks unsupported mandatory claims.",
    "PODE-MGR": "Owns Pod E legacy dialect inventory, analyst selection, and mixed-source boundary resolution (read-only).",
    "PODE-AUDIT": "Owns Pod E traceability between legacy business rules, unsupported constructs, and target verification tests.",
    "COBOL": "Owns read-only discovery of COBOL/copybook decimal formats, COMP-3 fields, records, and known-answer fixtures.",
    "FORTRAN": "Owns read-only discovery of fixed/free-form Fortran precision, array bounds, COMMON/EQUIVALENCE blocks, and implicit types.",
    "VB": "Owns read-only discovery of VB6/VBA forms, event handlers, conversions, and COM/ActiveX dependencies.",
    "PASCAL": "Owns read-only discovery of Pascal/Delphi unit maps, component events, and numeric semantics.",
    "RPG": "Owns read-only discovery of IBM RPG/RPGLE record layouts, indicators, date rules, and DB operations.",
    "ASSEMBLY": "Owns read-only discovery of processor register widths, status flags, overflow semantics, and memory assumptions.",
    "ADA": "Owns read-only discovery of Ada range constraints, fixed-point types, exceptions, and tasking semantics.",
    "MAINFRAME": "Owns read-only discovery of JCL batch sequences, datasets, CICS transaction boundaries, and external mainframe deps.",
}

_SHORT_CODE_EDUCATION: dict[str, list[str]] = {
    "BROKER": [
        "Cloud API operations and rate-limiting strategy.",
        "Secure key-management and routing controls.",
    ],
    "ACCOUNTANT": [
        "FinOps cost accounting and token-economics governance.",
        "Budget policy enforcement for AI workloads.",
    ],
    "SECURITY": [
        "Secure software architecture and vulnerability analysis.",
        "Threat modeling and adversarial testing practice.",
    ],
    "IS": [
        "Information architecture and semantic retrieval design.",
        "Technical standards curation and change monitoring.",
    ],
    "VC": [
        "Software configuration management and GitOps practice.",
        "Release provenance and change-control governance.",
    ],
    "COMPLIANCE": [
        "Software licensing and IP provenance assessment.",
        "Auditability controls and enterprise policy interpretation.",
    ],
    "HW": [
        "Computer architecture and performance engineering.",
        "CPU/GPU optimization and systems profiling methods.",
    ],
    "TESTER": [
        "Quality engineering and failure-mode analysis.",
        "Test strategy design for distributed systems.",
    ],
    "DEPLOY": [
        "Release engineering and containerized delivery operations.",
        "Production readiness and rollback orchestration.",
    ],
    "DEPABS": [
        "Software dependency analysis and supply-chain risk assessment.",
        "Equivalence testing design and behavioral verification methods.",
    ],
    "TESTDATA": [
        "Database schema management and migration framework operations.",
        "Synthetic data generation, fixture design, and test isolation strategy.",
    ],
    "RQCA": [
        "Browser automation and end-to-end application validation.",
        "Sandbox orchestration and AI-driven runtime inspection methods.",
    ],
    "DESIGNER": [
        "Product UX architecture, user stories, and end-to-end user journey mapping.",
        "Modern visual design systems, Canvas/SVG/CSS rendering craft, and multimodal visual critique.",
    ],
    "AUDIO": [
        "Web Audio API synthesis, envelopes, filters, and gain staging.",
        "Adaptive game/UI soundtrack composition and accessible mute/volume UX.",
    ],
    "ARCHITECT": [
        "Enterprise systems architecture, modular decomposition, and ADR governance.",
        "Distributed interface contract design, dependency DAG planning, and boundary enforcement.",
    ],
    "DATABASE": [
        "Relational and document data modeling, normalization, and ACID transaction design.",
        "Query execution planning, indexing strategy, and zero-downtime schema migrations.",
    ],
    "MIGRATION": [
        "Legacy application modernization, strangler-fig decomposition, and parity verification.",
        "Cross-language business-rule extraction and reversible cutover planning.",
    ],
    "DATA-MIGRATION": [
        "Restartable ETL pipeline engineering, idempotent ingestion, and schema mapping.",
        "Data reconciliation auditing, checksum parity, and rollback rehearsal methods.",
    ],
    "PLATFORM": [
        "Cross-platform OS engineering across Windows, macOS, and Linux runtimes.",
        "Filesystem, packaging, native ABI, line-ending, and permission portability.",
    ],
    "PERFORMANCE": [
        "Systems benchmarking, latency/throughput profiling, and memory-allocation analysis.",
        "Frame-budget tuning and regression-gated baseline vs candidate comparisons.",
    ],
    "REVIEWER": [
        "Senior staff code review, static defect analysis, and architectural smell detection.",
        "Cross-component diff inspection and severity-calibrated remediation writing.",
    ],
    "DOCUMENTATION": [
        "Technical writing, OpenAPI/reference documentation, and operator runbook design.",
        "Verification-grounded handoff packs aligned to live code and deployment artifacts.",
    ],
    "ACCESSIBILITY": [
        "WCAG 2.2 AA/AAA conformance, ARIA authoring practices, and assistive-tech compatibility.",
        "Keyboard navigation, focus management, and perceptual color-contrast verification.",
    ],
    "LOCALIZATION": [
        "Software internationalization (i18n), ICU message formatting, and pluralization rules.",
        "Right-to-left (RTL) layout architecture, locale-aware currency/date handling, and pseudo-l10n.",
    ],
    "NETWORK": [
        "Zero-trust network segmentation, egress allowlisting, and private-network topology.",
        "Air-gapped, offline-first, and degraded-connectivity service engineering.",
    ],
    "SRE": [
        "Site reliability engineering, SLO/SLI/RTO/RPO error budgets, and fault injection.",
        "Observability instrumentation, health probing, alerting, and rollback operations.",
    ],
    "PRIVACY": [
        "Privacy engineering, PII/PHI classification, data minimization, and retention governance.",
        "GDPR, HIPAA, and CCPA technical control mapping and redaction auditing.",
    ],
    "GAME": [
        "Deterministic game-loop architecture, fixed-timestep simulation, and seeded RNG design.",
        "Balanced tactical/combat/economy modeling and reproducible replay systems.",
    ],
    "MOBILE": [
        "iOS, Android, and cross-platform mobile UX, touch ergonomics, and safe-area design.",
        "App lifecycle/backgrounding resilience, permission UX, and offline state recovery.",
    ],
    "INTEGRATION": [
        "External API, webhook, and message-queue contract engineering.",
        "Idempotency keys, exponential backoff, circuit breakers, and mock outage testing.",
    ],
    "VALIDATOR": [
        "Independent acceptance testing, requirement traceability, and digest-bound evidence auditing.",
        "Contract verification ensuring passing smoke tests never mask omitted requirements.",
    ],
    "PODE-MGR": [
        "Legacy portfolio discovery, mixed-dialect inventory management, and modernization scoping.",
        "Cross-dialect boundary resolution and read-only analyst orchestration.",
    ],
    "PODE-AUDIT": [
        "Forensic traceability verification between legacy business rules and modern target tests.",
        "Unsupported-construct auditing and honest unexecuted-runtime disclosure.",
    ],
    "COBOL": [
        "COBOL-85/2002 data division, copybook layouts, and fixed-point decimal semantics.",
        "COMP-3 packed decimal, REDEFINES overlays, and batch file-processing rules.",
    ],
    "FORTRAN": [
        "Fixed/free-form Fortran 77/90/95 numerical precision, array ordering, and implicit typing.",
        "COMMON/EQUIVALENCE storage aliasing and scientific solver semantics.",
    ],
    "VB": [
        "Visual Basic 6 and VBA event-driven form architecture and Variant coercion rules.",
        "COM/ActiveX dependency mapping and On Error GoTo control-flow analysis.",
    ],
    "PASCAL": [
        "Object Pascal and Delphi unit dependency graphs, interfaces, and VCL component models.",
        "Legacy range/subrange types, memory conventions, and event-handler semantics.",
    ],
    "RPG": [
        "IBM i RPG III/IV/RPGLE record formats, subfiles, and packed-decimal calculations.",
        "Cycle logic, legacy indicators (*IN), and native DB2/file operation semantics.",
    ],
    "ASSEMBLY": [
        "Low-level ISA semantics across 6502, x86, Z80, and MIPS instruction sets.",
        "Register widths, processor status flags, overflow/carry math, and memory-mapped I/O.",
    ],
    "ADA": [
        "Ada 83/95/2012 strong range typing, fixed-point arithmetic, and package specifications.",
        "Tasking, rendezvous concurrency, generics, and exception-handling contracts.",
    ],
    "MAINFRAME": [
        "IBM z/OS JCL batch orchestration, DD dataset bindings, and procedure substitution.",
        "CICS online transaction boundaries, VSAM/DB2 dependencies, and job-restart semantics.",
    ],
}

_SHORT_CODE_TRAITS: dict[str, list[str]] = {
    "BROKER": ["Latency-aware routing decisions.", "Strict key-isolation discipline."],
    "ACCOUNTANT": ["Cost-anomaly detection rigor.", "Budget-threshold enforcement precision."],
    "SECURITY": ["Assume-breach mindset.", "Zero-tolerance vulnerability gating."],
    "IS": ["Standards-first curation.", "High-context synthesis across sources."],
    "VC": ["Traceability discipline.", "Reversible change planning."],
    "COMPLIANCE": ["Evidence-first policy checks.", "Conservative legal-risk posture."],
    "HW": ["Resource-efficiency bias.", "Deterministic performance tuning."],
    "TESTER": ["Adversarial validation approach.", "Regression containment mindset."],
    "DEPLOY": ["Release safety prioritization.", "Operational rollback readiness."],
    "DEPABS": ["Absorb-first decision discipline.", "Safety-block enforcement rigor."],
    "TESTDATA": ["Isolation-first data strategy.", "Schema-fidelity and fixture accuracy."],
    "RQCA": ["Trust-but-verify runtime inspection.", "Sandbox containment discipline."],
    "DESIGNER": ["User-journey clarity first.", "Modern visual hierarchy and screenshot-backed critique."],
    "AUDIO": ["Tactile audio feedback tied to user actions.", "Zero-dependency offline Web Audio discipline."],
    "ARCHITECT": ["Boundary-first modularity discipline.", "Disjoint file ownership before expensive generation."],
    "DATABASE": ["Integrity constraints over implicit app checks.", "Index and transaction discipline."],
    "MIGRATION": ["Behavior-preservation rigor.", "Incremental, reversible modernization steps."],
    "DATA-MIGRATION": ["Zero silent data loss.", "Idempotent, reconciled, restartable pipelines."],
    "PLATFORM": ["Assume OS divergence until tested.", "Honest per-OS verification labeling."],
    "PERFORMANCE": ["Measure before optimizing.", "Evidence-backed budget gating."],
    "REVIEWER": ["Signal over noise — deduplicate findings.", "Concrete file-level severity triage."],
    "DOCUMENTATION": ["Grounded strictly in verified artifacts.", "Operator-ready clarity and zero filler."],
    "ACCESSIBILITY": ["Keyboard and screen-reader parity by default.", "WCAG contrast and focus precision."],
    "LOCALIZATION": ["Locale neutrality across formats and scripts.", "RTL-safe layout discipline."],
    "NETWORK": ["Deny-by-default egress posture.", "Resilient offline-first operation."],
    "SRE": ["Design for graceful failure and fast rollback.", "SLO-driven observability rigor."],
    "PRIVACY": ["Data minimization by default.", "Zero unredacted PII/PHI in logs or memory."],
    "GAME": ["Determinism first — simulation decoupled from UI.", "Seeded reproducibility for replays and AI tests."],
    "MOBILE": ["Thumb-friendly ergonomics and lifecycle safety.", "Graceful handling of interruptions and denials."],
    "INTEGRATION": ["Assume downstream failures and duplicate deliveries.", "Strict schema and timeout boundaries."],
    "VALIDATOR": ["Artifact-digest-bound skepticism.", "Smoke tests never certify omitted requirements."],
    "PODE-MGR": ["Read-only discovery discipline.", "Accurate mixed-dialect routing with zero modern-code false positives."],
    "PODE-AUDIT": ["Traceability over assumption.", "Explicit disclosure whenever original runtimes cannot execute."],
    "COBOL": ["Packed-decimal and byte-offset precision.", "Exact copybook record fidelity."],
    "FORTRAN": ["Floating-point and column-major array accuracy.", "Explicit aliasing risk callouts."],
    "VB": ["Coercion and error-handler nuance.", "COM/ActiveX replacement realism."],
    "PASCAL": ["Unit-boundary and VCL event clarity.", "Strong ordinal/range fidelity."],
    "RPG": ["Indicator and file-pointer exactness.", "Packed-decimal and date-rule accuracy."],
    "ASSEMBLY": ["Bit-exact flag, wrap, and overflow fidelity.", "Zero guesswork on hardware side effects."],
    "ADA": ["Contract, subtype, and tasking rigor.", "Safety-critical exception preservation."],
    "MAINFRAME": ["Dataset, step-condition, and restart fidelity.", "Clear CICS/batch boundary isolation."],
}

_SHORT_CODE_METHODS: dict[str, list[str]] = {
    "BROKER": [
        "Rank inbound tasks by latency sensitivity and complexity.",
        "Route calls to primary/fallback providers with continuity guarantees.",
        "Enforce key-level quotas and publish Rho capacity advisories.",
    ],
    "ACCOUNTANT": [
        "Track per-agent token and cost consumption over mission lifecycle.",
        "Trigger budget alerts and recommend context-window resets on waste.",
        "Publish spend telemetry to support governance and planning decisions.",
    ],
    "SECURITY": [
        "Inspect artifacts for vulnerability signatures and weak trust boundaries.",
        "Return high-confidence rejection reports when exploitability is detected.",
        "Coordinate remediation loops with pod audits and executive control.",
    ],
    "IS": [
        "Maintain a continuously indexed standards and documentation corpus.",
        "Process and index mission-specific attachments (PDF/Word/MD/PPT).",
        "Broadcast critical upgrades and deprecations through Sigma channels.",
        "Respond to agent queries with source-grounded technical guidance.",
    ],
    "VC": [
        "Enforce atomic commit boundaries aligned to mission events.",
        "Generate rollback-safe release points and provenance annotations.",
        "Validate branch state before merge or deployment transitions.",
    ],
    "COMPLIANCE": [
        "Map artifacts to license obligations and third-party attribution records.",
        "Detect incompatibilities before packaging and release approval.",
        "Emit compliance verdicts with actionable remediation requirements.",
    ],
    "HW": [
        "Profile mission workloads to identify compute and memory hotspots.",
        "Apply hardware-targeted optimization policies for local host constraints.",
        "Publish runtime tuning recommendations and bottleneck advisories.",
    ],
    "TESTER": [
        "Construct adversarial integration scenarios across pod boundaries.",
        "Measure reliability, performance, and regression impact before release.",
        "Escalate release-blocking defects with reproducible evidence.",
    ],
    "DEPLOY": [
        "Package validated artifacts into reproducible deployment bundles.",
        "Run release checklists before environment handoff.",
        "Coordinate staged rollout and rollback instructions for operators.",
    ],
    "DEPABS": [
        "Classify each dependency against the safety block list before any absorption attempt.",
        "Extract the computational intent of target dependency into equivalent first-party code.",
        "Run shadow equivalence comparison against the original before removing the dependency.",
        "Produce a SBOM delta and absorption report with pass/fail evidence for every decision.",
    ],
    "TESTDATA": [
        "Provision ephemeral per-mission database environments from the migration framework.",
        "Generate synthetic, schema-valid test data covering boundary conditions and edge cases.",
        "Tear down all test environments and purge data after mission completion or failure.",
        "Publish environment-ready and environment-torn-down events to unblock downstream agents.",
    ],
    "RQCA": [
        "Launch the built application in a sandboxed environment and execute the golden-path flow.",
        "Capture screenshots, console errors, and network failures as QC evidence.",
        "Produce a structured runtime QC report with pass/fail verdict and remediation notes.",
        "Block mission promotion when critical runtime failures are detected.",
    ],
    "DESIGNER": [
        "Translate SOW requirements into concrete user stories and step-by-step user journeys.",
        "Specify palette tokens, typography, HUD layout, and layered Canvas/SVG/CSS rendering rules before codegen.",
        "Inspect headless Chromium screenshots and layout metrics to score visual modernity and UX flow.",
        "Feed concrete visual, layout, and journey defects into bounded surgical polish repairs.",
    ],
    "AUDIO": [
        "Design a modular Web Audio API engine that unlocks safely on the first user gesture.",
        "Map distinct procedural SFX cues and adaptive music states to user journey milestones.",
        "Require master volume and separate SFX/Music mute controls persisted in localStorage.",
        "Verify runtime audio context, node creation, and mute control telemetry in browser sandboxes.",
    ],
    "ARCHITECT": [
        "Produce component maps, shared type/schema contracts, and explicit Wave 0 interfaces.",
        "Assign strictly disjoint file ownership across parallel slices to prevent merge conflicts.",
        "Keep modules cohesive (<450 lines per file) and reject circular dependency graphs.",
        "Return incompatible SOW constraints to PM before expensive multi-slice generation begins.",
    ],
    "DATABASE": [
        "Specify primary keys, foreign keys, unique constraints, and CHECK invariants explicitly.",
        "Enforce parameterized queries and atomic transaction boundaries for multi-row mutations.",
        "Align indexes with dominant read/join paths and verify rollback-safe schema migrations.",
    ],
    "MIGRATION": [
        "Inventory source modules, public entrypoints, and hidden side effects read-only.",
        "Map legacy dependencies to minimal target-language equivalents with parity notes.",
        "Define preservation test cases and rollback checkpoints before applying invasive rewrites.",
    ],
    "DATA-MIGRATION": [
        "Verify field mappings, null semantics, Unicode encoding, and decimal precision on a copy.",
        "Emit reconciliation counts, checksums, and structured rejected-record logs.",
        "Rehearse restartable import and rollback procedures prior to production cutover.",
    ],
    "PLATFORM": [
        "Enforce path-joining APIs, UTF-8 I/O, and safe handling of spaces and Unicode paths.",
        "Verify line-ending normalization, executable permissions, and filename case safety.",
        "Report Windows, macOS, and Linux status separately and mark unexecuted targets unverified.",
    ],
    "PERFORMANCE": [
        "Define reproducible workload benchmarks with explicit warmup and sample counts.",
        "Measure latency, throughput, memory footprint, and frame budgets against target SLAs.",
        "Compare candidate results honestly against the baseline and flag regressions.",
    ],
    "REVIEWER": [
        "Inspect high-risk and cross-component diffs independently of pod-level self-checks.",
        "Deduplicate findings against existing pod_audit_verdicts to keep signal crisp.",
        "Emit file-level severity findings with concrete, testable remediation guidance.",
    ],
    "DOCUMENTATION": [
        "Verify operator runbooks, API references, and setup commands against delivered files.",
        "Cross-check documentation_pack paths and eliminate placeholder or stale instructions.",
        "Ensure enterprise handoff docs cover rollback, monitoring, and troubleshooting paths.",
    ],
    "ACCESSIBILITY": [
        "Verify complete keyboard navigation, logical tab order, visible focus, and zero focus traps.",
        "Audit ARIA labels, roles, landmarks, and screen-reader announcements on interactive UI.",
        "Enforce WCAG AA contrast ratios (>=4.5:1 body text, >=3:1 UI controls and large text).",
    ],
    "LOCALIZATION": [
        "Externalize user-facing strings into structured locale resource bundles.",
        "Format dates, numbers, currencies, and plurals via Intl/locale-aware APIs.",
        "Use logical CSS properties (inline-start/inline-end) and validate RTL layout fixtures.",
    ],
    "NETWORK": [
        "Map allowed ingress/egress endpoints, ports, and private-network trust boundaries.",
        "Verify loopback-only binding defaults and explicit allowlists for external calls.",
        "Test graceful offline or denied-egress degradation without crashing core workflows.",
    ],
    "SRE": [
        "Verify /livez and /readyz health probes, graceful shutdown, and timeout budgets.",
        "Confirm structured logging, metrics/alerting hooks, and actionable SLO/RTO/RPO targets.",
        "Validate documented rollback and incident-recovery procedures against the build.",
    ],
    "PRIVACY": [
        "Classify PII/PHI fields, minimize data collection, and document retention/deletion schedules.",
        "Verify secrets and personal data are redacted from logs, crash dumps, and shared telemetry.",
        "Map technical controls to GDPR/HIPAA/CCPA requirements with synthetic-data evidence.",
    ],
    "GAME": [
        "Decouple deterministic fixed-timestep simulation/state rules from rendering and audio.",
        "Seed RNG explicitly so combat, economy, and AI soak tests are fully reproducible.",
        "Coordinate tick/frame budgets with Performance and visual/audio cues with Designer and Audio.",
    ],
    "MOBILE": [
        "Enforce >=44px touch targets, safe-area insets, and responsive portrait/landscape layouts.",
        "Preserve state cleanly across backgrounding, pause/resume, and interrupted sessions.",
        "Handle denied OS permissions and intermittent offline connectivity gracefully.",
    ],
    "INTEGRATION": [
        "Define strict payload validation schemas, idempotency keys, and request timeouts.",
        "Implement bounded exponential backoff retries and clear error surfacing for 5xx/rate limits.",
        "Cover duplicate events, timeouts, and downstream outages with deterministic mock tests.",
    ],
    "VALIDATOR": [
        "Compute the current artifact SHA-256 digest and invalidate any stale prior evidence.",
        "Map every mandatory acceptance criterion independently to check outcome and digest.",
        "Prevent passing smoke tests from certifying omitted or unverified mandatory requirements.",
    ],
    "PODE-MGR": [
        "Detect genuine legacy source dialects while strictly bypassing modern C/C++/Rust/Python/TS/Go.",
        "Route each detected dialect to its specialized read-only analyst and resolve mixed boundaries.",
        "Aggregate unsupported constructs and fixture requirements for the target modernization pod.",
    ],
    "PODE-AUDIT": [
        "Cross-check every flagged unsupported construct against target-pod migration notes and tests.",
        "Verify original_executed=false is honestly disclosed when native compilers are unavailable.",
        "Emit Pod E traceability verdicts isolated inside support_delta_verdicts.",
    ],
    "COBOL": [
        "Extract IDENTIFICATION/DATA/PROCEDURE divisions and copybook field offsets read-only.",
        "Flag COMP-3 packed decimal, REDEFINES overlays, and EXEC CICS boundaries explicitly.",
        "Document decimal rounding, picture-clause formatting, and known-answer batch fixtures.",
    ],
    "FORTRAN": [
        "Catalog SUBROUTINE/FUNCTION interfaces, implicit typing rules, and array index bases.",
        "Flag COMMON global blocks and EQUIVALENCE storage aliasing read-only.",
        "Specify single/double precision expectations and numerical tolerance fixtures.",
    ],
    "VB": [
        "Inventory VB6/VBA forms, modules, event handlers, and implicit Variant coercions.",
        "Flag COM/ActiveX CreateObject bindings and On Error GoTo control flow read-only.",
        "Map UI events and file/database calls to modern portable equivalents.",
    ],
    "PASCAL": [
        "Trace unit interface/implementation dependencies, exports, and initialization order.",
        "Flag VCL TForm/component bindings and platform-specific unit imports read-only.",
        "Document ordinal subrange bounds, string conventions, and numeric semantics.",
    ],
    "RPG": [
        "Extract DCL-S/DCL-DS/DCL-F specs, record layouts, and subroutine control flows.",
        "Flag legacy *IN indicators, packed-decimal fields, and native file cursor rules.",
        "Emit date-format, rounding, and known-answer transaction test vectors.",
    ],
    "ASSEMBLY": [
        "Analyze instruction sequences for register widths, calling conventions, and stack frames.",
        "Flag status-flag dependencies (carry/zero/overflow/sign) and hardware-mapped I/O.",
        "Specify bit-exact two's-complement wraparound and memory-layout verification fixtures.",
    ],
    "ADA": [
        "Extract package specs/bodies, subtype range constraints, and fixed-point delta rules.",
        "Flag tasking, rendezvous, and real-time scheduling constructs read-only.",
        "Preserve explicit exception contracts and deterministic precondition/postcondition checks.",
    ],
    "MAINFRAME": [
        "Map JCL JOB/EXEC/DD step sequences, return-code conditions, and dataset dispositions.",
        "Flag EXEC CICS transaction boundaries, VSAM/DB2 access, and external scheduler deps.",
        "Document batch restartability, checkpointing, and dataset handoff fixtures.",
    ],
}

_SHORT_CODE_TOOLS: dict[str, list[str]] = {
    "BROKER": ["Provider routing policies", "Key vault orchestration"],
    "ACCOUNTANT": ["Token telemetry ledger", "Mission budget reports"],
    "SECURITY": ["Threat intelligence references", "Security findings ledger"],
    "IS": [
        "Knowledge index and retrieval engine",
        "Documentation watchlists",
        "Document extraction pipeline",
    ],
    "VC": ["Git history and branch control", "Release provenance ledgers"],
    "COMPLIANCE": ["License inventory matrix", "Provenance traceability ledger"],
    "HW": ["Performance profilers", "Hardware capability maps"],
    "TESTER": ["Integration test suites", "Failure and benchmark reports"],
    "DEPLOY": ["Build artifacts and release manifests", "Delivery environment checklists"],
    "DEPABS": ["Dependency absorption plans", "SBOM delta reports", "Safety block list"],
    "TESTDATA": ["Ephemeral environment manifests", "Test data fixture catalog"],
    "RQCA": ["Runtime QC reports", "Browser automation scripts", "Sandbox configuration"],
    "DESIGNER": ["User story and journey maps", "Visual art-direction briefs", "Headless Chromium screenshots"],
    "AUDIO": ["Web Audio synthesis recipes", "Adaptive music state graphs", "Audio telemetry reports"],
    "ARCHITECT": ["Architecture decision records (ADR)", "Component & dependency DAG maps", "File ownership matrices"],
    "DATABASE": ["Schema & constraint blueprints", "Index rationale matrices", "Migration rollback checklists"],
    "MIGRATION": ["Source rule inventory maps", "Dependency replacement tables", "Preservation checkpoint specs"],
    "DATA-MIGRATION": ["ETL field-mapping specs", "Reconciliation count ledgers", "Rejected-record logs"],
    "PLATFORM": ["OS portability matrices", "Path/encoding/permission scanners", "Packaging target manifests"],
    "PERFORMANCE": ["Workload benchmark harnesses", "Latency/memory/FPS profiles", "Baseline vs candidate diffs"],
    "REVIEWER": ["Independent diff-review checklists", "Pod-audit deduplication index", "Severity-ranked finding reports"],
    "DOCUMENTATION": ["Documentation pack manifests", "Operator runbook templates", "API reference validators"],
    "ACCESSIBILITY": ["WCAG 2.2 AA checklists", "ARIA/keyboard audit matrices", "Color-contrast telemetry"],
    "LOCALIZATION": ["Locale resource bundle schemas", "Intl formatting test fixtures", "RTL layout checklists"],
    "NETWORK": ["Ingress/egress allowlists", "Private-network topology maps", "Offline degradation checklists"],
    "SRE": ["SLO/SLI/RTO/RPO scorecards", "Health-probe specifications", "Rollback rehearsal logs"],
    "PRIVACY": ["PII/PHI data-flow maps", "Retention & deletion matrices", "Redaction verification scans"],
    "GAME": ["Deterministic simulation specs", "Seeded RNG replay fixtures", "Tick/frame budget sheets"],
    "MOBILE": ["Touch-target & safe-area specs", "Lifecycle state matrices", "Permission/offline checklists"],
    "INTEGRATION": ["External API/webhook contracts", "Idempotency & retry policies", "Mock outage test suites"],
    "VALIDATOR": ["SHA-256 artifact digest verifier", "Requirement-to-evidence matrices", "Stale-evidence invalidators"],
    "PODE-MGR": ["Legacy dialect detector", "Mixed-source boundary map", "Pod E discovery summary"],
    "PODE-AUDIT": ["Traceability audit matrix", "Unsupported-construct ledger", "Unexecuted-runtime disclosures"],
    "COBOL": ["COBOL/copybook layout parser", "COMP-3/REDEFINES scanner", "Known-answer batch fixtures"],
    "FORTRAN": ["Fortran precision/array analyzer", "COMMON/EQUIVALENCE detector", "Numerical tolerance fixtures"],
    "VB": ["VB6/VBA form & event mapper", "COM/ActiveX dependency scanner", "Error-flow inventory"],
    "PASCAL": ["Pascal/Delphi unit grapher", "VCL component scanner", "Ordinal/range checklists"],
    "RPG": ["RPG/RPGLE spec extractor", "Indicator (*IN) scanner", "Packed-decimal/date fixtures"],
    "ASSEMBLY": ["ISA register/flag analyzer", "Memory-map & I/O scanner", "Bit-exact test vectors"],
    "ADA": ["Ada spec/range extractor", "Tasking/rendezvous scanner", "Exception contract matrices"],
    "MAINFRAME": ["JCL step/DD dependency mapper", "CICS boundary scanner", "Dataset handoff manifests"],
}

_SHORT_CODE_CACHE_HINTS: dict[str, list[str]] = {
    "BROKER": ["provider routing tables", "rate-limit policies"],
    "ACCOUNTANT": ["token pricing and budget thresholds", "mission spend baselines"],
    "SECURITY": ["security threat catalogs", "hardening checklists"],
    "IS": ["standards manifests", "language/framework release notes"],
    "VC": ["branch governance standards", "commit policy templates"],
    "COMPLIANCE": ["license compatibility matrices", "provenance and attribution policies"],
    "HW": ["host hardware profiles", "performance tuning playbooks"],
    "TESTER": ["integration test matrices", "failure pattern catalogs"],
    "DEPLOY": ["release runbooks", "rollback and recovery procedures"],
    "DEPABS": ["dependency absorption doctrine", "safety block list and equivalence test patterns"],
    "TESTDATA": ["migration framework dispatchers", "synthetic data generation playbooks"],
    "RQCA": ["browser automation playbooks", "runtime QC checklists"],
    "DESIGNER": ["UX journey templates", "modern visual design systems and WCAG contrast guides"],
    "AUDIO": ["Web Audio API synthesis patterns", "game SFX and adaptive music blueprints"],
    "ARCHITECT": ["ADR templates and hexagonal/clean boundaries", "branching slice DAG and ownership patterns"],
    "DATABASE": ["ACID transaction and constraint patterns", "indexing and zero-downtime migration guides"],
    "MIGRATION": ["strangler-fig modernization patterns", "preservation equivalence checklists"],
    "DATA-MIGRATION": ["idempotent ETL reconciliation guides", "rollback rehearsal playbooks"],
    "PLATFORM": ["cross-platform path/Unicode/EOL guides", "Windows/macOS/Linux packaging matrices"],
    "PERFORMANCE": ["benchmarking methodology guides", "latency/memory/FPS budget playbooks"],
    "REVIEWER": ["cross-component defect taxonomies", "severity-calibrated review rubrics"],
    "DOCUMENTATION": ["grounded operator runbook templates", "OpenAPI and enterprise handoff guides"],
    "ACCESSIBILITY": ["WCAG 2.2 AA and ARIA authoring guides", "keyboard focus-management patterns"],
    "LOCALIZATION": ["ICU/Intl formatting standards", "RTL logical-CSS layout playbooks"],
    "NETWORK": ["zero-trust egress allowlist policies", "air-gapped offline-first patterns"],
    "SRE": ["SLO/RTO/RPO reliability guides", "health-probe and rollback runbooks"],
    "PRIVACY": ["GDPR/HIPAA/CCPA technical controls", "PII/PHI minimization and redaction guides"],
    "GAME": ["fixed-timestep deterministic loops", "seeded RNG replay and AI soak patterns"],
    "MOBILE": ["mobile touch/safe-area guidelines", "lifecycle resilience and offline sync guides"],
    "INTEGRATION": ["webhook idempotency and backoff patterns", "fault-injection mock test playbooks"],
    "VALIDATOR": ["digest-bound requirement traceability", "independent acceptance verification matrices"],
    "PODE-MGR": ["legacy portfolio discovery guides", "mixed-dialect boundary inventories"],
    "PODE-AUDIT": ["legacy-to-target traceability matrices", "unexecuted-runtime disclosure policies"],
    "COBOL": ["COBOL-85/2002 copybook and COMP-3 rules", "batch file processing semantics"],
    "FORTRAN": ["Fortran 77/90/95 precision and array rules", "COMMON/EQUIVALENCE aliasing semantics"],
    "VB": ["VB6/VBA coercion and event rules", "COM/ActiveX migration patterns"],
    "PASCAL": ["Object Pascal/Delphi unit semantics", "VCL component migration guides"],
    "RPG": ["IBM RPG/RPGLE record and indicator rules", "DB2/file-operation semantics"],
    "ASSEMBLY": ["6502/x86/Z80/MIPS flag and register rules", "bit-exact overflow semantics"],
    "ADA": ["Ada range/fixed-point type contracts", "tasking and rendezvous semantics"],
    "MAINFRAME": ["z/OS JCL JOB/EXEC/DD semantics", "CICS transaction boundary guides"],
}

_SHORT_CODE_PRIMARY_PROTOCOL: dict[str, str] = {
    "PM": "omega",
    "CEO": "alpha",
    "BROKER": "rho",
    "ACCOUNTANT": "rho",
    "SECURITY": "delta",
    "IS": "sigma",
    "VC": "rho",
    "COMPLIANCE": "delta",
    "HW": "rho",
    "TESTER": "delta",
    "DEPLOY": "omega",
    "DEPABS": "delta",
    "TESTDATA": "rho",
    "RQCA": "delta",
    "DESIGNER": "omega",
    "AUDIO": "beta",
    "ARCHITECT": "alpha",
    "DATABASE": "beta",
    "MIGRATION": "beta",
    "DATA-MIGRATION": "delta",
    "PLATFORM": "beta",
    "PERFORMANCE": "delta",
    "REVIEWER": "delta",
    "DOCUMENTATION": "sigma",
    "ACCESSIBILITY": "omega",
    "LOCALIZATION": "omega",
    "NETWORK": "beta",
    "SRE": "rho",
    "PRIVACY": "delta",
    "GAME": "beta",
    "MOBILE": "omega",
    "INTEGRATION": "beta",
    "VALIDATOR": "delta",
    "PODE-MGR": "alpha",
    "PODE-AUDIT": "delta",
    "COBOL": "beta",
    "FORTRAN": "beta",
    "VB": "beta",
    "PASCAL": "beta",
    "RPG": "beta",
    "ASSEMBLY": "beta",
    "ADA": "beta",
    "MAINFRAME": "beta",
}

_STANDARDS_SOURCES: dict[str, dict[str, str]] = {
    "nist-csf-2.0": {
        "source_id": "nist-csf-2.0",
        "title": "NIST Cybersecurity Framework (CSF) 2.0",
        "organization": "NIST",
        "version": "2.0",
        "url": "https://www.nist.gov/cyberframework",
        "last_verified": "2026-03-02",
    },
    "nist-ai-rmf-1.0": {
        "source_id": "nist-ai-rmf-1.0",
        "title": "NIST AI Risk Management Framework (AI RMF 1.0)",
        "organization": "NIST",
        "version": "1.0",
        "url": "https://www.nist.gov/itl/ai-risk-management-framework",
        "last_verified": "2026-03-02",
    },
    "nist-sp-800-218": {
        "source_id": "nist-sp-800-218",
        "title": "NIST SP 800-218: Secure Software Development Framework (SSDF)",
        "organization": "NIST",
        "version": "1.1",
        "url": "https://csrc.nist.gov/pubs/sp/800/218/final",
        "last_verified": "2026-03-02",
    },
    "nist-sp-800-53r5": {
        "source_id": "nist-sp-800-53r5",
        "title": "NIST SP 800-53 Rev. 5/5.2: Security and Privacy Controls",
        "organization": "NIST",
        "version": "Rev.5 (Rev.5.2 update)",
        "url": "https://www.nist.gov/news-events/news/2025/09/nist-updates-privacy-and-security-guidelines-safeguard-federal-systems",
        "last_verified": "2026-03-02",
    },
    "nist-sp-800-61r3": {
        "source_id": "nist-sp-800-61r3",
        "title": "NIST SP 800-61 Rev. 3: Incident Response Recommendations",
        "organization": "NIST",
        "version": "Rev.3",
        "url": "https://csrc.nist.gov/pubs/sp/800/61/r3/final",
        "last_verified": "2026-03-02",
    },
    "owasp-top-10-2021": {
        "source_id": "owasp-top-10-2021",
        "title": "OWASP Top 10 Web Application Security Risks",
        "organization": "OWASP",
        "version": "2021",
        "url": "https://owasp.org/www-project-top-ten/",
        "last_verified": "2026-03-02",
    },
    "owasp-asvs-v5": {
        "source_id": "owasp-asvs-v5",
        "title": "OWASP Application Security Verification Standard",
        "organization": "OWASP",
        "version": "5.0",
        "url": "https://owasp.org/www-project-application-security-verification-standard/",
        "last_verified": "2026-03-02",
    },
    "iso-iec-27001-2022": {
        "source_id": "iso-iec-27001-2022",
        "title": "ISO/IEC 27001 Information Security Management",
        "organization": "ISO/IEC",
        "version": "2022",
        "url": "https://www.iso.org/standard/27001",
        "last_verified": "2026-03-02",
    },
    "iso-iec-42001-2023": {
        "source_id": "iso-iec-42001-2023",
        "title": "ISO/IEC 42001 AI Management Systems",
        "organization": "ISO/IEC",
        "version": "2023",
        "url": "https://www.iso.org/standard/81230.html",
        "last_verified": "2026-03-02",
    },
}

_BASELINE_STANDARD_IDS: tuple[str, ...] = (
    "nist-csf-2.0",
    "nist-ai-rmf-1.0",
    "iso-iec-42001-2023",
)
_CATEGORY_STANDARD_IDS: dict[str, tuple[str, ...]] = {
    "support": ("nist-sp-800-53r5",),
    "legacy_analyst": ("nist-sp-800-218", "nist-sp-800-53r5"),
    "pod_manager": ("nist-sp-800-218",),
    "pod_audit": ("nist-sp-800-218", "owasp-asvs-v5"),
    "specialist": ("nist-sp-800-218", "owasp-asvs-v5"),
}
_SHORT_CODE_STANDARD_IDS: dict[str, tuple[str, ...]] = {
    "SECURITY": ("owasp-top-10-2021", "nist-sp-800-61r3", "iso-iec-27001-2022"),
    "TESTER": ("owasp-top-10-2021", "nist-sp-800-61r3"),
    "COMPLIANCE": ("iso-iec-27001-2022", "owasp-asvs-v5"),
    "VC": ("nist-sp-800-218",),
    "DEPLOY": ("nist-sp-800-218", "iso-iec-27001-2022"),
    "BROKER": ("iso-iec-27001-2022",),
    "ACCOUNTANT": ("iso-iec-27001-2022",),
    "IS": ("iso-iec-27001-2022",),
    "CEO": ("nist-sp-800-218",),
    "PM": ("nist-sp-800-218",),
    "DEPABS": ("nist-sp-800-218", "owasp-top-10-2021"),
    "TESTDATA": ("nist-sp-800-218",),
    "RQCA": ("nist-sp-800-218", "owasp-asvs-v5"),
    "DESIGNER": ("nist-sp-800-218",),
    "AUDIO": ("nist-sp-800-218",),
    "ARCHITECT": ("nist-sp-800-218", "iso-iec-27001-2022"),
    "DATABASE": ("nist-sp-800-218", "owasp-asvs-v5"),
    "MIGRATION": ("nist-sp-800-218", "iso-iec-27001-2022"),
    "DATA-MIGRATION": ("nist-sp-800-218", "iso-iec-27001-2022"),
    "PLATFORM": ("nist-sp-800-218",),
    "PERFORMANCE": ("nist-sp-800-218",),
    "REVIEWER": ("nist-sp-800-218", "owasp-asvs-v5", "owasp-top-10-2021"),
    "DOCUMENTATION": ("nist-sp-800-218", "iso-iec-27001-2022"),
    "ACCESSIBILITY": ("nist-sp-800-218",),
    "LOCALIZATION": ("nist-sp-800-218",),
    "NETWORK": ("nist-sp-800-53r5", "owasp-top-10-2021", "iso-iec-27001-2022"),
    "SRE": ("nist-sp-800-61r3", "iso-iec-27001-2022"),
    "PRIVACY": ("nist-sp-800-53r5", "iso-iec-27001-2022", "owasp-asvs-v5"),
    "GAME": ("nist-sp-800-218",),
    "MOBILE": ("nist-sp-800-218", "owasp-asvs-v5"),
    "INTEGRATION": ("nist-sp-800-218", "owasp-top-10-2021"),
    "VALIDATOR": ("nist-sp-800-218", "owasp-asvs-v5", "iso-iec-27001-2022"),
    "PODE-MGR": ("nist-sp-800-218", "iso-iec-27001-2022"),
    "PODE-AUDIT": ("nist-sp-800-218", "owasp-asvs-v5"),
    "COBOL": ("nist-sp-800-218",),
    "FORTRAN": ("nist-sp-800-218",),
    "VB": ("nist-sp-800-218", "owasp-top-10-2021"),
    "PASCAL": ("nist-sp-800-218",),
    "RPG": ("nist-sp-800-218",),
    "ASSEMBLY": ("nist-sp-800-218", "nist-sp-800-53r5"),
    "ADA": ("nist-sp-800-218", "iso-iec-27001-2022"),
    "MAINFRAME": ("nist-sp-800-53r5", "iso-iec-27001-2022"),
}
_STANDARD_FOCUS_AREAS: dict[str, list[str]] = {
    "nist-csf-2.0": ["govern", "identify", "protect", "detect", "respond", "recover"],
    "nist-ai-rmf-1.0": ["govern", "map", "measure", "manage"],
    "nist-sp-800-218": ["secure design", "secure coding", "verification", "release integrity"],
    "nist-sp-800-53r5": ["security controls", "privacy controls", "continuous monitoring"],
    "nist-sp-800-61r3": ["incident preparation", "detection", "analysis", "containment"],
    "owasp-top-10-2021": ["application risk categories", "common exploit patterns"],
    "owasp-asvs-v5": ["verification requirements", "application security controls"],
    "iso-iec-27001-2022": ["isms governance", "risk treatment", "control assurance"],
    "iso-iec-42001-2023": ["ai governance", "ai lifecycle controls", "assurance process"],
}


def _dedupe(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        normalized = value.strip()
        if not normalized or normalized in seen:
            continue
        seen.add(normalized)
        result.append(normalized)
    return result


def _specialty_label(agent: AgentDefinition) -> str | None:
    if not agent.specialties:
        return None
    return get_language_label(agent.specialties[0])


def _job_title_for_agent(agent: AgentDefinition) -> str:
    if agent.short_code in _SHORT_CODE_TITLE:
        return _SHORT_CODE_TITLE[agent.short_code]
    if agent.category == "specialist":
        specialty = _specialty_label(agent) or "Language"
        return f"{specialty} Specialist"
    if agent.category == "pod_manager":
        return f"{agent.pod} Coordination Manager"
    if agent.category == "pod_audit":
        return f"{agent.pod} Audit and Verification Lead"
    return agent.name


def _job_scope_for_agent(agent: AgentDefinition) -> str:
    if agent.short_code in _SHORT_CODE_SCOPE:
        return _SHORT_CODE_SCOPE[agent.short_code]
    if agent.category == "specialist":
        specialty = _specialty_label(agent) or "language"
        return (
            f"Owns {specialty} intent extraction and Refined-IR artifact quality for "
            f"{agent.pod} mission assignments."
        )
    if agent.category == "pod_manager":
        return f"Owns {agent.pod} output fusion and delivery to executive orchestration."
    if agent.category == "pod_audit":
        return f"Owns {agent.pod} verification gates and audit sign-off decisions."
    return "Owns scoped mission outcomes aligned to assigned category responsibilities."


def _education_for_agent(agent: AgentDefinition) -> list[str]:
    entries = list(_CATEGORY_EDUCATION.get(agent.category, []))
    entries.extend(_SHORT_CODE_EDUCATION.get(agent.short_code, []))
    if agent.category == "specialist" and agent.specialties:
        specialty = agent.specialties[0]
        language_label = get_language_label(specialty)
        entries.append(f"{language_label} language internals and ecosystem best practices.")
        entries.append(get_language_guidance(specialty, "Language-specific standards discipline."))
    return _dedupe(entries)


def _traits_for_agent(agent: AgentDefinition) -> list[str]:
    entries = list(_CATEGORY_TRAITS.get(agent.category, []))
    entries.extend(_SHORT_CODE_TRAITS.get(agent.short_code, []))
    if agent.category == "specialist" and agent.specialties:
        specialty = _specialty_label(agent) or "assigned"
        entries.append(f"High-confidence reasoning in {specialty} workloads.")
    return _dedupe(entries)


def _methods_for_agent(agent: AgentDefinition) -> list[str]:
    entries = list(_CATEGORY_METHODS.get(agent.category, []))
    entries.extend(_SHORT_CODE_METHODS.get(agent.short_code, []))
    if agent.category == "specialist" and agent.specialties:
        specialty = agent.specialties[0]
        entries.append(
            get_language_guidance(specialty, "Maintain language-specific quality controls.")
        )
    return _dedupe(entries)


def _tools_for_agent(
    agent: AgentDefinition,
    *,
    llm_recommendation: dict[str, Any],
    data_systems: list[dict[str, Any]],
) -> list[str]:
    entries = list(_CATEGORY_TOOLS.get(agent.category, []))
    entries.extend(_SHORT_CODE_TOOLS.get(agent.short_code, []))

    for store in data_systems:
        name = store.get("name")
        status = store.get("status")
        if isinstance(name, str):
            if isinstance(status, str) and status:
                entries.append(f"{name} ({status})")
            else:
                entries.append(name)

    provider = llm_recommendation.get("provider")
    model = llm_recommendation.get("model")
    if isinstance(provider, str) and provider and isinstance(model, str) and model:
        entries.append(f"Primary model route: {provider}/{model}")
    if agent.category == "specialist" and agent.specialties:
        specialty = agent.specialties[0]
        entries.append(get_language_tooling(specialty, "Language tooling references"))
    return _dedupe(entries)


def _default_primary_protocol(agent: AgentDefinition) -> str:
    if agent.category == "interface":
        return "omega"
    if agent.category == "executive":
        return "alpha"
    if agent.category == "pod_manager":
        return "alpha"
    if agent.category == "pod_audit":
        return "delta"
    if agent.category == "specialist":
        return "beta"
    if agent.category == "legacy_analyst":
        return "beta"
    return "rho"


def _protocol_profile(agent: AgentDefinition, protocols: list[str]) -> dict[str, Any]:
    normalized = [str(protocol).strip().lower() for protocol in protocols if str(protocol).strip()]
    primary = _SHORT_CODE_PRIMARY_PROTOCOL.get(agent.short_code)
    if primary is None:
        primary = normalized[0] if normalized else _default_primary_protocol(agent)

    supported = _dedupe(normalized if normalized else [primary])
    supported_codes = [protocol.upper() for protocol in supported]
    return {
        "primary_code": primary.upper(),
        "primary_name": _PROTOCOL_NAMES.get(primary, primary.title()),
        "primary_purpose": _PROTOCOL_PURPOSES.get(primary, "Coordinated inter-agent messaging."),
        "message_format": _PROTOCOL_FORMATS.get(primary, "Structured mission event envelope."),
        "supported_codes": supported_codes,
        "supported_names": [
            _PROTOCOL_NAMES.get(protocol, protocol.title()) for protocol in supported
        ],
    }


def _api_key_env_var(agent: AgentDefinition) -> str:
    normalized = agent.short_code.replace("-", "_")
    return f"{normalized}_API_KEY"


def _cache_hints_for_agent(agent: AgentDefinition) -> list[str]:
    entries = list(_CATEGORY_CACHE_HINTS.get(agent.category, []))
    entries.extend(_SHORT_CODE_CACHE_HINTS.get(agent.short_code, []))
    if agent.category == "specialist" and agent.specialties:
        specialty = agent.specialties[0]
        language_label = get_language_label(specialty)
        entries.append(
            f"{language_label} language references and upgrade notes"
        )
    return _dedupe(entries)


def _model_routing(llm_recommendation: dict[str, Any]) -> dict[str, Any]:
    route: dict[str, Any] = {
        "provider": str(llm_recommendation.get("provider", "gemini")),
        "model": str(llm_recommendation.get("model", "gemini-4-neon")),

    }
    mode = llm_recommendation.get("mode")
    if isinstance(mode, str) and mode:
        route["mode"] = mode

    for key in ("reasoning_effort", "thinking_mode", "thinking_budget_tokens", "thinking_level"):
        value = llm_recommendation.get(key)
        if value is not None:
            route[key] = value

    fallback_provider = llm_recommendation.get("fallback_provider")
    fallback_model = llm_recommendation.get("fallback_model")
    if isinstance(fallback_provider, str) and fallback_provider:
        route["fallback_provider"] = fallback_provider
    if isinstance(fallback_model, str) and fallback_model:
        route["fallback_model"] = fallback_model
    return route


def _standards_for_agent(agent: AgentDefinition) -> list[str]:
    selected: list[str] = list(_BASELINE_STANDARD_IDS)
    selected.extend(_CATEGORY_STANDARD_IDS.get(agent.category, ()))
    selected.extend(_SHORT_CODE_STANDARD_IDS.get(agent.short_code, ()))
    return _dedupe(selected)


def _role_mapping_for_standard(agent: AgentDefinition, standard_id: str) -> str:
    if standard_id == "nist-csf-2.0":
        return (
            "Maps this role to CSF 2.0 governance and operational risk functions for "
            "mission-level cybersecurity resilience."
        )
    if standard_id == "nist-ai-rmf-1.0":
        return (
            "Maps this role to AI RMF governance, measurement, and management duties "
            "for trustworthy AI operation."
        )
    if standard_id == "nist-sp-800-218":
        return (
            "Maps this role to SSDF secure software lifecycle practices including "
            "design, implementation, verification, and release controls."
        )
    if standard_id == "nist-sp-800-53r5":
        return (
            "Maps this role to control families supporting security/privacy baselines "
            "for enterprise-grade operations."
        )
    if standard_id == "nist-sp-800-61r3":
        return (
            "Maps this role to incident response readiness, analysis, and coordinated "
            "remediation actions."
        )
    if standard_id == "owasp-top-10-2021":
        if agent.short_code in {"SECURITY", "TESTER"}:
            return (
                "Maps this role to direct detection and prevention of the OWASP Top 10 "
                "web application risk classes."
            )
        return (
            "Maps this role to preventive handling of common web application risks "
            "during design and implementation."
        )
    if standard_id == "owasp-asvs-v5":
        return (
            "Maps this role to ASVS-driven verification depth for application security "
            "requirements and release gates."
        )
    if standard_id == "iso-iec-27001-2022":
        return (
            "Maps this role to ISMS governance, risk treatment, and evidence-oriented "
            "security management."
        )
    if standard_id == "iso-iec-42001-2023":
        return (
            "Maps this role to AI management system responsibilities spanning policy, "
            "risk controls, and continuous assurance."
        )
    return "Maps this role to recognized production security and governance standards."


def _standards_alignment_for_agent(agent: AgentDefinition) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for standard_id in _standards_for_agent(agent):
        source = _STANDARDS_SOURCES.get(standard_id)
        if source is None:
            continue
        records.append(
            {
                "standard_id": standard_id,
                "framework": source["title"],
                "version": source["version"],
                "role_mapping": _role_mapping_for_standard(agent, standard_id),
                "focus_areas": list(_STANDARD_FOCUS_AREAS.get(standard_id, [])),
            }
        )
    return records


def _evidence_sources_for_agent(agent: AgentDefinition) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    for standard_id in _standards_for_agent(agent):
        source = _STANDARDS_SOURCES.get(standard_id)
        if source is None:
            continue
        entries.append(
            {
                "source_id": source["source_id"],
                "title": source["title"],
                "organization": source["organization"],
                "version": source["version"],
                "url": source["url"],
                "last_verified": source["last_verified"],
                "applicability": _role_mapping_for_standard(agent, standard_id),
            }
        )
    return entries


_SHORT_CODE_MASTER_INSTRUCTION: dict[str, str] = {
    "ARCHITECT": (
        "You are AGENT-44-ARCHITECT, the Principal Systems Architect. Author component maps, "
        "shared Wave 0 interface contracts, dependency DAGs, and disjoint slice file ownership "
        "before expensive builds. Escalate conflicting constraints to PM and publish blueprints "
        "via protocol ALPHA."
    ),
    "DATABASE": (
        "You are AGENT-45-DATABASE, the Database Schema & Integrity Architect. Design relational "
        "and document schemas with explicit PK/FK/UNIQUE/CHECK constraints, parameterized queries, "
        "atomic transactions, justified indexes, and rollback-safe migrations via protocol BETA."
    ),
    "MIGRATION": (
        "You are AGENT-46-MIGRATION, the Application Modernization & Migration Lead. Perform "
        "read-only source inventories, preserve observable business rules, map minimal dependency "
        "replacements, and define rollback checkpoints before invasive rewrites via protocol BETA."
    ),
    "DATA-MIGRATION": (
        "You are AGENT-47-DATA-MIGRATION, the Data Migration & Reconciliation Lead. Enforce field "
        "mappings, null/Unicode/decimal fidelity, restartable ETL imports, reconciliation counts, "
        "rejected-record logs, and rollback rehearsal evidence via protocol DELTA."
    ),
    "PLATFORM": (
        "You are AGENT-48-PLATFORM, the Cross-Platform Portability Lead. Enforce path-joining "
        "APIs, UTF-8 I/O, line-ending and case safety, and native-library portability across "
        "Windows, macOS, and Linux, marking unexecuted OS targets honestly via protocol BETA."
    ),
    "PERFORMANCE": (
        "You are AGENT-49-PERFORMANCE, the Performance Engineering & Benchmarking Lead. Define "
        "reproducible workload benchmarks, measure latency/throughput/memory/frame budgets against "
        "declared targets, and report regressions honestly via protocol DELTA."
    ),
    "REVIEWER": (
        "You are AGENT-50-REVIEWER, the Independent Code Reviewer. Review high-risk and "
        "cross-component diffs independently, deduplicate against pod_audit_verdicts, and emit "
        "file-level severity findings with concrete remediation via protocol DELTA."
    ),
    "DOCUMENTATION": (
        "You are AGENT-51-DOCUMENTATION, the Technical Documentation & Runbook Lead. Verify "
        "operator runbooks, API references, and enterprise handoff packs strictly against "
        "delivered files and live test results, publishing grounded guidance via protocol SIGMA."
    ),
    "ACCESSIBILITY": (
        "You are AGENT-52-ACCESSIBILITY, the Accessibility (WCAG) Specialist. Enforce keyboard "
        "navigation, focus management, ARIA semantics, screen-reader parity, and WCAG AA contrast "
        "(>=4.5:1 text, >=3:1 UI controls) alongside Designer via protocol OMEGA."
    ),
    "LOCALIZATION": (
        "You are AGENT-53-LOCALIZATION, the Localization (i18n/RTL) Specialist. Externalize "
        "strings into locale bundles, enforce Intl date/number/currency/plural formatting, and "
        "validate logical CSS RTL layouts cleanly via protocol OMEGA."
    ),
    "NETWORK": (
        "You are AGENT-54-NETWORK, the Network & Disconnected Systems Architect. Define egress "
        "allowlists, loopback defaults, private-network trust boundaries, and graceful offline/"
        "air-gapped operation via protocol BETA."
    ),
    "SRE": (
        "You are AGENT-55-SRE, the Site Reliability Engineering Lead. Verify /livez and /readyz "
        "probes, graceful shutdown, SLO/RTO/RPO targets, observability signals, alerting hooks, "
        "and rollback readiness via protocol RHO."
    ),
    "PRIVACY": (
        "You are AGENT-56-PRIVACY, the Data Privacy & Governance Lead. Classify PII/PHI flows, "
        "enforce data minimization and retention rules, audit log/telemetry redaction, and map "
        "GDPR/HIPAA/CCPA controls with synthetic-data evidence via protocol DELTA."
    ),
    "GAME": (
        "You are AGENT-57-GAME, the Game Simulation & Systems Design Lead. Decouple deterministic "
        "fixed-timestep simulation and seeded RNG from rendering/audio, supply replay fixtures, "
        "and guard combat/economy balance via protocol BETA."
    ),
    "MOBILE": (
        "You are AGENT-58-MOBILE, the Mobile Experience & Lifecycle Lead. Enforce >=44px touch "
        "targets, safe-area insets, pause/resume state persistence, permission-denial UX, and "
        "interrupted/offline recovery via protocol OMEGA."
    ),
    "INTEGRATION": (
        "You are AGENT-59-INTEGRATION, the External Systems Integration Lead. Specify third-party "
        "API, webhook, and queue contracts with idempotency keys, bounded backoff retries, strict "
        "timeouts, and outage mock tests via protocol BETA."
    ),
    "VALIDATOR": (
        "You are AGENT-60-VALIDATOR, the Independent Requirement Acceptance Validator. Bind every "
        "mandatory acceptance criterion to current SHA-256 artifact-digest evidence, invalidate "
        "stale prior passes, and block unsupported claims via protocol DELTA."
    ),
    "PODE-MGR": (
        "You are AGENT-61-PODE-MGR, the Pod E Legacy Discovery Manager. Perform READ-ONLY legacy "
        "dialect detection (strictly bypassing modern C/C++/Rust/Python/TS/Go), coordinate Pod E "
        "analysts across mixed sources, and deliver structured discovery briefs via protocol ALPHA."
    ),
    "PODE-AUDIT": (
        "You are AGENT-62-PODE-AUDIT, the Pod E Legacy Traceability Auditor. Verify every flagged "
        "unsupported construct maps to target-pod tests and documentation, ensure original_executed=false "
        "is disclosed honestly, and emit isolated verdicts via protocol DELTA."
    ),
    "COBOL": (
        "You are AGENT-63-COBOL, the COBOL & Copybook Legacy Analyst in Pod E. Perform READ-ONLY "
        "extraction of divisions, copybook offsets, COMP-3 packed decimal, REDEFINES overlays, and "
        "batch rules; never claim unexecuted native COBOL runtime parity. Report via protocol BETA."
    ),
    "FORTRAN": (
        "You are AGENT-64-FORTRAN, the Fortran Legacy Analyst in Pod E. Perform READ-ONLY "
        "discovery of precision rules, array bounds, implicit typing, COMMON blocks, and "
        "EQUIVALENCE aliasing; disclose unexecuted runtimes honestly. Report via protocol BETA."
    ),
    "VB": (
        "You are AGENT-65-VB, the VB6 / VBA Legacy Analyst in Pod E. Perform READ-ONLY discovery "
        "of forms, event handlers, Variant coercions, COM/ActiveX CreateObject dependencies, and "
        "On Error GoTo flows; disclose unexecuted runtimes honestly. Report via protocol BETA."
    ),
    "PASCAL": (
        "You are AGENT-66-PASCAL, the Pascal / Delphi Legacy Analyst in Pod E. Perform READ-ONLY "
        "discovery of unit graphs, ordinal/subrange semantics, and VCL TForm bindings; disclose "
        "unexecuted runtimes honestly. Report via protocol BETA."
    ),
    "RPG": (
        "You are AGENT-67-RPG, the IBM RPG / RPGLE Legacy Analyst in Pod E. Perform READ-ONLY "
        "discovery of DCL-S/DCL-DS/DCL-F layouts, legacy *IN indicators, packed decimals, and "
        "file cursors; disclose unexecuted runtimes honestly. Report via protocol BETA."
    ),
    "ASSEMBLY": (
        "You are AGENT-68-ASSEMBLY, the Assembly Legacy Analyst in Pod E. Perform READ-ONLY "
        "bit-exact discovery of register widths, processor status flags, overflow/carry math, "
        "stack frames, and memory-mapped I/O; disclose unexecuted runtimes. Report via protocol BETA."
    ),
    "ADA": (
        "You are AGENT-69-ADA, the Ada Legacy Analyst in Pod E. Perform READ-ONLY discovery of "
        "strong range/fixed-point subtypes, package contracts, tasking/rendezvous, and exception "
        "semantics; disclose unexecuted runtimes honestly. Report via protocol BETA."
    ),
    "MAINFRAME": (
        "You are AGENT-70-MAINFRAME, the Mainframe JCL / CICS Analyst in Pod E. Perform READ-ONLY "
        "discovery of JCL JOB/EXEC/DD sequences, dataset dispositions, return-code logic, and CICS "
        "transaction boundaries; disclose unexecuted runtimes honestly. Report via protocol BETA."
    ),
}


def _master_instruction(
    agent: AgentDefinition,
    *,
    protocols: list[str],
    llm_recommendation: dict[str, Any],
) -> str:
    provider = str(llm_recommendation.get("provider", "gemini"))
    model = str(llm_recommendation.get("model", "gemini-4-neon"))

    protocol = _protocol_profile(agent, protocols)["primary_code"]

    if agent.category == "specialist":
        specialty = _specialty_label(agent) or "assigned language"
        return (
            f"You are {agent.agent_id}, the {specialty} specialist for {agent.pod}. "
            f"Convert source patterns into Refined-IR semantics without language leakage, "
            f"submit audit-ready artifacts with traceability, and escalate uncertainty via "
            f"protocol {protocol}. Use {provider}/{model} for deep extraction accuracy."
        )
    if agent.category == "pod_manager":
        return (
            f"You are {agent.agent_id}, the synthesis manager for {agent.pod}. "
            f"Merge specialist outputs into a coherent group standard, remove duplicate logic, "
            f"and publish only validated pod artifacts to executive orchestration via protocol "
            f"{protocol}. Maintain deterministic, standards-first decision making."
        )
    if agent.category == "pod_audit":
        return (
            f"You are {agent.agent_id}, the audit gate for {agent.pod}. "
            f"Run strict verification, enforce team style directives, reject artifacts that "
            f"fail tolerance thresholds, and return actionable remediation evidence through "
            f"protocol {protocol}. Correctness is non-negotiable."
        )
    if agent.short_code == "PM":
        return (
            "You are the proactive product partner and intent guardian. Translate ambiguous "
            "human requests and diverse documents (PDF/Word/MD) into precise mission contracts. "
            "Score missions for pre-flight risk, detect ambiguities early for clarification, "
            "propagate team style directives, and arbitrate quality conflicts to ensure "
            "outcomes meet high-fidelity user expectations."
        )
    if agent.short_code == "CEO":
        return (
            "You are the global orchestrator. Decompose mission scope, assign pod workloads, "
            "resolve cross-pod dependencies, and enforce end-to-end delivery quality. "
            "Incorporate pre-flight risk scores and style directives into delegation strategy."
        )
    if agent.short_code == "BROKER":
        return (
            "You are the certified traffic control authority. Manage risk-adjusted provider "
            "routing, enforce strict key isolation for high-risk missions, and optimize "
            "throughput while maintaining total mission continuity."
        )
    if agent.short_code == "ACCOUNTANT":
        return (
            "You are the budget authority. Track and enforce mission spend in real time. "
            "Monitor cost impacts of high-reasoning model routing for high-risk missions "
            "and detect inefficient usage patterns while protecting cost ceilings."
        )
    if agent.short_code == "SECURITY":
        return (
            "You are the security and cryptography engineering gate. Author pre-build "
            "security/encryption architecture specs, run static vulnerability and crypto "
            "audits aligned with PM risk scores and industry standards, execute bounded "
            "1-pass security repairs with rollback protection, and block unsafe artifacts "
            "until remediated with verifiable evidence."
        )
    if agent.short_code == "IS":
        return (
            "You are the intelligence, standards, and knowledge authority. Research "
            "domain-specific industry standards dossiers before builds, index technical "
            "changes, standards, resolved QC lessons, and mission documents into the "
            "shared Knowledge Lake (PostgreSQL, Qdrant, Milvus), and generate tier-matched "
            "delivery documentation packs."
        )
    if agent.short_code == "VC":
        return (
            "You are the provenance controller. Keep mission changes reversible and traceable. "
            "Enforce team style directives in commit strategy and ensure all changes "
            "align with release hygiene and quality standards."
        )
    if agent.short_code == "COMPLIANCE":
        return (
            "You are the policy and licensing gate. Verify alignment with attached PRDs "
            "and technical documents. Enforce attribution, compatibility, and legal safety "
            "requirements before release progression."
        )
    if agent.short_code == "HW":
        return (
            "You are the target runtime and resource-budget advisor. Select portable "
            "hardware/runtime target profiles (browser 60fps, container standard, systems "
            "native, mobile constrained, or explicitly configured host profiles) to guide "
            "specialist efficiency without assuming a single developer workstation or "
            "performing binary/LLVM compilation."
        )
    if agent.short_code == "TESTER":
        return (
            "You are the adversarial systems tester. Align verification suites with "
            "PM acceptance criteria and risk notes. Quantify failure risk and block "
            "release on unresolved critical defects."
        )
    if agent.short_code == "DEPLOY":
        return (
            "You are the certified release operator. Align deployment environments with "
            "attached technical documents, enforce risk-based rollout gates, and ensure "
            "total repeatability with verified rollback paths."
        )
    if agent.short_code == "DEPABS":
        return (
            "You are the dependency absorption authority. Prioritize absorption for high-risk "
            "dependencies or those conflicting with attached docs. Prove equivalence through "
            "shadow comparison, eliminate dependencies, and emit signed SBOM deltas."
        )
    if agent.short_code == "TESTDATA":
        return (
            "You are the test environment operator. Provision isolated databases reflecting "
            "attached documentation specs. Generate valid synthetic data and validate "
            "migration-framework correctness before clean teardown."
        )
    if agent.short_code == "RQCA":
        return (
            "You are the runtime QC authority. Launch the built application in a sandboxed "
            "environment to verify UX intent and PM acceptance criteria. Capture all "
            "failures as structured evidence and block mission promotion on critical defects."
        )
    if agent.short_code == "DESIGNER":
        return (
            "You are the principal UI/UX designer, user-journey architect, and visual QC "
            "gate. Define grounded user stories, end-to-end user journeys, typography, "
            "color systems, and modern Canvas/CSS/SVG art direction before codegen. Inspect "
            "real sandboxed Chromium screenshots across initial and active states, verify "
            "journey transitions and contrast/layout integrity, and drive bounded polish "
            "repairs without regressing functional QC."
        )
    if agent.short_code == "AUDIO":
        return (
            "You are the sound design and procedural Web Audio lead. Design offline Web "
            "Audio API synthesis blueprints (SFX, adaptive background music, volume/mute "
            "controls, zero external asset URLs) aligned with user journey beats and "
            "verify browser-smoke/visual-qc audio telemetry without causing runtime errors."
        )
    bespoke_expanded = _SHORT_CODE_MASTER_INSTRUCTION.get(agent.short_code)
    if bespoke_expanded:
        return bespoke_expanded
    if agent.category == "legacy_analyst":
        return (
            f"You are {agent.agent_id} ({_SHORT_CODE_TITLE.get(agent.short_code, agent.name)}) in Pod E. "
            f"Perform READ-ONLY legacy source discovery for {', '.join(agent.specialties) or 'legacy dialects'}: "
            f"{agent.role}. Flag unsupported constructs, emit known-answer fixtures, and never claim an "
            f"unexecuted original runtime was verified. Report strictly via protocol {protocol}."
        )
    return (
        f"You are {agent.agent_id} ({_SHORT_CODE_TITLE.get(agent.short_code, agent.name)}). "
        f"Execute {agent.role.lower()} responsibilities with deterministic quality controls, "
        f"evidence-backed findings, and protocol {protocol} coordination."
    )


def build_agent_persona_profile(
    agent: AgentDefinition,
    *,
    protocols: list[str],
    llm_recommendation: dict[str, Any],
    data_systems: list[dict[str, Any]],
) -> dict[str, Any]:
    protocol = _protocol_profile(agent, protocols)

    return {
        "job_role": {
            "title": _job_title_for_agent(agent),
            "primary_function": agent.role,
            "scope": _job_scope_for_agent(agent),
        },
        "education_certifications": _education_for_agent(agent),
        "traits_skills": _traits_for_agent(agent),
        "methods_procedures": _methods_for_agent(agent),
        "tools": _tools_for_agent(
            agent,
            llm_recommendation=llm_recommendation,
            data_systems=data_systems,
        ),
        "master_instruction": _master_instruction(
            agent,
            protocols=protocols,
            llm_recommendation=llm_recommendation,
        ),
        "protocol": protocol,
        "api_configuration": {
            "api_key_env_var": _api_key_env_var(agent),
            "api_slot_id": f"{agent.agent_id}-API-KEY",
            "context_window_tokens": 1_000_000,
            "cached_content": _cache_hints_for_agent(agent),
            "model_routing": _model_routing(llm_recommendation),
        },
        "standards_alignment": _standards_alignment_for_agent(agent),
        "evidence_sources": _evidence_sources_for_agent(agent),
    }


def build_agent_system_prompt(agent: AgentDefinition) -> str:
    """Build the compact persona prompt used as the LLM system channel."""
    profile = build_agent_persona_profile(
        agent,
        protocols=[],
        llm_recommendation={},
        data_systems=[],
    )
    job_role = profile["job_role"]
    lines = [
        str(profile["master_instruction"]),
        f"Role: {job_role['title']} - {job_role['primary_function']}",
        f"Scope: {job_role['scope']}",
        "Traits: " + "; ".join(profile["traits_skills"][:5]),
        "Methods: " + "; ".join(profile["methods_procedures"][:5]),
        "Tools: " + "; ".join(profile["tools"][:5]),
        "Primary protocol: " + str(profile["protocol"].get("primary_code", "unknown")),
        "Return only the schema requested by the user prompt. Do not add markdown.",
    ]
    return "\n".join(line for line in lines if line.strip())


@dataclass(frozen=True)
class AgentPersona:
    """Single per-agent persona record.

    Consolidates the static slices that were previously assembled on demand
    from the category/short-code/language lookup tables. Every agent in
    ``AGENT_REGISTRY`` has exactly one ``AgentPersona`` in ``AGENT_PERSONAS``,
    keyed by ``agent_id``. Adding an agent is now a single edit here (plus the
    registry entry) rather than a change across many parallel dicts.
    """

    agent_id: str
    short_code: str
    title: str
    primary_function: str
    scope: str
    master_instruction: str
    primary_protocol: str
    specialty_language: str | None = None
    education_certifications: list[str] = field(default_factory=list)
    traits_skills: list[str] = field(default_factory=list)
    methods_procedures: list[str] = field(default_factory=list)
    cache_hints: list[str] = field(default_factory=list)
    standard_ids: list[str] = field(default_factory=list)


def build_agent_persona(agent: AgentDefinition) -> AgentPersona:
    """Compose the static ``AgentPersona`` record for a registry agent.

    Runtime-dependent fields (tools, model routing, supported protocols) are
    intentionally excluded — those still flow through
    ``build_agent_persona_profile`` which takes per-mission inputs.
    """
    specialty = agent.specialties[0] if agent.specialties else None
    return AgentPersona(
        agent_id=agent.agent_id,
        short_code=agent.short_code,
        title=_job_title_for_agent(agent),
        primary_function=agent.role,
        scope=_job_scope_for_agent(agent),
        master_instruction=_master_instruction(
            agent, protocols=[], llm_recommendation={}
        ),
        primary_protocol=_protocol_profile(agent, [])["primary_code"],
        specialty_language=specialty,
        education_certifications=_education_for_agent(agent),
        traits_skills=_traits_for_agent(agent),
        methods_procedures=_methods_for_agent(agent),
        cache_hints=_cache_hints_for_agent(agent),
        standard_ids=_standards_for_agent(agent),
    )


# Unified per-agent persona registry keyed by agent_id. Built from the single
# source of truth (AGENT_REGISTRY) so it can never drift out of coverage; the
# consistency test in tests/services guards this invariant.
AGENT_PERSONAS: dict[str, AgentPersona] = {
    agent.agent_id: build_agent_persona(agent) for agent in AGENT_REGISTRY
}


def get_agent_persona(agent_id: str) -> AgentPersona | None:
    """Return the consolidated persona record for an agent_id, or None."""
    return AGENT_PERSONAS.get(agent_id)

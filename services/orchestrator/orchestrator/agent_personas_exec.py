"""Executive, interface, protocol, standards catalogs, and pure helpers for ``agent_personas``."""

from __future__ import annotations

from typing import Any

from .agent_registry import AgentDefinition

_PROTOCOL_NAMES: dict[str, str] = {
    'alpha': 'Directive',
    'beta': 'Production',
    'delta': 'Audit',
    'sigma': 'Knowledge',
    'omega': 'User',
    'rho': 'Traffic',
}

_PROTOCOL_PURPOSES: dict[str, str] = {
    'alpha': 'Strategic command and task assignment messages.',
    'beta': 'Work product and LogicNode submission flow.',
    'delta': 'Verification, security, and compliance findings.',
    'sigma': 'Standards and knowledge dissemination.',
    'omega': 'User-intent translation and mission status handoff.',
    'rho': 'Runtime events, rate limits, and routing directives.',
}

_PROTOCOL_FORMATS: dict[str, str] = {
    'alpha': 'Refined-IR contract directives and assignment envelopes.',
    'beta': 'LogicNode payloads, group standards, and progress events.',
    'delta': 'Pass/fail evidence reports with remediation detail.',
    'sigma': 'Standards manifest updates and knowledge query responses.',
    'omega': 'Natural-language mission intake and progress updates.',
    'rho': 'Operational telemetry and traffic-control broadcasts.',
}

EXEC_TITLE: dict[str, str] = {
    'PM': 'Program Manager and UX Lead',
    'CEO': 'Executive Orchestrator',
}

EXEC_SCOPE: dict[str, str] = {
    'PM': 'Owns mission intake translation and final user-facing validation.',
    'CEO': 'Owns global orchestration state and cross-pod execution planning.',
}

EXEC_EDUCATION: dict[str, list[str]] = {
}

EXEC_TRAITS: dict[str, list[str]] = {
}

EXEC_METHODS: dict[str, list[str]] = {
}

EXEC_TOOLS: dict[str, list[str]] = {
}

EXEC_CACHE_HINTS: dict[str, list[str]] = {
}

EXEC_PRIMARY_PROTOCOL: dict[str, str] = {
    'PM': 'omega',
    'CEO': 'alpha',
}

EXEC_MASTER_INSTRUCTION: dict[str, str] = {
    'PM': 'You are the proactive product partner and intent guardian. Translate ambiguous human requests and diverse documents (PDF/Word/MD) into precise mission contracts. Score missions for pre-flight risk, detect ambiguities early for clarification, propagate team style directives, and arbitrate quality conflicts to ensure outcomes meet high-fidelity user expectations.',
    'CEO': 'You are the global orchestrator. Decompose mission scope, assign pod workloads, resolve cross-pod dependencies, and enforce end-to-end delivery quality. Incorporate pre-flight risk scores and style directives into delegation strategy.',
}

_STANDARDS_SOURCES: dict[str, dict[str, str]] = {
    'nist-csf-2.0': {
        'source_id': 'nist-csf-2.0',
        'title': 'NIST Cybersecurity Framework (CSF) 2.0',
        'organization': 'NIST',
        'version': '2.0',
        'url': 'https://www.nist.gov/cyberframework',
        'last_verified': '2026-03-02',
    },
    'nist-ai-rmf-1.0': {
        'source_id': 'nist-ai-rmf-1.0',
        'title': 'NIST AI Risk Management Framework (AI RMF 1.0)',
        'organization': 'NIST',
        'version': '1.0',
        'url': 'https://www.nist.gov/itl/ai-risk-management-framework',
        'last_verified': '2026-03-02',
    },
    'nist-sp-800-218': {
        'source_id': 'nist-sp-800-218',
        'title': 'NIST SP 800-218: Secure Software Development Framework (SSDF)',
        'organization': 'NIST',
        'version': '1.1',
        'url': 'https://csrc.nist.gov/pubs/sp/800/218/final',
        'last_verified': '2026-03-02',
    },
    'nist-sp-800-53r5': {
        'source_id': 'nist-sp-800-53r5',
        'title': 'NIST SP 800-53 Rev. 5/5.2: Security and Privacy Controls',
        'organization': 'NIST',
        'version': 'Rev.5 (Rev.5.2 update)',
        'url': 'https://www.nist.gov/news-events/news/2025/09/nist-updates-privacy-and-security-guidelines-safeguard-federal-systems',
        'last_verified': '2026-03-02',
    },
    'nist-sp-800-61r3': {
        'source_id': 'nist-sp-800-61r3',
        'title': 'NIST SP 800-61 Rev. 3: Incident Response Recommendations',
        'organization': 'NIST',
        'version': 'Rev.3',
        'url': 'https://csrc.nist.gov/pubs/sp/800/61/r3/final',
        'last_verified': '2026-03-02',
    },
    'owasp-top-10-2021': {
        'source_id': 'owasp-top-10-2021',
        'title': 'OWASP Top 10 Web Application Security Risks',
        'organization': 'OWASP',
        'version': '2021',
        'url': 'https://owasp.org/www-project-top-ten/',
        'last_verified': '2026-03-02',
    },
    'owasp-asvs-v5': {
        'source_id': 'owasp-asvs-v5',
        'title': 'OWASP Application Security Verification Standard',
        'organization': 'OWASP',
        'version': '5.0',
        'url': 'https://owasp.org/www-project-application-security-verification-standard/',
        'last_verified': '2026-03-02',
    },
    'iso-iec-27001-2022': {
        'source_id': 'iso-iec-27001-2022',
        'title': 'ISO/IEC 27001 Information Security Management',
        'organization': 'ISO/IEC',
        'version': '2022',
        'url': 'https://www.iso.org/standard/27001',
        'last_verified': '2026-03-02',
    },
    'iso-iec-42001-2023': {
        'source_id': 'iso-iec-42001-2023',
        'title': 'ISO/IEC 42001 AI Management Systems',
        'organization': 'ISO/IEC',
        'version': '2023',
        'url': 'https://www.iso.org/standard/81230.html',
        'last_verified': '2026-03-02',
    },
}

_BASELINE_STANDARD_IDS: tuple[str, ...] = ('nist-csf-2.0', 'nist-ai-rmf-1.0', 'iso-iec-42001-2023')

_CATEGORY_STANDARD_IDS: dict[str, tuple[str, ...]] = {
    'support': ('nist-sp-800-53r5',),
    'legacy_analyst': ('nist-sp-800-218', 'nist-sp-800-53r5'),
    'pod_manager': ('nist-sp-800-218',),
    'pod_audit': ('nist-sp-800-218', 'owasp-asvs-v5'),
    'specialist': ('nist-sp-800-218', 'owasp-asvs-v5'),
}

EXEC_STANDARD_IDS: dict[str, tuple[str, ...]] = {
    'CEO': ('nist-sp-800-218',),
    'PM': ('nist-sp-800-218',),
}

_STANDARD_FOCUS_AREAS: dict[str, list[str]] = {
    'nist-csf-2.0': [
        'govern',
        'identify',
        'protect',
        'detect',
        'respond',
        'recover',
    ],
    'nist-ai-rmf-1.0': [
        'govern',
        'map',
        'measure',
        'manage',
    ],
    'nist-sp-800-218': [
        'secure design',
        'secure coding',
        'verification',
        'release integrity',
    ],
    'nist-sp-800-53r5': [
        'security controls',
        'privacy controls',
        'continuous monitoring',
    ],
    'nist-sp-800-61r3': [
        'incident preparation',
        'detection',
        'analysis',
        'containment',
    ],
    'owasp-top-10-2021': [
        'application risk categories',
        'common exploit patterns',
    ],
    'owasp-asvs-v5': [
        'verification requirements',
        'application security controls',
    ],
    'iso-iec-27001-2022': [
        'isms governance',
        'risk treatment',
        'control assurance',
    ],
    'iso-iec-42001-2023': [
        'ai governance',
        'ai lifecycle controls',
        'assurance process',
    ],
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


def _api_key_env_var(agent: AgentDefinition) -> str:
    normalized = agent.short_code.replace("-", "_")
    return f"{normalized}_API_KEY"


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


_STANDARD_ROLE_MAPPINGS: dict[str, str] = {
    "nist-csf-2.0": (
        "Maps this role to CSF 2.0 governance and operational risk functions for "
        "mission-level cybersecurity resilience."
    ),
    "nist-ai-rmf-1.0": (
        "Maps this role to AI RMF governance, measurement, and management duties "
        "for trustworthy AI operation."
    ),
    "nist-sp-800-218": (
        "Maps this role to SSDF secure software lifecycle practices including "
        "design, implementation, verification, and release controls."
    ),
    "nist-sp-800-53r5": (
        "Maps this role to control families supporting security/privacy baselines "
        "for enterprise-grade operations."
    ),
    "nist-sp-800-61r3": (
        "Maps this role to incident response readiness, analysis, and coordinated "
        "remediation actions."
    ),
    "owasp-asvs-v5": (
        "Maps this role to ASVS-driven verification depth for application security "
        "requirements and release gates."
    ),
    "iso-iec-27001-2022": (
        "Maps this role to ISMS governance, risk treatment, and evidence-oriented "
        "security management."
    ),
    "iso-iec-42001-2023": (
        "Maps this role to AI management system responsibilities spanning policy, "
        "risk controls, and continuous assurance."
    ),
}


def _role_mapping_for_standard(agent: AgentDefinition, standard_id: str) -> str:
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
    return _STANDARD_ROLE_MAPPINGS.get(
        standard_id,
        "Maps this role to recognized production security and governance standards.",
    )

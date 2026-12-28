"""Consolidated persona registry and builder facade for all 70 theFactory agents.

Splits static persona definitions by pod into:
- ``agent_personas_exec.py``: executive/interface personas, protocol maps, standards catalogs, and pure helpers.
- ``agent_personas_pods.py``: ``LanguagePersona``, ``LANGUAGE_PERSONAS``, category maps, and Pod A-E personas.
- ``agent_personas_support.py``: Support Ring personas (original 14 + expanded 17 roles).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .agent_personas_exec import (
    _BASELINE_STANDARD_IDS,
    _CATEGORY_STANDARD_IDS,
    _PROTOCOL_FORMATS,
    _PROTOCOL_NAMES,
    _PROTOCOL_PURPOSES,
    _STANDARD_FOCUS_AREAS,
    _STANDARDS_SOURCES,
    EXEC_CACHE_HINTS,
    EXEC_EDUCATION,
    EXEC_MASTER_INSTRUCTION,
    EXEC_METHODS,
    EXEC_PRIMARY_PROTOCOL,
    EXEC_SCOPE,
    EXEC_STANDARD_IDS,
    EXEC_TITLE,
    EXEC_TOOLS,
    EXEC_TRAITS,
    _api_key_env_var,
    _dedupe,
    _default_primary_protocol,
    _model_routing,
    _role_mapping_for_standard,
)
from .agent_personas_pods import (
    _CATEGORY_CACHE_HINTS,
    _CATEGORY_EDUCATION,
    _CATEGORY_METHODS,
    _CATEGORY_TOOLS,
    _CATEGORY_TRAITS,
    LANGUAGE_PERSONAS,
    POD_CACHE_HINTS,
    POD_EDUCATION,
    POD_MASTER_INSTRUCTION,
    POD_METHODS,
    POD_PRIMARY_PROTOCOL,
    POD_SCOPE,
    POD_STANDARD_IDS,
    POD_TITLE,
    POD_TOOLS,
    POD_TRAITS,
    LanguagePersona,
)
from .agent_personas_support import (
    SUPPORT_CACHE_HINTS,
    SUPPORT_CORE_MASTER_INSTRUCTION,
    SUPPORT_EDUCATION,
    SUPPORT_MASTER_INSTRUCTION,
    SUPPORT_METHODS,
    SUPPORT_PRIMARY_PROTOCOL,
    SUPPORT_SCOPE,
    SUPPORT_STANDARD_IDS,
    SUPPORT_TITLE,
    SUPPORT_TOOLS,
    SUPPORT_TRAITS,
)
from .agent_registry import AGENT_REGISTRY, AgentDefinition

_SHORT_CODE_TITLE: dict[str, str] = {**EXEC_TITLE, **SUPPORT_TITLE, **POD_TITLE}
_SHORT_CODE_SCOPE: dict[str, str] = {**EXEC_SCOPE, **SUPPORT_SCOPE, **POD_SCOPE}
_SHORT_CODE_EDUCATION: dict[str, list[str]] = {
    **EXEC_EDUCATION,
    **SUPPORT_EDUCATION,
    **POD_EDUCATION,
}
_SHORT_CODE_TRAITS: dict[str, list[str]] = {**EXEC_TRAITS, **SUPPORT_TRAITS, **POD_TRAITS}
_SHORT_CODE_METHODS: dict[str, list[str]] = {**EXEC_METHODS, **SUPPORT_METHODS, **POD_METHODS}
_SHORT_CODE_TOOLS: dict[str, list[str]] = {**EXEC_TOOLS, **SUPPORT_TOOLS, **POD_TOOLS}
_SHORT_CODE_CACHE_HINTS: dict[str, list[str]] = {
    **EXEC_CACHE_HINTS,
    **SUPPORT_CACHE_HINTS,
    **POD_CACHE_HINTS,
}
_SHORT_CODE_PRIMARY_PROTOCOL: dict[str, str] = {
    **EXEC_PRIMARY_PROTOCOL,
    **SUPPORT_PRIMARY_PROTOCOL,
    **POD_PRIMARY_PROTOCOL,
}
_SHORT_CODE_STANDARD_IDS: dict[str, tuple[str, ...]] = {
    **EXEC_STANDARD_IDS,
    **SUPPORT_STANDARD_IDS,
    **POD_STANDARD_IDS,
}
_SHORT_CODE_MASTER_INSTRUCTION: dict[str, str] = {
    **SUPPORT_MASTER_INSTRUCTION,
    **POD_MASTER_INSTRUCTION,
}
_CORE_MASTER_INSTRUCTION: dict[str, str] = {
    **EXEC_MASTER_INSTRUCTION,
    **SUPPORT_CORE_MASTER_INSTRUCTION,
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
            entries.append(f"{name} ({status})" if isinstance(status, str) and status else name)
    provider = llm_recommendation.get("provider")
    model = llm_recommendation.get("model")
    if isinstance(provider, str) and provider and isinstance(model, str) and model:
        entries.append(f"Primary model route: {provider}/{model}")
    if agent.category == "specialist" and agent.specialties:
        specialty = agent.specialties[0]
        entries.append(get_language_tooling(specialty, "Language tooling references"))
    return _dedupe(entries)


def _protocol_profile(agent: AgentDefinition, protocols: list[str]) -> dict[str, Any]:
    normalized = [str(protocol).strip().lower() for protocol in protocols if str(protocol).strip()]
    primary = _SHORT_CODE_PRIMARY_PROTOCOL.get(agent.short_code)
    if primary is None:
        primary = normalized[0] if normalized else _default_primary_protocol(agent)
    supported = _dedupe(normalized if normalized else [primary])
    return {
        "primary_code": primary.upper(),
        "primary_name": _PROTOCOL_NAMES.get(primary, primary.title()),
        "primary_purpose": _PROTOCOL_PURPOSES.get(primary, "Coordinated inter-agent messaging."),
        "message_format": _PROTOCOL_FORMATS.get(primary, "Structured mission event envelope."),
        "supported_codes": [protocol.upper() for protocol in supported],
        "supported_names": [_PROTOCOL_NAMES.get(protocol, protocol.title()) for protocol in supported],
    }


def _cache_hints_for_agent(agent: AgentDefinition) -> list[str]:
    entries = list(_CATEGORY_CACHE_HINTS.get(agent.category, []))
    entries.extend(_SHORT_CODE_CACHE_HINTS.get(agent.short_code, []))
    if agent.category == "specialist" and agent.specialties:
        language_label = get_language_label(agent.specialties[0])
        entries.append(f"{language_label} language references and upgrade notes")
    return _dedupe(entries)


def _standards_for_agent(agent: AgentDefinition) -> list[str]:
    selected: list[str] = list(_BASELINE_STANDARD_IDS)
    selected.extend(_CATEGORY_STANDARD_IDS.get(agent.category, ()))
    selected.extend(_SHORT_CODE_STANDARD_IDS.get(agent.short_code, ()))
    return _dedupe(selected)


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
    if agent.short_code in _CORE_MASTER_INSTRUCTION:
        return _CORE_MASTER_INSTRUCTION[agent.short_code]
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


def _resolve_context_window(llm_recommendation: dict[str, Any]) -> int:
    provider = str(llm_recommendation.get("provider") or "").strip().lower()
    model = str(llm_recommendation.get("model") or "").strip()
    if not provider:
        return 1_000_000
    from .llm_delegation.capabilities import get_model_capabilities  # noqa: PLC0415

    return int(get_model_capabilities(provider, model or None).context_window)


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
        "tools": _tools_for_agent(agent, llm_recommendation=llm_recommendation, data_systems=data_systems),
        "master_instruction": _master_instruction(agent, protocols=protocols, llm_recommendation=llm_recommendation),
        "protocol": protocol,
        "api_configuration": {
            "api_key_env_var": _api_key_env_var(agent),
            "api_slot_id": f"{agent.agent_id}-API-KEY",
            "context_window_tokens": _resolve_context_window(llm_recommendation),
            "cached_content": _cache_hints_for_agent(agent),
            "model_routing": _model_routing(llm_recommendation),
        },
        "standards_alignment": _standards_alignment_for_agent(agent),
        "evidence_sources": _evidence_sources_for_agent(agent),
    }


def build_agent_system_prompt(
    agent: AgentDefinition,
    *,
    provider: str | None = None,
    model: str | None = None,
) -> str:
    """Build the compact persona prompt used as the LLM system channel."""
    llm_rec: dict[str, Any] = {}
    if provider:
        llm_rec["provider"] = str(provider).strip().lower()
    if model:
        llm_rec["model"] = str(model).strip()
    profile = build_agent_persona_profile(agent, protocols=[], llm_recommendation=llm_rec, data_systems=[])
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
    """Single per-agent persona record keyed by ``agent_id``."""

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
    """Compose the static ``AgentPersona`` record for a registry agent."""
    specialty = agent.specialties[0] if agent.specialties else None
    return AgentPersona(
        agent_id=agent.agent_id,
        short_code=agent.short_code,
        title=_job_title_for_agent(agent),
        primary_function=agent.role,
        scope=_job_scope_for_agent(agent),
        master_instruction=_master_instruction(agent, protocols=[], llm_recommendation={}),
        primary_protocol=_protocol_profile(agent, [])["primary_code"],
        specialty_language=specialty,
        education_certifications=_education_for_agent(agent),
        traits_skills=_traits_for_agent(agent),
        methods_procedures=_methods_for_agent(agent),
        cache_hints=_cache_hints_for_agent(agent),
        standard_ids=_standards_for_agent(agent),
    )


AGENT_PERSONAS: dict[str, AgentPersona] = {
    agent.agent_id: build_agent_persona(agent) for agent in AGENT_REGISTRY
}


def get_agent_persona(agent_id: str) -> AgentPersona | None:
    """Return the consolidated persona record for an agent_id, or None."""
    return AGENT_PERSONAS.get(agent_id)

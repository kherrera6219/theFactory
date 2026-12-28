from __future__ import annotations

from collections import Counter
from datetime import UTC, datetime
from typing import Any, Final

from .agent_personas import build_agent_persona_profile
from .agent_registry import AGENT_REGISTRY, AgentDefinition

_MISSION_STATE_TOPICS: Final[tuple[str, ...]] = (
    "mission.state.queued",
    "mission.state.running",
    "mission.state.verified",
    "mission.state.complete",
    "mission.state.failed",
)
_POD_TOPICS: Final[dict[str, str]] = {
    "poda": "cluster.assigned.podA",
    "podb": "cluster.assigned.podB",
    "podc": "cluster.assigned.podC",
    "podd": "cluster.assigned.podD",
}
_GEMINI_TIERED_SENTINELS: Final[frozenset[str]] = frozenset(
    {"", "auto", "tiered", "gemini-4-tiered"}
)
_OPENAI_TIERED_SENTINELS: Final[frozenset[str]] = frozenset(
    {"auto", "tiered", "openai-tiered"}
)
_CLAUDE_TIERED_SENTINELS: Final[frozenset[str]] = frozenset(
    {"auto", "tiered", "claude-tiered"}
)
_ALL_TIERED_SENTINELS: Final[frozenset[str]] = (
    _GEMINI_TIERED_SENTINELS | _OPENAI_TIERED_SENTINELS | _CLAUDE_TIERED_SENTINELS
)
_LEGACY_GEMINI_TIERED_ALIASES: Final[frozenset[str]] = frozenset(
    {"gemini-4-argon", "gemini-3.8-flash", "gemini-3.7-flash", "gemini-3.6-flash"}
)
_LLM_PROFILES: Final[dict[str, dict[str, Any]]] = {
    "gemini_carbon_deep": {
        "provider": "gemini",
        "model": "gemini-4-carbon",
        "mode": "thinking",
        "thinking_level": "high",
        "fallback_provider": "gemini",
        "fallback_model": "gemini-4-neon",
        "reason": "Gemini 4 Carbon — deepest frontier reasoning for executive planning, security, compliance, and QC diagnosis.",
    },
    "gemini_neon_build": {
        "provider": "gemini",
        "model": "gemini-4-neon",
        "mode": "thinking",
        "thinking_level": "high",
        "fallback_provider": "gemini",
        "fallback_model": "gemini-4-hydrogen",
        "reason": "Gemini 4 Neon — balanced coding depth with 65K output ceiling for PM intake, specialists, pod managers, and testing.",
    },
    "gemini_helium_prod": {
        "provider": "gemini",
        "model": "gemini-4-helium",
        "mode": "thinking",
        "thinking_level": "medium",
        "fallback_provider": "gemini",
        "fallback_model": "gemini-4-neon",
        "reason": "Gemini 4 Helium — token-efficient T3 production model ideal for structured domain briefs, portability/a11y/i18n/mobile/integration checklists, and routine legacy discovery.",
    },
    "gemini_hydrogen_fast": {
        "provider": "gemini",
        "model": "gemini-4-hydrogen",
        "mode": "thinking",
        "thinking_level": "low",
        "fallback_provider": "gemini",
        "fallback_model": "gemini-4-neon",
        "reason": "Gemini 4 Hydrogen — fast, token-efficient model for pod audits, knowledge indexing, VC, deploy, and ops.",
    },
    "gemini_flash_high": {
        "provider": "gemini",
        "model": "gemini-4-neon",
        "mode": "thinking",
        "thinking_level": "high",
        "reason": (
            "Default Neon build profile with high thinking for balanced coding and reasoning."
        ),
    },
    "openai_exec": {
        "provider": "openai",
        "model": "gpt-6.1-terra",
        "mode": "thinking",
        "reasoning_effort": "high",
        "reason": "Best fit for deep orchestration and multi-step planning.",
    },
    "openai_instant_ops": {
        "provider": "openai",
        "model": "gpt-6.1-terra",
        "mode": "thinking",
        "reasoning_effort": "low",
        "reason": (
            "Stable low-latency profile for high-frequency "
            "operational math and budgeting flows."
        ),
    },
    "openai_codegen": {
        "provider": "openai",
        "model": "gpt-6.1-terra",
        "mode": "thinking",
        "reasoning_effort": "xhigh",
        "reason": "Best fit for long-horizon coding and agentic code changes.",
    },
    "openai_deep_audit": {
        "provider": "openai",
        "model": "gpt-6.1-terra",
        "mode": "thinking",
        "reasoning_effort": "xhigh",
        "reason": "Highest-quality analysis for policy, security, and correctness audits.",
    },
    "openai_audit": {
        "provider": "openai",
        "model": "gpt-6.1-terra",
        "mode": "thinking",
        "reasoning_effort": "high",
        "reason": "Strong quality with efficient latency for routine code and quality validation.",
    },
    "gemini_ops_fast": {
        "provider": "gemini",
        "model": "gemini-4-hydrogen",
        "mode": "thinking",
        "thinking_level": "low",
        "fallback_provider": "openai",
        "fallback_model": "gpt-6.1-terra",
        "reason": "Gemini 4 Hydrogen — best throughput for high-volume operational and routing traffic.",
    },
    "gemini_ops_balanced": {
        "provider": "gemini",
        "model": "gemini-4-hydrogen",
        "mode": "thinking",
        "thinking_level": "medium",
        "fallback_provider": "openai",
        "fallback_model": "gpt-6.1-terra",
        "reason": "Gemini 4 Hydrogen — fast structured delivery and release coordination.",
    },
    "gemini_stem": {
        "provider": "gemini",
        "model": "gemini-4-neon",
        "mode": "thinking",
        "thinking_level": "high",
        "fallback_provider": "openai",
        "fallback_model": "gpt-6.1-terra",
        "reason": "Gemini 4 Neon — strong technical and mathematical reasoning with 65K output headroom.",
    },
    "gemini_knowledge": {
        "provider": "gemini",
        "model": "gemini-4-hydrogen",
        "mode": "thinking",
        "thinking_level": "medium",
        "fallback_provider": "openai",
        "fallback_model": "gpt-6.1-terra",
        "reason": "Gemini 4 Hydrogen — fast 1M-context knowledge indexing, retrieval, and synthesis.",
    },
}
_GEMINI_AGENT_PROFILE_MAP: Final[dict[str, str]] = {
    "AGENT-01-PM": "gemini_neon_build",
    "AGENT-02-CEO": "gemini_carbon_deep",
    "AGENT-03-BROKER": "gemini_hydrogen_fast",
    "AGENT-04-ACCOUNTANT": "gemini_hydrogen_fast",
    "AGENT-05-SECURITY": "gemini_carbon_deep",
    "AGENT-06-IS": "gemini_hydrogen_fast",
    "AGENT-07-VC": "gemini_hydrogen_fast",
    "AGENT-08-COMPLIANCE": "gemini_carbon_deep",
    "AGENT-09-HW": "gemini_hydrogen_fast",
    "AGENT-10-TESTER": "gemini_neon_build",
    "AGENT-11-DEPLOY": "gemini_hydrogen_fast",
    "AGENT-12-PODA-MGR": "gemini_neon_build",
    "AGENT-13-PODA-AUDIT": "gemini_hydrogen_fast",
    "AGENT-14-PYTHON": "gemini_neon_build",
    "AGENT-15-JAVASCRIPT": "gemini_neon_build",
    "AGENT-16-RUBY": "gemini_neon_build",
    "AGENT-17-PHP": "gemini_neon_build",
    "AGENT-18-PODB-MGR": "gemini_neon_build",
    "AGENT-19-PODB-AUDIT": "gemini_hydrogen_fast",
    "AGENT-20-C": "gemini_neon_build",
    "AGENT-21-CPP": "gemini_neon_build",
    "AGENT-22-RUST": "gemini_neon_build",
    "AGENT-23-ZIG": "gemini_neon_build",
    "AGENT-24-PODC-MGR": "gemini_neon_build",
    "AGENT-25-PODC-AUDIT": "gemini_hydrogen_fast",
    "AGENT-26-JAVA": "gemini_neon_build",
    "AGENT-27-CSHARP": "gemini_neon_build",
    "AGENT-28-SCALA": "gemini_neon_build",
    "AGENT-29-KOTLIN": "gemini_neon_build",
    "AGENT-30-PODD-MGR": "gemini_neon_build",
    "AGENT-31-PODD-AUDIT": "gemini_hydrogen_fast",
    "AGENT-32-MATLAB": "gemini_neon_build",
    "AGENT-33-R": "gemini_neon_build",
    "AGENT-34-JULIA": "gemini_neon_build",
    "AGENT-35-MATHEMATICA": "gemini_neon_build",
    "AGENT-36-GO": "gemini_neon_build",
    "AGENT-37-HASKELL": "gemini_neon_build",
    "AGENT-38-OCAML": "gemini_neon_build",
    "AGENT-39-DEPABS": "gemini_neon_build",
    "AGENT-40-TESTDATA": "gemini_hydrogen_fast",
    "AGENT-41-RQCA": "gemini_carbon_deep",
    "AGENT-42-DESIGNER": "gemini_carbon_deep",
    "AGENT-43-AUDIO": "gemini_neon_build",
    "AGENT-44-ARCHITECT": "gemini_carbon_deep",
    "AGENT-45-DATABASE": "gemini_neon_build",
    "AGENT-46-MIGRATION": "gemini_carbon_deep",
    "AGENT-47-DATA-MIGRATION": "gemini_neon_build",
    "AGENT-48-PLATFORM": "gemini_helium_prod",
    "AGENT-49-PERFORMANCE": "gemini_neon_build",
    "AGENT-50-REVIEWER": "gemini_carbon_deep",
    "AGENT-51-DOCUMENTATION": "gemini_hydrogen_fast",
    "AGENT-52-ACCESSIBILITY": "gemini_helium_prod",
    "AGENT-53-LOCALIZATION": "gemini_helium_prod",
    "AGENT-54-NETWORK": "gemini_neon_build",
    "AGENT-55-SRE": "gemini_neon_build",
    "AGENT-56-PRIVACY": "gemini_carbon_deep",
    "AGENT-57-GAME": "gemini_neon_build",
    "AGENT-58-MOBILE": "gemini_helium_prod",
    "AGENT-59-INTEGRATION": "gemini_helium_prod",
    "AGENT-60-VALIDATOR": "gemini_carbon_deep",
    "AGENT-61-PODE-MGR": "gemini_carbon_deep",
    "AGENT-62-PODE-AUDIT": "gemini_carbon_deep",
    "AGENT-63-COBOL": "gemini_neon_build",
    "AGENT-64-FORTRAN": "gemini_neon_build",
    "AGENT-65-VB": "gemini_helium_prod",
    "AGENT-66-PASCAL": "gemini_helium_prod",
    "AGENT-67-RPG": "gemini_neon_build",
    "AGENT-68-ASSEMBLY": "gemini_carbon_deep",
    "AGENT-69-ADA": "gemini_neon_build",
    "AGENT-70-MAINFRAME": "gemini_neon_build",
}


def _tier_key_for_agent(agent_id: str) -> str:
    """Return canonical role tier ('flagship' | 'advanced' | 'production' | 'economy') for *agent_id*."""
    key = str(agent_id or "").strip().upper()
    if key.startswith("AGENT-SPECIALIST"):
        return "advanced"
    profile_key = _GEMINI_AGENT_PROFILE_MAP.get(key, "gemini_neon_build")
    if profile_key == "gemini_carbon_deep":
        return "flagship"
    if profile_key == "gemini_helium_prod":
        return "production"
    if profile_key == "gemini_hydrogen_fast":
        return "economy"
    return "advanced"


def gemini_tiered_model_for_agent(agent_id: str) -> str:
    """Return the concrete Gemini 4 model assigned to an agent role under tiered routing."""
    tier = _tier_key_for_agent(agent_id)
    if tier == "flagship":
        return "gemini-4-carbon"
    if tier == "production":
        return "gemini-4-helium"
    if tier == "economy":
        return "gemini-4-hydrogen"
    return "gemini-4-neon"


def openai_tiered_model_for_agent(agent_id: str) -> str:
    """Return the concrete OpenAI GPT-6 model assigned to an agent role under tiered routing."""
    tier = _tier_key_for_agent(agent_id)
    if tier == "flagship":
        return "gpt-6.3-astra"
    if tier == "production":
        return "gpt-6.1-terra"
    if tier == "economy":
        return "gpt-6-luna"
    return "gpt-6.2-sol"


def claude_tiered_model_for_agent(agent_id: str) -> str:
    """Return the concrete Anthropic Claude 5 model assigned to an agent role under tiered routing."""
    tier = _tier_key_for_agent(agent_id)
    if tier == "flagship":
        return "claude-fable-5-2"
    if tier == "production":
        return "claude-sonnet-5-5"
    if tier == "economy":
        return "claude-haiku-5-5"
    return "claude-opus-5-5"


def tiered_model_for_agent(provider: str, agent_id: str) -> str:
    """Return the concrete role-tiered model for *provider* and *agent_id*."""
    norm = str(provider or "gemini").strip().lower()
    if norm == "openai":
        return openai_tiered_model_for_agent(agent_id)
    if norm == "anthropic":
        return claude_tiered_model_for_agent(agent_id)
    return gemini_tiered_model_for_agent(agent_id)
_AGENT_LLM_PROFILE_MAP: Final[dict[str, str]] = {
    "AGENT-01-PM": "openai_exec",
    "AGENT-02-CEO": "openai_exec",
    "AGENT-03-BROKER": "gemini_ops_fast",
    "AGENT-04-ACCOUNTANT": "openai_instant_ops",
    "AGENT-05-SECURITY": "openai_deep_audit",
    "AGENT-06-IS": "gemini_knowledge",
    "AGENT-07-VC": "openai_codegen",
    "AGENT-08-COMPLIANCE": "openai_deep_audit",
    "AGENT-09-HW": "gemini_stem",
    "AGENT-10-TESTER": "openai_codegen",
    "AGENT-11-DEPLOY": "gemini_ops_balanced",
    "AGENT-12-PODA-MGR": "openai_exec",
    "AGENT-13-PODA-AUDIT": "openai_audit",
    "AGENT-14-PYTHON": "openai_codegen",
    "AGENT-15-JAVASCRIPT": "openai_codegen",
    "AGENT-16-RUBY": "openai_codegen",
    "AGENT-17-PHP": "openai_codegen",
    "AGENT-18-PODB-MGR": "openai_exec",
    "AGENT-19-PODB-AUDIT": "openai_audit",
    "AGENT-20-C": "openai_codegen",
    "AGENT-21-CPP": "openai_codegen",
    "AGENT-22-RUST": "openai_codegen",
    "AGENT-23-ZIG": "openai_codegen",
    "AGENT-24-PODC-MGR": "openai_exec",
    "AGENT-25-PODC-AUDIT": "openai_audit",
    "AGENT-26-JAVA": "openai_codegen",
    "AGENT-27-CSHARP": "openai_codegen",
    "AGENT-28-SCALA": "openai_codegen",
    "AGENT-29-KOTLIN": "openai_codegen",
    "AGENT-30-PODD-MGR": "gemini_stem",
    "AGENT-31-PODD-AUDIT": "gemini_stem",
    "AGENT-32-MATLAB": "gemini_stem",
    "AGENT-33-R": "gemini_stem",
    "AGENT-34-JULIA": "gemini_stem",
    "AGENT-35-MATHEMATICA": "gemini_stem",
    "AGENT-36-GO": "openai_codegen",
    "AGENT-37-HASKELL": "gemini_stem",
    "AGENT-38-OCAML": "gemini_stem",
    "AGENT-39-DEPABS": "openai_codegen",
    "AGENT-40-TESTDATA": "gemini_ops_fast",
    "AGENT-41-RQCA": "openai_audit",
    "AGENT-42-DESIGNER": "openai_deep_audit",
    "AGENT-43-AUDIO": "openai_codegen",
    "AGENT-44-ARCHITECT": "openai_deep_audit",
    "AGENT-45-DATABASE": "openai_codegen",
    "AGENT-46-MIGRATION": "openai_deep_audit",
    "AGENT-47-DATA-MIGRATION": "openai_codegen",
    "AGENT-48-PLATFORM": "openai_audit",
    "AGENT-49-PERFORMANCE": "openai_codegen",
    "AGENT-50-REVIEWER": "openai_deep_audit",
    "AGENT-51-DOCUMENTATION": "openai_instant_ops",
    "AGENT-52-ACCESSIBILITY": "openai_audit",
    "AGENT-53-LOCALIZATION": "openai_audit",
    "AGENT-54-NETWORK": "openai_codegen",
    "AGENT-55-SRE": "openai_codegen",
    "AGENT-56-PRIVACY": "openai_deep_audit",
    "AGENT-57-GAME": "openai_codegen",
    "AGENT-58-MOBILE": "openai_audit",
    "AGENT-59-INTEGRATION": "openai_audit",
    "AGENT-60-VALIDATOR": "openai_deep_audit",
    "AGENT-61-PODE-MGR": "openai_deep_audit",
    "AGENT-62-PODE-AUDIT": "openai_deep_audit",
    "AGENT-63-COBOL": "openai_codegen",
    "AGENT-64-FORTRAN": "openai_codegen",
    "AGENT-65-VB": "openai_audit",
    "AGENT-66-PASCAL": "openai_audit",
    "AGENT-67-RPG": "openai_codegen",
    "AGENT-68-ASSEMBLY": "openai_deep_audit",
    "AGENT-69-ADA": "openai_codegen",
    "AGENT-70-MAINFRAME": "openai_codegen",
}


def _normalize_pod_key(value: str) -> str:
    return value.strip().lower().replace(" ", "")


def _pod_topic(agent: AgentDefinition) -> str | None:
    return _POD_TOPICS.get(_normalize_pod_key(agent.pod))


_EXPANDED_PROTOCOLS_BY_SHORT_CODE: Final[dict[str, list[str]]] = {
    "ARCHITECT": ["alpha", "beta", "sigma", "rho"],
    "DATA-MIGRATION": ["delta", "sigma", "rho"],
    "PERFORMANCE": ["delta", "sigma", "rho"],
    "REVIEWER": ["delta", "sigma", "rho"],
    "PRIVACY": ["delta", "sigma", "rho"],
    "VALIDATOR": ["delta", "sigma", "rho"],
    "DATABASE": ["beta", "delta", "sigma", "rho"],
    "MIGRATION": ["beta", "delta", "sigma", "rho"],
    "PLATFORM": ["beta", "delta", "sigma", "rho"],
    "NETWORK": ["beta", "delta", "sigma", "rho"],
    "GAME": ["beta", "delta", "sigma", "rho"],
    "INTEGRATION": ["beta", "delta", "sigma", "rho"],
    "ACCESSIBILITY": ["omega", "beta", "delta", "sigma"],
    "LOCALIZATION": ["omega", "beta", "delta", "sigma"],
    "MOBILE": ["omega", "beta", "delta", "sigma"],
    "DOCUMENTATION": ["sigma", "omega", "rho"],
    "SRE": ["rho", "delta", "sigma"],
    "PODE-MGR": ["alpha", "beta", "delta", "sigma", "rho"],
    "PODE-AUDIT": ["delta", "sigma", "rho"],
    "COBOL": ["beta", "delta", "sigma", "rho"],
    "FORTRAN": ["beta", "delta", "sigma", "rho"],
    "VB": ["beta", "delta", "sigma", "rho"],
    "PASCAL": ["beta", "delta", "sigma", "rho"],
    "RPG": ["beta", "delta", "sigma", "rho"],
    "ASSEMBLY": ["beta", "delta", "sigma", "rho"],
    "ADA": ["beta", "delta", "sigma", "rho"],
    "MAINFRAME": ["beta", "delta", "sigma", "rho"],
}

_EXPANDED_TOPICS_BY_SHORT_CODE: Final[dict[str, tuple[set[str], set[str]]]] = {
    "ARCHITECT": ({"architecture.blueprint.ready"}, {"mission.state.running"}),
    "DATABASE": ({"schema.contract.ready"}, {"architecture.blueprint.ready", "mission.state.running"}),
    "MIGRATION": ({"migration.plan.ready"}, {"legacy.discovery.ready", "mission.state.running"}),
    "DATA-MIGRATION": ({"data.reconciliation.report"}, {"schema.contract.ready", "mission.state.verified"}),
    "PLATFORM": ({"platform.portability.matrix"}, {"architecture.blueprint.ready", "mission.state.running"}),
    "PERFORMANCE": ({"performance.benchmark.report"}, {"runtime.qc.report", "mission.state.verified"}),
    "REVIEWER": ({"code.review.verdict"}, {"artifact.rir.verified", "mission.state.verified"}),
    "DOCUMENTATION": ({"documentation.runbook.verified"}, {"mission.state.verified", "mission.state.complete"}),
    "ACCESSIBILITY": ({"accessibility.wcag.brief"}, {"mission.state.running"}),
    "LOCALIZATION": ({"localization.i18n.brief"}, {"mission.state.running"}),
    "NETWORK": ({"network.boundary.spec"}, {"architecture.blueprint.ready", "mission.state.running"}),
    "SRE": ({"sre.readiness.report"}, {"runtime.qc.report", "mission.state.verified"}),
    "PRIVACY": ({"privacy.governance.verdict"}, {"mission.state.running", "mission.state.verified"}),
    "GAME": ({"game.simulation.brief"}, {"mission.state.running"}),
    "MOBILE": ({"mobile.lifecycle.brief"}, {"mission.state.running"}),
    "INTEGRATION": ({"integration.contract.brief"}, {"architecture.blueprint.ready", "mission.state.running"}),
    "VALIDATOR": ({"requirement.validation.verdict"}, {"runtime.qc.verdict", "code.review.verdict", "mission.state.verified"}),
}


_CATEGORY_PROTOCOLS: dict[str, list[str]] = {
    "interface": ["alpha", "omega", "rho"],
    "executive": ["alpha", "beta", "delta", "omega", "rho", "sigma"],
    "pod_manager": ["alpha", "beta", "delta", "rho"],
    "pod_audit": ["delta", "sigma", "rho"],
    "legacy_analyst": ["beta", "delta", "sigma", "rho"],
    "specialist": ["beta", "delta", "sigma", "rho"],
}

_SUPPORT_PROTOCOLS_BY_CODE: dict[str, list[str]] = {
    "BROKER": ["omega", "rho"],
    "SECURITY": ["delta", "omega", "rho", "sigma"],
    "COMPLIANCE": ["delta", "omega", "rho", "sigma"],
    "TESTER": ["delta", "omega", "rho", "sigma"],
    "DEPABS": ["delta", "omega", "rho", "sigma"],
    "RQCA": ["delta", "omega", "rho", "sigma"],
    "AUDIO": ["beta", "omega", "rho", "sigma"],
}


def _protocols_for_agent(agent: AgentDefinition) -> list[str]:
    expanded = _EXPANDED_PROTOCOLS_BY_SHORT_CODE.get(agent.short_code)
    if expanded is not None:
        return list(expanded)
    if agent.category == "support":
        return list(_SUPPORT_PROTOCOLS_BY_CODE.get(agent.short_code, ["omega", "rho", "sigma"]))
    return list(_CATEGORY_PROTOCOLS.get(agent.category, ["rho"]))


_SUPPORT_TOPICS_BY_CODE: dict[str, tuple[set[str], set[str]]] = {
    "BROKER": ({"incident.runtime.errorlog"}, set()),
    "TESTER": ({"incident.runtime.errorlog"}, {"artifact.rir.verified", "artifact.rir.rejected", "mission.state.verified"}),
    "DEPLOY": (set(), {"mission.state.complete", "pod.standard.ready"}),
    "HW": (set(), {"cluster.assigned.podB"}),
    "IS": (set(), {"artifact.rir.verified", "pod.standard.ready"}),
    "DEPABS": ({"dependency.absorption.plan", "dependency.absorption.report", "dependency.sbom.delta"}, {"artifact.rir.submitted", "mission.state.running"}),
    "TESTDATA": ({"test.environment.ready", "test.environment.torn_down"}, set(_MISSION_STATE_TOPICS)),
    "RQCA": ({"runtime.qc.report", "runtime.qc.verdict"}, {"mission.state.verified", "mission.state.complete"}),
}

_EXEC_PUBLISH_TOPICS = {
    "fusion.requested", "cluster.assigned.podA", "cluster.assigned.podB",
    "cluster.assigned.podC", "cluster.assigned.podD",
}


def _support_topics(short_code: str) -> tuple[set[str], set[str]]:
    consume: set[str] = set(_MISSION_STATE_TOPICS)
    spec = _SUPPORT_TOPICS_BY_CODE.get(short_code) or _EXPANDED_TOPICS_BY_SHORT_CODE.get(short_code)
    if spec is None:
        return set(), consume
    pub, con = spec
    return set(pub), consume | set(con)


def _legacy_topics(short_code: str) -> tuple[set[str], set[str]]:
    if short_code == "PODE-MGR":
        return {"cluster.assigned.podE", "legacy.discovery.ready"}, {"mission.state.running", "legacy.discovery.submitted"}
    if short_code == "PODE-AUDIT":
        return {"legacy.traceability.verified", "legacy.traceability.flagged"}, {"legacy.discovery.submitted"}
    return {"legacy.discovery.submitted"}, {"cluster.assigned.podE", "mission.state.running"}


def _topic_bindings_for_agent(agent: AgentDefinition) -> dict[str, list[str]]:
    publish: set[str] = {"agent.heartbeat", "agent.state.changed"}
    consume: set[str] = set()
    pod_topic = _pod_topic(agent)
    if agent.category == "interface":
        consume.update(_MISSION_STATE_TOPICS)
    elif agent.category == "executive":
        consume.update(set(_MISSION_STATE_TOPICS) | {"artifact.rir.verified", "artifact.rir.rejected", "pod.standard.ready"})
        publish.update(_EXEC_PUBLISH_TOPICS)
    elif agent.category == "support":
        pub, con = _support_topics(agent.short_code)
        publish.update(pub)
        consume.update(con)
    elif agent.category == "pod_manager":
        consume.update({"artifact.rir.verified", "artifact.rir.rejected"} | ({pod_topic} if pod_topic else set()))
        publish.update({"fusion.requested", "pod.standard.ready"})
    elif agent.category == "pod_audit":
        consume.update({"artifact.rir.submitted"} | ({pod_topic} if pod_topic else set()))
        publish.update({"artifact.rir.verified", "artifact.rir.rejected"})
    elif agent.category == "legacy_analyst":
        pub, con = _legacy_topics(agent.short_code)
        publish.update(pub)
        consume.update(con)
    elif agent.category == "specialist":
        consume.update({"mission.state.running"} | ({pod_topic} if pod_topic else set()))
        publish.add("artifact.rir.submitted")
    return {"publish": sorted(publish), "consume": sorted(consume)}


def _store_bindings_for_agent(agent: AgentDefinition) -> list[dict[str, Any]]:
    stores: list[dict[str, Any]] = [
        {
            "name": "redis",
            "status": "implemented",
            "usage": [
                "protocol bus pub/sub and stream transport",
                "idempotency/cache primitives",
            ],
        },
        {
            "name": "postgresql",
            "status": "implemented",
            "usage": [
                "mission state and event timeline",
                "agent telemetry and operational records",
            ],
        },
    ]

    expanded_support_codes = set(_EXPANDED_TOPICS_BY_SHORT_CODE.keys())
    if (
        agent.category in {"specialist", "pod_manager", "pod_audit", "legacy_analyst"}
        or agent.short_code == "IS"
        or agent.short_code in expanded_support_codes
    ):
        stores.append(
            {
                "name": "qdrant",
                "status": "implemented",
                "usage": [
                    "vector-backed knowledge retrieval for refinement and validation",
                ],
            }
        )
        stores.append(
            {
                "name": "milvus",
                "status": "feature_flagged",
                "usage": [
                    "alternate Knowledge Lake vector storage for retrieval and indexing",
                ],
            }
        )

    if (
        agent.short_code in {"IS", "SECURITY", "COMPLIANCE", "ARCHITECT", "DATABASE", "MIGRATION", "NETWORK", "REVIEWER", "PRIVACY", "VALIDATOR"}
        or agent.category in {"pod_audit", "legacy_analyst"}
    ):
        stores.append(
            {
                "name": "neo4j",
                "status": "feature_flagged",
                "usage": [
                    "knowledge graph traversal",
                    "compliance and provenance relationship analysis",
                ],
            }
        )

    new_artifact_agents = {
        "VC", "DEPLOY", "TESTER", "DEPABS", "TESTDATA", "RQCA",
        "ARCHITECT", "MIGRATION", "DATA-MIGRATION", "PERFORMANCE",
        "REVIEWER", "DOCUMENTATION", "SRE", "PRIVACY", "VALIDATOR",
    }
    if agent.short_code in new_artifact_agents or agent.category in {"pod_manager", "pod_audit", "legacy_analyst"}:
        stores.append(
            {
                "name": "object_storage",
                "status": "feature_flagged",
                "usage": [
                    "large artifact retention for binaries, bundles, and audit evidence",
                ],
            }
        )

    return stores


_GEMINI_TO_OPENAI_PROFILE_MAP: dict[str, str] = {
    "gemini_carbon_deep": "openai_deep_audit",
    "gemini_neon_build": "openai_codegen",
    "gemini_helium_prod": "openai_audit",
    "gemini_hydrogen_fast": "openai_instant_ops",
    "gemini_ops_fast": "openai_instant_ops",
    "gemini_ops_balanced": "openai_exec",
    "gemini_stem": "openai_codegen",
    "gemini_knowledge": "openai_deep_audit",
    "gemini_flash_high": "openai_exec",
}


def _parse_vault_agent_routes(vault: dict[str, Any]) -> dict[str, Any]:
    import json

    raw_routes = vault.get("agent_routes")
    if isinstance(raw_routes, dict):
        return raw_routes
    raw_json = vault.get("agent_routes_json")
    if isinstance(raw_json, str) and raw_json.strip():
        try:
            parsed = json.loads(raw_json)
            if isinstance(parsed, dict):
                return parsed
        except ValueError:
            return {}
    return {}


def _resolve_agent_vault_override(agent_id: str, vault: dict[str, Any]) -> dict[str, Any] | None:
    agent_routes = _parse_vault_agent_routes(vault)
    if not agent_routes:
        return None
    route = agent_routes.get(agent_id)
    if not isinstance(route, dict):
        upper_id = agent_id.upper()
        route = next((v for k, v in agent_routes.items() if str(k).upper() == upper_id and isinstance(v, dict)), None)
    if not isinstance(route, dict):
        return None
    provider = str(route.get("provider") or "").strip().lower()
    model = str(route.get("model") or "").strip()
    if (
        provider in {"openai", "anthropic", "gemini"}
        and model
        and model.lower() not in _ALL_TIERED_SENTINELS
        and model.lower() not in _LEGACY_GEMINI_TIERED_ALIASES
    ):
        return {
            "provider": provider, "model": model, "mode": "thinking", "thinking_level": "high",
            "profile": "agent_vault_override", "rank": "primary",
            "reason": "Operator-selected per-agent model override (Mission Control Settings).",
        }
    return None


def _resolve_global_vault_override(agent_id: str, vault: dict[str, Any]) -> dict[str, Any] | None:
    vp = str(vault.get("llm_provider") or "").strip().lower()
    vm = str(vault.get("llm_model") or "").strip()
    vml = vm.lower()
    if vp == "gemini" and (vml in _GEMINI_TIERED_SENTINELS or vml in _LEGACY_GEMINI_TIERED_ALIASES):
        pk = _GEMINI_AGENT_PROFILE_MAP.get(agent_id, "gemini_neon_build")
        rec = dict(_LLM_PROFILES.get(pk, _LLM_PROFILES["gemini_neon_build"]))
        rec["profile"], rec["rank"] = pk, "primary"
        return rec
    if vp == "openai" and vml in _OPENAI_TIERED_SENTINELS:
        tier_key = _tier_key_for_agent(agent_id)
        tm = openai_tiered_model_for_agent(agent_id)
        effort = "low" if tier_key == "economy" else ("medium" if tier_key == "production" else "high")
        return {
            "provider": "openai", "model": tm, "mode": "thinking", "reasoning_effort": effort,
            "fallback_provider": "openai", "fallback_model": "gpt-6.2-sol" if tm != "gpt-6.2-sol" else "gpt-6-luna",
            "profile": f"openai_tiered_{tier_key}", "rank": "primary",
            "reason": f"OpenAI Tiered routing assigned {tm} for {agent_id}.",
        }
    if vp == "anthropic" and vml in _CLAUDE_TIERED_SENTINELS:
        tier_key = _tier_key_for_agent(agent_id)
        tm = claude_tiered_model_for_agent(agent_id)
        level = "low" if tier_key == "economy" else ("medium" if tier_key == "production" else "high")
        return {
            "provider": "anthropic", "model": tm, "mode": "thinking", "thinking_level": level,
            "fallback_provider": "anthropic", "fallback_model": "claude-opus-5-5" if tm != "claude-opus-5-5" else "claude-haiku-5-5",
            "profile": f"claude_tiered_{tier_key}", "rank": "primary",
            "reason": f"Claude Tiered routing assigned {tm} for {agent_id}.",
        }
    if vp in {"openai", "anthropic", "gemini"} and vm:
        return {
            "provider": vp, "model": vm, "mode": "thinking", "thinking_level": "high",
            "profile": "vault_override", "rank": "primary",
            "reason": "Operator-selected primary provider/model (Mission Control Settings).",
        }
    return None


def _attach_cross_provider_fallback(
    rec: dict[str, Any],
    agent_id: str,
    vault: dict[str, Any],
) -> dict[str, Any]:
    """Attach a cross-provider fallback when an alternate provider key is configured."""
    import os

    if os.getenv("LOCAL_ONLY_LLM_ENFORCED", "").strip().lower() in {"1", "true", "yes", "on"}:
        return rec
    primary = str(rec.get("provider") or "").strip().lower()
    if primary in {"ollama", "vllm", "local"}:
        return rec
    existing_fb = str(rec.get("fallback_provider") or "").strip().lower()
    if existing_fb and existing_fb != primary:
        return rec
    key_map = {
        "openai": bool(vault.get("openai_api_key") or os.getenv("OPENAI_API_KEY", "").strip()),
        "anthropic": bool(vault.get("anthropic_api_key") or os.getenv("ANTHROPIC_API_KEY", "").strip()),
        "gemini": bool(
            vault.get("gemini_api_key")
            or vault.get("google_api_key")
            or os.getenv("GEMINI_API_KEY", "").strip()
        ),
    }
    for backup in ("openai", "anthropic", "gemini"):
        if backup != primary and key_map.get(backup):
            rec["fallback_provider"] = backup
            rec["fallback_model"] = tiered_model_for_agent(backup, agent_id)
            return rec
    return rec


def _build_anthropic_env_recommendation(agent_id: str) -> dict[str, Any]:
    import os

    tier_key = _tier_key_for_agent(agent_id)
    env_model = os.getenv("ANTHROPIC_MODEL", "").strip()
    model = (
        env_model
        if env_model and env_model.lower() not in _CLAUDE_TIERED_SENTINELS
        else claude_tiered_model_for_agent(agent_id)
    )
    level = "low" if tier_key == "economy" else ("medium" if tier_key == "production" else "high")
    return {
        "provider": "anthropic",
        "model": model,
        "mode": "thinking",
        "thinking_level": level,
        "fallback_provider": "anthropic",
        "fallback_model": "claude-opus-5-5" if model != "claude-opus-5-5" else "claude-haiku-5-5",
        "profile": f"claude_tiered_{tier_key}",
        "rank": "primary",
        "reason": f"Anthropic Claude routing assigned {model} for {agent_id}.",
    }


def _build_local_env_recommendation(llm_provider: str, agent_id: str) -> dict[str, Any]:
    import os

    resolved_provider = "vllm" if llm_provider == "vllm" else "ollama"
    model = (
        os.getenv("VLLM_MODEL", "").strip()
        if resolved_provider == "vllm"
        else os.getenv("OLLAMA_MODEL", "").strip()
    ) or os.getenv("OLLAMA_MODEL", "").strip() or "qwen2.5-coder:7b"
    return {
        "provider": resolved_provider,
        "model": model,
        "mode": "local",
        "profile": f"local_{resolved_provider}",
        "rank": "primary",
        "reason": f"Local {resolved_provider} routing assigned {model} for {agent_id}.",
    }


def _llm_recommendation_for_agent(agent: AgentDefinition) -> dict[str, Any]:
    import os

    try:
        from .llm_delegation.config import current_vault_secrets

        vault = current_vault_secrets.get() or {}
    except Exception:
        vault = {}
    if override := (_resolve_agent_vault_override(agent.agent_id, vault) or _resolve_global_vault_override(agent.agent_id, vault)):
        return _attach_cross_provider_fallback(override, agent.agent_id, vault)
    openai_key = vault.get("openai_api_key") or os.getenv("OPENAI_API_KEY", "").strip()
    gemini_key = vault.get("gemini_api_key") or os.getenv("GEMINI_API_KEY", "").strip()
    anthropic_key = vault.get("anthropic_api_key") or os.getenv("ANTHROPIC_API_KEY", "").strip()
    llm_provider = os.getenv("LLM_PROVIDER", "").strip().lower()
    if llm_provider in {"ollama", "vllm", "local"}:
        return _build_local_env_recommendation(llm_provider, agent.agent_id)
    if llm_provider == "anthropic" or (
        llm_provider not in {"gemini", "openai"}
        and bool(anthropic_key)
        and not bool(gemini_key)
        and not bool(openai_key)
    ):
        return _attach_cross_provider_fallback(
            _build_anthropic_env_recommendation(agent.agent_id), agent.agent_id, vault
        )
    use_openai = llm_provider == "openai" or (llm_provider != "gemini" and bool(openai_key) and not bool(gemini_key))
    if use_openai:
        pk = _AGENT_LLM_PROFILE_MAP.get(agent.agent_id, "openai_exec")
        profile_key = _GEMINI_TO_OPENAI_PROFILE_MAP.get(pk, "openai_exec") if pk.startswith("gemini_") else pk
    else:
        pk = _GEMINI_AGENT_PROFILE_MAP.get(agent.agent_id) or _AGENT_LLM_PROFILE_MAP.get(agent.agent_id, "gemini_neon_build")
        profile_key = "gemini_neon_build" if pk.startswith("openai_") else pk
    recommendation = dict(_LLM_PROFILES.get(profile_key, _LLM_PROFILES["gemini_neon_build"]))
    recommendation["profile"], recommendation["rank"] = profile_key, "primary"
    openai_model = os.getenv("OPENAI_MODEL", "").strip()
    if openai_model and recommendation.get("provider") == "openai":
        recommendation["model"] = openai_model
    if openai_model and recommendation.get("fallback_provider") == "openai":
        recommendation["fallback_model"] = openai_model
    gemini_model = os.getenv("GEMINI_MODEL", "").strip()
    if (
        gemini_model
        and recommendation.get("provider") == "gemini"
        and gemini_model.lower() not in _GEMINI_TIERED_SENTINELS
        and gemini_model.lower() not in _LEGACY_GEMINI_TIERED_ALIASES
    ):
        recommendation["model"] = gemini_model
    return _attach_cross_provider_fallback(recommendation, agent.agent_id, vault)


def build_agent_integration_record(agent: AgentDefinition) -> dict[str, Any]:
    topic_bindings = _topic_bindings_for_agent(agent)
    protocols = _protocols_for_agent(agent)
    data_systems = _store_bindings_for_agent(agent)
    llm_recommendation = _llm_recommendation_for_agent(agent)
    return {
        "index": agent.index,
        "agent_id": agent.agent_id,
        "short_code": agent.short_code,
        "name": agent.name,
        "tier": agent.tier,
        "pod": agent.pod,
        "role": agent.role,
        "category": agent.category,
        "specialties": list(agent.specialties),
        "protocols": protocols,
        "protocol_bus": {
            "publish_topics": topic_bindings["publish"],
            "consume_topics": topic_bindings["consume"],
        },
        "data_systems": data_systems,
        "llm_recommendation": llm_recommendation,
        "persona_profile": build_agent_persona_profile(
            agent,
            protocols=protocols,
            llm_recommendation=llm_recommendation,
            data_systems=data_systems,
        ),
    }


def build_agent_integrations_snapshot() -> dict[str, Any]:
    records = [build_agent_integration_record(agent) for agent in AGENT_REGISTRY]
    protocols = sorted({protocol for record in records for protocol in record["protocols"]})
    stores = sorted(
        {
            store["name"]
            for record in records
            for store in record["data_systems"]
            if isinstance(store, dict) and isinstance(store.get("name"), str)
        }
    )
    provider_counts: Counter[str] = Counter()
    model_counts: Counter[str] = Counter()
    for record in records:
        recommendation = record.get("llm_recommendation")
        if not isinstance(recommendation, dict):
            continue
        provider = recommendation.get("provider")
        model = recommendation.get("model")
        if isinstance(provider, str) and provider:
            provider_counts[provider] += 1
        if isinstance(model, str) and model:
            model_counts[model] += 1

    return {
        "generated_at": datetime.now(UTC).isoformat(),
        "total_agents": len(records),
        "persona_profile_framework": "8-part-v1",
        "persona_profile_sections": [
            "job_role",
            "education_certifications",
            "traits_skills",
            "methods_procedures",
            "tools",
            "master_instruction",
            "protocol",
            "api_configuration",
        ],
        "persona_profile_extensions": ["standards_alignment", "evidence_sources"],
        "standards_evidence_last_verified": "2026-03-02",
        "protocols": protocols,
        "data_systems": stores,
        "implemented_data_plane": ["postgresql", "qdrant", "redis"],
        "reserved_data_plane": [],
        "feature_flagged_data_plane": ["milvus", "neo4j", "object_storage"],
        "planned_data_plane": [],
        "llm_strategy_version": "2026-12-20",
        "llm_provider_counts": dict(sorted(provider_counts.items())),
        "llm_model_counts": dict(sorted(model_counts.items())),
        "agents": records,
    }

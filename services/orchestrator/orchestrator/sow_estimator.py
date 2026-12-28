"""Factory-run cost estimator (LLM tokens + wall-clock). Pure — no I/O.

Estimates follow the Cone of Uncertainty: a range (likely / high) plus a
spend cap, never a single-point bid. Overhead multipliers cover retries,
system prompts, and context (1.7× likely, 2.0× high). Rates come from
``llm_cost_ledger`` so this module cannot drift from the live price table.
"""

from __future__ import annotations

from typing import Any

from .agent_integrations import tiered_model_for_agent
from .llm_cost_ledger import PRICING_TABLE_UPDATED_AT, _estimate_cost

LIKELY_OVERHEAD = 1.7
HIGH_OVERHEAD = 2.0
# The spend cap is a multiple of the *likely* quote. It was high x 1.5 (about
# 1.76x likely), and 6 of 10 blocked missions on 2026-11-23 were spend-cap
# stops after passing QC; Dungeon Chomp ran 5-8x its quote.
CAP_MULTIPLE_OF_LIKELY = 4.0

# Each deliverable file beyond the first costs another codegen pass (its slice
# prompt carries the earlier files) and grows the Tester's prompt. Calibrated on
# Dungeon Chomp: 7 files cost $0.29-$0.44 on gemini-4-argon (2026-11-30).
_PER_EXTRA_FILE_CALLS: tuple[tuple[str, int, int], ...] = (
    ("AGENT-SPECIALIST", 10_000, 5_000),
    ("AGENT-10-TESTER", 3_000, 0),
)
_MAX_COSTED_FILES = 40

_COMPLEXITY_SCALE = {
    "low": 0.7,
    "medium": 1.0,
    "high": 1.5,
    "very_high": 2.2,
}

_BUILD_TIER_SCALE: dict[str, float] = {
    "prototype_mvp": 0.85,
    "full_v1": 1.0,
    "enterprise_grade": 1.25,
}

_BUILD_TIER_THINKING_MULT: dict[str, float] = {
    "prototype_mvp": 0.15,
    "full_v1": 0.25,
    "enterprise_grade": 0.50,
}

_EXPERIENCE_ROLE_CALLS: tuple[tuple[str, int, int], ...] = (
    ("AGENT-42-DESIGNER", 3500, 1500),
    ("AGENT-43-AUDIO", 2200, 1000),
)

_EXPANDED_ROLE_CALLS: tuple[tuple[str, int, int], ...] = (
    ("AGENT-06-IS", 2400, 900),
    ("AGENT-08-COMPLIANCE", 2000, 800),
    ("AGENT-44-ARCHITECT", 3000, 1200),
    ("AGENT-50-REVIEWER", 3200, 1100),
    ("AGENT-60-VALIDATOR", 2400, 900),
)

# Typical successful-path calls: (agent_id, input_tokens, output_tokens)
_CALL_GRAPH: dict[str, list[tuple[str, int, int]]] = {
    "BUILD_NEW": [
        ("AGENT-01-PM", 2500, 800),
        ("AGENT-02-CEO", 1800, 600),
        ("AGENT-SPECIALIST", 4000, 2500),
        ("AGENT-10-TESTER", 2000, 1500),
        ("AGENT-41-RQCA", 1500, 400),
        ("AGENT-05-SECURITY", 1200, 400),
    ],
    "IMPORT_MODERNIZE": [
        ("AGENT-01-PM", 3000, 900),
        ("AGENT-02-CEO", 2000, 700),
        ("AGENT-SPECIALIST", 5000, 2800),
        ("AGENT-10-TESTER", 2200, 1600),
        ("AGENT-41-RQCA", 1600, 400),
        ("AGENT-05-SECURITY", 1400, 400),
    ],
    "PORT": [
        ("AGENT-01-PM", 3000, 900),
        ("AGENT-02-CEO", 2000, 700),
        ("AGENT-SPECIALIST-EXTRACT", 3500, 1800),
        ("AGENT-SPECIALIST-GENERATE", 5000, 3000),
        ("AGENT-10-TESTER", 2400, 1700),
        ("AGENT-41-RQCA", 1800, 500),
        ("AGENT-05-SECURITY", 1400, 400),
    ],
    "ANALYZE_ONLY": [
        ("AGENT-01-PM", 2200, 700),
        ("AGENT-02-CEO", 1200, 400),
        ("AGENT-SPECIALIST", 2500, 1200),
    ],
    "DEBUG_REPAIR": [
        ("AGENT-01-PM", 2500, 800),
        ("AGENT-02-CEO", 1800, 600),
        ("AGENT-SPECIALIST", 4500, 2600),
        ("AGENT-10-TESTER", 2000, 1500),
        ("AGENT-41-RQCA", 1500, 400),
    ],
}

_MINUTES = {
    "BUILD_NEW": (8, 20),
    "IMPORT_MODERNIZE": (12, 30),
    "PORT": (15, 40),
    "ANALYZE_ONLY": (5, 12),
    "DEBUG_REPAIR": (10, 25),
}


def _call_graph_for(mission_type: str) -> list[tuple[str, int, int]]:
    return list(_CALL_GRAPH.get(str(mission_type or "BUILD_NEW").upper(), _CALL_GRAPH["BUILD_NEW"]))


def _normalize_build_tier(build_tier: str | None) -> str:
    norm = str(build_tier or "full_v1").strip().lower()
    return norm if norm in _BUILD_TIER_SCALE else "full_v1"


def _assemble_tier_calls(
    *,
    mission_type: str,
    files: int,
    norm_tier: str,
    include_experience_roles: bool,
    include_expanded_roles: bool,
) -> list[tuple[str, int, int]]:
    calls = _call_graph_for(mission_type) + list(_PER_EXTRA_FILE_CALLS) * (files - 1)
    if include_experience_roles or norm_tier == "enterprise_grade":
        calls.extend(_EXPERIENCE_ROLE_CALLS)
    if include_expanded_roles or norm_tier == "enterprise_grade":
        calls.extend(_EXPANDED_ROLE_CALLS)
    return calls


def estimate_mission_cost(
    *,
    mission_type: str = "BUILD_NEW",
    complexity: str = "medium",
    provider: str = "gemini",
    model: str = "gemini-4-tiered",
    deliverable_count: int = 1,
    build_tier: str = "full_v1",
    include_experience_roles: bool = False,
    include_expanded_roles: bool = False,
    thinking_multiplier: float | None = None,
) -> dict[str, Any]:
    """Return a range estimate. No I/O. Does not invent labor dollars."""
    norm_tier = _normalize_build_tier(build_tier)
    scale = (
        _COMPLEXITY_SCALE.get(str(complexity or "medium").strip().lower(), 1.0)
        * _BUILD_TIER_SCALE[norm_tier]
    )
    eff_think_mult = (
        max(0.0, float(thinking_multiplier))
        if thinking_multiplier is not None
        else _BUILD_TIER_THINKING_MULT[norm_tier]
    )
    raw = 0.0
    pricing_known = True
    files = max(1, min(int(deliverable_count or 1), _MAX_COSTED_FILES))
    calls = _assemble_tier_calls(
        mission_type=mission_type,
        files=files,
        norm_tier=norm_tier,
        include_experience_roles=include_experience_roles,
        include_expanded_roles=include_expanded_roles,
    )
    norm_provider = str(provider or "").strip().lower()
    norm_model = str(model or "").strip().lower()
    is_tiered = (
        (norm_provider == "gemini" and norm_model in {"", "auto", "tiered", "gemini-4-tiered"})
        or (norm_provider == "openai" and norm_model in {"auto", "tiered", "openai-tiered"})
        or (norm_provider == "anthropic" and norm_model in {"auto", "tiered", "claude-tiered"})
    )
    for agent_id, inp, out in calls:
        effective_model = tiered_model_for_agent(norm_provider, agent_id) if is_tiered else model
        scaled_inp = int(inp * scale)
        scaled_out = int(out * scale)
        scaled_think = int(scaled_out * eff_think_mult) if norm_provider == "gemini" else 0
        cost, known = _estimate_cost(
            provider,
            effective_model,
            scaled_inp,
            scaled_out,
            thinking_tokens=scaled_think,
        )
        if not known or cost is None:
            pricing_known = False
        else:
            raw += cost
    likely = round(raw * LIKELY_OVERHEAD, 6) if pricing_known else None
    high = round(raw * HIGH_OVERHEAD, 6) if pricing_known else None
    cap = round(likely * CAP_MULTIPLE_OF_LIKELY, 6) if likely is not None else None
    low_m, high_m = _MINUTES.get(str(mission_type or "BUILD_NEW").upper(), (8, 20))
    extra_files = max(0, files - 1)
    effective_parallel = 2.0 if files >= 6 else 1.0
    file_minutes_low = (extra_files * 0.9) / effective_parallel
    file_minutes_high = (extra_files * 2.1) / effective_parallel
    est_low = int(round((low_m + file_minutes_low) * scale))
    est_high = int(round((high_m + file_minutes_high) * scale))
    return {
        "likely_usd": likely,
        "high_usd": high,
        "cap_usd": cap,
        "pricing_known": pricing_known,
        "provider": provider,
        "model": model,
        "build_tier": norm_tier,
        "thinking_multiplier": eff_think_mult,
        "estimated_minutes_low": est_low,
        "estimated_minutes_high": max(est_low + 5, est_high),
        "basis": (
            f"{mission_type} / {norm_tier} / {complexity} / {files} file(s) / {len(calls)} calls / "
            f"{provider}:{model} / thinking {eff_think_mult:.2f}× / overhead {LIKELY_OVERHEAD}×–{HIGH_OVERHEAD}×"
        ),
        "pricing_as_of": PRICING_TABLE_UPDATED_AT,
        "deliverable_count": files,
        "cap_multiple_of_likely": CAP_MULTIPLE_OF_LIKELY,
    }


def estimate_change_order(
    *,
    prior: dict[str, Any] | None,
    mission_type: str = "IMPORT_MODERNIZE",
    complexity: str = "medium",
    provider: str = "gemini",
    model: str = "gemini-4-tiered",
    deliverable_count: int = 1,
    build_tier: str = "full_v1",
    include_experience_roles: bool = False,
    include_expanded_roles: bool = False,
    thinking_multiplier: float | None = None,
) -> dict[str, Any]:
    """Quote the new factory run and the delta versus the prior accepted bid.

    A change order is still a full factory run (tokens for this mission). The
    delta is informational: how this quote compares to the last accepted SOW.
    """
    fresh = estimate_mission_cost(
        mission_type=mission_type,
        complexity=complexity,
        provider=provider,
        model=model,
        deliverable_count=deliverable_count,
        build_tier=build_tier,
        include_experience_roles=include_experience_roles,
        include_expanded_roles=include_expanded_roles,
        thinking_multiplier=thinking_multiplier,
    )
    prior = prior if isinstance(prior, dict) else {}
    prior_likely = prior.get("likely_usd")
    prior_cap = prior.get("cap_usd")
    delta_likely = None
    if (
        fresh.get("pricing_known")
        and isinstance(fresh.get("likely_usd"), (int, float))
        and isinstance(prior_likely, (int, float))
    ):
        delta_likely = round(float(fresh["likely_usd"]) - float(prior_likely), 6)
    fresh["change_order"] = True
    fresh["prior_likely_usd"] = prior_likely if isinstance(prior_likely, (int, float)) else None
    fresh["prior_cap_usd"] = prior_cap if isinstance(prior_cap, (int, float)) else None
    fresh["delta_likely_usd"] = delta_likely
    fresh["basis"] = (
        f"change_order vs prior likely={prior_likely} cap={prior_cap} | {fresh.get('basis')}"
    )
    return fresh

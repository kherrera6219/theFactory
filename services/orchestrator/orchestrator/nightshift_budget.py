"""nightshift_budget.py — AGENT-04-ACCOUNTANT CFO budget enforcement for Night Shift runs.

Keeps ``llm_cost_ledger.py`` untouched while binding per-run atomic spend caps,
enforcing ``TIER_3_REGULATED`` / ``LOCAL_ONLY_LLM_ENFORCED`` sovereignty locks onto
``$0`` local Ollama routing, and offering ``TIER_4`` Economy model routing.
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from .llm_cost_ledger import (
    build_cost_efficiency_report,
    clear_mission_spend_policy,
    evaluate_mission_budget_status,
    get_mission_spend_cap_block,
    get_mission_token_usage,
    register_mission_spend_policy,
)
from .llm_delegation.config import (
    current_mission_id,
    current_phase_category,
    current_settings,
    current_thinking_level,
    current_vault_secrets,
    reset_current_data_classification,
    set_current_data_classification,
)

_TRUTHY = frozenset({"1", "true", "yes", "on"})
_TIER4_MODEL_BY_PROVIDER: dict[str, str] = {
    "gemini": "gemini-4-hydrogen",
    "openai": "gpt-6-luna",
    "anthropic": "claude-haiku-5-5",
}


def is_sovereignty_local_only(
    settings: Any,
    *,
    project_data_classification: str | None = None,
) -> bool:
    """Return True when TIER_3_REGULATED or LOCAL_ONLY_LLM_ENFORCED mandates local Ollama."""
    if os.getenv("LOCAL_ONLY_LLM_ENFORCED", "").strip().lower() in _TRUTHY:
        return True
    if bool(getattr(settings, "local_only_llm_enforced", False)):
        return True
    for candidate in (
        project_data_classification,
        getattr(settings, "data_classification", None),
        os.getenv("DATA_CLASSIFICATION", ""),
    ):
        if str(candidate or "").strip().upper() == "TIER_3_REGULATED":
            return True
    return False


def resolve_nightshift_llm_route(
    *,
    settings: Any,
    routing_mode: str,
    agent_id: str,
    ollama_model: str | None = None,
    project_data_classification: str | None = None,
) -> dict[str, Any]:
    """Resolve the active LLM provider/model recommendation for a Night Shift step."""
    if is_sovereignty_local_only(
        settings, project_data_classification=project_data_classification
    ) or routing_mode == "local_ollama":
        resolved_ollama = (
            str(ollama_model or "").strip()
            or os.getenv("OLLAMA_MODEL", "").strip()
            or "qwen2.5-coder:7b"
        )
        return {
            "provider": "ollama",
            "model": resolved_ollama,
            "mode": "local",
            "routing_mode": "local_ollama",
            "marginal_cost_zero": True,
            "agent_id": agent_id,
        }

    base_rec = _safe_base_recommendation(agent_id)
    provider = str(base_rec.get("provider") or "gemini").strip().lower()
    if provider not in _TIER4_MODEL_BY_PROVIDER:
        provider = "gemini"

    if routing_mode == "tiered_standard":
        return {
            **base_rec,
            "routing_mode": "tiered_standard",
            "marginal_cost_zero": False,
            "agent_id": agent_id,
        }

    economy_model = _TIER4_MODEL_BY_PROVIDER[provider]
    return {
        "provider": provider,
        "model": economy_model,
        "mode": "thinking",
        "thinking_level": "low",
        "routing_mode": "tier4_economy",
        "marginal_cost_zero": False,
        "agent_id": agent_id,
    }


def _safe_base_recommendation(agent_id: str) -> dict[str, Any]:
    from .llm_delegation.agents import _agent_recommendation  # noqa: PLC0415

    return dict(_agent_recommendation(agent_id))


@asynccontextmanager
async def bind_nightshift_budget_context(
    *,
    settings: Any,
    system_mission_id: str,
    allocated_cap_usd: float,
    routing_mode: str,
    ollama_model: str | None = None,
    project_data_classification: str | None = None,
) -> AsyncIterator[dict[str, Any]]:
    """Bind atomic ``llm_cost_ledger`` reservation, routing override, and sovereignty ContextVars."""
    local_locked = is_sovereignty_local_only(
        settings, project_data_classification=project_data_classification
    )
    eff_mode = "local_ollama" if local_locked else str(routing_mode or "tier4_economy")
    eff_cap = max(0.0, float(allocated_cap_usd or 0.0))

    register_mission_spend_policy(
        system_mission_id,
        cap_usd=eff_cap,
        policy="pause",
        operator_override=False,
    )
    tok_mission = current_mission_id.set(system_mission_id)
    tok_settings = current_settings.set(settings)
    tok_phase = current_phase_category.set("nightshift_maintenance")
    tok_think = current_thinking_level.set("low" if eff_mode == "tier4_economy" else None)
    tok_class = (
        set_current_data_classification("TIER_3_REGULATED")
        if eff_mode == "local_ollama"
        else None
    )
    existing_vault = dict(current_vault_secrets.get() or {})
    route_hint = resolve_nightshift_llm_route(
        settings=settings,
        routing_mode=eff_mode,
        agent_id="AGENT-04-ACCOUNTANT",
        ollama_model=ollama_model,
        project_data_classification=project_data_classification,
    )
    # "Local" is enforced by the classification above; this makes the calls actually go there.
    if eff_mode in {"tier4_economy", "local_ollama"}:
        existing_vault["llm_provider"] = str(route_hint["provider"])
        existing_vault["llm_model"] = str(route_hint["model"])
    tok_vault = current_vault_secrets.set(existing_vault)

    try:
        yield {
            "system_mission_id": system_mission_id,
            "allocated_cap_usd": eff_cap,
            "effective_routing_mode": eff_mode,
            "sovereignty_local_only": local_locked,
            "route_hint": route_hint,
        }
    finally:
        current_vault_secrets.reset(tok_vault)
        if tok_class is not None:
            reset_current_data_classification(tok_class)
        current_thinking_level.reset(tok_think)
        current_phase_category.reset(tok_phase)
        current_settings.reset(tok_settings)
        current_mission_id.reset(tok_mission)


async def summarize_nightshift_cfo_spend(
    *,
    settings: Any,
    system_mission_id: str,
    allocated_cap_usd: float,
    routing_mode: str,
) -> dict[str, Any]:
    """Build AGENT-04-ACCOUNTANT run spend summary and release in-memory spend policy."""
    try:
        usage = await get_mission_token_usage(
            settings=settings,
            mission_id=system_mission_id,
            raise_on_error=False,
        )
    except Exception:  # noqa: BLE001
        usage = {}
    cap_block = get_mission_spend_cap_block(system_mission_id)
    clear_mission_spend_policy(system_mission_id)

    if routing_mode == "local_ollama":
        # Local models have no price list. Any cost in the ledger is real and still counts.
        usage = {**usage, "unknown_pricing_count": 0}
    budget_status = evaluate_mission_budget_status(usage, cap_usd=allocated_cap_usd)
    efficiency = build_cost_efficiency_report(
        mission_id=system_mission_id,
        usage_summary=usage,
        cap_usd=allocated_cap_usd,
    )
    spent_usd = float(budget_status["spent_usd"] or 0.0)
    return {
        "agent_id": "AGENT-04-ACCOUNTANT",
        "system_mission_id": system_mission_id,
        "routing_mode": routing_mode,
        "allocated_cap_usd": round(float(allocated_cap_usd or 0.0), 4),
        "spent_usd": round(spent_usd, 6),
        "spend_cap_blocked": cap_block is not None,
        "spend_cap_block_detail": cap_block,
        "budget_status": budget_status,
        "efficiency_report": efficiency,
    }

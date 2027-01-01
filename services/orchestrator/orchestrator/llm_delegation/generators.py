from __future__ import annotations

import logging
import os
from typing import Any

from ..mission_flow import (
    CEO_AGENT_ID,
    POD_MANAGER_BY_LANGUAGE,
    normalize_language,
    resolve_pod_manager_agent_id,
    resolve_specialist_agent_id,
)
from .config import (
    _VALID_POD_MANAGER_IDS,
    _VALID_SPECIALIST_IDS,
    LLM_CODEGEN_MAX_OUTPUT_TOKENS,
)
from .fallbacks import (
    _fallback_codegen,
    _fallback_delegation,
    _fallback_logic_clusters,
    _fallback_mission_contract,
    _fallback_pm_feature_contract,
    _fallback_pod_group_standard,
    _fallback_pod_manager_delegation,
    _fallback_specialist_plan,
    _looks_like_boilerplate_plan,
    _plan_from_contract,
)
from .normalizers import (
    _normalize_codegen_result,
    _normalize_logic_clusters,
    _normalize_mission_contract,
    _normalize_pm_feature_contract,
    _normalize_pod_group_standard,
)
from .prompts import (
    _build_codegen_prompt_parts,
    _build_logic_clusters_prompt,
    _build_mission_contract_prompt,
    _build_pm_feature_contract_prompt,
    _build_pod_group_standard_prompt,
    _build_pod_manager_prompt,
    _build_prompt,
    _build_specialist_prompt,
)
from .providers import (
    _call_with_agent_system,
)
from .text import (
    _clean_text,
    _normalize_agent_choice,
    _normalize_text_list,
)

LOGGER = logging.getLogger(__name__)


def _pkg() -> Any:
    """Return the public ``llm_delegation`` package module.

    The recommendation and provider-call helpers are resolved through this
    accessor so that tests which ``monkeypatch.setattr`` them on the package
    namespace still affect these call sites after the monolith was split into
    this package (issue #186).
    """
    from .. import llm_delegation as pkg

    return pkg


# Narrative contract fields — the ones a grounded lookup can actually reach, and
# therefore the ones an injection riding in a search result would surface in.
_GROUNDABLE_CONTRACT_FIELDS = (
    "title",
    "summary",
    "assumptions",
    "functional_requirements",
    "non_functional_requirements",
    "acceptance_criteria",
    "risk_notes",
)


def _attach_grounding_provenance(
    normalized: dict[str, Any],
    parsed: dict[str, Any],
) -> None:
    """Record what the contract was grounded on, and screen what came back.

    Grounding adds an input channel the operator did not author, arriving after
    the gateway's intake scan has already run. A contract is a trust amplifier —
    every downstream agent validates *against* it — so grounded text is screened
    here with the same detector the gateway uses, and a hit downgrades the
    contract to ``needs_clarification`` rather than silently proceeding. Nothing
    is dropped: the operator sees the finding and decides.
    """
    sources = parsed.get("__grounding_sources__")
    if not isinstance(sources, list):
        return

    normalized["grounding"] = {
        "schema_version": "contract_grounding.v1",
        "enabled": True,
        "source_count": len(sources),
        "sources": sources,
    }
    if not sources:
        # The tool was offered and the model chose not to search — worth
        # distinguishing from "grounding was never available".
        normalized["grounding"]["searched"] = False
        return
    normalized["grounding"]["searched"] = True

    fragments: list[str] = [
        str(source.get("title") or "")
        for source in sources
        if isinstance(source, dict)
    ]
    for field_name in _GROUNDABLE_CONTRACT_FIELDS:
        value = normalized.get(field_name)
        if isinstance(value, str):
            fragments.append(value)
        elif isinstance(value, list):
            fragments.extend(str(item) for item in value)

    from shared_runtime.prompt_guard import check_prompt

    result = check_prompt("\n".join(fragments))
    normalized["grounding"]["scan"] = {
        "status": result.summary,
        "is_suspicious": result.is_suspicious,
        "risk_level": result.risk_level,
        "attack_types": sorted({match.attack_type for match in result.matches}),
    }
    if result.is_suspicious:
        LOGGER.warning(
            "pm feature contract: grounded content flagged by prompt guard (%s)",
            result.summary,
        )
        normalized["intake_status"] = "needs_clarification"


async def generate_pm_feature_contract(
    *,
    prompt: str,
    mission_type: str,
    depth_mode: str,
    output_mode: str,
    requested_target_language: str | None,
    attachments: list[dict[str, Any]] | None = None,
    global_style_directives: list[str] | None = None,
    source_code: str | None = None,
    conversation_context: dict[str, Any] | None = None,
    user_intent: str | None = None,
    workspace_aim: dict[str, Any] | None = None,
    workspace_chunks: list[dict[str, Any]] | None = None,
    language_maturity_summary: str | None = None,
    knowledge_pack_service: Any = None,
    knowledge_snapshot_id: str | None = None,
    knowledge_scope: str = "organization",
    knowledge_owner: str = "default",
    mission_id: str | None = None,
    project_id: str | None = None,
    tenant_id: str = "",
    explicit_build_tier: str | None = None,
) -> dict[str, Any]:
    recommendation = _pkg()._pm_recommendation()
    provider = str(recommendation.get("provider", "gemini")).strip().lower()
    model = str(recommendation.get("model", "gemini-4-neon")).strip()

    # OWASP LLM01 — scan the operator-supplied mission description (and any
    # attached file content) before it is embedded in the prompt. On a blocked
    # injection, fall back to the deterministic contract instead of delegating.
    attachment_text = "\n".join(
        str(item.get("content", ""))
        for item in (attachments or [])
        if isinstance(item, dict)
    )
    context_text = str(conversation_context or "")
    change_order = False
    prior_cost = None
    if isinstance(conversation_context, dict):
        change_order = bool(conversation_context.get("change_order"))
        raw_prior = conversation_context.get("prior_cost")
        if isinstance(raw_prior, dict):
            prior_cost = raw_prior
    source_excerpt = str(source_code or "")[:8000]
    if not _pkg().check_user_input(
        f"{prompt}\n{attachment_text}\n{context_text[:4000]}\n{source_excerpt}",
        "pm feature contract",
    ):
        from ..sow_store import attach_cost_estimate

        fallback = _fallback_pm_feature_contract(
            prompt=prompt,
            mission_type=mission_type,
            requested_target_language=requested_target_language,
            recommendation=recommendation,
            workspace_aim=workspace_aim,
        )
        return attach_cost_estimate(
            fallback,
            mission_type=mission_type,
            provider=fallback.get("model_provider") or provider,
            model=fallback.get("model") or model,
            change_order=change_order,
            prior_cost=prior_cost,
        )
    from ..knowledge_pack_planning import assemble_planning_knowledge_context

    knowledge_ctx = assemble_planning_knowledge_context(
        query=prompt,
        provider=provider,
        model=model,
        tier="planning",
        scope=knowledge_scope,
        owner=knowledge_owner,
        language=str(requested_target_language or "general"),
        agent_id="01",
        snapshot_id=knowledge_snapshot_id,
        mission_id=mission_id,
        project_id=project_id,
        tenant_id=tenant_id,
        service=knowledge_pack_service,
    )
    pm_prompt = _build_pm_feature_contract_prompt(
        prompt=prompt,
        mission_type=mission_type,
        depth_mode=depth_mode,
        output_mode=output_mode,
        requested_target_language=requested_target_language,
        recommended_provider=provider,
        recommended_model=model,
        attachments=attachments,
        global_style_directives=global_style_directives,
        source_code=source_code,
        conversation_context=conversation_context,
        user_intent=user_intent,
        workspace_aim=workspace_aim,
        workspace_chunks=workspace_chunks,
        language_maturity_summary=language_maturity_summary,
        knowledge_pack_block=knowledge_ctx.get("prompt_block", ""),
    )
    # The contract is where an unidentified product name becomes an
    # authoritative premise, so this is the one call that gets to look things
    # up. The token is reset in `finally` so grounding cannot leak into any
    # later call sharing this context.
    from .config import current_grounding_enabled

    _grounding_token = current_grounding_enabled.set(True)
    try:
        parsed, resolved_provider, resolved_model, llm_route = await _call_with_agent_system(
            recommendation=recommendation,
            prompt=pm_prompt,
            call_context="pm feature contract",
            agent_id="AGENT-01-PM",
        )
    finally:
        current_grounding_enabled.reset(_grounding_token)
    if not isinstance(parsed, dict):
        from ..sow_store import attach_cost_estimate

        fallback = _fallback_pm_feature_contract(
            prompt=prompt,
            mission_type=mission_type,
            requested_target_language=requested_target_language,
            recommendation=recommendation,
            workspace_aim=workspace_aim,
        )
        return attach_cost_estimate(
            fallback,
            mission_type=mission_type,
            provider=fallback.get("model_provider") or provider,
            model=fallback.get("model") or model,
            change_order=change_order,
            prior_cost=prior_cost,
        )
    ambiguity_prompt = prompt
    if conversation_context:
        ambiguity_prompt = f"{prompt}\n{context_text[:3000]}"
    normalized = _normalize_pm_feature_contract(
        parsed,
        provider=resolved_provider,
        model=resolved_model,
        route=llm_route,
        prompt=ambiguity_prompt,
        requested_target_language=requested_target_language,
        conversation_context=conversation_context,
        user_intent=user_intent,
        mission_type=mission_type,
        workspace_aim=workspace_aim,
    )
    _attach_grounding_provenance(normalized, parsed)
    if knowledge_ctx.get("selected") or knowledge_ctx.get("snapshot_id"):
        normalized["knowledge_snapshot"] = {
            "snapshot_id": knowledge_ctx.get("snapshot_id"),
            "pack_revisions": knowledge_ctx.get("pack_revisions") or {},
            "selected_ids": [s["id"] for s in (knowledge_ctx.get("selected") or [])],
            "omitted_ids": list(knowledge_ctx.get("omitted_ids") or []),
            "total_tokens": int(knowledge_ctx.get("total_tokens") or 0),
            "budget_tokens": int(knowledge_ctx.get("budget_tokens") or 0),
        }
    if str(user_intent or "").strip().lower() == "finalize_plan":
        normalized["intake_status"] = "ready"
        normalized["ambiguity_score"] = min(float(normalized.get("ambiguity_score", 0.0)), 0.35)
    from ..build_tiers import attach_build_tier_to_feature_contract
    from ..sow_store import attach_cost_estimate

    attach_build_tier_to_feature_contract(
        normalized,
        prompt=prompt,
        depth_mode=depth_mode,
        mission_type=mission_type,
        conversation_context=conversation_context,
        user_intent=user_intent,
        explicit_build_tier=explicit_build_tier,
    )

    return attach_cost_estimate(
        normalized,
        mission_type=mission_type,
        provider=normalized.get("model_provider") or resolved_provider,
        model=normalized.get("model") or resolved_model,
        change_order=change_order,
        prior_cost=prior_cost,
    )


async def generate_pod_group_standard(
    *,
    pod_name: str,
    pod_manager_agent_id: str,
    mission_id: str,
    logicnodes: list[dict[str, Any]],
    mission_contract: dict[str, Any],
    source_code: str | None = None,
) -> dict[str, Any]:
    normalized_pod_manager_agent_id = pod_manager_agent_id.strip().upper()
    recommendation = _pkg()._agent_recommendation(normalized_pod_manager_agent_id)
    provider = str(recommendation.get("provider", "gemini")).strip().lower()
    model = str(recommendation.get("model", "gemini-4-neon")).strip()

    prompt = _build_pod_group_standard_prompt(
        pod_name=pod_name,
        pod_manager_agent_id=normalized_pod_manager_agent_id,
        mission_id=mission_id,
        logicnodes=logicnodes,
        mission_contract=mission_contract,
        recommended_provider=provider,
        recommended_model=model,
        source_code=source_code,
    )
    parsed, resolved_provider, resolved_model, llm_route = await _call_with_agent_system(
        recommendation=recommendation,
        prompt=prompt,
        call_context="pod group standard consolidation",
        agent_id=normalized_pod_manager_agent_id,
    )
    if not isinstance(parsed, dict):
        return _fallback_pod_group_standard(
            pod_name=pod_name,
            pod_manager_agent_id=normalized_pod_manager_agent_id,
            mission_id=mission_id,
            logicnodes=logicnodes,
            mission_contract=mission_contract,
            recommendation=recommendation,
            source_code=source_code,
        )
    return _normalize_pod_group_standard(
        parsed,
        provider=resolved_provider,
        model=resolved_model,
        route=llm_route,
        pod_name=pod_name,
        pod_manager_agent_id=normalized_pod_manager_agent_id,
        mission_id=mission_id,
        logicnodes=logicnodes,
        mission_contract=mission_contract,
        source_code=source_code,
    )


async def generate_code_from_contract(
    *,
    mission_context: dict[str, Any],
    specialist_agent_id: str,
    mission_contract: dict[str, Any],
    logicnodes: list[dict[str, Any]] | None,
    target_language: str,
) -> dict[str, Any]:
    recommendation = _pkg()._agent_recommendation(specialist_agent_id)
    provider = str(recommendation.get("provider", "gemini")).strip().lower()
    model = str(recommendation.get("model", "gemini-4-neon")).strip()

    stable_prefix, dynamic_prompt = _build_codegen_prompt_parts(
        mission_context=mission_context,
        mission_contract=mission_contract,
        logicnodes=logicnodes or [],
        target_language=target_language,
        specialist_agent_id=specialist_agent_id,
        recommended_provider=provider,
        recommended_model=model,
    )
    try:
        parsed, resolved_provider, resolved_model, llm_route = await _call_with_agent_system(
            recommendation=recommendation,
            prompt=dynamic_prompt,
            call_context=f"specialist codegen {specialist_agent_id}",
            agent_id=specialist_agent_id,
            max_tokens=LLM_CODEGEN_MAX_OUTPUT_TOKENS,
            extra_system_prompt=stable_prefix,
        )
    except TypeError as exc:
        if "max_tokens" not in str(exc) and "extra_system_prompt" not in str(exc):
            raise
        parsed, resolved_provider, resolved_model, llm_route = await _call_with_agent_system(
            recommendation=recommendation,
            prompt=f"{stable_prefix}\n\n{dynamic_prompt}",
            call_context=f"specialist codegen {specialist_agent_id}",
            agent_id=specialist_agent_id,
        )
    contract_summary = str(mission_contract.get("contract_summary", "mission"))
    if not isinstance(parsed, dict):
        return _fallback_codegen(
            specialist_agent_id=specialist_agent_id,
            target_language=target_language,
            contract_summary=contract_summary,
            recommendation=recommendation,
        )
    normalized = _normalize_codegen_result(
        parsed,
        specialist_agent_id=specialist_agent_id,
        target_language=target_language,
        provider=resolved_provider,
        model=resolved_model,
        route=llm_route,
    )
    if normalized is None:
        return _fallback_codegen(
            specialist_agent_id=specialist_agent_id,
            target_language=target_language,
            contract_summary=contract_summary,
            recommendation=recommendation,
        )
    return normalized


async def generate_logic_clusters(
    *,
    mission_context: dict[str, Any],
    mission_contract: dict[str, Any],
    requested_target_language: str | None,
    ceo_delegation: dict[str, Any],
) -> dict[str, Any]:
    recommendation = _pkg()._ceo_recommendation()
    provider = str(recommendation.get("provider", "gemini")).strip().lower()
    model = str(recommendation.get("model", "gemini-4-neon")).strip()

    cluster_ctx = dict(mission_context) if isinstance(mission_context, dict) else {}
    if not cluster_ctx.get("knowledge_pack_block"):
        from ..knowledge_pack_planning import assemble_planning_knowledge_context

        fc_contract = cluster_ctx.get("feature_contract")
        fc_snap = (
            ((fc_contract or {}).get("knowledge_snapshot") or {}).get("snapshot_id")
            if isinstance(fc_contract, dict)
            else None
        )
        contract_summary = (
            mission_contract.get("contract_summary")
            if isinstance(mission_contract, dict)
            else ""
        )
        k_ctx = assemble_planning_knowledge_context(
            query=str(contract_summary or cluster_ctx.get("prompt") or ""),
            provider=provider,
            model=model,
            tier="planning",
            scope=str(cluster_ctx.get("knowledge_scope") or "organization"),
            owner=str(cluster_ctx.get("knowledge_owner") or "default"),
            language=str(requested_target_language or "general"),
            agent_id="02",
            snapshot_id=cluster_ctx.get("knowledge_snapshot_id") or fc_snap,
            project_id=cluster_ctx.get("project_id"),
            tenant_id=str(cluster_ctx.get("tenant_id") or ""),
            service=cluster_ctx.get("knowledge_pack_service"),
        )
        if k_ctx.get("prompt_block"):
            cluster_ctx["knowledge_pack_block"] = k_ctx["prompt_block"]

    prompt = _build_logic_clusters_prompt(
        mission_context=cluster_ctx,
        mission_contract=mission_contract,
        ceo_delegation=ceo_delegation,
        requested_target_language=requested_target_language,
        recommended_provider=provider,
        recommended_model=model,
    )
    parsed, resolved_provider, resolved_model, llm_route = await _call_with_agent_system(
        recommendation=recommendation,
        prompt=prompt,
        call_context="logic cluster decomposition",
        agent_id=CEO_AGENT_ID,
    )
    if not isinstance(parsed, dict):
        return _fallback_logic_clusters(
            mission_contract=mission_contract,
            requested_target_language=requested_target_language,
            ceo_delegation=ceo_delegation,
            recommendation=recommendation,
        )
    return _normalize_logic_clusters(
        parsed,
        provider=resolved_provider,
        model=resolved_model,
        route=llm_route,
        mission_contract=mission_contract,
        requested_target_language=requested_target_language,
        ceo_delegation=ceo_delegation,
    )


async def generate_mission_contract(
    *,
    mission_context: dict[str, Any],
    prompt: str,
    mission_type: str,
    output_mode: str,
    requested_target_language: str | None,
    ceo_delegation: dict[str, Any],
) -> dict[str, Any]:
    recommendation = _pkg()._ceo_recommendation()
    provider = str(recommendation.get("provider", "gemini")).strip().lower()
    model = str(recommendation.get("model", "gemini-4-neon")).strip()

    contract_prompt = _build_mission_contract_prompt(
        mission_context=mission_context,
        prompt=prompt,
        mission_type=mission_type,
        output_mode=output_mode,
        requested_target_language=requested_target_language,
        ceo_delegation=ceo_delegation,
        recommended_provider=provider,
        recommended_model=model,
    )
    parsed, resolved_provider, resolved_model, llm_route = await _call_with_agent_system(
        recommendation=recommendation,
        prompt=contract_prompt,
        call_context="mission contract",
        agent_id=CEO_AGENT_ID,
    )
    if not isinstance(parsed, dict):
        return _fallback_mission_contract(
            prompt=prompt,
            mission_type=mission_type,
            output_mode=output_mode,
            requested_target_language=requested_target_language,
            recommendation=recommendation,
        )
    return _normalize_mission_contract(
        parsed,
        provider=resolved_provider,
        model=resolved_model,
        route=llm_route,
        mission_type=mission_type,
        output_mode=output_mode,
        requested_target_language=requested_target_language,
        feature_contract=(
            mission_context.get("feature_contract")
            if isinstance(mission_context, dict)
            else None
        ),
    )


async def generate_ceo_delegation(
    *,
    mission_context: dict[str, Any],
    requested_target_language: str | None,
) -> dict[str, Any]:
    recommendation = _pkg()._ceo_recommendation()
    provider = str(recommendation.get("provider", "gemini")).strip().lower()
    model = str(recommendation.get("model", "gemini-4-neon")).strip()

    deleg_ctx = dict(mission_context) if isinstance(mission_context, dict) else {}
    if not deleg_ctx.get("knowledge_pack_block"):
        from ..knowledge_pack_planning import assemble_planning_knowledge_context

        deleg_fc = deleg_ctx.get("feature_contract")
        fc_snap = (
            ((deleg_fc or {}).get("knowledge_snapshot") or {}).get("snapshot_id")
            if isinstance(deleg_fc, dict)
            else None
        )
        k_ctx = assemble_planning_knowledge_context(
            query=str(
                deleg_ctx.get("prompt")
                or (deleg_ctx.get("feature_contract") or {}).get("summary", "")
                if isinstance(deleg_ctx.get("feature_contract"), dict)
                else deleg_ctx.get("prompt") or ""
            ),
            provider=provider,
            model=model,
            tier="planning",
            scope=str(deleg_ctx.get("knowledge_scope") or "organization"),
            owner=str(deleg_ctx.get("knowledge_owner") or "default"),
            language=str(requested_target_language or "general"),
            agent_id="02",
            snapshot_id=deleg_ctx.get("knowledge_snapshot_id") or fc_snap,
            project_id=deleg_ctx.get("project_id"),
            tenant_id=str(deleg_ctx.get("tenant_id") or ""),
            service=deleg_ctx.get("knowledge_pack_service"),
        )
        if k_ctx.get("prompt_block"):
            deleg_ctx["knowledge_pack_block"] = k_ctx["prompt_block"]

    prompt = _build_prompt(
        mission_context=deleg_ctx,
        recommended_provider=provider,
        recommended_model=model,
    )

    parsed, resolved_provider, resolved_model, llm_route = await _call_with_agent_system(
        recommendation=recommendation,
        prompt=prompt,
        call_context="ceo delegation",
        agent_id=CEO_AGENT_ID,
    )

    if not isinstance(parsed, dict):
        return _fallback_delegation(
            requested_target_language=requested_target_language,
            mission_context=mission_context,
            recommendation=recommendation,
        )

    pod_manager_fallback = resolve_pod_manager_agent_id(requested_target_language)
    specialist_fallback = resolve_specialist_agent_id(requested_target_language)
    pod_manager_agent_id = _normalize_agent_choice(
        parsed.get("pod_manager_agent_id"),
        allowed_ids=_VALID_POD_MANAGER_IDS,
        fallback=pod_manager_fallback,
    )
    specialist_agent_id = _normalize_agent_choice(
        parsed.get("specialist_agent_id"),
        allowed_ids=_VALID_SPECIALIST_IDS,
        fallback=specialist_fallback,
    )
    if pod_manager_agent_id != pod_manager_fallback:
        pod_manager_agent_id = pod_manager_fallback
    return {
        "pod_manager_agent_id": pod_manager_agent_id,
        "specialist_agent_id": specialist_agent_id,
        "rationale": _clean_text(
            parsed.get("rationale", "Delegation synthesized from mission context."),
            max_length=240,
        ),
        "source": "llm",
        "llm_route": llm_route,
        "model_provider": resolved_provider,
        "model": resolved_model,
        "mission_context": mission_context,
    }


def _can_use_sow_fast_path(
    mission_context: dict[str, Any],
    requested_target_language: str | None,
) -> bool:
    """Return True when an approved SOW locks a single known target language on BUILD_NEW."""
    if os.getenv("FORCE_LLM_DELEGATION_ROUTING", "false").strip().lower() in {
        "1",
        "true",
        "yes",
    }:
        return False
    if not isinstance(mission_context, dict):
        return False
    if not bool(mission_context.get("sow_approved")):
        return False
    fc = mission_context.get("feature_contract")
    if not isinstance(fc, dict) or not fc.get("sow_id"):
        return False
    mission_type = str(mission_context.get("mission_type") or "BUILD_NEW").strip().upper()
    if mission_type != "BUILD_NEW":
        return False
    norm_lang = normalize_language(requested_target_language)
    if not norm_lang or norm_lang not in POD_MANAGER_BY_LANGUAGE:
        return False
    target_langs = fc.get("target_languages")
    if isinstance(target_langs, list) and len(target_langs) > 1:
        return False
    return True


async def generate_pod_manager_delegation(
    *,
    mission_context: dict[str, Any],
    requested_target_language: str | None,
    pod_manager_agent_id: str,
    default_specialist_agent_id: str | None = None,
) -> dict[str, Any]:
    normalized_pod_manager_agent_id = pod_manager_agent_id.strip().upper()
    fallback_specialist = (
        default_specialist_agent_id.strip().upper()
        if isinstance(default_specialist_agent_id, str) and default_specialist_agent_id.strip()
        else resolve_specialist_agent_id(requested_target_language)
    )

    recommendation = _pkg()._agent_recommendation(normalized_pod_manager_agent_id)
    provider = str(recommendation.get("provider", "gemini")).strip().lower()
    model = str(recommendation.get("model", "gemini-4-neon")).strip()

    if _can_use_sow_fast_path(mission_context, requested_target_language):
        return {
            "pod_manager_agent_id": normalized_pod_manager_agent_id,
            "specialist_agent_id": fallback_specialist,
            "rationale": (
                f"SOW-locked fast-path routing to {fallback_specialist} "
                f"for {requested_target_language}."
            ),
            "source": "sow_locked",
            "llm_route": "fast_path_sow",
            "model_provider": provider,
            "model": model,
            "mission_context": mission_context,
        }

    prompt = _build_pod_manager_prompt(
        mission_context=mission_context,
        pod_manager_agent_id=normalized_pod_manager_agent_id,
        default_specialist_agent_id=fallback_specialist,
        recommended_provider=provider,
        recommended_model=model,
    )

    parsed, resolved_provider, resolved_model, llm_route = await _call_with_agent_system(
        recommendation=recommendation,
        prompt=prompt,
        call_context="pod-manager delegation",
        agent_id=normalized_pod_manager_agent_id,
    )
    if not isinstance(parsed, dict):
        return _fallback_pod_manager_delegation(
            pod_manager_agent_id=normalized_pod_manager_agent_id,
            specialist_agent_id=fallback_specialist,
            mission_context=mission_context,
            recommendation=recommendation,
        )

    specialist_agent_id = _normalize_agent_choice(
        parsed.get("specialist_agent_id"),
        allowed_ids=_VALID_SPECIALIST_IDS,
        fallback=fallback_specialist,
    )

    return {
        "pod_manager_agent_id": normalized_pod_manager_agent_id,
        "specialist_agent_id": specialist_agent_id,
        "rationale": _clean_text(
            parsed.get(
                "rationale",
                "Pod manager confirmed specialist routing from mission context.",
            ),
            max_length=240,
        ),
        "source": "llm",
        "llm_route": llm_route,
        "model_provider": resolved_provider,
        "model": resolved_model,
        "mission_context": mission_context,
    }


async def generate_specialist_plan(
    *,
    mission_context: dict[str, Any],
    requested_target_language: str | None,
    specialist_agent_id: str,
    pod_manager_agent_id: str,
) -> dict[str, Any]:
    normalized_specialist_agent_id = specialist_agent_id.strip().upper()
    if not normalized_specialist_agent_id:
        normalized_specialist_agent_id = resolve_specialist_agent_id(requested_target_language)

    normalized_pod_manager_agent_id = pod_manager_agent_id.strip().upper()
    if not normalized_pod_manager_agent_id:
        normalized_pod_manager_agent_id = resolve_pod_manager_agent_id(requested_target_language)

    recommendation = _pkg()._agent_recommendation(normalized_specialist_agent_id)
    provider = str(recommendation.get("provider", "gemini")).strip().lower()
    model = str(recommendation.get("model", "gemini-4-neon")).strip()

    prompt = _build_specialist_prompt(
        mission_context=mission_context,
        specialist_agent_id=normalized_specialist_agent_id,
        pod_manager_agent_id=normalized_pod_manager_agent_id,
        recommended_provider=provider,
        recommended_model=model,
    )

    parsed, resolved_provider, resolved_model, llm_route = await _call_with_agent_system(
        recommendation=recommendation,
        prompt=prompt,
        call_context="specialist planning",
        agent_id=normalized_specialist_agent_id,
    )
    if not isinstance(parsed, dict):
        return _fallback_specialist_plan(
            specialist_agent_id=normalized_specialist_agent_id,
            pod_manager_agent_id=normalized_pod_manager_agent_id,
            mission_context=mission_context,
            recommendation=recommendation,
        )

    plan_summary = _clean_text(parsed.get("plan_summary", ""), max_length=280)
    deliverables = _normalize_text_list(parsed.get("deliverables"), limit=6)
    risk_notes = _normalize_text_list(parsed.get("risk_notes"), limit=6)
    boilerplate = _looks_like_boilerplate_plan(plan_summary, deliverables)
    if not plan_summary or not deliverables or boilerplate:
        derived = _plan_from_contract(mission_context)
        if not plan_summary or boilerplate:
            plan_summary = str(derived["plan_summary"])
        if not deliverables or boilerplate:
            deliverables = list(derived["deliverables"])
        if not risk_notes:
            risk_notes = list(derived["risk_notes"])
        source = "contract"
    else:
        source = "llm"

    return {
        "specialist_agent_id": normalized_specialist_agent_id,
        "pod_manager_agent_id": normalized_pod_manager_agent_id,
        "plan_summary": plan_summary,
        "deliverables": deliverables,
        "risk_notes": risk_notes or ["No explicit risks returned by model output."],
        "source": source,
        "llm_route": llm_route,
        "model_provider": resolved_provider,
        "model": resolved_model,
        "mission_context": mission_context,
    }


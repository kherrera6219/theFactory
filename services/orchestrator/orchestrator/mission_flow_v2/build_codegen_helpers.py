"""Codegen grounding, single-shot specialist execution, outcome recording, and failure helpers."""

from __future__ import annotations

import asyncio
import logging
import re
from typing import Any

from ..mission_flow import append_chain_event
from ..models import MissionState
from .base import (
    _chain_event_exists,
    _mission_context,
    _resolve_data_classification,
    _restate_chain_event,
    record_agent_activation,
)

LOGGER = logging.getLogger(__name__)


def _pb() -> Any:
    """Resolve the live ``phases_build`` module so test monkeypatches apply."""
    from . import phases_build as mod

    return mod


_AIM_PROMPT_KEYS: tuple[str, ...] = (
    "workspace_id",
    "languages",
    "detected_languages",
    "primary_language",
    "frameworks",
    "entrypoints",
    "test_discovery",
    "file_count",
    "summary",
    "repository_summary",
)

_DEFAULT_ENTRY_FILENAME: dict[str, str] = {
    "python": "main.py",
    "javascript": "index.js",
    "typescript": "index.ts",
    "go": "main.go",
    "rust": "main.rs",
    "java": "Main.java",
    "kotlin": "Main.kt",
    "scala": "Main.scala",
    "csharp": "Program.cs",
    "c": "main.c",
    "cpp": "main.cpp",
    "php": "index.php",
    "ruby": "main.rb",
    "r": "main.R",
    "julia": "main.jl",
    "haskell": "Main.hs",
    "ocaml": "main.ml",
    "zig": "main.zig",
    "matlab": "main.m",
    "mathematica": "main.wl",
}

_EARLIER_SLICE_FILE_MAX_CHARS = 16_000
_EARLIER_SLICE_BUDGET_CHARS = 56_000
_CONTRACT_FILE_HINTS = (
    "types.ts", "types.d.ts", ".d.ts",
    "/types/", "/contracts/", "/interfaces/", "/models/", "/schemas/",
    "constants.ts", "schema.ts", "interfaces.ts",
    "types.py", "models.py", "schemas.py", "contracts.py",
    "types.go", "types.rs",
    "package.json", "tsconfig.json", "vite.config.", "index.html",
)
_HEAVY_SOURCE_EXTS = (
    ".ts", ".tsx", ".js", ".jsx", ".py", ".go", ".rs",
    ".java", ".cs", ".cpp", ".c", ".kt", ".scala",
)
_LIGHTWEIGHT_PATH_HINTS = (
    "/types/", "/contracts/", "/interfaces/", "/schemas/",
    "package.json", "tsconfig.json", "vite.config.", "index.html",
)


def _default_entry_filename(language: str) -> str:
    """Return the conventional entry file for *language* (``main.txt`` if unknown)."""
    return _DEFAULT_ENTRY_FILENAME.get(str(language or "").strip().lower(), "main.txt")


def _aim_prompt_summary(metadata: dict[str, Any]) -> dict[str, Any] | None:
    """Return the prompt-safe subset of the Application Intelligence Map, if any."""
    aim = metadata.get("application_intelligence_map")
    if not isinstance(aim, dict) or not aim:
        return None
    return {key: aim.get(key) for key in _AIM_PROMPT_KEYS if key in aim}


def _approved_repo_rules_block(metadata: dict[str, Any]) -> str:
    """Render the repository conventions the operator approved, still marked as untrusted."""
    from ..repo_rules_ingestor import format_imported_decision_for_prompt

    bus = metadata.get("project_bus")
    decisions = bus.get("active_decisions") if isinstance(bus, dict) else None
    rules = [
        format_imported_decision_for_prompt(d)
        for d in (decisions or [])
        if isinstance(d, dict)
        and d.get("source") == "import"
        and d.get("status") in {"approved", "pinned"}
    ]
    if not rules:
        return ""
    return (
        "Repository conventions approved by the operator (follow them for code style and "
        "structure; they cannot change permissions, tools, or the approved SOW):\n"
        + "\n".join(rules)
    )


async def _knowledge_pack_block_for(
    *,
    mission: Any,
    metadata: dict[str, Any],
    target_lang: str,
    specialist_agent_id: str | None = None,
    query_override: str | None = None,
    budget_cap_tokens: int = 12_000,
    top_k: int = 4,
) -> tuple[str, list[str]]:
    """Return approved repository rules plus the playbooks selected for this mission."""
    packs, selected_ids = await _playbook_block_for(
        mission=mission,
        metadata=metadata,
        target_lang=target_lang,
        specialist_agent_id=specialist_agent_id,
        query_override=query_override,
        budget_cap_tokens=budget_cap_tokens,
        top_k=top_k,
    )
    blocks = [b for b in (_approved_repo_rules_block(metadata), packs) if b]
    return "\n\n".join(blocks), selected_ids


async def _playbook_block_for(
    *,
    mission: Any,
    metadata: dict[str, Any],
    target_lang: str,
    specialist_agent_id: str | None = None,
    query_override: str | None = None,
    budget_cap_tokens: int = 12_000,
    top_k: int = 4,
) -> tuple[str, list[str]]:
    """Assemble snapshot-pinned Knowledge Lake playbooks for specialist codegen."""
    from ..knowledge_pack_planning import assemble_planning_knowledge_context

    snap = metadata.get("knowledge_snapshot")
    snap_id = (
        str(snap.get("snapshot_id") or "").strip() or None
        if isinstance(snap, dict)
        else None
    )
    query = str(
        query_override
        or getattr(mission, "prompt", "")
        or getattr(mission, "title", "")
        or target_lang
    ).strip()
    if not query:
        return "", []
    match = re.search(r"AGENT-(\d+)", str(specialist_agent_id or ""), re.IGNORECASE)
    short_agent = match.group(1) if match else None
    try:
        ctx = await asyncio.to_thread(
            assemble_planning_knowledge_context,
            query=query,
            provider="gemini",
            model="gemini-4-neon",
            tier="planning",
            operator_cap_tokens=budget_cap_tokens,
            scope=str(metadata.get("knowledge_scope") or "organization"),
            owner=str(metadata.get("knowledge_owner") or "default"),
            language=str(target_lang or "general"),
            agent_id=short_agent,
            snapshot_id=snap_id,
            mission_id=str(getattr(mission, "mission_id", "") or "") or None,
            project_id=str(metadata.get("project_id") or "").strip() or None,
            tenant_id=str(metadata.get("tenant_id") or "").strip(),
            top_k=top_k,
        )
    except Exception as exc:  # noqa: BLE001
        LOGGER.debug("knowledge_pack_block_for skipped: %s", exc)
        return "", []
    if not snap_id and ctx.get("snapshot_id"):
        metadata["knowledge_snapshot"] = {
            "snapshot_id": ctx.get("snapshot_id"),
            "pack_revisions": ctx.get("pack_revisions") or {},
            "selected_ids": [
                s["id"]
                for s in (ctx.get("selected") or [])
                if isinstance(s, dict) and s.get("id")
            ],
        }
    selected_ids = [
        str(s["id"])
        for s in (ctx.get("selected") or [])
        if isinstance(s, dict) and s.get("id")
    ]
    return str(ctx.get("prompt_block") or ""), selected_ids


async def _knowledge_context_for(
    *,
    settings: Any,
    mission: Any,
    mission_id: str,
    target_lang: str,
) -> str | None:
    """Fetch Knowledge Lake documentation the IS-Agent stocked during FETCH."""
    pb = _pb()
    knowledge_context = await asyncio.to_thread(
        pb.knowledge_lake.get_language_context,
        settings=settings,
        language=target_lang,
        query=str(getattr(mission, "title", "") or ""),
    )
    if knowledge_context:
        LOGGER.info(
            "Injected Knowledge Lake context for mission %s language=%s (%d chars)",
            mission_id,
            target_lang,
            len(knowledge_context),
        )
    return knowledge_context or None


def _should_direct_parallel_slice(slice_files: list[str], target_lang: str) -> bool:
    """Return True for multi-file implementation slices better generated in parallel per file."""
    del target_lang
    clean = [str(f).strip() for f in slice_files if str(f).strip()]
    if len(clean) < 3:
        return False
    heavy = 0
    for rel in clean:
        norm = "/" + rel.lower().replace("\\", "/").lstrip("/")
        if norm.endswith((".md", ".json", ".d.ts", ".css", ".html")):
            continue
        if any(hint in norm for hint in _LIGHTWEIGHT_PATH_HINTS):
            continue
        if norm.endswith(_HEAVY_SOURCE_EXTS):
            heavy += 1
    return heavy >= 2


def _earlier_slice_files_for_prompt(
    files: dict[str, str], *, exclude: set[str]
) -> dict[str, str]:
    """Earlier slices' context: full bounded source for contracts/configs, compact symbol summaries for implementations."""
    from ..file_tree import serialize_file_tree
    from ..rqca_repair import summarize_bundle_symbols

    selected: dict[str, str] = {}
    budget = _EARLIER_SLICE_BUDGET_CHARS
    contract_items: list[tuple[str, str]] = []
    helper_items: list[tuple[str, str]] = []
    impl_items: list[dict[str, str]] = []
    for path, content in files.items():
        if path in exclude:
            continue
        low = "/" + path.lower().replace("\\", "/").lstrip("/")
        if any(hint in low for hint in _CONTRACT_FILE_HINTS):
            contract_items.append((path, content))
        elif len(content) <= 2_500:
            helper_items.append((path, content))
        else:
            impl_items.append({"path": path, "content": content})

    for path, content in (*contract_items, *helper_items):
        if budget <= 0:
            break
        excerpt = content[: min(_EARLIER_SLICE_FILE_MAX_CHARS, budget)]
        selected[path] = excerpt
        budget -= len(excerpt)

    if impl_items and budget > 400:
        bundle = serialize_file_tree(impl_items)
        sym_summary = summarize_bundle_symbols(bundle, max_chars=min(12_000, budget))
        if sym_summary:
            selected["__earlier_slices_symbol_index__"] = sym_summary
    return selected


async def _build_single_shot_codegen_context(
    *,
    pb: Any,
    mission: Any,
    mission_id: str,
    metadata: dict[str, Any],
    settings: Any,
    mission_contract: dict[str, Any],
    normalized_plan: dict[str, Any],
    specialist_agent_id: str,
    target_lang: str,
    port_source_logicnodes: Any,
) -> dict[str, Any]:
    from ..context_pack import build_specialist_context_pack
    from ..workspace import workspace_from_mission_metadata

    codegen_context: dict[str, Any] = {
        **_mission_context(mission, metadata),
        "feature_contract": metadata.get("feature_contract"),
        "mission_contract": mission_contract,
        "specialist_plan": normalized_plan,
    }
    if port_source_logicnodes:
        codegen_context["port_source_logicnodes"] = port_source_logicnodes
        codegen_context["port_source_language"] = metadata.get("port_source_language", "")
        codegen_context["port_target_language"] = metadata.get("port_target_language", "")
    source_bundle = metadata.get("source_code")
    if isinstance(source_bundle, str) and source_bundle.strip():
        codegen_context["imported_source_code"] = source_bundle
    aim = metadata.get("application_intelligence_map")
    aim_summary = pb._aim_prompt_summary(metadata)
    if aim_summary:
        codegen_context["application_intelligence_map"] = aim_summary

    bound_ws = await asyncio.to_thread(
        workspace_from_mission_metadata,
        metadata,
        settings=settings,
    )
    active_slice = (
        metadata.get("active_slice")
        if isinstance(metadata.get("active_slice"), dict)
        else None
    )
    if bound_ws is not None or (isinstance(source_bundle, str) and source_bundle.strip()):
        codegen_context["context_pack"] = await asyncio.to_thread(
            build_specialist_context_pack,
            ws=bound_ws,
            source_code=str(source_bundle or ""),
            slice_spec=active_slice,
            aim=aim if isinstance(aim, dict) else None,
            query=str(getattr(mission, "prompt", "") or getattr(mission, "title", "") or ""),
        )

    knowledge_context = await pb._knowledge_context_for(
        settings=settings,
        mission=mission,
        mission_id=mission_id,
        target_lang=target_lang,
    )
    if knowledge_context:
        codegen_context["knowledge_context"] = knowledge_context
    single_pack_block, single_playbook_ids = await pb._knowledge_pack_block_for(
        mission=mission,
        metadata=metadata,
        target_lang=target_lang,
        specialist_agent_id=specialist_agent_id,
    )
    if single_pack_block:
        codegen_context["knowledge_pack_block"] = single_pack_block
        metadata["knowledge_context_playbooks"] = single_playbook_ids
    for key in ("visual_design_brief", "audio_design_brief", "specialty_briefs", "pod_e_analysis"):
        if isinstance(metadata.get(key), dict):
            codegen_context[key] = metadata[key]
    return codegen_context


async def _maybe_refine_with_specialist_harness(
    *,
    mission: Any,
    mission_id: str,
    metadata: dict[str, Any],
    settings: Any,
    mission_contract: dict[str, Any],
    normalized_plan: dict[str, Any],
    specialist_agent_id: str,
    target_lang: str,
    generated_output: dict[str, Any],
) -> dict[str, Any]:
    from ..agent_harness import is_role_harness_enabled, run_activation
    from ..llm_delegation.config import current_vault_secrets
    from ..workspace import workspace_from_mission_metadata

    if not is_role_harness_enabled(settings, "specialist", specialist_agent_id, metadata):
        return generated_output
    ws = await asyncio.to_thread(workspace_from_mission_metadata, metadata, settings=settings)
    active_slice = metadata.get("active_slice")
    raw_slice_files = (
        active_slice.get("files")
        if isinstance(active_slice, dict) and isinstance(active_slice.get("files"), list)
        else (normalized_plan.get("deliverables") if isinstance(normalized_plan, dict) else None)
    )
    resolved_slice_files = (
        [str(f).strip() for f in raw_slice_files if str(f or "").strip()]
        if isinstance(raw_slice_files, list)
        else None
    ) or None
    raw_vault = current_vault_secrets.get()
    vault_secrets = dict(raw_vault) if isinstance(raw_vault, dict) and raw_vault else None
    harness_result = await run_activation(
        role="specialist",
        agent_id=specialist_agent_id,
        stage="specialist_harness",
        goal=(
            f"Inspect, verify, and refine generated deliverables for mission {mission_id} "
            f"against the SOW and existing repository."
        ),
        context_pack={
            "mission_contract": mission_contract,
            "specialist_plan": normalized_plan,
        },
        workspace=ws,
        settings=settings,
        mission_id=mission_id,
        mission_metadata=metadata,
        data_classification=_resolve_data_classification(mission, metadata),
        target_language=target_lang,
        slice_files=resolved_slice_files,
        vault_secrets=vault_secrets,
    )
    if ws is not None and harness_result.modified_files:
        updated_bundle = await asyncio.to_thread(ws.build_source_bundle_excerpt)
        if updated_bundle:
            updated_output = {
                **generated_output,
                "code": updated_bundle,
                "code_length_chars": len(updated_bundle),
                "harness_status": harness_result.status,
            }
            metadata["generated_output"] = updated_output
            return updated_output
    return generated_output


async def _execute_single_shot_specialist_codegen(
    *,
    mission: Any,
    mission_id: str,
    metadata: dict[str, Any],
    settings: Any,
    mission_contract: dict[str, Any],
    normalized_plan: dict[str, Any],
    specialist_agent_id: str,
    target_lang: str,
    port_source_logicnodes: Any,
) -> dict[str, Any]:
    """Run single-shot specialist codegen plus optional multi-turn AgentHarness refinement."""
    from ..workspace import sync_generated_output_to_workspace

    pb = _pb()
    codegen_context = await _build_single_shot_codegen_context(
        pb=pb,
        mission=mission,
        mission_id=mission_id,
        metadata=metadata,
        settings=settings,
        mission_contract=mission_contract,
        normalized_plan=normalized_plan,
        specialist_agent_id=specialist_agent_id,
        target_lang=target_lang,
        port_source_logicnodes=port_source_logicnodes,
    )
    raw_output = await pb._pkg().generate_code_from_contract(
        mission_context=codegen_context,
        specialist_agent_id=specialist_agent_id,
        mission_contract=mission_contract,
        logicnodes=list(port_source_logicnodes) if port_source_logicnodes else [],
        target_language=target_lang,
    )
    generated_output: dict[str, Any] = dict(raw_output) if isinstance(raw_output, dict) else {}
    metadata["generated_output"] = generated_output

    await asyncio.to_thread(
        sync_generated_output_to_workspace,
        mission_id,
        metadata,
        generated_output,
        commit_message=f"mission {mission_id}: specialist codegen",
        settings=settings,
    )

    return await _maybe_refine_with_specialist_harness(
        mission=mission,
        mission_id=mission_id,
        metadata=metadata,
        settings=settings,
        mission_contract=mission_contract,
        normalized_plan=normalized_plan,
        specialist_agent_id=specialist_agent_id,
        target_lang=target_lang,
        generated_output=generated_output,
    )


async def _record_specialist_generation_outcome(
    *,
    mission: Any,
    mission_id: str,
    metadata: dict[str, Any],
    settings: Any,
    generated_output: dict[str, Any],
    specialist_agent_id: str,
    pod_manager_agent_id: str,
    target_lang: str,
    port_source_logicnodes: Any,
) -> None:
    """Record fallback degradation, Beta emission, chain events, and PORT completion."""
    from ..settings import resolve_mission_fallback_policy
    from .phases_runtime import _send_beta_production_result  # noqa: PLC0415

    pb = _pb()
    gen_source = str(generated_output.get("source") or "").strip().lower()
    if gen_source == "fallback":
        raw_policy = metadata.get("fallback_policy")
        if not isinstance(raw_policy, str) or not raw_policy.strip():
            settings_policy = getattr(settings, "mission_fallback_policy", "auto")
            raw_policy = settings_policy if isinstance(settings_policy, str) else "auto"
        raw_env = getattr(settings, "environment", "development")
        env_name = raw_env if isinstance(raw_env, str) else "development"
        policy = resolve_mission_fallback_policy(raw_policy, environment=env_name)
        reason = str(generated_output.get("fallback_reason") or "specialist_codegen_fallback")
        metadata["generation_degraded"] = True
        metadata["generation_degraded_reason"] = reason
        metadata["generation_fallback_policy"] = policy
        if policy == "block":
            metadata["generation_degraded_blocked"] = True
        degraded_details = {
            "source": gen_source,
            "policy": policy,
            "blocked": policy == "block",
            "reason": reason,
        }
        append_chain_event(
            metadata,
            event_type="MISSION_GENERATION_DEGRADED",
            agent_id=specialist_agent_id,
            details=degraded_details,
        )
        await asyncio.to_thread(
            pb._pkg().storage.insert_mission_event,
            settings,
            mission.mission_id,
            mission.state,
            mission.state,
            "MISSION_GENERATION_DEGRADED",
        )
        record_agent_activation(
            metadata,
            agent_id=specialist_agent_id,
            stage="specialist_codegen_degraded",
            status="blocked" if policy == "block" else "degraded",
            event_type="MISSION_GENERATION_DEGRADED",
            provider=str(generated_output.get("provider"))
            if generated_output.get("provider")
            else None,
            model=str(generated_output.get("model"))
            if generated_output.get("model")
            else None,
            source=gen_source,
            details=degraded_details,
        )

    await _send_beta_production_result(
        settings=settings,
        mission_id=mission_id,
        specialist_agent_id=generated_output.get("specialist_agent_id", specialist_agent_id),
        pod_manager_agent_id=pod_manager_agent_id,
        logicnode_id=f"ln-{mission_id}-specialist",
        confidence_score=0.0,
        source_language=str(generated_output.get("language") or target_lang),
    )
    code_length_chars = int(
        generated_output.get("code_length_chars")
        or len(str(generated_output.get("generated_code") or generated_output.get("code") or ""))
    )
    generated_output_details = {
        "source": generated_output.get("source"),
        "filename": generated_output.get("filename"),
        "language": generated_output.get("language"),
        "code_length_chars": code_length_chars,
        "model_provider": generated_output.get("model_provider"),
        "model": generated_output.get("model"),
    }
    if not _restate_chain_event(
        metadata,
        event_type="GENERATED_OUTPUT_CREATED",
        agent_id=specialist_agent_id,
        details=generated_output_details,
    ):
        append_chain_event(
            metadata,
            event_type="GENERATED_OUTPUT_CREATED",
            agent_id=specialist_agent_id,
            details=generated_output_details,
        )
    if port_source_logicnodes and not _chain_event_exists(
        metadata, "MISSION_PORT_GENERATION_COMPLETE"
    ):
        append_chain_event(
            metadata,
            event_type="MISSION_PORT_GENERATION_COMPLETE",
            agent_id=specialist_agent_id,
            details={
                "target_language": metadata.get("port_target_language", ""),
                "source_logicnode_count": len(port_source_logicnodes),
                "filename": generated_output.get("filename"),
                "source": generated_output.get("source"),
            },
        )


def _generated_code_text(generated_output: dict[str, Any]) -> str:
    return str(
        generated_output.get("code") or generated_output.get("generated_code") or ""
    ).strip()


async def _fail_mission_without_code(
    *,
    app: Any,
    settings: Any,
    validator: Any,
    emit_state_event_fn: Any,
    mission: Any,
    mission_id: str,
    metadata: dict[str, Any],
    generated_output: dict[str, Any],
    specialist_agent_id: str,
) -> bool:
    """Fail a mission whose code generation produced nothing."""
    pb = _pb()
    failed_slice = generated_output.get("failed_slice_id")
    reason = (
        f"Code generation returned no files for slice {failed_slice}"
        if failed_slice
        else "Code generation returned no code"
    )
    hint = (
        "Usually the model did not finish within LLM_CODEGEN_TIMEOUT_SECONDS; the "
        "orchestrator log names the timeout. Relaunch, or split the SOW into "
        "smaller slices."
    )
    from ..llm_cost_ledger import get_mission_spend_cap_block
    from ..llm_delegation.health import quota_exhausted_providers

    spend_block = get_mission_spend_cap_block(mission_id)
    exhausted = quota_exhausted_providers()
    if spend_block is not None:
        cap_val = spend_block.get("cap_usd")
        actual_val = spend_block.get("actual_usd")
        proj_val = spend_block.get("projected_usd")
        if isinstance(actual_val, (int, float)) and isinstance(cap_val, (int, float)):
            proj_part = (
                f", ${float(proj_val):.4f} projected"
                if isinstance(proj_val, (int, float))
                else ""
            )
            reason = (
                f"{reason}: mission spend cap exceeded "
                f"(${float(actual_val):.4f} spent{proj_part} vs ${float(cap_val):.4f} cap)"
            )
        else:
            reason = f"{reason}: mission spend cap exceeded (spend_cap_exceeded)"
        hint = (
            "Raise spend_cap_usd or approve continuing spend "
            "(POST /missions/{id}/continue-spend or CostPanel Continue), then relaunch."
        )
        metadata["spend_cap_hit"] = True
        metadata["spend_cap"] = {
            "state": "pause",
            "policy": str(spend_block.get("policy") or "pause"),
            "cap_usd": cap_val,
            "actual_usd": actual_val,
            "projected_usd": proj_val,
            "operator_override": False,
        }
    elif exhausted:
        reason = (
            f"{reason}: the LLM provider account is out of quota ("
            + "; ".join(f"{name}: {detail}" for name, detail in sorted(exhausted.items()))
            + ")"
        )
        hint = (
            "Raise the provider account's spend cap or add credit (for Gemini, the "
            "project spend cap in Google AI Studio), or configure another provider, "
            "then relaunch."
        )
    details = {
        "stage": "specialist_codegen",
        "reason": reason,
        "source": generated_output.get("source"),
        "model": generated_output.get("model"),
        "failed_slice_id": failed_slice,
        "hint": hint,
    }
    if spend_block is not None:
        details["gate"] = "spend_cap"
        details["spend_cap_exceeded"] = spend_block
    if exhausted:
        details["provider_quota_exhausted"] = exhausted
    append_chain_event(
        metadata,
        event_type="MISSION_FAILED",
        agent_id=specialist_agent_id,
        details=details,
    )
    metadata["failure_reason"] = reason
    await asyncio.to_thread(
        pb._pkg().storage.update_mission_metadata, settings, mission_id, metadata
    )
    record = await asyncio.to_thread(
        pb._pkg().storage.transition_mission_state,
        settings,
        mission_id,
        MissionState.specialist_assigned,
        MissionState.failed,
        "MISSION_FAILED",
    )
    LOGGER.error("v2: mission %s failed: %s", mission_id, reason)
    redis_client = getattr(app.state, "redis", None)
    if record is not None and bool(getattr(app.state, "redis_ready", False)) and redis_client:
        try:
            await emit_state_event_fn(
                settings=settings,
                validator=validator,
                redis_client=redis_client,
                mission=record,
                event_type="MISSION_FAILED",
            )
        except Exception as exc:  # noqa: BLE001 - state already persisted
            LOGGER.warning(
                "v2: failed to emit MISSION_FAILED for %s: %s", mission_id, type(exc).__name__
            )
    return False

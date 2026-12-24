from __future__ import annotations

import asyncio
import importlib
import logging
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .. import build_artifacts as build_artifact_support
from .. import knowledge_lake
from ..agent_scaling import (
    compute_scaling_decision,
    embed_scaling_decision,
    is_scalable_agent,
)
from ..llm_delegation import (
    generate_pod_audit_verdict,
)
from ..mission_flow import (
    CEO_AGENT_ID,
    POD_MANAGER_BY_LANGUAGE,
    append_chain_event,
    normalize_language,
    resolve_pod_manager_agent_id,
    resolve_specialist_agent_id,
    with_chain_defaults,
)
from ..models import MissionState
from ..port_coordinator import run_port_extraction_phase
from ..protocol_bus_emissions import EMISSION_KEY, PBLA_POD_AUDIT_TELEMETRY
from ..storage_core import PodAssignmentConflictError
from .base import (
    _chain_event_exists,
    _mission_context,
    _pod_key_for_manager,
    _record_artifact,
    _restate_chain_event,
    _scaling_workload_items,
    _setting_bool,
    _setting_int,
    _validate_agent_id,
    record_agent_activation,
)
from .phases_intake import _persist_metadata

LOGGER = logging.getLogger(__name__)

def _pkg() -> Any:
    """Return the public ``mission_flow_v2`` package module.

    Dependencies that tests patch on the package namespace (``storage``,
    ``record_audit_event``, ``generate_aim`` and the LLM ``generate_*``
    helpers) are resolved through this accessor so that
    ``unittest.mock.patch('orchestrator.mission_flow_v2.<name>')`` keeps
    reaching the live call sites after the monolith was split into this
    package (issue #186).
    """
    return importlib.import_module(__package__)


def _language_pod_manager_agent_id(requested_target_language: Any) -> str | None:
    """Return the registry pod manager for a *known* language, else ``None``.

    ``resolve_pod_manager_agent_id`` falls back to Pod A for anything it does not
    recognise, which makes it useless as a routing *check*: an unset or unknown
    language would look like a legitimate Pod A mission and would "correct"
    every CEO choice back to Pod A.  Returning ``None`` instead lets callers
    leave the CEO's judgement alone when the registry has no opinion.
    """
    return POD_MANAGER_BY_LANGUAGE.get(normalize_language(requested_target_language))


async def _persist_pod_assignment_record(
    *,
    app: Any,
    settings: Any,
    mission: Any,
    mission_id: str,
    pod_manager_agent_id: str,
    specialist_agent_id: str,
) -> dict[str, Any] | None:
    """Record the pod this mission was routed to, alongside the chain event.

    ``MISSION_POD_MANAGER_ASSIGNED`` asserts that a pod manager was assigned, so
    the assignment must be queryable.  Historically the only writer of
    ``mission_pod_assignments`` was the pod worker, which writes when it *claims*
    execution -- a different fact, and one that never happens for missions no
    worker picks up (a BUILD_NEW mission with no source to extract, or one whose
    language and routed agent send it past every worker's filters).  Those
    missions reached VERIFIED with the event emitted and a 404 on the record.

    The row is written as *provisional*: a worker claim supersedes it, and it can
    never overwrite a claim.  Failure is logged, never fatal -- this is a
    reporting record and mission progression must not hinge on it.
    """
    pod_name = _pod_key_for_manager(pod_manager_agent_id)
    details = {
        "assigned_by": "orchestrator",
        "pod_name": pod_name,
        "agent_id": pod_manager_agent_id,
        "specialist_agent_id": specialist_agent_id,
        "requested_target_language": mission.requested_target_language or "",
        "reason": "delegation-routing",
    }
    try:
        record = await asyncio.to_thread(
            _pkg().storage.upsert_pod_assignment,
            settings,
            mission_id,
            pod_name,
            details,
            datetime.now(UTC).isoformat(),
            provisional=True,
        )
    except PodAssignmentConflictError as exc:
        # A pod worker already claimed this mission -- its record is the
        # authoritative one and must not be downgraded to provisional.
        LOGGER.info(
            "v2: mission %s already claimed by pod %s; keeping the worker assignment",
            mission_id,
            (exc.existing_assignment or {}).get("pod_name"),
        )
        return None
    except Exception as exc:
        LOGGER.warning(
            "v2: failed to record pod assignment for mission %s: %s",
            mission_id,
            type(exc).__name__,
        )
        return None

    await _pkg().record_audit_event(
        app,
        mission_id=mission_id,
        mission=mission,
        agent_id=pod_manager_agent_id,
        service_name="orchestrator",
        event_type="MISSION_POD_ASSIGNMENT_WRITTEN",
        object_type="pod_assignment",
        object_id=pod_name,
        payload_summary=dict(details),
        content_hash_source=details,
    )
    return record


async def _prepare_pod_assignment(
    *,
    app: Any,
    settings: Any,
    validator: Any,
    emit_state_event_fn: Any,
    mission_id: str,
) -> bool:
    mission = await asyncio.to_thread(_pkg().storage.fetch_mission, settings, mission_id)
    if mission is None:
        return False

    metadata = with_chain_defaults(mission.metadata, mission.requested_target_language)
    ceo_delegation = (
        metadata.get("ceo_delegation") if isinstance(metadata.get("ceo_delegation"), dict) else {}
    )
    pod_manager_agent_id = _validate_agent_id(
        ceo_delegation.get("pod_manager_agent_id"),
        fallback=resolve_pod_manager_agent_id(mission.requested_target_language),
    )

    # The CEO's delegation prompt is constrained to "one of the four pod
    # managers" but not to the one that owns the mission's language, so it can
    # route a Python mission to the Pod C manager.  Nothing downstream reconciles
    # that: pod workers filter on language *and* (in the dedicated topology) on
    # bound agent id, so a cross-pod choice makes the mission invisible to every
    # worker -- Pod A rejects the agent, Pod C rejects the language, and neither
    # logs an error.  Prefer the registry when it has an opinion, and record the
    # correction rather than silently discarding the CEO's answer.
    language_pod_manager_agent_id = _language_pod_manager_agent_id(
        mission.requested_target_language
    )
    routing_correction: dict[str, Any] | None = None
    if (
        language_pod_manager_agent_id is not None
        and pod_manager_agent_id != language_pod_manager_agent_id
    ):
        routing_correction = {
            "delegated_pod_manager_agent_id": pod_manager_agent_id,
            "corrected_pod_manager_agent_id": language_pod_manager_agent_id,
            "requested_target_language": mission.requested_target_language or "",
            "reason": "delegated-pod-manager-does-not-own-target-language",
            "corrected_at": datetime.now(UTC).isoformat(),
        }
        LOGGER.warning(
            "v2: mission %s delegated to %s but %s owns language %r; using %s",
            mission_id,
            pod_manager_agent_id,
            language_pod_manager_agent_id,
            mission.requested_target_language,
            language_pod_manager_agent_id,
        )
        pod_manager_agent_id = language_pod_manager_agent_id
        metadata["pod_manager_routing_correction"] = routing_correction

    default_specialist_agent_id = _validate_agent_id(
        ceo_delegation.get("specialist_agent_id"),
        fallback=resolve_specialist_agent_id(mission.requested_target_language),
    )

    _build_tier = str(metadata.get("build_tier") or "full_v1").strip().lower()
    _clusters_raw = metadata.get("logic_clusters")
    _cluster_count = (
        len(_clusters_raw.get("clusters") or [])
        if isinstance(_clusters_raw, dict)
        else 0
    )
    if (
        _build_tier == "prototype_mvp"
        and bool(metadata.get("build_tier_explicit"))
        and _cluster_count <= 1
    ):
        pod_manager_delegation = {
            "pod_manager_agent_id": pod_manager_agent_id,
            "specialist_agent_id": default_specialist_agent_id,
            "rationale": "Deterministic prototype_mvp single-slice fast-path.",
            "source": "deterministic_fast_path",
            "model_provider": "deterministic",
            "model": "none",
        }
    else:
        pod_manager_delegation = await _pkg().generate_pod_manager_delegation(
            mission_context={
                **_mission_context(mission, metadata),
                "mission_type": metadata.get("mission_type"),
                "sow_approved": bool(metadata.get("sow_approved")),
                "feature_contract": metadata.get("feature_contract"),
                "ceo_delegation": ceo_delegation,
                "logic_clusters": metadata.get("logic_clusters"),
            },
            requested_target_language=mission.requested_target_language,
            pod_manager_agent_id=pod_manager_agent_id,
            default_specialist_agent_id=default_specialist_agent_id,
        )
    specialist_agent_id = _validate_agent_id(
        pod_manager_delegation.get("specialist_agent_id"),
        fallback=default_specialist_agent_id,
    )
    normalized = dict(pod_manager_delegation)
    normalized["pod_manager_agent_id"] = pod_manager_agent_id
    normalized["specialist_agent_id"] = specialist_agent_id
    # Attach Wave-0 DAG/disjoint-file summary when multi-slice plan is present.
    _planned_slices = (
        metadata.get("execution_plan", {}).get("slices")
        if isinstance(metadata.get("execution_plan"), dict)
        else metadata.get("slices")
    )
    if isinstance(_planned_slices, list) and _planned_slices:
        try:
            from ..sliced_execution import group_slices_into_waves

            _waves = group_slices_into_waves(
                [s for s in _planned_slices if isinstance(s, dict)]
            )
            normalized["wave_plan_summary"] = {
                "total_slices": len(_planned_slices),
                "total_waves": len(_waves),
                "max_wave_width": max((len(w) for w in _waves), default=0),
            }
        except Exception:  # noqa: BLE001
            pass

    metadata["pod_manager_delegation"] = normalized
    metadata["assigned_pod_manager_agent_id"] = pod_manager_agent_id
    metadata["assigned_specialist_agent_id"] = specialist_agent_id
    metadata["selected_agent_id"] = pod_manager_agent_id
    metadata["agent_id"] = pod_manager_agent_id

    assignment_record = await _persist_pod_assignment_record(
        app=app,
        settings=settings,
        mission=mission,
        mission_id=mission_id,
        pod_manager_agent_id=pod_manager_agent_id,
        specialist_agent_id=specialist_agent_id,
    )

    assignment_details = {
        "specialist_agent_id": specialist_agent_id,
        "source": normalized.get("source"),
        "llm_route": normalized.get("llm_route"),
        "model_provider": normalized.get("model_provider"),
        "model": normalized.get("model"),
        "pod_name": _pod_key_for_manager(pod_manager_agent_id),
        "pod_assignment_recorded": assignment_record is not None,
        **({"routing_correction": routing_correction} if routing_correction else {}),
    }

    if not _chain_event_exists(metadata, "MISSION_POD_MANAGER_ASSIGNED"):
        append_chain_event(
            metadata,
            event_type="MISSION_POD_MANAGER_ASSIGNED",
            agent_id=pod_manager_agent_id,
            details=dict(assignment_details),
        )
    _record_artifact(
        metadata,
        stage="pod_assigned",
        event_type="MISSION_POD_MANAGER_ASSIGNED",
        agent_id=pod_manager_agent_id,
        details=dict(assignment_details),
    )
    await _pkg().record_audit_event(
        app,
        mission_id=mission_id,
        mission=mission,
        agent_id=pod_manager_agent_id,
        service_name="orchestrator",
        event_type="AGENT_DELEGATION_PLANNED",
        object_type="delegation",
        object_id="pod_manager",
        tool_name="llm_delegation",
        payload_summary={
            "source": normalized.get("source"),
            "llm_route": normalized.get("llm_route"),
            "model_provider": normalized.get("model_provider"),
            "model": normalized.get("model"),
            "pod_manager_agent_id": pod_manager_agent_id,
            "specialist_agent_id": specialist_agent_id,
        },
        content_hash_source=normalized,
    )

    # Emit a Protocol Alpha (directive) message for the CEO → Pod Manager
    # delegation. Fire-and-forget — a bus outage must never block mission flow.
    await _send_alpha_delegation_directive(
        settings=settings,
        mission_id=mission_id,
        pod_manager_agent_id=pod_manager_agent_id,
        specialist_agent_id=specialist_agent_id,
        requested_target_language=mission.requested_target_language,
    )

    return (
        await _persist_metadata(
            app=app,
            settings=settings,
            validator=validator,
            emit_state_event_fn=emit_state_event_fn,
            mission_id=mission_id,
            metadata=metadata,
        )
        is not None
    )


async def _send_alpha_delegation_directive(
    *,
    settings: Any,
    mission_id: str,
    pod_manager_agent_id: str,
    specialist_agent_id: str,
    requested_target_language: str | None,
) -> None:
    """Broadcast the CEO → Pod Manager assignment as a Protocol Alpha directive.

    Non-blocking: the bus call runs in a thread and any failure is swallowed by
    the producer (it logs and returns False) so mission progression is unaffected.
    """
    from ..protocol_bus_producer import send_alpha_directive  # noqa: PLC0415

    try:
        await asyncio.to_thread(
            send_alpha_directive,
            settings=settings,
            sender=CEO_AGENT_ID,
            recipient=pod_manager_agent_id,
            target_pod=_pod_key_for_manager(pod_manager_agent_id),
            directive_type="pod_manager_delegation",
            directive={
                "mission_id": mission_id,
                "pod_manager_agent_id": pod_manager_agent_id,
                "specialist_agent_id": specialist_agent_id,
                "requested_target_language": requested_target_language,
            },
            correlation_id=f"alpha-{mission_id}-{pod_manager_agent_id}",
        )
    except Exception:
        # Defensive: send_alpha_directive already swallows its own errors, but
        # the thread dispatch itself must never bubble into mission flow.
        LOGGER.warning(
            "Alpha directive dispatch failed for mission %s (non-blocking)",
            mission_id,
        )


def _map_verdict_to_audit_result(verdict: Any) -> str:
    """Map the pod audit verdict vocabulary onto ``DeltaPayload.audit_result``.

    ``audit_result`` is a strict ``Literal["pass", "fail", "warning"]``. The pod
    audit verdict produced by ``generate_pod_audit_verdict`` is one of
    ``{"PASS", "FAIL", "WARN"}``; lower-casing first makes PASS->pass, FAIL->fail,
    WARN->warning. The fallthrough is a defensive default if the audit vocabulary
    is ever extended.
    """
    value = str(verdict or "").strip().lower()
    if value in ("pass", "passed", "approved", "verified"):
        return "pass"
    if value in ("fail", "failed", "rejected"):
        return "fail"
    return "warning"


async def _send_delta_audit_verdict(
    *,
    settings: Any,
    mission_id: str,
    pod_name: str,
    pod_manager_agent_id: str,
    pod_audit: dict[str, Any],
) -> None:
    """Broadcast the pod audit verdict as a Protocol Delta message (PBLA-01).

    Non-blocking: failures are swallowed by the producer and by this wrapper so
    mission progression is never affected by a bus outage. Stamps the PBLA
    telemetry discriminator (``protocol_bus_emissions``) so a future EDCP Delta
    consumer can filter this shadow traffic from load-bearing verified /
    correction replies on the shared broadcast channel.
    """
    from ..protocol_bus_producer import send_delta_audit  # noqa: PLC0415

    try:
        await asyncio.to_thread(
            send_delta_audit,
            settings=settings,
            sender=pod_audit.get("agent_id", pod_manager_agent_id),
            recipient="broadcast",
            audit_result=_map_verdict_to_audit_result(pod_audit.get("verdict")),
            verification_method=str(pod_audit.get("source", "pod_audit")),
            tolerance_score=float(pod_audit.get("quality_score") or 0.0),
            findings={
                EMISSION_KEY: PBLA_POD_AUDIT_TELEMETRY,
                "mission_id": mission_id,
                "pod": pod_name,
                "verdict": pod_audit.get("verdict"),
            },
            correlation_id=f"delta-{mission_id}-{pod_name}",
        )
    except Exception:
        LOGGER.warning(
            "Delta audit dispatch failed for mission %s pod %s (non-blocking)",
            mission_id,
            pod_name,
        )


async def _prepare_specialist_assignment(
    *,
    app: Any,
    settings: Any,
    validator: Any,
    emit_state_event_fn: Any,
    mission_id: str,
) -> bool:
    mission = await asyncio.to_thread(_pkg().storage.fetch_mission, settings, mission_id)
    if mission is None:
        return False

    metadata = with_chain_defaults(mission.metadata, mission.requested_target_language)
    pod_manager_agent_id = _validate_agent_id(
        metadata.get("assigned_pod_manager_agent_id"),
        fallback=resolve_pod_manager_agent_id(mission.requested_target_language),
    )
    specialist_agent_id = _validate_agent_id(
        metadata.get("assigned_specialist_agent_id"),
        fallback=resolve_specialist_agent_id(mission.requested_target_language),
    )

    metadata["assigned_pod_manager_agent_id"] = pod_manager_agent_id
    metadata["assigned_specialist_agent_id"] = specialist_agent_id
    metadata["selected_agent_id"] = specialist_agent_id
    metadata["agent_id"] = specialist_agent_id

    if not _chain_event_exists(metadata, "MISSION_SPECIALIST_ASSIGNED"):
        append_chain_event(
            metadata,
            event_type="MISSION_SPECIALIST_ASSIGNED",
            agent_id=specialist_agent_id,
            details={"pod_manager_agent_id": pod_manager_agent_id},
        )
    _record_artifact(
        metadata,
        stage="specialist_assigned",
        event_type="MISSION_SPECIALIST_ASSIGNED",
        agent_id=specialist_agent_id,
        details={"pod_manager_agent_id": pod_manager_agent_id},
    )
    return (
        await _persist_metadata(
            app=app,
            settings=settings,
            validator=validator,
            emit_state_event_fn=emit_state_event_fn,
            mission_id=mission_id,
            metadata=metadata,
        )
        is not None
    )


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

# Conventional single-file entry point per routed language, used only when the
# model returns un-bundled code and the slice names no files. Defaulting every
# language to ``main.py`` made a Go/Rust/Java slice commit Python-named source,
# so the sandbox build found no sources and the slice was reported REGRESSED.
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


def _default_entry_filename(language: str) -> str:
    """Return the conventional entry file for *language* (``main.txt`` if unknown)."""
    return _DEFAULT_ENTRY_FILENAME.get(str(language or "").strip().lower(), "main.txt")


def _aim_prompt_summary(metadata: dict[str, Any]) -> dict[str, Any] | None:
    """Return the prompt-safe subset of the Application Intelligence Map, if any."""
    aim = metadata.get("application_intelligence_map")
    if not isinstance(aim, dict) or not aim:
        return None
    return {key: aim.get(key) for key in _AIM_PROMPT_KEYS if key in aim}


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
    """Assemble snapshot-pinned Knowledge Lake playbooks for specialist codegen."""
    import re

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
            top_k=top_k,
        )
    except Exception as exc:  # noqa: BLE001
        LOGGER.debug("knowledge_pack_block_for skipped: %s", exc)
        return "", []
    if not snap_id and ctx.get("snapshot_id"):
        metadata["knowledge_snapshot"] = {
            "snapshot_id": ctx.get("snapshot_id"),
            "pack_revisions": ctx.get("pack_revisions") or {},
            "selected_ids": [s["id"] for s in (ctx.get("selected") or []) if isinstance(s, dict) and s.get("id")],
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
    knowledge_context = await asyncio.to_thread(
        knowledge_lake.get_language_context,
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
    """Earlier slices' context: full bounded source for contracts/configs, compact symbol summaries for implementations.

    Iterates contract files FIRST (including directory matches like ``src/types/*.ts``)
    so downstream slices always receive authoritative type definitions verbatim, then
    small helper files, then summarizes remaining implementation files.
    """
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


async def _execute_sliced_specialist_codegen(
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
) -> tuple[dict[str, Any] | None, bool]:
    """Run topological sliced execution; returns ``(generated_output, paused_or_regressed)``."""
    from ..context_pack import parse_file_bundle
    from ..sliced_execution import execute_mission_slices
    from ..workspace import ensure_mission_workspace

    # A greenfield build delivers exactly what its slices wrote; a brownfield
    # one delivers the edited repository.
    greenfield = not (
        str(metadata.get("source_code") or "").strip()
        or metadata.get("repo_import")
        or metadata.get("recovered_prior_workspace")
    )
    # Every slice commits into this workspace -- an empty one for a greenfield
    # build -- so the slices are recorded and the tree is exported whole.
    bound_ws = await asyncio.to_thread(
        ensure_mission_workspace,
        mission_id,
        metadata,
        settings=settings,
    )
    last_slice_output: dict[str, Any] = {}
    # Every file every slice produced, in slice order. Dungeon Chomp
    # (2026-11-30) once shipped only the last slice's files (js/game.js +
    # README.md) and lost index.html, styles.css and three scripts.
    all_slice_files: dict[str, str] = {}
    # Grounding shared with single-shot codegen. Looked up once, not per slice.
    # The whole imported source bundle is deliberately *not* added here: each
    # slice's context_pack already carries its target files untruncated plus
    # 1-hop signatures, and repeating the full repo in every slice prompt would
    # undo the point of slicing a large repository.
    aim_summary = _aim_prompt_summary(metadata)
    knowledge_context = await _knowledge_context_for(
        settings=settings,
        mission=mission,
        mission_id=mission_id,
        target_lang=target_lang,
    )
    knowledge_pack_block, selected_playbook_ids = await _knowledge_pack_block_for(
        mission=mission,
        metadata=metadata,
        target_lang=target_lang,
        specialist_agent_id=specialist_agent_id,
    )
    if selected_playbook_ids:
        metadata["knowledge_context_playbooks"] = selected_playbook_ids
    from ..llm_delegation.config import select_adaptive_thinking_level as _select_mission_thinking

    _planned_deliverables = (
        [str(f) for f in (normalized_plan.get("deliverables") or []) if str(f).strip()]
        if isinstance(normalized_plan, dict)
        else []
    )
    mission_codegen_thinking_level = _select_mission_thinking(
        _planned_deliverables, task_kind="codegen"
    )

    async def _persist_live_execution(
        *,
        slice_spec: dict[str, Any],
        files_total: int,
        files_completed: int,
        current_files: list[str],
        mode: str,
        active_workers: int,
        retry_count: int = 0,
        last_file: str | None = None,
        avg_s_per_file: float | None = None,
    ) -> None:
        from datetime import UTC, datetime

        remaining = max(0, files_total - files_completed)
        est_rem = int(round(remaining * avg_s_per_file / max(1, active_workers))) if avg_s_per_file else None
        metadata["live_execution"] = {
            "slice_id": str(slice_spec.get("id") or ""),
            "slice_title": str(slice_spec.get("title") or slice_spec.get("id") or ""),
            "files_total": files_total,
            "files_completed": files_completed,
            "files_remaining": remaining,
            "current_files": list(current_files)[:6],
            "mode": mode,
            "active_workers": max(1, int(active_workers)),
            "max_workers": max(1, min(6, int(getattr(settings, "max_parallel_slice_workers", 3) or 1))),
            "active_agents": [specialist_agent_id] * max(1, int(active_workers)),
            "retry_count": retry_count,
            "last_file_completed": last_file,
            "last_activity_at": datetime.now(UTC).isoformat(),
            "avg_seconds_per_file": round(avg_s_per_file, 1) if avg_s_per_file else None,
            "estimated_remaining_seconds": est_rem,
        }
        try:
            await asyncio.to_thread(
                _pkg().storage.merge_mission_metadata_fields,
                settings,
                mission_id,
                {
                    "live_execution": metadata["live_execution"],
                    **(
                        {"file_promotion_states": metadata["file_promotion_states"],
                         "file_promotion_summary": metadata["file_promotion_summary"]}
                        if "file_promotion_states" in metadata
                        else {}
                    ),
                },
            )
        except Exception as exc:  # noqa: BLE001
            LOGGER.debug("live_execution persist skipped for %s: %s", mission_id, exc)

    async def _generate_slice_files(
        slice_spec: dict[str, Any],
        context_pack: dict[str, Any],
        metadata: dict[str, Any],
        prior_files: dict[str, str] | None = None,
        task_kind: str = "codegen",
    ) -> tuple[dict[str, str], dict[str, Any]]:
        from ..llm_delegation.config import (
            current_phase_category,
            current_thinking_level,
            select_adaptive_thinking_level,
        )

        target_files = [str(f) for f in (slice_spec.get("files") or []) if str(f).strip()]
        normalized_kind = str(task_kind or "codegen").strip().lower()
        if normalized_kind in {"codegen", "retry"}:
            # Keep a consistent mission-level thinkingLevel across codegen and
            # retry slices to avoid per-slice oscillation (preserves Gemini 4
            # prompt cache stability). Explicit repair/qc_research still uses
            # adaptive high effort.
            thinking_level = mission_codegen_thinking_level
        else:
            thinking_level = select_adaptive_thinking_level(target_files, task_kind=task_kind)
        tok_think = current_thinking_level.set(thinking_level)
        tok_phase = current_phase_category.set(task_kind)
        try:
            _slice_ctx: dict[str, Any] = {
                **_mission_context(mission, metadata),
                "feature_contract": metadata.get("feature_contract"),
                "mission_contract": mission_contract,
                "specialist_plan": normalized_plan,
                "active_slice": slice_spec,
                "context_pack": context_pack,
            }
            _src_bundle = str(metadata.get("source_code") or "")
            if _src_bundle.strip() and len(_src_bundle) <= 32_000:
                # Compact/medium brownfield baseline fits in stable_repo_block
                # inside systemInstruction so every slice shares an identical
                # cacheable prefix above Gemini 4's 4,096-token floor.
                _slice_ctx["imported_source_code"] = _src_bundle
            if prior_files:
                # Files already written for this slice, so a per-file retry stays
                # consistent with them (names, globals, load order).
                _slice_ctx["slice_files_already_written"] = {
                    path: content[:12000] for path, content in prior_files.items()
                }
            if all_slice_files:
                # Compact symbol/export summaries for implementation files + bounded
                # contracts to avoid repeating full source trees on every call.
                _slice_ctx["files_from_earlier_slices"] = _earlier_slice_files_for_prompt(
                    all_slice_files, exclude=set(slice_spec.get("files") or [])
                )
            if aim_summary:
                _slice_ctx["application_intelligence_map"] = aim_summary
            if knowledge_context:
                _slice_ctx["knowledge_context"] = knowledge_context
            if knowledge_pack_block:
                _slice_ctx["knowledge_pack_block"] = knowledge_pack_block
            if port_source_logicnodes:
                _slice_ctx["port_source_logicnodes"] = port_source_logicnodes
                _slice_ctx["port_source_language"] = metadata.get("port_source_language", "")
                _slice_ctx["port_target_language"] = metadata.get("port_target_language", "")
            if isinstance(metadata.get("standards_dossier"), dict):
                _slice_ctx["standards_dossier"] = metadata["standards_dossier"]
            if isinstance(metadata.get("security_architecture_spec"), dict):
                _slice_ctx["security_architecture_spec"] = metadata["security_architecture_spec"]
            if isinstance(metadata.get("visual_design_brief"), dict):
                _slice_ctx["visual_design_brief"] = metadata["visual_design_brief"]
            if isinstance(metadata.get("audio_design_brief"), dict):
                _slice_ctx["audio_design_brief"] = metadata["audio_design_brief"]
            if isinstance(metadata.get("specialty_briefs"), dict):
                _slice_ctx["specialty_briefs"] = metadata["specialty_briefs"]
            if isinstance(metadata.get("pod_e_analysis"), dict):
                _slice_ctx["pod_e_analysis"] = metadata["pod_e_analysis"]
            out = await _pkg().generate_code_from_contract(
                mission_context=_slice_ctx,
                specialist_agent_id=specialist_agent_id,
                mission_contract=mission_contract,
                logicnodes=list(port_source_logicnodes) if port_source_logicnodes else [],
                target_language=target_lang,
            )
        finally:
            current_thinking_level.reset(tok_think)
            current_phase_category.reset(tok_phase)
        output = dict(out) if isinstance(out, dict) else {}
        code_text = str(output.get("code") or output.get("generated_code") or "")
        parsed_entries = parse_file_bundle(code_text) if code_text else []
        parsed: dict[str, str] = {}
        if isinstance(parsed_entries, dict):
            parsed = {str(k): str(v) for k, v in parsed_entries.items()}
        elif isinstance(parsed_entries, list):
            for entry in parsed_entries:
                if isinstance(entry, dict) and entry.get("path") and entry.get("content") is not None:
                    parsed[str(entry["path"])] = str(entry["content"])
        from ..workspace import _is_synthetic_generated_placeholder

        # Filter out synthetic root placeholders (e.g. ``generated.typescript``)
        # whenever slice targets are known or any real file was returned.
        slice_expected = [str(f) for f in (slice_spec.get("files") or []) if str(f).strip()]
        if parsed and (bool(slice_expected) or any(not _is_synthetic_generated_placeholder(p) for p in parsed)):
            parsed = {
                p: c for p, c in parsed.items() if not _is_synthetic_generated_placeholder(p)
            }
        # parse_file_bundle wraps header-less text as a single placeholder
        # "inline_source.txt" entry; committing that would put the slice's code
        # in a .txt file no toolchain builds. Treat it as un-bundled instead.
        if list(parsed) == ["inline_source.txt"]:
            parsed = {}
        if not parsed and code_text:
            if len(slice_expected) > 1:
                # Leave parsed empty so per-file parallel recovery runs cleanly
                # instead of writing a root-level ``generated.typescript`` blob.
                parsed = {}
            else:
                raw_out_filename = str(output.get("filename") or "").strip()
                if raw_out_filename and _is_synthetic_generated_placeholder(raw_out_filename):
                    raw_out_filename = ""
                if len(slice_expected) == 1:
                    # Single-file slice/recovery calls explicitly asked for this
                    # target path; never let a normalized synthetic placeholder
                    # (``generated.<lang>``) shadow or drop recovered raw code.
                    fallback_name = slice_expected[0]
                else:
                    fallback_name = raw_out_filename or _default_entry_filename(target_lang)
                if not _is_synthetic_generated_placeholder(fallback_name):
                    parsed = {fallback_name: code_text}
        return parsed, output

    async def _slice_codegen(
        *,
        slice_spec: dict[str, Any],
        context_pack: dict[str, Any],
        ws: Any,
        metadata: dict[str, Any],
    ) -> dict[str, Any]:
        import time as _time

        from ..broker_throttle import effective_parallel_workers
        from ..slice_quality_gate import record_file_promotion_states, validate_slice_files

        nonlocal last_slice_output
        slice_files = [str(f) for f in (slice_spec.get("files") or []) if str(f).strip()]
        t_start = _time.monotonic()
        base_workers = max(
            1, min(6, int(getattr(settings, "max_parallel_slice_workers", 3) or 1))
        )
        direct_parallel = (
            _should_direct_parallel_slice(slice_files, target_lang)
            and effective_parallel_workers(base_workers, agent_target=specialist_agent_id) > 1
        )
        if direct_parallel:
            parsed = {}
            last_slice_output = {}
            files_needing_recovery = list(slice_files)
            recovery_task_kind = "codegen"
            gate = validate_slice_files(
                slice_id=str(slice_spec.get("id") or ""),
                expected_files=slice_files,
                generated_files=parsed,
                accumulated_files=all_slice_files,
            )
        else:
            await _persist_live_execution(
                slice_spec=slice_spec,
                files_total=len(slice_files) or 1,
                files_completed=0,
                current_files=slice_files[:4],
                mode="slice",
                active_workers=1,
            )
            parsed, last_slice_output = await _generate_slice_files(
                slice_spec, context_pack, metadata
            )
            if parsed:
                record_file_promotion_states(metadata, {p: "generated" for p in parsed})

            # Deterministic zero-token gate: find missing or truncated files BEFORE committing.
            gate = validate_slice_files(
                slice_id=str(slice_spec.get("id") or ""),
                expected_files=slice_files,
                generated_files=parsed,
                accumulated_files=all_slice_files,
            )
            record_file_promotion_states(metadata, gate["file_states"])

            files_needing_recovery = []
            if not parsed and len(slice_files) > 1:
                files_needing_recovery = list(slice_files)
            else:
                for missing_path in gate["missing_files"]:
                    if missing_path not in files_needing_recovery:
                        files_needing_recovery.append(missing_path)
                for trunc_path in gate["truncated_files"]:
                    if trunc_path in slice_files and trunc_path not in files_needing_recovery:
                        files_needing_recovery.append(trunc_path)
            recovery_task_kind = ""

        if files_needing_recovery:
            base_workers = max(
                1, min(6, int(getattr(settings, "max_parallel_slice_workers", 3) or 1))
            )
            recovery_workers = min(
                len(files_needing_recovery),
                effective_parallel_workers(base_workers, agent_target=specialist_agent_id),
            )
            LOGGER.warning(
                "mission %s slice %s recovering %d missing/truncated file(s) with %d parallel worker(s): %s",
                mission_id,
                slice_spec.get("id"),
                len(files_needing_recovery),
                recovery_workers,
                files_needing_recovery,
            )
            sem = asyncio.Semaphore(recovery_workers)
            in_flight: list[str] = []
            completed_count = len(slice_files) - len(files_needing_recovery)
            rec_lock = asyncio.Lock()

            async def _recover_one(file_path: str) -> None:
                nonlocal last_slice_output, completed_count
                async with sem:
                    async with rec_lock:
                        in_flight.append(file_path)
                        await _persist_live_execution(
                            slice_spec=slice_spec,
                            files_total=len(slice_files) or 1,
                            files_completed=max(0, completed_count),
                            current_files=list(in_flight),
                            mode="per_file_parallel" if recovery_workers > 1 else "repair",
                            active_workers=max(1, len(in_flight)),
                            retry_count=len(files_needing_recovery),
                        )
                    try:
                        others = [f for f in slice_files if f != file_path]
                        reason = (
                            f"Previous attempt was truncated/broken ({', '.join(gate['truncated_files'][file_path])}). "
                            if file_path in gate["truncated_files"]
                            else "Previous attempt omitted this file. "
                        )
                        file_spec = {
                            **slice_spec,
                            "id": f"{slice_spec.get('id')}:{file_path}",
                            "files": [file_path],
                            "title": f"{slice_spec.get('title') or slice_spec.get('id')} — {file_path}",
                            "description": (
                                f"{reason}{slice_spec.get('description') or ''}\n"
                                f"Generate ONLY {file_path} in this reply (complete, valid, modular — target < 450 lines). "
                                f"Sibling files ({', '.join(others)}) are handled separately; keep exports and types compatible."
                            ).strip(),
                        }
                        file_parsed, file_output = await _generate_slice_files(
                            file_spec,
                            context_pack,
                            metadata,
                            prior_files=parsed,
                            task_kind=(
                                recovery_task_kind
                                or ("repair" if file_path in gate["truncated_files"] else "retry")
                            ),
                        )
                        async with rec_lock:
                            if file_output:
                                last_slice_output = file_output
                            for path, content in file_parsed.items():
                                key = file_path if len(file_parsed) == 1 else path
                                parsed[key] = content
                            record_file_promotion_states(
                                metadata, {file_path: "generated"} if file_path in parsed else {}
                            )
                            completed_count += 1
                            elapsed = max(0.1, _time.monotonic() - t_start)
                            avg_s = elapsed / max(1, completed_count)
                            await _persist_live_execution(
                                slice_spec=slice_spec,
                                files_total=len(slice_files) or 1,
                                files_completed=min(len(slice_files) or 1, completed_count),
                                current_files=[p for p in in_flight if p != file_path],
                                mode="per_file_parallel" if recovery_workers > 1 else "repair",
                                active_workers=max(1, len(in_flight) - 1),
                                retry_count=len(files_needing_recovery),
                                last_file=file_path,
                                avg_s_per_file=avg_s,
                            )
                    finally:
                        async with rec_lock:
                            if file_path in in_flight:
                                in_flight.remove(file_path)

            await asyncio.gather(*(_recover_one(fp) for fp in files_needing_recovery))
            if parsed:
                last_slice_output = {
                    **last_slice_output,
                    "per_file_retry": True,
                    "recovery_workers": recovery_workers,
                    "file_count": len(parsed),
                }
            # Re-run deterministic gate after recovery and persist final 3-state map.
            gate = validate_slice_files(
                slice_id=str(slice_spec.get("id") or ""),
                expected_files=slice_files,
                generated_files=parsed,
                accumulated_files=all_slice_files,
            )
            record_file_promotion_states(metadata, gate["file_states"])

        metadata.setdefault("slice_quality_gates", []).append(gate)
        all_slice_files.update(parsed)
        await _persist_live_execution(
            slice_spec=slice_spec,
            files_total=len(slice_files) or len(parsed) or 1,
            files_completed=len(parsed),
            current_files=[],
            mode="slice",
            active_workers=1,
            last_file=sorted(parsed.keys())[-1] if parsed else None,
            avg_s_per_file=(_time.monotonic() - t_start) / max(1, len(parsed)),
        )
        # Org-chart audit trail: Pod Manager owns the deterministic pre-commit slice gate.
        try:
            await asyncio.to_thread(
                _pkg().storage.record_support_agent_action,
                settings,
                mission_id=mission_id,
                agent_id=str(metadata.get("assigned_pod_manager_agent_id") or "AGENT-12-PODA-MGR"),
                event_type="MISSION_SLICE_GATE_EVALUATED",
                status="SUCCESS" if gate["passed"] else "WARNING",
                payload_summary={
                    "slice_id": gate["slice_id"],
                    "passed": gate["passed"],
                    "missing_files": gate["missing_files"],
                    "truncated_files": list(gate["truncated_files"].keys()),
                    "severe_modularity_files": gate["severe_modularity_files"],
                    "file_promotion_summary": metadata.get("file_promotion_summary"),
                },
            )
        except Exception:  # noqa: BLE001
            pass
        return {"files": parsed, "output": last_slice_output}

    async def _wave_ts_gate(
        *,
        wave_index: int,
        total_waves: int,
        wave_slice_ids: list[str],
        wave_files: list[str],
        ws: Any,
        metadata: dict[str, Any],
    ) -> dict[str, Any]:
        base_record: dict[str, Any] = {
            "wave_index": wave_index,
            "total_waves": total_waves,
            "slice_ids": list(wave_slice_ids),
            "wave_files": list(wave_files),
            "gate": "wave_ts_typecheck",
        }
        if target_lang != "typescript" or len(all_slice_files) < 4:
            return {
                **base_record,
                "status": "NOT_EXECUTED",
                "reason": "insufficient_typescript_files" if target_lang == "typescript" else "non_typescript_target",
            }
        ts_count = sum(1 for p in all_slice_files if p.lower().endswith((".ts", ".tsx")))
        if ts_count == 0 and "tsconfig.json" not in all_slice_files:
            return {**base_record, "status": "NOT_EXECUTED", "reason": "no_typescript_or_tsconfig"}

        from ..file_tree import serialize_file_tree
        from ..rqca_agent import run_typescript_compile_check
        from ..rqca_repair import (
            build_surgical_repair_context,
            execution_error_count,
            extract_failing_files,
        )

        bundle_items = [{"path": p, "content": c} for p, c in all_slice_files.items()]
        bundle_code = serialize_file_tree(bundle_items)
        probe_out: dict[str, Any] = {
            "generated_code": bundle_code,
            "filename": "vite.config.ts" if "vite.config.ts" in all_slice_files else next(iter(all_slice_files)),
            "language": target_lang,
            "provisioning_manifest": metadata.get("provisioning_manifest"),
        }
        res = await run_typescript_compile_check(
            mission_id=mission_id,
            generated_output=probe_out,
            language=target_lang,
            settings=settings,
        )
        init_status = str(res.get("status") or "BLOCKED").upper()
        if init_status == "NOT_EXECUTED":
            return {
                **base_record,
                "status": "NOT_EXECUTED",
                "reason": res.get("reason") or "typescript_check_not_executed",
            }
        if init_status == "BLOCKED":
            return {
                **base_record,
                "status": "BLOCKED",
                "reason": res.get("reason") or "typescript_check_blocked",
            }
        if init_status == "PASS":
            return {
                **base_record,
                "status": "PASS",
                "error_count_before": 0,
                "error_count_after": 0,
                "errors_by_file": {},
                "partial_repair_retained": False,
                "repaired_files": [],
                "external_deps_stubbed": list(res.get("external_deps_stubbed") or []),
                "verified_scope_detail": res.get("verified_scope_detail"),
            }

        before_errs = execution_error_count(res)
        errors_by_file = res.get("diagnostic_errors_by_file") if isinstance(res.get("diagnostic_errors_by_file"), dict) else {}
        stubbed = res.get("external_deps_stubbed") if isinstance(res.get("external_deps_stubbed"), list) else []
        wave_set = set(wave_files)
        all_items = [{"path": p, "content": c} for p, c in all_slice_files.items()]
        failing = extract_failing_files(
            str(res.get("stderr_preview") or ""),
            str(res.get("stdout_preview") or ""),
            all_items,
        )
        # Prioritize files with the highest untruncated error counts when available.
        ranked_failing = sorted(
            [p for p in dict.fromkeys([*errors_by_file.keys(), *failing]) if p in wave_set],
            key=lambda p: -int(errors_by_file.get(p, 0)),
        )[:4]
        if not ranked_failing:
            return {
                **base_record,
                "status": "FAIL",
                "reason": "errors_outside_wave_files",
                "error_count_before": before_errs,
                "error_count_after": before_errs,
                "errors_by_file": errors_by_file,
                "partial_repair_retained": False,
                "repaired_files": [],
                "external_deps_stubbed": stubbed,
            }

        repair_ctx = build_surgical_repair_context(
            execution=res,
            generated_code=bundle_code,
            attempt=1,
            max_attempts=1,
        )
        repair_spec = {
            "id": f"wave-{wave_index}-ts-repair",
            "title": f"Wave {wave_index}/{total_waves} TypeScript Incremental Repair",
            "files": ranked_failing,
            "description": (
                "Fix the TypeScript compiler errors reported at the end of wave "
                f"{wave_index} ({', '.join(wave_slice_ids)}) while preserving exports and contracts.\n"
                f"Diagnostics:\n{repair_ctx.get('stdout_preview') or repair_ctx.get('stderr_preview') or ''}"
            )[:6000],
        }
        rep_parsed, _ = await _generate_slice_files(
            repair_spec,
            {},
            metadata,
            prior_files={p: all_slice_files[p] for p in ranked_failing if p in all_slice_files},
            task_kind="repair",
        )
        if not rep_parsed:
            return {
                **base_record,
                "status": "FAIL",
                "reason": "repair_returned_empty",
                "error_count_before": before_errs,
                "error_count_after": before_errs,
                "errors_by_file": errors_by_file,
                "partial_repair_retained": False,
                "repaired_files": [],
                "external_deps_stubbed": stubbed,
            }

        # Extra-1 parity: evaluate and commit the EXACT SAME file set.
        ranked_set = set(ranked_failing)
        updated_wave_files = {
            p: c for p, c in rep_parsed.items() if p in ranked_set and c.strip()
        }
        if not updated_wave_files:
            return {
                **base_record,
                "status": "FAIL",
                "reason": "repair_modified_no_target_files",
                "error_count_before": before_errs,
                "error_count_after": before_errs,
                "errors_by_file": errors_by_file,
                "partial_repair_retained": False,
                "repaired_files": [],
                "external_deps_stubbed": stubbed,
            }
        candidate = {**all_slice_files, **updated_wave_files}
        cand_code = serialize_file_tree([{"path": p, "content": c} for p, c in candidate.items()])
        res_after = await run_typescript_compile_check(
            mission_id=mission_id,
            generated_output={**probe_out, "generated_code": cand_code},
            language=target_lang,
            settings=settings,
        )
        after_status = str(res_after.get("status") or "BLOCKED").upper()
        if after_status in {"BLOCKED", "NOT_EXECUTED"}:
            return {
                **base_record,
                "status": "BLOCKED",
                "reason": f"post_repair_check_not_live:{res_after.get('reason') or after_status}",
                "error_count_before": before_errs,
                "error_count_after": before_errs,
                "errors_by_file": errors_by_file,
                "partial_repair_retained": False,
                "repaired_files": [],
                "external_deps_stubbed": stubbed,
            }
        after_errs = 0 if after_status == "PASS" else execution_error_count(res_after)
        after_by_file = (
            {}
            if after_status == "PASS"
            else (
                res_after.get("diagnostic_errors_by_file")
                if isinstance(res_after.get("diagnostic_errors_by_file"), dict)
                else {}
            )
        )
        partial_retained = False
        repaired_files: list[str] = []
        if after_errs < before_errs:
            all_slice_files.update(updated_wave_files)
            repaired_files = sorted(updated_wave_files.keys())
            partial_retained = after_errs > 0
            if ws is not None and updated_wave_files:
                await asyncio.to_thread(
                    ws.write_files,
                    updated_wave_files,
                    message=f"mission {mission_id}: wave {wave_index} ts gate repair ({before_errs}->{after_errs} errors)",
                )
            LOGGER.info(
                "mission %s wave %d/%d ts gate reduced errors %d -> %d (%s)",
                mission_id,
                wave_index,
                total_waves,
                before_errs,
                after_errs,
                repaired_files,
            )

        return {
            **base_record,
            "status": "PASS" if after_errs == 0 else "FAIL",
            "error_count_before": before_errs,
            "error_count_after": after_errs,
            "errors_by_file": after_by_file,
            "partial_repair_retained": partial_retained,
            "repaired_files": repaired_files,
            "external_deps_stubbed": list(res_after.get("external_deps_stubbed") or stubbed),
        }

    slice_outcome = await execute_mission_slices(
        mission_id=mission_id,
        metadata=metadata,
        ws=bound_ws,
        settings=settings,
        storage_module=_pkg().storage,
        codegen_fn=_slice_codegen,
        wave_gate_fn=_wave_ts_gate if target_lang == "typescript" else None,
        agent_id=specialist_agent_id,
        max_parallel_workers=max(
            1, min(6, int(getattr(settings, "max_parallel_slice_workers", 3) or 1))
        ),
    )
    if slice_outcome.get("no_output"):
        # Report an empty result; _prepare_specialist_plan fails the mission.
        empty_output = {
            **last_slice_output,
            "source": last_slice_output.get("source") or "fallback",
            "code": "",
            "generated_code": "",
            "code_length_chars": 0,
            "language": target_lang,
            "specialist_agent_id": specialist_agent_id,
            "failed_slice_id": slice_outcome.get("failed_slice_id"),
        }
        metadata["generated_output"] = empty_output
        return empty_output, False
    if slice_outcome.get("paused") or slice_outcome.get("regressed"):
        return None, True
    merged_fields: dict[str, Any] = {}
    fallback_filename = str(last_slice_output.get("filename") or "")
    if all_slice_files and (greenfield or bound_ws is None):
        from ..file_tree import (
            resolve_primary_filename,
            serialize_file_tree,
        )

        bundle_items = [{"path": path, "content": content} for path, content in all_slice_files.items()]
        bundle_code = serialize_file_tree(bundle_items)
        file_entries = [{"path": path} for path in all_slice_files]
        resolved = resolve_primary_filename(
            bundle_items, target_lang, fallback_filename, fallback_filename
        )
        primary = resolved if resolved and resolved != fallback_filename else ""
        # generated_code is what runtime QC, the Tester and the workspace sync
        # read, so it must carry every slice too, not just the last reply.
        merged_fields = {
            "generated_code": bundle_code,
            "files": file_entries,
            "file_count": len(all_slice_files),
            **({"filename": primary} if primary else {}),
        }
    elif bound_ws is not None:
        from ..file_tree import (
            parse_file_tree,
            resolve_primary_filename,
        )

        bundle_code = await asyncio.to_thread(bound_ws.build_source_bundle_excerpt)
        bundle_items = parse_file_tree(bundle_code)
        if bundle_code.strip():
            merged_fields["generated_code"] = bundle_code
        if bundle_items:
            merged_fields["files"] = [{"path": item["path"]} for item in bundle_items]
            merged_fields["file_count"] = len(bundle_items)
        resolved = resolve_primary_filename(
            bundle_items, target_lang, fallback_filename, fallback_filename
        )
        if resolved and resolved != fallback_filename:
            merged_fields["filename"] = resolved
    else:
        bundle_code = str(last_slice_output.get("code") or "")
    generated_output = {
        **last_slice_output,
        **merged_fields,
        "code": bundle_code,
        "code_length_chars": len(bundle_code),
        "language": target_lang,
        "specialist_agent_id": specialist_agent_id,
        "slice_count": len(slice_outcome.get("slices_completed") or []),
    }
    metadata["generated_output"] = generated_output
    return generated_output, False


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
    from ..agent_harness import is_role_harness_enabled, run_activation
    from ..context_pack import build_specialist_context_pack
    from ..workspace import sync_generated_output_to_workspace, workspace_from_mission_metadata

    _codegen_context: dict[str, Any] = {
        **_mission_context(mission, metadata),
        "feature_contract": metadata.get("feature_contract"),
        "mission_contract": mission_contract,
        "specialist_plan": normalized_plan,
    }
    if port_source_logicnodes:
        _codegen_context["port_source_logicnodes"] = port_source_logicnodes
        _codegen_context["port_source_language"] = metadata.get("port_source_language", "")
        _codegen_context["port_target_language"] = metadata.get("port_target_language", "")
    source_bundle = metadata.get("source_code")
    if isinstance(source_bundle, str) and source_bundle.strip():
        _codegen_context["imported_source_code"] = source_bundle
    aim = metadata.get("application_intelligence_map")
    aim_summary = _aim_prompt_summary(metadata)
    if aim_summary:
        _codegen_context["application_intelligence_map"] = aim_summary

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
        _codegen_context["context_pack"] = await asyncio.to_thread(
            build_specialist_context_pack,
            ws=bound_ws,
            source_code=str(source_bundle or ""),
            slice_spec=active_slice,
            aim=aim if isinstance(aim, dict) else None,
            query=str(getattr(mission, "prompt", "") or getattr(mission, "title", "") or ""),
        )

    knowledge_context = await _knowledge_context_for(
        settings=settings,
        mission=mission,
        mission_id=mission_id,
        target_lang=target_lang,
    )
    if knowledge_context:
        _codegen_context["knowledge_context"] = knowledge_context
    single_pack_block, single_playbook_ids = await _knowledge_pack_block_for(
        mission=mission,
        metadata=metadata,
        target_lang=target_lang,
        specialist_agent_id=specialist_agent_id,
    )
    if single_pack_block:
        _codegen_context["knowledge_pack_block"] = single_pack_block
        metadata["knowledge_context_playbooks"] = single_playbook_ids
    if isinstance(metadata.get("visual_design_brief"), dict):
        _codegen_context["visual_design_brief"] = metadata["visual_design_brief"]
    if isinstance(metadata.get("audio_design_brief"), dict):
        _codegen_context["audio_design_brief"] = metadata["audio_design_brief"]
    if isinstance(metadata.get("specialty_briefs"), dict):
        _codegen_context["specialty_briefs"] = metadata["specialty_briefs"]
    if isinstance(metadata.get("pod_e_analysis"), dict):
        _codegen_context["pod_e_analysis"] = metadata["pod_e_analysis"]
    generated_output = await _pkg().generate_code_from_contract(
        mission_context=_codegen_context,
        specialist_agent_id=specialist_agent_id,
        mission_contract=mission_contract,
        logicnodes=list(port_source_logicnodes) if port_source_logicnodes else [],
        target_language=target_lang,
    )
    metadata["generated_output"] = generated_output

    await asyncio.to_thread(
        sync_generated_output_to_workspace,
        mission_id,
        metadata,
        generated_output,
        commit_message=f"mission {mission_id}: specialist codegen",
        settings=settings,
    )

    if is_role_harness_enabled(settings, "specialist", specialist_agent_id, metadata):
        ws = await asyncio.to_thread(
            workspace_from_mission_metadata,
            metadata,
            settings=settings,
        )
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
            data_classification=str(
                getattr(mission.data_classification, "value", mission.data_classification)
                or "TIER_1_INTERNAL"
            ),
            target_language=target_lang,
        )
        if ws is not None and harness_result.modified_files:
            updated_bundle = await asyncio.to_thread(ws.build_source_bundle_excerpt)
            if updated_bundle:
                generated_output = {
                    **generated_output,
                    "code": updated_bundle,
                    "code_length_chars": len(updated_bundle),
                    "harness_status": harness_result.status,
                }
                metadata["generated_output"] = generated_output

    return generated_output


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
            _pkg().storage.insert_mission_event,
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


async def _maybe_compute_specialist_scaling(
    *,
    app: Any,
    mission: Any,
    mission_id: str,
    metadata: dict[str, Any],
    normalized_plan: dict[str, Any],
    settings: Any,
    specialist_agent_id: str,
) -> None:
    existing_scaling_decision = metadata.get("scaling_decision")
    if not (
        _setting_bool(settings, "agent_scaling_enabled", False)
        and is_scalable_agent(specialist_agent_id)
        and not isinstance(existing_scaling_decision, dict)
    ):
        return
    workload_items = _scaling_workload_items(metadata, normalized_plan)
    scaling = compute_scaling_decision(
        agent_id=specialist_agent_id,
        workload_items=workload_items,
        max_instances=_setting_int(settings, "agent_scaling_max_instances", 4),
        items_per_instance=_setting_int(settings, "agent_scaling_items_per_instance", 3),
    )
    embed_scaling_decision(metadata, scaling)
    metadata["scaling_partition_events_emitted"] = False
    if not _chain_event_exists(metadata, "MISSION_SCALING_DECIDED"):
        append_chain_event(
            metadata,
            event_type="MISSION_SCALING_DECIDED",
            agent_id=specialist_agent_id,
            details={
                "instance_count": scaling.instance_count,
                "reason": scaling.reason,
                "scaling_version": scaling.scaling_version,
            },
        )
    _record_artifact(
        metadata,
        stage="scaling_decided",
        event_type="MISSION_SCALING_DECIDED",
        agent_id=specialist_agent_id,
        details=scaling.to_dict(),
    )
    await _pkg().record_audit_event(
        app,
        mission_id=mission_id,
        mission=mission,
        agent_id=specialist_agent_id,
        service_name="orchestrator",
        event_type="MISSION_SCALING_DECIDED",
        object_type="scaling_plan",
        object_id=specialist_agent_id,
        payload_summary=scaling.to_dict(),
        content_hash_source=scaling.to_dict(),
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
    """Fail a mission whose code generation produced nothing.

    It used to continue -- pod audit, logic fold and a second "fusion" codegen
    all ran on empty output -- and ended parked in VERIFIED behind a generic
    completion block ("build artifact FAILED"), 37 minutes later, with nothing
    saying code generation had failed.
    """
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
        # Name the real cause: the provider account refused every call.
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
        _pkg().storage.update_mission_metadata, settings, mission_id, metadata
    )
    record = await asyncio.to_thread(
        _pkg().storage.transition_mission_state,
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


def _extract_expanded_source_inputs(metadata: dict[str, Any]) -> tuple[str, list[str]]:
    """Collect inline/imported source code and real file paths for Pod E discovery."""
    source_text = str(metadata.get("imported_source_code") or metadata.get("source_code") or "")
    paths: list[str] = []
    seen: set[str] = set()

    def _add(raw_path: Any) -> None:
        if isinstance(raw_path, dict):
            raw_path = raw_path.get("path") or raw_path.get("filename")
        cleaned = str(raw_path or "").strip()
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            paths.append(cleaned)

    for key in ("imported_file_paths", "source_files"):
        raw_list = metadata.get(key)
        if isinstance(raw_list, list):
            for item in raw_list:
                _add(item)
    for key in ("source_filename", "port_source_filename"):
        val = metadata.get(key)
        if isinstance(val, str) and val.strip():
            _add(val)
    aim = metadata.get("application_intelligence_map")
    if isinstance(aim, dict) and isinstance(aim.get("files"), list):
        for entry in aim["files"]:
            if isinstance(entry, dict):
                p = str(entry.get("path") or "").strip()
                if p == "inline_source.txt" and paths:
                    continue
                if p:
                    _add(p)
    return source_text, paths


async def _ensure_expanded_roles_and_pod_e(
    *,
    app: Any,
    settings: Any,
    mission: Any,
    mission_id: str,
    metadata: dict[str, Any],
    target_language: str,
) -> dict[str, Any]:
    """Deterministically plan expanded roles (44..70) and run read-only Pod E analysis."""
    from ..expanded_roles import (
        plan_expanded_role_activations,
        run_pod_e_legacy_analysis,
    )

    exp_fc = (
        metadata.get("feature_contract")
        if isinstance(metadata.get("feature_contract"), dict)
        else None
    )
    exp_mc = (
        metadata.get("mission_contract")
        if isinstance(metadata.get("mission_contract"), dict)
        else None
    )
    exp_prompt = str(getattr(mission, "prompt", "") or "")
    exp_mtype = str(metadata.get("mission_type") or "BUILD_NEW")
    exp_tier = str(metadata.get("build_tier") or "full_v1")
    exp_complexity = str((exp_fc or {}).get("estimated_complexity") or metadata.get("complexity") or "medium")
    exp_source, exp_file_paths = _extract_expanded_source_inputs(metadata)
    existing_plan = metadata.get("expanded_role_plan")
    if isinstance(existing_plan, dict) and existing_plan.get("schema_version") == "expanded_role_plan.v1":
        role_plan = existing_plan
    else:
        role_plan = plan_expanded_role_activations(
            prompt=exp_prompt,
            mission_type=exp_mtype,
            build_tier=exp_tier,
            complexity=exp_complexity,
            feature_contract=exp_fc,
            mission_contract=exp_mc,
            source_code=exp_source,
            file_paths=exp_file_paths,
            expanded_roster_enabled=_setting_bool(settings, "expanded_roster_enabled", True),
            pod_e_enabled=_setting_bool(settings, "pod_e_legacy_analysis_enabled", True),
        )
        metadata["expanded_role_plan"] = role_plan
        if role_plan.get("selected_roles"):
            append_chain_event(
                metadata,
                event_type="MISSION_EXPANDED_ROLES_PLANNED",
                agent_id="AGENT-02-CEO",
                details={
                    "selected_count": len(role_plan["selected_roles"]),
                    "selected_roles": role_plan["selected_roles"][:15],
                    "pod_e_dialects": role_plan.get("pod_e_dialects") or [],
                },
            )
    if role_plan.get("pod_e_dialects") and not isinstance(metadata.get("pod_e_analysis"), dict):
        pod_e_report = run_pod_e_legacy_analysis(
            mission_id=mission_id,
            dialects=list(role_plan["pod_e_dialects"]),
            source_code=exp_source,
            file_paths=exp_file_paths,
        )
        metadata["pod_e_analysis"] = pod_e_report
        append_chain_event(
            metadata,
            event_type="MISSION_POD_E_LEGACY_ANALYZED",
            agent_id="AGENT-61-PODE-MGR",
            details={
                "dialects": pod_e_report.get("dialects") or [],
                "unsupported_count": len(pod_e_report.get("unsupported_constructs") or []),
                "original_executed": False,
            },
        )
        try:
            from ..audit_events import record_support_agent_action as _record_exp_action

            await _record_exp_action(
                app,
                mission_id=mission_id,
                mission=mission,
                agent_id="AGENT-61-PODE-MGR",
                event_type="MISSION_POD_E_LEGACY_ANALYZED",
                payload_summary={
                    "dialects": pod_e_report.get("dialects") or [],
                    "unsupported_count": len(pod_e_report.get("unsupported_constructs") or []),
                    "original_executed": False,
                },
            )
            await _record_exp_action(
                app,
                mission_id=mission_id,
                mission=mission,
                agent_id="AGENT-62-PODE-AUDIT",
                event_type="MISSION_POD_E_TRACEABILITY_AUDIT",
                status="WARNING" if pod_e_report.get("unsupported_constructs") else "SUCCESS",
                payload_summary={
                    "dialects": pod_e_report.get("dialects") or [],
                    "traceability_status": (pod_e_report.get("traceability_audit") or {}).get("status"),
                },
            )
        except Exception as exc:  # noqa: BLE001
            LOGGER.debug("Pod E audit ledger write skipped for %s: %s", mission_id, type(exc).__name__)
        try:
            from ..protocol_bus_producer import send_delta_audit

            pe_trace = pod_e_report.get("traceability_audit") or {}
            pe_status = str(pe_trace.get("status") or "PASS").lower()
            await asyncio.to_thread(
                send_delta_audit,
                settings=settings,
                sender="AGENT-62-PODE-AUDIT",
                recipient="broadcast",
                audit_result=pe_status,
                verification_method="pod_e_traceability",
                tolerance_score=1.0 if pe_status == "pass" else 0.7,
                findings={
                    "mission_id": mission_id,
                    "dialects": pod_e_report.get("dialects") or [],
                    "unsupported_count": len(pod_e_report.get("unsupported_constructs") or []),
                    "original_executed": False,
                },
                correlation_id=f"delta-{mission_id}-pod-e-traceability",
            )
        except Exception as exc:  # noqa: BLE001
            LOGGER.debug("Delta Pod E dispatch skipped for %s: %s", mission_id, type(exc).__name__)
        try:
            pe_dialects = ", ".join(pod_e_report.get("dialects") or [])
            pe_unsup = ", ".join(str(u) for u in (pod_e_report.get("unsupported_constructs") or [])[:6])
            await asyncio.to_thread(
                knowledge_lake.index_mission_lesson,
                settings=settings,
                mission_id=mission_id,
                category="legacy_discovery",
                topic="-".join(pod_e_report.get("dialects") or [])[:48] or "pod-e",
                language=target_language,
                summary=f"Pod E legacy discovery ({pe_dialects}): {pe_unsup or 'clean inventory'}",
                details={
                    "dialects": pod_e_report.get("dialects") or [],
                    "original_executed": False,
                },
            )
        except Exception as exc:  # noqa: BLE001
            LOGGER.debug("Knowledge Lake Pod E write skipped for %s: %s", mission_id, type(exc).__name__)
    return role_plan


async def _prepare_specialist_plan(
    *,
    app: Any,
    settings: Any,
    validator: Any,
    emit_state_event_fn: Any,
    mission_id: str,
) -> bool:
    mission = await asyncio.to_thread(_pkg().storage.fetch_mission, settings, mission_id)
    if mission is None:
        return False

    metadata = with_chain_defaults(mission.metadata, mission.requested_target_language)

    # Register caller-supplied or contract spend cap before any build-phase LLM calls run.
    from ..llm_cost_ledger import register_mission_spend_policy as _reg_spend
    from .phases_runtime import _resolve_effective_spend_cap_usd, _resolve_spend_policy

    _early_fc = metadata.get("feature_contract") if isinstance(metadata.get("feature_contract"), dict) else {}
    _early_est = _early_fc.get("cost_estimate") if isinstance(_early_fc.get("cost_estimate"), dict) else {}
    _early_saved = metadata.get("spend_cap")
    _early_cap = _resolve_effective_spend_cap_usd(metadata, _early_fc, _early_est, _early_saved)
    if _early_cap is not None:
        _early_override = isinstance(_early_saved, dict) and _early_saved.get("operator_override") is True
        _reg_spend(
            mission_id,
            cap_usd=float(_early_cap),
            policy="continue" if _early_override else _resolve_spend_policy(metadata, _early_fc),
            operator_override=_early_override,
        )

    # PORT two-phase: run extraction phase on first pass
    if (
        str(metadata.get("mission_type") or "").strip().upper() == "PORT"
        and _setting_bool(settings, "port_two_phase_enabled")
        and str(metadata.get("port_phase") or "").strip().lower() == "extraction"
        and not _chain_event_exists(metadata, "MISSION_PORT_EXTRACTION_COMPLETE")
    ):
        extraction_updates = await run_port_extraction_phase(
            mission_id=mission_id,
            mission=mission,
            metadata=metadata,
            settings=settings,
        )
        for key, value in extraction_updates.items():
            metadata[key] = value
        await _ensure_expanded_roles_and_pod_e(
            app=app,
            settings=settings,
            mission=mission,
            mission_id=mission_id,
            metadata=metadata,
            target_language=str(
                metadata.get("port_target_language") or mission.requested_target_language or "python"
            ),
        )
        updated = await asyncio.to_thread(
            _pkg().storage.update_mission_metadata, settings, mission_id, metadata
        )
        return updated is not None

    pod_manager_agent_id = _validate_agent_id(
        metadata.get("assigned_pod_manager_agent_id"),
        fallback=resolve_pod_manager_agent_id(mission.requested_target_language),
    )
    specialist_agent_id = _validate_agent_id(
        metadata.get("assigned_specialist_agent_id"),
        fallback=resolve_specialist_agent_id(mission.requested_target_language),
    )

    port_source_logicnodes = None
    if (
        str(metadata.get("mission_type") or "").strip().upper() == "PORT"
        and _setting_bool(settings, "port_two_phase_enabled")
        and str(metadata.get("port_phase") or "").strip().lower() == "generation"
    ):
        port_source_logicnodes = metadata.get("port_source_logicnodes") or []
        specialist_agent_id = _validate_agent_id(
            metadata.get("assigned_specialist_agent_id"),
            fallback=resolve_specialist_agent_id(
                metadata.get("port_target_language") or mission.requested_target_language
            ),
        )

    _pre_output_mode = str(metadata.get("output_mode") or "FULL_BUILD").strip().upper()
    _pre_target_lang = (
        str(metadata.get("port_target_language") or "").strip()
        or mission.requested_target_language
        or "python"
    )
    if _pre_output_mode != "ANALYZE_ONLY":
        from ..build_tiers import resolve_build_tier
        from ..experience_design import (
            detect_experience_scope,
            generate_audio_design_brief,
            generate_visual_design_brief,
        )
        from ..security_engineering import (
            detect_security_scope,
            generate_security_architecture_spec,
        )
        from ..standards_research import (
            detect_standards_scope,
            generate_standards_dossier,
        )

        _fc = (
            metadata.get("feature_contract")
            if isinstance(metadata.get("feature_contract"), dict)
            else None
        )
        _mc = (
            metadata.get("mission_contract")
            if isinstance(metadata.get("mission_contract"), dict)
            else None
        )
        _prompt_text = str(getattr(mission, "prompt", "") or "")
        _mtype = str(metadata.get("mission_type") or "BUILD_NEW")
        _build_tier = resolve_build_tier(
            _prompt_text,
            depth_mode=str(metadata.get("depth_mode") or getattr(mission, "depth_mode", "") or ""),
            feature_contract=_fc,
            explicit_build_tier=str(metadata.get("build_tier") or "").strip() or None,
        )
        metadata["build_tier"] = _build_tier

        # Step 0: AGENT-09-HW portable runtime & resource-budget target profile.
        from ..audit_events import record_support_agent_action
        from ..hw_agent import resolve_hw_target_profile

        if not isinstance(metadata.get("hw_target_profile"), dict):
            _hw_profile = resolve_hw_target_profile(
                language=_pre_target_lang,
                mission_type=_mtype,
                prompt=_prompt_text,
                logic_clusters=(
                    metadata.get("logic_clusters")
                    if isinstance(metadata.get("logic_clusters"), dict)
                    else None
                ),
            )
            metadata["hw_target_profile"] = _hw_profile
            append_chain_event(
                metadata,
                event_type="MISSION_HW_PROFILE_APPLIED",
                agent_id="AGENT-09-HW",
                details={
                    "profile_id": _hw_profile.get("profile_id"),
                    "label": _hw_profile.get("label"),
                },
            )
            await record_support_agent_action(
                app,
                mission_id=mission_id,
                mission=mission,
                agent_id="AGENT-09-HW",
                event_type="MISSION_HW_PROFILE_APPLIED",
                payload_summary={
                    "profile_id": _hw_profile.get("profile_id"),
                    "label": _hw_profile.get("label"),
                },
            )

        # Step 1: AGENT-06-IS Industry Standards Dossier (feeds security, specialist, compliance).
        _std_scope = detect_standards_scope(
            prompt=_prompt_text,
            target_language=_pre_target_lang,
            build_tier=_build_tier,
            mission_type=_mtype,
            feature_contract=_fc,
            mission_contract=_mc,
        )
        metadata["standards_scope"] = _std_scope
        if (
            _std_scope.get("needs_standards_research")
            and _setting_bool(settings, "standards_research_enabled", True)
            and not isinstance(metadata.get("standards_dossier"), dict)
        ):
            dossier = await generate_standards_dossier(
                mission_id=mission_id,
                prompt=_prompt_text,
                target_language=_pre_target_lang,
                build_tier=_build_tier,
                mission_type=_mtype,
                feature_contract=_fc,
                mission_contract=_mc,
                scope=_std_scope,
                settings=settings,
            )
            metadata["standards_dossier"] = dossier
            append_chain_event(
                metadata,
                event_type="MISSION_STANDARDS_RESEARCHED",
                agent_id="AGENT-06-IS",
                details={
                    "build_tier": _build_tier,
                    "source": dossier.get("source"),
                    "domains": dossier.get("domains") or [],
                    "standard_count": len(dossier.get("standards") or []),
                },
            )
            await record_support_agent_action(
                app,
                mission_id=mission_id,
                mission=mission,
                agent_id="AGENT-06-IS",
                event_type="MISSION_STANDARDS_RESEARCHED",
                payload_summary={
                    "build_tier": _build_tier,
                    "source": dossier.get("source"),
                    "standard_count": len(dossier.get("standards") or []),
                },
            )
            try:
                from ..protocol_bus_producer import send_sigma_knowledge

                await asyncio.to_thread(
                    send_sigma_knowledge,
                    settings=settings,
                    sender="AGENT-06-IS",
                    recipient="broadcast",
                    knowledge_type="standards_dossier",
                    embedding_ref=f"standards:{mission_id}",
                    relevance_scope=_pre_target_lang,
                    content={
                        "mission_id": mission_id,
                        "build_tier": _build_tier,
                        "domains": dossier.get("domains") or [],
                        "standard_count": len(dossier.get("standards") or []),
                    },
                    correlation_id=f"sigma-{mission_id}-standards",
                )
            except Exception as exc:  # noqa: BLE001
                LOGGER.debug("Sigma standards dispatch skipped for %s: %s", mission_id, type(exc).__name__)
            try:
                _std_names = ", ".join(
                    str(s.get("name") or s.get("id") or "")
                    for s in (dossier.get("standards") or [])[:8]
                    if isinstance(s, dict)
                )
                await asyncio.to_thread(
                    knowledge_lake.index_mission_lesson,
                    settings=settings,
                    mission_id=mission_id,
                    category="standards",
                    topic="-".join(str(d) for d in (dossier.get("domains") or [])[:3]) or "dossier",
                    language=_pre_target_lang,
                    summary=f"Standards dossier ({_build_tier}): {_std_names}".strip(),
                    details={"domains": dossier.get("domains") or [], "build_tier": _build_tier},
                )
            except Exception as exc:  # noqa: BLE001
                LOGGER.debug("Knowledge Lake standards lesson write skipped for %s: %s", mission_id, type(exc).__name__)

        # Step 2: Run AGENT-05-SECURITY spec and AGENT-42-DESIGNER visual brief concurrently.
        _sec_scope = detect_security_scope(
            prompt=_prompt_text,
            target_language=_pre_target_lang,
            build_tier=_build_tier,
            mission_type=_mtype,
            feature_contract=_fc,
            standards_dossier=(
                metadata.get("standards_dossier")
                if isinstance(metadata.get("standards_dossier"), dict)
                else None
            ),
        )
        metadata["security_scope"] = _sec_scope
        _exp_scope = detect_experience_scope(
            prompt=_prompt_text,
            target_language=_pre_target_lang,
            mission_type=_mtype,
            feature_contract=_fc,
            mission_contract=_mc,
        )
        metadata["experience_scope"] = _exp_scope

        _need_sec = bool(
            _sec_scope.get("needs_security_spec")
            and _setting_bool(settings, "security_engineering_enabled", True)
            and not isinstance(metadata.get("security_architecture_spec"), dict)
        )
        _need_vis = bool(
            _exp_scope.get("needs_visual_design")
            and _setting_bool(settings, "visual_qc_enabled", True)
            and not isinstance(metadata.get("visual_design_brief"), dict)
        )
        _pre_tasks: list[tuple[str, Any]] = []
        if _need_sec:
            _pre_tasks.append(
                (
                    "security",
                    generate_security_architecture_spec(
                        mission_id=mission_id,
                        prompt=_prompt_text,
                        target_language=_pre_target_lang,
                        build_tier=_build_tier,
                        mission_type=_mtype,
                        standards_dossier=(
                            metadata.get("standards_dossier")
                            if isinstance(metadata.get("standards_dossier"), dict)
                            else None
                        ),
                        feature_contract=_fc,
                        mission_contract=_mc,
                        scope=_sec_scope,
                        settings=settings,
                    ),
                )
            )
        if _need_vis:
            _pre_tasks.append(
                (
                    "visual",
                    generate_visual_design_brief(
                        mission_id=mission_id,
                        prompt=_prompt_text,
                        target_language=_pre_target_lang,
                        feature_contract=_fc,
                        mission_contract=_mc,
                        scope=_exp_scope,
                        settings=settings,
                    ),
                )
            )
        if _pre_tasks:
            _pre_results = await asyncio.gather(*(coro for _k, coro in _pre_tasks))
            for (_key, _), _res in zip(_pre_tasks, _pre_results, strict=True):
                if _key == "security" and isinstance(_res, dict):
                    metadata["security_architecture_spec"] = _res
                    append_chain_event(
                        metadata,
                        event_type="MISSION_SECURITY_SPEC_READY",
                        agent_id="AGENT-05-SECURITY",
                        details={
                            "build_tier": _build_tier,
                            "source": _res.get("source"),
                            "needs_crypto_controls": bool(_sec_scope.get("needs_crypto_controls")),
                        },
                    )
                    await record_support_agent_action(
                        app,
                        mission_id=mission_id,
                        mission=mission,
                        agent_id="AGENT-05-SECURITY",
                        event_type="MISSION_SECURITY_SPEC_READY",
                        payload_summary={
                            "build_tier": _build_tier,
                            "source": _res.get("source"),
                            "needs_crypto_controls": bool(_sec_scope.get("needs_crypto_controls")),
                        },
                    )
                    try:
                        _sec_controls = ", ".join(
                            str(c) for c in (_res.get("required_controls") or _res.get("controls") or [])[:8]
                        )
                        await asyncio.to_thread(
                            knowledge_lake.index_mission_lesson,
                            settings=settings,
                            mission_id=mission_id,
                            category="security_spec",
                            topic="crypto-spec" if _sec_scope.get("needs_crypto_controls") else "security-spec",
                            language=_pre_target_lang,
                            summary=f"Security spec ({_build_tier}): {_sec_controls or 'baseline controls'}",
                            details={
                                "build_tier": _build_tier,
                                "needs_crypto_controls": bool(_sec_scope.get("needs_crypto_controls")),
                            },
                        )
                    except Exception as exc:  # noqa: BLE001
                        LOGGER.debug("Knowledge Lake security spec write skipped for %s: %s", mission_id, type(exc).__name__)
                elif _key == "visual" and isinstance(_res, dict):
                    metadata["visual_design_brief"] = _res
                    append_chain_event(
                        metadata,
                        event_type="MISSION_VISUAL_DESIGN_READY",
                        agent_id="AGENT-42-DESIGNER",
                        details={
                            "experience_kind": _res.get("experience_kind"),
                            "source": _res.get("source"),
                            "user_story_count": len(_res.get("user_stories") or []),
                            "user_journey_count": len(_res.get("user_journeys") or []),
                        },
                    )
                    await record_support_agent_action(
                        app,
                        mission_id=mission_id,
                        mission=mission,
                        agent_id="AGENT-42-DESIGNER",
                        event_type="MISSION_VISUAL_DESIGN_READY",
                        payload_summary={
                            "experience_kind": _res.get("experience_kind"),
                            "source": _res.get("source"),
                            "user_story_count": len(_res.get("user_stories") or []),
                            "user_journey_count": len(_res.get("user_journeys") or []),
                        },
                    )
                    try:
                        from ..protocol_bus_producer import send_omega_message

                        await asyncio.to_thread(
                            send_omega_message,
                            settings=settings,
                            sender="AGENT-42-DESIGNER",
                            recipient="broadcast",
                            user_intent=f"visual design brief ready ({_res.get('experience_kind')})",
                            visual_blueprint={
                                "mission_id": mission_id,
                                "experience_kind": _res.get("experience_kind"),
                                "user_story_count": len(_res.get("user_stories") or []),
                                "user_journey_count": len(_res.get("user_journeys") or []),
                            },
                            correlation_id=f"omega-{mission_id}-visual-design",
                        )
                    except Exception as exc:  # noqa: BLE001
                        LOGGER.debug("Omega visual design dispatch skipped for %s: %s", mission_id, type(exc).__name__)

        # Step 3: AGENT-43-AUDIO brief (consumes visual journey cues).
        if (
            _exp_scope.get("needs_audio_design")
            and _setting_bool(settings, "audio_design_enabled", True)
            and not isinstance(metadata.get("audio_design_brief"), dict)
        ):
            audio_brief = await generate_audio_design_brief(
                mission_id=mission_id,
                prompt=_prompt_text,
                target_language=_pre_target_lang,
                feature_contract=_fc,
                mission_contract=_mc,
                scope=_exp_scope,
                visual_brief=(
                    metadata.get("visual_design_brief")
                    if isinstance(metadata.get("visual_design_brief"), dict)
                    else None
                ),
            )
            metadata["audio_design_brief"] = audio_brief
            append_chain_event(
                metadata,
                event_type="MISSION_AUDIO_DESIGN_READY",
                agent_id="AGENT-43-AUDIO",
                details={
                    "experience_kind": audio_brief.get("experience_kind"),
                    "source": audio_brief.get("source"),
                    "sfx_cue_count": len(audio_brief.get("sfx_catalog") or []),
                },
            )
            await record_support_agent_action(
                app,
                mission_id=mission_id,
                mission=mission,
                agent_id="AGENT-43-AUDIO",
                event_type="MISSION_AUDIO_DESIGN_READY",
                payload_summary={
                    "experience_kind": audio_brief.get("experience_kind"),
                    "source": audio_brief.get("source"),
                    "sfx_cue_count": len(audio_brief.get("sfx_catalog") or []),
                },
            )
            try:
                from ..protocol_bus_producer import send_beta_result

                await asyncio.to_thread(
                    send_beta_result,
                    settings=settings,
                    sender="AGENT-43-AUDIO",
                    recipient="broadcast",
                    logicnode_id=f"{mission_id}-audio-design",
                    confidence_score=1.0,
                    source_language=_pre_target_lang,
                    payload={
                        "mission_id": mission_id,
                        "experience_kind": audio_brief.get("experience_kind"),
                        "sfx_cue_count": len(audio_brief.get("sfx_catalog") or []),
                    },
                    correlation_id=f"beta-{mission_id}-audio-design",
                )
            except Exception as exc:  # noqa: BLE001
                LOGGER.debug("Beta audio design dispatch skipped for %s: %s", mission_id, type(exc).__name__)

    # Expanded 43 -> 70 roster: deterministic activation (zero LLM tokens for unselected roles).
    from ..expanded_roles import generate_prebuild_specialty_briefs

    _exp_fc = (
        metadata.get("feature_contract")
        if isinstance(metadata.get("feature_contract"), dict)
        else None
    )
    _exp_prompt = str(getattr(mission, "prompt", "") or "")
    _exp_tier = str(metadata.get("build_tier") or "full_v1")
    _role_plan = await _ensure_expanded_roles_and_pod_e(
        app=app,
        settings=settings,
        mission=mission,
        mission_id=mission_id,
        metadata=metadata,
        target_language=_pre_target_lang,
    )
    if (
        _pre_output_mode != "ANALYZE_ONLY"
        and _role_plan.get("selected_roles")
        and not isinstance(metadata.get("specialty_briefs"), dict)
    ):
        _briefs = await generate_prebuild_specialty_briefs(
            mission_id=mission_id,
            role_plan=_role_plan,
            prompt=_exp_prompt,
            target_language=_pre_target_lang,
            build_tier=_exp_tier,
            feature_contract=_exp_fc,
            use_llm=bool(
                _setting_bool(settings, "expanded_roles_llm_enabled", False)
                or _exp_tier == "enterprise_grade"
            ),
        )
        if _briefs:
            metadata["specialty_briefs"] = _briefs
            if isinstance(_briefs.get("AGENT-44-ARCHITECT"), dict):
                metadata["architecture_blueprint"] = _briefs["AGENT-44-ARCHITECT"]
            append_chain_event(
                metadata,
                event_type="MISSION_SPECIALTY_BRIEFS_READY",
                agent_id="AGENT-44-ARCHITECT" if "AGENT-44-ARCHITECT" in _briefs else "AGENT-02-CEO",
                details={
                    "role_count": len(_briefs),
                    "roles": sorted(_briefs.keys()),
                },
            )
            try:
                from ..audit_events import record_support_agent_action as _record_exp_action

                for _brief_aid in sorted(_briefs.keys()):
                    await _record_exp_action(
                        app,
                        mission_id=mission_id,
                        mission=mission,
                        agent_id=_brief_aid,
                        event_type="MISSION_SPECIALTY_BRIEF_READY",
                        payload_summary={
                            "source": (_briefs[_brief_aid] or {}).get("source"),
                            "directive_count": len((_briefs[_brief_aid] or {}).get("directives") or []),
                        },
                    )
            except Exception as exc:  # noqa: BLE001
                LOGGER.debug("Specialty brief audit writes skipped for %s: %s", mission_id, type(exc).__name__)
            if "AGENT-44-ARCHITECT" in _briefs:
                try:
                    from ..protocol_bus_producer import send_alpha_directive

                    await asyncio.to_thread(
                        send_alpha_directive,
                        settings=settings,
                        sender="AGENT-44-ARCHITECT",
                        recipient=pod_manager_agent_id,
                        target_pod=str(metadata.get("assigned_pod") or "Pod A"),
                        directive_type="architecture_blueprint",
                        directive={
                            "mission_id": mission_id,
                            "directives": (_briefs["AGENT-44-ARCHITECT"] or {}).get("directives") or [],
                        },
                        correlation_id=f"alpha-{mission_id}-architect",
                    )
                except Exception as exc:  # noqa: BLE001
                    LOGGER.debug("Alpha architect dispatch skipped for %s: %s", mission_id, type(exc).__name__)
            try:
                from ..protocol_bus_producer import send_sigma_knowledge

                await asyncio.to_thread(
                    send_sigma_knowledge,
                    settings=settings,
                    sender="AGENT-44-ARCHITECT" if "AGENT-44-ARCHITECT" in _briefs else "AGENT-02-CEO",
                    recipient="broadcast",
                    knowledge_type="specialty_briefs",
                    embedding_ref=f"specialty-briefs:{mission_id}",
                    relevance_scope=_pre_target_lang,
                    content={
                        "mission_id": mission_id,
                        "roles": sorted(_briefs.keys()),
                        "role_count": len(_briefs),
                    },
                    correlation_id=f"sigma-{mission_id}-specialty-briefs",
                )
            except Exception as exc:  # noqa: BLE001
                LOGGER.debug("Sigma specialty briefs dispatch skipped for %s: %s", mission_id, type(exc).__name__)

    specialist_plan = await _pkg().generate_specialist_plan(
        mission_context={
            **_mission_context(mission, metadata),
            # The planner used to see only the prompt and ids, so it reported
            # "payload lacks title, summary, and acceptance criteria" and planned
            # a two-file stub while codegen worked from the full SOW.
            "feature_contract": metadata.get("feature_contract"),
            "mission_contract": metadata.get("mission_contract"),
            "ceo_delegation": metadata.get("ceo_delegation"),
            "pod_manager_delegation": metadata.get("pod_manager_delegation"),
            **(
                {"visual_design_brief": metadata["visual_design_brief"]}
                if isinstance(metadata.get("visual_design_brief"), dict)
                else {}
            ),
            **(
                {"audio_design_brief": metadata["audio_design_brief"]}
                if isinstance(metadata.get("audio_design_brief"), dict)
                else {}
            ),
            **(
                {"specialty_briefs": metadata["specialty_briefs"]}
                if isinstance(metadata.get("specialty_briefs"), dict)
                else {}
            ),
            **(
                {"pod_e_analysis": metadata["pod_e_analysis"]}
                if isinstance(metadata.get("pod_e_analysis"), dict)
                else {}
            ),
        },
        requested_target_language=mission.requested_target_language,
        specialist_agent_id=specialist_agent_id,
        pod_manager_agent_id=pod_manager_agent_id,
    )
    normalized = dict(specialist_plan)
    normalized["specialist_agent_id"] = specialist_agent_id
    normalized["pod_manager_agent_id"] = pod_manager_agent_id
    metadata["specialist_plan"] = normalized
    metadata["selected_agent_id"] = specialist_agent_id
    metadata["agent_id"] = specialist_agent_id

    mission_contract = metadata.get("mission_contract")
    output_mode = str(metadata.get("output_mode") or "FULL_BUILD").strip().upper()
    from ..sliced_execution import extract_mission_slices

    mission_slices = extract_mission_slices(metadata)
    generated_output: dict[str, Any] | None = None
    _target_lang = (
        str(metadata.get("port_target_language") or "").strip()
        or mission.requested_target_language
        or "python"
    )
    if (
        isinstance(mission_contract, dict)
        and output_mode != "ANALYZE_ONLY"
        and mission_slices
        and not metadata.get("slice_paused")
        and not isinstance(metadata.get("generated_output"), dict)
    ):
        generated_output, paused_or_regressed = await _execute_sliced_specialist_codegen(
            mission=mission,
            mission_id=mission_id,
            metadata=metadata,
            settings=settings,
            mission_contract=mission_contract,
            normalized_plan=normalized,
            specialist_agent_id=specialist_agent_id,
            target_lang=_target_lang,
            port_source_logicnodes=port_source_logicnodes,
        )
        if paused_or_regressed:
            return False
    elif (
        isinstance(mission_contract, dict)
        and output_mode != "ANALYZE_ONLY"
        and not isinstance(metadata.get("generated_output"), dict)
    ):
        generated_output = await _execute_single_shot_specialist_codegen(
            mission=mission,
            mission_id=mission_id,
            metadata=metadata,
            settings=settings,
            mission_contract=mission_contract,
            normalized_plan=normalized,
            specialist_agent_id=specialist_agent_id,
            target_lang=_target_lang,
            port_source_logicnodes=port_source_logicnodes,
        )

    if isinstance(generated_output, dict):
        await _record_specialist_generation_outcome(
            mission=mission,
            mission_id=mission_id,
            metadata=metadata,
            settings=settings,
            generated_output=generated_output,
            specialist_agent_id=specialist_agent_id,
            pod_manager_agent_id=pod_manager_agent_id,
            target_lang=_target_lang,
            port_source_logicnodes=port_source_logicnodes,
        )
        # Imported source (brownfield) can still be packaged and delivered, so
        # only a mission with neither generated nor imported code is failed.
        imported_source = str(metadata.get("source_code") or "").strip()
        if not _generated_code_text(generated_output) and not imported_source:
            return await _fail_mission_without_code(
                app=app,
                settings=settings,
                validator=validator,
                emit_state_event_fn=emit_state_event_fn,
                mission=mission,
                mission_id=mission_id,
                metadata=metadata,
                generated_output=generated_output,
                specialist_agent_id=specialist_agent_id,
            )

    should_emit = not _chain_event_exists(metadata, "MISSION_SPECIALIST_PLANNED")
    if should_emit:
        append_chain_event(
            metadata,
            event_type="MISSION_SPECIALIST_PLANNED",
            agent_id=specialist_agent_id,
            details={
                "pod_manager_agent_id": pod_manager_agent_id,
                "source": normalized.get("source"),
                "llm_route": normalized.get("llm_route"),
                "model_provider": normalized.get("model_provider"),
                "model": normalized.get("model"),
            },
        )
    _record_artifact(
        metadata,
        stage="specialist_planned",
        event_type="MISSION_SPECIALIST_PLANNED",
        agent_id=specialist_agent_id,
        details={
            "pod_manager_agent_id": pod_manager_agent_id,
            "source": normalized.get("source"),
            "llm_route": normalized.get("llm_route"),
            "model_provider": normalized.get("model_provider"),
            "model": normalized.get("model"),
        },
    )
    await _pkg().record_audit_event(
        app,
        mission_id=mission_id,
        mission=mission,
        agent_id=specialist_agent_id,
        service_name="orchestrator",
        event_type="AGENT_PLAN_GENERATED",
        object_type="plan",
        object_id="specialist",
        tool_name="llm_delegation",
        payload_summary={
            "source": normalized.get("source"),
            "llm_route": normalized.get("llm_route"),
            "model_provider": normalized.get("model_provider"),
            "model": normalized.get("model"),
            "deliverable_count": len(normalized.get("deliverables", []) or []),
            "risk_note_count": len(normalized.get("risk_notes", []) or []),
        },
        content_hash_source=normalized,
    )
    generated_output_for_audit = metadata.get("generated_output")
    if isinstance(generated_output_for_audit, dict):
        audit_code_len = int(
            generated_output_for_audit.get("code_length_chars")
            or len(
                str(
                    generated_output_for_audit.get("generated_code")
                    or generated_output_for_audit.get("code")
                    or ""
                )
            )
        )
        await _pkg().record_audit_event(
            app,
            mission_id=mission_id,
            mission=mission,
            agent_id=specialist_agent_id,
            service_name="orchestrator",
            event_type="GENERATED_OUTPUT_CREATED",
            object_type="generated_output",
            object_id=str(generated_output_for_audit.get("filename") or "generated_output"),
            tool_name="llm_delegation",
            payload_summary={
                "source": generated_output_for_audit.get("source"),
                "filename": generated_output_for_audit.get("filename"),
                "language": generated_output_for_audit.get("language"),
                "code_length_chars": audit_code_len,
            },
            content_hash_source=generated_output_for_audit,
        )

    await _maybe_compute_specialist_scaling(
        app=app,
        mission=mission,
        mission_id=mission_id,
        metadata=metadata,
        normalized_plan=normalized,
        settings=settings,
        specialist_agent_id=specialist_agent_id,
    )

    return (
        await _persist_metadata(
            app=app,
            settings=settings,
            validator=validator,
            emit_state_event_fn=emit_state_event_fn,
            mission_id=mission_id,
            metadata=metadata,
            emit_event_type="MISSION_SPECIALIST_PLANNED" if should_emit else None,
            event_state=MissionState.specialist_assigned if should_emit else None,
        )
        is not None
    )


async def _persist_runtime_phase_artifact(
    *,
    settings: Any,
    mission: Any,
    event_type: str,
) -> Any:
    metadata = with_chain_defaults(mission.metadata, mission.requested_target_language)
    selected_agent_id = _validate_agent_id(
        metadata.get("selected_agent_id"),
        fallback=metadata.get("assigned_specialist_agent_id") or CEO_AGENT_ID,
    )
    _record_artifact(
        metadata,
        stage=mission.state.value.lower(),
        event_type=event_type,
        agent_id=selected_agent_id,
        details={"state": mission.state.value},
    )
    updated = await asyncio.to_thread(
        _pkg().storage.update_mission_metadata,
        settings,
        mission.mission_id,
        metadata,
    )
    return updated or mission


async def _produce_pod_group_standard(
    *,
    app: Any,
    settings: Any,
    validator: Any,
    emit_state_event_fn: Any,
    mission: Any,
) -> Any:
    metadata = with_chain_defaults(mission.metadata, mission.requested_target_language)
    pod_manager_agent_id = _validate_agent_id(
        metadata.get("assigned_pod_manager_agent_id"),
        fallback=resolve_pod_manager_agent_id(mission.requested_target_language),
    )
    pod_name = _pod_key_for_manager(pod_manager_agent_id)
    existing_standards = metadata.get("pod_group_standards")
    if isinstance(existing_standards, dict) and isinstance(existing_standards.get(pod_name), dict):
        return mission

    mission_contract = metadata.get("mission_contract")
    if not isinstance(mission_contract, dict):
        mission_contract = {}
    raw_logicnodes = await asyncio.to_thread(
        _pkg().storage.list_logicnodes,
        settings,
        mission.mission_id,
        500,
    )
    logicnodes = raw_logicnodes if isinstance(raw_logicnodes, list) else []
    standard = await _pkg().generate_pod_group_standard(
        pod_name=pod_name,
        pod_manager_agent_id=pod_manager_agent_id,
        mission_id=mission.mission_id,
        logicnodes=[record for record in logicnodes if isinstance(record, dict)],
        mission_contract=mission_contract,
        source_code=str(metadata.get("source_code") or metadata.get("prompt") or ""),
    )
    standards = dict(existing_standards) if isinstance(existing_standards, dict) else {}
    standards[pod_name] = standard
    metadata["pod_group_standards"] = standards
    metadata["selected_agent_id"] = pod_manager_agent_id
    metadata["agent_id"] = pod_manager_agent_id

    canonical_nodes = standard.get("canonical_logicnodes")
    canonical_count = len(canonical_nodes) if isinstance(canonical_nodes, list) else 0
    if not _chain_event_exists(metadata, "MISSION_POD_GROUP_STANDARD_PRODUCED"):
        append_chain_event(
            metadata,
            event_type="MISSION_POD_GROUP_STANDARD_PRODUCED",
            agent_id=pod_manager_agent_id,
            details={
                "pod": pod_name,
                "canonical_logicnode_count": canonical_count,
                "eliminated_duplicates": standard.get("eliminated_duplicates", 0),
                "source": standard.get("source"),
                "llm_route": standard.get("llm_route"),
                "model_provider": standard.get("model_provider"),
                "model": standard.get("model"),
            },
        )
    coverage_verdict = standard.get("coverage_verdict")
    if (
        isinstance(coverage_verdict, dict)
        and bool(coverage_verdict.get("coverage_thin", False))
        and not _chain_event_exists(metadata, "MISSION_POD_STANDARD_THIN_COVERAGE")
    ):
        append_chain_event(
            metadata,
            event_type="MISSION_POD_STANDARD_THIN_COVERAGE",
            agent_id=pod_manager_agent_id,
            details={
                "pod": pod_name,
                "raw_logicnode_count": coverage_verdict.get("raw_logicnode_count"),
                "canonical_logicnode_count": coverage_verdict.get(
                    "canonical_logicnode_count"
                ),
                "expected_minimum_canonical_logicnodes": coverage_verdict.get(
                    "expected_minimum_canonical_logicnodes"
                ),
                "findings": coverage_verdict.get("findings", []),
            },
        )
    _record_artifact(
        metadata,
        stage="pod_group_standard",
        event_type="MISSION_POD_GROUP_STANDARD_PRODUCED",
        agent_id=pod_manager_agent_id,
        details={
            "pod": pod_name,
            "canonical_logicnode_count": canonical_count,
            "eliminated_duplicates": standard.get("eliminated_duplicates", 0),
        },
    )
    await _pkg().record_audit_event(
        app,
        mission_id=mission.mission_id,
        mission=mission,
        agent_id=pod_manager_agent_id,
        service_name="orchestrator",
        event_type="MISSION_POD_GROUP_STANDARD_PRODUCED",
        object_type="pod_group_standard",
        object_id=pod_name,
        tool_name="llm_delegation",
        payload_summary={
            "pod": pod_name,
            "canonical_logicnode_count": canonical_count,
            "eliminated_duplicates": standard.get("eliminated_duplicates", 0),
            "source": standard.get("source"),
            "model_provider": standard.get("model_provider"),
            "model": standard.get("model"),
        },
        content_hash_source=standard,
    )

    # S2-05: Pod audit verdict — QC agent reviews the pod standard + real static summaries.
    _raw_gen_output = metadata.get("generated_output")
    generated_output = _raw_gen_output if isinstance(_raw_gen_output, dict) else None
    _static_audit_summary: dict[str, Any] = {}
    if isinstance(generated_output, dict) and str(generated_output.get("generated_code") or "").strip():
        try:
            from ..cross_file_check import check_browser_bundle

            _cf_issues = check_browser_bundle(
                str(generated_output.get("generated_code") or ""),
            )
            _static_audit_summary["cross_file_issue_count"] = len(_cf_issues or [])
            _static_audit_summary["cross_file_issues"] = list(_cf_issues or [])[:5]
        except Exception:  # noqa: BLE001
            pass
        try:
            from ..security_engineering import static_security_crypto_audit

            _sec_static = static_security_crypto_audit(
                generated_output,
                language=str(generated_output.get("language") or mission.requested_target_language or ""),
            )
            _static_audit_summary["security_high_critical_count"] = int(
                _sec_static.get("high_critical_count") or 0
            )
            _static_audit_summary["security_finding_count"] = len(
                _sec_static.get("findings") or []
            )
        except Exception:  # noqa: BLE001
            pass
    _pod_audit_ctx = _mission_context(mission, metadata)
    if _static_audit_summary:
        _pod_audit_ctx["static_audit_summary"] = _static_audit_summary
    pod_audit = await generate_pod_audit_verdict(
        mission_id=mission.mission_id,
        pod_name=pod_name,
        mission_context=_pod_audit_ctx,
        pod_group_standard=standard,
        generated_output=generated_output,
    )
    pod_audits = dict(metadata.get("pod_audit_verdicts") or {})
    pod_audits[pod_name] = pod_audit
    metadata["pod_audit_verdicts"] = pod_audits
    should_emit_delta_verdict = not _chain_event_exists(metadata, "MISSION_POD_AUDIT_COMPLETE")
    if should_emit_delta_verdict:
        append_chain_event(
            metadata,
            event_type="MISSION_POD_AUDIT_COMPLETE",
            agent_id=pod_audit.get("agent_id", pod_manager_agent_id),
            details={
                "pod": pod_name,
                "verdict": pod_audit.get("verdict"),
                "quality_score": pod_audit.get("quality_score"),
                "source": pod_audit.get("source"),
            },
        )
        # Every neighbouring stage records an audit event; the pod audit did
        # not, so the run's only quality verdict lived solely in mission
        # metadata and was absent from the audit trail operators actually read.
        await _pkg().record_audit_event(
            app,
            mission_id=mission.mission_id,
            mission=mission,
            agent_id=pod_audit.get("agent_id", pod_manager_agent_id),
            service_name="orchestrator",
            event_type="MISSION_POD_AUDIT_COMPLETE",
            object_type="pod_audit_verdict",
            object_id=pod_name,
            tool_name="llm_delegation",
            payload_summary={
                "pod": pod_name,
                "verdict": pod_audit.get("verdict"),
                "passed": pod_audit.get("passed"),
                "quality_score": pod_audit.get("quality_score"),
                "finding_count": len(pod_audit.get("findings") or []),
                "source": pod_audit.get("source"),
                "model_provider": pod_audit.get("model_provider"),
                "model": pod_audit.get("model"),
            },
            content_hash_source=pod_audit,
        )

    persisted_mission = (
        await _persist_metadata(
            app=app,
            settings=settings,
            validator=validator,
            emit_state_event_fn=emit_state_event_fn,
            mission_id=mission.mission_id,
            metadata=metadata,
            emit_event_type="MISSION_POD_GROUP_STANDARD_PRODUCED",
            event_state=MissionState.gating,
        )
        or mission
    )
    if should_emit_delta_verdict:
        # PBLA-01 / EDCP-02a: emit the verdict on the Delta lane after
        # persisting metadata so the asynchronous Delta consumer's write of
        # delta_audit_gate is not overwritten by a stale in-memory snapshot.
        await _send_delta_audit_verdict(
            settings=settings,
            mission_id=mission.mission_id,
            pod_name=pod_name,
            pod_manager_agent_id=pod_manager_agent_id,
            pod_audit=pod_audit,
        )
    return persisted_mission


def _is_blocked_delivery_metadata(
    metadata: dict[str, Any] | None,
    artifact_record: dict[str, Any] | None = None,
) -> bool:
    """Return True when build delivery output must be quarantined under `.blocked/`."""
    if isinstance(artifact_record, dict):
        art_status = str(artifact_record.get("status") or "").strip().lower()
        if art_status in {"failed", "blocked", "rejected"}:
            return True
    if not isinstance(metadata, dict):
        return False
    if bool(metadata.get("spend_cap_hit")):
        return True
    spend_cap = metadata.get("spend_cap")
    if isinstance(spend_cap, dict) and spend_cap.get("state") == "pause":
        return True
    qc = metadata.get("runtime_qc_report")
    if isinstance(qc, dict):
        verdict = str(qc.get("verdict") or "").strip().upper()
        if verdict in {"FAILED", "FAIL", "BLOCKED", "ERROR"}:
            return True
        preservation = qc.get("preservation_report")
        if isinstance(preservation, dict):
            p_verdict = str(preservation.get("verdict") or "").strip().upper()
            if p_verdict in {"REGRESSED", "UNVERIFIABLE", "FAILED", "FAIL", "BLOCKED"}:
                return True
    chain = metadata.get("chain_of_custody")
    if isinstance(chain, list):
        blocked = False
        for item in chain:
            if not isinstance(item, dict):
                continue
            ev = str(item.get("event_type") or "").strip().upper()
            if ev in {"MISSION_COMPLETION_BLOCKED", "MISSION_RUNTIME_QC_BLOCKED", "MISSION_FAILED"}:
                blocked = True
            elif ev in {"MISSION_COMPLETED", "MISSION_RUNTIME_QC_PASSED"}:
                blocked = False
        if blocked:
            return True
    return False


def quarantine_blocked_delivery(settings: Any, mission_id: str) -> Path | None:
    """Move any unverified delivery folder for `mission_id` into `delivery_dir/.blocked/`."""
    import shutil
    from pathlib import Path

    raw_dir = getattr(settings, "delivery_dir", None)
    if not isinstance(raw_dir, (str, Path)) or not str(raw_dir).strip():
        return None
    safe_id = Path(str(mission_id)).name
    if not safe_id or safe_id in {".", ".."}:
        return None
    delivery_dir = Path(raw_dir)
    mission_dir = delivery_dir / safe_id
    blocked_dir = delivery_dir / ".blocked" / safe_id
    if mission_dir.exists():
        blocked_dir.parent.mkdir(parents=True, exist_ok=True)
        if blocked_dir.exists():
            shutil.rmtree(blocked_dir, ignore_errors=True)
        shutil.move(str(mission_dir), str(blocked_dir))
        LOGGER.info("Quarantined blocked delivery folder %s -> %s", mission_dir, blocked_dir)
        return blocked_dir
    return blocked_dir if blocked_dir.exists() else None


def _write_artifact_to_disk(
    settings: Any,
    mission_id: str,
    artifact_record: dict[str, Any],
    *,
    metadata: dict[str, Any] | None = None,
) -> None:
    try:
        import os
        import shutil
        from pathlib import Path

        raw_dir = getattr(settings, "delivery_dir", None)
        if not isinstance(raw_dir, (str, Path)) or not str(raw_dir).strip():
            return
        safe_id = Path(str(mission_id)).name
        if not safe_id or safe_id in {".", ".."}:
            return
        delivery_dir = Path(raw_dir)
        is_blocked = _is_blocked_delivery_metadata(metadata, artifact_record)
        if is_blocked:
            mission_dir = delivery_dir / ".blocked" / safe_id
            live_dir = delivery_dir / safe_id
            if live_dir.exists():
                shutil.rmtree(live_dir, ignore_errors=True)
        else:
            mission_dir = delivery_dir / safe_id

        # Ensure target mission directory exists
        mission_dir.mkdir(parents=True, exist_ok=True)

        from ..workspace import (
            _ensure_contained_path,
            _is_synthetic_generated_placeholder,
            workspace_from_mission_metadata,
        )

        ws = workspace_from_mission_metadata(metadata, settings=settings)
        if ws is not None:
            resolved_mission_dir = mission_dir.resolve()
            ws_entries = ws.list_files()
            has_real_ws_files = any(
                not _is_synthetic_generated_placeholder(entry["path"]) for entry in ws_entries
            )
            for entry in ws_entries:
                rel_path = entry["path"]
                if has_real_ws_files and _is_synthetic_generated_placeholder(rel_path):
                    continue
                src_file = _ensure_contained_path(ws.workspace_dir, rel_path)
                dst_file = (mission_dir / rel_path).resolve()
                if (
                    dst_file != resolved_mission_dir
                    and resolved_mission_dir not in dst_file.parents
                ):
                    continue
                dst_file.parent.mkdir(parents=True, exist_ok=True)
                dst_file.write_bytes(src_file.read_bytes())
            patch_text = ws.diff("baseline")
            (mission_dir / f"{mission_id}.patch").write_bytes(patch_text.encode("utf-8"))
            LOGGER.info(
                "Exported full workspace tree and patch to %s (workspace=%s)",
                mission_dir,
                ws.workspace_id,
            )
            return

        artifact_type = artifact_record.get("artifact_type")
        artifact_text = artifact_record.get("artifact_text")
        if not artifact_text:
            return

        manifest = artifact_record.get("manifest") or {}

        if artifact_type == "generated_code":
            from ..file_tree import parse_file_tree

            tree_files = parse_file_tree(str(artifact_text), max_files=10_000)
            # Any parsed bundle — including a single-file one — must be split so
            # the "## FILE <path>" envelope stays out of the delivered file. A
            # ``> 1`` guard here wrote the raw bundle verbatim for single-file
            # deliverables, prepending a stray line before "<!DOCTYPE html>"
            # that puts browsers into quirks mode.
            if tree_files:
                resolved_mission_dir = mission_dir.resolve()
                has_real_tree_files = any(
                    not _is_synthetic_generated_placeholder(item["path"]) for item in tree_files
                )
                for item in tree_files:
                    rel_path = item["path"]
                    if has_real_tree_files and _is_synthetic_generated_placeholder(rel_path):
                        continue
                    if any(
                        part == "__pycache__" or part.endswith((".pyc", ".pyo"))
                        for part in Path(rel_path).parts
                    ):
                        continue
                    candidate_path = (mission_dir / rel_path).resolve()
                    if (
                        candidate_path != resolved_mission_dir
                        and resolved_mission_dir not in candidate_path.parents
                    ):
                        candidate_path = (mission_dir / os.path.basename(rel_path)).resolve()
                    candidate_path.parent.mkdir(parents=True, exist_ok=True)
                    candidate_path.write_text(item["content"], encoding="utf-8")
                    LOGGER.info("Wrote generated tree file to %s", candidate_path)
            else:
                filename = str(manifest.get("filename") or "generated.txt")
                # Clean up paths to prevent directory traversal
                filename = os.path.basename(filename)
                file_path = mission_dir / filename
                file_path.write_text(artifact_text, encoding="utf-8")
                LOGGER.info("Wrote generated code to %s", file_path)

        elif artifact_type == "source_bundle_package":
            # Parse files out of the source bundle
            import re
            pattern = re.compile(r"^## FILE (.+)$", re.MULTILINE)
            matches = list(pattern.finditer(artifact_text))
            
            if not matches:
                # Fallback to inline source if no ## FILE markers found
                filename = str(manifest.get("filename") or "inline_source.txt")
                filename = os.path.basename(filename)
                file_path = mission_dir / filename
                file_path.write_text(artifact_text, encoding="utf-8")
                LOGGER.info("Wrote inline source to %s", file_path)
            else:
                resolved_mission_dir = mission_dir.resolve()
                for index, match in enumerate(matches):
                    rel_path = str(match.group(1)).strip()
                    # Strip Windows drive-letter prefix ("C:path" → "path")
                    # before any further sanitisation.  On Linux the colon is
                    # a valid filename character, so a path like "C:evil.txt"
                    # would otherwise resolve *inside* the mission directory
                    # and pass the containment check below unchanged — meaning
                    # the file would land as "C:evil.txt" instead of
                    # "evil.txt".  Stripping the prefix here ensures
                    # drive-relative paths are normalised the same way on
                    # every platform.
                    rel_path = re.sub(r"^[A-Za-z]:", "", rel_path)
                    # Prevent directory traversal. Checking the raw fragment
                    # for ".."/os.path.isabs() is not platform-safe on its
                    # own — e.g. a Windows drive-relative path like
                    # "C:evil.txt" is neither absolute nor "..'"-prefixed, so
                    # it can pass that check. Instead resolve the actual
                    # joined path and confirm it is still inside the mission
                    # directory before writing.
                    candidate_path = (mission_dir / rel_path).resolve()
                    if (
                        candidate_path != resolved_mission_dir
                        and resolved_mission_dir not in candidate_path.parents
                    ):
                        rel_path = os.path.basename(os.path.normpath(rel_path))
                        candidate_path = (mission_dir / rel_path).resolve()

                    content_start = match.end()
                    content_end = (
                        matches[index + 1].start()
                        if index + 1 < len(matches)
                        else len(artifact_text)
                    )
                    content = artifact_text[content_start:content_end].lstrip("\r\n")

                    file_path = candidate_path
                    file_path.parent.mkdir(parents=True, exist_ok=True)
                    file_path.write_text(content, encoding="utf-8")
                    LOGGER.info("Wrote source bundle file to %s", file_path)
    except Exception as exc:
        LOGGER.warning("failed to write build artifact to disk for mission %s: %s", mission_id, exc)


async def _ensure_verified_build_artifact(
    *,
    app: Any,
    settings: Any,
    mission: Any,
) -> Any:
    if not build_artifact_support.mission_requires_build_artifact(mission.metadata):
        return mission

    artifact_metadata = dict(mission.metadata) if isinstance(mission.metadata, dict) else {}
    if isinstance(artifact_metadata.get("generated_output"), dict):
        from ..workspace import sync_generated_output_to_workspace

        await asyncio.to_thread(
            sync_generated_output_to_workspace,
            mission.mission_id,
            artifact_metadata,
            artifact_metadata.get("generated_output"),
            commit_message=f"mission {mission.mission_id}: verified delivery artifact",
            settings=settings,
        )
    source_code = str(artifact_metadata.get("source_code") or "").strip()
    if build_artifact_support.mission_has_generated_output(artifact_metadata):
        artifact_record = build_artifact_support.build_generated_output_artifact(
            mission_id=mission.mission_id,
            requested_target_language=mission.requested_target_language,
            metadata=artifact_metadata,
        )
    elif source_code:
        artifact_record = build_artifact_support.build_source_bundle_artifact(
            mission_id=mission.mission_id,
            requested_target_language=mission.requested_target_language,
            metadata=artifact_metadata,
        )
    else:
        LOGGER.error(
            "mission %s charter expects a generated_output build artifact but neither "
            "generated_output nor source_code is available; recording a failed build "
            "artifact instead of leaving the mission stuck with no signal",
            mission.mission_id,
        )
        artifact_record = build_artifact_support.build_missing_source_artifact_failure(
            mission_id=mission.mission_id,
            requested_target_language=mission.requested_target_language,
        )
    await asyncio.to_thread(
        _pkg().storage.upsert_build_artifact,
        settings,
        mission.mission_id,
        artifact_record["artifact_id"],
        artifact_record["artifact_type"],
        artifact_record["stage"],
        artifact_record["status"],
        artifact_record["storage_backend"],
        artifact_record["storage_ref"],
        artifact_record["digest_sha256"],
        artifact_record["size_bytes"],
        artifact_record["manifest"],
        artifact_record["verification"],
        artifact_record["build_log"],
        artifact_record["artifact_text"],
        artifact_record["created_at"],
    )
    # Write to local delivery directory on host
    await asyncio.to_thread(
        _write_artifact_to_disk,
        settings,
        mission.mission_id,
        artifact_record,
        metadata=artifact_metadata,
    )
    await _pkg().record_audit_event(
        app,
        mission_id=mission.mission_id,
        mission=mission,
        agent_id=str(
            (
                mission.metadata.get("selected_agent_id")
                if isinstance(mission.metadata, dict)
                else None
            )
            or CEO_AGENT_ID
        ),
        service_name="orchestrator",
        event_type="MISSION_BUILD_ARTIFACT_WRITTEN",
        object_type="build_artifact",
        object_id=str(artifact_record["artifact_id"]),
        payload_summary={
            "artifact_type": artifact_record["artifact_type"],
            "stage": artifact_record["stage"],
            "status": artifact_record["status"],
            "digest_sha256": artifact_record["digest_sha256"],
            "size_bytes": artifact_record["size_bytes"],
        },
        content_hash_source=artifact_record,
    )

    metadata = with_chain_defaults(mission.metadata, mission.requested_target_language)
    if isinstance(artifact_metadata.get("workspace"), dict):
        metadata["workspace"] = artifact_metadata["workspace"]
    selected_agent_id = _validate_agent_id(
        metadata.get("selected_agent_id"),
        fallback=metadata.get("assigned_specialist_agent_id") or CEO_AGENT_ID,
    )
    build_artifact_support.record_build_artifact_metadata(
        metadata,
        agent_id=selected_agent_id,
        artifact_record=artifact_record,
    )
    updated = await asyncio.to_thread(
        _pkg().storage.update_mission_metadata,
        settings,
        mission.mission_id,
        metadata,
    )
    return updated or mission


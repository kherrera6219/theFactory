"""Multi-Department Contract-Locked Epic Orchestrator (Pillar 3 · Decision D1 Compliant).

Coordinates cross-department full-stack epics above individual missions:
1. ``AGENT-44-ARCHITECT`` drafts and freezes an ``epic_interface_contract.v1`` (with optional
   human CTO RFC approval in ``project_decisions`` + optional ``AGENT-42-DESIGNER`` prototype sign-off).
2. Spawns linked **single-specialist** child missions (honoring Decision D1 — one pod manager
   and one specialist per child mission) with disjoint directory ownership and child SOW caps.
3. ``AGENT-10-TESTER`` runs whole-project schema, SQL migration, and sandbox E2E verification
   via ``project_integration.py`` + ``sandbox_exec.py`` / ``sandbox_compose.py``.
"""

from __future__ import annotations

import asyncio
import logging
import shutil
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from shared_runtime.structured_logging import (
    correlation_log_context,
    epic_log_context,
    project_log_context,
)
from shared_runtime.tracing import start_linked_span

from . import storage, storage_epics, storage_missions, storage_projects
from .audit_events import record_audit_event
from .epic_children import (
    SPAWNABLE_EPIC_STATES,
    EpicNotReadyError,
    _committed_epic_spend_usd,
    _component_dep_ids,
    _resolve_epic_spawn_outcome,
    child_mission_id,
    reconcile_epic_components,
    save_component,
    unfinished_component_ids,
)
from .epic_contracts import (
    compute_epic_contract_digest,
    draft_epic_interface_contract,
    extract_ui_api_consumers_from_files,
    materialize_frozen_contract_files,
    normalize_component_subpath,
    verify_disjoint_component_ownership,
)
from .epic_verification import (
    _default_compose_check_command,
    _materialize_assembled_components,
    _verify_sql_migrations_locally,
)
from .file_tree import parse_file_tree
from .metrics_v310 import record_epic_integration
from .mission_flow import resolve_pod_manager_agent_id, resolve_specialist_agent_id
from .models import MissionRecord, MissionState, MissionType
from .project_bus import build_integrated_component_plan, check_decision_conflicts
from .project_identity import normalize_project_id
from .project_integration import (
    invalidate_dependent_components,
    run_project_integration,
)
from .prototype_design import (
    create_prototype_revision,
    is_prototype_approved,
    review_prototype_view,
)
from .sandbox_compose import ComposeServiceSpec, SandboxComposeSpec
from .sandbox_exec import run_compose_spec_in_sandbox, run_in_sandbox, workspace_root
from .sow_store import attach_cost_estimate, compute_change_order_diff, save_approved_sow
from .workflow_replay import assert_integration_honesty
from .workspace import MissionWorkspace, workspace_from_mission_metadata

LOGGER = logging.getLogger(__name__)


def _normalize_epic_components(raw_components: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if not raw_components:
        raise ValueError("At least one component is required to create a Multi-Department Epic")
    normalized: list[dict[str, Any]] = []
    for idx, comp in enumerate(raw_components, start=1):
        cid = str(comp.get("component_id") or f"comp_{idx}").strip()
        lang = str(comp.get("target_language") or "python").strip().lower()
        subpath = normalize_component_subpath(str(comp.get("subpath") or cid), cid)
        normalized.append(
            {
                "component_id": cid,
                "title": str(comp.get("title") or cid).strip(),
                "target_language": lang,
                "subpath": subpath,
                "depends_on": list(comp.get("depends_on") or []),
                "estimated_usd": float(comp.get("estimated_usd") or 0.35),
                "max_reservation_usd": comp.get("max_reservation_usd"),
                "prompt": str(comp.get("prompt") or "").strip(),
            }
        )
    return normalized


async def create_fullstack_epic(
    *,
    settings: Any,
    project_id: str,
    title: str,
    prompt: str,
    components: list[dict[str, Any]],
    api_endpoints: list[dict[str, Any]] | None = None,
    ui_consumers: list[dict[str, Any]] | None = None,
    sql_migrations: list[dict[str, Any]] | None = None,
    budget_cap_usd: float | None = None,
    require_human_rfc_approval: bool = True,
    enable_designer_prototype: bool = False,
    prototype_views: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Draft an Architect RFC contract, component DAG plan, and optional Designer prototype."""
    pid = normalize_project_id(project_id)
    epic_id = f"epic-{uuid.uuid4().hex[:12]}"
    norm_components = _normalize_epic_components(components)
    plan = build_integrated_component_plan(norm_components, budget_cap_usd=budget_cap_usd)
    contract = draft_epic_interface_contract(
        project_id=pid,
        title=title,
        prompt=prompt,
        components=norm_components,
        api_endpoints=api_endpoints,
        ui_consumers=ui_consumers,
        sql_migrations=sql_migrations,
    )
    digest = str(contract["contract_digest"])

    decision_status = "suggested" if require_human_rfc_approval else "pinned"
    await asyncio.to_thread(
        storage_projects.upsert_project_decision,
        settings,
        project_id=pid,
        decision_key=f"epic_contract:{epic_id}",
        title=f"Interface Contract RFC for {title}",
        value=digest,
        rationale=f"OpenAPI 3.1 + SQL schema digest for epic {epic_id}",
        source="mission",
        owner="AGENT-44-ARCHITECT",
        effective_revision=digest[:16],
        status=decision_status,
        supersede_active=not require_human_rfc_approval,
    )

    prototype_doc: dict[str, Any] = {}
    if enable_designer_prototype:
        prototype_doc = create_prototype_revision(
            project_id=pid,
            revision="proto-v1",
            title=f"{title} UI Prototype",
            views=prototype_views,
        )

    if require_human_rfc_approval:
        initial_state = "AWAITING_RFC_APPROVAL"
    elif enable_designer_prototype and not is_prototype_approved(prototype_doc):
        initial_state = "AWAITING_PROTOTYPE_SIGNOFF"
    else:
        initial_state = "DRAFT_RFC"

    await asyncio.to_thread(
        storage_epics.upsert_project_epic,
        settings,
        project_id=pid,
        epic_id=epic_id,
        title=title,
        state=initial_state,
        require_human_rfc_approval=require_human_rfc_approval,
        enable_designer_prototype=enable_designer_prototype,
        budget_cap_usd=budget_cap_usd,
        contract_digest=digest,
        contract=contract,
        prototype=prototype_doc,
        component_plan=plan,
        metadata={"prompt": prompt},
    )
    reservations = plan.get("child_reservations") or {}
    for comp in plan["ordered_components"]:
        cid = str(comp["component_id"])
        await asyncio.to_thread(
            storage_epics.upsert_epic_component,
            settings,
            epic_id=epic_id,
            component_id=cid,
            title=str(comp.get("title") or cid),
            target_language=str(comp["target_language"]),
            subpath=str(comp["subpath"]),
            depends_on=list(comp.get("depends_on") or []),
            estimated_usd=float(comp.get("estimated_usd") or 0.0),
            reserved_usd=float(reservations.get(cid) or 0.0),
            expected_contract_digest=None if require_human_rfc_approval else digest,
            status="pending",
            metadata={"prompt": comp.get("prompt") or ""},
        )
    loaded = await asyncio.to_thread(storage_epics.fetch_project_epic, settings, pid, epic_id)
    return loaded or {}


def _spawn_single_specialist_child(
    *,
    settings: Any,
    epic: dict[str, Any],
    comp: dict[str, Any],
    contract_files: dict[str, str],
) -> tuple[MissionRecord, str]:
    """Create one Decision-D1 single-specialist child MissionRecord seeded with frozen contracts."""
    epic_id = str(epic["epic_id"])
    pid = str(epic["project_id"])
    cid = str(comp["component_id"])
    target_lang = str(comp["target_language"]).strip().lower()
    subpath = str(comp["subpath"])
    digest = str(epic["contract_digest"])
    mission_id = child_mission_id(epic, comp)
    existing = storage.fetch_mission(settings, mission_id)
    if existing is not None:
        # An earlier launch saved the mission but stopped before linking it.
        return existing, str((existing.metadata or {}).get("approved_sow_id") or "")

    pod_mgr = resolve_pod_manager_agent_id(target_lang)
    specialist = resolve_specialist_agent_id(target_lang)
    comp_prompt = (
        str((comp.get("metadata") or {}).get("prompt") or "").strip()
        or f"Implement component {cid} ({comp['title']}) under {subpath}/ against frozen contract {digest[:12]}."
    )
    fc = attach_cost_estimate(
        {
            "title": f"{epic['title']} — {comp['title']} ({target_lang})",
            "deliverables": [f"{subpath}/"],
            "out_of_scope": ["Mutating contracts/* or sibling component directories"],
            "acceptance_criteria": [
                f"All implementation files reside strictly inside {subpath}/.",
                f"Conforms to frozen interface contract {digest[:16]}.",
            ],
            "functional_requirements": [comp_prompt],
            "on_spend_cap": "pause",
        },
        mission_type="BUILD_NEW",
    )
    sow_doc = save_approved_sow(settings, fc, approved_by="epic-contract-lock", unpriced_ack=True)
    seed_files: dict[str, str | bytes] = dict(contract_files)
    ws = MissionWorkspace.create_from_files(
        seed_files,
        display_name=f"{epic_id}-{cid}",
        settings=settings,
    )
    ws.branch(mission_id)

    metadata: dict[str, Any] = {
        "project_id": pid,
        "epic_id": epic_id,
        "epic_component_id": cid,
        "epic_subpath": subpath,
        "frozen_contract_digest": digest,
        "assigned_pod_manager_agent_id": pod_mgr,
        "assigned_specialist_agent_id": specialist,
        "feature_contract": fc,
        "approved_sow_id": sow_doc["sow_id"],
        "spend_cap_usd": float(comp.get("reserved_usd") or comp.get("estimated_usd") or 0.5),
        "spend_cap_policy": "pause",
        "workspace": {
            "workspace_id": ws.workspace_id,
            "base_commit": ws.base_commit,
            "branch": ws.branch_name,
        },
    }
    record = MissionRecord(
        mission_id=mission_id,
        prompt=comp_prompt,
        requested_target_language=target_lang,
        mission_type=MissionType.build_new,
        metadata=metadata,
        project_id=pid,
        lifecycle_engine="v2",
        state=MissionState.queued,
        created_at=datetime.now(UTC),
    )
    storage_missions.persist_intake_mission(settings, record, f"epic:{epic_id}:{cid}")
    return record, str(sow_doc["sow_id"])


async def spawn_ready_epic_child_missions(
    *,
    app: Any,
    settings: Any,
    project_id: str,
    epic_id: str,
    start_lifecycle: bool = False,
) -> dict[str, Any]:
    """Spawn ready single-specialist child missions whose upstream dependencies are satisfied."""
    pid = normalize_project_id(project_id)
    epic = await asyncio.to_thread(storage_epics.fetch_project_epic, settings, pid, epic_id)
    if epic is None:
        raise KeyError(f"Epic {epic_id!r} not found")
    contract = epic.get("contract") or {}
    digest = str(epic.get("contract_digest") or compute_epic_contract_digest(contract))
    contract_files = materialize_frozen_contract_files(contract)
    components = await reconcile_epic_components(settings, epic, _collect_child_component_files)
    by_id = {str(c["component_id"]): c for c in components}
    raw_cap = epic.get("budget_cap_usd")
    budget_cap = float(raw_cap) if raw_cap is not None else None
    committed_usd = _committed_epic_spend_usd(components)

    spawned_ids: list[str] = []
    budget_blocked_ids: list[str] = []
    for comp in components:
        if comp.get("status") not in {"pending", "invalidated"}:
            continue
        deps = _component_dep_ids(comp)
        if not all(by_id.get(dep_id, {}).get("unit_passed") is True for dep_id in deps):
            continue
        comp_reserve = float(comp.get("reserved_usd") or comp.get("estimated_usd") or 0.0)
        if budget_cap is not None and committed_usd + comp_reserve > budget_cap + 1e-9:
            budget_blocked_ids.append(str(comp["component_id"]))
            continue
        record, sow_id = await asyncio.to_thread(
            _spawn_single_specialist_child,
            settings=settings,
            epic=epic,
            comp=comp,
            contract_files=contract_files,
        )
        committed_usd += comp_reserve
        await save_component(
            settings,
            epic_id,
            comp,
            expected_contract_digest=digest,
            child_mission_id=record.mission_id,
            sow_id=sow_id,
            status="queued",
            unit_passed=False,
        )
        spawned_ids.append(record.mission_id)
        if app is not None:
            await record_audit_event(
                app,
                mission_id=record.mission_id,
                agent_id="AGENT-44-ARCHITECT",
                service_name="orchestrator",
                event_type="EPIC_CONTRACT_PINNED",
                object_type="epic_contract",
                object_id=epic_id,
                payload_summary={
                    "contract_digest": digest,
                    "approved_by": (epic.get("metadata") or {}).get("rfc_approved_by"),
                },
            )
        if (
            start_lifecycle
            and app is not None
            and bool(getattr(settings, "auto_transition_enabled", False))
            and getattr(getattr(app, "state", None), "lifecycle_tasks", None) is not None
        ):
            import orchestrator.main as _main  # noqa: PLC0415

            _main.start_lifecycle_task(app, record.mission_id)

    next_state, epic_meta = _resolve_epic_spawn_outcome(
        components, spawned_ids, budget_blocked_ids
    )
    await asyncio.to_thread(
        storage_epics.upsert_project_epic,
        settings,
        project_id=pid,
        epic_id=epic_id,
        title=str(epic["title"]),
        state=next_state,
        metadata=epic_meta,
    )
    return await asyncio.to_thread(storage_epics.fetch_project_epic, settings, pid, epic_id) or {}


async def advance_epic_after_child(app: Any, mission_id: str) -> None:
    """Start the components that were waiting for *mission_id*, if it belongs to an epic."""
    settings = app.state.settings
    if not bool(getattr(settings, "multi_department_epics_enabled", False)):
        return
    try:
        mission = await asyncio.to_thread(storage.fetch_mission, settings, mission_id)
        metadata = mission.metadata if mission is not None else None
        epic_id = str((metadata or {}).get("epic_id") or "")
        if mission is None or not epic_id:
            return
        pid = normalize_project_id(str((metadata or {}).get("project_id") or mission.project_id))
        epic = await asyncio.to_thread(storage_epics.fetch_project_epic, settings, pid, epic_id)
        if epic is not None and str(epic.get("state")) in SPAWNABLE_EPIC_STATES:
            await spawn_ready_epic_child_missions(
                app=app, settings=settings, project_id=pid, epic_id=epic_id, start_lifecycle=True
            )
    except Exception:  # noqa: BLE001 - the finished mission must not fail because of its epic
        LOGGER.exception("could not advance the epic after mission %s", mission_id)


async def approve_epic_rfc(
    *,
    app: Any,
    settings: Any,
    project_id: str,
    epic_id: str,
    approved_by: str = "operator",
    spawn_children: bool = True,
    start_lifecycle: bool = False,
) -> dict[str, Any]:
    """Pin the frozen ``AGENT-44-ARCHITECT`` contract and advance the Epic."""
    pid = normalize_project_id(project_id)
    epic = await asyncio.to_thread(storage_epics.fetch_project_epic, settings, pid, epic_id)
    if epic is None:
        raise KeyError(f"Epic {epic_id!r} not found")
    if str(epic.get("state")) not in {"DRAFT_RFC", "AWAITING_RFC_APPROVAL"}:
        raise ValueError(f"This epic's contract is not waiting for approval (state: {epic.get('state')}).")
    digest = str(epic["contract_digest"])

    active_decisions = await asyncio.to_thread(
        storage_projects.list_project_decisions, settings, pid
    )
    conflicts = check_decision_conflicts(epic.get("contract") or {}, active_decisions)
    if conflicts:
        raise ValueError(f"Contract conflicts with pinned project decisions: {conflicts[0]['reason']}")

    await asyncio.to_thread(
        storage_projects.upsert_project_decision,
        settings,
        project_id=pid,
        decision_key=f"epic_contract:{epic_id}",
        title=f"Interface Contract RFC for {epic['title']}",
        value=digest,
        rationale=f"Approved and pinned by {approved_by}",
        source="owner",
        owner=approved_by,
        effective_revision=digest[:16],
        status="pinned",
        supersede_active=True,
    )
    for comp in epic.get("components") or []:
        await save_component(settings, epic_id, comp, expected_contract_digest=digest)

    proto = epic.get("prototype") or {}
    if epic.get("enable_designer_prototype") and not is_prototype_approved(proto):
        await asyncio.to_thread(
            storage_epics.upsert_project_epic,
            settings,
            project_id=pid,
            epic_id=epic_id,
            title=str(epic["title"]),
            state="AWAITING_PROTOTYPE_SIGNOFF",
            metadata={"rfc_approved_by": approved_by},
        )
        return await asyncio.to_thread(storage_epics.fetch_project_epic, settings, pid, epic_id) or {}

    await asyncio.to_thread(
        storage_epics.upsert_project_epic,
        settings,
        project_id=pid,
        epic_id=epic_id,
        title=str(epic["title"]),
        state="IN_PROGRESS",
        metadata={"rfc_approved_by": approved_by},
    )
    if spawn_children:
        return await spawn_ready_epic_child_missions(
            app=app,
            settings=settings,
            project_id=pid,
            epic_id=epic_id,
            start_lifecycle=start_lifecycle,
        )
    return await asyncio.to_thread(storage_epics.fetch_project_epic, settings, pid, epic_id) or {}


async def review_epic_prototype_view(
    *,
    app: Any,
    settings: Any,
    project_id: str,
    epic_id: str,
    view_id: str,
    decision: str,
    comment: str | None = None,
    reviewer: str = "operator",
    spawn_children: bool = True,
    start_lifecycle: bool = False,
) -> dict[str, Any]:
    """Record ``AGENT-42-DESIGNER`` / operator per-view prototype approval and unlock spawning."""
    pid = normalize_project_id(project_id)
    epic = await asyncio.to_thread(storage_epics.fetch_project_epic, settings, pid, epic_id)
    if epic is None:
        raise KeyError(f"Epic {epic_id!r} not found")
    proto = epic.get("prototype") or {}
    if not proto:
        raise ValueError(f"Epic {epic_id!r} does not have an active prototype revision")
    updated_proto = review_prototype_view(
        proto,
        view_id,
        decision=decision,
        comment=comment,
        reviewer=reviewer,
    )
    next_state = str(epic["state"])
    if is_prototype_approved(updated_proto) and next_state == "AWAITING_PROTOTYPE_SIGNOFF":
        next_state = "IN_PROGRESS"
    await asyncio.to_thread(
        storage_epics.upsert_project_epic,
        settings,
        project_id=pid,
        epic_id=epic_id,
        title=str(epic["title"]),
        state=next_state,
        prototype=updated_proto,
    )
    if next_state == "IN_PROGRESS" and spawn_children:
        return await spawn_ready_epic_child_missions(
            app=app,
            settings=settings,
            project_id=pid,
            epic_id=epic_id,
            start_lifecycle=start_lifecycle,
        )
    return await asyncio.to_thread(storage_epics.fetch_project_epic, settings, pid, epic_id) or {}


async def amend_epic_contract(
    *,
    settings: Any,
    project_id: str,
    epic_id: str,
    changed_component_id: str,
    proposed_endpoints: list[dict[str, Any]],
    base_contract_digest: str,
) -> dict[str, Any]:
    """Apply a change-order contract amendment and selectively invalidate transitive dependents."""
    pid = normalize_project_id(project_id)
    epic = await asyncio.to_thread(storage_epics.fetch_project_epic, settings, pid, epic_id)
    if epic is None:
        raise KeyError(f"Epic {epic_id!r} not found")
    current_digest = str(epic.get("contract_digest") or "")
    base_sow_like = {
        "acceptance_criteria": [f"{e['method']} {e['path']}" for e in (epic["contract"].get("api_endpoints") or [])],
        "deliverables": list((epic["contract"].get("component_subpaths") or {}).values()),
    }
    prop_sow_like = {
        "acceptance_criteria": [f"{e.get('method', 'GET')} {e.get('path', '/')}" for e in proposed_endpoints],
        "deliverables": list((epic["contract"].get("component_subpaths") or {}).values()),
    }
    diff = compute_change_order_diff(
        base_sow_like,
        prop_sow_like,
        base_digest=base_contract_digest,
        current_base_digest=current_digest,
    )
    components = epic.get("components") or []
    new_contract = draft_epic_interface_contract(
        project_id=pid,
        title=str(epic["title"]),
        prompt=str((epic.get("metadata") or {}).get("prompt") or ""),
        components=components,
        api_endpoints=proposed_endpoints,
        sql_migrations=epic["contract"].get("sql_migrations"),
    )
    prior_results = {
        str(c["component_id"]): {"status": c["status"], "passed": bool(c["unit_passed"])}
        for c in components
    }
    dag_nodes = [
        {
            "component_id": c["component_id"],
            "output_revision": current_digest,
            "depends_on": [
                {"component_id": d["component_id"], "expected_output_revision": current_digest}
                if isinstance(d, dict)
                else str(d)
                for d in (c.get("depends_on") or [])
            ],
        }
        for c in components
    ]
    invalidated_map = invalidate_dependent_components(dag_nodes, changed_component_id, prior_results)
    for comp in components:
        cid = str(comp["component_id"])
        inv = invalidated_map.get(cid) or {}
        is_inv = inv.get("status") == "invalidated"
        await save_component(
            settings,
            epic_id,
            comp,
            expected_contract_digest=str(new_contract["contract_digest"]),
            status="invalidated" if is_inv else str(comp["status"]),
            unit_passed=False if is_inv else bool(comp["unit_passed"]),
        )
    await asyncio.to_thread(
        storage_epics.upsert_project_epic,
        settings,
        project_id=pid,
        epic_id=epic_id,
        title=str(epic["title"]),
        state="AWAITING_RFC_APPROVAL" if epic.get("require_human_rfc_approval") else "IN_PROGRESS",
        contract_digest=str(new_contract["contract_digest"]),
        contract=new_contract,
        metadata={"last_change_order_diff": diff},
    )
    return await asyncio.to_thread(storage_epics.fetch_project_epic, settings, pid, epic_id) or {}


def _collect_child_component_files(
    settings: Any,
    comp: dict[str, Any],
) -> tuple[dict[str, str], bool, dict[str, Any]]:
    child_id = str(comp.get("child_mission_id") or "").strip()
    if not child_id:
        return {}, False, {"passed": False, "violations": ["child mission not spawned"]}
    mission = storage.fetch_mission(settings, child_id)
    if mission is None:
        return {}, False, {"passed": False, "violations": [f"child mission {child_id} missing"]}
    meta = mission.metadata if isinstance(mission.metadata, dict) else {}
    files_map: dict[str, str] = {}
    ws = workspace_from_mission_metadata(meta, settings=settings)
    if ws is not None:
        base_ref = ws.base_commit or "baseline"
        for rel in ws.modified_files(base_ref):
            try:
                files_map[rel] = ws.read_file(rel)
            except FileNotFoundError:
                continue
    if not files_map:
        gen = meta.get("generated_output")
        code = str((gen or {}).get("generated_code") or (gen or {}).get("code") or "") if isinstance(gen, dict) else ""
        for entry in parse_file_tree(code):
            files_map[entry["path"]] = entry["content"]
    ownership = verify_disjoint_component_ownership(
        subpath=str(comp["subpath"]),
        modified_paths=list(files_map.keys()),
    )
    unit_ok = mission.state == MissionState.complete and ownership["passed"] and bool(files_map)
    return files_map, unit_ok, ownership


async def _run_epic_e2e_sandbox_verification(
    *,
    settings: Any,
    assembled_dir: Path,
    components: list[dict[str, Any]],
) -> dict[str, Any]:
    docker_bin = str(getattr(settings, "docker_bin", "docker") or "docker")
    compose_note: str | None = None
    if bool(getattr(settings, "epic_compose_e2e_enabled", False)) and len(components) >= 2:
        svc_specs: list[ComposeServiceSpec] = []
        any_configured_cmd = False
        for idx, comp in enumerate(components):
            lang = str(comp.get("target_language") or "python").lower()
            img = (
                "thefactory/sandbox-browser:1"
                if lang in {"typescript", "javascript"}
                else "thefactory/sandbox-test-python:1"
            )
            raw_cm = comp.get("metadata")
            comp_meta: dict[str, Any] = raw_cm if isinstance(raw_cm, dict) else {}
            configured_cmd = str(
                comp_meta.get("e2e_command") or comp_meta.get("test_command") or ""
            ).strip()
            if configured_cmd:
                any_configured_cmd = True
                cmd = configured_cmd
            else:
                cmd = _default_compose_check_command(lang)
            svc_specs.append(
                ComposeServiceSpec(
                    name=f"svc{idx}",
                    base_image=img,
                    command=cmd,
                    subpath=str(comp.get("subpath") or ""),
                    memory_mb=256,
                )
            )
        spec = SandboxComposeSpec(
            workspace_dir=assembled_dir,
            services=tuple(svc_specs),
            runner_service=svc_specs[-1].name,
            timeout_seconds=45,
            memory_mb=256,
            docker_bin=docker_bin,
        )
        res = await run_compose_spec_in_sandbox(spec)
        compose_note = res.infrastructure_error
        if not res.infrastructure_error:
            return {
                "passed": bool(res.succeeded),
                # Without a configured test command the containers only check that files exist.
                "backend_mode": "real" if any_configured_cmd else "fixture",
                "real_integration_verified": bool(res.succeeded and any_configured_cmd),
                "compose_test_command_status": "EXECUTED" if any_configured_cmd else "NOT_EXECUTED",
                "exit_code": res.exit_code,
                "stderr_preview": res.stderr[:400],
                "scenarios": len(svc_specs),
            }

    # Safe single-container contract-verified fallback when compose bridge networking is off
    res = await run_in_sandbox(
        docker_bin=docker_bin,
        workspace_dir=assembled_dir,
        base_image="thefactory/sandbox-test-python:1",
        command="python3 -c \"import json, pathlib; assert pathlib.Path('contracts/openapi.json').is_file()\"",
        timeout_seconds=25,
        memory_mb=256,
    )
    honest, _ = assert_integration_honesty(
        backend_mode="fixture",
        claimed_real_integration=False,
    )
    passed = bool(res.succeeded and honest)
    return {
        "passed": passed,
        "status": "error" if res.infrastructure_error else ("passed" if passed else "failed"),
        "backend_mode": "fixture",
        "real_integration_verified": False,
        "exit_code": res.exit_code,
        "infrastructure_note": res.infrastructure_error,
        "compose_unavailable": compose_note,
        "scenarios": 1,
    }


async def verify_epic_integration(
    *,
    app: Any,
    settings: Any,
    project_id: str,
    epic_id: str,
) -> dict[str, Any]:
    """Assemble child component outputs and run ``AGENT-10-TESTER`` schema, SQL, and E2E checks."""
    pid = normalize_project_id(project_id)
    with (
        project_log_context(pid),
        epic_log_context(epic_id),
        correlation_log_context(f"epic:{epic_id}"),
        start_linked_span("epic.verify_integration", attributes={"project_id": pid, "epic_id": epic_id}),
    ):
        return await _verify_epic_integration_impl(
            app=app, settings=settings, pid=pid, epic_id=epic_id
        )


async def _components_ready_to_verify(
    app: Any, settings: Any, epic: dict[str, Any]
) -> list[dict[str, Any]]:
    """Refresh component progress, and refuse to verify while any is still being built."""
    components = await reconcile_epic_components(settings, epic, _collect_child_component_files)
    waiting = unfinished_component_ids(components)
    if not waiting:
        return components
    if str(epic.get("state")) in SPAWNABLE_EPIC_STATES:
        await spawn_ready_epic_child_missions(
            app=app,
            settings=settings,
            project_id=str(epic["project_id"]),
            epic_id=str(epic["epic_id"]),
            start_lifecycle=True,
        )
    raise EpicNotReadyError(f"These components are not finished yet: {', '.join(waiting)}.")


async def _verify_epic_integration_impl(
    *,
    app: Any,
    settings: Any,
    pid: str,
    epic_id: str,
) -> dict[str, Any]:
    epic = await asyncio.to_thread(storage_epics.fetch_project_epic, settings, pid, epic_id)
    if epic is None:
        raise KeyError(f"Epic {epic_id!r} not found")

    contract = epic.get("contract") or {}
    digest = str(epic.get("contract_digest") or "")
    contract_files = materialize_frozen_contract_files(contract)
    components = await _components_ready_to_verify(app, settings, epic)

    integration_components: list[dict[str, Any]] = []
    discovered_consumers: list[dict[str, Any]] = []
    ownership_reports: dict[str, Any] = {}
    last_child_mission_id: str | None = None

    for comp in components:
        cid = str(comp["component_id"])
        files_map, unit_ok, ownership = await asyncio.to_thread(
            _collect_child_component_files, settings, comp
        )
        ownership_reports[cid] = ownership
        if comp.get("child_mission_id"):
            last_child_mission_id = str(comp["child_mission_id"])
        if str(comp.get("target_language") or "").lower() in {"typescript", "javascript"}:
            discovered_consumers.extend(
                extract_ui_api_consumers_from_files(
                    files_map,
                    component_id=cid,
                    fallback_consumers=contract.get("ui_consumers"),
                )
            )
        merged_files = {**contract_files, **files_map}
        integration_components.append(
            {
                "component_id": cid,
                "depends_on": [
                    str(d.get("component_id") if isinstance(d, dict) else d)
                    for d in (comp.get("depends_on") or [])
                ],
                "unit_passed": unit_ok,
                "output_revision": digest,
                "files": merged_files,
            }
        )

    ws_parent_raw = workspace_root()
    ws_parent = Path(ws_parent_raw) if ws_parent_raw and Path(ws_parent_raw).is_dir() else None
    mig_report = _verify_sql_migrations_locally(list(contract.get("sql_migrations") or []))
    assembled_dir = await asyncio.to_thread(
        _materialize_assembled_components, pid, integration_components, ws_parent
    )
    try:
        e2e_res = await _run_epic_e2e_sandbox_verification(
            settings=settings,
            assembled_dir=assembled_dir,
            components=components,
        )
    finally:
        await asyncio.to_thread(shutil.rmtree, assembled_dir, True)
    e2e_holder: dict[str, Any] = dict(e2e_res)

    report = await asyncio.to_thread(
        run_project_integration,
        project_id=pid,
        components=integration_components,
        api_endpoints=list(contract.get("api_endpoints") or []),
        ui_consumers=discovered_consumers or list(contract.get("ui_consumers") or []),
        migration_check=lambda _root: mig_report,
        e2e_check=lambda _root: e2e_res,
        workspace_root=ws_parent,
    )
    report["ownership_reports"] = ownership_reports
    report["tester_agent_id"] = "AGENT-10-TESTER"
    passed = bool(report["integration_passed"])
    next_state = "COMPLETE" if passed else "BLOCKED"
    record_epic_integration("passed" if passed else "blocked")
    log_fn = LOGGER.info if passed else LOGGER.warning
    log_fn(
        "epic integration verification finished",
        extra={
            "project_id": pid,
            "epic_id": epic_id,
            "integration_passed": passed,
            "backend_mode": e2e_holder.get("backend_mode", "fixture"),
        },
    )

    await asyncio.to_thread(
        storage_epics.upsert_project_epic,
        settings,
        project_id=pid,
        epic_id=epic_id,
        title=str(epic["title"]),
        state=next_state,
        integration_report=report,
    )
    if app is not None and last_child_mission_id:
        await record_audit_event(
            app,
            mission_id=last_child_mission_id,
            agent_id="AGENT-10-TESTER",
            service_name="orchestrator",
            event_type="EPIC_INTEGRATION_VERIFIED",
            object_type="project_epic",
            object_id=epic_id,
            payload_summary={
                "integration_passed": report["integration_passed"],
                "backend_mode": e2e_holder.get("backend_mode", "fixture"),
            },
        )
    return await asyncio.to_thread(storage_epics.fetch_project_epic, settings, pid, epic_id) or {}

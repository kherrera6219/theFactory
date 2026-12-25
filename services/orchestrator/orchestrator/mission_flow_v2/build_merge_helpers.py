"""Pod group standard production, delivery quarantine, and verified build-artifact export helpers."""

from __future__ import annotations

import asyncio
import logging
import os
import re
import shutil
from pathlib import Path
from typing import Any

from .. import build_artifacts as build_artifact_support
from ..mission_flow import (
    CEO_AGENT_ID,
    append_chain_event,
    resolve_pod_manager_agent_id,
    with_chain_defaults,
)
from ..models import MissionState
from .base import (
    _chain_event_exists,
    _mission_context,
    _pod_key_for_manager,
    _record_artifact,
    _validate_agent_id,
)
from .phases_intake import _persist_metadata

LOGGER = logging.getLogger(__name__)


def _pb() -> Any:
    """Resolve the live ``phases_build`` module so test monkeypatches apply."""
    from . import phases_build as mod

    return mod


async def _persist_runtime_phase_artifact(
    *,
    settings: Any,
    mission: Any,
    event_type: str,
) -> Any:
    pb = _pb()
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
        pb._pkg().storage.update_mission_metadata,
        settings,
        mission.mission_id,
        metadata,
    )
    return updated or mission


def _collect_pod_static_audit_summary(
    *,
    generated_output: dict[str, Any] | None,
    mission_id: str,
    pod_name: str,
    requested_target_language: str | None,
) -> dict[str, Any]:
    static_audit_summary: dict[str, Any] = {}
    if not (
        isinstance(generated_output, dict)
        and str(generated_output.get("generated_code") or "").strip()
    ):
        return static_audit_summary
    try:
        from ..cross_file_check import check_browser_bundle

        cf_issues = check_browser_bundle(
            str(generated_output.get("generated_code") or ""),
        )
        static_audit_summary["cross_file_issue_count"] = len(cf_issues or [])
        static_audit_summary["cross_file_issues"] = list(cf_issues or [])[:5]
    except Exception as exc:  # noqa: BLE001
        LOGGER.warning(
            "cross-file static audit failed for mission %s (%s): %s",
            mission_id,
            pod_name,
            exc,
        )
        static_audit_summary["cross_file_audit_error"] = f"{type(exc).__name__}: {exc}"
    try:
        from ..security_engineering import static_security_crypto_audit

        sec_static = static_security_crypto_audit(
            generated_output,
            language=str(generated_output.get("language") or requested_target_language or ""),
        )
        static_audit_summary["security_high_critical_count"] = int(
            sec_static.get("high_critical_count") or 0
        )
        static_audit_summary["security_finding_count"] = len(
            sec_static.get("findings") or []
        )
    except Exception as exc:  # noqa: BLE001
        LOGGER.warning(
            "static security/crypto audit failed for mission %s (%s): %s",
            mission_id,
            pod_name,
            exc,
        )
        static_audit_summary["security_audit_error"] = f"{type(exc).__name__}: {exc}"
    return static_audit_summary


def _record_pod_standard_events(
    *,
    metadata: dict[str, Any],
    pod_name: str,
    pod_manager_agent_id: str,
    standard: dict[str, Any],
    canonical_count: int,
) -> None:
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


async def _produce_pod_group_standard(
    *,
    app: Any,
    settings: Any,
    validator: Any,
    emit_state_event_fn: Any,
    mission: Any,
) -> Any:
    pb = _pb()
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
        pb._pkg().storage.list_logicnodes,
        settings,
        mission.mission_id,
        500,
    )
    logicnodes = raw_logicnodes if isinstance(raw_logicnodes, list) else []
    standard = await pb._pkg().generate_pod_group_standard(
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
    _record_pod_standard_events(
        metadata=metadata,
        pod_name=pod_name,
        pod_manager_agent_id=pod_manager_agent_id,
        standard=standard,
        canonical_count=canonical_count,
    )
    await pb._pkg().record_audit_event(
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

    raw_gen_output = metadata.get("generated_output")
    generated_output = raw_gen_output if isinstance(raw_gen_output, dict) else None
    static_audit_summary = _collect_pod_static_audit_summary(
        generated_output=generated_output,
        mission_id=mission.mission_id,
        pod_name=pod_name,
        requested_target_language=mission.requested_target_language,
    )
    pod_audit_ctx = _mission_context(mission, metadata)
    if static_audit_summary:
        pod_audit_ctx["static_audit_summary"] = static_audit_summary
    pod_audit = await pb.generate_pod_audit_verdict(
        mission_id=mission.mission_id,
        pod_name=pod_name,
        mission_context=pod_audit_ctx,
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
        await pb._pkg().record_audit_event(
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
        await pb._send_delta_audit_verdict(
            settings=settings,
            mission_id=mission.mission_id,
            pod_name=pod_name,
            pod_manager_agent_id=pod_manager_agent_id,
            pod_audit=pod_audit,
        )
    return persisted_mission


def _has_blocked_qc_report(metadata: dict[str, Any]) -> bool:
    qc = metadata.get("runtime_qc_report")
    if not isinstance(qc, dict):
        return False
    verdict = str(qc.get("verdict") or "").strip().upper()
    if verdict in {"FAILED", "FAIL", "BLOCKED", "ERROR"}:
        return True
    preservation = qc.get("preservation_report")
    if isinstance(preservation, dict):
        p_verdict = str(preservation.get("verdict") or "").strip().upper()
        if p_verdict in {"REGRESSED", "UNVERIFIABLE", "FAILED", "FAIL", "BLOCKED"}:
            return True
    return False


def _has_blocked_chain_event(metadata: dict[str, Any]) -> bool:
    chain = metadata.get("chain_of_custody")
    if not isinstance(chain, list):
        return False
    blocked = False
    for item in chain:
        if not isinstance(item, dict):
            continue
        ev = str(item.get("event_type") or "").strip().upper()
        if ev in {"MISSION_COMPLETION_BLOCKED", "MISSION_RUNTIME_QC_BLOCKED", "MISSION_FAILED"}:
            blocked = True
        elif ev in {"MISSION_COMPLETED", "MISSION_RUNTIME_QC_PASSED"}:
            blocked = False
    return blocked


def _is_blocked_delivery_metadata(
    metadata: dict[str, Any] | None,
    artifact_record: dict[str, Any] | None = None,
) -> bool:
    """Return True when build delivery output must be quarantined under ``.blocked/``."""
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
    return _has_blocked_qc_report(metadata) or _has_blocked_chain_event(metadata)


def quarantine_blocked_delivery(settings: Any, mission_id: str) -> Path | None:
    """Move any unverified delivery folder for ``mission_id`` into ``delivery_dir/.blocked/``."""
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


def _contained_delivery_path(mission_dir: Path, rel_path: str) -> Path:
    resolved_mission_dir = mission_dir.resolve()
    candidate_path = (mission_dir / rel_path).resolve()
    if (
        candidate_path != resolved_mission_dir
        and resolved_mission_dir not in candidate_path.parents
    ):
        return (mission_dir / os.path.basename(os.path.normpath(rel_path))).resolve()
    return candidate_path


def _export_workspace_to_disk(ws: Any, mission_dir: Path, mission_id: str) -> None:
    from ..workspace import _ensure_contained_path, _is_synthetic_generated_placeholder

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
        if dst_file != resolved_mission_dir and resolved_mission_dir not in dst_file.parents:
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


def _write_generated_code_to_disk(
    mission_dir: Path,
    artifact_text: str,
    manifest: dict[str, Any],
) -> None:
    from ..file_tree import parse_file_tree
    from ..workspace import _is_synthetic_generated_placeholder

    tree_files = parse_file_tree(str(artifact_text), max_files=10_000)
    if not tree_files:
        filename = os.path.basename(str(manifest.get("filename") or "generated.txt"))
        file_path = mission_dir / filename
        file_path.write_text(artifact_text, encoding="utf-8")
        LOGGER.info("Wrote generated code to %s", file_path)
        return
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
        candidate_path = _contained_delivery_path(mission_dir, rel_path)
        candidate_path.parent.mkdir(parents=True, exist_ok=True)
        candidate_path.write_text(item["content"], encoding="utf-8")
        LOGGER.info("Wrote generated tree file to %s", candidate_path)


def _write_source_bundle_to_disk(
    mission_dir: Path,
    artifact_text: str,
    manifest: dict[str, Any],
) -> None:
    pattern = re.compile(r"^## FILE (.+)$", re.MULTILINE)
    matches = list(pattern.finditer(artifact_text))
    if not matches:
        filename = os.path.basename(str(manifest.get("filename") or "inline_source.txt"))
        file_path = mission_dir / filename
        file_path.write_text(artifact_text, encoding="utf-8")
        LOGGER.info("Wrote inline source to %s", file_path)
        return
    for index, match in enumerate(matches):
        rel_path = re.sub(r"^[A-Za-z]:", "", str(match.group(1)).strip())
        file_path = _contained_delivery_path(mission_dir, rel_path)
        content_start = match.end()
        content_end = matches[index + 1].start() if index + 1 < len(matches) else len(artifact_text)
        content = artifact_text[content_start:content_end].lstrip("\r\n")
        file_path.parent.mkdir(parents=True, exist_ok=True)
        file_path.write_text(content, encoding="utf-8")
        LOGGER.info("Wrote source bundle file to %s", file_path)


def _write_artifact_to_disk(
    settings: Any,
    mission_id: str,
    artifact_record: dict[str, Any],
    *,
    metadata: dict[str, Any] | None = None,
) -> None:
    try:
        raw_dir = getattr(settings, "delivery_dir", None)
        if not isinstance(raw_dir, (str, Path)) or not str(raw_dir).strip():
            return
        safe_id = Path(str(mission_id)).name
        if not safe_id or safe_id in {".", ".."}:
            return
        delivery_dir = Path(raw_dir)
        if _is_blocked_delivery_metadata(metadata, artifact_record):
            mission_dir = delivery_dir / ".blocked" / safe_id
            live_dir = delivery_dir / safe_id
            if live_dir.exists():
                shutil.rmtree(live_dir, ignore_errors=True)
        else:
            mission_dir = delivery_dir / safe_id
        mission_dir.mkdir(parents=True, exist_ok=True)

        from ..workspace import workspace_from_mission_metadata

        ws = workspace_from_mission_metadata(metadata, settings=settings)
        if ws is not None:
            _export_workspace_to_disk(ws, mission_dir, mission_id)
            return
        artifact_text = artifact_record.get("artifact_text")
        if not artifact_text:
            return
        manifest = artifact_record.get("manifest") or {}
        artifact_type = artifact_record.get("artifact_type")
        if artifact_type == "generated_code":
            _write_generated_code_to_disk(mission_dir, artifact_text, manifest)
        elif artifact_type == "source_bundle_package":
            _write_source_bundle_to_disk(mission_dir, artifact_text, manifest)
    except Exception as exc:
        LOGGER.warning("failed to write build artifact to disk for mission %s: %s", mission_id, exc)


async def _ensure_verified_build_artifact(
    *,
    app: Any,
    settings: Any,
    mission: Any,
) -> Any:
    pb = _pb()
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
        pb._pkg().storage.upsert_build_artifact,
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
    await asyncio.to_thread(
        pb._write_artifact_to_disk,
        settings,
        mission.mission_id,
        artifact_record,
        metadata=artifact_metadata,
    )
    await pb._pkg().record_audit_event(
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
        pb._pkg().storage.update_mission_metadata,
        settings,
        mission.mission_id,
        metadata,
    )
    return updated or mission

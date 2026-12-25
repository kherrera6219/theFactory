"""Delivery-phase documentation packs, deploy scaffolds, changelogs, PRs, and Neo4j sync."""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime
from typing import Any

from ..mission_flow import append_chain_event
from .base import _setting_bool

LOGGER = logging.getLogger(__name__)


async def _append_files_to_generated_output(
    *,
    ws: Any | None,
    metadata: dict[str, Any],
    generated_output: dict[str, Any],
    new_files: dict[str, str],
    commit_message: str,
    dedupe_tree: bool = False,
) -> None:
    """Commit *new_files* to *ws* and merge them into ``generated_output`` tree & file list."""
    from ..file_tree import parse_file_tree, serialize_file_tree

    if not new_files:
        return
    if ws is not None:
        await asyncio.to_thread(ws.write_files, new_files, message=commit_message)

    bundle_code = str(generated_output.get("generated_code") or "")
    existing_tree = parse_file_tree(bundle_code) if bundle_code else []
    if existing_tree:
        if dedupe_tree:
            existing_tree_lower = {
                str(item.get("path") or "").lower() for item in existing_tree
            }
            additions = [
                {"path": path, "content": content}
                for path, content in new_files.items()
                if path.lower() not in existing_tree_lower
            ]
            if additions:
                combined = [*existing_tree, *additions]
                generated_output["generated_code"] = serialize_file_tree(combined)
                generated_output["code"] = generated_output["generated_code"]
        else:
            combined = [
                *existing_tree,
                *({"path": path, "content": content} for path, content in new_files.items()),
            ]
            generated_output["generated_code"] = serialize_file_tree(combined)
            generated_output["code"] = generated_output["generated_code"]

    raw_files = generated_output.get("files")
    if isinstance(raw_files, list):
        existing_lower = {
            str(entry.get("path") or "").lower()
            for entry in raw_files
            if isinstance(entry, dict)
        }
        for rel_path, content in new_files.items():
            if rel_path.lower() not in existing_lower:
                raw_files.append({"path": rel_path, "content": content})
    metadata["generated_output"] = generated_output


def _meta_dict(metadata: dict[str, Any], key: str) -> dict[str, Any]:
    raw = metadata.get(key)
    return raw if isinstance(raw, dict) else {}


async def _maybe_add_documentation_pack(
    *,
    app: Any,
    settings: Any,
    mission: Any,
    ws: Any | None,
    metadata: dict[str, Any],
    generated_output: dict[str, Any],
    build_tier: str,
    output_mode: str,
    record_support_agent_action: Any,
) -> None:
    if not (
        bool(getattr(settings, "documentation_pack_enabled", True))
        and output_mode != "ANALYZE_ONLY"
        and not isinstance(metadata.get("documentation_pack"), dict)
        and isinstance(generated_output, dict)
    ):
        return
    try:
        from ..documentation_pack import generate_documentation_pack

        docs_pack = generate_documentation_pack(
            mission_id=mission.mission_id,
            metadata=metadata,
            generated_output=generated_output,
            build_tier=build_tier,
        )
        raw_doc_files = docs_pack.get("files")
        new_doc_files = raw_doc_files if isinstance(raw_doc_files, dict) else {}
        if new_doc_files:
            await _append_files_to_generated_output(
                ws=ws,
                metadata=metadata,
                generated_output=generated_output,
                new_files=new_doc_files,
                commit_message=f"mission {mission.mission_id}: add documentation pack ({build_tier})",
            )
        gen_paths = list(docs_pack.get("generated_paths") or [])
        metadata["documentation_pack"] = {
            "schema_version": docs_pack.get("schema_version"),
            "build_tier": docs_pack.get("build_tier"),
            "generated_paths": gen_paths,
            "skipped_existing_paths": docs_pack.get("skipped_existing_paths") or [],
        }
        append_chain_event(
            metadata,
            event_type="MISSION_DOCS_GENERATED",
            agent_id="AGENT-06-IS",
            details={
                "build_tier": build_tier,
                "generated_count": len(gen_paths),
                "generated_paths": gen_paths[:10],
            },
        )
        await record_support_agent_action(
            app,
            mission_id=mission.mission_id,
            mission=mission,
            agent_id="AGENT-06-IS",
            event_type="MISSION_DOCS_GENERATED",
            payload_summary={"build_tier": build_tier, "generated_count": len(gen_paths)},
        )
    except Exception as exc:
        LOGGER.warning(
            "documentation pack generation failed for %s: %s",
            mission.mission_id,
            type(exc).__name__,
        )


async def _maybe_add_deploy_scaffold(
    *,
    app: Any,
    mission: Any,
    ws: Any | None,
    metadata: dict[str, Any],
    generated_output: dict[str, Any],
    build_tier: str,
    output_mode: str,
    language: str,
    record_support_agent_action: Any,
) -> None:
    if not (
        build_tier in {"full_v1", "enterprise_grade"}
        and output_mode != "ANALYZE_ONLY"
        and not isinstance(metadata.get("deploy_scaffold"), dict)
        and isinstance(generated_output, dict)
    ):
        return
    try:
        from ..deploy_exporter import generate_deploy_scaffold

        raw_hw = metadata.get("hw_target_profile")
        scaffold = generate_deploy_scaffold(
            mission_id=mission.mission_id,
            language=language,
            generated_output=generated_output,
            hw_target_profile=raw_hw if isinstance(raw_hw, dict) else None,
            build_tier=build_tier,
        )
        raw_deploy_files = scaffold.get("files")
        new_deploy_files = raw_deploy_files if isinstance(raw_deploy_files, dict) else {}
        if new_deploy_files:
            await _append_files_to_generated_output(
                ws=ws,
                metadata=metadata,
                generated_output=generated_output,
                new_files=new_deploy_files,
                commit_message=f"mission {mission.mission_id}: add deploy scaffold ({build_tier})",
            )
        gen_paths = list(scaffold.get("generated_paths") or [])
        metadata["deploy_scaffold"] = {
            "schema_version": scaffold.get("schema_version"),
            "agent_id": scaffold.get("agent_id"),
            "target_profile": scaffold.get("target_profile"),
            "generated_paths": gen_paths,
            "skipped_existing_paths": scaffold.get("skipped_existing_paths") or [],
        }
        append_chain_event(
            metadata,
            event_type="MISSION_DEPLOY_ARTIFACTS_GENERATED",
            agent_id="AGENT-11-DEPLOY",
            details={
                "build_tier": build_tier,
                "target_profile": scaffold.get("target_profile"),
                "generated_paths": gen_paths,
            },
        )
        await record_support_agent_action(
            app,
            mission_id=mission.mission_id,
            mission=mission,
            agent_id="AGENT-11-DEPLOY",
            event_type="MISSION_DEPLOY_ARTIFACTS_GENERATED",
            payload_summary={"build_tier": build_tier, "generated_count": len(gen_paths)},
        )
    except Exception as exc:  # noqa: BLE001
        LOGGER.debug("deploy scaffold skipped for %s: %s", mission.mission_id, type(exc).__name__)


async def _maybe_run_dep_hygiene(
    *,
    app: Any,
    mission: Any,
    metadata: dict[str, Any],
    generated_output: dict[str, Any],
    build_tier: str,
    output_mode: str,
    language: str,
    record_support_agent_action: Any,
) -> None:
    if not (
        build_tier in {"full_v1", "enterprise_grade"}
        and output_mode != "ANALYZE_ONLY"
        and not isinstance(metadata.get("dependency_hygiene_report"), dict)
        and isinstance(generated_output, dict)
    ):
        return
    try:
        from ..dependency_absorption import run_dependency_hygiene_check

        dep_hygiene = run_dependency_hygiene_check(generated_output, language=language)
        metadata["dependency_hygiene_report"] = dep_hygiene
        passed = bool(dep_hygiene.get("passed", True))
        append_chain_event(
            metadata,
            event_type="MISSION_DEP_HYGIENE_CHECKED",
            agent_id="AGENT-39-DEPABS",
            details={
                "findings_count": dep_hygiene.get("findings_count", 0),
                "missing_manifest": bool(dep_hygiene.get("missing_manifest")),
                "passed": passed,
            },
        )
        await record_support_agent_action(
            app,
            mission_id=mission.mission_id,
            mission=mission,
            agent_id="AGENT-39-DEPABS",
            event_type="MISSION_DEP_HYGIENE_CHECKED",
            status="SUCCESS" if passed else "WARNING",
            payload_summary={
                "findings_count": dep_hygiene.get("findings_count", 0),
                "passed": passed,
            },
        )
    except Exception as exc:  # noqa: BLE001
        LOGGER.debug(
            "dependency hygiene check skipped for %s: %s", mission.mission_id, type(exc).__name__
        )


async def _maybe_add_vc_changelog(
    *,
    app: Any,
    mission: Any,
    ws: Any | None,
    metadata: dict[str, Any],
    generated_output: dict[str, Any],
    output_mode: str,
    record_support_agent_action: Any,
) -> None:
    if output_mode == "ANALYZE_ONLY" or isinstance(metadata.get("vc_changelog"), dict):
        return
    try:
        from ..github_pr_exporter import generate_vc_changelog

        vc_cl = generate_vc_changelog(mission.mission_id, metadata, ws=ws)
        metadata["vc_changelog"] = vc_cl
        cl_md = str(vc_cl.get("changelog_md") or "")
        if cl_md and isinstance(generated_output, dict):
            raw_files = generated_output.get("files")
            has_cl = isinstance(raw_files, list) and any(
                isinstance(f, dict) and str(f.get("path") or "").lower() == "changelog.md"
                for f in raw_files
            )
            if not has_cl:
                await _append_files_to_generated_output(
                    ws=ws,
                    metadata=metadata,
                    generated_output=generated_output,
                    new_files={"CHANGELOG.md": cl_md},
                    commit_message=f"mission {mission.mission_id}: add CHANGELOG.md",
                    dedupe_tree=True,
                )
        stray_count = len(vc_cl.get("stray_files") or [])
        payload = {"file_count": vc_cl.get("file_count", 0), "stray_file_count": stray_count}
        append_chain_event(
            metadata,
            event_type="MISSION_CHANGELOG_GENERATED",
            agent_id="AGENT-07-VC",
            details=payload,
        )
        await record_support_agent_action(
            app,
            mission_id=mission.mission_id,
            mission=mission,
            agent_id="AGENT-07-VC",
            event_type="MISSION_CHANGELOG_GENERATED",
            status="WARNING" if stray_count else "SUCCESS",
            payload_summary=payload,
        )
    except Exception as exc:  # noqa: BLE001
        LOGGER.debug(
            "VC changelog generation skipped for %s: %s", mission.mission_id, type(exc).__name__
        )


async def _generate_delivery_docs_and_exports(
    *,
    app: Any,
    settings: Any,
    mission: Any,
    metadata: dict[str, Any],
    generated_output: dict[str, Any],
    build_tier: str,
    output_mode: str,
    language: str,
) -> None:
    """Emit MIGRATION_NOTES.md, docs pack, deploy scaffold, dep hygiene, changelog, & PR."""
    from ..audit_events import record_support_agent_action as _record_sa
    from ..github_pr_exporter import export_mission_as_github_pr
    from ..sliced_execution import generate_migration_notes
    from ..workspace import workspace_from_mission_metadata

    migration_notes = generate_migration_notes(mission.mission_id, metadata)
    metadata["migration_notes_md"] = migration_notes
    ws = await asyncio.to_thread(workspace_from_mission_metadata, metadata, settings=settings)
    if ws is not None:
        try:
            await asyncio.to_thread(
                ws.write_files,
                {"MIGRATION_NOTES.md": migration_notes},
                message=f"mission {mission.mission_id}: add MIGRATION_NOTES.md",
            )
        except Exception as exc:
            LOGGER.warning(
                "failed to write MIGRATION_NOTES.md into workspace for %s: %s",
                mission.mission_id,
                type(exc).__name__,
            )

    await _maybe_add_documentation_pack(
        app=app,
        settings=settings,
        mission=mission,
        ws=ws,
        metadata=metadata,
        generated_output=generated_output,
        build_tier=build_tier,
        output_mode=output_mode,
        record_support_agent_action=_record_sa,
    )
    await _maybe_add_deploy_scaffold(
        app=app,
        mission=mission,
        ws=ws,
        metadata=metadata,
        generated_output=generated_output,
        build_tier=build_tier,
        output_mode=output_mode,
        language=language,
        record_support_agent_action=_record_sa,
    )
    await _maybe_run_dep_hygiene(
        app=app,
        mission=mission,
        metadata=metadata,
        generated_output=generated_output,
        build_tier=build_tier,
        output_mode=output_mode,
        language=language,
        record_support_agent_action=_record_sa,
    )
    await _maybe_add_vc_changelog(
        app=app,
        mission=mission,
        ws=ws,
        metadata=metadata,
        generated_output=generated_output,
        output_mode=output_mode,
        record_support_agent_action=_record_sa,
    )

    raw_pr = metadata.get("github_pr_export")
    if isinstance(raw_pr, dict) and raw_pr.get("enabled"):
        try:
            await export_mission_as_github_pr(
                mission.mission_id, metadata, redis_client=getattr(app.state, "redis", None)
            )
            metadata["migration_notes_md"] = generate_migration_notes(mission.mission_id, metadata)
        except ValueError:
            raise
        except Exception as exc:
            LOGGER.warning(
                "GitHub PR export failed for mission %s: %s",
                mission.mission_id,
                type(exc).__name__,
            )


async def _sync_delivered_mission_to_neo4j(
    *,
    settings: Any,
    mission: Any,
    metadata: dict[str, Any],
    generated_output: dict[str, Any],
    delivery_summary: dict[str, Any],
    build_tier: str,
    is_degraded: bool,
) -> None:
    """Mirror delivered mission summary and knowledge graph records to Neo4j if enabled."""
    if not _setting_bool(settings, "neo4j_enabled", False):
        return
    try:
        from .. import neo4j_store as _neo4j

        now_iso = datetime.now(UTC).isoformat()
        raw_files = generated_output.get("files") if isinstance(generated_output, dict) else []
        file_paths = [
            str(f.get("path"))
            for f in (raw_files or [])
            if isinstance(f, dict) and f.get("path")
        ][:100]
        rqc_rep = _meta_dict(metadata, "runtime_qc_report")
        sqc_rep = _meta_dict(metadata, "security_qc_report")
        rvr_rep = _meta_dict(metadata, "requirement_validation_report")
        exp_plan = _meta_dict(metadata, "expanded_role_plan")
        snap = _meta_dict(metadata, "knowledge_snapshot")
        summary_payload = {
            "delivery_title": delivery_summary.get("delivery_title"),
            "build_tier": build_tier,
            "target_language": mission.requested_target_language,
            "runtime_qc_verdict": rqc_rep.get("verdict"),
            "security_qc_verdict": sqc_rep.get("verdict"),
            "requirement_validation_verdict": rvr_rep.get("verdict"),
            "file_count": len(file_paths),
            "degraded": is_degraded,
        }
        knowledge_payload = {
            "title": delivery_summary.get("delivery_title"),
            "summary": delivery_summary.get("summary"),
            "target_language": mission.requested_target_language,
            "build_tier": build_tier,
            "knowledge_snapshot_id": snap.get("snapshot_id"),
            "expanded_roles": list(exp_plan.get("selected_roles") or []),
            "files": file_paths,
        }
        await asyncio.to_thread(
            _neo4j.upsert_audit_report,
            settings,
            mission.mission_id,
            f"delivery-{mission.mission_id}",
            "COMPLETE",
            summary_payload,
            now_iso,
        )
        await asyncio.to_thread(
            _neo4j.upsert_knowledge,
            settings,
            mission.mission_id,
            f"delivery-summary-{mission.mission_id}",
            knowledge_payload,
            now_iso,
        )
    except Exception as neo_exc:  # noqa: BLE001
        LOGGER.debug(
            "neo4j sync on delivered mission %s skipped: %s",
            mission.mission_id,
            neo_exc,
        )

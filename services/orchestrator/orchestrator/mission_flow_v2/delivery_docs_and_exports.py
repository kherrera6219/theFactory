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
    ws = await asyncio.to_thread(
        workspace_from_mission_metadata,
        metadata,
        settings=settings,
    )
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

    # Tiered Standard Documentation Pack (prototype_mvp / full_v1 / enterprise_grade).
    if (
        bool(getattr(settings, "documentation_pack_enabled", True))
        and output_mode != "ANALYZE_ONLY"
        and not isinstance(metadata.get("documentation_pack"), dict)
        and isinstance(generated_output, dict)
    ):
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
                    commit_message=(
                        f"mission {mission.mission_id}: add documentation pack ({build_tier})"
                    ),
                )
            metadata["documentation_pack"] = {
                "schema_version": docs_pack.get("schema_version"),
                "build_tier": docs_pack.get("build_tier"),
                "generated_paths": docs_pack.get("generated_paths") or [],
                "skipped_existing_paths": docs_pack.get("skipped_existing_paths") or [],
            }
            append_chain_event(
                metadata,
                event_type="MISSION_DOCS_GENERATED",
                agent_id="AGENT-06-IS",
                details={
                    "build_tier": build_tier,
                    "generated_count": len(docs_pack.get("generated_paths") or []),
                    "generated_paths": (docs_pack.get("generated_paths") or [])[:10],
                },
            )
            await _record_sa(
                app,
                mission_id=mission.mission_id,
                mission=mission,
                agent_id="AGENT-06-IS",
                event_type="MISSION_DOCS_GENERATED",
                payload_summary={
                    "build_tier": build_tier,
                    "generated_count": len(docs_pack.get("generated_paths") or []),
                },
            )
        except Exception as exc:
            LOGGER.warning(
                "documentation pack generation failed for %s: %s",
                mission.mission_id,
                type(exc).__name__,
            )

    # AGENT-11-DEPLOY: deploy scaffold (Dockerfile, .dockerignore, .env.example).
    if (
        build_tier in {"full_v1", "enterprise_grade"}
        and output_mode != "ANALYZE_ONLY"
        and not isinstance(metadata.get("deploy_scaffold"), dict)
        and isinstance(generated_output, dict)
    ):
        try:
            from ..deploy_exporter import generate_deploy_scaffold

            hw_profile = (
                metadata.get("hw_target_profile")
                if isinstance(metadata.get("hw_target_profile"), dict)
                else None
            )
            scaffold = generate_deploy_scaffold(
                mission_id=mission.mission_id,
                language=language,
                generated_output=generated_output,
                hw_target_profile=hw_profile,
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
                    commit_message=(
                        f"mission {mission.mission_id}: add deploy scaffold ({build_tier})"
                    ),
                )
            metadata["deploy_scaffold"] = {
                "schema_version": scaffold.get("schema_version"),
                "agent_id": scaffold.get("agent_id"),
                "target_profile": scaffold.get("target_profile"),
                "generated_paths": scaffold.get("generated_paths") or [],
                "skipped_existing_paths": scaffold.get("skipped_existing_paths") or [],
            }
            append_chain_event(
                metadata,
                event_type="MISSION_DEPLOY_ARTIFACTS_GENERATED",
                agent_id="AGENT-11-DEPLOY",
                details={
                    "build_tier": build_tier,
                    "target_profile": scaffold.get("target_profile"),
                    "generated_paths": scaffold.get("generated_paths") or [],
                },
            )
            await _record_sa(
                app,
                mission_id=mission.mission_id,
                mission=mission,
                agent_id="AGENT-11-DEPLOY",
                event_type="MISSION_DEPLOY_ARTIFACTS_GENERATED",
                payload_summary={
                    "build_tier": build_tier,
                    "generated_count": len(scaffold.get("generated_paths") or []),
                },
            )
        except Exception as exc:  # noqa: BLE001
            LOGGER.debug(
                "deploy scaffold skipped for %s: %s",
                mission.mission_id,
                type(exc).__name__,
            )

    # AGENT-39-DEPABS: zero-LLM dependency hygiene check on full_v1 / enterprise_grade.
    if (
        build_tier in {"full_v1", "enterprise_grade"}
        and output_mode != "ANALYZE_ONLY"
        and not isinstance(metadata.get("dependency_hygiene_report"), dict)
        and isinstance(generated_output, dict)
    ):
        try:
            from ..dependency_absorption import run_dependency_hygiene_check

            dep_hygiene = run_dependency_hygiene_check(generated_output, language=language)
            metadata["dependency_hygiene_report"] = dep_hygiene
            append_chain_event(
                metadata,
                event_type="MISSION_DEP_HYGIENE_CHECKED",
                agent_id="AGENT-39-DEPABS",
                details={
                    "findings_count": dep_hygiene.get("findings_count", 0),
                    "missing_manifest": bool(dep_hygiene.get("missing_manifest")),
                    "passed": bool(dep_hygiene.get("passed", True)),
                },
            )
            await _record_sa(
                app,
                mission_id=mission.mission_id,
                mission=mission,
                agent_id="AGENT-39-DEPABS",
                event_type="MISSION_DEP_HYGIENE_CHECKED",
                status="SUCCESS" if dep_hygiene.get("passed", True) else "WARNING",
                payload_summary={
                    "findings_count": dep_hygiene.get("findings_count", 0),
                    "passed": bool(dep_hygiene.get("passed", True)),
                },
            )
        except Exception as exc:  # noqa: BLE001
            LOGGER.debug(
                "dependency hygiene check skipped for %s: %s",
                mission.mission_id,
                type(exc).__name__,
            )

    # AGENT-07-VC: diff-grounded CHANGELOG.md entry, PR body, and stray-file audit.
    if output_mode != "ANALYZE_ONLY" and not isinstance(metadata.get("vc_changelog"), dict):
        try:
            from ..github_pr_exporter import generate_vc_changelog

            vc_cl = generate_vc_changelog(mission.mission_id, metadata, ws=ws)
            metadata["vc_changelog"] = vc_cl
            cl_md = str(vc_cl.get("changelog_md") or "")
            if cl_md and isinstance(generated_output, dict):
                raw_files = generated_output.get("files")
                has_cl = isinstance(raw_files, list) and any(
                    isinstance(f, dict)
                    and str(f.get("path") or "").lower() == "changelog.md"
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
            append_chain_event(
                metadata,
                event_type="MISSION_CHANGELOG_GENERATED",
                agent_id="AGENT-07-VC",
                details={
                    "file_count": vc_cl.get("file_count", 0),
                    "stray_file_count": len(vc_cl.get("stray_files") or []),
                },
            )
            await _record_sa(
                app,
                mission_id=mission.mission_id,
                mission=mission,
                agent_id="AGENT-07-VC",
                event_type="MISSION_CHANGELOG_GENERATED",
                status="WARNING" if vc_cl.get("stray_files") else "SUCCESS",
                payload_summary={
                    "file_count": vc_cl.get("file_count", 0),
                    "stray_file_count": len(vc_cl.get("stray_files") or []),
                },
            )
        except Exception as exc:  # noqa: BLE001
            LOGGER.debug(
                "VC changelog generation skipped for %s: %s",
                mission.mission_id,
                type(exc).__name__,
            )

    if isinstance(metadata.get("github_pr_export"), dict) and metadata[
        "github_pr_export"
    ].get("enabled"):
        try:
            await export_mission_as_github_pr(
                mission.mission_id,
                metadata,
                redis_client=getattr(app.state, "redis", None),
            )
            # Re-render migration notes if PR URL was added.
            metadata["migration_notes_md"] = generate_migration_notes(
                mission.mission_id, metadata
            )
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
        raw_files = (
            generated_output.get("files") if isinstance(generated_output, dict) else []
        )
        file_paths = [
            str(f.get("path"))
            for f in (raw_files or [])
            if isinstance(f, dict) and f.get("path")
        ][:100]
        rqc_rep = (
            metadata.get("runtime_qc_report")
            if isinstance(metadata.get("runtime_qc_report"), dict)
            else {}
        )
        sqc_rep = (
            metadata.get("security_qc_report")
            if isinstance(metadata.get("security_qc_report"), dict)
            else {}
        )
        rvr_rep = (
            metadata.get("requirement_validation_report")
            if isinstance(metadata.get("requirement_validation_report"), dict)
            else {}
        )
        exp_plan = (
            metadata.get("expanded_role_plan")
            if isinstance(metadata.get("expanded_role_plan"), dict)
            else {}
        )
        snap = (
            metadata.get("knowledge_snapshot")
            if isinstance(metadata.get("knowledge_snapshot"), dict)
            else {}
        )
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

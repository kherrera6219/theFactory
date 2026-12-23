from __future__ import annotations

import asyncio
import importlib
import logging
from typing import Any

from ..equivalence_verifier import (
    attach_behavioural_report,
    build_equivalence_report,
    mission_requires_equivalence,
)
from ..llm_delegation import (
    generate_compliance_assessment,
    generate_integration_tests,
    generate_security_analysis,
    generate_vc_commit_strategy,
)
from ..mission_flow import PM_AGENT_ID, append_chain_event, with_chain_defaults
from ..protocol_bus_emissions import OMEGA_MESSAGE_TYPE_KEY, PBLA_DELIVERY_HANDOFF
from ..security_compliance import (
    build_security_compliance_report,
    mission_requires_security_compliance,
)
from .base import (
    _chain_event_exists,
    _mission_context,
    _record_artifact,
    _setting_bool,
)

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


async def _send_omega_handoff(
    *,
    settings: Any,
    mission_id: str,
    pm_agent_id: str,
    delivery_summary: dict[str, Any],
    feature_contract: dict[str, Any] | None,
) -> None:
    """Broadcast the PM delivery handoff as a Protocol Omega message (PBLA-02).

    Non-blocking: failures are swallowed by the producer and by this wrapper so
    mission progression is never affected by a bus outage. Omega's bus schema is
    intentionally user-intent shaped (per the EDCP-02 deferral in
    ``protocol_bus_producer.py``) — do not extend ``OmegaPayload``; the handoff
    discriminator rides inside ``feature_contract``. The ``message_type``
    (``protocol_bus_emissions``) lets EDCP-02's charter handler filter this
    handoff out of the shared Omega broadcast channel.
    """
    from ..protocol_bus_producer import send_omega_message  # noqa: PLC0415

    try:
        await asyncio.to_thread(
            send_omega_message,
            settings=settings,
            sender=pm_agent_id,
            recipient="broadcast",
            user_intent=str(
                delivery_summary.get("delivery_title")
                or delivery_summary.get("summary")
                or "mission handoff"
            ),
            feature_contract={
                OMEGA_MESSAGE_TYPE_KEY: PBLA_DELIVERY_HANDOFF,
                **(feature_contract or {}),
            },
            correlation_id=f"omega-{mission_id}",
        )
    except Exception:
        LOGGER.warning(
            "Omega handoff dispatch failed for mission %s (non-blocking)",
            mission_id,
        )


async def _prepare_delivery_summary(
    *,
    app: Any,
    settings: Any,
    mission: Any,
) -> Any:
    metadata = with_chain_defaults(mission.metadata, mission.requested_target_language)
    mission_context = _mission_context(mission, metadata)
    _raw_gen = metadata.get("generated_output")
    generated_output: dict[str, Any] = _raw_gen if isinstance(_raw_gen, dict) else {}
    _raw_contract = metadata.get("mission_contract")
    mission_contract: dict[str, Any] = _raw_contract if isinstance(_raw_contract, dict) else {}

    build_artifacts = await asyncio.to_thread(
        _pkg().storage.list_build_artifacts,
        settings,
        mission.mission_id,
        50,
    )
    delivery_summary = await _pkg().generate_pm_delivery_summary(
        mission_context=mission_context,
        generated_output=generated_output,
        build_artifacts=build_artifacts,
        feature_contract=metadata.get("feature_contract") or {},
        mission_contract=mission_contract,
        runtime_qc_report=(
            metadata.get("runtime_qc_report")
            if isinstance(metadata.get("runtime_qc_report"), dict)
            else None
        ),
        preservation_report=(
            metadata.get("preservation_report")
            if isinstance(metadata.get("preservation_report"), dict)
            else None
        ),
    )
    is_degraded = (
        bool(metadata.get("generation_degraded"))
        or str((generated_output or {}).get("source") or "").strip().lower() == "fallback"
        or (
            isinstance(delivery_summary, dict)
            and str(delivery_summary.get("source") or "").strip().lower() == "fallback"
        )
    )
    if isinstance(delivery_summary, dict):
        delivery_summary["degraded"] = is_degraded
    if is_degraded:
        metadata["generation_degraded"] = True
    metadata["delivery_summary"] = delivery_summary

    # PBLA-02: broadcast the PM delivery handoff on the Omega lane (fire-and-forget).
    await _send_omega_handoff(
        settings=settings,
        mission_id=mission.mission_id,
        pm_agent_id=PM_AGENT_ID,
        delivery_summary=delivery_summary if isinstance(delivery_summary, dict) else {},
        feature_contract=metadata.get("feature_contract") or {},
    )

    # Phase 4 pre-analysis gates: AGENT-08-COMPLIANCE license scan & AGENT-40-TESTDATA boundary vectors.
    from ..audit_events import record_support_agent_action as _record_sa

    _deliv_build_tier = str(metadata.get("build_tier") or "full_v1").strip().lower()
    _deliv_output_mode = str(metadata.get("output_mode") or "").strip().upper()
    _deliv_lang = str(
        (generated_output or {}).get("language")
        or mission.requested_target_language
        or "python"
    ).strip().lower()

    _license_scan: dict[str, Any] | None = None
    if _deliv_output_mode != "ANALYZE_ONLY" and isinstance(generated_output, dict):
        try:
            from ..compliance_scanner import scan_license_compliance

            _license_scan = scan_license_compliance(generated_output, build_tier=_deliv_build_tier)
            metadata["license_compliance_report"] = _license_scan
            append_chain_event(
                metadata,
                event_type="MISSION_LICENSE_COMPLIANCE_CHECKED",
                agent_id="AGENT-08-COMPLIANCE",
                details={
                    "build_tier": _deliv_build_tier,
                    "manifests_scanned": _license_scan.get("manifests_scanned") or [],
                    "conflict_count": _license_scan.get("conflict_count", 0),
                    "passed": bool(_license_scan.get("passed", True)),
                },
            )
            await _record_sa(
                app,
                mission_id=mission.mission_id,
                mission=mission,
                agent_id="AGENT-08-COMPLIANCE",
                event_type="MISSION_LICENSE_COMPLIANCE_CHECKED",
                status="SUCCESS" if _license_scan.get("passed", True) else "WARNING",
                payload_summary={
                    "conflict_count": _license_scan.get("conflict_count", 0),
                    "passed": bool(_license_scan.get("passed", True)),
                },
            )
        except Exception as exc:  # noqa: BLE001
            LOGGER.debug("license compliance scan skipped for %s: %s", mission.mission_id, type(exc).__name__)

    _boundary_vectors: dict[str, Any] | None = None
    if _deliv_build_tier in {"full_v1", "enterprise_grade"} and _deliv_output_mode != "ANALYZE_ONLY":
        try:
            from ..testdata_agent import generate_boundary_test_vectors

            _boundary_vectors = generate_boundary_test_vectors(
                language=_deliv_lang,
                prompt=str(mission_context.get("prompt") or mission_context.get("user_prompt") or ""),
                feature_contract=(
                    metadata.get("feature_contract")
                    if isinstance(metadata.get("feature_contract"), dict)
                    else None
                ),
            )
            metadata["boundary_test_vectors"] = _boundary_vectors
            append_chain_event(
                metadata,
                event_type="MISSION_TESTDATA_VECTORS_READY",
                agent_id="AGENT-40-TESTDATA",
                details={
                    "language": _deliv_lang,
                    "vector_count": _boundary_vectors.get("vector_count", 0),
                },
            )
            await _record_sa(
                app,
                mission_id=mission.mission_id,
                mission=mission,
                agent_id="AGENT-40-TESTDATA",
                event_type="MISSION_TESTDATA_VECTORS_READY",
                payload_summary={
                    "language": _deliv_lang,
                    "vector_count": _boundary_vectors.get("vector_count", 0),
                },
            )
        except Exception as exc:  # noqa: BLE001
            LOGGER.debug("boundary test vectors skipped for %s: %s", mission.mission_id, type(exc).__name__)

    # Run independent delivery analyses concurrently (Security, VC, Tester, Compliance).
    _delivery_tasks: list[tuple[str, Any]] = []
    if not isinstance(metadata.get("security_analysis"), dict):
        _delivery_tasks.append(
            (
                "security",
                generate_security_analysis(
                    mission_id=mission.mission_id,
                    mission_context={
                        **mission_context,
                        "standards_dossier": metadata.get("standards_dossier"),
                        "security_architecture_spec": metadata.get("security_architecture_spec"),
                    },
                    generated_output=generated_output,
                    mission_contract=mission_contract,
                ),
            )
        )
    if not isinstance(metadata.get("vc_commit_strategy"), dict):
        _delivery_tasks.append(
            (
                "vc",
                generate_vc_commit_strategy(
                    mission_id=mission.mission_id,
                    mission_context=mission_context,
                    generated_output=generated_output,
                    delivery_summary=delivery_summary,
                ),
            )
        )
    if not isinstance(metadata.get("integration_tests"), dict):
        _delivery_tasks.append(
            (
                "tests",
                generate_integration_tests(
                    mission_id=mission.mission_id,
                    mission_context={
                        **mission_context,
                        **({"boundary_test_vectors": _boundary_vectors} if _boundary_vectors else {}),
                    },
                    generated_output=generated_output,
                    mission_contract=mission_contract,
                ),
            )
        )
    if not isinstance(metadata.get("compliance_assessment"), dict):
        _delivery_tasks.append(
            (
                "compliance",
                generate_compliance_assessment(
                    mission_id=mission.mission_id,
                    mission_context={
                        **mission_context,
                        "standards_dossier": metadata.get("standards_dossier"),
                        **({"license_scan": _license_scan} if _license_scan else {}),
                    },
                    generated_output=generated_output,
                    mission_contract=mission_contract,
                ),
            )
        )
    if _delivery_tasks:
        from ..audit_events import record_support_agent_action

        _delivery_results = await asyncio.gather(*(coro for _k, coro in _delivery_tasks))
        for (_task_key, _), _task_res in zip(_delivery_tasks, _delivery_results, strict=True):
            if _task_key == "security":
                metadata["security_analysis"] = _task_res
                append_chain_event(
                    metadata,
                    event_type="MISSION_SECURITY_ANALYSIS_COMPLETE",
                    agent_id="AGENT-05-SECURITY",
                    details={
                        "risk_level": _task_res.get("risk_level"),
                        "deployment_safe": _task_res.get("deployment_safe"),
                        "threat_count": len(_task_res.get("threats") or []),
                        "passed": _task_res.get("passed"),
                        "source": _task_res.get("source"),
                    },
                )
                await record_support_agent_action(
                    app,
                    mission_id=mission.mission_id,
                    mission=mission,
                    agent_id="AGENT-05-SECURITY",
                    event_type="MISSION_SECURITY_ANALYSIS_COMPLETE",
                    payload_summary={
                        "risk_level": _task_res.get("risk_level"),
                        "passed": _task_res.get("passed"),
                    },
                )
            elif _task_key == "vc":
                metadata["vc_commit_strategy"] = _task_res
                append_chain_event(
                    metadata,
                    event_type="MISSION_VC_COMMIT_STRATEGY_READY",
                    agent_id="AGENT-07-VC",
                    details={
                        "conventional_type": _task_res.get("conventional_type"),
                        "branch_name": _task_res.get("branch_name"),
                        "source": _task_res.get("source"),
                    },
                )
                await record_support_agent_action(
                    app,
                    mission_id=mission.mission_id,
                    mission=mission,
                    agent_id="AGENT-07-VC",
                    event_type="MISSION_VC_COMMIT_STRATEGY_READY",
                    payload_summary={
                        "conventional_type": _task_res.get("conventional_type"),
                        "branch_name": _task_res.get("branch_name"),
                    },
                )
            elif _task_key == "tests":
                metadata["integration_tests"] = _task_res
                append_chain_event(
                    metadata,
                    event_type="MISSION_INTEGRATION_TESTS_GENERATED",
                    agent_id="AGENT-10-TESTER",
                    details={
                        "test_filename": _task_res.get("test_filename"),
                        "test_case_count": len(_task_res.get("test_cases") or []),
                        "framework": _task_res.get("framework"),
                        "source": _task_res.get("source"),
                    },
                )
                await record_support_agent_action(
                    app,
                    mission_id=mission.mission_id,
                    mission=mission,
                    agent_id="AGENT-10-TESTER",
                    event_type="MISSION_INTEGRATION_TESTS_GENERATED",
                    payload_summary={
                        "test_filename": _task_res.get("test_filename"),
                        "test_case_count": len(_task_res.get("test_cases") or []),
                    },
                )
            elif _task_key == "compliance":
                if (
                    isinstance(_task_res, dict)
                    and _deliv_build_tier == "enterprise_grade"
                    and isinstance(_license_scan, dict)
                    and _license_scan.get("has_conflicts")
                ):
                    _task_res = dict(_task_res)
                    _task_res["passed"] = False
                    _notes = list(_task_res.get("regulatory_notes") or [])
                    _notes.append(
                        f"License compliance scan found {_license_scan.get('conflict_count', 0)} conflict(s) on enterprise_grade build."
                    )
                    _task_res["regulatory_notes"] = _notes
                metadata["compliance_assessment"] = _task_res
                append_chain_event(
                    metadata,
                    event_type="MISSION_COMPLIANCE_ASSESSMENT_COMPLETE",
                    agent_id="AGENT-08-COMPLIANCE",
                    details={
                        "compliance_status": _task_res.get("compliance_status"),
                        "passed": _task_res.get("passed"),
                        "note_count": len(_task_res.get("regulatory_notes") or []),
                        "source": _task_res.get("source"),
                    },
                )
                await record_support_agent_action(
                    app,
                    mission_id=mission.mission_id,
                    mission=mission,
                    agent_id="AGENT-08-COMPLIANCE",
                    event_type="MISSION_COMPLIANCE_ASSESSMENT_COMPLETE",
                    payload_summary={
                        "compliance_status": _task_res.get("compliance_status"),
                        "passed": _task_res.get("passed"),
                    },
                )

    # S2-08: Write pm_clarification into chain trace if present and not already written.
    pm_clarification = metadata.get("pm_clarification")
    if pm_clarification and not _chain_event_exists(metadata, "MISSION_CLARIFICATION_APPLIED"):
        append_chain_event(
            metadata,
            event_type="MISSION_CLARIFICATION_APPLIED",
            agent_id=PM_AGENT_ID,
            details={"clarification_length": len(str(pm_clarification))},
        )

    # S2-08: Write llm_usage_summary from cost ledger into metadata at delivery
    # and emit AGENT-04-ACCOUNTANT cost-efficiency report + >=75% budget warning.
    try:
        from ..audit_events import record_support_agent_action
        from ..llm_cost_ledger import build_cost_efficiency_report
        from ..llm_cost_ledger import get_mission_token_usage as _get_token_usage
        llm_usage_summary = await _get_token_usage(
            settings=settings, mission_id=mission.mission_id
        )
        metadata["llm_usage_summary"] = llm_usage_summary
        _cap_raw = metadata.get("max_spend_usd") or getattr(settings, "mission_default_spend_cap_usd", None)
        _sow_est = (
            (metadata.get("sow_estimate") or {}).get("estimated_cost_usd")
            if isinstance(metadata.get("sow_estimate"), dict)
            else None
        )
        _cost_report = build_cost_efficiency_report(
            mission_id=mission.mission_id,
            usage_summary=llm_usage_summary,
            cap_usd=float(_cap_raw) if _cap_raw is not None else None,
            estimated_cost_usd=float(_sow_est) if _sow_est is not None else None,
        )
        metadata["cost_efficiency_report"] = _cost_report
        _budget_info = _cost_report.get("budget_status") or {}
        if _budget_info.get("warning"):
            append_chain_event(
                metadata,
                event_type="MISSION_BUDGET_WARNING",
                agent_id="AGENT-04-ACCOUNTANT",
                details={
                    "spent_usd": _budget_info.get("spent_usd"),
                    "cap_usd": _budget_info.get("cap_usd"),
                    "pct_used": _budget_info.get("pct_used"),
                    "status": _budget_info.get("status"),
                },
            )
            await record_support_agent_action(
                app,
                mission_id=mission.mission_id,
                mission=mission,
                agent_id="AGENT-04-ACCOUNTANT",
                event_type="MISSION_BUDGET_WARNING",
                status="WARNING",
                payload_summary=_budget_info,
            )
        append_chain_event(
            metadata,
            event_type="MISSION_COST_EFFICIENCY_REPORTED",
            agent_id="AGENT-04-ACCOUNTANT",
            details={
                "total_cost_usd": _cost_report.get("total_cost_usd"),
                "total_tokens": _cost_report.get("total_tokens"),
                "call_count": _cost_report.get("call_count"),
                "budget_status": _budget_info.get("status"),
            },
        )
        await record_support_agent_action(
            app,
            mission_id=mission.mission_id,
            mission=mission,
            agent_id="AGENT-04-ACCOUNTANT",
            event_type="MISSION_COST_EFFICIENCY_REPORTED",
            payload_summary={
                "total_cost_usd": _cost_report.get("total_cost_usd"),
                "total_tokens": _cost_report.get("total_tokens"),
                "budget_status": _budget_info.get("status"),
            },
        )
    except Exception as exc:
        LOGGER.debug("failed to fetch llm_usage_summary for %s: %s", mission.mission_id, exc)

    # Phase 7: Generate MIGRATION_NOTES.md and (when explicitly opted in) create a GitHub PR.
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
        and str(metadata.get("output_mode") or "").strip().upper() != "ANALYZE_ONLY"
        and not isinstance(metadata.get("documentation_pack"), dict)
        and isinstance(generated_output, dict)
    ):
        try:
            from ..documentation_pack import generate_documentation_pack
            from ..file_tree import parse_file_tree, serialize_file_tree

            build_tier = str(metadata.get("build_tier") or "full_v1").strip().lower()
            docs_pack = generate_documentation_pack(
                mission_id=mission.mission_id,
                metadata=metadata,
                generated_output=generated_output,
                build_tier=build_tier,
            )
            new_doc_files = docs_pack.get("files") if isinstance(docs_pack.get("files"), dict) else {}
            if new_doc_files:
                if ws is not None:
                    await asyncio.to_thread(
                        ws.write_files,
                        new_doc_files,
                        message=f"mission {mission.mission_id}: add documentation pack ({build_tier})",
                    )
                bundle_code = str(generated_output.get("generated_code") or "")
                existing_tree = parse_file_tree(bundle_code) if bundle_code else []
                if existing_tree:
                    combined_items = [
                        *existing_tree,
                        *({"path": p, "content": c} for p, c in new_doc_files.items()),
                    ]
                    generated_output["generated_code"] = serialize_file_tree(combined_items)
                    generated_output["code"] = generated_output["generated_code"]
                raw_files = generated_output.get("files")
                if isinstance(raw_files, list):
                    existing_paths = {
                        str(f.get("path") or "").lower()
                        for f in raw_files
                        if isinstance(f, dict)
                    }
                    for rel_path, content in new_doc_files.items():
                        if rel_path.lower() not in existing_paths:
                            raw_files.append({"path": rel_path, "content": content})
                metadata["generated_output"] = generated_output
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
            from ..audit_events import record_support_agent_action

            await record_support_agent_action(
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

    # AGENT-11-DEPLOY: deploy scaffold (Dockerfile, .dockerignore, .env.example) for full_v1 / enterprise_grade.
    if (
        _deliv_build_tier in {"full_v1", "enterprise_grade"}
        and _deliv_output_mode != "ANALYZE_ONLY"
        and not isinstance(metadata.get("deploy_scaffold"), dict)
        and isinstance(generated_output, dict)
    ):
        try:
            from ..deploy_exporter import generate_deploy_scaffold
            from ..file_tree import parse_file_tree, serialize_file_tree

            scaffold = generate_deploy_scaffold(
                mission_id=mission.mission_id,
                language=_deliv_lang,
                generated_output=generated_output,
                hw_target_profile=(
                    metadata.get("hw_target_profile")
                    if isinstance(metadata.get("hw_target_profile"), dict)
                    else None
                ),
                build_tier=_deliv_build_tier,
            )
            new_deploy_files = scaffold.get("files") if isinstance(scaffold.get("files"), dict) else {}
            if new_deploy_files:
                if ws is not None:
                    await asyncio.to_thread(
                        ws.write_files,
                        new_deploy_files,
                        message=f"mission {mission.mission_id}: add deploy scaffold ({_deliv_build_tier})",
                    )
                bundle_code = str(generated_output.get("generated_code") or "")
                existing_tree = parse_file_tree(bundle_code) if bundle_code else []
                if existing_tree:
                    combined = [
                        *existing_tree,
                        *({"path": p, "content": c} for p, c in new_deploy_files.items()),
                    ]
                    generated_output["generated_code"] = serialize_file_tree(combined)
                    generated_output["code"] = generated_output["generated_code"]
                raw_files = generated_output.get("files")
                if isinstance(raw_files, list):
                    existing_lower = {
                        str(f.get("path") or "").lower() for f in raw_files if isinstance(f, dict)
                    }
                    for rel_path, content in new_deploy_files.items():
                        if rel_path.lower() not in existing_lower:
                            raw_files.append({"path": rel_path, "content": content})
                metadata["generated_output"] = generated_output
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
                    "build_tier": _deliv_build_tier,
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
                    "build_tier": _deliv_build_tier,
                    "generated_count": len(scaffold.get("generated_paths") or []),
                },
            )
        except Exception as exc:  # noqa: BLE001
            LOGGER.debug("deploy scaffold skipped for %s: %s", mission.mission_id, type(exc).__name__)

    # AGENT-39-DEPABS: zero-LLM dependency hygiene check on full_v1 / enterprise_grade.
    if (
        _deliv_build_tier in {"full_v1", "enterprise_grade"}
        and _deliv_output_mode != "ANALYZE_ONLY"
        and not isinstance(metadata.get("dependency_hygiene_report"), dict)
        and isinstance(generated_output, dict)
    ):
        try:
            from ..dependency_absorption import run_dependency_hygiene_check

            _dep_hygiene = run_dependency_hygiene_check(generated_output, language=_deliv_lang)
            metadata["dependency_hygiene_report"] = _dep_hygiene
            append_chain_event(
                metadata,
                event_type="MISSION_DEP_HYGIENE_CHECKED",
                agent_id="AGENT-39-DEPABS",
                details={
                    "findings_count": _dep_hygiene.get("findings_count", 0),
                    "missing_manifest": bool(_dep_hygiene.get("missing_manifest")),
                    "passed": bool(_dep_hygiene.get("passed", True)),
                },
            )
            await _record_sa(
                app,
                mission_id=mission.mission_id,
                mission=mission,
                agent_id="AGENT-39-DEPABS",
                event_type="MISSION_DEP_HYGIENE_CHECKED",
                status="SUCCESS" if _dep_hygiene.get("passed", True) else "WARNING",
                payload_summary={
                    "findings_count": _dep_hygiene.get("findings_count", 0),
                    "passed": bool(_dep_hygiene.get("passed", True)),
                },
            )
        except Exception as exc:  # noqa: BLE001
            LOGGER.debug("dependency hygiene check skipped for %s: %s", mission.mission_id, type(exc).__name__)

    # AGENT-07-VC: diff-grounded CHANGELOG.md entry, PR body, and stray-file audit.
    if _deliv_output_mode != "ANALYZE_ONLY" and not isinstance(metadata.get("vc_changelog"), dict):
        try:
            from ..file_tree import parse_file_tree, serialize_file_tree
            from ..github_pr_exporter import generate_vc_changelog

            _vc_cl = generate_vc_changelog(mission.mission_id, metadata, ws=ws)
            metadata["vc_changelog"] = _vc_cl
            cl_md = str(_vc_cl.get("changelog_md") or "")
            if cl_md and isinstance(generated_output, dict):
                raw_files = generated_output.get("files")
                has_cl = isinstance(raw_files, list) and any(
                    isinstance(f, dict) and str(f.get("path") or "").lower() == "changelog.md"
                    for f in raw_files
                )
                if not has_cl:
                    if ws is not None:
                        await asyncio.to_thread(
                            ws.write_files,
                            {"CHANGELOG.md": cl_md},
                            message=f"mission {mission.mission_id}: add CHANGELOG.md",
                        )
                    bundle_code = str(generated_output.get("generated_code") or "")
                    existing_tree = parse_file_tree(bundle_code) if bundle_code else []
                    if existing_tree and not any(
                        str(it.get("path") or "").lower() == "changelog.md" for it in existing_tree
                    ):
                        existing_tree.append({"path": "CHANGELOG.md", "content": cl_md})
                        generated_output["generated_code"] = serialize_file_tree(existing_tree)
                        generated_output["code"] = generated_output["generated_code"]
                    if isinstance(raw_files, list):
                        raw_files.append({"path": "CHANGELOG.md", "content": cl_md})
                    metadata["generated_output"] = generated_output
            append_chain_event(
                metadata,
                event_type="MISSION_CHANGELOG_GENERATED",
                agent_id="AGENT-07-VC",
                details={
                    "file_count": _vc_cl.get("file_count", 0),
                    "stray_file_count": len(_vc_cl.get("stray_files") or []),
                },
            )
            await _record_sa(
                app,
                mission_id=mission.mission_id,
                mission=mission,
                agent_id="AGENT-07-VC",
                event_type="MISSION_CHANGELOG_GENERATED",
                status="WARNING" if _vc_cl.get("stray_files") else "SUCCESS",
                payload_summary={
                    "file_count": _vc_cl.get("file_count", 0),
                    "stray_file_count": len(_vc_cl.get("stray_files") or []),
                },
            )
        except Exception as exc:  # noqa: BLE001
            LOGGER.debug("VC changelog generation skipped for %s: %s", mission.mission_id, type(exc).__name__)

    if isinstance(metadata.get("github_pr_export"), dict) and metadata["github_pr_export"].get(
        "enabled"
    ):
        try:
            await export_mission_as_github_pr(
                mission.mission_id,
                metadata,
                redis_client=getattr(app.state, "redis", None),
            )
            # Re-render migration notes if PR URL was added.
            metadata["migration_notes_md"] = generate_migration_notes(mission.mission_id, metadata)
        except ValueError:
            raise
        except Exception as exc:
            LOGGER.warning(
                "GitHub PR export failed for mission %s: %s",
                mission.mission_id,
                type(exc).__name__,
            )

    if not _chain_event_exists(metadata, "MISSION_DELIVERED"):
        append_chain_event(
            metadata,
            event_type="MISSION_DELIVERED",
            agent_id=PM_AGENT_ID,
            details={
                "delivery_title": delivery_summary["delivery_title"],
                "artifact_type": delivery_summary.get("primary_artifact_type"),
                "criteria_met_count": len(delivery_summary.get("criteria_met", [])),
                "source": delivery_summary.get("source"),
            },
        )
    await _pkg().record_audit_event(
        app,
        mission_id=mission.mission_id,
        mission=mission,
        agent_id=PM_AGENT_ID,
        service_name="orchestrator",
        event_type="MISSION_DELIVERED",
        object_type="delivery_summary",
        object_id=mission.mission_id,
        payload_summary={
            "delivery_title": delivery_summary["delivery_title"],
            "artifact_type": delivery_summary.get("primary_artifact_type"),
            "criteria_met_count": len(delivery_summary.get("criteria_met", [])),
            "source": delivery_summary.get("source"),
        },
        content_hash_source=delivery_summary,
    )
    if _setting_bool(settings, "neo4j_enabled", False):
        try:
            from datetime import UTC, datetime

            from .. import neo4j_store as _neo4j

            now_iso = datetime.now(UTC).isoformat()
            raw_files = generated_output.get("files") if isinstance(generated_output, dict) else []
            file_paths = [
                str(f.get("path"))
                for f in (raw_files or [])
                if isinstance(f, dict) and f.get("path")
            ][:100]
            rqc_rep = metadata.get("runtime_qc_report") if isinstance(metadata.get("runtime_qc_report"), dict) else {}
            sqc_rep = metadata.get("security_qc_report") if isinstance(metadata.get("security_qc_report"), dict) else {}
            rvr_rep = (
                metadata.get("requirement_validation_report")
                if isinstance(metadata.get("requirement_validation_report"), dict)
                else {}
            )
            exp_plan = metadata.get("expanded_role_plan") if isinstance(metadata.get("expanded_role_plan"), dict) else {}
            snap = metadata.get("knowledge_snapshot") if isinstance(metadata.get("knowledge_snapshot"), dict) else {}
            summary_payload = {
                "delivery_title": delivery_summary.get("delivery_title"),
                "build_tier": _deliv_build_tier,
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
                "build_tier": _deliv_build_tier,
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
            LOGGER.debug("neo4j sync on delivered mission %s skipped: %s", mission.mission_id, neo_exc)
    updated = await asyncio.to_thread(
        _pkg().storage.update_mission_metadata,
        settings,
        mission.mission_id,
        metadata,
    )
    return updated or mission


async def _run_behavioural_equivalence(
    mission: Any, metadata: dict[str, Any], settings: Any
) -> dict[str, Any] | None:
    """Execute the mission's equivalence vectors, or return ``None``.

    Returns ``None`` rather than raising when anything required is missing, so a
    mission is never failed by the *verification* step itself. Every reason for
    not running is recorded in the returned report's ``reason`` field where a
    report can be produced at all.
    """
    try:
        from ..equivalence_execution import run_behavioural_equivalence

        generated_output = metadata.get("generated_output")
        if not isinstance(generated_output, dict):
            return None
        code = str(generated_output.get("generated_code") or "")
        if not code.strip():
            return None
        language = str(
            generated_output.get("language") or mission.requested_target_language or ""
        )
        filename = str(generated_output.get("filename") or "artifact.py")

        rir_module = metadata.get("refined_ir_module")
        if not isinstance(rir_module, dict):
            # The RIR module is written to disk per mission; when the mission
            # metadata does not carry it there are no vectors to execute.
            return {
                "schema_version": "1.0.0",
                "verification_scope": "behavioural",
                "mission_id": mission.mission_id,
                "status": "skipped",
                "reason": "no Refined-IR module in mission metadata",
                "equivalence_vectors_passed": 0,
                "equivalence_vectors_total": 0,
                "findings": [],
            }

        return await run_behavioural_equivalence(
            mission_id=mission.mission_id,
            language=language,
            artifact_filename=filename,
            artifact_code=code,
            rir_module=rir_module,
            docker_bin=str(getattr(settings, "docker_bin", "docker") or "docker"),
        )
    except Exception as exc:  # noqa: BLE001 - verification must not fail a mission
        LOGGER.warning(
            "behavioural equivalence unavailable for %s: %s",
            getattr(mission, "mission_id", "?"),
            type(exc).__name__,
        )
        return None


async def _run_contract_equivalence(
    mission: Any, metadata: dict[str, Any], settings: Any
) -> dict[str, Any] | None:
    """Derive vectors from the contract and execute them, or return ``None``.

    The oracle's vectors are cached on the mission, so a lifecycle re-drive
    re-executes the *same* expectations instead of asking the model again --
    an oracle whose answers could change between runs would not be one.
    """
    try:
        from ..contract_oracle import acceptance_criteria, interface_for_oracle
        from ..equivalence_execution import run_contract_equivalence
        from ..rqca_agent import _classify_artifact

        generated_output = metadata.get("generated_output")
        if not isinstance(generated_output, dict):
            return None
        code = str(generated_output.get("generated_code") or "")
        if not code.strip():
            return None
        language = str(
            generated_output.get("language") or mission.requested_target_language or ""
        )
        filename = str(generated_output.get("filename") or "artifact.py")

        vectors = metadata.get("contract_equivalence_vectors")
        if not isinstance(vectors, dict) or vectors.get("source") != "llm":
            from ..rqca_agent import _unbundle_source

            primary, _siblings = _unbundle_source(code, filename)
            interface = interface_for_oracle(
                language=language,
                code=primary,
                generated_output=generated_output,
                artifact_kind=_classify_artifact(
                    dependencies=generated_output.get("dependencies"),
                    generated_code=primary,
                    generated_output=generated_output,
                ),
            )
            contract = metadata.get("feature_contract") or metadata.get("mission_contract") or {}
            summary = ""
            if isinstance(contract, dict):
                summary = str(contract.get("summary") or contract.get("contract_summary") or "")
            vectors = await _pkg().generate_contract_vectors(
                mission_id=mission.mission_id,
                acceptance_criteria=acceptance_criteria(metadata),
                contract_summary=summary,
                interface=interface,
            )
            metadata["contract_equivalence_vectors"] = vectors

        return await run_contract_equivalence(
            mission_id=mission.mission_id,
            language=language,
            artifact_filename=filename,
            artifact_code=code,
            contract_vectors=vectors,
            dependencies=generated_output.get("dependencies"),
            docker_bin=str(getattr(settings, "docker_bin", "docker") or "docker"),
        )
    except Exception as exc:  # noqa: BLE001 - verification must not fail a mission
        LOGGER.warning(
            "contract equivalence unavailable for %s: %s",
            getattr(mission, "mission_id", "?"),
            type(exc).__name__,
        )
        return None


async def _prepare_equivalence_report(
    *,
    app: Any,
    settings: Any,
    mission: Any,
) -> tuple[Any, bool, dict[str, Any]]:
    metadata = with_chain_defaults(mission.metadata, mission.requested_target_language)
    if not mission_requires_equivalence(metadata):
        return mission, True, {"skipped": True, "reason": "generated output not present"}


    build_artifacts = await asyncio.to_thread(
        _pkg().storage.list_build_artifacts,
        settings,
        mission.mission_id,
        50,
    )
    enforcement_enabled = _setting_bool(
        settings,
        "mission_equivalence_enforcement_enabled",
        False,
    )
    report = build_equivalence_report(
        mission_id=mission.mission_id,
        requested_target_language=mission.requested_target_language,
        metadata=metadata,
        build_artifacts=build_artifacts,
        enforcement_enabled=enforcement_enabled,
    )

    # UPG-51: behavioural equivalence, gated on the flag UPG-21 identified as
    # dead. Default false ⇒ the report below is byte-identical to before this
    # code existed. Failures here never raise: a verification step that can
    # crash a mission is worse than one that reports it could not run.
    behavioural: dict[str, Any] | None = None
    if _setting_bool(settings, "mission_equivalence_python_execution_enabled", False):
        behavioural = await _run_behavioural_equivalence(mission, metadata, settings)
    # WQ7: a mission with no Refined-IR vectors (every BUILD_NEW) still has an
    # oracle -- its approved contract. Runs whenever the Refined-IR path did
    # not produce a verdict, so it never displaces real source-derived vectors.
    if (behavioural is None or behavioural.get("status") == "skipped") and _setting_bool(
        settings, "mission_equivalence_contract_oracle_enabled", False
    ):
        contract_report = await _run_contract_equivalence(mission, metadata, settings)
        if contract_report:
            if behavioural:
                contract_report["refined_ir_attempt"] = {
                    "status": behavioural.get("status"),
                    "reason": behavioural.get("reason"),
                }
            behavioural = contract_report
    # PORT dual-run equivalence: compare original source vs ported target outputs.
    is_port_mission = str(metadata.get("mission_type") or "").strip().upper() == "PORT"
    dual_vectors = metadata.get("port_dual_vectors")
    if (
        is_port_mission
        and (behavioural is None or behavioural.get("status") == "skipped")
        and isinstance(dual_vectors, list)
        and dual_vectors
        and str(metadata.get("source_code") or "").strip()
    ):
        from ..equivalence_execution import run_port_dual_equivalence

        gen_out = metadata.get("generated_output")
        gen_dict = gen_out if isinstance(gen_out, dict) else {}
        src_lang = str(
            metadata.get("port_source_language")
            or (metadata.get("application_intelligence_map") or {}).get("primary_language")
            or "python"
        )
        src_filename = str(metadata.get("port_source_filename") or "main.py")
        tgt_lang = str(
            metadata.get("port_target_language")
            or gen_dict.get("language")
            or mission.requested_target_language
            or "go"
        )
        tgt_filename = str(gen_dict.get("filename") or "main.go")
        dual_report = await run_port_dual_equivalence(
            mission_id=mission.mission_id,
            source_language=src_lang,
            source_filename=src_filename,
            source_code=str(metadata.get("source_code") or ""),
            target_language=tgt_lang,
            target_filename=tgt_filename,
            target_code=str(gen_dict.get("generated_code") or ""),
            vectors=dual_vectors,
            docker_bin=str(getattr(settings, "docker_bin", "docker") or "docker"),
        )
        if dual_report:
            behavioural = dual_report

    if behavioural:
        mission_type_upper = str(metadata.get("mission_type") or "").strip().upper()
        b_failed = str(behavioural.get("status") or "").strip().lower() == "failed"
        enforce_behavioural = _setting_bool(
            settings, "mission_behavioural_enforcement_enabled", False
        ) or (mission_type_upper in {"PORT", "IMPORT_MODERNIZE"} and b_failed)
        report = attach_behavioural_report(
            report,
            behavioural,
            enforce=enforce_behavioural,
        )
        if not _chain_event_exists(metadata, "MISSION_BEHAVIOURAL_EQUIVALENCE_RECORDED"):
            append_chain_event(
                metadata,
                event_type="MISSION_BEHAVIOURAL_EQUIVALENCE_RECORDED",
                agent_id="AGENT-10-TESTER",
                details={
                    "status": behavioural.get("status"),
                    "verification_basis": behavioural.get("verification_basis", "refined_ir"),
                    "vectors_total": behavioural.get("equivalence_vectors_total", 0),
                    "vectors_passed": behavioural.get("equivalence_vectors_passed", 0),
                    "vectors_failed": behavioural.get("equivalence_vectors_failed", 0),
                    "reason": behavioural.get("reason"),
                },
            )

    metadata["equivalence_report"] = report
    event_type = (
        "MISSION_EQUIVALENCE_BLOCKED"
        if report.get("blocking")
        else "MISSION_EQUIVALENCE_VERIFIED"
    )
    if not _chain_event_exists(metadata, event_type):
        append_chain_event(
            metadata,
            event_type=event_type,
            agent_id="AGENT-10-TESTER",
            details={
                "report_id": report["report_id"],
                "status": report["status"],
                "passed": report["passed"],
                "blocking": report["blocking"],
                "risk_level": report["risk_level"],
                "check_count": len(report.get("checks", [])),
            },
        )
    _record_artifact(
        metadata,
        stage="equivalence",
        event_type=event_type,
        agent_id="AGENT-10-TESTER",
        details={
            "report_id": report["report_id"],
            "status": report["status"],
            "passed": report["passed"],
            "blocking": report["blocking"],
            "risk_level": report["risk_level"],
        },
    )
    await _pkg().record_audit_event(
        app,
        mission_id=mission.mission_id,
        mission=mission,
        agent_id="AGENT-10-TESTER",
        service_name="orchestrator",
        event_type=event_type,
        object_type="equivalence_report",
        object_id=str(report["report_id"]),
        payload_summary={
            "status": report["status"],
            "passed": report["passed"],
            "blocking": report["blocking"],
            "risk_level": report["risk_level"],
            "check_count": len(report.get("checks", [])),
        },
        content_hash_source=report,
    )
    updated = await asyncio.to_thread(
        _pkg().storage.update_mission_metadata,
        settings,
        mission.mission_id,
        metadata,
    )
    return updated or mission, not bool(report.get("blocking")), report


async def _prepare_security_compliance_report(
    *,
    app: Any,
    settings: Any,
    mission: Any,
    force_refresh: bool = False,
) -> tuple[Any, bool, dict[str, Any]]:
    metadata = with_chain_defaults(mission.metadata, mission.requested_target_language)
    if not mission_requires_security_compliance(metadata):
        return mission, True, {"skipped": True, "reason": "no mission artifact to scan"}

    cached_report = metadata.get("security_compliance_report")
    if (
        not force_refresh
        and isinstance(cached_report, dict)
        and not cached_report.get("skipped")
    ):
        # This completion-gate preparer re-runs its entire body on every
        # retry (e.g. an orchestrator restart recovering a mission still
        # blocked by a later gate). Without this guard, the report would be
        # unconditionally rebuilt and re-signed every retry -- overwriting
        # the prior signature_record and, since the record_audit_event call
        # below is not itself deduplicated the way the chain-event append
        # is, emitting a duplicate audit event each time.
        return mission, not bool(cached_report.get("blocking")), cached_report

    enforcement_enabled = _setting_bool(
        settings,
        "mission_security_compliance_enforcement_enabled",
        False,
    )
    report = build_security_compliance_report(
        mission_id=mission.mission_id,
        metadata=metadata,
        enforcement_enabled=enforcement_enabled,
    )
    try:
        from shared_runtime.crypto_keystore import load_or_create_signing_key
        from shared_runtime.crypto_signing import _keystore_path, sign_payload
        report_to_sign = {k: v for k, v in report.items() if k != "signature_record"}
        key = load_or_create_signing_key(_keystore_path())
        signature_record = sign_payload(key, report_to_sign)
        report["signature_record"] = signature_record
    except Exception as exc:
        LOGGER.warning("failed to sign security compliance report: %s", exc)
    metadata["security_compliance_report"] = report
    if report.get("blocking"):
        event_type = "MISSION_SECURITY_COMPLIANCE_BLOCKED"
    elif report.get("status") == "warned":
        event_type = "MISSION_SECURITY_COMPLIANCE_WARNED"
    else:
        event_type = "MISSION_SECURITY_COMPLIANCE_PASSED"

    if not _chain_event_exists(metadata, event_type):
        append_chain_event(
            metadata,
            event_type=event_type,
            agent_id="AGENT-05-SECURITY",
            details={
                "report_id": report["report_id"],
                "status": report["status"],
                "passed": report["passed"],
                "blocking": report["blocking"],
                "risk_level": report["risk_level"],
                "finding_count": len(report.get("findings", [])),
            },
        )
    _record_artifact(
        metadata,
        stage="security_compliance",
        event_type=event_type,
        agent_id="AGENT-05-SECURITY",
        details={
            "report_id": report["report_id"],
            "status": report["status"],
            "passed": report["passed"],
            "blocking": report["blocking"],
            "risk_level": report["risk_level"],
        },
    )
    await _pkg().record_audit_event(
        app,
        mission_id=mission.mission_id,
        mission=mission,
        agent_id="AGENT-05-SECURITY",
        service_name="orchestrator",
        event_type=event_type,
        object_type="security_compliance_report",
        object_id=str(report["report_id"]),
        payload_summary={
            "status": report["status"],
            "passed": report["passed"],
            "blocking": report["blocking"],
            "risk_level": report["risk_level"],
            "finding_count": len(report.get("findings", [])),
        },
        content_hash_source=report,
    )
    updated = await asyncio.to_thread(
        _pkg().storage.update_mission_metadata,
        settings,
        mission.mission_id,
        metadata,
    )
    return updated or mission, not bool(report.get("blocking")), report


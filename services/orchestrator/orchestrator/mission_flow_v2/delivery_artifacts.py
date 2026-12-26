"""Delivery-phase pre-analysis gates, concurrent analyses, cost reporting, and equivalence."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from ..mission_flow import PM_AGENT_ID, append_chain_event
from .base import _chain_event_exists

LOGGER = logging.getLogger(__name__)


def _deliv() -> Any:
    """Resolve the live ``phases_delivery`` module so test monkeypatches apply."""
    from . import phases_delivery as mod

    return mod


async def _run_pre_analysis_gates(
    *,
    app: Any,
    mission: Any,
    metadata: dict[str, Any],
    mission_context: dict[str, Any],
    generated_output: dict[str, Any],
    build_tier: str,
    output_mode: str,
    language: str,
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """Run AGENT-08-COMPLIANCE license scan and AGENT-40-TESTDATA boundary vectors."""
    from ..audit_events import record_support_agent_action as _record_sa

    license_scan: dict[str, Any] | None = None
    if output_mode != "ANALYZE_ONLY" and isinstance(generated_output, dict):
        try:
            from ..compliance_scanner import scan_license_compliance

            license_scan = scan_license_compliance(
                generated_output, build_tier=build_tier
            )
            metadata["license_compliance_report"] = license_scan
            append_chain_event(
                metadata,
                event_type="MISSION_LICENSE_COMPLIANCE_CHECKED",
                agent_id="AGENT-08-COMPLIANCE",
                details={
                    "build_tier": build_tier,
                    "manifests_scanned": license_scan.get("manifests_scanned") or [],
                    "conflict_count": license_scan.get("conflict_count", 0),
                    "passed": bool(license_scan.get("passed", True)),
                },
            )
            await _record_sa(
                app,
                mission_id=mission.mission_id,
                mission=mission,
                agent_id="AGENT-08-COMPLIANCE",
                event_type="MISSION_LICENSE_COMPLIANCE_CHECKED",
                status="SUCCESS" if license_scan.get("passed", True) else "WARNING",
                payload_summary={
                    "conflict_count": license_scan.get("conflict_count", 0),
                    "passed": bool(license_scan.get("passed", True)),
                },
            )
        except Exception as exc:  # noqa: BLE001
            LOGGER.debug(
                "license compliance scan skipped for %s: %s",
                mission.mission_id,
                type(exc).__name__,
            )

    boundary_vectors: dict[str, Any] | None = None
    if build_tier in {"full_v1", "enterprise_grade"} and output_mode != "ANALYZE_ONLY":
        try:
            from ..testdata_agent import generate_boundary_test_vectors

            prompt_text = str(
                mission_context.get("prompt")
                or mission_context.get("user_prompt")
                or ""
            )
            feature_contract = (
                metadata.get("feature_contract")
                if isinstance(metadata.get("feature_contract"), dict)
                else None
            )
            boundary_vectors = generate_boundary_test_vectors(
                language=language,
                prompt=prompt_text,
                feature_contract=feature_contract,
            )
            metadata["boundary_test_vectors"] = boundary_vectors
            append_chain_event(
                metadata,
                event_type="MISSION_TESTDATA_VECTORS_READY",
                agent_id="AGENT-40-TESTDATA",
                details={
                    "language": language,
                    "vector_count": boundary_vectors.get("vector_count", 0),
                },
            )
            await _record_sa(
                app,
                mission_id=mission.mission_id,
                mission=mission,
                agent_id="AGENT-40-TESTDATA",
                event_type="MISSION_TESTDATA_VECTORS_READY",
                payload_summary={
                    "language": language,
                    "vector_count": boundary_vectors.get("vector_count", 0),
                },
            )
        except Exception as exc:  # noqa: BLE001
            LOGGER.debug(
                "boundary test vectors skipped for %s: %s",
                mission.mission_id,
                type(exc).__name__,
            )

    return license_scan, boundary_vectors


def _build_delivery_analysis_tasks(
    *,
    deliv: Any,
    mission: Any,
    metadata: dict[str, Any],
    mission_context: dict[str, Any],
    generated_output: dict[str, Any],
    mission_contract: dict[str, Any],
    delivery_summary: dict[str, Any],
    license_scan: dict[str, Any] | None,
    boundary_vectors: dict[str, Any] | None,
) -> list[tuple[str, Any]]:
    tasks: list[tuple[str, Any]] = []
    if not isinstance(metadata.get("security_analysis"), dict):
        tasks.append(
            (
                "security",
                deliv.generate_security_analysis(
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
        tasks.append(
            (
                "vc",
                deliv.generate_vc_commit_strategy(
                    mission_id=mission.mission_id,
                    mission_context=mission_context,
                    generated_output=generated_output,
                    delivery_summary=delivery_summary,
                ),
            )
        )
    if not isinstance(metadata.get("integration_tests"), dict):
        tests_ctx = {
            **mission_context,
            **({"boundary_test_vectors": boundary_vectors} if boundary_vectors else {}),
        }
        tasks.append(
            (
                "tests",
                deliv.generate_integration_tests(
                    mission_id=mission.mission_id,
                    mission_context=tests_ctx,
                    generated_output=generated_output,
                    mission_contract=mission_contract,
                ),
            )
        )
    if not isinstance(metadata.get("compliance_assessment"), dict):
        compliance_ctx = {
            **mission_context,
            "standards_dossier": metadata.get("standards_dossier"),
            **({"license_scan": license_scan} if license_scan else {}),
        }
        tasks.append(
            (
                "compliance",
                deliv.generate_compliance_assessment(
                    mission_id=mission.mission_id,
                    mission_context=compliance_ctx,
                    generated_output=generated_output,
                    mission_contract=mission_contract,
                ),
            )
        )
    return tasks


async def _record_delivery_analysis_result(
    *,
    app: Any,
    mission: Any,
    metadata: dict[str, Any],
    task_key: str,
    task_res: Any,
    build_tier: str,
    license_scan: dict[str, Any] | None,
    record_support_agent_action: Any,
) -> None:
    if task_key == "security":
        metadata["security_analysis"] = task_res
        append_chain_event(
            metadata,
            event_type="MISSION_SECURITY_ANALYSIS_COMPLETE",
            agent_id="AGENT-05-SECURITY",
            details={
                "risk_level": task_res.get("risk_level"),
                "deployment_safe": task_res.get("deployment_safe"),
                "threat_count": len(task_res.get("threats") or []),
                "passed": task_res.get("passed"),
                "source": task_res.get("source"),
            },
        )
        await record_support_agent_action(
            app,
            mission_id=mission.mission_id,
            mission=mission,
            agent_id="AGENT-05-SECURITY",
            event_type="MISSION_SECURITY_ANALYSIS_COMPLETE",
            payload_summary={
                "risk_level": task_res.get("risk_level"),
                "passed": task_res.get("passed"),
            },
        )
    elif task_key == "vc":
        metadata["vc_commit_strategy"] = task_res
        append_chain_event(
            metadata,
            event_type="MISSION_VC_COMMIT_STRATEGY_READY",
            agent_id="AGENT-07-VC",
            details={
                "conventional_type": task_res.get("conventional_type"),
                "branch_name": task_res.get("branch_name"),
                "source": task_res.get("source"),
            },
        )
        await record_support_agent_action(
            app,
            mission_id=mission.mission_id,
            mission=mission,
            agent_id="AGENT-07-VC",
            event_type="MISSION_VC_COMMIT_STRATEGY_READY",
            payload_summary={
                "conventional_type": task_res.get("conventional_type"),
                "branch_name": task_res.get("branch_name"),
            },
        )
    elif task_key == "tests":
        metadata["integration_tests"] = task_res
        append_chain_event(
            metadata,
            event_type="MISSION_INTEGRATION_TESTS_GENERATED",
            agent_id="AGENT-10-TESTER",
            details={
                "test_filename": task_res.get("test_filename"),
                "test_case_count": len(task_res.get("test_cases") or []),
                "framework": task_res.get("framework"),
                "source": task_res.get("source"),
            },
        )
        await record_support_agent_action(
            app,
            mission_id=mission.mission_id,
            mission=mission,
            agent_id="AGENT-10-TESTER",
            event_type="MISSION_INTEGRATION_TESTS_GENERATED",
            payload_summary={
                "test_filename": task_res.get("test_filename"),
                "test_case_count": len(task_res.get("test_cases") or []),
            },
        )
    elif task_key == "compliance":
        if (
            isinstance(task_res, dict)
            and build_tier == "enterprise_grade"
            and isinstance(license_scan, dict)
            and license_scan.get("has_conflicts")
        ):
            task_res = dict(task_res)
            task_res["passed"] = False
            notes = list(task_res.get("regulatory_notes") or [])
            notes.append(
                f"License compliance scan found {license_scan.get('conflict_count', 0)} "
                "conflict(s) on enterprise_grade build."
            )
            task_res["regulatory_notes"] = notes
        metadata["compliance_assessment"] = task_res
        append_chain_event(
            metadata,
            event_type="MISSION_COMPLIANCE_ASSESSMENT_COMPLETE",
            agent_id="AGENT-08-COMPLIANCE",
            details={
                "compliance_status": task_res.get("compliance_status"),
                "passed": task_res.get("passed"),
                "note_count": len(task_res.get("regulatory_notes") or []),
                "source": task_res.get("source"),
            },
        )
        await record_support_agent_action(
            app,
            mission_id=mission.mission_id,
            mission=mission,
            agent_id="AGENT-08-COMPLIANCE",
            event_type="MISSION_COMPLIANCE_ASSESSMENT_COMPLETE",
            payload_summary={
                "compliance_status": task_res.get("compliance_status"),
                "passed": task_res.get("passed"),
            },
        )


async def _run_concurrent_delivery_analyses(
    *,
    app: Any,
    mission: Any,
    metadata: dict[str, Any],
    mission_context: dict[str, Any],
    generated_output: dict[str, Any],
    mission_contract: dict[str, Any],
    delivery_summary: dict[str, Any],
    build_tier: str,
    license_scan: dict[str, Any] | None,
    boundary_vectors: dict[str, Any] | None,
) -> None:
    """Run independent delivery analyses concurrently (Security, VC, Tester, Compliance)."""
    delivery_tasks = _build_delivery_analysis_tasks(
        deliv=_deliv(),
        mission=mission,
        metadata=metadata,
        mission_context=mission_context,
        generated_output=generated_output,
        mission_contract=mission_contract,
        delivery_summary=delivery_summary,
        license_scan=license_scan,
        boundary_vectors=boundary_vectors,
    )
    if not delivery_tasks:
        return

    from ..audit_events import record_support_agent_action

    results = await asyncio.gather(*(coro for _k, coro in delivery_tasks))
    for (task_key, _), task_res in zip(delivery_tasks, results, strict=True):
        await _record_delivery_analysis_result(
            app=app,
            mission=mission,
            metadata=metadata,
            task_key=task_key,
            task_res=task_res,
            build_tier=build_tier,
            license_scan=license_scan,
            record_support_agent_action=record_support_agent_action,
        )


async def _record_delivery_cost_and_clarification(
    *,
    app: Any,
    settings: Any,
    mission: Any,
    metadata: dict[str, Any],
) -> None:
    """Record PM clarification trace and AGENT-04-ACCOUNTANT cost-efficiency report."""
    pm_clarification = metadata.get("pm_clarification")
    if pm_clarification and not _chain_event_exists(
        metadata, "MISSION_CLARIFICATION_APPLIED"
    ):
        append_chain_event(
            metadata,
            event_type="MISSION_CLARIFICATION_APPLIED",
            agent_id=PM_AGENT_ID,
            details={"clarification_length": len(str(pm_clarification))},
        )

    try:
        from ..audit_events import record_support_agent_action
        from ..llm_cost_ledger import build_cost_efficiency_report
        from ..llm_cost_ledger import get_mission_token_usage as _get_token_usage

        llm_usage_summary = await _get_token_usage(
            settings=settings, mission_id=mission.mission_id
        )
        metadata["llm_usage_summary"] = llm_usage_summary
        cap_raw = metadata.get("max_spend_usd") or getattr(
            settings, "mission_default_spend_cap_usd", None
        )
        sow_est = (
            (metadata.get("sow_estimate") or {}).get("estimated_cost_usd")
            if isinstance(metadata.get("sow_estimate"), dict)
            else None
        )
        cost_report = build_cost_efficiency_report(
            mission_id=mission.mission_id,
            usage_summary=llm_usage_summary,
            cap_usd=float(cap_raw) if cap_raw is not None else None,
            estimated_cost_usd=float(sow_est) if sow_est is not None else None,
        )
        metadata["cost_efficiency_report"] = cost_report
        budget_info = cost_report.get("budget_status") or {}
        if budget_info.get("warning"):
            append_chain_event(
                metadata,
                event_type="MISSION_BUDGET_WARNING",
                agent_id="AGENT-04-ACCOUNTANT",
                details={
                    "spent_usd": budget_info.get("spent_usd"),
                    "cap_usd": budget_info.get("cap_usd"),
                    "pct_used": budget_info.get("pct_used"),
                    "status": budget_info.get("status"),
                },
            )
            await record_support_agent_action(
                app,
                mission_id=mission.mission_id,
                mission=mission,
                agent_id="AGENT-04-ACCOUNTANT",
                event_type="MISSION_BUDGET_WARNING",
                status="WARNING",
                payload_summary=budget_info,
            )
        append_chain_event(
            metadata,
            event_type="MISSION_COST_EFFICIENCY_REPORTED",
            agent_id="AGENT-04-ACCOUNTANT",
            details={
                "total_cost_usd": cost_report.get("total_cost_usd"),
                "total_tokens": cost_report.get("total_tokens"),
                "call_count": cost_report.get("call_count"),
                "budget_status": budget_info.get("status"),
            },
        )
        await record_support_agent_action(
            app,
            mission_id=mission.mission_id,
            mission=mission,
            agent_id="AGENT-04-ACCOUNTANT",
            event_type="MISSION_COST_EFFICIENCY_REPORTED",
            payload_summary={
                "total_cost_usd": cost_report.get("total_cost_usd"),
                "total_tokens": cost_report.get("total_tokens"),
                "budget_status": budget_info.get("status"),
            },
        )
    except Exception as exc:
        LOGGER.debug(
            "failed to fetch llm_usage_summary for %s: %s", mission.mission_id, exc
        )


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

        beh_report = await run_behavioural_equivalence(
            mission_id=mission.mission_id,
            language=language,
            artifact_filename=filename,
            artifact_code=code,
            rir_module=rir_module,
            docker_bin=str(getattr(settings, "docker_bin", "docker") or "docker"),
        )
        return beh_report if isinstance(beh_report, dict) else None
    except Exception as exc:  # noqa: BLE001 - verification must not fail a mission
        LOGGER.warning(
            "behavioural equivalence unavailable for %s: %s",
            getattr(mission, "mission_id", "?"),
            type(exc).__name__,
            exc_info=True,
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
            contract = (
                metadata.get("feature_contract")
                or metadata.get("mission_contract")
                or {}
            )
            summary = ""
            if isinstance(contract, dict):
                summary = str(
                    contract.get("summary") or contract.get("contract_summary") or ""
                )
            vectors = await _deliv()._pkg().generate_contract_vectors(
                mission_id=mission.mission_id,
                acceptance_criteria=acceptance_criteria(metadata),
                contract_summary=summary,
                interface=interface,
            )
            metadata["contract_equivalence_vectors"] = vectors

        contract_report = await run_contract_equivalence(
            mission_id=mission.mission_id,
            language=language,
            artifact_filename=filename,
            artifact_code=code,
            contract_vectors=vectors,
            dependencies=generated_output.get("dependencies"),
            docker_bin=str(getattr(settings, "docker_bin", "docker") or "docker"),
        )
        if not isinstance(contract_report, dict):
            return None
        from ..expanded_roles import compute_artifact_digest

        contract_report["artifact_digest"] = compute_artifact_digest(generated_output)
        return contract_report
    except Exception as exc:  # noqa: BLE001 - verification must not fail a mission
        LOGGER.warning(
            "contract equivalence unavailable for %s: %s",
            getattr(mission, "mission_id", "?"),
            type(exc).__name__,
            exc_info=True,
        )
        return None

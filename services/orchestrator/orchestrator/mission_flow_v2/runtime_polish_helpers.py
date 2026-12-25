"""Security/crypto QC and visual/UX/audio QC bounded repair passes for Mission Flow v2."""

from __future__ import annotations

import asyncio
import copy
import importlib
import logging
from pathlib import Path
from typing import Any

from ..mission_flow import (
    append_chain_event,
    resolve_specialist_agent_id,
    with_chain_defaults,
)
from .base import _setting_bool, _validate_agent_id

LOGGER = logging.getLogger(__name__)


def _rt() -> Any:
    """Resolve the live ``phases_runtime`` module so test monkeypatches apply."""
    return importlib.import_module(f"{__package__}.phases_runtime")


async def _maybe_run_security_qc_and_repair(
    *,
    app: Any,
    settings: Any,
    mission: Any,
    metadata: dict[str, Any],
    generated_output: dict[str, Any],
    manifest: dict[str, Any],
    target_language: str,
) -> tuple[Any, bool]:
    """Run AGENT-05-SECURITY static/crypto + LLM audit with 1 bounded repair pass."""
    from ..file_tree import parse_file_tree
    from ..llm_delegation.config import current_phase_category
    from ..rqca_repair import merge_repaired_files
    from ..security_engineering import run_security_qc_audit

    rt = _rt()
    security_spec = (
        metadata.get("security_architecture_spec")
        if isinstance(metadata.get("security_architecture_spec"), dict)
        else None
    )
    standards_dossier = (
        metadata.get("standards_dossier")
        if isinstance(metadata.get("standards_dossier"), dict)
        else None
    )
    build_tier = str(metadata.get("build_tier") or "full_v1").strip().lower()

    sec_phase_tok = current_phase_category.set("security_audit")
    try:
        report = await run_security_qc_audit(
            mission_id=mission.mission_id,
            generated_output=generated_output,
            language=target_language,
            security_spec=security_spec,
            standards_dossier=standards_dossier,
            mission_context=rt._mission_context(mission, metadata),
            mission_contract=(
                metadata.get("mission_contract")
                if isinstance(metadata.get("mission_contract"), dict)
                else {}
            ),
        )
    except Exception as exc:
        enforced = build_tier == "enterprise_grade" or _setting_bool(
            settings, "security_qc_enforcement_enabled", False
        )
        if enforced:
            LOGGER.exception(
                "security/crypto QC failed closed for %s: %s",
                mission.mission_id,
                exc,
            )
            metadata["security_qc_blocked"] = True
            return mission, True
        LOGGER.warning("security/crypto QC skipped for %s: %s", mission.mission_id, exc)
        return mission, False
    finally:
        current_phase_category.reset(sec_phase_tok)

    if (
        report.get("needs_security_repair")
        and not metadata.get("security_qc_repair_attempted")
        and str(generated_output.get("generated_code") or "").strip()
    ):
        metadata["security_qc_repair_attempted"] = True
        original_output = copy.deepcopy(generated_output)
        current_code = str(generated_output.get("generated_code") or "")
        specialist_agent_id = _validate_agent_id(
            metadata.get("assigned_specialist_agent_id"),
            fallback=resolve_specialist_agent_id(target_language),
        )
        target_sec_files = sorted(
            {
                str(f.get("file")).strip()
                for f in (report.get("findings") or [])
                if isinstance(f, dict) and str(f.get("file") or "").strip()
            }
        )
        sec_ctx_payload = {
            **rt._mission_context(mission, metadata),
            "feature_contract": metadata.get("feature_contract"),
            "specialist_plan": metadata.get("specialist_plan"),
            "standards_dossier": standards_dossier,
            "security_architecture_spec": security_spec,
            "security_qc_feedback": {
                "verdict": report.get("verdict"),
                "high_critical_count": report.get("high_critical_count", 0),
                "target_files": target_sec_files,
                "findings": report.get("findings") or [],
                "remediation_actions": report.get("remediation_actions") or [],
                "previous_code": current_code[:80000],
            },
        }
        await rt._attach_repair_playbooks(
            sec_ctx_payload,
            metadata=metadata,
            target_lang=target_language,
            error_text="security vulnerability remediation "
            + " ".join(str(f)[:120] for f in (report.get("findings") or [])[:3]),
            specialist_agent_id="AGENT-05-SECURITY",
        )
        sec_repair_tok = current_phase_category.set("security_repair")
        try:
            repaired = await rt._pkg().generate_code_from_contract(
                mission_context=sec_ctx_payload,
                specialist_agent_id=specialist_agent_id,
                mission_contract=(
                    metadata.get("mission_contract")
                    if isinstance(metadata.get("mission_contract"), dict)
                    else {}
                ),
                logicnodes=[],
                target_language=target_language,
            )
        except Exception as exc:
            LOGGER.warning("security bug repair failed for %s: %s", mission.mission_id, exc, exc_info=True)
            repaired = None
        finally:
            current_phase_category.reset(sec_repair_tok)

        if isinstance(repaired, dict) and str(repaired.get("generated_code") or "").strip():
            merged_code = merge_repaired_files(
                current_code,
                str(repaired.get("generated_code") or ""),
                original_files=(
                    original_output.get("files")
                    if isinstance(original_output.get("files"), list)
                    else None
                ),
            )
            candidate = dict(original_output)
            candidate["generated_code"] = merged_code
            candidate["code"] = merged_code
            candidate["code_length_chars"] = len(merged_code)
            parsed_tree = parse_file_tree(merged_code)
            if parsed_tree:
                candidate["files"] = [
                    {"path": item["path"], "content": item["content"]}
                    for item in parsed_tree
                ]
                candidate["file_count"] = len(parsed_tree)
            recheck = await rt.run_runtime_qc(
                mission_id=mission.mission_id,
                generated_output=candidate,
                testdata_manifest=manifest,
                integration_tests=(
                    metadata.get("integration_tests")
                    if isinstance(metadata.get("integration_tests"), dict)
                    else None
                ),
                language=target_language,
                settings=settings,
            )
            if recheck.get("verdict") == "FAIL":
                LOGGER.warning(
                    "security bug repair regressed functional QC for %s; rolling back",
                    mission.mission_id,
                )
                metadata["security_qc_repair_rolled_back"] = True
                metadata["generated_output"] = original_output
            else:
                generated_output = candidate
                metadata["generated_output"] = candidate
                metadata["security_qc_repair_rolled_back"] = False
                try:
                    from ..workspace import sync_generated_output_to_workspace

                    await asyncio.to_thread(
                        sync_generated_output_to_workspace,
                        mission.mission_id,
                        metadata,
                        candidate,
                        commit_message=f"mission {mission.mission_id}: security/crypto hardening",
                        settings=settings,
                    )
                    mission_for_export = await asyncio.to_thread(
                        rt._pkg().storage.update_mission_metadata,
                        settings,
                        mission.mission_id,
                        metadata,
                    ) or mission
                    mission_for_export.metadata = metadata
                    refreshed = await rt._ensure_verified_build_artifact(
                        app=app,
                        settings=settings,
                        mission=mission_for_export,
                    )
                    if isinstance(getattr(refreshed, "metadata", None), dict):
                        metadata = with_chain_defaults(
                            refreshed.metadata,
                            getattr(mission, "requested_target_language", target_language),
                        )
                except Exception as exc:
                    LOGGER.warning(
                        "post-security-repair workspace sync failed for %s: %s",
                        mission.mission_id,
                        exc,
                    )
                report = await run_security_qc_audit(
                    mission_id=mission.mission_id,
                    generated_output=candidate,
                    language=target_language,
                    security_spec=security_spec,
                    standards_dossier=standards_dossier,
                    mission_context=rt._mission_context(mission, metadata),
                    mission_contract=(
                        metadata.get("mission_contract")
                        if isinstance(metadata.get("mission_contract"), dict)
                        else {}
                    ),
                )

    s_verdict = str(report.get("verdict") or "WARN").upper()
    should_block = bool(
        s_verdict == "FAIL"
        and (
            _setting_bool(settings, "security_qc_enforcement_enabled", False)
            or build_tier == "enterprise_grade"
        )
    )
    report["blocking"] = should_block
    metadata["security_qc_report"] = report
    metadata["security_qc_blocked"] = should_block
    event_type = (
        "MISSION_SECURITY_QC_PASSED"
        if s_verdict == "PASS"
        else "MISSION_SECURITY_QC_BLOCKED"
        if s_verdict == "FAIL"
        else "MISSION_SECURITY_QC_WARNED"
    )
    append_chain_event(
        metadata,
        event_type=event_type,
        agent_id="AGENT-05-SECURITY",
        details={
            "verdict": s_verdict,
            "high_critical_count": report.get("high_critical_count", 0),
            "source": report.get("source"),
            "build_tier": build_tier,
        },
    )
    from ..audit_events import record_support_agent_action

    await record_support_agent_action(
        app,
        mission_id=mission.mission_id,
        mission=mission,
        agent_id="AGENT-05-SECURITY",
        event_type=event_type,
        status="SUCCESS" if s_verdict == "PASS" else ("FAILED" if s_verdict == "FAIL" else "WARNING"),
        payload_summary={
            "verdict": s_verdict,
            "high_critical_count": report.get("high_critical_count", 0),
            "build_tier": build_tier,
        },
    )
    try:
        from ..protocol_bus_producer import send_delta_audit

        await asyncio.to_thread(
            send_delta_audit,
            settings=settings,
            sender="AGENT-05-SECURITY",
            recipient="broadcast",
            audit_result=s_verdict.lower(),
            verification_method="security_qc",
            tolerance_score=1.0 if s_verdict == "PASS" else (0.5 if s_verdict == "WARN" else 0.0),
            findings={
                "mission_id": mission.mission_id,
                "high_critical_count": report.get("high_critical_count", 0),
                "build_tier": build_tier,
            },
            correlation_id=f"delta-{mission.mission_id}-security-qc",
        )
    except Exception as exc:  # noqa: BLE001
        LOGGER.debug(
            "Delta security QC dispatch skipped for %s: %s",
            mission.mission_id,
            type(exc).__name__,
        )
    if (
        metadata.get("security_qc_repair_attempted")
        and not metadata.get("security_qc_repair_rolled_back")
        and s_verdict == "PASS"
    ):
        try:
            from .. import knowledge_lake

            await asyncio.to_thread(
                knowledge_lake.index_mission_lesson,
                settings=settings,
                mission_id=mission.mission_id,
                category="qc_repair_lesson",
                topic="security-repair",
                language=target_language,
                summary=f"Resolved security QC findings on {target_language} ({build_tier}) via bounded repair.",
                details={"verdict": s_verdict, "build_tier": build_tier},
            )
        except Exception as exc:  # noqa: BLE001
            LOGGER.debug(
                "Knowledge Lake security repair lesson skipped for %s: %s",
                mission.mission_id,
                type(exc).__name__,
            )
    updated = await asyncio.to_thread(
        rt._pkg().storage.update_mission_metadata,
        settings,
        mission.mission_id,
        metadata,
    )
    return updated or mission, should_block


async def _maybe_run_visual_audio_qc_and_polish(
    *,
    app: Any,
    settings: Any,
    mission: Any,
    metadata: dict[str, Any],
    generated_output: dict[str, Any],
    manifest: dict[str, Any],
    execution: dict[str, Any],
    target_language: str,
) -> tuple[Any, bool]:
    """Run AGENT-42-DESIGNER / AGENT-43-AUDIO visual, UX journey, and audio QC with 1 polish pass."""
    from ..file_tree import parse_file_tree
    from ..llm_delegation.config import current_phase_category
    from ..rqca_repair import merge_repaired_files
    from ..visual_qc import _find_browser_page_in_output, run_visual_audio_qc

    rt = _rt()
    visual_brief = (
        metadata.get("visual_design_brief")
        if isinstance(metadata.get("visual_design_brief"), dict)
        else None
    )
    audio_brief = (
        metadata.get("audio_design_brief")
        if isinstance(metadata.get("audio_design_brief"), dict)
        else None
    )
    if not visual_brief and not audio_brief and _find_browser_page_in_output(generated_output) is None:
        return mission, False

    browser_smoke_audio = (
        (execution.get("browser_smoke") or {}).get("audio")
        if isinstance(execution.get("browser_smoke"), dict)
        else None
    )

    delivery_root = Path(getattr(settings, "delivery_dir", "output"))
    vis_phase_tok = current_phase_category.set("visual_qc")
    try:
        report = await run_visual_audio_qc(
            mission_id=mission.mission_id,
            generated_output=generated_output,
            language=target_language,
            settings=settings,
            visual_brief=visual_brief,
            audio_brief=audio_brief,
            browser_smoke_audio=browser_smoke_audio if isinstance(browser_smoke_audio, dict) else None,
            output_dir=delivery_root,
        )
    except Exception as exc:
        LOGGER.warning("visual/audio QC skipped for %s: %s", mission.mission_id, exc, exc_info=True)
        return mission, False
    finally:
        current_phase_category.reset(vis_phase_tok)

    metrics = report.get("metrics") if isinstance(report.get("metrics"), dict) else {}
    has_experience_brief = bool(visual_brief or audio_brief)
    has_hard_render_defect = bool(
        (
            report.get("capture_mode") == "chromium_live"
            and int(metrics.get("canvasCount") or 0) > 0
            and not metrics.get("canvasNonBlank")
        )
        or int(metrics.get("overflowPx") or 0) > 32
        or bool(metrics.get("pageErrors"))
    )
    if (
        report.get("needs_visual_repair")
        and (has_experience_brief or has_hard_render_defect)
        and not metadata.get("visual_qc_repair_attempted")
        and str(generated_output.get("generated_code") or "").strip()
    ):
        metadata["visual_qc_repair_attempted"] = True
        original_output = copy.deepcopy(generated_output)
        current_code = str(generated_output.get("generated_code") or "")
        specialist_agent_id = _validate_agent_id(
            metadata.get("assigned_specialist_agent_id"),
            fallback=resolve_specialist_agent_id(target_language),
        )
        ui_target_files = sorted(
            {
                str(f.get("path")).strip()
                for f in (generated_output.get("files") or [])
                if isinstance(f, dict)
                and (
                    any(
                        str(f.get("path") or "").lower().endswith(ext)
                        for ext in (".css", ".scss", ".html")
                    )
                    or any(
                        tok in str(f.get("path") or "").lower()
                        for tok in ("ui/", "view", "audio", "style")
                    )
                )
            }
        )
        vis_repair_tok = current_phase_category.set("visual_repair")
        try:
            repaired = await rt._pkg().generate_code_from_contract(
                mission_context={
                    **rt._mission_context(mission, metadata),
                    "feature_contract": metadata.get("feature_contract"),
                    "specialist_plan": metadata.get("specialist_plan"),
                    "visual_design_brief": visual_brief,
                    "audio_design_brief": audio_brief,
                    "visual_qc_feedback": {
                        "visual_score": report.get("visual_score"),
                        "ux_journey_score": report.get("ux_journey_score"),
                        "modernity_grade": report.get("modernity_grade"),
                        "audio_verdict": report.get("audio_verdict"),
                        "target_files": ui_target_files,
                        "layout_defects": report.get("layout_defects") or [],
                        "journey_findings": report.get("journey_findings") or [],
                        "visual_upgrade_actions": report.get("visual_upgrade_actions") or [],
                        "audio_findings": report.get("audio_findings") or [],
                        "previous_code": current_code[:80000],
                    },
                },
                specialist_agent_id=specialist_agent_id,
                mission_contract=(
                    metadata.get("mission_contract")
                    if isinstance(metadata.get("mission_contract"), dict)
                    else {}
                ),
                logicnodes=[],
                target_language=target_language,
            )
        except Exception as exc:
            LOGGER.warning("visual polish repair failed for %s: %s", mission.mission_id, exc, exc_info=True)
            repaired = None
        finally:
            current_phase_category.reset(vis_repair_tok)

        if isinstance(repaired, dict) and str(repaired.get("generated_code") or "").strip():
            merged_code = merge_repaired_files(
                current_code,
                str(repaired.get("generated_code") or ""),
                original_files=(
                    original_output.get("files")
                    if isinstance(original_output.get("files"), list)
                    else None
                ),
            )
            candidate = dict(original_output)
            candidate["generated_code"] = merged_code
            candidate["code"] = merged_code
            candidate["code_length_chars"] = len(merged_code)
            parsed_tree = parse_file_tree(merged_code)
            if parsed_tree:
                candidate["files"] = [
                    {"path": item["path"], "content": item["content"]}
                    for item in parsed_tree
                ]
                candidate["file_count"] = len(parsed_tree)
            recheck = await rt.run_runtime_qc(
                mission_id=mission.mission_id,
                generated_output=candidate,
                testdata_manifest=manifest,
                integration_tests=(
                    metadata.get("integration_tests")
                    if isinstance(metadata.get("integration_tests"), dict)
                    else None
                ),
                language=target_language,
                settings=settings,
            )
            if recheck.get("verdict") == "FAIL":
                LOGGER.warning(
                    "visual polish repair regressed functional QC for %s; rolling back",
                    mission.mission_id,
                )
                metadata["visual_qc_repair_rolled_back"] = True
                metadata["generated_output"] = original_output
            else:
                generated_output = candidate
                metadata["generated_output"] = candidate
                metadata["visual_qc_repair_rolled_back"] = False
                try:
                    from ..workspace import sync_generated_output_to_workspace

                    await asyncio.to_thread(
                        sync_generated_output_to_workspace,
                        mission.mission_id,
                        metadata,
                        candidate,
                        commit_message=f"mission {mission.mission_id}: visual/ux/audio polish",
                        settings=settings,
                    )
                    mission_for_export = await asyncio.to_thread(
                        rt._pkg().storage.update_mission_metadata,
                        settings,
                        mission.mission_id,
                        metadata,
                    ) or mission
                    mission_for_export.metadata = metadata
                    refreshed = await rt._ensure_verified_build_artifact(
                        app=app,
                        settings=settings,
                        mission=mission_for_export,
                    )
                    if isinstance(getattr(refreshed, "metadata", None), dict):
                        metadata = with_chain_defaults(
                            refreshed.metadata,
                            getattr(mission, "requested_target_language", target_language),
                        )
                except Exception as exc:
                    LOGGER.warning(
                        "post-polish workspace sync failed for %s: %s",
                        mission.mission_id,
                        exc,
                    )
                report = await run_visual_audio_qc(
                    mission_id=mission.mission_id,
                    generated_output=candidate,
                    language=target_language,
                    settings=settings,
                    visual_brief=visual_brief,
                    audio_brief=audio_brief,
                    browser_smoke_audio=(
                        (recheck.get("browser_smoke") or {}).get("audio")
                        if isinstance(recheck.get("browser_smoke"), dict)
                        else None
                    ),
                    output_dir=delivery_root,
                )

    metadata["visual_qc_report"] = report
    v_verdict = str(report.get("verdict") or "WARN").upper()
    event_type = (
        "MISSION_VISUAL_QC_PASSED"
        if v_verdict == "PASS"
        else "MISSION_VISUAL_QC_BLOCKED"
        if v_verdict == "FAIL"
        else "MISSION_VISUAL_QC_WARNED"
    )
    append_chain_event(
        metadata,
        event_type=event_type,
        agent_id="AGENT-42-DESIGNER",
        details={
            "verdict": v_verdict,
            "visual_score": report.get("visual_score"),
            "ux_journey_score": report.get("ux_journey_score"),
            "modernity_grade": report.get("modernity_grade"),
            "capture_mode": report.get("capture_mode"),
            "audio_verdict": report.get("audio_verdict"),
        },
    )
    from ..audit_events import record_support_agent_action

    await record_support_agent_action(
        app,
        mission_id=mission.mission_id,
        mission=mission,
        agent_id="AGENT-42-DESIGNER",
        event_type=event_type,
        status="SUCCESS" if v_verdict == "PASS" else ("FAILED" if v_verdict == "FAIL" else "WARNING"),
        payload_summary={
            "verdict": v_verdict,
            "visual_score": report.get("visual_score"),
            "ux_journey_score": report.get("ux_journey_score"),
            "capture_mode": report.get("capture_mode"),
        },
    )
    try:
        from ..protocol_bus_producer import send_delta_audit

        v_score = float(report.get("visual_score") or (100 if v_verdict == "PASS" else 50)) / 100.0
        await asyncio.to_thread(
            send_delta_audit,
            settings=settings,
            sender="AGENT-42-DESIGNER",
            recipient="broadcast",
            audit_result=v_verdict.lower(),
            verification_method="visual_qc",
            tolerance_score=max(0.0, min(1.0, v_score)),
            findings={
                "mission_id": mission.mission_id,
                "visual_score": report.get("visual_score"),
                "ux_journey_score": report.get("ux_journey_score"),
                "audio_verdict": report.get("audio_verdict"),
            },
            correlation_id=f"delta-{mission.mission_id}-visual-qc",
        )
    except Exception as exc:  # noqa: BLE001
        LOGGER.debug(
            "Delta visual QC dispatch skipped for %s: %s",
            mission.mission_id,
            type(exc).__name__,
        )
    if audio_brief:
        append_chain_event(
            metadata,
            event_type="MISSION_AUDIO_QC_VERIFIED",
            agent_id="AGENT-43-AUDIO",
            details={
                "audio_verdict": report.get("audio_verdict"),
                "mute_control_detected": bool(report.get("mute_control_detected")),
            },
        )
        await record_support_agent_action(
            app,
            mission_id=mission.mission_id,
            mission=mission,
            agent_id="AGENT-43-AUDIO",
            event_type="MISSION_AUDIO_QC_VERIFIED",
            status=(
                "SUCCESS"
                if str(report.get("audio_verdict") or "").upper() in {"PASS", "VERIFIED", ""}
                else "WARNING"
            ),
            payload_summary={
                "audio_verdict": report.get("audio_verdict"),
                "mute_control_detected": bool(report.get("mute_control_detected")),
            },
        )
    should_block = bool(
        _setting_bool(settings, "visual_qc_enforcement_enabled", False)
        and v_verdict == "FAIL"
    )
    report["blocking"] = should_block
    metadata["visual_qc_blocked"] = should_block
    updated = await asyncio.to_thread(
        rt._pkg().storage.update_mission_metadata,
        settings,
        mission.mission_id,
        metadata,
    )
    return updated or mission, should_block

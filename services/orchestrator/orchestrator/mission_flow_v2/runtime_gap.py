"""Revision-specific post-build findings, repair prompts and repeat checks."""

from __future__ import annotations

from typing import Any

from ..expanded_roles import compute_artifact_digest
from .base import _setting_bool


def gap_blocks(metadata: dict[str, Any]) -> bool:
    """Keep failure and incomplete checks closed across retries and cached QC."""
    report = metadata.get("gap_analysis_report")
    if report is None:
        return False
    if not isinstance(report, dict):
        return True
    counts = report.get("counts") or {}
    return (
        report.get("passed") is not True
        or report.get("verdict") != "PASS"
        or bool(report.get("blocking_gaps"))
        or not isinstance(counts, dict)
        or counts.get("blocking", 0) != 0
    )


def stale_revision(metadata: dict[str, Any], cached: dict[str, Any]) -> bool:
    """Never authorize a changed bundle with the previous bundle's QC result."""
    gap = metadata.get("gap_analysis_report")
    digest = compute_artifact_digest(metadata.get("generated_output"))
    return bool(
        metadata.get("post_qc_pending")
        or (cached.get("artifact_digest") and cached["artifact_digest"] != digest)
        or (isinstance(gap, dict) and gap.get("artifact_digest") and gap["artifact_digest"] != digest)
        or (cached.get("artifact_digest") and gap is None)
    )


def gap_repair_context(
    report: dict[str, Any], output: dict[str, Any], targets: list[str]
) -> dict[str, Any]:
    """Use the same bounded, file-aware repair prompt as compiler failures."""
    from ..gap_analysis import _extract_bundle_and_files
    from ..rqca_repair import build_surgical_repair_context

    bundle, _ = _extract_bundle_and_files(output)
    findings = [g for g in (report.get("blocking_gaps") or [])[:12] if isinstance(g, dict)]
    diagnostics = [
        f"{str(g.get('file') or '')[:180]}:{str(g.get('line') or '')[:10]} "
        f"{str(g.get('kind') or 'gap')[:80]}: {str(g.get('message') or '')[:320]}"
        for g in findings
    ]
    return build_surgical_repair_context(
        generated_code=bundle,
        max_attempts=1,
        execution={
            "command": "Post-build gap analysis and runtime sweep",
            "exit_code": 1,
            "stderr_preview": "\n".join(diagnostics),
            "cross_file_findings": [*findings, *({"file": p} for p in targets[:12])],
        },
    )


def passed_execution(result: dict[str, Any]) -> bool:
    """A skipped, advisory or launch-only check cannot promote a repair."""
    return (
        result.get("verdict") == "PASS"
        and result.get("passed", True) is True
        and not result.get("skipped")
        and not result.get("dry_run")
        and not result.get("fallback_used")
        and str(result.get("source") or "").lower() not in {"fallback", "dry_run", "advisory"}
        and str(result.get("verified_scope_detail") or "").lower()
        not in {"started_only", "syntax_only", "static_check", "typecheck_with_external_stubs"}
    )


async def refresh_entrypoint(
    *,
    settings: Any,
    mission_id: str,
    metadata: dict[str, Any],
    output: dict[str, Any],
    language: str,
) -> None:
    from ..entrypoint_sweep import run_non_ui_entrypoint_sweep
    from ..visual_qc import _find_browser_page_in_output

    metadata.pop("entrypoint_sweep_report", None)
    if _find_browser_page_in_output(output) is not None or not _setting_bool(
        settings, "entrypoint_sweep_enabled", True
    ):
        return
    report = await run_non_ui_entrypoint_sweep(
        mission_id=mission_id, generated_output=output, language=language, settings=settings
    )
    if report.get("verdict") == "ERROR":
        raise RuntimeError("Entrypoint sweep failed to run")
    if report.get("verdict") != "SKIPPED":
        metadata["entrypoint_sweep_report"] = report


async def repeat_candidate_checks(
    *,
    rt: Any,
    settings: Any,
    mission: Any,
    metadata: dict[str, Any],
    output: dict[str, Any],
    execution: dict[str, Any],
    visual: dict[str, Any] | None,
    language: str,
) -> bool:
    """Recheck the candidate in isolated metadata without recursively repairing it."""
    from ..security_engineering import run_security_qc_audit
    from ..visual_qc import run_visual_audio_qc

    prior_entry = metadata.get("entrypoint_sweep_report")
    prior_live = bool(metadata.pop("error_sweep_report", None)) or (
        (visual or {}).get("capture_mode") == "chromium_live"
    )
    metadata.pop("visual_qc_report", None)
    if visual or prior_live:
        smoke = execution.get("browser_smoke") or {}
        fresh = await run_visual_audio_qc(
            mission_id=mission.mission_id,
            generated_output=output,
            language=language,
            settings=settings,
            visual_brief=metadata.get("visual_design_brief"),
            audio_brief=metadata.get("audio_design_brief"),
            browser_smoke_audio=smoke.get("audio"),
        )
        if prior_live and fresh.get("capture_mode") != "chromium_live":
            return False
        if fresh.get("verdict") in {"FAIL", "ERROR"}:
            return False
        metadata["visual_qc_report"] = fresh
    await refresh_entrypoint(
        settings=settings, mission_id=mission.mission_id, metadata=metadata,
        output=output, language=language,
    )
    if prior_entry and (metadata.get("entrypoint_sweep_report") or {}).get("verdict") != "PASS":
        return False
    if isinstance(metadata.get("security_qc_report"), dict):
        security = await run_security_qc_audit(
            mission_id=mission.mission_id,
            generated_output=output,
            language=language,
            security_spec=metadata.get("security_architecture_spec"),
            standards_dossier=metadata.get("standards_dossier"),
            mission_context=rt._mission_context(mission, metadata),
            mission_contract=metadata.get("mission_contract"),
        )
        if security.get("verdict") not in {"PASS", "WARN"}:
            return False
        metadata["security_qc_report"] = security
    return True

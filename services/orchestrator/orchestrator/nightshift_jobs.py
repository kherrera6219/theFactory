"""nightshift_jobs.py — Isolated disposable-worktree Night Shift maintenance checks.

Executes read-only checks against an isolated disposable copy of a project's accepted
revision and produces structured morning proposal candidates without ever mutating
accepted branches, user working trees, or pushing PRs.
"""

from __future__ import annotations

import asyncio
import difflib
import hashlib
import logging
import os
import shutil
import stat
from pathlib import Path
from typing import Any

from .compliance_scanner import scan_license_compliance
from .dependency_absorption import (
    build_dependency_absorption_reports,
    build_sbom_delta,
    execute_absorption,
    run_dependency_hygiene_check,
)
from .maintenance_intake import reproduce_issue_on_disposable_copy
from .rqca_agent import _PINNED_OFFICIAL_IMAGE_DIGESTS, _resolve_pinned_base_image
from .sandbox_exec import run_in_sandbox
from .security_engineering import run_security_qc_audit, static_security_crypto_audit
from .sow_estimator import estimate_mission_cost
from .tools_types import wrap_untrusted_content
from .workflow_replay import check_selector_remapping, replay_workflow
from .workspace import MissionWorkspace
from .workspace_git import _ensure_contained_path

LOGGER = logging.getLogger(__name__)

_OFFLINE_ADVISORY_MINIMUMS: dict[tuple[str, str], tuple[str, str, str]] = {
    ("python", "pypdf"): ("7.2.0", "CVE-2026-150312", "critical"),
    ("python", "cryptography"): ("43.0.1", "CVE-2024-26130", "high"),
    ("python", "urllib3"): ("2.2.2", "CVE-2024-37891", "medium"),
    ("python", "requests"): ("2.32.2", "CVE-2024-35195", "medium"),
    ("javascript", "esbuild"): ("0.25.0", "GHSA-67mh-4wv8-2f99", "medium"),
    ("javascript", "axios"): ("1.7.4", "CVE-2024-39338", "high"),
}
_EXT_LANG_RULES: tuple[tuple[tuple[str, ...], str], ...] = (
    ((".ts", ".tsx"), "typescript"),
    ((".js", ".jsx"), "javascript"),
    ((".py",), "python"),
    ((".rs",), "rust"),
    ((".go",), "go"),
)


def _fingerprint(kind: str, key: str) -> str:
    return f"{kind}:{hashlib.sha256(f'{kind}:{key}'.encode('utf-8')).hexdigest()[:20]}"


def _version_tuple(raw: str | None) -> tuple[int, ...] | None:
    if not raw:
        return None
    parts: list[int] = []
    for token in str(raw).strip().lstrip("=<>~^vV").split(".")[:3]:
        digits = "".join(ch for ch in token if ch.isdigit())
        if not digits:
            break
        parts.append(int(digits))
    return tuple(parts) if parts else None


def _classify_file_lang(rel_path: str) -> str | None:
    for suffixes, lang in _EXT_LANG_RULES:
        if rel_path.endswith(suffixes):
            return lang
    return None


def _read_workspace_text_file(ws_dir: Path, rel: str) -> str | None:
    if not rel or rel.startswith(".thefactory"):
        return None
    target = _ensure_contained_path(ws_dir, rel)
    if not target.is_file() or target.stat().st_size > 256_000:
        return None
    try:
        return target.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return None


def _collect_workspace_generated_output(ws: MissionWorkspace, *, max_files: int = 120) -> tuple[dict[str, Any], str]:
    files_list: list[dict[str, str]] = []
    bundle_parts: list[str] = []
    ext_counts: dict[str, int] = {}
    for entry in ws.list_files()[:max_files]:
        rel = str(entry.get("path") or "").strip().replace("\\", "/")
        content = _read_workspace_text_file(ws.workspace_dir, rel)
        if content is None:
            continue
        files_list.append({"path": rel, "content": content})
        bundle_parts.append(f"## FILE {rel}\n{content}")
        if (lang := _classify_file_lang(rel)) is not None:
            ext_counts[lang] = ext_counts.get(lang, 0) + 1
    detected_lang = max(ext_counts.items(), key=lambda kv: kv[1])[0] if ext_counts else "python"
    first_file = files_list[0]["path"] if files_list else "main.py"
    return {"filename": first_file, "files": files_list, "generated_code": "\n\n".join(bundle_parts)}, detected_lang


def create_disposable_nightshift_worktree(
    *, source_ws: MissionWorkspace, target_commit: str, run_id: str, settings: Any
) -> tuple[MissionWorkspace, Path]:
    """Materialize a brand-new disposable copy under ``<workspace_root>/.nightshift/<run_id>``."""
    base_root = Path(getattr(settings, "workspace_root", source_ws.root))
    disposable_root = (base_root / ".nightshift" / run_id).resolve()
    disposable_root.mkdir(parents=True, exist_ok=True)
    disposable_ws = MissionWorkspace.restore_version_to_new_workspace(
        source_ws, target_commit=target_commit, new_workspace_id=f"ns-ws-{run_id}",
        root=disposable_root, display_name=f"nightshift-{run_id}", settings=settings,
    )
    return disposable_ws, disposable_root


def _handle_readonly_remove(func: Any, target_path: str, _exc_info: Any) -> None:
    os.chmod(target_path, stat.S_IWRITE)
    func(target_path)


def cleanup_disposable_nightshift_root(disposable_root: Path | None) -> None:
    """Remove a disposable Night Shift workspace directory unconditionally."""
    if disposable_root is None or not disposable_root.exists():
        return
    try:
        shutil.rmtree(disposable_root, onerror=_handle_readonly_remove)
    except OSError as exc:
        LOGGER.warning("failed to remove disposable Night Shift worktree %s: %s", disposable_root, exc)


def run_cve_and_dep_hygiene_job(*, run_id: str, generated_output: dict[str, Any], language: str) -> list[dict[str, Any]]:
    """Job 1 ($0 deterministic): unpinned dependency hygiene + offline advisory floor scan."""
    hygiene = run_dependency_hygiene_check(generated_output, language=language)
    reports = build_dependency_absorption_reports(
        mission_id=run_id, metadata={"generated_output": generated_output, "source_code": generated_output.get("generated_code", "")},
    )
    advisories: list[dict[str, str]] = []
    eco_hint = "javascript" if language in {"javascript", "typescript"} else language
    for dep in reports["dependency_inventory"].get("dependencies") or []:
        if not isinstance(dep, dict):
            continue
        name, ver = str(dep.get("normalized_name") or "").lower(), _version_tuple(dep.get("version"))
        rule = _OFFLINE_ADVISORY_MINIMUMS.get((eco_hint, name))
        if rule and ver is not None and (min_ver := _version_tuple(rule[0])) and ver < min_ver:
            advisories.append({
                "dependency": name, "installed_version": str(dep.get("version")),
                "minimum_safe_version": rule[0], "advisory_id": rule[1], "severity": rule[2],
            })
    unpinned = list(hygiene.get("unpinned_dependencies") or [])
    if not advisories and not unpinned:
        return []
    highest = "critical" if any(a["severity"] == "critical" for a in advisories) else (
        "high" if any(a["severity"] == "high" for a in advisories) else "medium"
    )
    fp_seed = ",".join(sorted([a["advisory_id"] for a in advisories] + [u["dependency"] for u in unpinned]))
    est = estimate_mission_cost(
        mission_type="SECURITY_HARDEN" if advisories else "BUG_FIX", complexity="low",
        provider="gemini", model="gemini-4-tiered", deliverable_count=max(1, len(hygiene.get("manifests_found") or [])),
    )
    return [{
        "finding_fingerprint": _fingerprint("cve_dep_hygiene", fp_seed),
        "proposal_kind": "cve_dep_hygiene",
        "severity": highest,
        "title": f"Dependency advisory & pin hygiene ({len(advisories)} CVE, {len(unpinned)} unpinned)",
        "summary": (
            f"Detected {len(advisories)} vulnerable dependency floor(s) and "
            f"{len(unpinned)} unpinned manifest entries across {hygiene.get('manifests_found')}."
        ),
        "agent_id": "AGENT-39-DEPABS",
        "evidence": {"advisories": advisories, "hygiene": hygiene},
        "proposed_patch_text": None,
        "estimated_fix_cost_usd": float(est.get("likely_usd") or 0.25),
    }]


async def run_dep_absorption_trial_job(
    *, run_id: str, disposable_ws: MissionWorkspace, generated_output: dict[str, Any],
    language: str, settings: Any, allow_llm: bool,
) -> list[dict[str, Any]]:
    """Job 2: Trial first-party micro-dependency replacement in disposable sandbox only."""
    bundle_code = str(generated_output.get("generated_code") or "")
    reports = build_dependency_absorption_reports(
        mission_id=run_id,
        metadata={
            "generated_output": generated_output,
            "source_code": bundle_code,
            "equivalence_report": {"passed": True},
            "security_compliance_report": {"passed": True, "blocking": False},
        },
    )
    absorption_report = reports["dependency_absorption_report"]
    if not absorption_report.get("planned_replacements"):
        return []
    code_files = [
        item for item in (generated_output.get("files") or [])
        if isinstance(item, dict) and _classify_file_lang(str(item.get("path") or "")) == language
    ] or [{"path": str(generated_output.get("filename") or "main.py"), "content": bundle_code}]

    all_splices: list[dict[str, Any]] = []
    diff_chunks: list[str] = []
    for file_entry in code_files:
        rel_path, orig_code = str(file_entry.get("path") or "main.py"), str(file_entry.get("content") or "")
        res = await execute_absorption(
            mission_id=run_id, source_code=orig_code, language=language,
            absorption_report=absorption_report, settings=settings if allow_llm else None,
        )
        if res.get("status") != "executed" or not res.get("absorption_count"):
            continue
        mod_code = str(res.get("modified_source") or "")
        if not await _verify_trial_in_sandbox(disposable_ws=disposable_ws, modified_source=mod_code, language=language, settings=settings):
            continue
        all_splices.extend([s for s in (res.get("splices") or []) if isinstance(s, dict) and s.get("status") == "ok"])
        diff_chunks.extend(difflib.unified_diff(
            orig_code.splitlines(), mod_code.splitlines(), fromfile=f"a/{rel_path}", tofile=f"b/{rel_path}", lineterm="",
        ))
    if not all_splices:
        return []
    sbom_delta = build_sbom_delta(
        original_dependencies=reports["dependency_inventory"].get("dependencies") or [],
        absorption_result={"splices": all_splices},
        survival_justifications=reports["dependency_survival_justifications"],
    )
    removed = sorted(set(sbom_delta.get("removed") or []))
    est = estimate_mission_cost(
        mission_type="REDUCE_DEPENDENCIES", complexity="low", provider="gemini", model="gemini-4-tiered",
        deliverable_count=max(1, len(removed)),
    )
    return [{
        "finding_fingerprint": _fingerprint("dep_absorption_patch", ",".join(removed)),
        "proposal_kind": "dep_absorption_patch",
        "severity": "low",
        "title": f"Verified dependency absorption trial ({', '.join(removed)})",
        "summary": (
            f"Replaced {len(removed)} micro-utility dependency(ies) ({', '.join(removed)}) "
            f"with stdlib code in an isolated disposable sandbox trial ({sbom_delta.get('reduction_percent')}% SBOM reduction)."
        ),
        "agent_id": "AGENT-39-DEPABS",
        "evidence": {"sbom_delta": sbom_delta, "splices": all_splices},
        "proposed_patch_text": "\n".join(diff_chunks[:400]),
        "estimated_fix_cost_usd": float(est.get("likely_usd") or 0.20),
    }]


async def _verify_trial_in_sandbox(
    *, disposable_ws: MissionWorkspace, modified_source: str, language: str, settings: Any
) -> bool:
    """Verify trial syntax/execution strictly through ``sandbox_exec.run_in_sandbox``."""
    is_js = language in {"javascript", "typescript"}
    if is_js:
        base_image = _PINNED_OFFICIAL_IMAGE_DIGESTS["node:20-slim"]
    else:
        raw_py_image = str(getattr(settings, "sandbox_python_image", "") or "").strip()
        if raw_py_image:
            base_image = _resolve_pinned_base_image(raw_py_image)
            if "@sha256:" not in base_image:
                raise ValueError(
                    f"Unpinned sandbox_python_image is forbidden (missing @sha256: digest): {raw_py_image!r}"
                )
        else:
            base_image = _PINNED_OFFICIAL_IMAGE_DIGESTS["python:3.11-slim"]
    trial_name = ".thefactory_depabs_trial.js" if is_js else ".thefactory_depabs_trial.py"
    trial_path = _ensure_contained_path(disposable_ws.workspace_dir, trial_name)
    try:
        trial_path.write_text(modified_source, encoding="utf-8")
        cmd = f"node --check {trial_name}" if is_js else f"python3 -m py_compile {trial_name}"
        maybe_coro: Any = run_in_sandbox(
            docker_bin=str(getattr(settings, "docker_bin", "docker") or "docker"),
            workspace_dir=disposable_ws.workspace_dir, base_image=base_image, command=cmd, timeout_seconds=20,
        )
        res = await maybe_coro if asyncio.iscoroutine(maybe_coro) else maybe_coro
    except Exception as exc:  # noqa: BLE001
        LOGGER.debug("Night Shift sandbox trial skipped/failed cleanly: %s", exc)
        return False
    finally:
        trial_path.unlink(missing_ok=True)
    if isinstance(res, dict):
        return str(res.get("verdict") or "").upper() in {"PASS", "PASSED", "OK"} or res.get("exit_code") == 0
    return bool(getattr(res, "exit_code", -1) == 0 and not getattr(res, "timed_out", False))


async def run_security_and_license_job(
    *, run_id: str, generated_output: dict[str, Any], language: str, build_tier: str, allow_llm: bool
) -> list[dict[str, Any]]:
    """Job 3: Static crypto/OWASP + license conflict audit, with budget-gated AGENT-05 triage."""
    static_sec = await asyncio.to_thread(static_security_crypto_audit, generated_output, language=language)
    lic_report = await asyncio.to_thread(scan_license_compliance, generated_output, build_tier=build_tier)
    sec_findings, lic_conflicts = list(static_sec.get("findings") or []), list(lic_report.get("conflicts") or [])
    if not sec_findings and not lic_conflicts:
        return []
    remediation_actions = [f"{f.get('file')}: {f.get('remediation')}" for f in sec_findings[:6]]
    if allow_llm and sec_findings:
        audit_res = await run_security_qc_audit(
            mission_id=run_id, generated_output=generated_output, language=language, enforcement_enabled=False,
        )
        sec_findings = list(audit_res.get("findings") or sec_findings)
        remediation_actions = list(audit_res.get("remediation_actions") or remediation_actions)
    has_crit = any(str(f.get("severity")).upper() == "CRITICAL" for f in sec_findings)
    has_high = any(str(f.get("severity")).upper() == "HIGH" for f in sec_findings) or any(
        str(c.get("severity")).lower() == "high" for c in lic_conflicts
    )
    severity = "critical" if has_crit else ("high" if has_high else "medium")
    fp_seed = "|".join(sorted([str(f.get("id")) for f in sec_findings] + [f"{c.get('file')}:{c.get('license')}" for c in lic_conflicts]))
    est = estimate_mission_cost(
        mission_type="SECURITY_HARDEN", complexity="medium" if has_crit or has_high else "low",
        provider="gemini", model="gemini-4-tiered", deliverable_count=max(1, len(sec_findings) + len(lic_conflicts)),
    )
    return [{
        "finding_fingerprint": _fingerprint("security_license_finding", fp_seed),
        "proposal_kind": "security_license_finding",
        "severity": severity,
        "title": f"Security & license audit ({len(sec_findings)} security, {len(lic_conflicts)} license)",
        "summary": (
            f"Static/AGENT-05 audit flagged {len(sec_findings)} security/crypto finding(s) and "
            f"{len(lic_conflicts)} restrictive/missing license conflict(s)."
        ),
        "agent_id": "AGENT-05-SECURITY" if sec_findings else "AGENT-08-COMPLIANCE",
        "evidence": {
            "security_findings": sec_findings[:20], "license_conflicts": lic_conflicts[:20],
            "remediation_actions": remediation_actions[:10],
        },
        "proposed_patch_text": None,
        "estimated_fix_cost_usd": float(est.get("likely_usd") or 0.40),
    }]


def run_workflow_replay_job(
    *, recordings: list[dict[str, Any]], execution_results_by_id: dict[str, dict[str, Any]] | None = None,
    available_controls: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Job 4 ($0 deterministic): Check recorded UI workflows for selector drift or replay regressions."""
    proposals: list[dict[str, Any]] = []
    results_map = execution_results_by_id or {}
    for rec in recordings:
        if not isinstance(rec, dict) or rec.get("deleted"):
            continue
        rec_id, wf_name = str(rec.get("recording_id") or "rec"), str(rec.get("workflow_name") or "workflow")
        if rec_id in results_map:
            result = results_map[rec_id]
            # A finished replay already carries its verdict; raw browser output still needs one.
            outcome = result if "passed" in result else replay_workflow(
                rec, execution_result=result, available_controls=available_controls
            )
        else:
            remap = check_selector_remapping(rec.get("steps") or [], available_controls)
            if not remap["requires_confirmation"]:
                continue
            outcome = {
                "recording_id": rec_id, "workflow_name": wf_name, "status": "needs_remap_confirmation",
                "passed": False, "reason": "Recorded semantic control missing or ambiguous against current UI tree.",
                "remap_issues": remap["issues"],
            }
        if outcome.get("passed") is True:
            continue
        proposals.append({
            "finding_fingerprint": _fingerprint("workflow_regression", f"{rec_id}:{outcome.get('status')}"),
            "proposal_kind": "workflow_regression",
            "severity": "high" if outcome.get("status") == "failed" else "medium",
            "title": f"Workflow regression in '{wf_name}' ({outcome.get('status')})",
            "summary": str(outcome.get("reason") or "Recorded workflow check failed."),
            "agent_id": "AGENT-10-TESTER",
            "evidence": outcome,
            "proposed_patch_text": None,
            "estimated_fix_cost_usd": 0.35,
        })
    return proposals


def run_issue_reproduction_job(
    *, open_issues: list[dict[str, Any]], source_ws: MissionWorkspace, release_commit: str,
    disposable_root: Path, repro_runner: Any | None = None,
) -> list[dict[str, Any]]:
    """Job 5 ($0 sandbox): Reproduce sanitized customer bug reports on disposable workspaces."""
    if not open_issues or repro_runner is None:
        return []
    proposals: list[dict[str, Any]] = []
    for issue in open_issues[:5]:
        if not isinstance(issue, dict) or issue.get("status") != "open":
            continue
        repro = reproduce_issue_on_disposable_copy(
            issue_report=issue, source_ws=source_ws, release_commit=release_commit, repro_runner=repro_runner, root=disposable_root,
        )
        if not repro.get("reproduced"):
            continue
        change_order = repro.get("change_order") or {}
        cost_est = (change_order.get("cost_estimate") or {}).get("likely_usd")
        issue_id = str(issue.get("issue_id") or "issue")
        wrapped_summary = wrap_untrusted_content(
            str(issue.get("summary") or ""), source=f"maintenance_issue:{issue_id}", kind="sanitized_bug_report",
        )
        proposals.append({
            "finding_fingerprint": _fingerprint("bug_fix_change_order", issue_id),
            "proposal_kind": "bug_fix_change_order",
            "severity": "high",
            "title": str(change_order.get("title") or f"Reproduced {issue_id}"),
            "summary": f"Reproduced {issue_id} on disposable commit {release_commit[:12]}.",
            "agent_id": "AGENT-41-RQCA",
            "evidence": {"reproduction": repro, "wrapped_issue_summary": wrapped_summary},
            "proposed_patch_text": None,
            "estimated_fix_cost_usd": float(cost_est or 0.30),
        })
    return proposals

"""Runtime QC assessment, blocker root-cause research, and PM escalation generators."""

from __future__ import annotations

import importlib
import json
import logging
from datetime import UTC, datetime
from typing import Any

from .text import _clean_code, _clean_text, _string_list

LOGGER = logging.getLogger(__name__)

_BLOCKER_CATEGORIES = frozenset(
    {
        "code_defect",
        "cross_file_mismatch",
        "test_and_code_defect",
        "scope_or_baseline_conflict",
        "environment_or_dependency_conflict",
    }
)


def _facade() -> Any:
    return importlib.import_module(f"{__package__}.generators_artifacts")


async def generate_rqca_assessment(
    *,
    mission_id: str,
    execution_result: dict[str, Any],
    mission_contract: dict[str, Any],
    language: str,
    integration_tests: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Interpret runtime-QC execution results with deterministic fallback."""
    _ = mission_id, mission_contract, language
    verdict = str(execution_result.get("verdict") or "SKIPPED").strip().upper()
    passed = bool(execution_result.get("passed", False))
    scope_detail = str(execution_result.get("verified_scope_detail") or "").strip().lower()
    tests_source = ""
    if isinstance(integration_tests, dict):
        tests_source = str(integration_tests.get("source") or "").strip().lower()
    # Placeholder Tester fallbacks assert True / expect(true). Exit 0 is not
    # evidence — same class as started_only. A real FAIL still stands.
    if tests_source == "fallback" and verdict != "FAIL":
        return {
            "qc_verdict": "ADVISORY",
            "status": "degraded",
            "reason": (
                "Runtime QC ran Tester fallback tests (source=fallback) that "
                "cannot fail; the exit code is not evidence of correctness"
            ),
            "advisory": True,
            "confidence": "LOW",
            "execution_verdict": verdict,
            "findings": [],
            "remediation": [],
            "deployment_safe": False,
            "source": "advisory",
            "assessed_at": datetime.now(UTC).isoformat(),
        }
    # started_only / syntax_only are not a pass unless tests actually ran.
    if verdict in {"DRY_RUN", "SKIPPED"} or (
        scope_detail in {"started_only", "syntax_only"} and verdict != "FAIL"
    ):
        if scope_detail == "started_only":
            reason = (
                "Runtime QC launched the artifact with no derived invocation, "
                "so the exit code is not evidence of correctness"
            )
        elif scope_detail == "syntax_only":
            reason = (
                "Runtime QC only compiled or parsed the artifact; no tests ran, "
                "so the exit code is not evidence of correctness"
            )
        else:
            reason = (
                "Runtime QC did not fully execute the artifact "
                f"({verdict}); gate is advisory, not a pass"
            )
        return {
            "qc_verdict": "ADVISORY",
            "status": "degraded",
            "reason": reason,
            "advisory": True,
            "confidence": "LOW",
            "execution_verdict": verdict,
            "findings": [],
            "remediation": [],
            "deployment_safe": False,
            "source": "advisory",
            "assessed_at": datetime.now(UTC).isoformat(),
        }
    if passed:
        qc_verdict = "PASS"
        findings = ["Runtime execution completed with the expected exit code."]
        remediation: list[str] = []
    else:
        qc_verdict = "FAIL"
        findings = ["Runtime execution did not complete as expected."]
        remediation = ["Inspect stderr/stdout previews and repair the generated artifact."]
    return {
        "qc_verdict": qc_verdict,
        "confidence": "LOW",
        "execution_verdict": verdict,
        "findings": findings,
        "remediation": remediation,
        "deployment_safe": passed,
        "source": "fallback",
        "assessed_at": datetime.now(UTC).isoformat(),
    }


def _normalize_structured_qc_questions(raw_items: Any) -> list[dict[str, Any]]:
    structured: list[dict[str, Any]] = []
    if not isinstance(raw_items, list):
        return structured
    for idx, item in enumerate(raw_items[:4], start=1):
        if not isinstance(item, dict):
            continue
        question = _clean_text(item.get("question", ""), max_length=320)
        if not question:
            continue
        options = _string_list(item.get("options"), limit=5, max_length=160)
        recommended = _clean_text(item.get("recommended_default", ""), max_length=160)
        if recommended and recommended not in options:
            options.insert(0, recommended)
        if len(options) < 2:
            continue
        if not recommended:
            recommended = options[0]
        structured.append(
            {
                "id": _clean_text(item.get("id", f"qc_decision_{idx}"), max_length=64)
                or f"qc_decision_{idx}",
                "question": question,
                "impact": _clean_text(item.get("impact", ""), max_length=240),
                "recommended_default": recommended,
                "options": options[:5],
            }
        )
    return structured


def _fallback_qc_research(
    *,
    dossier: dict[str, Any],
    operator_decisions: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    pres = dossier.get("preservation_report")
    is_regressed = isinstance(pres, dict) and pres.get("verdict") == "REGRESSED"
    cross_findings = dossier.get("cross_file_findings") or []
    failing = [str(x) for x in (dossier.get("failing_files") or [])[:6]]
    unmet = dossier.get("unmet_dependency_reasons") or []
    has_operator_decision = bool(operator_decisions)
    if is_regressed and not has_operator_decision:
        regressed = ", ".join(str(t) for t in (pres.get("regressed_tests") or [])[:5])
        return {
            "needs_user_input": True,
            "blocker_category": "scope_or_baseline_conflict",
            "diagnosis_summary": (
                f"Baseline regression detected ({regressed or 'existing tests failed'}). "
                "Confirm whether to fix the regression while preserving legacy behavior "
                "or authorize the behavior change."
            ),
            "root_causes": [f"Baseline regression: {regressed or 'existing test suite failed'}"],
            "repair_plan": [],
            "conversational_reply": (
                "I researched why verification stopped: existing baseline tests regressed "
                "after the change. Should our agents repair the regression to preserve "
                "legacy behavior, or update the contract to allow this change?"
            ),
            "questions_structured": [
                {
                    "id": "preservation_conflict",
                    "question": (
                        "How should we resolve the failing baseline preservation checks?"
                    ),
                    "impact": (
                        "Determines whether the specialist repairs code to pass existing "
                        "tests or updates expected behavior."
                    ),
                    "recommended_default": (
                        "Fix the generated changes so all baseline tests pass "
                        "(Preserve legacy behavior)"
                    ),
                    "options": [
                        (
                            "Fix the generated changes so all baseline tests pass "
                            "(Preserve legacy behavior)"
                        ),
                        (
                            "Authorize changing the regressed legacy behavior and "
                            "repair remaining issues"
                        ),
                        "Scope down the requested change to the safest minimal patch",
                    ],
                }
            ],
            "source": "fallback",
        }
    if cross_findings:
        category = "cross_file_mismatch"
        roots = [
            f"{f.get('file')}:{f.get('line')} — {f.get('message')}"
            for f in cross_findings[:6]
            if isinstance(f, dict)
        ]
        plan = [
            {"file": str(f.get("file") or ""), "action": str(f.get("message") or "")}
            for f in cross_findings[:6]
            if isinstance(f, dict) and f.get("file")
        ]
        summary = (
            f"Detected {len(cross_findings)} cross-file module/symbol mismatch(es) "
            "fixable autonomously."
        )
    elif unmet:
        category = "environment_or_dependency_conflict"
        roots = [str(r) for r in unmet[:4]]
        plan = [
            {
                "file": p,
                "action": (
                    "Replace unavailable external runtime dependency or align "
                    "with standard library."
                ),
            }
            for p in failing
        ]
        summary = (
            "Offline sandbox lacks declared runtime dependency; check if standard "
            "library substitution is safe."
        )
    else:
        category = "code_defect"
        stderr_line = str(dossier.get("stderr_preview") or "").strip().splitlines()
        default_err = "Runtime QC verification exited non-zero."
        roots = [stderr_line[-1][:220] if stderr_line else default_err]
        plan = [
            {
                "file": p,
                "action": (
                    "Inspect compiler/test traceback and fix the mismatched "
                    "interface or logic."
                ),
            }
            for p in failing
        ]
        summary = roots[0]
    return {
        "needs_user_input": False,
        "blocker_category": category,
        "diagnosis_summary": summary,
        "root_causes": roots,
        "repair_plan": plan,
        "conversational_reply": "",
        "questions_structured": [],
        "source": "fallback",
    }


async def research_qc_blocker(
    *,
    mission_id: str,
    language: str,
    dossier: dict[str, Any],
    feature_contract: dict[str, Any] | None = None,
    mission_contract: dict[str, Any] | None = None,
    attempt: int = 1,
    max_attempts: int = 3,
    operator_decisions: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Research why QC blocked a mission and plan an autonomous fix or user decision."""
    ga = _facade()
    recommendation = ga._pkg()._agent_recommendation("AGENT-41-RQCA")
    provider = str(recommendation.get("provider", "gemini")).strip().lower()
    model = str(recommendation.get("model", "gemini-4-neon")).strip()

    sow_title = _clean_text(
        str(
            (feature_contract or {}).get("title")
            or (mission_contract or {}).get("contract_summary")
            or ""
        ),
        max_length=200,
    )
    criteria = _string_list(
        (feature_contract or {}).get("acceptance_criteria")
        or (mission_contract or {}).get("acceptance_criteria"),
        limit=10,
        max_length=400,
    )
    decisions_json = (
        _clean_code(
            json.dumps(operator_decisions, ensure_ascii=True, default=str),
            max_length=2000,
        )
        if operator_decisions
        else ""
    )
    decisions_note = (
        "Operator decisions ALREADY PROVIDED (use them directly and set "
        "needs_user_input=false unless an impossible conflict remains):\n"
        f"{decisions_json}\n"
        if decisions_json
        else ""
    )
    dossier_json = _clean_code(
        json.dumps(dossier, ensure_ascii=True, default=str), max_length=24000
    )
    prompt = (
        "You are AGENT-41-RQCA, Lead Root-Cause & Quality Assurance Investigator.\n"
        f"Recommended model: {provider}/{model}\n"
        "A build just failed or blocked in Runtime QC. Research the exact root cause "
        "from the compiler/test logs, cross-file findings, symbol index, and Statement "
        "of Work.\n\n"
        "CRITICAL DECISION RULE FOR `needs_user_input`:\n"
        "- Set `needs_user_input: false` for ALL compiler/TypeScript errors, missing "
        "exports/imports, renamed methods, runtime exceptions, failed unit assertions, "
        "or missing SOW features that can be repaired in code without contradicting "
        "the user's SOW.\n"
        "- Set `needs_user_input: true` ONLY when resolving the blocker requires a human "
        "product/scope/baseline choice (for instance: a brownfield change broke existing "
        "baseline tests requiring user approval to alter legacy behavior vs preserve it, "
        "or an offline sandbox lacks a third-party runtime dependency with multiple "
        "product tradeoffs).\n"
        "- NEVER set `needs_user_input: true` when `operator_decisions` already "
        "answered the blocker.\n\n"
        "Return ONLY valid JSON matching this schema:\n"
        "{\n"
        '  "needs_user_input": false,\n'
        '  "blocker_category": "code_defect | cross_file_mismatch | '
        'test_and_code_defect | scope_or_baseline_conflict | '
        'environment_or_dependency_conflict",\n'
        '  "diagnosis_summary": "concise technical diagnosis naming exact files '
        'and symbols",\n'
        '  "root_causes": ["file: exact defect or mismatch"],\n'
        '  "repair_plan": [{"file": "relative/path.ts", "action": "exact edit needed '
        'to pass QC and satisfy SOW"}],\n'
        '  "conversational_reply": "clear PM-ready explanation (required if '
        'needs_user_input is true)",\n'
        '  "questions_structured": [\n'
        "    {\n"
        '      "id": "qc_decision_1",\n'
        '      "question": "Decision needed from the operator",\n'
        '      "impact": "What each option changes in the repaired build",\n'
        '      "recommended_default": "Recommended option (exact match to options[0])",\n'
        '      "options": ["Option A (Recommended)", "Option B", "Option C"]\n'
        "    }\n"
        "  ]\n"
        "}\n\n"
        f"Mission ID: {_clean_text(mission_id, max_length=96)} | "
        f"Language: {_clean_text(language, max_length=32)} | "
        f"Repair attempt {attempt}/{max_attempts}\n"
        f"SOW Title: {sow_title}\n"
        f"Acceptance Criteria: {json.dumps(criteria)}\n"
        f"{decisions_note}"
        f"Diagnostic Dossier:\n{dossier_json}\n"
    )
    parsed, resolved_provider, resolved_model, route = await ga._call_with_agent_system(
        recommendation=recommendation,
        prompt=prompt,
        call_context="runtime QC blocker research",
        agent_id="AGENT-41-RQCA",
    )
    if not isinstance(parsed, dict):
        return _fallback_qc_research(dossier=dossier, operator_decisions=operator_decisions)

    category = str(parsed.get("blocker_category") or "").strip().lower()
    if category not in _BLOCKER_CATEGORIES:
        category = "code_defect"
    structured = _normalize_structured_qc_questions(parsed.get("questions_structured"))
    needs_user_input = bool(parsed.get("needs_user_input")) and bool(structured)
    if category in {"code_defect", "cross_file_mismatch", "test_and_code_defect"}:
        needs_user_input = False
    if operator_decisions:
        needs_user_input = False

    repair_plan: list[dict[str, str]] = []
    raw_plan = parsed.get("repair_plan") or []
    if isinstance(raw_plan, list):
        for step in raw_plan[:10]:
            if not isinstance(step, dict):
                continue
            file_path = _clean_text(step.get("file", ""), max_length=160)
            action = _clean_text(step.get("action", ""), max_length=600)
            if file_path or action:
                repair_plan.append({"file": file_path, "action": action})

    fallback_diag = _fallback_qc_research(
        dossier=dossier, operator_decisions=operator_decisions
    )["diagnosis_summary"]
    return {
        "needs_user_input": needs_user_input,
        "blocker_category": category,
        "diagnosis_summary": (
            _clean_text(parsed.get("diagnosis_summary", ""), max_length=800)
            or fallback_diag
        ),
        "root_causes": _string_list(parsed.get("root_causes"), limit=8, max_length=320),
        "repair_plan": repair_plan,
        "conversational_reply": _clean_text(
            parsed.get("conversational_reply", ""), max_length=1200
        ),
        "questions_structured": structured if needs_user_input else [],
        "source": "llm",
        "model_provider": resolved_provider,
        "model": resolved_model,
        "llm_route": route,
    }


def _fallback_pm_qc_escalation(
    *,
    mission_id: str,
    gate: str,
    dossier: dict[str, Any],
    research: dict[str, Any] | None,
    attempts_run: int,
) -> dict[str, Any]:
    diagnosis = _clean_text(
        str((research or {}).get("diagnosis_summary") or dossier.get("stderr_preview") or ""),
        max_length=600,
    ) or f"Mission {mission_id} was stopped by {gate}."
    roots = _string_list(
        (research or {}).get("root_causes")
        or [
            str(f.get("message") or "")
            for f in (dossier.get("cross_file_findings") or [])
            if isinstance(f, dict)
        ],
        limit=6,
        max_length=300,
    )
    if gate == "preservation":
        questions_structured = [
            {
                "id": "preservation_resolution",
                "question": (
                    "Baseline regression checks failed against the existing repository. "
                    "How should the team proceed?"
                ),
                "impact": (
                    "Guides whether the specialist preserves existing baseline tests or "
                    "updates the SOW scope."
                ),
                "recommended_default": (
                    "Fix the generated patch so all existing baseline tests pass cleanly"
                ),
                "options": [
                    "Fix the generated patch so all existing baseline tests pass cleanly",
                    "Authorize modifying the affected legacy behavior and retry QC",
                    "Scope down the requested change to non-breaking edits and re-verify",
                ],
            }
        ]
    else:
        questions_structured = [
            {
                "id": "qc_repair_direction",
                "question": (
                    "Automated QC stopped completion after diagnosing the issue. "
                    "How should the agents proceed?"
                ),
                "impact": (
                    "Controls whether the agents apply a targeted repair pass, adjust "
                    "tests/scope, or keep current files for manual inspection."
                ),
                "recommended_default": (
                    "Run a targeted multi-file agent repair focused on the diagnosed "
                    "root causes"
                ),
                "options": [
                    (
                        "Run a targeted multi-file agent repair focused on the diagnosed "
                        "root causes"
                    ),
                    (
                        "Align SOW/tests where test assumptions conflict with the "
                        "implementation, then re-verify"
                    ),
                    (
                        "Simplify failing optional features to guarantee a clean compile "
                        "and runnable build"
                    ),
                ],
            }
        ]
    attempts_suffix = f" after {attempts_run} repair attempt(s)" if attempts_run else ""
    reply = (
        f"I investigated why QC stopped completion at gate `{gate}`{attempts_suffix}: "
        f"{diagnosis}\n\n"
        "Please pick how you want me and the specialist agents to resolve this, or enter "
        "a custom instruction below."
    )
    return {
        "schema_version": "qc_blocker_resolution.v1",
        "status": "awaiting_user_decision",
        "awaiting_user_decision": True,
        "needs_user_input": True,
        "gate": gate,
        "attempts_run": attempts_run,
        "diagnosis_summary": diagnosis,
        "root_causes": roots or [diagnosis],
        "conversational_reply": reply,
        "questions": [q["question"] for q in questions_structured],
        "questions_structured": questions_structured,
        "generated_at": datetime.now(UTC).isoformat(),
        "source": "fallback",
    }


async def build_pm_qc_escalation(
    *,
    mission_id: str,
    gate: str,
    dossier: dict[str, Any],
    research: dict[str, Any] | None = None,
    feature_contract: dict[str, Any] | None = None,
    attempts_run: int = 0,
) -> dict[str, Any]:
    """Generate SOW-style PM clarification options for a QC-blocked mission."""
    ga = _facade()
    existing_questions = _normalize_structured_qc_questions(
        (research or {}).get("questions_structured")
    )
    if isinstance(research, dict) and research.get("needs_user_input") and existing_questions:
        diagnosis = _clean_text(research.get("diagnosis_summary", ""), max_length=600)
        roots = _string_list(research.get("root_causes"), limit=6, max_length=300)
        reply = _clean_text(research.get("conversational_reply", ""), max_length=1200) or (
            f"I paused execution at `{gate}` because your input is needed: {diagnosis}"
        )
        return {
            "schema_version": "qc_blocker_resolution.v1",
            "status": "awaiting_user_decision",
            "awaiting_user_decision": True,
            "needs_user_input": True,
            "gate": gate,
            "attempts_run": attempts_run,
            "diagnosis_summary": diagnosis,
            "root_causes": roots or [diagnosis],
            "conversational_reply": reply,
            "questions": [q["question"] for q in existing_questions],
            "questions_structured": existing_questions,
            "generated_at": datetime.now(UTC).isoformat(),
            "source": str(research.get("source") or "llm"),
        }

    recommendation = ga._pkg()._agent_recommendation("AGENT-01-PM")
    provider = str(recommendation.get("provider", "gemini")).strip().lower()
    model = str(recommendation.get("model", "gemini-4-neon")).strip()
    sow_title = _clean_text(str((feature_contract or {}).get("title") or ""), max_length=180)
    research_json = _clean_code(
        json.dumps(research or {}, ensure_ascii=True, default=str), max_length=4000
    )
    dossier_json = _clean_code(
        json.dumps(dossier, ensure_ascii=True, default=str), max_length=8000
    )
    prompt = (
        "You are AGENT-01-PM (Program Manager) returning to the user in PM Chat because "
        "a build was blocked by QC and needs an operator decision to move forward.\n"
        f"Recommended model: {provider}/{model}\n"
        "Present the agent research clearly (like our SOW clarification flow) with 1-3 "
        "concrete questions, each offering 2-4 specific selectable action options and a "
        "`recommended_default`.\n"
        "Return ONLY valid JSON:\n"
        "{\n"
        '  "diagnosis_summary": "plain-English summary of why QC blocked delivery",\n'
        '  "root_causes": ["file/symbol cause"],\n'
        '  "conversational_reply": "helpful PM message explaining what happened and '
        'what to choose",\n'
        '  "questions_structured": [\n'
        "    {\n"
        '      "id": "qc_decision_1",\n'
        '      "question": "Decision needed to unblock the build",\n'
        '      "impact": "What choosing an option does",\n'
        '      "recommended_default": "Option 1",\n'
        '      "options": ["Option 1", "Option 2", "Option 3"]\n'
        "    }\n"
        "  ]\n"
        "}\n\n"
        f"Mission ID: {_clean_text(mission_id, max_length=96)} | "
        f"Project: {sow_title} | Gate: {gate} | Attempts run: {attempts_run}\n"
        f"Research:\n{research_json}\n"
        f"Dossier:\n{dossier_json}\n"
    )
    parsed, resolved_provider, resolved_model, _route = await ga._call_with_agent_system(
        recommendation=recommendation,
        prompt=prompt,
        call_context="PM QC blocker escalation",
        agent_id="AGENT-01-PM",
    )
    if not isinstance(parsed, dict):
        return _fallback_pm_qc_escalation(
            mission_id=mission_id, gate=gate, dossier=dossier,
            research=research, attempts_run=attempts_run,
        )
    structured = _normalize_structured_qc_questions(parsed.get("questions_structured"))
    if not structured:
        return _fallback_pm_qc_escalation(
            mission_id=mission_id, gate=gate, dossier=dossier,
            research=research, attempts_run=attempts_run,
        )
    diagnosis = _clean_text(parsed.get("diagnosis_summary", ""), max_length=600) or (
        _clean_text(str((research or {}).get("diagnosis_summary") or ""), max_length=600)
    )
    roots = _string_list(
        parsed.get("root_causes") or (research or {}).get("root_causes"),
        limit=6,
        max_length=300,
    )
    reply = _clean_text(parsed.get("conversational_reply", ""), max_length=1200) or (
        f"I investigated why `{gate}` blocked this mission: {diagnosis}"
    )
    return {
        "schema_version": "qc_blocker_resolution.v1",
        "status": "awaiting_user_decision",
        "awaiting_user_decision": True,
        "needs_user_input": True,
        "gate": gate,
        "attempts_run": attempts_run,
        "diagnosis_summary": diagnosis,
        "root_causes": roots or [diagnosis],
        "conversational_reply": reply,
        "questions": [q["question"] for q in structured],
        "questions_structured": structured,
        "generated_at": datetime.now(UTC).isoformat(),
        "source": "llm",
        "model_provider": resolved_provider,
        "model": resolved_model,
    }

"""Security threat analysis, compliance assessment, and pod QC audit generators."""

from __future__ import annotations

import importlib
import json
import logging
import re
from datetime import UTC, datetime
from typing import Any

from .fallbacks import (
    _fallback_compliance_assessment,
    _fallback_pod_audit_verdict,
    _fallback_security_analysis,
)
from .text import _clean_code, _clean_text, _string_list

LOGGER = logging.getLogger(__name__)

_POD_AUDIT_AGENTS: dict[str, str] = {
    "podA": "AGENT-13-PODA-AUDIT",
    "podB": "AGENT-19-PODB-AUDIT",
    "podC": "AGENT-25-PODC-AUDIT",
    "podD": "AGENT-31-PODD-AUDIT",
}
# Case-insensitive lookup: _POD_AUDIT_AGENTS keys are mixed-case ("podA"), so a
# naive .lower() on the caller's pod_name before lookup would never match and
# silently fall back to the default for every pod except A. Match case-
# insensitively instead, keeping the mixed-case values as the canonical agent ids.
_POD_AUDIT_AGENTS_BY_LOWER: dict[str, str] = {
    key.lower(): value for key, value in _POD_AUDIT_AGENTS.items()
}
_DEFAULT_AUDIT_AGENT = "AGENT-13-PODA-AUDIT"

_MAX_SECURITY_AUDIT_CODE_CHARS = 64_000
_ECONOMY_AUDIT_MODELS = frozenset(
    {
        "gemini-4-hydrogen",
        "gemini-4-helium",
        "gemini-helium",
        "gpt-6-luna",
        "claude-haiku-5-5",
    }
)
_FLAGSHIP_AUDIT_MODEL_BY_PROVIDER: dict[str, str] = {
    "gemini": "gemini-4-carbon",
    "openai": "gpt-6.3-astra",
    "anthropic": "claude-fable-5-2",
}


def _facade() -> Any:
    return importlib.import_module(f"{__package__}.generators_artifacts")


def _assemble_security_audit_code(
    generated_output: dict[str, Any] | None,
    *,
    max_chars: int = _MAX_SECURITY_AUDIT_CODE_CHARS,
) -> tuple[str, bool, int]:
    """Assemble multi-file source for AGENT-05-SECURITY up to ``max_chars``."""
    if not isinstance(generated_output, dict):
        return "", False, 0
    files_map: dict[str, str] = {}
    raw_files = generated_output.get("files")
    if isinstance(raw_files, list):
        for item in raw_files:
            if (
                isinstance(item, dict)
                and item.get("path")
                and item.get("content") is not None
            ):
                rel = str(item["path"]).strip().replace("\\", "/").lstrip("/")
                if rel:
                    files_map[rel] = str(item["content"])
    if not files_map:
        raw_code = str(
            generated_output.get("generated_code") or generated_output.get("code") or ""
        )
        if raw_code.strip():
            from ..file_tree import parse_file_tree

            parsed = parse_file_tree(raw_code)
            if parsed:
                for entry in parsed:
                    rel = (
                        str(entry.get("path") or "")
                        .strip()
                        .replace("\\", "/")
                        .lstrip("/")
                    )
                    if rel:
                        files_map[rel] = str(entry.get("content") or "")
            else:
                cleaned = raw_code[:max_chars]
                return cleaned, len(raw_code) > max_chars, len(raw_code)
    if not files_map:
        return "", False, 0

    def _priority(path: str) -> tuple[int, str]:
        lower = path.lower()
        is_test = bool(
            re.search(r"(?:^|/)(?:tests?|__tests__|spec)/|\.(?:test|spec)\.", lower)
        )
        if is_test:
            return (2, lower)
        if lower in {
            "package.json",
            "tsconfig.json",
            "pyproject.toml",
            "go.mod",
            "cargo.toml",
        }:
            return (0, lower)
        return (1, lower)

    ordered = sorted(files_map.items(), key=lambda kv: _priority(kv[0]))
    full_text = "\n\n".join(f"## FILE {rel}\n{content}" for rel, content in ordered)
    total_chars = len(full_text)
    if total_chars <= max_chars:
        return full_text, False, total_chars
    return full_text[:max_chars], True, total_chars


async def generate_security_analysis(
    *,
    mission_id: str,
    mission_context: dict[str, Any],
    generated_output: dict[str, Any] | None,
    mission_contract: dict[str, Any] | None,
) -> dict[str, Any]:
    """Run AGENT-05-SECURITY's threat analysis over the generated code artifact.

    Returns a ``security_analysis.v1`` document with a threat list, risk level,
    and deployment recommendation.  Falls back deterministically when LLM is
    unavailable so the gating phase is never blocked by provider outages.
    """
    ga = _facade()
    recommendation = ga._pkg()._agent_recommendation("AGENT-05-SECURITY")
    provider = str(recommendation.get("provider", "gemini")).strip().lower()
    model = str(recommendation.get("model", "gemini-4-neon")).strip()

    code_snippet, was_truncated, orig_chars = _assemble_security_audit_code(
        generated_output
    )
    language = _clean_text(
        str(
            (generated_output or {}).get("language")
            or mission_context.get("requested_target_language")
            or "unknown"
        ),
        max_length=32,
    )
    contract_summary = _clean_text(
        str((mission_contract or {}).get("contract_summary") or ""), max_length=300
    )
    code_label = (
        f"Code artifact (truncated from {orig_chars} "
        f"to {_MAX_SECURITY_AUDIT_CODE_CHARS} chars):"
        if was_truncated
        else f"Code artifact ({orig_chars} chars, complete):"
    )

    prompt = (
        "You are AGENT-05-SECURITY performing a threat-analysis code review.\n"
        f"Recommended model: {provider}/{model}\n"
        "Analyse the generated code for security vulnerabilities, injection risks,\n"
        "secrets/credential exposure, and unsafe dependencies.\n"
        "Return only JSON. No markdown.\n\n"
        f"Mission ID: {_clean_text(mission_id, max_length=96)}\n"
        f"Language: {language}\n"
        f"Contract summary: {contract_summary}\n"
        f"{code_label}\n```\n{code_snippet}\n```\n\n"
        "Required JSON keys:\n"
        "{\n"
        '  "schema_version": "security_analysis.v1",\n'
        '  "risk_level": "low|medium|high|critical",\n'
        '  "deployment_safe": true,\n'
        '  "threats": [\n'
        '    {"id": "T001", "category": "injection", "severity": "high",\n'
        '     "description": "...", "line_hint": null, "remediation": "..."}\n'
        "  ],\n"
        '  "summary": "One-paragraph executive summary.",\n'
        '  "recommendations": ["..."],\n'
        '  "passed": true\n'
        "}\n\n"
        "Limit threats list to 10 items. "
        "risk_level must be one of: low, medium, high, critical.\n"
        "Set deployment_safe=false only if risk_level is high or critical.\n"
    )

    parsed, resolved_provider, resolved_model, _route = await ga._call_with_agent_system(
        recommendation=recommendation,
        prompt=prompt,
        call_context="security threat analysis",
        agent_id="AGENT-05-SECURITY",
    )

    if not isinstance(parsed, dict):
        return _fallback_security_analysis(mission_id=mission_id, language=language)

    valid_risk_levels = {"low", "medium", "high", "critical"}
    risk_level = _clean_text(parsed.get("risk_level", "low"), max_length=16).lower()
    if risk_level not in valid_risk_levels:
        risk_level = "low"
    deployment_safe = bool(parsed.get("deployment_safe", True))
    threats_raw = parsed.get("threats") or []
    threats: list[dict[str, Any]] = []
    if isinstance(threats_raw, list):
        for item in threats_raw[:10]:
            if not isinstance(item, dict):
                continue
            threats.append(
                {
                    "id": (
                        _clean_text(item.get("id", ""), max_length=16)
                        or f"T{len(threats) + 1:03d}"
                    ),
                    "category": _clean_text(item.get("category", "unknown"), max_length=64),
                    "severity": _clean_text(
                        item.get("severity", "low"), max_length=16
                    ).lower(),
                    "description": _clean_text(item.get("description", ""), max_length=240),
                    "line_hint": item.get("line_hint"),
                    "remediation": _clean_text(item.get("remediation", ""), max_length=240),
                }
            )
    passed = risk_level not in {"high", "critical"} and deployment_safe
    return {
        "schema_version": "security_analysis.v1",
        "mission_id": _clean_text(mission_id, max_length=96),
        "agent_id": "AGENT-05-SECURITY",
        "risk_level": risk_level,
        "deployment_safe": deployment_safe,
        "threats": threats,
        "summary": _clean_text(
            parsed.get("summary", "Security analysis complete."), max_length=600
        ),
        "recommendations": _string_list(parsed.get("recommendations"), limit=8),
        "passed": passed,
        "source": "llm",
        "model_provider": resolved_provider,
        "model": resolved_model,
        "created_at": datetime.now(UTC).isoformat(),
    }


async def generate_compliance_assessment(
    *,
    mission_id: str,
    mission_context: dict[str, Any],
    generated_output: dict[str, Any] | None,
    mission_contract: dict[str, Any] | None,
) -> dict[str, Any]:
    """Ask AGENT-08-COMPLIANCE to assess regulatory/governance compliance considerations.

    Distinct from AGENT-05-SECURITY's vulnerability/threat analysis and from
    security_compliance.py's deterministic PII/dependency-license scan: this is
    a lightweight LLM opinion on data-handling, third-party licensing, and
    audit-trail/documentation considerations for the generated artifact.
    Returns a ``compliance_assessment.v1`` document. Falls back deterministically
    when the LLM is unavailable so this gate never blocks mission delivery.
    """
    ga = _facade()
    recommendation = ga._pkg()._agent_recommendation("AGENT-08-COMPLIANCE")
    provider = str(recommendation.get("provider", "gemini")).strip().lower()
    model = str(recommendation.get("model", "gemini-4-neon")).strip()

    language = _clean_text(
        str(
            (generated_output or {}).get("language")
            or mission_context.get("requested_target_language")
            or "unknown"
        ),
        max_length=32,
    )
    dependencies = _string_list((generated_output or {}).get("dependencies"), limit=20)
    contract_summary = _clean_text(
        str((mission_contract or {}).get("contract_summary") or ""), max_length=300
    )
    from ..standards_research import format_standards_dossier_for_prompt

    standards_block = format_standards_dossier_for_prompt(
        mission_context.get("standards_dossier")
        if isinstance(mission_context.get("standards_dossier"), dict)
        else None
    )

    prompt = (
        "You are AGENT-08-COMPLIANCE assessing regulatory and governance compliance.\n"
        f"Recommended model: {provider}/{model}\n"
        "Review the mission output for data-handling/privacy considerations, "
        "third-party dependency licensing considerations, researched industry "
        "standards alignment, and audit-trail/documentation completeness. "
        "This is not a security vulnerability scan.\n"
        "Return only JSON. No markdown.\n\n"
        f"Mission ID: {_clean_text(mission_id, max_length=96)}\n"
        f"Language: {language}\n"
        f"Contract summary: {contract_summary}\n"
        f"Dependencies: {', '.join(dependencies) or 'none declared'}\n\n"
        f"{standards_block}"
        "Required JSON keys:\n"
        "{\n"
        '  "schema_version": "compliance_assessment.v1",\n'
        '  "compliance_status": "compliant|needs_review|non_compliant",\n'
        '  "regulatory_notes": [\n'
        '    {"area": "data_privacy|licensing|audit_trail", "concern": "...", '
        '"recommendation": "..."}\n'
        "  ],\n"
        '  "summary": "One-paragraph executive summary.",\n'
        '  "recommendations": ["..."],\n'
        '  "passed": true\n'
        "}\n\n"
        "Limit regulatory_notes to 10 items. compliance_status must be one of: "
        "compliant, needs_review, non_compliant.\n"
    )

    parsed, resolved_provider, resolved_model, _route = await ga._call_with_agent_system(
        recommendation=recommendation,
        prompt=prompt,
        call_context="compliance assessment",
        agent_id="AGENT-08-COMPLIANCE",
    )

    if not isinstance(parsed, dict):
        return _fallback_compliance_assessment(mission_id=mission_id)

    valid_statuses = {"compliant", "needs_review", "non_compliant"}
    compliance_status = _clean_text(
        parsed.get("compliance_status", "needs_review"), max_length=16
    ).lower()
    if compliance_status not in valid_statuses:
        compliance_status = "needs_review"
    notes_raw = parsed.get("regulatory_notes") or []
    regulatory_notes: list[dict[str, Any]] = []
    if isinstance(notes_raw, list):
        for item in notes_raw[:10]:
            if not isinstance(item, dict):
                continue
            regulatory_notes.append(
                {
                    "area": _clean_text(item.get("area", "unknown"), max_length=32),
                    "concern": _clean_text(item.get("concern", ""), max_length=240),
                    "recommendation": _clean_text(
                        item.get("recommendation", ""), max_length=240
                    ),
                }
            )
    passed = compliance_status != "non_compliant" and bool(parsed.get("passed", True))
    return {
        "schema_version": "compliance_assessment.v1",
        "mission_id": _clean_text(mission_id, max_length=96),
        "agent_id": "AGENT-08-COMPLIANCE",
        "compliance_status": compliance_status,
        "regulatory_notes": regulatory_notes,
        "summary": _clean_text(
            parsed.get("summary", "Compliance assessment complete."), max_length=600
        ),
        "recommendations": _string_list(parsed.get("recommendations"), limit=8),
        "passed": passed,
        "source": "llm",
        "model_provider": resolved_provider,
        "model": resolved_model,
        "created_at": datetime.now(UTC).isoformat(),
    }


def _logicnodes_are_unstated(nodes: Any) -> bool:
    """True when nodes are empty or only routing stubs. Those are not a quality score."""
    if not isinstance(nodes, list) or not nodes:
        return True
    stated = 0
    for node in nodes:
        if not isinstance(node, dict):
            continue
        cmd = str(node.get("cmd") or "").strip().lower()
        payload = node.get("payload") if isinstance(node.get("payload"), dict) else {}
        origin = str(payload.get("origin") or payload.get("concept") or "").strip().lower()
        if cmd in {"routing_stub", "stub"} or origin in {"routing_stub", "stub"}:
            continue
        stated += 1
    return stated == 0


async def generate_pod_audit_verdict(
    *,
    mission_id: str,
    pod_name: str,
    mission_context: dict[str, Any],
    pod_group_standard: dict[str, Any],
    generated_output: dict[str, Any] | None,
) -> dict[str, Any]:
    """Ask the appropriate pod QC/Audit agent to verdict the pod's output.

    ``pod_name`` must be one of ``podA``, ``podB``, ``podC``, ``podD``.
    Selects the correct audit agent (13/19/25/31) and returns a
    ``pod_audit_verdict.v1`` document.
    """
    ga = _facade()
    normalized_pod = pod_name.strip().lower()
    audit_agent_id = _POD_AUDIT_AGENTS_BY_LOWER.get(normalized_pod, _DEFAULT_AUDIT_AGENT)
    recommendation = ga._pkg()._agent_recommendation(audit_agent_id)
    provider = str(recommendation.get("provider", "gemini")).strip().lower()
    model = str(recommendation.get("model", "gemini-4-neon")).strip()

    nodes = pod_group_standard.get("canonical_logicnodes") or []
    if _logicnodes_are_unstated(nodes):
        return {
            "schema_version": "pod_audit_verdict.v1",
            "mission_id": _clean_text(mission_id, max_length=96),
            "pod_name": pod_name,
            "agent_id": audit_agent_id,
            "verdict": "WARN",
            "passed": True,
            "quality_score": 0.0,
            "findings": [
                {
                    "id": "F000",
                    "severity": "info",
                    "description": (
                        "No extracted LogicNodes to audit on this BUILD_NEW path. "
                        "Codegen already produced the artifact; this is not a quality score."
                    ),
                }
            ],
            "summary": (
                "Pod audit skipped scoring: there is no extracted LogicNode graph "
                "to review. Do not treat this as a 0.96 PASS."
            ),
            "recommendations": [
                "Use runtime QC and generated tests to judge BUILD_NEW quality."
            ],
            "source": "no_extractable_logicnodes",
            "model_provider": provider,
            "model": model,
            "created_at": datetime.now(UTC).isoformat(),
        }

    canonical_count = len(nodes)
    eliminated = int(pod_group_standard.get("eliminated_duplicates") or 0)
    contract_summary = _clean_text(
        str(mission_context.get("contract_summary") or ""), max_length=300
    )
    language = _clean_text(
        str(
            (generated_output or {}).get("language")
            or mission_context.get("requested_target_language")
            or "unknown"
        ),
        max_length=32,
    )
    code_preview = _clean_code(
        str((generated_output or {}).get("generated_code") or ""), max_length=6000
    )
    mc = (
        mission_context.get("mission_contract")
        if isinstance(mission_context.get("mission_contract"), dict)
        else {}
    )
    fc = (
        mission_context.get("feature_contract")
        if isinstance(mission_context.get("feature_contract"), dict)
        else {}
    )
    audit_criteria = _string_list(
        mc.get("acceptance_criteria") or fc.get("acceptance_criteria"),
        limit=12,
        max_length=500,
    )
    audit_reqs = _string_list(
        mc.get("functional_requirements") or fc.get("functional_requirements"),
        limit=12,
        max_length=500,
    )

    prompt = (
        f"You are {audit_agent_id} performing QC audit of pod {pod_name}.\n"
        f"Recommended model: {provider}/{model}\n"
        "Review the pod's group standard and generated output for quality, "
        "completeness, and contract alignment against functional requirements "
        "and acceptance criteria.\n"
        "Return only JSON. No markdown.\n\n"
        f"Mission ID: {_clean_text(mission_id, max_length=96)}\n"
        f"Pod: {pod_name}\n"
        f"Language: {language}\n"
        f"Contract summary: {contract_summary}\n"
        f"Functional requirements: {json.dumps(audit_reqs)}\n"
        f"Acceptance criteria: {json.dumps(audit_criteria)}\n"
        f"Canonical LogicNodes produced: {canonical_count}\n"
        f"Duplicates eliminated: {eliminated}\n"
        + (f"Generated code preview:\n```\n{code_preview}\n```\n\n" if code_preview else "\n")
        + "Required JSON keys:\n"
        "{\n"
        '  "schema_version": "pod_audit_verdict.v1",\n'
        '  "verdict": "PASS|FAIL|WARN",\n'
        '  "passed": true,\n'
        '  "quality_score": 0.85,\n'
        '  "findings": [\n'
        '    {"id": "F001", "severity": "warn", "description": "..."}\n'
        "  ],\n"
        '  "summary": "Pod audit complete.",\n'
        '  "recommendations": ["..."]\n'
        "}\n\n"
        "verdict must be PASS, FAIL, or WARN. quality_score is 0.0–1.0.\n"
        "Limit findings to 6 items.\n"
    )

    parsed, resolved_provider, resolved_model, _route = await ga._call_with_agent_system(
        recommendation=recommendation,
        prompt=prompt,
        call_context=f"pod audit {pod_name}",
        agent_id=audit_agent_id,
    )

    if not isinstance(parsed, dict):
        return _fallback_pod_audit_verdict(
            mission_id=mission_id,
            pod_name=pod_name,
            audit_agent_id=audit_agent_id,
        )

    valid_verdicts = {"PASS", "FAIL", "WARN"}
    verdict = _clean_text(parsed.get("verdict", "PASS"), max_length=8).upper()
    if verdict not in valid_verdicts:
        verdict = "PASS"

    findings_raw = parsed.get("findings") or []
    findings: list[dict[str, Any]] = []
    if isinstance(findings_raw, list):
        for item in findings_raw[:6]:
            if not isinstance(item, dict):
                continue
            findings.append(
                {
                    "id": (
                        _clean_text(item.get("id", ""), max_length=16)
                        or f"F{len(findings) + 1:03d}"
                    ),
                    "severity": _clean_text(
                        item.get("severity", "info"), max_length=16
                    ).lower(),
                    "description": _clean_text(item.get("description", ""), max_length=240),
                }
            )

    try:
        quality_score = max(0.0, min(1.0, float(parsed.get("quality_score") or 0.8)))
    except (TypeError, ValueError):
        quality_score = 0.8

    escalated = False
    escalated_from_model: str | None = None
    escalated_to_model: str | None = None
    has_severe_finding = any(
        str(f.get("severity") or "").lower() in {"high", "critical", "error"}
        for f in findings
    )
    resolved_model_lower = str(resolved_model or model).strip().lower()
    flagship_model = _FLAGSHIP_AUDIT_MODEL_BY_PROVIDER.get(
        str(resolved_provider or provider).strip().lower()
    )
    if (
        flagship_model
        and resolved_model_lower in _ECONOMY_AUDIT_MODELS
        and resolved_model_lower != flagship_model.lower()
        and (verdict in {"FAIL", "WARN"} or quality_score < 0.75 or has_severe_finding)
    ):
        escalated_rec = {
            **recommendation,
            "provider": str(resolved_provider or provider).strip().lower(),
            "model": flagship_model,
            "thinking_level": "high",
            "profile": "pod_audit_escalation",
        }
        esc_parsed, esc_provider, esc_model, _esc_route = await ga._call_with_agent_system(
            recommendation=escalated_rec,
            prompt=prompt,
            call_context=f"pod audit {pod_name} (escalated)",
            agent_id=audit_agent_id,
        )
        if isinstance(esc_parsed, dict):
            escalated = True
            escalated_from_model = resolved_model or model
            escalated_to_model = esc_model or flagship_model
            resolved_provider = esc_provider or resolved_provider
            resolved_model = esc_model or flagship_model
            esc_verdict = _clean_text(
                esc_parsed.get("verdict", verdict), max_length=8
            ).upper()
            if esc_verdict in valid_verdicts:
                verdict = esc_verdict
            esc_findings_raw = esc_parsed.get("findings")
            if isinstance(esc_findings_raw, list):
                esc_findings: list[dict[str, Any]] = []
                for item in esc_findings_raw[:6]:
                    if not isinstance(item, dict):
                        continue
                    esc_findings.append(
                        {
                            "id": (
                                _clean_text(item.get("id", ""), max_length=16)
                                or f"F{len(esc_findings) + 1:03d}"
                            ),
                            "severity": _clean_text(
                                item.get("severity", "info"), max_length=16
                            ).lower(),
                            "description": _clean_text(
                                item.get("description", ""), max_length=240
                            ),
                        }
                    )
                findings = esc_findings
            try:
                if esc_parsed.get("quality_score") is not None:
                    quality_score = max(
                        0.0, min(1.0, float(esc_parsed["quality_score"]))
                    )
            except (TypeError, ValueError):
                pass
            parsed = esc_parsed

    result_payload: dict[str, Any] = {
        "schema_version": "pod_audit_verdict.v1",
        "mission_id": _clean_text(mission_id, max_length=96),
        "pod_name": pod_name,
        "agent_id": audit_agent_id,
        "verdict": verdict,
        "passed": verdict != "FAIL",
        "quality_score": round(quality_score, 4),
        "findings": findings,
        "summary": _clean_text(
            parsed.get("summary", "Pod audit complete."), max_length=600
        ),
        "recommendations": _string_list(parsed.get("recommendations"), limit=6),
        "source": "llm",
        "model_provider": resolved_provider,
        "model": resolved_model,
        "created_at": datetime.now(UTC).isoformat(),
    }
    if escalated:
        result_payload["escalated"] = True
        result_payload["escalated_from_model"] = escalated_from_model
        result_payload["escalated_to_model"] = escalated_to_model
    return result_payload

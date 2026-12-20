from __future__ import annotations

import importlib
import json
import logging
import os
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ..mission_flow import CEO_AGENT_ID
from .fallbacks import (
    _fallback_compliance_assessment,
    _fallback_integration_tests,
    _fallback_pod_audit_verdict,
    _fallback_security_analysis,
    _fallback_vc_commit_strategy,
)
from .providers import _call_with_agent_system
from .text import (
    _clean_code,
    _clean_text,
    _string_list,
)

LOGGER = logging.getLogger(__name__)

# Upper bound on the number of unified LogicNodes the Grand Fusion keeps. The
# previous hard-coded ``[:20]``/``[:10]`` slices silently dropped real nodes;
# this cap is generous and configurable so large missions are not truncated.
MAX_FUSION_NODES = int(os.getenv("MAX_FUSION_NODES", "500"))


def _pkg() -> Any:
    """Return the public ``llm_delegation`` package module.

    Recommendation helpers are resolved through this accessor so that tests
    which ``monkeypatch.setattr`` them on the package namespace still affect
    these call sites after the monolith was split into this package (#186).
    """
    return importlib.import_module(__package__)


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
            if isinstance(item, dict) and item.get("path") and item.get("content") is not None:
                rel = str(item["path"]).strip().replace("\\", "/").lstrip("/")
                if rel:
                    files_map[rel] = str(item["content"])
    if not files_map:
        raw_code = str(generated_output.get("generated_code") or generated_output.get("code") or "")
        if raw_code.strip():
            from ..file_tree import parse_file_tree

            parsed = parse_file_tree(raw_code)
            if parsed:
                for entry in parsed:
                    rel = str(entry.get("path") or "").strip().replace("\\", "/").lstrip("/")
                    if rel:
                        files_map[rel] = str(entry.get("content") or "")
            else:
                cleaned = raw_code[:max_chars]
                return cleaned, len(raw_code) > max_chars, len(raw_code)
    if not files_map:
        return "", False, 0

    def _priority(path: str) -> tuple[int, str]:
        lower = path.lower()
        is_test = bool(re.search(r"(?:^|/)(?:tests?|__tests__|spec)/|\.(?:test|spec)\.", lower))
        if is_test:
            return (2, lower)
        if lower in {"package.json", "tsconfig.json", "pyproject.toml", "go.mod", "cargo.toml"}:
            return (0, lower)
        return (1, lower)

    ordered = sorted(files_map.items(), key=lambda kv: _priority(kv[0]))
    full_text = "\n\n".join(f"## FILE {rel}\n{content}" for rel, content in ordered)
    total_chars = len(full_text)
    if total_chars <= max_chars:
        return full_text, False, total_chars
    return full_text[:max_chars], True, total_chars

def build_deploy_readiness_assessment(
    *,
    mission_id: str,
    metadata: dict[str, Any],
    build_artifacts: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Build the Deploy Agent's deterministic packaging-readiness fallback."""
    artifacts = build_artifacts if isinstance(build_artifacts, list) else []
    has_packaged_artifact = any(
        isinstance(artifact, dict)
        and str(artifact.get("artifact_type") or artifact.get("type") or "").lower()
        in {"generated_code", "source_bundle_package"}
        for artifact in artifacts
    ) or bool(
        isinstance(metadata.get("mission_artifacts"), dict)
        and metadata["mission_artifacts"].get("build_packaged")
    )
    checks = [
        {
            "name": "packaged_artifact",
            "passed": has_packaged_artifact,
            "summary": "Mission has a generated-code or source-bundle build artifact.",
        },
        {
            "name": "completion_evidence",
            "passed": bool(metadata.get("delivery_summary") or metadata.get("generated_output")),
            "summary": "Mission contains completion evidence for operator review.",
        },
        {
            "name": "pod_standard",
            "passed": bool(metadata.get("pod_group_standards")),
            "summary": "Mission contains a pod group standard for traceability.",
        },
    ]
    blockers = [check["name"] for check in checks if not check["passed"]]
    return {
        "schema_version": "deploy_readiness.v1",
        "mission_id": _clean_text(mission_id, max_length=96),
        "agent_id": "AGENT-11-DEPLOY",
        "ready": not blockers,
        "blockers": blockers,
        "checks": checks,
        "source": "fallback",
        "created_at": datetime.now(UTC).isoformat(),
    }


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


async def generate_pm_delivery_summary(
    *,
    mission_context: dict[str, Any],
    generated_output: dict[str, Any],
    build_artifacts: list[dict[str, Any]],
    feature_contract: dict[str, Any],
    mission_contract: dict[str, Any],
    runtime_qc_report: dict[str, Any] | None = None,
    preservation_report: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """PM Agent produces a final delivery summary for completed missions."""
    recommendation = _pkg()._agent_recommendation("AGENT-01-PM")
    provider = str(recommendation.get("provider", "gemini")).strip().lower()
    model = str(recommendation.get("model", "gemini-4-neon")).strip()


    primary_artifact = next(
        (
            artifact
            for artifact in build_artifacts
            if artifact.get("artifact_type") == "generated_code"
        ),
        build_artifacts[0] if build_artifacts else {},
    )
    manifest = primary_artifact.get("manifest") if isinstance(primary_artifact, dict) else {}
    if not isinstance(manifest, dict):
        manifest = {}
    artifact_text = (
        primary_artifact.get("artifact_text")
        if isinstance(primary_artifact, dict)
        else ""
    )
    code_preview = str(generated_output.get("generated_code") or artifact_text or "")[:600]
    filename = str(
        generated_output.get("filename")
        or manifest.get("filename")
        or primary_artifact.get("artifact_id")
        or "mission artifact"
    )
    language = str(
        generated_output.get("language")
        or manifest.get("language")
        or mission_context.get("requested_target_language")
        or "unknown"
    )
    criteria = (
        feature_contract.get("acceptance_criteria")
        or mission_contract.get("acceptance_criteria")
        or []
    )
    contract_summary = (
        mission_contract.get("contract_summary")
        or feature_contract.get("summary")
        or mission_context.get("prompt")
        or "Completed mission"
    )
    artifact_type = (
        primary_artifact.get("artifact_type")
        if isinstance(primary_artifact, dict)
        else None
    )
    qc_verdict = str((runtime_qc_report or {}).get("verdict") or "").strip().upper()
    qc_assessment_verdict = (
        str(((runtime_qc_report or {}).get("qc_assessment") or {}).get("qc_verdict") or "")
        .strip()
        .upper()
    )
    pres_verdict = str((preservation_report or {}).get("verdict") or "").strip().upper()
    evidence_parts: list[str] = []
    if qc_verdict or qc_assessment_verdict:
        evidence_parts.append(
            f"Runtime QC: execution={qc_verdict or 'UNKNOWN'}, assessment={qc_assessment_verdict or 'UNKNOWN'}"
        )
    if pres_verdict:
        evidence_parts.append(f"Baseline preservation: {pres_verdict}")
    verification_evidence_line = (
        f"Verified gate evidence: {'; '.join(evidence_parts)}\n"
        if evidence_parts
        else ""
    )

    prompt = (
        "You are AGENT-01-PM. The mission is complete. Produce a concise "
        "operator delivery summary tied to acceptance criteria and artifacts.\n"
        f"Recommended model: {provider}/{model}\n"
        "The runtime sandbox already unpacks multi-file ## FILE bundles onto disk before running compilers and tests. "
        "Do not mark compile or test acceptance criteria as unmet when Runtime QC or Baseline Preservation already passed.\n"
        "Return only JSON. No markdown.\n\n"
        f"Mission: {_clean_text(contract_summary, max_length=300)}\n"
        f"Primary artifact: {filename} ({artifact_type or 'none'}, {language})\n"
        f"Artifact count: {len(build_artifacts)}\n"
        f"{verification_evidence_line}"
        f"Output preview:\n{_clean_text(code_preview, max_length=600)}\n"
        f"Acceptance criteria: {json.dumps(_string_list(criteria, limit=6))}\n\n"
        "Required JSON keys:\n"
        "{\n"
        '  "delivery_title": "short title for what was delivered",\n'
        '  "delivery_summary": "1-2 sentence summary for the operator",\n'
        '  "criteria_met": ["criteria that appear to be satisfied"],\n'
        '  "criteria_unmet": ["criteria that may need verification"],\n'
        '  "usage_notes": "how to use or inspect the delivered artifact",\n'
        '  "recommendations": ["optional follow-up suggestions"]\n'
        "}\n"
    )

    parsed, resolved_provider, resolved_model, _route = await _call_with_agent_system(
        recommendation=recommendation,
        prompt=prompt,
        call_context="pm delivery summary",
        agent_id="AGENT-01-PM",
    )
    if not isinstance(parsed, dict):
        return {
            "delivery_title": f"Delivered: {filename}",
            "delivery_summary": (
                "Mission complete. Review the delivered artifact and verify it "
                "against the acceptance criteria."
            ),
            "criteria_met": [],
            "criteria_unmet": _string_list(criteria, limit=6),
            "usage_notes": "Open the delivered artifact and verify it before release.",
            "recommendations": [],
            "primary_artifact_type": artifact_type,
            "source": "fallback",
        }

    return {
        "delivery_title": _clean_text(
            parsed.get("delivery_title") or f"Delivered: {filename}",
            max_length=120,
        ),
        "delivery_summary": _clean_text(
            parsed.get("delivery_summary") or "Mission complete.",
            max_length=500,
        ),
        "criteria_met": _string_list(parsed.get("criteria_met"), limit=6),
        "criteria_unmet": _string_list(parsed.get("criteria_unmet"), limit=6),
        "usage_notes": _clean_text(parsed.get("usage_notes", ""), max_length=300),
        "recommendations": _string_list(parsed.get("recommendations"), limit=4),
        "primary_artifact_type": artifact_type,
        "source": "llm",
        "model_provider": resolved_provider,
        "model": resolved_model,
    }


async def generate_master_logic_stream(
    *,
    pod_group_standards: dict[str, dict[str, Any]],
    mission_contract: dict[str, Any],
    mission_context: dict[str, Any],
) -> dict[str, Any]:
    """CEO fuses pod Group Standards into a unified Master Logic Stream (Phase 9).

    Merges LogicNodes from all pods, eliminates cross-pod duplicates, and orders
    by dependency for downstream code generation. Falls back to deterministic
    deduplication when LLM is unavailable.
    """
    if not pod_group_standards:
        return {
            "master_logic_stream": [],
            "total_unified_nodes": 0,
            "eliminated_across_pods": 0,
            "ready_for_codegen": False,
            "source": "empty",
        }

    recommendation = _pkg()._ceo_recommendation()
    provider = str(recommendation.get("provider", "gemini")).strip().lower()
    model = str(recommendation.get("model", "gemini-4-neon")).strip()


    pods_summary = []
    total_input_nodes = 0
    for pod_name, standard in pod_group_standards.items():
        nodes = standard.get("canonical_logicnodes") or []
        total_input_nodes += len(nodes)
        pods_summary.append({
            "pod": pod_name,
            "node_count": len(nodes),
            "nodes": [
                {"domain": n.get("domain"), "concept": n.get("concept"), "intent": n.get("intent")}
                for n in nodes[:15]
            ],
        })

    contract_summary = _clean_text(mission_contract.get("contract_summary", ""), max_length=300)
    required_domains = mission_contract.get("required_domains") or []
    acceptance_criteria = mission_contract.get("acceptance_criteria") or []

    prompt = (
        "You are AGENT-02-CEO performing Logic Folding — the Grand Fusion.\n"
        f"Recommended model: {provider}/{model}\n"
        "Merge LogicNodes from all pods into a single ordered Master Logic Stream.\n"
        "Remove cross-pod duplicates. Order by dependency (inputs before outputs).\n"
        "Return only JSON. No markdown.\n\n"
        f"Mission: {contract_summary}\n"
        f"Required domains: {json.dumps(required_domains[:10])}\n"
        f"Acceptance criteria: {json.dumps(acceptance_criteria[:4])}\n"
        f"Total input nodes across all pods: {total_input_nodes}\n"
        f"Pod inputs:\n{json.dumps(pods_summary, indent=2)}\n\n"
        "Required JSON keys:\n"
        "{\n"
        '  "master_logic_stream": [\n'
        '    {"node_id": "unified-001", "domain": "domain", "concept": "concept",\n'
        '     "canonical_intent": "intent", "source_pods": ["podA"], "dependency_order": 1}\n'
        "  ],\n"
        '  "total_unified_nodes": 18,\n'
        '  "eliminated_across_pods": 4,\n'
        '  "ready_for_codegen": true\n'
        "}\n\n"
        "Keep master_logic_stream to 5-25 nodes. Order by dependency_order (lowest first).\n"
    )

    parsed, resolved_provider, resolved_model, _route = await _call_with_agent_system(
        recommendation=recommendation,
        prompt=prompt,
        call_context="ceo logic fusion",
        agent_id=CEO_AGENT_ID,
    )

    if not isinstance(parsed, dict):
        all_nodes: list[dict[str, Any]] = []
        # Dedup on (domain, concept): the same concept name in different domains
        # is a distinct node and must not collapse. Keying on bare concept lost
        # real cross-domain nodes.
        seen_keys: set[tuple[str, str]] = set()
        order = 1
        for pod_name, standard in pod_group_standards.items():
            for node in standard.get("canonical_logicnodes") or []:
                if len(all_nodes) >= MAX_FUSION_NODES:
                    break
                concept = str(node.get("concept") or "")
                domain = str(node.get("domain") or "generic")
                dedup_key = (domain, concept)
                if dedup_key not in seen_keys:
                    seen_keys.add(dedup_key)
                    all_nodes.append({
                        "node_id": f"unified-{order:03d}",
                        "domain": domain,
                        "concept": concept,
                        "canonical_intent": node.get("intent", ""),
                        "source_pods": [pod_name],
                        "dependency_order": order,
                    })
                    order += 1
            if len(all_nodes) >= MAX_FUSION_NODES:
                break
        eliminated = max(0, total_input_nodes - len(all_nodes))
        return {
            "master_logic_stream": all_nodes,
            "total_unified_nodes": len(all_nodes),
            "eliminated_across_pods": eliminated,
            "ready_for_codegen": len(all_nodes) > 0,
            "source": "fallback",
        }

    stream = parsed.get("master_logic_stream") or []
    if not isinstance(stream, list):
        stream = []

    return {
        "master_logic_stream": stream[:MAX_FUSION_NODES],
        "total_unified_nodes": int(parsed.get("total_unified_nodes") or len(stream)),
        "eliminated_across_pods": int(parsed.get("eliminated_across_pods") or 0),
        "ready_for_codegen": bool(parsed.get("ready_for_codegen", True)),
        "source": "llm",
        "model_provider": resolved_provider,
        "model": resolved_model,
    }


# ---------------------------------------------------------------------------
# S2-02: Security threat analysis (AGENT-05-SECURITY)
# ---------------------------------------------------------------------------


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
    recommendation = _pkg()._agent_recommendation("AGENT-05-SECURITY")
    provider = str(recommendation.get("provider", "gemini")).strip().lower()
    model = str(recommendation.get("model", "gemini-4-neon")).strip()


    code_snippet, was_truncated, orig_chars = _assemble_security_audit_code(generated_output)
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
        f"Code artifact (truncated from {orig_chars} to {_MAX_SECURITY_AUDIT_CODE_CHARS} chars):"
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
        "Limit threats list to 10 items. risk_level must be one of: low, medium, high, critical.\n"
        "Set deployment_safe=false only if risk_level is high or critical.\n"
    )

    parsed, resolved_provider, resolved_model, _route = await _call_with_agent_system(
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
            threats.append({
                "id": _clean_text(item.get("id", ""), max_length=16) or f"T{len(threats)+1:03d}",
                "category": _clean_text(item.get("category", "unknown"), max_length=64),
                "severity": _clean_text(item.get("severity", "low"), max_length=16).lower(),
                "description": _clean_text(item.get("description", ""), max_length=240),
                "line_hint": item.get("line_hint"),
                "remediation": _clean_text(item.get("remediation", ""), max_length=240),
            })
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


async def generate_vc_commit_strategy(
    *,
    mission_id: str,
    mission_context: dict[str, Any],
    generated_output: dict[str, Any] | None,
    delivery_summary: dict[str, Any] | None,
) -> dict[str, Any]:
    """Ask AGENT-07-VC to produce a commit strategy for the generated artifact.

    Returns a ``vc_commit_strategy.v1`` document with a conventional-commit
    message, branch name, PR summary, and rollback plan.
    """
    recommendation = _pkg()._agent_recommendation("AGENT-07-VC")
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
    filename = _clean_text(
        str((generated_output or {}).get("filename") or "output"), max_length=128
    )
    delivery_title = _clean_text(
        str((delivery_summary or {}).get("delivery_title") or "Mission output"), max_length=200
    )
    mission_type = _clean_text(
        str(mission_context.get("mission_type") or "BUILD_NEW"), max_length=48
    ).upper()

    prompt = (
        "You are AGENT-07-VC generating a version-control commit strategy.\n"
        f"Recommended model: {provider}/{model}\n"
        "Produce a conventional-commit message, feature branch name, PR summary, "
        "and rollback plan for the generated artifact.\n"
        "Return only JSON. No markdown.\n\n"
        f"Mission ID: {_clean_text(mission_id, max_length=96)}\n"
        f"Mission type: {mission_type}\n"
        f"Language: {language}\n"
        f"Primary artifact: {filename}\n"
        f"Delivery summary: {delivery_title}\n\n"
        "Required JSON keys:\n"
        "{\n"
        '  "schema_version": "vc_commit_strategy.v1",\n'
        '  "commit_message": "feat(scope): description\\n\\nBody text.",\n'
        '  "branch_name": "feature/mission-<id>-short-slug",\n'
        '  "pr_title": "...",\n'
        '  "pr_body": "## Summary\\n- bullet",\n'
        '  "rollback_steps": ["git revert <sha>", "..."],\n'
        '  "conventional_type": "feat|fix|chore|refactor|docs|test|perf"\n'
        "}\n\n"
        "Keep commit_message under 72 chars for the subject line.\n"
    )

    parsed, resolved_provider, resolved_model, _route = await _call_with_agent_system(
        recommendation=recommendation,
        prompt=prompt,
        call_context="vc commit strategy",
        agent_id="AGENT-07-VC",
    )

    if not isinstance(parsed, dict):
        return _fallback_vc_commit_strategy(
            mission_id=mission_id, language=language, mission_type=mission_type
        )

    valid_types = {"feat", "fix", "chore", "refactor", "docs", "test", "perf"}
    conv_type = _clean_text(parsed.get("conventional_type", "feat"), max_length=16).lower()
    if conv_type not in valid_types:
        conv_type = "feat"

    return {
        "schema_version": "vc_commit_strategy.v1",
        "mission_id": _clean_text(mission_id, max_length=96),
        "agent_id": "AGENT-07-VC",
        "commit_message": _clean_text(parsed.get("commit_message", ""), max_length=500)
            or f"feat: mission {mission_id[:8]} output",
        "branch_name": _clean_text(parsed.get("branch_name", ""), max_length=120)
            or f"feature/mission-{mission_id[:8]}",
        "pr_title": _clean_text(parsed.get("pr_title", ""), max_length=200)
            or delivery_title,
        "pr_body": _clean_text(parsed.get("pr_body", ""), max_length=2000),
        "rollback_steps": _string_list(parsed.get("rollback_steps"), limit=5),
        "conventional_type": conv_type,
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
    recommendation = _pkg()._agent_recommendation("AGENT-08-COMPLIANCE")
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
        "standards alignment, and audit-trail/documentation completeness. This is not a security vulnerability scan.\n"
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

    parsed, resolved_provider, resolved_model, _route = await _call_with_agent_system(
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
            regulatory_notes.append({
                "area": _clean_text(item.get("area", "unknown"), max_length=32),
                "concern": _clean_text(item.get("concern", ""), max_length=240),
                "recommendation": _clean_text(item.get("recommendation", ""), max_length=240),
            })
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


_VACUOUS_ASSERT_RE = re.compile(
    r"(?i)\b(assert\s+True\b|assert\s+1\s*==\s*1\b|expect\(\s*true\s*\)\.toBe\(\s*true\s*\)|expect\(\s*true\s*\)\.toBeTruthy\(\s*\))"
)
_REAL_ASSERT_RE = re.compile(
    r"(\bassert\b|\bassertEqual\b|\bassertRaises\b|\bpytest\.raises\b|\bexpect\s*\(|\bassert_eq!\b|\bassert_ne!\b|\bt\.(?:Error|Errorf|Fatal|Fatalf)\b|\bassertEquals\b|\bAssert\.)"
)


def _has_meaningful_assertions(test_code: str, language: str = "python") -> bool:
    """Return True when test_code contains at least one non-vacuous assertion."""
    _ = language
    if not isinstance(test_code, str) or not test_code.strip():
        return False
    scrubbed = _VACUOUS_ASSERT_RE.sub("", test_code)
    return bool(_REAL_ASSERT_RE.search(scrubbed))


# The framework each language's vendored sandbox runner executes
# (rqca_agent._VENDORED_TEST_RUNTIMES). The Tester was offered
# "pytest|jest|mocha|..." without being told which runner would run its tests;
# Dungeon Chomp's Jest tests all failed under Vitest ("jest is not defined").
_VITEST_GUIDANCE = (
    "vitest — import { describe, it, expect, vi, beforeEach } from 'vitest'; use "
    "vi.fn() / vi.spyOn() / vi.useFakeTimers(), never jest.*. Never let process.exit() "
    "execute unmocked inside a Vitest worker (that crashes the worker fork): import and test "
    "pure functions directly, mock process.exit, or spawn a child process for CLI exit-code "
    "checks. NEVER call vi.spyOn on node:fs (openSync, readFileSync, etc.) or any imported "
    "Node/ESM module namespace — in Vitest ESM mode that throws 'Module namespace is not "
    "configurable'. Test exported pure functions directly or pass input strings/streams without "
    "spying on fs. Never invoke a CLI entrypoint that calls fs.readFileSync(0) synchronously "
    "inside a Vitest test without passing an explicit input string or reader callback (fd 0 can "
    "remain open in containers and time out); if spawning a child process, always pass an "
    "explicit input string or stdio: ['ignore', 'pipe', 'pipe']. Tests that touch the "
    "browser run in a real jsdom DOM (document, window, localStorage, CSSStyleDeclaration "
    "all work): build the page with document.body.innerHTML and use the real DOM — do NOT "
    "hand-write document/window/element stubs. jsdom has no canvas: stub only "
    "HTMLCanvasElement.prototype.getContext with vi.fn() returning the 2D methods your code "
    "calls, and drive requestAnimationFrame with vi.useFakeTimers(). jsdom has already fired "
    "DOMContentLoaded and load before your test evaluates a script, so after evaluating "
    "page scripts dispatch document.dispatchEvent(new Event('DOMContentLoaded', { bubbles: "
    "true })) and window.dispatchEvent(new Event('load')) to start code that waits for them"
)
_RUNNER_TEST_FRAMEWORK: dict[str, str] = {
    "python": "pytest",
    "javascript": _VITEST_GUIDANCE,
    "typescript": _VITEST_GUIDANCE,
    "go": "go test (standard testing package, file ends in _test.go)",
    "ruby": "Minitest (minitest/autorun)",
    "java": "JUnit 5",
    "kotlin": "kotlin.test / JUnit 5",
    "scala": "ScalaTest",
    "php": "PHPUnit",
    "r": "testthat",
    "csharp": "xUnit",
    "c#": "xUnit",
}


def _required_test_framework(language: str) -> str | None:
    return _RUNNER_TEST_FRAMEWORK.get(str(language or "").strip().lower())


# Tester output cap. It was 10,000 chars, which cut Dungeon Chomp's test file
# mid-statement (2026-11-30): vite could not parse it and no test ran. The cap
# stays under text._MAX_CLEAN_INPUT_CHARS, and the prompt asks for less.
_TEST_CODE_MAX_CHARS = 48_000
_TEST_CODE_PROMPT_LIMIT = "40,000"
# How much of the artifact the Tester sees. 8,000 chars showed it the first
# fraction of one file of a multi-file game, so it guessed at the rest.
_TESTER_FILE_MAX_CHARS = 40_000
_TESTER_CODE_BUDGET_CHARS = 120_000
_BUNDLE_HEADER_RE = re.compile(r"^## FILE (.+)$", re.MULTILINE)


def _tester_code_view(generated_code: str, filename: str) -> tuple[str, list[str]]:
    """Render the artifact for the Tester and list the files the sandbox stages.

    Runtime QC stages a ``## FILE`` bundle flat in the test's working directory:
    the primary section under ``filename``, every other one under its basename
    (rqca_agent._unbundle_source / _execute_in_sandbox), and files in a
    subdirectory also at their bundle path (rqca_agent._bundle_tree_files). The
    Tester is shown the same names so its tests load the files that will
    actually be there.
    """
    text = str(generated_code or "")
    matches = list(_BUNDLE_HEADER_RE.finditer(text))
    if not matches:
        return _clean_code(text, max_length=_TESTER_FILE_MAX_CHARS), [filename]
    sections: list[tuple[str, str]] = []
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        sections.append((match.group(1).strip(), text[match.end():end].lstrip("\r\n")))
    wanted = Path(filename).name
    primary = next(
        (
            i
            for i, (path, _) in enumerate(sections)
            if wanted in {Path(path).name, path.replace("\\", "_").replace("/", "_")}
        ),
        0,
    )
    staged: list[str] = []
    blocks: list[str] = []
    budget = _TESTER_CODE_BUDGET_CHARS
    for index, (path, body) in enumerate(sections):
        name = filename if index == primary else Path(path).name
        if not name or (index != primary and not body.strip()):
            continue
        staged.append(name)
        if budget <= 0:
            blocks.append(f"## FILE {name} (from {path}) -- omitted, prompt budget spent\n")
            continue
        cleaned = _clean_code(body, max_length=min(_TESTER_FILE_MAX_CHARS, budget))
        budget -= len(cleaned)
        blocks.append(f"## FILE {name} (from {path})\n{cleaned}\n")
    # Subdirectory files are also staged at their bundle path.
    staged.extend(
        path.replace("\\", "/")
        for path, body in sections
        if "/" in path.replace("\\", "/") and body.strip()
    )
    return "\n".join(blocks), staged


def _previous_attempt_block(previous_attempt: dict[str, Any] | None) -> str:
    if not isinstance(previous_attempt, dict) or not previous_attempt:
        return ""
    fault_mode = str(previous_attempt.get("fault_mode") or "test").strip().lower()
    if fault_mode == "both":
        header = (
            "SOME OF YOUR PREVIOUS TESTS FAILED BECAUSE OF TEST BUGS WHILE OTHER FAILURES "
            "EXPOSED REAL ARTIFACT DEFECTS.\n"
            "Fix ONLY the broken test assumptions (such as invalid coordinates, missing globals, "
            "or nonexistent test helpers), and PRESERVE every valid SOW requirement assertion that "
            "is failing due to a real bug in the artifact so specialist repair can fix the artifact.\n"
        )
    else:
        header = (
            "YOUR PREVIOUS TESTS FAILED BECAUSE OF THE TESTS, NOT THE ARTIFACT.\n"
            "Write corrected tests against the artifact exactly as it is.\n"
        )
    return (
        f"{header}"
        f"Reviewer's reason: {_clean_text(previous_attempt.get('reason', ''), max_length=600)}\n"
        "Failure output:\n```\n"
        f"{_clean_code(previous_attempt.get('failure', ''), max_length=4000)}\n```\n"
        "Previous test code:\n```\n"
        f"{_clean_code(previous_attempt.get('test_code', ''), max_length=20000)}\n```\n\n"
    )


_TRIAGE_FAULTS = frozenset({"test", "code", "both"})


async def triage_test_failure(
    *,
    mission_id: str,
    language: str,
    test_code: str,
    failure_output: str,
    generated_code: str,
    filename: str,
) -> dict[str, Any]:
    """Decide whether failing generated tests point at the tests or the artifact.

    Repair can only change the artifact, so a wrong test used to burn every
    repair attempt and still fail the mission. Returns ``{"fault": "test" |
    "code" | "both" | "unknown", "reason": str, "source": ...}``; "unknown"
    (no model answer) keeps the old behaviour of repairing the artifact.
    """
    code_view, _staged = _tester_code_view(generated_code, filename)
    prompt = (
        "You are a senior reviewer triaging a failed automated test run.\n"
        "Decide whether the failures are caused by mistakes in the TEST code (wrong API "
        "names, wrong assumptions about startup, file layout or behaviour the contract does "
        "not require) or by defects in the ARTIFACT under test.\n"
        'Return only JSON: {"fault": "test" | "code" | "both", '
        '"reason": "one or two sentences naming the decisive failure"}.\n\n'
        f"Mission ID: {_clean_text(mission_id, max_length=96)}\n"
        f"Language: {_clean_text(language, max_length=32)}\n"
        f"Failure output:\n```\n{_clean_code(failure_output, max_length=6000)}\n```\n"
        f"Test code:\n```\n{_clean_code(test_code, max_length=24000)}\n```\n"
        f"Artifact:\n```\n{code_view[:60000]}\n```\n"
    )
    parsed, provider, model, _route = await _call_with_agent_system(
        recommendation=_pkg()._agent_recommendation("AGENT-10-TESTER"),
        prompt=prompt,
        call_context="runtime QC failure triage",
        agent_id="AGENT-10-TESTER",
    )
    answer = parsed if isinstance(parsed, dict) else {}
    fault = str(answer.get("fault") or "").strip().lower()
    if fault not in _TRIAGE_FAULTS:
        return {"fault": "unknown", "reason": "no triage answer", "source": "unavailable"}
    return {
        "fault": fault,
        "reason": _clean_text(answer.get("reason", ""), max_length=600),
        "source": "llm",
        "model_provider": provider,
        "model": model,
    }


async def generate_integration_tests(
    *,
    mission_id: str,
    mission_context: dict[str, Any],
    generated_output: dict[str, Any] | None,
    mission_contract: dict[str, Any] | None,
    previous_attempt: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Ask AGENT-10-TESTER to generate integration tests for the generated artifact.

    ``previous_attempt`` (``test_code``, ``failure``, ``reason``) is set when a
    triage judged the previous tests, not the artifact, to be at fault; the
    Tester is shown them and asked to correct the tests.

    Returns an ``integration_tests.v1`` document containing test code and a
    manifest of test cases.  Falls back to a stub test when LLM is unavailable.
    """
    recommendation = _pkg()._agent_recommendation("AGENT-10-TESTER")
    provider = str(recommendation.get("provider", "gemini")).strip().lower()
    model = str(recommendation.get("model", "gemini-4-neon")).strip()

    language = _clean_text(
        str(
            (generated_output or {}).get("language")
            or mission_context.get("requested_target_language")
            or "python"
        ),
        max_length=32,
    ).lower()
    filename = _clean_text(
        str((generated_output or {}).get("filename") or "output"), max_length=128
    )
    code_snippet, staged_files = _tester_code_view(
        str((generated_output or {}).get("generated_code") or ""), filename
    )
    contract_summary = _clean_text(
        str((mission_contract or {}).get("contract_summary") or ""), max_length=500
    )
    fc = (
        mission_context.get("feature_contract")
        if isinstance(mission_context.get("feature_contract"), dict)
        else {}
    )
    acceptance_criteria = _string_list(
        (mission_contract or {}).get("acceptance_criteria") or fc.get("acceptance_criteria"),
        limit=12,
        max_length=1000,
    )
    functional_requirements = _string_list(
        (mission_contract or {}).get("functional_requirements")
        or fc.get("functional_requirements"),
        limit=16,
        max_length=1000,
    )

    required_framework = _required_test_framework(language)
    runner_line = (
        f"The tests are executed by the sandbox's {language} runner: write them for "
        f"{required_framework}. Set \"framework\" accordingly. Other frameworks are not "
        "installed and their tests will fail.\n"
        if required_framework
        else ""
    )
    files_line = (
        "The sandbox puts these files in the test's working directory "
        f"(process.cwd()): {json.dumps(staged_files)} -- each file flat next to the test, and "
        "subdirectory files also at their own path. Load the real "
        "files with fs.readFileSync(path.join(process.cwd(), name)) instead of re-typing "
        "their contents (evaluate browser scripts that have no exports with window.eval "
        "after building the DOM).\n"
        if len(staged_files) > 1
        else ""
    )
    prompt = (
        "You are AGENT-10-TESTER generating adversarial and contract-aligned integration tests.\n"
        f"Recommended model: {provider}/{model}\n"
        "Write tests that verify the SOW functional requirements and acceptance criteria of the generated artifact.\n"
        "Include nominal happy-path tests, boundary-value tests, empty/null input tests, and malformed/adversarial input tests.\n"
        "Every test MUST contain real, non-vacuous assertions (never write `assert True` or `expect(true).toBe(true)`).\n"
        "Never assert on build/project metadata files on disk (`.csproj`, `Cargo.toml`, `build.gradle.kts`, `package.json`, `go.mod`) because the offline sandbox compiles and runs source/test files in an isolated temp directory.\n"
        "Never import an existing test file and invoke its test_* functions directly via reflection (for example, getattr(mod, name)() crashes on @pytest.mark.parametrize or fixture-injected tests). Import the application module under test and write standalone tests directly.\n"
        "If the artifact is an interactive game or a process that does not exit, "
        "write unit tests of extractable logic (collision, score, movement) — "
        "do not spawn the interactive process.\n"
        f"{runner_line}"
        f"{files_line}"
        f"Keep test_code under {_TEST_CODE_PROMPT_LIMIT} characters.\n"
        "Return only JSON. No markdown.\n\n"
        f"Mission ID: {_clean_text(mission_id, max_length=96)}\n"
        f"Language: {language}\n"
        f"Artifact filename: {filename}\n"
        f"Contract summary: {contract_summary}\n"
        f"Functional requirements: {json.dumps(functional_requirements)}\n"
        f"Acceptance criteria: {json.dumps(acceptance_criteria)}\n"
        f"Code artifact:\n```\n{code_snippet}\n```\n\n"
        f"{_previous_attempt_block(previous_attempt)}"
        "Required JSON keys:\n"
        "{\n"
        '  "schema_version": "integration_tests.v1",\n'
        '  "test_filename": "test_output.py",\n'
        '  "test_code": "import ...",\n'
        '  "test_cases": [\n'
        '    {"name": "test_happy_path", "description": "...", "expected_outcome": "..."}\n'
        "  ],\n"
        '  "framework": "pytest|jest|mocha|gtest|junit|rspec"\n'
        "}\n\n"
        "Limit test_cases to 8. test_code must be runnable in the target language.\n"
    )

    parsed, resolved_provider, resolved_model, _route = await _call_with_agent_system(
        recommendation=recommendation,
        prompt=prompt,
        call_context="integration test generation",
        agent_id="AGENT-10-TESTER",
    )

    if not isinstance(parsed, dict):
        return _fallback_integration_tests(
            mission_id=mission_id, language=language, filename=filename
        )

    test_cases_raw = parsed.get("test_cases") or []
    test_cases: list[dict[str, Any]] = []
    if isinstance(test_cases_raw, list):
        for item in test_cases_raw[:8]:
            if not isinstance(item, dict):
                continue
            test_cases.append({
                "name": _clean_text(item.get("name", ""), max_length=120),
                "description": _clean_text(item.get("description", ""), max_length=240),
                "expected_outcome": _clean_text(item.get("expected_outcome", ""), max_length=240),
            })

    raw_test_code = str(parsed.get("test_code", "") or "")
    cleaned_test_code = _clean_code(raw_test_code, max_length=_TEST_CODE_MAX_CHARS)
    test_code_truncated = len(raw_test_code.strip()) > _TEST_CODE_MAX_CHARS
    non_vacuous = _has_meaningful_assertions(cleaned_test_code, language)
    result: dict[str, Any] = {
        "schema_version": "integration_tests.v1",
        "mission_id": _clean_text(mission_id, max_length=96),
        "agent_id": "AGENT-10-TESTER",
        "test_filename": _clean_text(
            parsed.get("test_filename", f"test_{filename}"), max_length=200
        ),
        # _clean_code, not _clean_text: the latter replaces every control
        # character with a space, which flattens generated tests onto one
        # line and makes them unimportable. See text._clean_code.
        "test_code": cleaned_test_code,
        "test_cases": test_cases,
        "framework": _clean_text(parsed.get("framework", "pytest"), max_length=32),
        "non_vacuous": non_vacuous,
        "source": "llm",
        "model_provider": resolved_provider,
        "model": resolved_model,
        "created_at": datetime.now(UTC).isoformat(),
    }
    if not non_vacuous:
        result["quality_warning"] = "vacuous_or_missing_assertions"
    if test_code_truncated:
        # A cut-off file cannot parse; say so instead of leaving runtime QC to
        # report a bare syntax error at 1:0.
        result["quality_warning"] = "test_code_truncated"
    return result


async def generate_contract_vectors(
    *,
    mission_id: str,
    acceptance_criteria: list[str],
    contract_summary: str,
    interface: dict[str, Any],
) -> dict[str, Any]:
    """Derive behavioural test vectors from the contract alone (WQ7).

    The prompt carries the acceptance criteria and the artifact's *interface*
    (``contract_oracle.interface_for_oracle``) and deliberately **not** its
    code, so the expectations are the contract's, not a transcript of whatever
    the implementation does.

    There is no fallback. When no model answers, the result has zero vectors
    and ``source="unavailable"``, which the executor reports as ``skipped``.
    A stub vector would be counted as evidence; an absent one cannot be.
    """
    from ..contract_oracle import CONTRACT_VECTORS_SCHEMA_VERSION, validate_vectors

    base: dict[str, Any] = {
        "schema_version": CONTRACT_VECTORS_SCHEMA_VERSION,
        "mission_id": _clean_text(mission_id, max_length=96),
        "agent_id": "AGENT-10-TESTER",
        "criteria_total": len(acceptance_criteria),
        "vectors": [],
        "rejections": [],
        "created_at": datetime.now(UTC).isoformat(),
    }
    if not acceptance_criteria:
        return {**base, "source": "unavailable", "reason": "the contract has no acceptance criteria"}
    if not interface.get("supports_call_vectors") and not interface.get("supports_cli_vectors"):
        return {
            **base,
            "source": "unavailable",
            "reason": (
                f"a {interface.get('artifact_kind') or 'non-cli'} artifact exposes no interface "
                "the contract oracle can exercise"
            ),
        }

    recommendation = _pkg()._agent_recommendation("AGENT-10-TESTER")
    numbered = "\n".join(f"{i}. {c}" for i, c in enumerate(acceptance_criteria))
    prompt = (
        "You are the CONTRACT ORACLE for a software factory. You write behavioural "
        "test vectors from an approved specification. You have NOT seen the "
        "implementation and must not guess how it works: derive every expected "
        "result from the acceptance criteria alone.\n"
        "Return only JSON. No markdown.\n\n"
        f"Contract summary: {_clean_text(contract_summary, max_length=400)}\n"
        f"Acceptance criteria (0-indexed):\n{numbered}\n\n"
        f"Artifact interface:\n{json.dumps(interface, indent=2)[:4000]}\n\n"
        "Rules:\n"
        "- Every vector cites exactly one criterion by criterion_index.\n"
        "- Only write a vector when the criterion determines the result "
        "unambiguously. Skip criteria about style, performance or internals.\n"
        "- kind \"call\": only for a function listed in callable_functions; args is a "
        "positional JSON list matching its params; expected is the exact JSON return value.\n"
        "- kind \"cli\": only when supports_cli_vectors is true; argv excludes the program "
        "name; optional stdin; expected_exit_code; expected_stdout with stdout_match "
        "\"exact\", \"contains\" or \"json\". Prefer \"contains\" when the criterion does "
        "not fix exact wording. Any file the program reads must be supplied via stdin.\n"
        "- Include edge cases the criteria name (empty input, invalid input, boundaries).\n"
        f"- At most {12} vectors.\n\n"
        "Required JSON:\n"
        '{"vectors": [{"kind": "call", "criterion_index": 0, "function": "name", '
        '"args": [], "expected": null, "rationale": "..."}, {"kind": "cli", '
        '"criterion_index": 1, "argv": [], "stdin": "", "expected_exit_code": 0, '
        '"expected_stdout": "...", "stdout_match": "contains", "rationale": "..."}]}\n'
    )
    parsed, resolved_provider, resolved_model, _route = await _call_with_agent_system(
        recommendation=recommendation,
        prompt=prompt,
        call_context="contract oracle vectors",
        agent_id="AGENT-10-TESTER",
    )
    if not isinstance(parsed, dict):
        return {**base, "source": "unavailable", "reason": "no model returned contract vectors"}

    vectors, rejections = validate_vectors(
        parsed.get("vectors"), interface=interface, criteria=acceptance_criteria
    )
    result = {
        **base,
        "source": "llm",
        "model_provider": resolved_provider,
        "model": resolved_model,
        "vectors": vectors,
        "rejections": rejections[:24],
    }
    if not vectors:
        result["reason"] = "the oracle's reply held no vector that could be executed as written"
    return result


_BLOCKER_CATEGORIES = frozenset(
    {
        "code_defect",
        "cross_file_mismatch",
        "test_and_code_defect",
        "scope_or_baseline_conflict",
        "environment_or_dependency_conflict",
    }
)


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
                "Confirm whether to fix the regression while preserving legacy behavior or authorize the behavior change."
            ),
            "root_causes": [f"Baseline regression: {regressed or 'existing test suite failed'}"],
            "repair_plan": [],
            "conversational_reply": (
                "I researched why verification stopped: existing baseline tests regressed after the change. "
                "Should our agents repair the regression to preserve legacy behavior, or update the contract to allow this change?"
            ),
            "questions_structured": [
                {
                    "id": "preservation_conflict",
                    "question": "How should we resolve the failing baseline preservation checks?",
                    "impact": "Determines whether the specialist repairs code to pass existing tests or updates expected behavior.",
                    "recommended_default": "Fix the generated changes so all baseline tests pass (Preserve legacy behavior)",
                    "options": [
                        "Fix the generated changes so all baseline tests pass (Preserve legacy behavior)",
                        "Authorize changing the regressed legacy behavior and repair remaining issues",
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
        summary = f"Detected {len(cross_findings)} cross-file module/symbol mismatch(es) fixable autonomously."
    elif unmet:
        category = "environment_or_dependency_conflict"
        roots = [str(r) for r in unmet[:4]]
        plan = [{"file": p, "action": "Replace unavailable external runtime dependency or align with standard library."} for p in failing]
        summary = "Offline sandbox lacks declared runtime dependency; check if standard library substitution is safe."
    else:
        category = "code_defect"
        stderr_line = str(dossier.get("stderr_preview") or "").strip().splitlines()
        roots = [stderr_line[-1][:220] if stderr_line else "Runtime QC verification exited non-zero."]
        plan = [{"file": p, "action": "Inspect compiler/test traceback and fix the mismatched interface or logic."} for p in failing]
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
    recommendation = _pkg()._agent_recommendation("AGENT-41-RQCA")
    provider = str(recommendation.get("provider", "gemini")).strip().lower()
    model = str(recommendation.get("model", "gemini-4-neon")).strip()

    sow_title = _clean_text(
        str((feature_contract or {}).get("title") or (mission_contract or {}).get("contract_summary") or ""),
        max_length=200,
    )
    criteria = _string_list(
        (feature_contract or {}).get("acceptance_criteria")
        or (mission_contract or {}).get("acceptance_criteria"),
        limit=10,
        max_length=400,
    )
    decisions_note = (
        "Operator decisions ALREADY PROVIDED (use them directly and set needs_user_input=false unless an impossible conflict remains):\n"
        f"{_clean_code(json.dumps(operator_decisions, ensure_ascii=True, default=str), max_length=2000)}\n"
        if operator_decisions
        else ""
    )
    prompt = (
        "You are AGENT-41-RQCA, Lead Root-Cause & Quality Assurance Investigator.\n"
        f"Recommended model: {provider}/{model}\n"
        "A build just failed or blocked in Runtime QC. Research the exact root cause from the compiler/test logs, "
        "cross-file findings, symbol index, and Statement of Work.\n\n"
        "CRITICAL DECISION RULE FOR `needs_user_input`:\n"
        "- Set `needs_user_input: false` for ALL compiler/TypeScript errors, missing exports/imports, renamed methods, "
        "runtime exceptions, failed unit assertions, or missing SOW features that can be repaired in code without contradicting the user's SOW.\n"
        "- Set `needs_user_input: true` ONLY when resolving the blocker requires a human product/scope/baseline choice "
        "(for instance: a brownfield change broke existing baseline tests requiring user approval to alter legacy behavior vs preserve it, "
        "or an offline sandbox lacks a third-party runtime dependency with multiple product tradeoffs).\n"
        "- NEVER set `needs_user_input: true` when `operator_decisions` already answered the blocker.\n\n"
        "Return ONLY valid JSON matching this schema:\n"
        "{\n"
        '  "needs_user_input": false,\n'
        '  "blocker_category": "code_defect | cross_file_mismatch | test_and_code_defect | scope_or_baseline_conflict | environment_or_dependency_conflict",\n'
        '  "diagnosis_summary": "concise technical diagnosis naming exact files and symbols",\n'
        '  "root_causes": ["file: exact defect or mismatch"],\n'
        '  "repair_plan": [{"file": "relative/path.ts", "action": "exact edit needed to pass QC and satisfy SOW"}],\n'
        '  "conversational_reply": "clear PM-ready explanation (required if needs_user_input is true)",\n'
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
        f"Mission ID: {_clean_text(mission_id, max_length=96)} | Language: {_clean_text(language, max_length=32)} | "
        f"Repair attempt {attempt}/{max_attempts}\n"
        f"SOW Title: {sow_title}\n"
        f"Acceptance Criteria: {json.dumps(criteria)}\n"
        f"{decisions_note}"
        f"Diagnostic Dossier:\n{_clean_code(json.dumps(dossier, ensure_ascii=True, default=str), max_length=24000)}\n"
    )
    parsed, resolved_provider, resolved_model, route = await _call_with_agent_system(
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

    return {
        "needs_user_input": needs_user_input,
        "blocker_category": category,
        "diagnosis_summary": _clean_text(parsed.get("diagnosis_summary", ""), max_length=800)
        or _fallback_qc_research(dossier=dossier, operator_decisions=operator_decisions)["diagnosis_summary"],
        "root_causes": _string_list(parsed.get("root_causes"), limit=8, max_length=320),
        "repair_plan": repair_plan,
        "conversational_reply": _clean_text(parsed.get("conversational_reply", ""), max_length=1200),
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
        or [str(f.get("message") or "") for f in (dossier.get("cross_file_findings") or []) if isinstance(f, dict)],
        limit=6,
        max_length=300,
    )
    if gate == "preservation":
        questions_structured = [
            {
                "id": "preservation_resolution",
                "question": "Baseline regression checks failed against the existing repository. How should the team proceed?",
                "impact": "Guides whether the specialist preserves existing baseline tests or updates the SOW scope.",
                "recommended_default": "Fix the generated patch so all existing baseline tests pass cleanly",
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
                "question": "Automated QC stopped completion after diagnosing the issue. How should the agents proceed?",
                "impact": "Controls whether the agents apply a targeted repair pass, adjust tests/scope, or keep current files for manual inspection.",
                "recommended_default": "Run a targeted multi-file agent repair focused on the diagnosed root causes",
                "options": [
                    "Run a targeted multi-file agent repair focused on the diagnosed root causes",
                    "Align SOW/tests where test assumptions conflict with the implementation, then re-verify",
                    "Simplify failing optional features to guarantee a clean compile and runnable build",
                ],
            }
        ]
    reply = (
        f"I investigated why QC stopped completion at gate `{gate}`"
        f"{f' after {attempts_run} repair attempt(s)' if attempts_run else ''}: {diagnosis}\n\n"
        "Please pick how you want me and the specialist agents to resolve this, or enter a custom instruction below."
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

    recommendation = _pkg()._agent_recommendation("AGENT-01-PM")
    provider = str(recommendation.get("provider", "gemini")).strip().lower()
    model = str(recommendation.get("model", "gemini-4-neon")).strip()
    sow_title = _clean_text(str((feature_contract or {}).get("title") or ""), max_length=180)
    prompt = (
        "You are AGENT-01-PM (Program Manager) returning to the user in PM Chat because a build "
        "was blocked by QC and needs an operator decision to move forward.\n"
        f"Recommended model: {provider}/{model}\n"
        "Present the agent research clearly (like our SOW clarification flow) with 1-3 concrete questions, "
        "each offering 2-4 specific selectable action options and a `recommended_default`.\n"
        "Return ONLY valid JSON:\n"
        "{\n"
        '  "diagnosis_summary": "plain-English summary of why QC blocked delivery",\n'
        '  "root_causes": ["file/symbol cause"],\n'
        '  "conversational_reply": "helpful PM message explaining what happened and what to choose",\n'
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
        f"Mission ID: {_clean_text(mission_id, max_length=96)} | Project: {sow_title} | Gate: {gate} | Attempts run: {attempts_run}\n"
        f"Research:\n{_clean_code(json.dumps(research or {}, ensure_ascii=True, default=str), max_length=4000)}\n"
        f"Dossier:\n{_clean_code(json.dumps(dossier, ensure_ascii=True, default=str), max_length=8000)}\n"
    )
    parsed, resolved_provider, resolved_model, _route = await _call_with_agent_system(
        recommendation=recommendation,
        prompt=prompt,
        call_context="PM QC blocker escalation",
        agent_id="AGENT-01-PM",
    )
    if not isinstance(parsed, dict):
        return _fallback_pm_qc_escalation(
            mission_id=mission_id, gate=gate, dossier=dossier, research=research, attempts_run=attempts_run
        )
    structured = _normalize_structured_qc_questions(parsed.get("questions_structured"))
    if not structured:
        return _fallback_pm_qc_escalation(
            mission_id=mission_id, gate=gate, dossier=dossier, research=research, attempts_run=attempts_run
        )
    diagnosis = _clean_text(parsed.get("diagnosis_summary", ""), max_length=600) or _clean_text(
        str((research or {}).get("diagnosis_summary") or ""), max_length=600
    )
    roots = _string_list(parsed.get("root_causes") or (research or {}).get("root_causes"), limit=6, max_length=300)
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
    normalized_pod = pod_name.strip().lower()
    audit_agent_id = _POD_AUDIT_AGENTS_BY_LOWER.get(normalized_pod, _DEFAULT_AUDIT_AGENT)
    recommendation = _pkg()._agent_recommendation(audit_agent_id)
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
        "completeness, and contract alignment against functional requirements and acceptance criteria.\n"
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

    parsed, resolved_provider, resolved_model, _route = await _call_with_agent_system(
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
            findings.append({
                "id": _clean_text(item.get("id", ""), max_length=16) or f"F{len(findings)+1:03d}",
                "severity": _clean_text(item.get("severity", "info"), max_length=16).lower(),
                "description": _clean_text(item.get("description", ""), max_length=240),
            })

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
        esc_parsed, esc_provider, esc_model, _esc_route = await _call_with_agent_system(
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
            esc_verdict = _clean_text(esc_parsed.get("verdict", verdict), max_length=8).upper()
            if esc_verdict in valid_verdicts:
                verdict = esc_verdict
            esc_findings_raw = esc_parsed.get("findings")
            if isinstance(esc_findings_raw, list):
                esc_findings: list[dict[str, Any]] = []
                for item in esc_findings_raw[:6]:
                    if not isinstance(item, dict):
                        continue
                    esc_findings.append({
                        "id": _clean_text(item.get("id", ""), max_length=16) or f"F{len(esc_findings)+1:03d}",
                        "severity": _clean_text(item.get("severity", "info"), max_length=16).lower(),
                        "description": _clean_text(item.get("description", ""), max_length=240),
                    })
                findings = esc_findings
            try:
                if esc_parsed.get("quality_score") is not None:
                    quality_score = max(0.0, min(1.0, float(esc_parsed["quality_score"])))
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


"""Delivery, fusion, and version-control artifact generators."""

from __future__ import annotations

import json
import logging
import os
from datetime import UTC, datetime
from typing import Any

from ..mission_flow import CEO_AGENT_ID
from .config import bind_prompt_asset_metadata
from .fallbacks import _fallback_vc_commit_strategy
from .text import _clean_text, _string_list

LOGGER = logging.getLogger(__name__)

# Upper bound on the number of unified LogicNodes the Grand Fusion keeps. The
# previous hard-coded ``[:20]``/``[:10]`` slices silently dropped real nodes;
# this cap is generous and configurable so large missions are not truncated.
MAX_FUSION_NODES = int(os.getenv("MAX_FUSION_NODES", "500"))


def _facade() -> Any:
    from . import generators_artifacts as mod

    return mod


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
            "passed": bool(
                metadata.get("delivery_summary") or metadata.get("generated_output")
            ),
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
    bind_prompt_asset_metadata("pm_delivery_summary.v1")
    ga = _facade()
    recommendation = ga._pkg()._agent_recommendation("AGENT-01-PM")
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
            f"Runtime QC: execution={qc_verdict or 'UNKNOWN'}, "
            f"assessment={qc_assessment_verdict or 'UNKNOWN'}"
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
        "The runtime sandbox already unpacks multi-file ## FILE bundles onto disk "
        "before running compilers and tests. "
        "Do not mark compile or test acceptance criteria as unmet when Runtime QC "
        "or Baseline Preservation already passed.\n"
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

    parsed, resolved_provider, resolved_model, _route = await ga._call_with_agent_system(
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
    _ = mission_context
    if not pod_group_standards:
        return {
            "master_logic_stream": [],
            "total_unified_nodes": 0,
            "eliminated_across_pods": 0,
            "ready_for_codegen": False,
            "source": "empty",
        }

    ga = _facade()
    bind_prompt_asset_metadata("master_logic_stream.v1")
    max_fusion_nodes = int(getattr(ga, "MAX_FUSION_NODES", MAX_FUSION_NODES))
    recommendation = ga._pkg()._ceo_recommendation()
    provider = str(recommendation.get("provider", "gemini")).strip().lower()
    model = str(recommendation.get("model", "gemini-4-neon")).strip()

    pods_summary = []
    total_input_nodes = 0
    for pod_name, standard in pod_group_standards.items():
        nodes = standard.get("canonical_logicnodes") or []
        total_input_nodes += len(nodes)
        pods_summary.append(
            {
                "pod": pod_name,
                "node_count": len(nodes),
                "nodes": [
                    {
                        "domain": n.get("domain"),
                        "concept": n.get("concept"),
                        "intent": n.get("intent"),
                    }
                    for n in nodes[:15]
                ],
            }
        )

    contract_summary = _clean_text(
        mission_contract.get("contract_summary", ""), max_length=300
    )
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
        '     "canonical_intent": "intent", "source_pods": ["podA"], '
        '"dependency_order": 1}\n'
        "  ],\n"
        '  "total_unified_nodes": 18,\n'
        '  "eliminated_across_pods": 4,\n'
        '  "ready_for_codegen": true\n'
        "}\n\n"
        "Keep master_logic_stream to 5-25 nodes. "
        "Order by dependency_order (lowest first).\n"
    )

    parsed, resolved_provider, resolved_model, _route = await ga._call_with_agent_system(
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
                if len(all_nodes) >= max_fusion_nodes:
                    break
                concept = str(node.get("concept") or "")
                domain = str(node.get("domain") or "generic")
                dedup_key = (domain, concept)
                if dedup_key not in seen_keys:
                    seen_keys.add(dedup_key)
                    all_nodes.append(
                        {
                            "node_id": f"unified-{order:03d}",
                            "domain": domain,
                            "concept": concept,
                            "canonical_intent": node.get("intent", ""),
                            "source_pods": [pod_name],
                            "dependency_order": order,
                        }
                    )
                    order += 1
            if len(all_nodes) >= max_fusion_nodes:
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
        "master_logic_stream": stream[:max_fusion_nodes],
        "total_unified_nodes": int(parsed.get("total_unified_nodes") or len(stream)),
        "eliminated_across_pods": int(parsed.get("eliminated_across_pods") or 0),
        "ready_for_codegen": bool(parsed.get("ready_for_codegen", True)),
        "source": "llm",
        "model_provider": resolved_provider,
        "model": resolved_model,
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
    ga = _facade()
    bind_prompt_asset_metadata("vc_commit_strategy.v1")
    recommendation = ga._pkg()._agent_recommendation("AGENT-07-VC")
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
        str((delivery_summary or {}).get("delivery_title") or "Mission output"),
        max_length=200,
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

    parsed, resolved_provider, resolved_model, _route = await ga._call_with_agent_system(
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

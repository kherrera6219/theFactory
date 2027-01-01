"""Execution helpers for expanded roles (Pod E, pre-build briefs, validator, post-build checks)."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
from datetime import UTC, datetime
from typing import Any

from .expanded_roles_contracts import (
    _DIALECT_EXTS,
    _STOPWORDS,
    _UNSUPPORTED_CONSTRUCT_PATTERNS,
    POD_E_ANALYST_BY_DIALECT,
    POSTBUILD_ROLE_IDS,
    PREBUILD_SPECIALTY_ROLE_IDS,
    build_architect_blueprint,
    validate_role_contract_output,
    validate_role_contract_preconditions,
)

LOGGER = logging.getLogger(__name__)


def run_pod_e_legacy_analysis(
    *,
    mission_id: str,
    dialects: list[str],
    source_code: str = "",
    file_paths: list[str] | None = None,
) -> dict[str, Any]:
    """Perform deterministic, read-only Pod E legacy discovery & traceability audit."""
    dialect_reports: list[dict[str, Any]] = []
    all_unsupported: list[str] = []
    analysts_used: list[str] = []
    for dialect in dialects:
        analyst_id = POD_E_ANALYST_BY_DIALECT.get(dialect)
        if not analyst_id:
            continue
        analysts_used.append(analyst_id)
        unsupported: list[str] = []
        for label, pat in _UNSUPPORTED_CONSTRUCT_PATTERNS.get(dialect, ()):
            if pat.search(source_code or ""):
                unsupported.append(label)
        all_unsupported.extend(f"[{dialect}] {u}" for u in unsupported)
        dialect_reports.append(
            {
                "dialect": dialect,
                "analyst_agent_id": analyst_id,
                "unsupported_constructs": unsupported,
                "original_executed": False,
                "verification_mode": "fixture_and_static_discovery_only",
                "missing_runtime_note": f"No native {dialect.upper()} compiler/runtime configured; original execution is NOT claimed verified.",
                "matched_files": [
                    str(p)
                    for p in (file_paths or [])
                    if any(str(p).lower().endswith(ext) for ext in _DIALECT_EXTS.get(dialect, ()))
                ],
            }
        )
    precheck = validate_role_contract_preconditions(
        "AGENT-61-PODE-MGR", {"source_code": source_code or file_paths}
    )
    report: dict[str, Any] = {
        "schema_version": "pod_e_legacy_analysis.v1",
        "mission_id": mission_id,
        "manager_agent_id": "AGENT-61-PODE-MGR",
        "auditor_agent_id": "AGENT-62-PODE-AUDIT",
        "analysts_used": analysts_used,
        "dialects": list(dialects),
        "read_only": True,
        "original_executed": False,
        "unsupported_constructs": all_unsupported,
        "dialect_reports": dialect_reports,
        "traceability_audit": {
            "agent_id": "AGENT-62-PODE-AUDIT",
            "status": "WARN" if all_unsupported else "PASS",
            "unexecuted_original_disclosed": True,
            "summary": (
                f"Flagged {len(all_unsupported)} unsupported legacy construct(s) across {', '.join(dialects)}."
                if all_unsupported
                else f"Inventoried {', '.join(dialects)} source cleanly; fixture parity required in target pod."
            ),
        },
        "analyzed_at": datetime.now(UTC).isoformat(),
    }
    from .pod_e_business_atlas import build_business_rule_atlas

    src_map = _legacy_source_map(source_code, file_paths)
    report["business_rule_atlas"] = build_business_rule_atlas(
        source_files=src_map, dialects=list(dialects)
    )
    report["role_contract_enforced"] = True
    report["contract_validation"] = {
        "preconditions": precheck,
        "output": validate_role_contract_output("AGENT-61-PODE-MGR", report),
    }
    return report


def _legacy_source_map(source_code: str, file_paths: list[str] | None) -> dict[str, str]:
    """Split a ``## FILE`` bundle so each business rule is credited to the file it came from."""
    if not source_code:
        return {}
    from .file_tree import parse_file_tree

    bundled = parse_file_tree(source_code)
    if bundled:
        return {str(f["path"]): str(f["content"]) for f in bundled}
    return {str((file_paths or ["legacy_source.txt"])[0]): source_code}


def _deterministic_brief_for_role(
    role_id: str,
    *,
    reason: str,
    target_language: str,
    build_tier: str,
    feature_contract: dict[str, Any] | None,
) -> dict[str, Any]:
    if role_id == "AGENT-44-ARCHITECT":
        return build_architect_blueprint(
            reason=reason,
            target_language=target_language,
            build_tier=build_tier,
            feature_contract=feature_contract,
        )
    templates: dict[str, list[str]] = {
        "AGENT-45-DATABASE": [
            "Enforce explicit primary keys, foreign keys, unique constraints, and CHECK constraints.",
            "Use parameterized queries and explicit transaction boundaries for multi-row mutations.",
            "Document indexes matching primary filter/join paths and migration rollback safety.",
        ],
        "AGENT-46-MIGRATION": [
            "Preserve observable inputs/outputs, edge cases, and error codes from the source baseline.",
            "Document replaced dependencies and rollback checkpoints before applying invasive rewrites.",
            "Keep business rules traceable to preservation tests in the target language.",
        ],
        "AGENT-48-PLATFORM": [
            "Use path-joining APIs (no hardcoded '/' or '\\\\' separators), UTF-8 I/O, and handle spaces/Unicode paths.",
            "Keep line-ending handling and case-sensitivity safe across Windows, macOS, and Linux.",
            "Mark unexecuted OS targets explicitly as unverified in release evidence.",
        ],
        "AGENT-52-ACCESSIBILITY": [
            "Ensure full keyboard navigation, visible focus states, logical tab order, and zero keyboard traps.",
            "Provide ARIA labels/roles on interactive controls and WCAG AA contrast (>=4.5:1 text, >=3:1 UI).",
        ],
        "AGENT-53-LOCALIZATION": [
            "Externalize user-facing strings; format dates, numbers, currencies, and plurals via Intl/locale APIs.",
            "Use logical CSS properties (inline-start/inline-end) to support RTL layouts cleanly.",
        ],
        "AGENT-54-NETWORK": [
            "Document allowed egress/ingress endpoints and verify graceful offline/denied-network degradation.",
            "Bind local-only services to loopback unless explicitly configured otherwise.",
        ],
        "AGENT-56-PRIVACY": [
            "Classify PII/PHI fields, minimize collection, define retention, and redact secrets/PII from logs.",
            "Never persist unredacted sensitive test values in shared telemetry or crash dumps.",
        ],
        "AGENT-57-GAME": [
            "Separate deterministic fixed-timestep simulation/state transitions from rendering and audio.",
            "Seed RNG explicitly so combat/economy/replay fixtures are reproducible across runs.",
        ],
        "AGENT-58-MOBILE": [
            "Use >=44px touch targets, safe-area insets, and clean pause/resume lifecycle state persistence.",
            "Handle permission denials and offline/interrupted sessions gracefully.",
        ],
        "AGENT-59-INTEGRATION": [
            "Use idempotency keys, bounded exponential backoff retries, timeouts, and strict payload validation.",
            "Include mock-based tests covering duplicates, timeouts, and downstream 5xx outages.",
        ],
    }
    return {
        "schema_version": "specialty_brief.v1",
        "agent_id": role_id,
        "source": "deterministic",
        "activation_reason": reason,
        "target_language": target_language,
        "build_tier": build_tier,
        "directives": templates.get(role_id, [f"Apply {role_id} standards rigorously."]),
        "generated_at": datetime.now(UTC).isoformat(),
    }


def _merge_llm_brief_response(
    rid: str,
    det: dict[str, Any],
    raw: dict[str, Any],
    used_provider: str | None,
    used_model: str | None,
) -> dict[str, Any] | None:
    raw_directives = raw.get("directives")
    directives = (
        [str(d)[:240] for d in raw_directives[:6] if str(d).strip()]
        if isinstance(raw_directives, list)
        else []
    )
    if not directives:
        return None
    merged: dict[str, Any] = {
        **det,
        "source": "llm",
        "model_provider": used_provider,
        "model": used_model,
        "directives": directives,
    }
    if rid == "AGENT-44-ARCHITECT":
        if isinstance(raw.get("components"), list) and raw["components"]:
            merged["components"] = raw["components"][:20]
        if isinstance(raw.get("contracts"), list) and raw["contracts"]:
            merged["contracts"] = raw["contracts"][:20]
        if isinstance(raw.get("dependency_order"), list) and raw["dependency_order"]:
            merged["dependency_order"] = [str(x)[:120] for x in raw["dependency_order"][:20]]
        if isinstance(raw.get("file_ownership"), dict) and raw["file_ownership"]:
            merged["file_ownership"] = {
                str(k)[:120]: [str(f)[:200] for f in v[:30]]
                for k, v in raw["file_ownership"].items()
                if isinstance(v, list)
            }
    return merged


def _build_prebuild_llm_prompt(
    rid: str,
    *,
    target_language: str,
    build_tier: str,
    reason: Any,
    contract_json: str,
    prompt: str,
) -> str:
    if rid == "AGENT-44-ARCHITECT":
        schema_hint = (
            '{"components": [{"name": "string", "responsibility": "string", "files": ["path"]}], '
            '"contracts": [{"name": "string", "owner": "string", "consumers": ["string"]}], '
            '"dependency_order": ["component_name"], '
            '"file_ownership": {"component_name": ["path"]}, '
            '"directives": ["3-5 concrete testable rules"]}'
        )
    else:
        schema_hint = '{"directives": ["3-5 concrete testable rules"]}'
    return (
        f"You are {rid}. Produce a concise pre-build engineering brief.\n"
        f"Return ONLY JSON: {schema_hint}.\n"
        f"Target language: {target_language} | Build tier: {build_tier}\n"
        f"Activation reason: {reason}\n"
        f"Contract: {contract_json}\n"
        f"Request excerpt: {str(prompt or '')[:1000]}\n"
    )


async def _invoke_prebuild_role_llm(
    *,
    rid: str,
    mission_id: str,
    det: dict[str, Any],
    precheck: dict[str, Any],
    prompt: str,
    target_language: str,
    build_tier: str,
    reason: Any,
    feature_contract: dict[str, Any] | None,
    data_classification: str | None,
) -> dict[str, Any]:
    from . import llm_delegation
    from .llm_delegation import config as llm_config
    from .llm_delegation.providers import _call_with_agent_system

    rec = dict(llm_delegation._agent_recommendation(rid))
    if data_classification:
        rec["data_classification"] = data_classification
        rec["__data_classification__"] = data_classification
    contract_json = json.dumps(
        {
            "title": (feature_contract or {}).get("title"),
            "summary": (feature_contract or {}).get("summary"),
            "reqs": (feature_contract or {}).get("functional_requirements"),
        },
        ensure_ascii=True,
        default=str,
    )[:1800]
    llm_prompt = _build_prebuild_llm_prompt(
        rid,
        target_language=target_language,
        build_tier=build_tier,
        reason=reason,
        contract_json=contract_json,
        prompt=prompt,
    )
    mtok = llm_config.current_mission_id.set(mission_id)
    ptok = llm_config.current_phase_category.set("expanded_prebuild")
    dc_var = getattr(llm_config, "current_data_classification", None)
    dctok = dc_var.set(data_classification) if (dc_var is not None and data_classification) else None
    try:
        raw, used_provider, used_model, _route = await asyncio.wait_for(
            _call_with_agent_system(
                recommendation=rec,
                prompt=llm_prompt,
                call_context=f"expanded_role {rid}",
                agent_id=rid,
            ),
            timeout=float(precheck["timeout_seconds"]),
        )
    finally:
        if dctok is not None and dc_var is not None:
            dc_var.reset(dctok)
        llm_config.current_phase_category.reset(ptok)
        llm_config.current_mission_id.reset(mtok)
    if isinstance(raw, dict):
        merged = _merge_llm_brief_response(rid, det, raw, used_provider, used_model)
        if merged is not None:
            out_check = validate_role_contract_output(rid, merged)
            if out_check["ok"]:
                return merged
    return det


async def generate_prebuild_specialty_briefs(
    *,
    mission_id: str,
    role_plan: dict[str, Any],
    prompt: str,
    target_language: str,
    build_tier: str,
    feature_contract: dict[str, Any] | None = None,
    use_llm: bool = False,
    source_code: str = "",
    budget_remaining_usd: float | None = None,
    data_classification: str | None = None,
) -> dict[str, Any]:
    """Generate compact pre-build briefs strictly for selected roles with RoleContract enforcement."""
    selected = [
        rid
        for rid in (role_plan.get("selected_roles") or [])
        if rid in PREBUILD_SPECIALTY_ROLE_IDS
    ]
    if not selected:
        return {}
    reasons = role_plan.get("activation_reasons") or {}
    available_inputs = {
        "prompt": prompt,
        "feature_contract": feature_contract,
        "source_code": source_code,
    }
    briefs: dict[str, Any] = {}

    async def _build_one(rid: str) -> tuple[str, dict[str, Any]]:
        precheck = validate_role_contract_preconditions(
            rid,
            available_inputs,
            budget_remaining_usd=budget_remaining_usd,
        )
        det = _deterministic_brief_for_role(
            rid,
            reason=str(reasons.get(rid) or "selected"),
            target_language=target_language,
            build_tier=build_tier,
            feature_contract=feature_contract,
        )
        brief = det
        if use_llm and precheck["budget_ok"] and not precheck["invalid_tools"]:
            try:
                brief = await _invoke_prebuild_role_llm(
                    rid=rid,
                    mission_id=mission_id,
                    det=det,
                    precheck=precheck,
                    prompt=prompt,
                    target_language=target_language,
                    build_tier=build_tier,
                    reason=reasons.get(rid),
                    feature_contract=feature_contract,
                    data_classification=data_classification,
                )
            except Exception as exc:  # noqa: BLE001
                LOGGER.debug("expanded role %s LLM brief fell back to deterministic: %s", rid, exc)
        brief["role_contract_enforced"] = True
        brief["contract_validation"] = {
            "preconditions": precheck,
            "output": validate_role_contract_output(rid, brief),
        }
        return rid, brief

    results = await asyncio.gather(*(_build_one(rid) for rid in selected))
    for rid, brief in results:
        briefs[rid] = brief
    return briefs


def format_expanded_briefs_for_prompt(mission_context: dict[str, Any] | None) -> str:
    """Format active expanded-role briefs for the STABLE prefix of codegen prompts."""
    if not isinstance(mission_context, dict):
        return ""
    briefs = mission_context.get("specialty_briefs")
    pod_e = mission_context.get("pod_e_analysis")
    lines: list[str] = []
    if isinstance(briefs, dict) and briefs:
        lines.append("Expanded Specialist Guidance (active roles only):")
        for rid in sorted(briefs.keys()):
            entry = briefs[rid]
            if not isinstance(entry, dict):
                continue
            directives = entry.get("directives") or []
            if directives:
                joined = "; ".join(str(d)[:180] for d in directives[:4])
                lines.append(f"- {rid}: {joined}")
            if rid == "AGENT-44-ARCHITECT" and entry.get("dependency_order"):
                order = " -> ".join(str(c)[:60] for c in (entry.get("dependency_order") or [])[:8])
                lines.append(f"  * Architecture Dependency Order: {order}")
    if isinstance(pod_e, dict) and pod_e.get("dialects"):
        unsupported = pod_e.get("unsupported_constructs") or []
        lines.append(
            f"Pod E Legacy Discovery ({', '.join(pod_e['dialects'])}; read-only, original_executed=false):"
        )
        if unsupported:
            lines.append("- Flagged constructs: " + "; ".join(str(u)[:140] for u in unsupported[:6]))
    return ("\n".join(lines) + "\n\n") if lines else ""


def compute_artifact_digest(generated_output: dict[str, Any] | None) -> str:
    """Compute a deterministic SHA-256 digest over the current artifact bundle."""
    output = generated_output if isinstance(generated_output, dict) else {}
    # Sliced builds keep a path-only manifest. Include the exact executable
    # bundle as well as inline entries, even for mixed or partially filled lists.
    files = output.get("files")
    entries = sorted(
        (str(f.get("path") or ""), str(f.get("content") or ""))
        for f in (files if isinstance(files, list) else []) if isinstance(f, dict)
    )
    payload = [
        str(output.get("filename") or ""),
        str(output.get("generated_code") or output.get("code") or ""),
        entries,
    ]
    return hashlib.sha256(json.dumps(payload, ensure_ascii=True).encode()).hexdigest()


def _iter_output_files(generated_output: dict[str, Any] | None) -> list[tuple[str, str]]:
    if not isinstance(generated_output, dict):
        return []
    raw_files = generated_output.get("files")
    if isinstance(raw_files, list) and raw_files:
        with_content = [
            (str(f.get("path") or ""), str(f.get("content") or ""))
            for f in raw_files
            if isinstance(f, dict) and str(f.get("content") or "")
        ]
        if with_content:
            return with_content
    fallback = str(generated_output.get("generated_code") or generated_output.get("code") or "")
    if fallback:
        from .file_tree import parse_file_tree  # noqa: PLC0415

        parsed = parse_file_tree(fallback)
        parsed_files = [
            (str(f.get("path") or ""), str(f.get("content") or ""))
            for f in parsed
            if isinstance(f, dict) and str(f.get("content") or "")
        ]
        if parsed_files:
            return parsed_files
        return [(str(generated_output.get("filename") or "generated"), fallback)]
    return []


def _is_test_output_path(norm: str, base: str) -> bool:
    return (
        "/tests/" in norm
        or "/test/" in norm
        or "/__tests__/" in norm
        or base.startswith("test_")
        or ".test." in base
        or ".spec." in base
        or "_test." in base
        or base.endswith(
            ("test.java", "tests.java", "test.cs", "tests.cs", "test.php", "tests.php", "test.kt", "test.scala")
        )
    )


def _split_impl_and_test_corpus(generated_output: dict[str, Any] | None) -> tuple[str, str]:
    doc_exts = (".md", ".txt", ".rst", ".adoc")
    impl_chunks: list[str] = []
    test_chunks: list[str] = []
    for f_path, f_content in _iter_output_files(generated_output):
        norm = "/" + f_path.lower().replace("\\", "/").lstrip("/")
        base = norm.rsplit("/", 1)[-1]
        if norm.endswith(doc_exts) or "/docs/" in norm or base.startswith("readme"):
            continue
        if _is_test_output_path(norm, base):
            test_chunks.append(f"{f_path}\n{f_content}")
        else:
            impl_chunks.append(f"{f_path}\n{f_content}")
    return "\n".join(impl_chunks).lower(), "\n".join(test_chunks).lower()


def _requirements(*contracts: dict[str, Any]) -> list[str]:
    """Preserve both sets of user requirements and their exact text."""
    rows: dict[str, None] = {}
    for key in ("acceptance_criteria", "functional_requirements"):
        for contract in contracts:
            values = contract.get(key)
            if isinstance(values, list):
                rows.update((v.strip(), None) for v in values if isinstance(v, str) and v.strip())
    return list(rows)


def _current_assertions(
    mission_id: str, digest: str, report: dict[str, Any],
) -> dict[str, list[tuple[str, str]]]:
    """Use executed oracle outcomes only. Never promote plans or aggregate QC."""
    results = report.get("vector_results")
    if not (
        report.get("verification_basis") == "contract_oracle"
        and report.get("mission_id") == mission_id
        and report.get("artifact_digest") == digest
        and isinstance(results, list)
        and len(results) == report.get("equivalence_vectors_total")
    ):
        return {}
    assertions: dict[str, list[tuple[str, str]]] = {}
    for result in results:
        if not isinstance(result, dict):
            return {}
        label = result.get("criterion")
        vector_id = result.get("vector_id")
        if not isinstance(label, str) or not isinstance(vector_id, str) or not vector_id.strip():
            return {}
        assertions.setdefault(label, []).append((vector_id, str(result.get("outcome"))))
    return assertions


def _runtime_confirmed(rqc: dict[str, Any], digest: str) -> bool:
    scope = str(rqc.get("verified_scope_detail") or "").strip().lower()
    assessment = rqc.get("qc_assessment")
    if isinstance(assessment, dict) and assessment.get("qc_verdict") not in (None, "PASS"):
        return False
    return (
        rqc.get("artifact_digest") == digest
        and rqc.get("passed") is True
        and rqc.get("verdict") == "PASS"
        and not rqc.get("fallback_used")
        and str(rqc.get("source") or "").strip().lower() not in {"fallback", "dry_run", "advisory"}
        and not rqc.get("external_deps_stubbed")
        and not rqc.get("dry_run")
        and not rqc.get("skipped")
        and scope not in {"", "dry_run", "static_check", "started_only", "syntax_only", "typecheck_with_external_stubs"}
    )


def _requirement_status(
    text: str, assertions: list[tuple[str, str]], *, allow_pass: bool,
    security_verdict: str, visual_verdict: str,
) -> tuple[str, list[str]]:
    lower = text.lower()
    if security_verdict == "FAIL" and any(k in lower for k in ("security", "encrypt", "secret", "auth")):
        return "failed", ["security_qc_fail"]
    if visual_verdict == "FAIL" and any(k in lower for k in ("visual", "contrast", "layout")):
        return "failed", ["visual_qc_fail"]
    failures = [f"assertion_failed:{key}" for key, outcome in assertions if outcome == "failed"]
    if failures:
        return "failed", failures
    if allow_pass and assertions and all(outcome == "passed" for _, outcome in assertions):
        return "verified", [f"assertion:{key}" for key, _ in assertions]
    return "unverified", []


def _implementation_overlap(text: str, impl_lower: str) -> float:
    # An advisory search hint for the reviewer. No verdict depends on it.
    words = set(re.findall(r"[a-z0-9_]{4,}", text.lower())).difference(_STOPWORDS)
    return sum(word in impl_lower for word in words) / len(words) if words else 0.0


def run_independent_requirement_validation(
    *,
    mission_id: str,
    generated_output: dict[str, Any] | None,
    feature_contract: dict[str, Any] | None = None,
    mission_contract: dict[str, Any] | None = None,
    runtime_qc_report: dict[str, Any] | None = None,
    security_qc_report: dict[str, Any] | None = None,
    visual_qc_report: dict[str, Any] | None = None,
    previous_validation: dict[str, Any] | None = None,
    behavioural_report: dict[str, Any] | None = None,
    build_tier: str = "full_v1",
    enforcement_enabled: bool = False,
) -> dict[str, Any]:
    """Build AGENT-60-VALIDATOR's digest-bound requirement-to-evidence matrix."""
    digest = compute_artifact_digest(generated_output)
    stale_invalidated = bool(
        isinstance(previous_validation, dict)
        and previous_validation.get("artifact_digest")
        and previous_validation.get("artifact_digest") != digest
    )

    fc = feature_contract if isinstance(feature_contract, dict) else {}
    mc = mission_contract if isinstance(mission_contract, dict) else {}
    rqc = runtime_qc_report if isinstance(runtime_qc_report, dict) else {}
    precheck = validate_role_contract_preconditions(
        "AGENT-60-VALIDATOR",
        {
            "feature_contract": fc or mc,
            "generated_output": generated_output,
            "runtime_qc_report": rqc,
        },
    )
    reqs_clean = _requirements(fc, mc)
    if not reqs_clean:
        empty_report: dict[str, Any] = {
            "schema_version": "requirement_validation_report.v1",
            "mission_id": mission_id,
            "agent_id": "AGENT-60-VALIDATOR",
            "artifact_digest": digest,
            "stale_evidence_invalidated": stale_invalidated,
            "verdict": "NOT_EXECUTED",
            "passed": False,
            "blocking": False,
            "reason": "no_acceptance_criteria_provided",
            "total_requirements": 0,
            "verified_count": 0,
            "unverified_mandatory": [],
            "matrix": [],
            "validated_at": datetime.now(UTC).isoformat(),
        }
        empty_report["role_contract_enforced"] = True
        empty_report["contract_validation"] = {
            "preconditions": precheck,
            "output": validate_role_contract_output("AGENT-60-VALIDATOR", empty_report),
        }
        return empty_report

    impl_lower, _ = _split_impl_and_test_corpus(generated_output)
    sqc_verdict = str((security_qc_report or {}).get("verdict") or "").upper()
    vqc_verdict = str((visual_qc_report or {}).get("verdict") or "").upper()

    behavioural = behavioural_report or {}
    assertions = _current_assertions(mission_id, digest, behavioural)
    allow_pass = behavioural.get("status") == "passed" and _runtime_confirmed(rqc, digest)
    matrix: list[dict[str, Any]] = []
    unverified_mandatory: list[str] = []
    for idx, req_text in enumerate(reqs_clean, start=1):
        status, evidence_sources = _requirement_status(
            req_text, assertions.get(req_text, []), allow_pass=allow_pass,
            security_verdict=sqc_verdict, visual_verdict=vqc_verdict,
        )
        if status != "verified":
            unverified_mandatory.append(req_text)
        matrix.append(
            {
                "id": f"REQ-{idx:02d}",
                "requirement": req_text,
                "status": status,
                "keyword_coverage": round(_implementation_overlap(req_text, impl_lower), 2),
                "evidence_sources": evidence_sources,
                "artifact_digest": digest,
            }
        )

    has_failed = any(row["status"] == "failed" for row in matrix)
    strict_enforced = (
        str(build_tier or "").strip().lower() == "enterprise_grade"
        or bool(enforcement_enabled)
    )
    if has_failed or (strict_enforced and bool(unverified_mandatory)):
        verdict = "FAIL"
    elif unverified_mandatory:
        verdict = "WARN"
    else:
        verdict = "PASS"
    report: dict[str, Any] = {
        "schema_version": "requirement_validation_report.v1",
        "mission_id": mission_id,
        "agent_id": "AGENT-60-VALIDATOR",
        "artifact_digest": digest,
        "stale_evidence_invalidated": stale_invalidated,
        "verdict": verdict,
        "passed": verdict == "PASS",
        "blocking": verdict == "FAIL",
        "strict_enforcement_active": strict_enforced,
        "total_requirements": len(matrix),
        "verified_count": sum(1 for row in matrix if row["status"] == "verified"),
        "unverified_mandatory": unverified_mandatory,
        "matrix": matrix,
        "validated_at": datetime.now(UTC).isoformat(),
    }
    report["role_contract_enforced"] = True
    report["contract_validation"] = {
        "preconditions": precheck,
        "output": validate_role_contract_output("AGENT-60-VALIDATOR", report),
    }
    return report


def _report_data_migration(corpus: str, digest: str) -> dict[str, Any]:
    has_tx = bool(re.search(r"\b(?:transaction|BEGIN|COMMIT|ROLLBACK|rollback)\b", corpus, re.IGNORECASE))
    has_idem = bool(re.search(r"\b(?:idempoten|upsert|ON\s+CONFLICT|dedup)\b", corpus, re.IGNORECASE))
    return {
        "schema_version": "specialty_report.v1",
        "agent_id": "AGENT-47-DATA-MIGRATION",
        "artifact_digest": digest,
        "status": "PASS" if (has_tx and has_idem) else "ADVISORY",
        "has_transaction_or_rollback": has_tx,
        "has_idempotency": has_idem,
        "checks": [
            "Transaction/rollback primitives detected." if has_tx else "Missing explicit transaction/rollback primitives.",
            "Idempotency/upsert handling detected." if has_idem else "Verify restartable import idempotency on a copied database.",
        ],
    }


def _report_performance(corpus: str, digest: str) -> dict[str, Any]:
    has_bench = bool(re.search(r"\b(?:benchmark|perf_counter|performance\.now|hrtime|p95|p99|fps|requestAnimationFrame)\b", corpus, re.IGNORECASE))
    return {
        "schema_version": "specialty_report.v1",
        "agent_id": "AGENT-49-PERFORMANCE",
        "artifact_digest": digest,
        "status": "PASS" if has_bench else "ADVISORY",
        "has_timing_or_benchmark_hooks": has_bench,
        "checks": [
            "Timing/frame-budget instrumentation detected."
            if has_bench
            else "No explicit timing/benchmark instrumentation found; run target workload benchmark before SLA sign-off.",
        ],
    }


def _collect_pod_audit_descriptions(metadata: dict[str, Any]) -> set[str]:
    seen_desc: set[str] = set()
    pod_audits = metadata.get("pod_audit_verdicts") or {}
    if not isinstance(pod_audits, dict):
        return seen_desc
    for verdict_doc in pod_audits.values():
        if not isinstance(verdict_doc, dict):
            continue
        for f in verdict_doc.get("findings") or []:
            if isinstance(f, dict) and f.get("description"):
                seen_desc.add(str(f["description"]).strip().lower())
    return seen_desc


def _report_reviewer(files: list[tuple[str, str]], metadata: dict[str, Any], digest: str) -> dict[str, Any]:
    seen_desc = _collect_pod_audit_descriptions(metadata)
    findings: list[dict[str, str]] = []
    deduped = 0
    for path, content in files:
        line_count = len(content.splitlines())
        candidates: list[tuple[str, str]] = []
        if line_count > 1200:
            candidates.append(("medium", f"{path}: oversized module ({line_count} lines > 1200)"))
        if re.search(r"\b(?:TODO|FIXME|NotImplementedError)\b", content):
            candidates.append(("medium", f"{path}: unresolved TODO/FIXME/NotImplementedError stub"))
        if re.search(r"(?m)^\s*except\s*:\s*$|catch\s*(?:\([^)]*\))?\s*\{\s*\}", content):
            candidates.append(("high", f"{path}: bare except or empty catch block swallows errors"))
        for sev, desc in candidates:
            if desc.strip().lower() in seen_desc:
                deduped += 1
                continue
            findings.append({"file": path, "severity": sev, "description": desc})
    return {
        "schema_version": "specialty_report.v1",
        "agent_id": "AGENT-50-REVIEWER",
        "artifact_digest": digest,
        "status": "NOT_EXECUTED" if not files else ("WARN" if findings else "PASS"),
        "files_inspected": len(files),
        "deduplicated_against_pod_audit_count": len(seen_desc) + deduped,
        "findings": findings[:20],
        **({"reason": "No generated files available to inspect."} if not files else {}),
    }


def _report_accessibility(files: list[tuple[str, str]], digest: str) -> dict[str, Any]:
    a11y_findings: list[dict[str, str]] = []
    ui_files_checked = 0
    for path, content in files:
        low_p = path.lower()
        if not low_p.endswith((".html", ".htm", ".jsx", ".tsx", ".css")):
            continue
        ui_files_checked += 1
        if low_p.endswith((".html", ".htm", ".jsx", ".tsx")):
            for m in re.finditer(r"<img\b(?![^>]*\balt\s*=)[^>]*>", content, re.IGNORECASE):
                a11y_findings.append({"file": path, "severity": "medium", "description": f"{path}: <img> missing alt attribute ({m.group(0)[:60]})"})
            for _m in re.finditer(r"<(?:div|span)\b(?=[^>]*\bonClick\s*=)(?![^>]*\b(?:role|tabIndex|onKeyDown)\s*=)[^>]*>", content, re.IGNORECASE):
                a11y_findings.append({"file": path, "severity": "medium", "description": f"{path}: clickable non-interactive element missing role/keyboard handler"})
        if re.search(r"outline\s*:\s*(?:none|0)\b", content, re.IGNORECASE) and ":focus-visible" not in content.lower():
            a11y_findings.append({"file": path, "severity": "low", "description": f"{path}: outline removed without :focus-visible replacement"})
    return {
        "schema_version": "specialty_report.v1",
        "agent_id": "AGENT-52-ACCESSIBILITY",
        "artifact_digest": digest,
        "status": "NOT_EXECUTED" if not files else ("WARN" if a11y_findings else "PASS"),
        "files_inspected": ui_files_checked,
        "findings": a11y_findings[:20],
        **({"reason": "No generated files available to inspect."} if not files else {}),
    }


def _report_sre(corpus: str, digest: str) -> dict[str, Any]:
    signals = (
        ("health_probes", bool(re.search(r"/(?:health|healthz|readyz|livez)\b", corpus))),
        ("graceful_shutdown", bool(re.search(r"\b(?:SIGTERM|SIGINT|lifespan|graceful)\b", corpus, re.IGNORECASE))),
        ("structured_logging", bool(re.search(r"\b(?:logging\.|LOGGER\.|pino|winston|structlog|log\.info)\b", corpus))),
        ("timeouts", bool(re.search(r"\b(?:timeout\s*=|AbortSignal\.timeout|timeout_seconds)\b", corpus, re.IGNORECASE))),
    )
    detected = [k for k, ok in signals if ok]
    missing = [k for k, ok in signals if not ok]
    return {
        "schema_version": "specialty_report.v1",
        "agent_id": "AGENT-55-SRE",
        "artifact_digest": digest,
        "status": "PASS" if len(detected) >= 3 else "ADVISORY",
        "detected_signals": detected,
        "missing_signals": missing,
        "checks": [
            f"Detected SRE signals: {', '.join(detected) or 'none'}.",
            f"Missing SRE signals: {', '.join(missing) or 'none'}.",
        ],
    }


def _report_privacy(files: list[tuple[str, str]], digest: str) -> dict[str, Any]:
    leak_pat = re.compile(
        r"\b(?:console\.log|logger\.\w+|LOGGER\.\w+|print)\s*\([^)]*\b(?:password|passwd|ssn|secret|api_key|authorization|credit_card|pii)\b",
        re.IGNORECASE,
    )
    privacy_findings = [
        {"file": path, "severity": "high", "description": f"{path}: potential PII/secret field passed to log/print statement"}
        for path, content in files
        if leak_pat.search(content)
    ]
    return {
        "schema_version": "specialty_report.v1",
        "agent_id": "AGENT-56-PRIVACY",
        "artifact_digest": digest,
        "status": "NOT_EXECUTED" if not files else ("WARN" if privacy_findings else "PASS"),
        "files_inspected": len(files),
        "findings": privacy_findings[:20],
        **({"reason": "No generated files available to inspect."} if not files else {}),
    }


def _opt_dict(metadata: dict[str, Any], key: str) -> dict[str, Any] | None:
    value = metadata.get(key)
    return value if isinstance(value, dict) else None


def run_postbuild_verification_roles(
    *,
    mission_id: str,
    role_plan: dict[str, Any],
    generated_output: dict[str, Any] | None,
    metadata: dict[str, Any],
    build_tier: str | None = None,
    enforcement_enabled: bool = False,
) -> dict[str, Any]:
    """Run selected Phase 1/3/5 post-build verification roles deterministically with RoleContract checks."""
    selected = {rid for rid in (role_plan.get("selected_roles") or []) if rid in POSTBUILD_ROLE_IDS}
    if not selected:
        return {}
    digest = compute_artifact_digest(generated_output)
    files = _iter_output_files(generated_output)
    corpus = "\n".join(content for _path, content in files)
    docs_pack = _opt_dict(metadata, "documentation_pack") or {}
    gen_paths = docs_pack.get("generated_paths") or []
    effective_tier = str(build_tier or metadata.get("build_tier") or "full_v1").strip().lower()
    available_inputs = {
        "generated_output": generated_output,
        "feature_contract": _opt_dict(metadata, "feature_contract"),
        "pod_audit_verdicts": _opt_dict(metadata, "pod_audit_verdicts"),
        "documentation_pack": docs_pack,
        "runtime_qc_report": _opt_dict(metadata, "runtime_qc_report"),
    }
    builders: dict[str, Any] = {
        "AGENT-47-DATA-MIGRATION": lambda: _report_data_migration(corpus, digest),
        "AGENT-49-PERFORMANCE": lambda: _report_performance(corpus, digest),
        "AGENT-50-REVIEWER": lambda: _report_reviewer(files, metadata, digest),
        "AGENT-51-DOCUMENTATION": lambda: {
            "schema_version": "specialty_report.v1", "agent_id": "AGENT-51-DOCUMENTATION",
            "artifact_digest": digest, "status": "PASS" if gen_paths else "WARN",
            "verified_doc_paths": list(gen_paths),
        },
        "AGENT-52-ACCESSIBILITY": lambda: _report_accessibility(files, digest),
        "AGENT-55-SRE": lambda: _report_sre(corpus, digest),
        "AGENT-56-PRIVACY": lambda: _report_privacy(files, digest),
        "AGENT-60-VALIDATOR": lambda: run_independent_requirement_validation(
            mission_id=mission_id, generated_output=generated_output,
            feature_contract=_opt_dict(metadata, "feature_contract"),
            mission_contract=_opt_dict(metadata, "mission_contract"),
            runtime_qc_report=_opt_dict(metadata, "runtime_qc_report"),
            security_qc_report=_opt_dict(metadata, "security_qc_report"),
            visual_qc_report=_opt_dict(metadata, "visual_qc_report"),
            previous_validation=_opt_dict(metadata, "requirement_validation_report"),
            behavioural_report=_opt_dict(_opt_dict(metadata, "equivalence_report") or {}, "behavioural"),
            build_tier=effective_tier,
            enforcement_enabled=enforcement_enabled,
        ),
    }
    reports: dict[str, Any] = {}
    for rid in builders:
        if rid not in selected:
            continue
        doc = builders[rid]()
        if isinstance(doc, dict) and not doc.get("role_contract_enforced"):
            doc["role_contract_enforced"] = True
            doc["contract_validation"] = {
                "preconditions": validate_role_contract_preconditions(rid, available_inputs),
                "output": validate_role_contract_output(rid, doc),
            }
        reports[rid] = doc
    return reports

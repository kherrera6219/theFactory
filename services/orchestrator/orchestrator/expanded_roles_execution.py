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
    return {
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


def _deterministic_brief_for_role(
    role_id: str,
    *,
    reason: str,
    target_language: str,
    build_tier: str,
    feature_contract: dict[str, Any] | None,
) -> dict[str, Any]:
    title = str((feature_contract or {}).get("title") or "Mission deliverable")
    templates: dict[str, list[str]] = {
        "AGENT-44-ARCHITECT": [
            f"Separate domain core, I/O adapters, and presentation/UI contracts for {title}.",
            "Define shared types/schemas in Wave 0 with explicit disjoint file ownership per slice.",
            "Keep modules cohesive (<450 lines per file) and avoid circular imports.",
        ],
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


async def generate_prebuild_specialty_briefs(
    *,
    mission_id: str,
    role_plan: dict[str, Any],
    prompt: str,
    target_language: str,
    build_tier: str,
    feature_contract: dict[str, Any] | None = None,
    use_llm: bool = False,
) -> dict[str, Any]:
    """Generate compact pre-build briefs strictly for selected roles."""
    selected = [
        rid
        for rid in (role_plan.get("selected_roles") or [])
        if rid in PREBUILD_SPECIALTY_ROLE_IDS
    ]
    if not selected:
        return {}
    reasons = role_plan.get("activation_reasons") or {}
    briefs: dict[str, Any] = {}

    async def _build_one(rid: str) -> tuple[str, dict[str, Any]]:
        det = _deterministic_brief_for_role(
            rid,
            reason=str(reasons.get(rid) or "selected"),
            target_language=target_language,
            build_tier=build_tier,
            feature_contract=feature_contract,
        )
        if not use_llm:
            return rid, det
        try:
            from . import llm_delegation
            from .llm_delegation.config import current_mission_id, current_phase_category
            from .llm_delegation.providers import _call_with_agent_system

            rec = llm_delegation._agent_recommendation(rid)
            contract_json = json.dumps(
                {
                    "title": (feature_contract or {}).get("title"),
                    "summary": (feature_contract or {}).get("summary"),
                    "reqs": (feature_contract or {}).get("functional_requirements"),
                },
                ensure_ascii=True,
                default=str,
            )[:1800]
            llm_prompt = (
                f"You are {rid}. Produce a concise pre-build engineering brief.\n"
                f"Return ONLY JSON: {{\"directives\": [\"3-5 concrete testable rules\"]}}.\n"
                f"Target language: {target_language} | Build tier: {build_tier}\n"
                f"Activation reason: {reasons.get(rid)}\n"
                f"Contract: {contract_json}\n"
                f"Request excerpt: {str(prompt or '')[:1000]}\n"
            )
            mtok = current_mission_id.set(mission_id)
            ptok = current_phase_category.set("expanded_prebuild")
            try:
                raw, used_provider, used_model, _route = await _call_with_agent_system(
                    recommendation=rec,
                    prompt=llm_prompt,
                    call_context=f"expanded_role {rid}",
                    agent_id=rid,
                )
            finally:
                current_phase_category.reset(ptok)
                current_mission_id.reset(mtok)
            if isinstance(raw, dict) and isinstance(raw.get("directives"), list) and raw["directives"]:
                return rid, {
                    **det,
                    "source": "llm",
                    "model_provider": used_provider,
                    "model": used_model,
                    "directives": [str(d)[:240] for d in raw["directives"][:6] if str(d).strip()],
                }
        except Exception as exc:  # noqa: BLE001
            LOGGER.debug("expanded role %s LLM brief fell back to deterministic: %s", rid, exc)
        return rid, det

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
    if not isinstance(generated_output, dict):
        return hashlib.sha256(b"").hexdigest()
    raw_files = generated_output.get("files")
    if isinstance(raw_files, list) and raw_files:
        norm = sorted(
            (str(f.get("path") or ""), str(f.get("content") or ""))
            for f in raw_files
            if isinstance(f, dict)
        )
        payload = json.dumps(norm, sort_keys=True, ensure_ascii=True).encode("utf-8")
    else:
        payload = str(generated_output.get("generated_code") or generated_output.get("code") or "").encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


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


def _verdict_status(verdict: str, source: str, digest_prefix: str) -> tuple[str, list[str]]:
    if verdict == "PASS":
        return "verified", [f"{source}:{digest_prefix}"]
    if verdict == "FAIL":
        return "failed", [f"{source}_fail:{digest_prefix}"]
    return "unverified", []


def _evaluate_single_requirement(
    req_text: str,
    *,
    digest_prefix: str,
    impl_lower: str,
    test_lower: str,
    rqc: dict[str, Any],
    sqc_verdict: str,
    vqc_verdict: str,
) -> tuple[str, float, list[str]]:
    req_lower = req_text.lower()
    tokens = list(dict.fromkeys(tok for tok in re.findall(r"[a-z0-9_]{4,}", req_lower) if tok not in _STOPWORDS))
    matched_impl = [tok for tok in tokens if tok in impl_lower]
    coverage = (len(matched_impl) / len(tokens)) if tokens else 0.0
    matched_test = [tok for tok in tokens if tok in test_lower]
    test_coverage = (len(matched_test) / len(tokens)) if tokens else 0.0

    rqc_passed = bool(rqc.get("passed"))
    rqc_scope_detail = str(rqc.get("verified_scope_detail") or "").strip().lower()
    rqc_stubbed = bool(rqc.get("external_deps_stubbed")) or rqc_scope_detail == "typecheck_with_external_stubs"
    rqc_real_exec = rqc_passed and rqc_scope_detail not in {
        "dry_run", "started_only", "syntax_only", "typecheck_with_external_stubs",
    } and not rqc_stubbed

    if any(k in req_lower for k in ("security", "encrypt", "secret", "auth")):
        status, ev = _verdict_status(sqc_verdict, "security_qc", digest_prefix)
        return status, coverage, ev
    if any(k in req_lower for k in ("visual", "contrast", "layout")):
        status, ev = _verdict_status(vqc_verdict, "visual_qc", digest_prefix)
        return status, coverage, ev
    if re.search(r"\b(?:test|tests|testing|soak|pytest|vitest|jest|suite|unit|integration)\b", req_lower):
        return _evaluate_test_requirement(rqc, rqc_passed, rqc_scope_detail, rqc_stubbed, test_lower, test_coverage, coverage, digest_prefix)
    if any(k in req_lower for k in ("compile", "typecheck", "tsc", "build")):
        return _evaluate_build_requirement(rqc, rqc_passed, rqc_stubbed, coverage, digest_prefix)
    return _evaluate_default_requirement(impl_lower, coverage, rqc_real_exec, rqc_stubbed, digest_prefix)


def _evaluate_test_requirement(
    rqc: dict[str, Any], rqc_passed: bool, rqc_scope_detail: str, rqc_stubbed: bool,
    test_lower: str, test_coverage: float, coverage: float, digest_prefix: str,
) -> tuple[str, float, list[str]]:
    if rqc_passed and rqc_scope_detail == "tests" and not rqc_stubbed and test_lower and test_coverage >= 0.30:
        return "verified", coverage, [f"runtime_qc_tests:{digest_prefix}", f"test_coverage({test_coverage:.0%}):{digest_prefix}"]
    if rqc and not rqc_passed:
        return "failed", coverage, [f"runtime_qc_fail:{digest_prefix}"]
    ev: list[str] = []
    if rqc_passed and rqc_scope_detail != "tests":
        ev.append(f"insufficient_scope({rqc_scope_detail or 'unknown'}):{digest_prefix}")
    if test_lower:
        ev.append(f"test_coverage({test_coverage:.0%}):{digest_prefix}")
    return "unverified", coverage, ev


def _evaluate_build_requirement(
    rqc: dict[str, Any], rqc_passed: bool, rqc_stubbed: bool, coverage: float, digest_prefix: str,
) -> tuple[str, float, list[str]]:
    if rqc_passed and not rqc_stubbed:
        return "verified", coverage, [f"runtime_qc:{digest_prefix}"]
    if rqc_stubbed:
        return "unverified", coverage, [f"typecheck_with_external_stubs:{digest_prefix}"]
    if rqc and not rqc_passed:
        return "failed", coverage, [f"runtime_qc_fail:{digest_prefix}"]
    return "unverified", coverage, []


def _evaluate_default_requirement(
    impl_lower: str, coverage: float, rqc_real_exec: bool, rqc_stubbed: bool, digest_prefix: str,
) -> tuple[str, float, list[str]]:
    if impl_lower and coverage >= 0.45 and rqc_real_exec:
        return "verified", coverage, [f"impl_coverage({coverage:.0%}):{digest_prefix}", f"runtime_qc:{digest_prefix}"]
    if impl_lower and coverage >= 0.45:
        ev = [f"impl_coverage({coverage:.0%}):{digest_prefix}"]
        if rqc_stubbed:
            ev.append(f"typecheck_with_external_stubs:{digest_prefix}")
        return "unverified", coverage, ev
    return "unverified", coverage, []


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
    reqs_raw = list(fc.get("acceptance_criteria") or mc.get("acceptance_criteria") or [])
    if not reqs_raw:
        reqs_raw = list(fc.get("functional_requirements") or mc.get("functional_requirements") or [])
    reqs_clean = [str(req or "").strip() for req in reqs_raw if str(req or "").strip()]
    if not reqs_clean:
        return {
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

    impl_lower, test_lower = _split_impl_and_test_corpus(generated_output)
    rqc = runtime_qc_report if isinstance(runtime_qc_report, dict) else {}
    sqc_verdict = str((security_qc_report or {}).get("verdict") or "").upper()
    vqc_verdict = str((visual_qc_report or {}).get("verdict") or "").upper()

    matrix: list[dict[str, Any]] = []
    unverified_mandatory: list[str] = []
    for idx, req_text in enumerate(reqs_clean, start=1):
        status, coverage, evidence_sources = _evaluate_single_requirement(
            req_text, digest_prefix=digest[:12], impl_lower=impl_lower, test_lower=test_lower,
            rqc=rqc, sqc_verdict=sqc_verdict, vqc_verdict=vqc_verdict,
        )
        if status != "verified":
            unverified_mandatory.append(req_text)
        matrix.append(
            {
                "id": f"REQ-{idx:02d}",
                "requirement": req_text[:280],
                "status": status,
                "keyword_coverage": round(coverage, 2),
                "evidence_sources": evidence_sources,
                "artifact_digest": digest,
            }
        )

    has_failed = any(row["status"] == "failed" for row in matrix)
    verdict = "FAIL" if has_failed else ("WARN" if unverified_mandatory else "PASS")
    return {
        "schema_version": "requirement_validation_report.v1",
        "mission_id": mission_id,
        "agent_id": "AGENT-60-VALIDATOR",
        "artifact_digest": digest,
        "stale_evidence_invalidated": stale_invalidated,
        "verdict": verdict,
        "passed": verdict == "PASS",
        "blocking": verdict == "FAIL",
        "total_requirements": len(matrix),
        "verified_count": sum(1 for row in matrix if row["status"] == "verified"),
        "unverified_mandatory": unverified_mandatory,
        "matrix": matrix,
        "validated_at": datetime.now(UTC).isoformat(),
    }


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
) -> dict[str, Any]:
    """Run selected Phase 1/3/5 post-build verification roles deterministically."""
    selected = {rid for rid in (role_plan.get("selected_roles") or []) if rid in POSTBUILD_ROLE_IDS}
    if not selected:
        return {}
    digest = compute_artifact_digest(generated_output)
    files = _iter_output_files(generated_output)
    corpus = "\n".join(content for _path, content in files)
    docs_pack = _opt_dict(metadata, "documentation_pack") or {}
    gen_paths = docs_pack.get("generated_paths") or []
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
        ),
    }
    return {rid: builders[rid]() for rid in builders if rid in selected}

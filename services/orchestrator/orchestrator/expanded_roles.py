"""expanded_roles.py — Deterministic activation & execution for the 43 -> 70 expanded roster.

Implements Phases 0-5 of ``docs/EXPANDED_AGENT_ROSTER_PLAN.md``:
- ``ROLE_CONTRACTS``: machine-readable contracts loaded from ``AGENT_REGISTRY``.
- ``detect_legacy_source_dialects``: deterministic read-only Pod E dialect detection
  (strictly bypassing modern C/C++/Rust/Python/TS/Go code).
- ``plan_expanded_role_activations``: zero-token deterministic router. Unselected
  roles receive NO prompt, NO tokens, and NO worker. Simple 1-file CLI/calculator
  missions activate 0 new roles.
- ``run_pod_e_legacy_analysis``: read-only legacy discovery & traceability audit
  (never claims an unexecuted original runtime was verified).
- ``generate_prebuild_specialty_briefs`` & ``format_expanded_briefs_for_prompt``:
  compact pre-build briefs injected into the STABLE prompt prefix.
- ``run_independent_requirement_validation``: digest-bound requirement-to-evidence
  matrix (``AGENT-60-VALIDATOR``) detecting missing mandatory criteria and stale
  prior artifact digests.
- ``run_postbuild_verification_roles``: bounded post-build checks for Phase 3 roles
  (``AGENT-47``, ``AGENT-49``, ``AGENT-50`` deduplicated vs pod audits, ``AGENT-51``,
  ``AGENT-55``) plus ``AGENT-60-VALIDATOR``.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
from datetime import UTC, datetime
from typing import Any

from .agent_registry import AGENT_REGISTRY, RoleContract

LOGGER = logging.getLogger(__name__)

ROLE_CONTRACTS: dict[str, RoleContract] = {
    agent.agent_id: agent.role_contract
    for agent in AGENT_REGISTRY
    if agent.role_contract is not None
}

EXPANDED_ROLE_IDS: tuple[str, ...] = tuple(
    agent.agent_id for agent in AGENT_REGISTRY if agent.index >= 44
)

PREBUILD_SPECIALTY_ROLE_IDS: tuple[str, ...] = (
    "AGENT-44-ARCHITECT",
    "AGENT-45-DATABASE",
    "AGENT-46-MIGRATION",
    "AGENT-48-PLATFORM",
    "AGENT-52-ACCESSIBILITY",
    "AGENT-53-LOCALIZATION",
    "AGENT-54-NETWORK",
    "AGENT-56-PRIVACY",
    "AGENT-57-GAME",
    "AGENT-58-MOBILE",
    "AGENT-59-INTEGRATION",
)

POSTBUILD_ROLE_IDS: tuple[str, ...] = (
    "AGENT-47-DATA-MIGRATION",
    "AGENT-49-PERFORMANCE",
    "AGENT-50-REVIEWER",
    "AGENT-51-DOCUMENTATION",
    "AGENT-52-ACCESSIBILITY",
    "AGENT-55-SRE",
    "AGENT-56-PRIVACY",
    "AGENT-60-VALIDATOR",
)

POD_E_ANALYST_BY_DIALECT: dict[str, str] = {
    "cobol": "AGENT-63-COBOL",
    "fortran": "AGENT-64-FORTRAN",
    "vb": "AGENT-65-VB",
    "pascal": "AGENT-66-PASCAL",
    "rpg": "AGENT-67-RPG",
    "assembly": "AGENT-68-ASSEMBLY",
    "ada": "AGENT-69-ADA",
    "mainframe": "AGENT-70-MAINFRAME",
}

_DIALECT_EXTS: dict[str, tuple[str, ...]] = {
    "cobol": (".cob", ".cbl", ".cpy"),
    "fortran": (".f", ".f77", ".f90", ".f95", ".for"),
    "vb": (".vb", ".bas", ".frm", ".cls", ".vba"),
    "pascal": (".pas", ".dpr", ".dfm", ".pp"),
    "rpg": (".rpg", ".rpgle", ".sqlrpgle"),
    "assembly": (".asm", ".s"),
    "ada": (".adb", ".ads"),
    "mainframe": (".jcl", ".proc", ".cics"),
}

_DIALECT_PATTERNS: dict[str, re.Pattern[str]] = {
    "cobol": re.compile(
        r"\b(?:IDENTIFICATION\s+DIVISION|PROCEDURE\s+DIVISION|WORKING-STORAGE\s+SECTION|PIC\s+[9X]+|COMP-3)\b",
        re.IGNORECASE,
    ),
    "fortran": re.compile(
        r"\b(?:IMPLICIT\s+NONE|PROGRAM\s+[A-Z0-9_]+|SUBROUTINE\s+[A-Z0-9_]+|COMMON\s*/[A-Z0-9_]+/|EQUIVALENCE\s*\()\b",
        re.IGNORECASE,
    ),
    "vb": re.compile(
        r"\b(?:Sub\s+Main\s*\(|End\s+Sub|MsgBox\s+|CreateObject\s*\(|Attribute\s+VB_Name|Dim\s+\w+\s+As\s+(?:String|Integer|Variant))\b",
        re.IGNORECASE,
    ),
    "pascal": re.compile(
        r"\b(?:unit\s+\w+\s*;|interface\s+uses|implementation\s+uses|writeln\s*\(|procedure\s+\w+\s*;\s*begin)\b",
        re.IGNORECASE,
    ),
    "rpg": re.compile(
        r"(?:\b(?:DCL-S|DCL-DS|DCL-F|BEGSR|ENDSR|CHAIN|READE|EVALR)\b|\*INLR\s*=\s*\*ON)",
        re.IGNORECASE,
    ),
    "assembly": re.compile(
        r"(?m)^\s*(?:LDA|STA|ADC|SBC|TAX|TAY|INX|INY|BNE|BEQ|JSR|RTS|MOV|JMP|PUSH|POP)\s+(?:#\$|\$|0x|[A-Z]{2,3}|[0-9])",
        re.IGNORECASE,
    ),
    "ada": re.compile(
        r"\b(?:with\s+Ada\.\w+|package\s+body\s+\w+|procedure\s+\w+\s+is|range\s+\d+\s*\.\.\s*\d+|task\s+type)\b",
        re.IGNORECASE,
    ),
    "mainframe": re.compile(
        r"(?m)(?:^//[A-Z0-9@#$]+\s+(?:JOB|EXEC|DD)\b|\bEXEC\s+CICS\b|\bDISP=\(?\w+)",
        re.IGNORECASE,
    ),
}

_UNSUPPORTED_CONSTRUCT_PATTERNS: dict[str, tuple[tuple[str, re.Pattern[str]], ...]] = {
    "cobol": (
        ("COMP-3 packed decimal", re.compile(r"\bCOMP-3\b", re.IGNORECASE)),
        ("EXEC CICS transaction block", re.compile(r"\bEXEC\s+CICS\b", re.IGNORECASE)),
        ("REDEFINES memory overlay", re.compile(r"\bREDEFINES\b", re.IGNORECASE)),
    ),
    "fortran": (
        ("EQUIVALENCE storage aliasing", re.compile(r"\bEQUIVALENCE\s*\(", re.IGNORECASE)),
        ("COMMON global block", re.compile(r"\bCOMMON\s*/", re.IGNORECASE)),
    ),
    "vb": (
        ("COM/ActiveX CreateObject", re.compile(r"\bCreateObject\s*\(", re.IGNORECASE)),
        ("On Error GoTo control flow", re.compile(r"\bOn\s+Error\s+GoTo\b", re.IGNORECASE)),
    ),
    "pascal": (
        ("VCL TForm/component binding", re.compile(r"\bTForm\d*\b|\bUses\s+Vcl\b", re.IGNORECASE)),
    ),
    "rpg": (
        ("Legacy RPG indicators (*IN)", re.compile(r"\*IN[0-9LR]{2}\b", re.IGNORECASE)),
    ),
    "assembly": (
        ("Hardware register/flag manipulation", re.compile(r"\b(?:ADC|SBC|CLC|SEC|STI|CLI)\b", re.IGNORECASE)),
    ),
    "ada": (
        ("Ada tasking / rendezvous", re.compile(r"\btask\s+(?:type|body)\b|\baccept\s+\w+", re.IGNORECASE)),
    ),
    "mainframe": (
        ("CICS transaction boundary", re.compile(r"\bEXEC\s+CICS\b", re.IGNORECASE)),
        ("JCL DD dataset binding", re.compile(r"(?m)^//[A-Z0-9@#$]+\s+DD\b", re.IGNORECASE)),
    ),
}

_SIMPLE_CALC_RE = re.compile(
    r"\b(?:single[- ]file\s+)?(?:calculator|sum_integers|hello\s+world|gcd|factorial|fibonacci\s+cli|add\s+two\s+numbers)\b",
    re.IGNORECASE,
)

_TRIGGER_REGEXES: dict[str, re.Pattern[str]] = {
    "database": re.compile(r"\b(?:sql|sqlite|postgres|postgresql|mysql|mariadb|mongodb|dynamodb|schema|table|transaction|acid|orm|prisma|sqlalchemy|migration)\b", re.IGNORECASE),
    "data_migration": re.compile(r"\b(?:etl|data\s+migration|historical\s+data|reconcil(?:e|iation)|backup\s+restore|database\s+copy|import\s+csv|bulk\s+import|rejected\s+rows)\b", re.IGNORECASE),
    "platform": re.compile(r"\b(?:cross[- ]platform|multi[- ]os|windows\s+(?:and|,)\s+(?:macos|linux)|macos\s+and\s+linux|electron|desktop\s+installer|native\s+librar(?:y|ies)|line\s+endings|portab(?:le|ility))\b", re.IGNORECASE),
    "performance": re.compile(r"\b(?:latency\s+budget|throughput|benchmark|60\s*fps|frame\s+budget|memory\s+budget|p95|p99|sub-?\d+ms|perf\s+sla)\b", re.IGNORECASE),
    "documentation": re.compile(r"\b(?:runbook|operator\s+handoff|api\s+reference|openapi|developer\s+guide|comprehensive\s+documentation|sop)\b", re.IGNORECASE),
    "sre": re.compile(r"\b(?:slo|sla|rto|rpo|high\s+availability|long[- ]running\s+service|health\s+probe|readiness\s+probe|liveness|monitoring|alerting|observability|failover|prometheus|grafana)\b", re.IGNORECASE),
    "accessibility": re.compile(r"\b(?:accessibility|a11y|wcag|aria|screen[- ]reader|keyboard\s+nav|focus\s+trap|tab\s+order|color\s+contrast)\b", re.IGNORECASE),
    "localization": re.compile(r"\b(?:i18n|l10n|localization|localisation|multi[- ]?locale|rtl|right[- ]to[- ]left|pluralization|translation\s+bundle|currency\s+format)\b", re.IGNORECASE),
    "network": re.compile(r"\b(?:distributed|air[- ]?gapped|offline[- ]first|private\s+network|egress\s+allowlist|microservice|zero[- ]trust\s+network|vpc|mesh)\b", re.IGNORECASE),
    "privacy": re.compile(r"\b(?:pii|phi|gdpr|hipaa|ccpa|personal\s+data|data\s+retention|right\s+to\s+delete|anonymi[sz]e|redaction|privacy\s+policy)\b", re.IGNORECASE),
    "game": re.compile(r"\b(?:game|tactical|strategy\s+game|arcade|rpg\s+game|hex\s+grid|turn[- ]based|platformer|shooter|puzzle\s+game|simulation\s+loop|phaser|godot|unity)\b", re.IGNORECASE),
    "mobile": re.compile(r"\b(?:mobile|ios|android|react\s+native|flutter|swiftui|jetpack\s+compose|touch\s+target|app\s+lifecycle|backgrounding)\b", re.IGNORECASE),
    "integration": re.compile(r"\b(?:webhook|third[- ]party\s+api|message\s+queue|kafka|rabbitmq|sqs|stripe|twilio|sendgrid|slack\s+api|external\s+system|idempoten(?:t|cy))\b", re.IGNORECASE),
    "migration": re.compile(r"\b(?:legacy\s+rewrite|moderniz(?:e|ation)|port(?:ing)?\s+(?:from|to)|decommission|strangler\s+fig|replace\s+legacy)\b", re.IGNORECASE),
    "architecture": re.compile(r"\b(?:architecture|multi[- ]component|multi[- ]service|plugin\s+system|monorepo|hexagonal|event[- ]driven|microservices?)\b", re.IGNORECASE),
}


def detect_legacy_source_dialects(
    *,
    source_code: str = "",
    file_paths: list[str] | None = None,
    prompt: str = "",
) -> list[str]:
    """Detect supported legacy dialects for read-only Pod E discovery.

    Strictly ignores modern C, C++, Rust, Python, JS/TS, and Go code so
    controls like C-to-Rust GCD bypass Pod E completely.
    """
    detected: list[str] = []
    paths = [str(p or "").strip().lower() for p in (file_paths or []) if str(p or "").strip()]
    code_text = str(source_code or "")
    prompt_text = str(prompt or "")

    # Never trigger Pod E purely on modern-language C-to-Rust / Go / Python mentions.
    for dialect, exts in _DIALECT_EXTS.items():
        ext_hit = any(p.endswith(ext) for p in paths for ext in exts)
        code_hit = bool(code_text and _DIALECT_PATTERNS[dialect].search(code_text))
        prompt_hit = bool(
            prompt_text
            and re.search(rf"\b{re.escape(dialect)}\b" if dialect != "vb" else r"\b(?:vb6|vba|visual\s+basic)\b", prompt_text, re.IGNORECASE)
            and re.search(r"\b(?:port|moderniz|migrat|analy[sz]|legacy|convert|rewrite|extract)\b", prompt_text, re.IGNORECASE)
        )
        # Guard against "C" or "Ada" false positives inside unrelated prose: require syntax or extension for assembly/ada/pascal/vb
        if dialect in {"assembly", "ada", "pascal"} and not (ext_hit or code_hit):
            if not re.search(r"\b(?:6502|x86\s+asm|z80|mips|ada\s+source|delphi|turbo\s+pascal)\b", prompt_text, re.IGNORECASE):
                continue
        if ext_hit or code_hit or prompt_hit:
            detected.append(dialect)

    return sorted(set(detected))


def _corpus_text(
    prompt: str,
    feature_contract: dict[str, Any] | None,
    mission_contract: dict[str, Any] | None,
) -> str:
    parts = [str(prompt or "")]
    for obj in (feature_contract, mission_contract):
        if isinstance(obj, dict):
            parts.append(
                json.dumps(
                    {
                        "title": obj.get("title"),
                        "summary": obj.get("summary") or obj.get("contract_summary"),
                        "functional_requirements": obj.get("functional_requirements"),
                        "non_functional_requirements": obj.get("non_functional_requirements"),
                        "acceptance_criteria": obj.get("acceptance_criteria"),
                        "target_versions": obj.get("target_versions"),
                    },
                    ensure_ascii=True,
                    default=str,
                )[:6000]
            )
    return "\n".join(parts)


def plan_expanded_role_activations(
    *,
    prompt: str,
    mission_type: str = "BUILD_NEW",
    build_tier: str = "full_v1",
    complexity: str = "medium",
    feature_contract: dict[str, Any] | None = None,
    mission_contract: dict[str, Any] | None = None,
    source_code: str = "",
    file_paths: list[str] | None = None,
    expanded_roster_enabled: bool = True,
    pod_e_enabled: bool = True,
) -> dict[str, Any]:
    """Deterministically plan which expanded roles (44..70) activate for a mission.

    Zero LLM tokens. Unselected roles receive no prompt, no tokens, and no worker.
    """
    mtype = str(mission_type or "BUILD_NEW").strip().upper()
    tier = str(build_tier or "full_v1").strip().lower()
    comp = str(complexity or "medium").strip().lower()

    if not expanded_roster_enabled:
        return {
            "schema_version": "expanded_role_plan.v1",
            "enabled": False,
            "selected_roles": [],
            "activation_reasons": {},
            "skipped_roles": {rid: "expanded_roster_disabled" for rid in EXPANDED_ROLE_IDS},
            "pod_e_dialects": [],
            "decided_at": datetime.now(UTC).isoformat(),
        }

    fc = feature_contract if isinstance(feature_contract, dict) else {}
    mc = mission_contract if isinstance(mission_contract, dict) else {}
    deliverables = fc.get("deliverables") or mc.get("deliverables") or []
    slices = fc.get("slices") or []
    criteria = fc.get("acceptance_criteria") or mc.get("acceptance_criteria") or []
    deliv_count = len(deliverables) if isinstance(deliverables, list) else 0
    slice_count = len(slices) if isinstance(slices, list) else 0
    criteria_count = len(criteria) if isinstance(criteria, list) else 0
    corpus = _corpus_text(prompt, fc, mc)

    is_simple_control = (
        mtype == "BUILD_NEW"
        and tier == "prototype_mvp"
        and deliv_count <= 1
        and slice_count <= 1
        and comp in {"low", "medium"}
        and bool(_SIMPLE_CALC_RE.search(prompt or "") or (not _TRIGGER_REGEXES["architecture"].search(corpus)))
    )
    if mtype == "ANALYZE_ONLY":
        selected_set: set[str] = set()
        reasons: dict[str, str] = {}
        dialects: list[str] = []
        if pod_e_enabled:
            dialects = detect_legacy_source_dialects(
                source_code=source_code, file_paths=file_paths, prompt=prompt
            )
            if dialects:
                selected_set.update({"AGENT-61-PODE-MGR", "AGENT-62-PODE-AUDIT"})
                reasons["AGENT-61-PODE-MGR"] = f"legacy_dialects_detected:{','.join(dialects)}"
                reasons["AGENT-62-PODE-AUDIT"] = f"legacy_traceability:{','.join(dialects)}"
                for d in dialects:
                    aid = POD_E_ANALYST_BY_DIALECT[d]
                    selected_set.add(aid)
                    reasons[aid] = f"legacy_dialect:{d}"
        ordered_sel = [rid for rid in EXPANDED_ROLE_IDS if rid in selected_set]
        skipped = {rid: "analyze_only_exclusion" for rid in EXPANDED_ROLE_IDS if rid not in selected_set}
        return {
            "schema_version": "expanded_role_plan.v1",
            "enabled": True,
            "selected_roles": ordered_sel,
            "activation_reasons": reasons,
            "skipped_roles": skipped,
            "pod_e_dialects": dialects,
            "decided_at": datetime.now(UTC).isoformat(),
        }

    selected: dict[str, str] = {}
    skipped: dict[str, str] = {}

    def _consider(role_id: str, condition: bool, reason: str, skip_reason: str) -> None:
        if condition and not (is_simple_control and role_id != "AGENT-46-MIGRATION"):
            selected[role_id] = reason
        else:
            skipped[role_id] = "simple_single_file_control" if is_simple_control else skip_reason

    # Phase 1 — Architecture & Independent Acceptance
    needs_architect = (
        deliv_count >= 3
        or slice_count >= 2
        or mtype in {"PORT", "IMPORT_MODERNIZE"}
        or bool(_TRIGGER_REGEXES["architecture"].search(corpus))
        or bool(_TRIGGER_REGEXES["platform"].search(corpus))
        or comp in {"high", "very_high"}
    )
    _consider(
        "AGENT-44-ARCHITECT",
        needs_architect,
        "multi_component_or_architecture_change",
        "single_component_scope",
    )
    needs_validator = (
        "AGENT-44-ARCHITECT" in selected
        or tier in {"full_v1", "enterprise_grade"}
        or mtype in {"PORT", "IMPORT_MODERNIZE"}
        or criteria_count >= 2
    )
    _consider(
        "AGENT-60-VALIDATOR",
        needs_validator,
        "independent_requirement_evidence_required",
        "single_file_prototype_excluded",
    )

    # Phase 2 — Modernization & Portability
    _consider(
        "AGENT-45-DATABASE",
        bool(_TRIGGER_REGEXES["database"].search(corpus)),
        "persistent_storage_or_schema_detected",
        "no_database_scope",
    )
    _consider(
        "AGENT-46-MIGRATION",
        mtype in {"PORT", "IMPORT_MODERNIZE"} or bool(_TRIGGER_REGEXES["migration"].search(corpus)),
        f"migration_mission:{mtype.lower()}",
        "greenfield_no_migration",
    )
    _consider(
        "AGENT-48-PLATFORM",
        bool(_TRIGGER_REGEXES["platform"].search(corpus)),
        "cross_platform_or_os_portability_detected",
        "single_runtime_target",
    )

    # Phase 3 — Data & Operational Readiness
    _consider(
        "AGENT-47-DATA-MIGRATION",
        bool(_TRIGGER_REGEXES["data_migration"].search(corpus)),
        "historical_data_migration_or_reconciliation_detected",
        "no_data_migration_scope",
    )
    _consider(
        "AGENT-49-PERFORMANCE",
        bool(_TRIGGER_REGEXES["performance"].search(corpus)),
        "explicit_performance_or_frame_budget_detected",
        "no_explicit_perf_budget",
    )
    _consider(
        "AGENT-50-REVIEWER",
        tier == "enterprise_grade" or comp in {"high", "very_high"} or deliv_count >= 4,
        "high_risk_or_cross_component_diff",
        "below_review_threshold",
    )
    _consider(
        "AGENT-51-DOCUMENTATION",
        tier == "enterprise_grade" or bool(_TRIGGER_REGEXES["documentation"].search(corpus)),
        "enterprise_or_operator_handoff_docs",
        "routine_docs_pack_sufficient",
    )
    _consider(
        "AGENT-55-SRE",
        tier == "enterprise_grade" or bool(_TRIGGER_REGEXES["sre"].search(corpus)),
        "service_reliability_or_slo_scope",
        "no_sre_service_scope",
    )

    # Phase 5 — Product & Industry Specialties
    _consider(
        "AGENT-52-ACCESSIBILITY",
        bool(_TRIGGER_REGEXES["accessibility"].search(corpus)),
        "accessibility_wcag_scope_detected",
        "no_accessibility_trigger",
    )
    _consider(
        "AGENT-53-LOCALIZATION",
        bool(_TRIGGER_REGEXES["localization"].search(corpus)),
        "multi_locale_or_rtl_scope_detected",
        "single_locale_default",
    )
    _consider(
        "AGENT-54-NETWORK",
        bool(_TRIGGER_REGEXES["network"].search(corpus)),
        "distributed_or_disconnected_network_scope",
        "no_network_boundary_trigger",
    )
    _consider(
        "AGENT-56-PRIVACY",
        bool(_TRIGGER_REGEXES["privacy"].search(corpus)),
        "personal_or_regulated_data_scope",
        "no_privacy_data_trigger",
    )
    _consider(
        "AGENT-57-GAME",
        bool(_TRIGGER_REGEXES["game"].search(corpus)),
        "interactive_game_or_simulation_scope",
        "non_game_workload",
    )
    _consider(
        "AGENT-58-MOBILE",
        bool(_TRIGGER_REGEXES["mobile"].search(corpus)),
        "mobile_target_scope_detected",
        "non_mobile_target",
    )
    _consider(
        "AGENT-59-INTEGRATION",
        bool(_TRIGGER_REGEXES["integration"].search(corpus)),
        "external_api_webhook_or_queue_scope",
        "no_external_integration_trigger",
    )

    # Phase 4 — Pod E Legacy Source Analysis (read-only discovery)
    pod_e_dialects: list[str] = []
    if pod_e_enabled:
        pod_e_dialects = detect_legacy_source_dialects(
            source_code=source_code, file_paths=file_paths, prompt=prompt
        )
    if pod_e_dialects:
        selected["AGENT-61-PODE-MGR"] = f"legacy_dialects:{','.join(pod_e_dialects)}"
        selected["AGENT-62-PODE-AUDIT"] = f"legacy_traceability:{','.join(pod_e_dialects)}"
        for dialect, aid in POD_E_ANALYST_BY_DIALECT.items():
            if dialect in pod_e_dialects:
                selected[aid] = f"legacy_dialect:{dialect}"
            else:
                skipped[aid] = f"dialect_not_present:{dialect}"
    else:
        reason = "pod_e_disabled" if not pod_e_enabled else "no_legacy_dialects_detected"
        skipped["AGENT-61-PODE-MGR"] = reason
        skipped["AGENT-62-PODE-AUDIT"] = reason
        for aid in POD_E_ANALYST_BY_DIALECT.values():
            skipped[aid] = reason

    ordered_selected = [rid for rid in EXPANDED_ROLE_IDS if rid in selected]
    return {
        "schema_version": "expanded_role_plan.v1",
        "enabled": True,
        "selected_roles": ordered_selected,
        "activation_reasons": selected,
        "skipped_roles": skipped,
        "pod_e_dialects": pod_e_dialects,
        "is_simple_control": is_simple_control,
        "decided_at": datetime.now(UTC).isoformat(),
    }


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


_STOPWORDS = frozenset(
    {
        "the", "and", "for", "with", "that", "this", "from", "into", "must", "should",
        "will", "have", "when", "then", "than", "each", "also", "only", "using", "based",
        "user", "users", "system", "app", "application", "feature", "support", "ensure",
    }
)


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
    """Build AGENT-60-VALIDATOR's digest-bound requirement-to-evidence matrix.

    A passing smoke test alone cannot certify an omitted mandatory requirement,
    and a prior report for a different artifact digest is flagged stale.
    """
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

    # Build separate searchable corpora: NEVER let README/docs satisfy code coverage,
    # and require actual test files for test-suite criteria.
    doc_exts = (".md", ".txt", ".rst", ".adoc")
    impl_chunks: list[str] = []
    test_chunks: list[str] = []
    for f_path, f_content in _iter_output_files(generated_output):
        norm = "/" + f_path.lower().replace("\\", "/").lstrip("/")
        base = norm.rsplit("/", 1)[-1]
        is_doc = norm.endswith(doc_exts) or "/docs/" in norm or base.startswith("readme")
        if is_doc:
            continue
        is_test = (
            "/tests/" in norm
            or "/test/" in norm
            or "/__tests__/" in norm
            or base.startswith("test_")
            or ".test." in base
            or ".spec." in base
            or "_test." in base
            or base.endswith(
                (
                    "test.java",
                    "tests.java",
                    "test.cs",
                    "tests.cs",
                    "test.php",
                    "tests.php",
                    "test.kt",
                    "test.scala",
                )
            )
        )
        if is_test:
            test_chunks.append(f"{f_path}\n{f_content}")
        else:
            impl_chunks.append(f"{f_path}\n{f_content}")
    impl_lower = "\n".join(impl_chunks).lower()
    test_lower = "\n".join(test_chunks).lower()

    rqc = runtime_qc_report if isinstance(runtime_qc_report, dict) else {}
    rqc_passed = bool(rqc.get("passed"))
    rqc_scope_detail = str(rqc.get("verified_scope_detail") or "").strip().lower()
    rqc_stubbed = bool(rqc.get("external_deps_stubbed")) or rqc_scope_detail == "typecheck_with_external_stubs"
    rqc_real_exec = rqc_passed and rqc_scope_detail not in {
        "dry_run", "started_only", "syntax_only", "typecheck_with_external_stubs",
    } and not rqc_stubbed
    sqc_verdict = str((security_qc_report or {}).get("verdict") or "").upper()
    vqc_verdict = str((visual_qc_report or {}).get("verdict") or "").upper()

    matrix: list[dict[str, Any]] = []
    unverified_mandatory: list[str] = []
    # Evaluate EVERY criterion (no [:20] cap).
    for idx, req_text in enumerate(reqs_clean, start=1):
        req_lower = req_text.lower()
        tokens = list(
            dict.fromkeys(
                tok for tok in re.findall(r"[a-z0-9_]{4,}", req_lower) if tok not in _STOPWORDS
            )
        )
        matched_impl = [tok for tok in tokens if tok in impl_lower]
        coverage = (len(matched_impl) / len(tokens)) if tokens else 0.0
        matched_test = [tok for tok in tokens if tok in test_lower]
        test_coverage = (len(matched_test) / len(tokens)) if tokens else 0.0

        evidence_sources: list[str] = []
        status = "unverified"
        is_security = any(k in req_lower for k in ("security", "encrypt", "secret", "auth"))
        is_visual = any(k in req_lower for k in ("visual", "contrast", "layout"))
        is_testing = bool(
            re.search(r"\b(?:test|tests|testing|soak|pytest|vitest|jest|suite|unit|integration)\b", req_lower)
        )
        is_build = any(k in req_lower for k in ("compile", "typecheck", "tsc", "build"))

        if is_security:
            if sqc_verdict == "PASS":
                evidence_sources.append(f"security_qc:{digest[:12]}")
                status = "verified"
            elif sqc_verdict == "FAIL":
                evidence_sources.append(f"security_qc_fail:{digest[:12]}")
                status = "failed"
        elif is_visual:
            if vqc_verdict == "PASS":
                evidence_sources.append(f"visual_qc:{digest[:12]}")
                status = "verified"
            elif vqc_verdict == "FAIL":
                evidence_sources.append(f"visual_qc_fail:{digest[:12]}")
                status = "failed"
        elif is_testing:
            # Browser smoke alone cannot certify a test-suite or soak criterion.
            if rqc_passed and rqc_scope_detail == "tests" and not rqc_stubbed and test_lower and test_coverage >= 0.30:
                evidence_sources.append(f"runtime_qc_tests:{digest[:12]}")
                evidence_sources.append(f"test_coverage({test_coverage:.0%}):{digest[:12]}")
                status = "verified"
            elif rqc and not rqc_passed:
                evidence_sources.append(f"runtime_qc_fail:{digest[:12]}")
                status = "failed"
            else:
                if rqc_passed and rqc_scope_detail != "tests":
                    evidence_sources.append(f"insufficient_scope({rqc_scope_detail or 'unknown'}):{digest[:12]}")
                if test_lower:
                    evidence_sources.append(f"test_coverage({test_coverage:.0%}):{digest[:12]}")
                status = "unverified"
        elif is_build:
            if rqc_passed and not rqc_stubbed:
                evidence_sources.append(f"runtime_qc:{digest[:12]}")
                status = "verified"
            elif rqc_stubbed:
                evidence_sources.append(f"typecheck_with_external_stubs:{digest[:12]}")
                status = "unverified"
            elif rqc and not rqc_passed:
                evidence_sources.append(f"runtime_qc_fail:{digest[:12]}")
                status = "failed"
            else:
                status = "unverified"
        else:
            if impl_lower and coverage >= 0.45 and rqc_real_exec:
                evidence_sources.append(f"impl_coverage({coverage:.0%}):{digest[:12]}")
                evidence_sources.append(f"runtime_qc:{digest[:12]}")
                status = "verified"
            elif impl_lower and coverage >= 0.45:
                evidence_sources.append(f"impl_coverage({coverage:.0%}):{digest[:12]}")
                if rqc_stubbed:
                    evidence_sources.append(f"typecheck_with_external_stubs:{digest[:12]}")
                status = "unverified"
            else:
                status = "unverified"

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
    if has_failed:
        verdict = "FAIL"
    elif unverified_mandatory:
        verdict = "WARN"
    else:
        verdict = "PASS"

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


def run_postbuild_verification_roles(
    *,
    mission_id: str,
    role_plan: dict[str, Any],
    generated_output: dict[str, Any] | None,
    metadata: dict[str, Any],
) -> dict[str, Any]:
    """Run selected Phase 1/3/5 post-build verification roles deterministically."""
    selected = [
        rid for rid in (role_plan.get("selected_roles") or []) if rid in POSTBUILD_ROLE_IDS
    ]
    if not selected:
        return {}
    reports: dict[str, Any] = {}
    digest = compute_artifact_digest(generated_output)
    files = _iter_output_files(generated_output)
    corpus = "\n".join(content for _path, content in files)

    if "AGENT-47-DATA-MIGRATION" in selected:
        has_tx = bool(re.search(r"\b(?:transaction|BEGIN|COMMIT|ROLLBACK|rollback)\b", corpus, re.IGNORECASE))
        has_idem = bool(re.search(r"\b(?:idempoten|upsert|ON\s+CONFLICT|dedup)\b", corpus, re.IGNORECASE))
        checks = [
            "Transaction/rollback primitives detected." if has_tx else "Missing explicit transaction/rollback primitives.",
            "Idempotency/upsert handling detected." if has_idem else "Verify restartable import idempotency on a copied database.",
        ]
        reports["AGENT-47-DATA-MIGRATION"] = {
            "schema_version": "specialty_report.v1",
            "agent_id": "AGENT-47-DATA-MIGRATION",
            "artifact_digest": digest,
            "status": "PASS" if (has_tx and has_idem) else "ADVISORY",
            "has_transaction_or_rollback": has_tx,
            "has_idempotency": has_idem,
            "checks": checks,
        }
    if "AGENT-49-PERFORMANCE" in selected:
        has_bench = bool(re.search(r"\b(?:benchmark|perf_counter|performance\.now|hrtime|p95|p99|fps|requestAnimationFrame)\b", corpus, re.IGNORECASE))
        reports["AGENT-49-PERFORMANCE"] = {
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
    if "AGENT-50-REVIEWER" in selected:
        seen_desc: set[str] = set()
        pod_audits = metadata.get("pod_audit_verdicts") or {}
        if isinstance(pod_audits, dict):
            for verdict_doc in pod_audits.values():
                if isinstance(verdict_doc, dict):
                    for f in verdict_doc.get("findings") or []:
                        if isinstance(f, dict) and f.get("description"):
                            seen_desc.add(str(f["description"]).strip().lower())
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
        reports["AGENT-50-REVIEWER"] = {
            "schema_version": "specialty_report.v1",
            "agent_id": "AGENT-50-REVIEWER",
            "artifact_digest": digest,
            "status": "NOT_EXECUTED" if not files else ("WARN" if findings else "PASS"),
            "files_inspected": len(files),
            "deduplicated_against_pod_audit_count": len(seen_desc) + deduped,
            "findings": findings[:20],
            **({"reason": "No generated files available to inspect."} if not files else {}),
        }
    if "AGENT-51-DOCUMENTATION" in selected:
        docs_pack = metadata.get("documentation_pack") if isinstance(metadata.get("documentation_pack"), dict) else {}
        gen_paths = docs_pack.get("generated_paths") or []
        reports["AGENT-51-DOCUMENTATION"] = {
            "schema_version": "specialty_report.v1",
            "agent_id": "AGENT-51-DOCUMENTATION",
            "artifact_digest": digest,
            "status": "PASS" if gen_paths else "WARN",
            "verified_doc_paths": list(gen_paths),
        }
    if "AGENT-52-ACCESSIBILITY" in selected:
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
        reports["AGENT-52-ACCESSIBILITY"] = {
            "schema_version": "specialty_report.v1",
            "agent_id": "AGENT-52-ACCESSIBILITY",
            "artifact_digest": digest,
            "status": "NOT_EXECUTED" if not files else ("WARN" if a11y_findings else "PASS"),
            "files_inspected": ui_files_checked,
            "findings": a11y_findings[:20],
            **({"reason": "No generated files available to inspect."} if not files else {}),
        }
    if "AGENT-55-SRE" in selected:
        has_health = bool(re.search(r"/(?:health|healthz|readyz|livez)\b", corpus))
        has_shutdown = bool(re.search(r"\b(?:SIGTERM|SIGINT|lifespan|graceful)\b", corpus, re.IGNORECASE))
        has_logging = bool(re.search(r"\b(?:logging\.|LOGGER\.|pino|winston|structlog|log\.info)\b", corpus))
        has_timeout = bool(re.search(r"\b(?:timeout\s*=|AbortSignal\.timeout|timeout_seconds)\b", corpus, re.IGNORECASE))
        detected = [k for k, ok in (("health_probes", has_health), ("graceful_shutdown", has_shutdown), ("structured_logging", has_logging), ("timeouts", has_timeout)) if ok]
        missing = [k for k, ok in (("health_probes", has_health), ("graceful_shutdown", has_shutdown), ("structured_logging", has_logging), ("timeouts", has_timeout)) if not ok]
        reports["AGENT-55-SRE"] = {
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
    if "AGENT-56-PRIVACY" in selected:
        leak_pat = re.compile(
            r"\b(?:console\.log|logger\.\w+|LOGGER\.\w+|print)\s*\([^)]*\b(?:password|passwd|ssn|secret|api_key|authorization|credit_card|pii)\b",
            re.IGNORECASE,
        )
        privacy_findings: list[dict[str, str]] = []
        for path, content in files:
            if leak_pat.search(content):
                privacy_findings.append(
                    {
                        "file": path,
                        "severity": "high",
                        "description": f"{path}: potential PII/secret field passed to log/print statement",
                    }
                )
        reports["AGENT-56-PRIVACY"] = {
            "schema_version": "specialty_report.v1",
            "agent_id": "AGENT-56-PRIVACY",
            "artifact_digest": digest,
            "status": "NOT_EXECUTED" if not files else ("WARN" if privacy_findings else "PASS"),
            "files_inspected": len(files),
            "findings": privacy_findings[:20],
            **({"reason": "No generated files available to inspect."} if not files else {}),
        }
    if "AGENT-60-VALIDATOR" in selected:
        reports["AGENT-60-VALIDATOR"] = run_independent_requirement_validation(
            mission_id=mission_id,
            generated_output=generated_output,
            feature_contract=metadata.get("feature_contract") if isinstance(metadata.get("feature_contract"), dict) else None,
            mission_contract=metadata.get("mission_contract") if isinstance(metadata.get("mission_contract"), dict) else None,
            runtime_qc_report=metadata.get("runtime_qc_report") if isinstance(metadata.get("runtime_qc_report"), dict) else None,
            security_qc_report=metadata.get("security_qc_report") if isinstance(metadata.get("security_qc_report"), dict) else None,
            visual_qc_report=metadata.get("visual_qc_report") if isinstance(metadata.get("visual_qc_report"), dict) else None,
            previous_validation=metadata.get("requirement_validation_report") if isinstance(metadata.get("requirement_validation_report"), dict) else None,
        )
    return reports


__all__ = [
    "EXPANDED_ROLE_IDS",
    "POD_E_ANALYST_BY_DIALECT",
    "POSTBUILD_ROLE_IDS",
    "PREBUILD_SPECIALTY_ROLE_IDS",
    "ROLE_CONTRACTS",
    "compute_artifact_digest",
    "detect_legacy_source_dialects",
    "format_expanded_briefs_for_prompt",
    "generate_prebuild_specialty_briefs",
    "plan_expanded_role_activations",
    "run_independent_requirement_validation",
    "run_pod_e_legacy_analysis",
    "run_postbuild_verification_roles",
]

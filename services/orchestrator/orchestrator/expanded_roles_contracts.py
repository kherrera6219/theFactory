"""Role contracts, dialect detection patterns, and trigger regexes for ``expanded_roles``."""

from __future__ import annotations

import json
import re
from typing import Any

from .agent_registry import AGENT_REGISTRY, RoleContract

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

_STOPWORDS = frozenset(
    {
        "the", "and", "for", "with", "that", "this", "from", "into", "must", "should",
        "will", "have", "when", "then", "than", "each", "also", "only", "using", "based",
        "user", "users", "system", "app", "application", "feature", "support", "ensure",
    }
)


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

    for dialect, exts in _DIALECT_EXTS.items():
        ext_hit = any(p.endswith(ext) for p in paths for ext in exts)
        code_hit = bool(code_text and _DIALECT_PATTERNS[dialect].search(code_text))
        prompt_hit = bool(
            prompt_text
            and re.search(rf"\b{re.escape(dialect)}\b" if dialect != "vb" else r"\b(?:vb6|vba|visual\s+basic)\b", prompt_text, re.IGNORECASE)
            and re.search(r"\b(?:port|moderniz|migrat|analy[sz]|legacy|convert|rewrite|extract)\b", prompt_text, re.IGNORECASE)
        )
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

"""security_engineering.py — Pre-Build Security/Crypto Architecture & Bug Audit (AGENT-05-SECURITY).

Extends ``AGENT-05-SECURITY`` from a delivery-only reviewer into a two-stage
security & cryptography engineering authority:
1. Pre-build ``security_architecture_spec``: threat model, auth/RBAC, vetted
   cryptography & password-hashing primitives, OWASP input validation rules —
   injected directly into specialist planning & codegen.
2. Pre-delivery ``security_qc_report``: deterministic static/crypto
   vulnerability scanner merged with ``AGENT-05-SECURITY`` code review, driving
   a bounded 1-pass security bug repair loop (with functional-QC rollback).
"""

from __future__ import annotations

import json
import logging
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

LOGGER = logging.getLogger(__name__)

SECURITY_SPEC_SCHEMA_VERSION = "security_architecture_spec.v1"
SECURITY_QC_SCHEMA_VERSION = "security_qc_report.v1"

_NON_SECURITY_MISSION_TYPES = frozenset({"ANALYZE_ONLY", "RUN_QC", "ARCHITECTURE_DOCS", "SELF_ANALYZE"})

_SECURITY_TOPIC_RE = re.compile(
    r"\b(auth|authentication|authorization|login|signup|password|session|jwt|"
    r"oauth|oidc|rbac|mfa|encrypt|encryption|decrypt|crypto|cryptography|cipher|"
    r"aes|rsa|ecdsa|hmac|hash|hashing|secret|api\s*key|token|payment|stripe|"
    r"billing|invoice|database|sql|postgres|sqlite|api|endpoint|webhook|upload|"
    r"pii|hipaa|pci|gdpr|tls|ssl|vault|security)\b",
    re.IGNORECASE,
)

_TEST_FILE_RE = re.compile(
    r"(?:^|/)(?:tests?|__tests__|spec)/(?:.*)|(?:^|/)(?:test_[^/]+|[^/]+\.(?:test|spec)\.[^/]+)$",
    re.IGNORECASE,
)

# Deterministic security & cryptography static vulnerability rules.
_STATIC_RULES: tuple[tuple[str, str, re.Pattern[str], str, str, bool], ...] = (
    (
        "CRYPTO-PRIVATE-KEY",
        "CRITICAL",
        re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA |ENCRYPTED )?PRIVATE KEY-----"),
        "Hardcoded private key material found in source.",
        "Remove the key immediately and load it from a vault or environment variable at runtime.",
        True,  # check even in test files
    ),
    (
        "SECRET-HARDCODED-LIVE",
        "CRITICAL",
        re.compile(
            r"""\b(?:sk_live_[A-Za-z0-9]{16,}|AKIA[0-9A-Z]{16}|"""
            r"""(?:JWT_SECRET|SECRET_KEY|API_SECRET|PRIVATE_KEY|ENCRYPTION_KEY)\s*[:=]\s*["'][A-Za-z0-9+/=_\-!@#$%^&*]{12,}["'])"""
        ),
        "Potential hardcoded live secret or encryption/signing key.",
        "Read secrets from environment variables or a secret manager; fail closed if unset.",
        False,
    ),
    (
        "TLS-VERIFY-DISABLED",
        "CRITICAL",
        re.compile(r"\bverify\s*=\s*False\b|\brejectUnauthorized\s*:\s*false\b|InsecureSkipVerify\s*:\s*true"),
        "TLS certificate verification is disabled.",
        "Enable strict TLS certificate verification and configure custom CA bundles if needed.",
        False,
    ),
    (
        "CRYPTO-ECB-MODE",
        "CRITICAL",
        re.compile(r"\bMODE_ECB\b|\baes-(?:128|192|256)-ecb\b", re.IGNORECASE),
        "Insecure AES-ECB cipher mode detected (leaks plaintext block structure).",
        "Use authenticated encryption: AES-256-GCM or ChaCha20-Poly1305 with a unique CSPRNG nonce.",
        False,
    ),
    (
        "CRYPTO-WEAK-PASSWORD-HASH",
        "HIGH",
        re.compile(
            r"(?i)(?:password|passwd|pwd|credential|auth).{0,80}(?:md5|sha1)\b|"
            r"(?:md5|sha1)\b.{0,80}(?:password|passwd|pwd|credential)"
        ),
        "Weak hash algorithm (MD5/SHA1) used near password or credential handling.",
        "Use Argon2id, scrypt, or high-iteration PBKDF2-HMAC-SHA256 with per-user CSPRNG salt.",
        False,
    ),
    (
        "CRYPTO-INSECURE-RANDOM",
        "HIGH",
        re.compile(
            r"(?i)(?:token|secret|nonce|salt|key|otp|session|csrf|password).{0,80}Math\.random\s*\(|"
            r"Math\.random\s*\(.{0,80}(?:token|secret|nonce|salt|key|otp|session|csrf)"
        ),
        "Math.random() is not cryptographically secure for tokens, keys, salts, or nonces.",
        "Use crypto.randomBytes()/crypto.randomUUID() (Node), crypto.getRandomValues() (Browser), or secrets (Python).",
        False,
    ),
    (
        "INJ-SQL-CONCAT",
        "HIGH",
        re.compile(
            r"""(?i)(?:f["'][^"'\n]*\b(?:SELECT|INSERT|UPDATE|DELETE)\b[^"'\n]*\{|"""
            r"""\b(?:SELECT|INSERT|UPDATE|DELETE)\b[^\n;]{0,120}(?:\+\s*[A-Za-z_][A-Za-z0-9_.]*|\.format\())"""
        ),
        "Dynamic SQL query construction via string formatting or concatenation.",
        "Use parameterized queries / prepared statements with bound parameters.",
        False,
    ),
    (
        "INJ-SHELL-EXEC",
        "HIGH",
        re.compile(r"\bsubprocess\.(?:run|Popen|call|check_output)\s*\([^)]*shell\s*=\s*True|\bexec\s*\(\s*[A-Za-z_]"),
        "Potential command or code injection via shell=True or dynamic exec().",
        "Pass an argument list with shell=False and avoid dynamic exec()/eval().",
        False,
    ),
    (
        "XSS-UNSAFE-HTML",
        "HIGH",
        re.compile(r"\.innerHTML\s*=|\bdangerouslySetInnerHTML\b|\bdocument\.write\s*\("),
        "Unsafe HTML injection sink detected (XSS risk if given untrusted input).",
        "Use textContent/DOM APIs or sanitize strictly with an allowlist sanitizer like DOMPurify.",
        False,
    ),
    (
        "CODE-EVAL",
        "HIGH",
        re.compile(r"(?<![A-Za-z0-9_.])eval\s*\("),
        "Dynamic eval() execution detected.",
        "Replace eval() with safe parsing (JSON.parse / ast.literal_eval) or explicit dispatch tables.",
        False,
    ),
)


def _extract_files_from_bundle_text(generated_output: dict[str, Any]) -> dict[str, str]:
    files_map: dict[str, str] = {}
    bundle = str(generated_output.get("generated_code") or generated_output.get("code") or "")
    if not bundle:
        return files_map
    parts = list(re.finditer(r"(?m)^##\s*FILE\s+([^\r\n]+)$", bundle))
    if not parts:
        fn = str(generated_output.get("filename") or "main").strip().replace("\\", "/").lstrip("/")
        files_map[fn] = bundle
        return files_map
    for idx, m in enumerate(parts):
        path = str(m.group(1)).strip().replace("\\", "/").lstrip("/")
        start = m.end()
        end = parts[idx + 1].start() if idx + 1 < len(parts) else len(bundle)
        if path and ".." not in Path(path).parts:
            files_map[path] = bundle[start:end].lstrip("\r\n")
    return files_map


def _extract_bundle_files(generated_output: dict[str, Any] | None) -> dict[str, str]:
    files_map: dict[str, str] = {}
    if not isinstance(generated_output, dict):
        return files_map
    raw_files = generated_output.get("files")
    if isinstance(raw_files, list):
        for item in raw_files:
            if isinstance(item, dict):
                path = str(item.get("path") or "").strip().replace("\\", "/").lstrip("/")
                if path and ".." not in Path(path).parts:
                    files_map[path] = str(item.get("content") or "")
    if files_map:
        return files_map
    return _extract_files_from_bundle_text(generated_output)


def detect_security_scope(
    *,
    prompt: str,
    target_language: str,
    build_tier: str,
    mission_type: str = "BUILD_NEW",
    feature_contract: dict[str, Any] | None = None,
    standards_dossier: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Detect whether AGENT-05-SECURITY should produce a pre-build spec & run repair-gated audit."""
    mtype = str(mission_type or "BUILD_NEW").strip().upper()
    if mtype in _NON_SECURITY_MISSION_TYPES:
        return {"needs_security_spec": False, "needs_crypto_controls": False, "build_tier": build_tier}

    corpus = str(prompt or "")
    if isinstance(feature_contract, dict):
        corpus += "\n" + json.dumps(
            {
                "summary": feature_contract.get("summary"),
                "reqs": feature_contract.get("functional_requirements"),
                "nfr": feature_contract.get("non_functional_requirements"),
            },
            ensure_ascii=True,
        )[:2500]
    if isinstance(standards_dossier, dict):
        corpus += "\n" + " ".join(str(d) for d in (standards_dossier.get("domains") or []))

    topic_match = bool(_SECURITY_TOPIC_RE.search(corpus))
    needs_crypto = bool(
        re.search(
            r"\b(password|auth|login|encrypt|decrypt|crypto|jwt|oauth|secret|token|payment|hipaa|pci|pii)\b",
            corpus,
            re.IGNORECASE,
        )
    )
    needs_spec = (
        build_tier in {"full_v1", "enterprise_grade"}
        or mtype == "SECURITY_HARDEN"
        or topic_match
    )
    return {
        "needs_security_spec": needs_spec,
        "needs_crypto_controls": needs_crypto or build_tier == "enterprise_grade",
        "target_language": target_language,
        "build_tier": build_tier,
    }


def _fallback_security_spec(
    *,
    mission_id: str,
    scope: dict[str, Any],
    standards_dossier: dict[str, Any] | None = None,
) -> dict[str, Any]:
    build_tier = str(scope.get("build_tier") or "full_v1")
    standards_ids = [
        str(s.get("id"))
        for s in ((standards_dossier or {}).get("standards") or [])
        if isinstance(s, dict) and s.get("id")
    ]
    return {
        "schema_version": SECURITY_SPEC_SCHEMA_VERSION,
        "mission_id": mission_id,
        "agent_id": "AGENT-05-SECURITY",
        "source": "fallback",
        "build_tier": build_tier,
        "threat_model_summary": (
            "Protect inputs, credentials, secrets, data at rest/in transit, and privilege "
            "boundaries against OWASP Top 10 injection, broken auth, cryptographic misuse, "
            "and secret leakage."
        ),
        "auth_and_access_control": (
            "Fail-closed authentication and explicit authorization checks on every protected "
            "route/action. Use constant-time comparisons for secrets and least-privilege roles."
        ),
        "cryptography_and_hashing": (
            "Use vetted primitives only: Argon2id/scrypt/PBKDF2-HMAC-SHA256 for passwords; "
            "AES-256-GCM or ChaCha20-Poly1305 with unique OS CSPRNG nonces for encryption; "
            "HMAC-SHA256 for signatures; secrets/crypto.randomBytes for tokens. FORBID MD5/SHA1 "
            "for passwords, AES-ECB mode, Math.random() for secrets, and hardcoded keys."
        ),
        "input_validation_and_owasp": (
            "Use parameterized SQL queries, strict schema validation at boundaries, safe DOM "
            "text APIs (no unsafe innerHTML/eval/shell=True), strict TLS verification, and "
            "sanitized error responses with zero secret/PII leakage."
        ),
        "security_acceptance_criteria": [
            "Zero hardcoded private keys, API secrets, or encryption keys in source code",
            "Zero weak password hashes (MD5/SHA1), ECB ciphers, or Math.random() security tokens",
            "Zero SQL string concatenation, unsafe shell=True/eval, or disabled TLS verification",
            *(
                [f"Aligned with researched standards: {', '.join(standards_ids[:5])}"]
                if standards_ids
                else []
            ),
        ],
        "generated_at": datetime.now(UTC).isoformat(),
    }


async def generate_security_architecture_spec(
    *,
    mission_id: str,
    prompt: str,
    target_language: str,
    build_tier: str = "full_v1",
    mission_type: str = "BUILD_NEW",
    standards_dossier: dict[str, Any] | None = None,
    feature_contract: dict[str, Any] | None = None,
    mission_contract: dict[str, Any] | None = None,
    scope: dict[str, Any] | None = None,
    settings: Any = None,
) -> dict[str, Any]:
    """Generate a pre-build Security & Cryptography Architecture Spec via AGENT-05-SECURITY."""
    resolved_scope = scope or detect_security_scope(
        prompt=prompt,
        target_language=target_language,
        build_tier=build_tier,
        mission_type=mission_type,
        feature_contract=feature_contract,
        standards_dossier=standards_dossier,
    )
    fallback = _fallback_security_spec(
        mission_id=mission_id,
        scope=resolved_scope,
        standards_dossier=standards_dossier,
    )
    try:
        from . import llm_delegation
        from .llm_delegation.config import current_mission_id
        from .llm_delegation.providers import _call_with_agent_system

        rec = llm_delegation._agent_recommendation("AGENT-05-SECURITY")
        provider = str(rec.get("provider") or "gemini")
        model = str(rec.get("model") or "gemini-4-carbon")
        standards_excerpt = json.dumps(
            (standards_dossier or {}).get("mandatory_controls") or [],
            ensure_ascii=True,
        )[:1500]
        contract_summary = str((mission_contract or {}).get("contract_summary") or "")[:600]
        kl_context = ""
        if settings is not None:
            import asyncio

            from .knowledge_lake import query_agent_context

            kl_context = await asyncio.to_thread(
                query_agent_context,
                settings=settings,
                language=target_language,
                query=f"security crypto {prompt[:160]}",
                categories=["security_spec", "qc_repair_lesson", "standards"],
            )
            if kl_context:
                from .tools_types import wrap_untrusted_content

                kl_context = wrap_untrusted_content(
                    kl_context[:4000],
                    source="knowledge_lake",
                    kind="knowledge_context",
                )
        llm_prompt = (
            (f"Knowledge Lake security lessons:\n{kl_context}\n\n" if kl_context else "")
            + "You are AGENT-05-SECURITY, Principal Security & Cryptography Architect.\n"
            "Design the pre-build security, auth, and encryption architecture BEFORE code is written.\n"
            "Return ONLY a JSON object with keys:\n"
            "  threat_model_summary (string),\n"
            "  auth_and_access_control (string),\n"
            "  cryptography_and_hashing (string),\n"
            "  input_validation_and_owasp (string),\n"
            "  security_acceptance_criteria (array of strings).\n\n"
            f"Build tier: {build_tier}\n"
            f"Target language: {target_language}\n"
            f"User request: {str(prompt or '')[:1400]}\n"
            f"Contract summary: {contract_summary}\n"
            f"Researched standards controls: {standards_excerpt}\n"
        )
        token = current_mission_id.set(mission_id)
        try:
            raw, used_provider, used_model, _route = await _call_with_agent_system(
                recommendation=rec,
                prompt=llm_prompt,
                call_context="security security_architecture_spec",
                agent_id="AGENT-05-SECURITY",
            )
        finally:
            current_mission_id.reset(token)
        if isinstance(raw, dict) and (
            raw.get("cryptography_and_hashing") or raw.get("threat_model_summary")
        ):
            return {
                **fallback,
                **{
                    k: v
                    for k, v in raw.items()
                    if not str(k).startswith("__") and v is not None
                },
                "schema_version": SECURITY_SPEC_SCHEMA_VERSION,
                "mission_id": mission_id,
                "agent_id": "AGENT-05-SECURITY",
                "source": "llm",
                "model_provider": used_provider or provider,
                "model": used_model or model,
                "generated_at": datetime.now(UTC).isoformat(),
            }
    except Exception as exc:
        LOGGER.warning("AGENT-05-SECURITY spec fallback for %s: %s", mission_id, exc)
    return fallback


def format_security_spec_for_prompt(spec: dict[str, Any] | None) -> str:
    """Format compact Security & Cryptography directives for specialist prompts."""
    if not isinstance(spec, dict) or not spec:
        return ""
    lines = ["Security & Cryptography Architecture Spec (AGENT-05-SECURITY — REQUIRED):"]
    for label, key in (
        ("Threat Model", "threat_model_summary"),
        ("Auth & Access Control", "auth_and_access_control"),
        ("Cryptography & Hashing", "cryptography_and_hashing"),
        ("Input Validation & OWASP", "input_validation_and_owasp"),
    ):
        val = spec.get(key)
        if val:
            lines.append(f"- {label}: {str(val)[:420]}")
    criteria = spec.get("security_acceptance_criteria")
    if isinstance(criteria, list) and criteria:
        lines.append("- Security Acceptance Criteria: " + "; ".join(str(c)[:160] for c in criteria[:6]))
    return "\n".join(lines) + "\n\n"


_SECRET_RULE_IDS = frozenset({"CRYPTO-PRIVATE-KEY", "SECRET-HARDCODED-LIVE"})
_HASH_COMMENT_EXTS = (".py", ".rb", ".sh", ".bash", ".zsh", ".r", ".yaml", ".yml", ".toml")
_SLASH_COMMENT_EXTS = (
    ".js", ".mjs", ".cjs", ".jsx", ".ts", ".mts", ".cts", ".tsx",
    ".go", ".rs", ".java", ".kt", ".kts", ".scala", ".c", ".h",
    ".cc", ".hh", ".cpp", ".hpp", ".cs", ".php", ".zig", ".css", ".scss",
)


# A marker only opens a comment at the start of a line, after whitespace or after
# punctuation. This leaves URLs, escaped slashes and globs alone. An unclosed block
# comment does not match.
_SLASH_COMMENT_RE = re.compile(r"(?:^|(?<=[\s;,(){}]))(?://[^\n]*|/\*.*?\*/)", re.MULTILINE | re.DOTALL)
_HASH_COMMENT_RE = re.compile(r"(?:^|(?<=\s))#[^\n]*", re.MULTILINE)
# Text that may end a string, a template expression or JSX text, so code can follow it.
_SLASH_AMBIGUOUS_RE = re.compile(r"\$\{|</")
_HASH_AMBIGUOUS_RE = re.compile(r"\"{3}|'{3}")


def _strip_code_comments(content: str, rel_path: str) -> str:
    """Blank source comments, keeping every newline and character position.

    This is not a parser, so it fails safe: text that might be code is kept and scanned.
    A comment is kept when a quote precedes it on its line, because an apostrophe in JSX
    text or a quote in a regex literal cannot be told apart from a string. It is also kept
    inside a template literal and when it holds text that could end a string.
    """
    lower = rel_path.lower()
    if lower.endswith(_SLASH_COMMENT_EXTS):
        comment_re, ambiguous_re = _SLASH_COMMENT_RE, _SLASH_AMBIGUOUS_RE
    elif lower.endswith(_HASH_COMMENT_EXTS):
        comment_re, ambiguous_re = _HASH_COMMENT_RE, _HASH_AMBIGUOUS_RE
    else:
        return content
    out: list[str] = []
    pos = 0
    in_template = False
    for match in comment_re.finditer(content):
        code = content[pos : match.start()]
        out.append(code)
        in_template ^= code.count("`") % 2 == 1
        comment = match.group(0)
        line_prefix = content[content.rfind("\n", 0, match.start()) + 1 : match.start()]
        if in_template or any(q in line_prefix for q in "'\"`") or ambiguous_re.search(comment):
            out.append(comment)
            in_template ^= comment.count("`") % 2 == 1
        else:
            out.append(re.sub(r"[^\n]", " ", comment))
        pos = match.end()
    out.append(content[pos:])
    return "".join(out)


def static_security_crypto_audit(
    generated_output: dict[str, Any] | None,
    *,
    language: str = "",
    security_spec: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Deterministic static vulnerability & cryptography misuse scanner."""
    del language, security_spec
    files = _extract_bundle_files(generated_output)
    findings: list[dict[str, str]] = []
    for rel_path, content in files.items():
        if not content:
            continue
        is_test = bool(_TEST_FILE_RE.search(rel_path))
        code_only = _strip_code_comments(content, rel_path)
        for rule_id, severity, pattern, message, remediation, check_in_tests in _STATIC_RULES:
            if is_test and not check_in_tests:
                continue
            target = content if rule_id in _SECRET_RULE_IDS else code_only
            if pattern.search(target):
                findings.append(
                    {
                        "id": f"{rule_id}:{rel_path}",
                        "rule": rule_id,
                        "severity": severity,
                        "file": rel_path,
                        "message": message,
                        "remediation": remediation,
                    }
                )
    high_critical = sum(1 for f in findings if f["severity"] in {"HIGH", "CRITICAL"})
    return {
        "file_count": len(files),
        "findings": findings[:25],
        "high_critical_count": high_critical,
        "passed": high_critical == 0,
        "summary": (
            f"Scanned {len(files)} file(s): {high_critical} HIGH/CRITICAL finding(s)."
            if findings
            else f"Scanned {len(files)} file(s): no static security or crypto defects detected."
        ),
    }


def _merge_llm_security_findings(
    llm_analysis: dict[str, Any] | None,
    findings: list[dict[str, str]],
    remediation_actions: list[str],
) -> bool:
    if not isinstance(llm_analysis, dict):
        return False
    llm_risk = str(llm_analysis.get("risk_level") or "UNKNOWN").upper()
    llm_unsafe = (
        llm_analysis.get("deployment_safe") is False
        and llm_risk in {"HIGH", "CRITICAL"}
    )
    for threat in (llm_analysis.get("threats") or [])[:6]:
        if not isinstance(threat, dict):
            continue
        sev = str(threat.get("severity") or "MEDIUM").upper()
        desc = str(threat.get("description") or threat.get("title") or "").strip()
        mit = str(threat.get("mitigation") or "").strip()
        if desc:
            findings.append(
                {
                    "id": f"LLM-THREAT:{len(findings) + 1}",
                    "rule": "AGENT-05-REVIEW",
                    "severity": sev,
                    "file": "",
                    "message": desc[:260],
                    "remediation": mit[:260],
                }
            )
        if mit and sev in {"HIGH", "CRITICAL"}:
            remediation_actions.append(mit[:260])
    return llm_unsafe


def _resolve_security_verdict(
    findings: list[dict[str, str]],
    llm_unsafe: bool,
    llm_review_status: str,
    *,
    enforcement_enabled: bool = False,
) -> tuple[str, int]:
    high_critical = sum(
        1 for f in findings if str(f.get("severity")).upper() in {"HIGH", "CRITICAL"}
    )
    has_medium = any(str(f.get("severity")).upper() == "MEDIUM" for f in findings)
    if high_critical > 0 or llm_unsafe:
        return "FAIL", high_critical
    if llm_review_status == "ERROR" and enforcement_enabled:
        return "FAIL", high_critical
    if has_medium or llm_review_status == "ERROR":
        return "WARN", high_critical
    return "PASS", high_critical


async def _run_llm_security_review(
    *,
    mission_id: str,
    generated_output: dict[str, Any],
    security_spec: dict[str, Any] | None,
    standards_dossier: dict[str, Any] | None,
    mission_context: dict[str, Any] | None,
    mission_contract: dict[str, Any] | None,
) -> tuple[dict[str, Any] | None, str, str, str | None]:
    try:
        from .llm_delegation import generate_security_analysis

        llm_analysis = await generate_security_analysis(
            mission_id=mission_id,
            mission_context={
                **(mission_context or {}),
                "standards_dossier": standards_dossier,
                "security_architecture_spec": security_spec,
            },
            generated_output=generated_output,
            mission_contract=mission_contract or {},
        )
        if isinstance(llm_analysis, dict) and llm_analysis.get("source") == "llm":
            return llm_analysis, "static+llm", "OK", None
        return (
            llm_analysis,
            "static",
            "ERROR",
            str((llm_analysis or {}).get("error") or "llm_review_unavailable"),
        )
    except Exception as exc:
        LOGGER.warning(
            "AGENT-05-SECURITY review fallback for %s: %s",
            mission_id,
            exc,
            exc_info=True,
        )
        return None, "static", "ERROR", f"{type(exc).__name__}: {exc}"


async def run_security_qc_audit(
    *,
    mission_id: str,
    generated_output: dict[str, Any],
    language: str,
    security_spec: dict[str, Any] | None = None,
    standards_dossier: dict[str, Any] | None = None,
    mission_context: dict[str, Any] | None = None,
    mission_contract: dict[str, Any] | None = None,
    enforcement_enabled: bool = False,
) -> dict[str, Any]:
    """Run static crypto/security checks + AGENT-05-SECURITY review."""
    static_res = static_security_crypto_audit(
        generated_output,
        language=language,
        security_spec=security_spec,
    )
    llm_analysis: dict[str, Any] | None = None
    source = "static"
    llm_review_status = "SKIPPED"
    llm_review_error: str | None = None
    if isinstance(security_spec, dict) or static_res["high_critical_count"] > 0:
        llm_analysis, source, llm_review_status, llm_review_error = (
            await _run_llm_security_review(
                mission_id=mission_id,
                generated_output=generated_output,
                security_spec=security_spec,
                standards_dossier=standards_dossier,
                mission_context=mission_context,
                mission_contract=mission_contract,
            )
        )

    findings = list(static_res["findings"])
    remediation_actions: list[str] = [
        f"{f['file']}: {f['remediation']}" for f in findings[:8]
    ]
    llm_unsafe = _merge_llm_security_findings(llm_analysis, findings, remediation_actions)
    verdict, high_critical = _resolve_security_verdict(
        findings,
        llm_unsafe,
        llm_review_status,
        enforcement_enabled=enforcement_enabled,
    )

    if llm_review_status == "OK":
        resolved_llm_risk = str((llm_analysis or {}).get("risk_level") or "LOW").upper()
    elif llm_review_status == "SKIPPED":
        resolved_llm_risk = "NOT_RUN"
    else:
        resolved_llm_risk = str((llm_analysis or {}).get("risk_level") or "UNKNOWN").upper()

    return {
        "schema_version": SECURITY_QC_SCHEMA_VERSION,
        "mission_id": mission_id,
        "agent_id": "AGENT-05-SECURITY",
        "source": source,
        "verdict": verdict,
        "passed": verdict != "FAIL",
        "needs_security_repair": bool(high_critical > 0 or llm_unsafe),
        "high_critical_count": high_critical,
        "findings": findings[:25],
        "remediation_actions": remediation_actions[:10],
        "static_summary": static_res["summary"],
        "llm_review_status": llm_review_status,
        "llm_review_error": llm_review_error,
        "llm_risk_level": resolved_llm_risk,
        "evaluated_at": datetime.now(UTC).isoformat(),
    }


__all__ = [
    "SECURITY_QC_SCHEMA_VERSION",
    "SECURITY_SPEC_SCHEMA_VERSION",
    "detect_security_scope",
    "format_security_spec_for_prompt",
    "generate_security_architecture_spec",
    "run_security_qc_audit",
    "static_security_crypto_audit",
]

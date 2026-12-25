"""build_tiers.py — Build Maturity Tiers (Prototype/MVP, Full Working v1, Enterprise-Grade).

Normalizes operator-facing maturity targets onto existing ``DepthMode`` values
and lets ``AGENT-01-PM`` ask a structured multiple-choice question during
intake when the operator has not already specified how thorough the build should
be. Downstream ``AGENT-06-IS`` (standards research), ``AGENT-05-SECURITY``
(crypto/security architecture & audit), ``AGENT-08-COMPLIANCE``, and the
documentation pack generator all read ``build_tier`` from the mission metadata.
"""

from __future__ import annotations

import json
import re
from typing import Any

BUILD_TIERS: tuple[str, ...] = ("prototype_mvp", "full_v1", "enterprise_grade")

BUILD_TIER_TO_DEPTH_MODE: dict[str, str] = {
    "prototype_mvp": "SPRINT",
    "full_v1": "PRODUCTION",
    "enterprise_grade": "REGULATED",
}

BUILD_TIER_LABELS: dict[str, str] = {
    "prototype_mvp": "Working Prototype / MVP",
    "full_v1": "Full Working v1",
    "enterprise_grade": "Enterprise-Grade",
}

_PROTOTYPE_RE = re.compile(
    r"\b(prototype|mvp|poc|proof[\s-]+of[\s-]+concept|quick\s+demo|hack(?:athon)?|"
    r"throwaway|minimal\s+viable|sketch|spike)\b",
    re.IGNORECASE,
)
_ENTERPRISE_RE = re.compile(
    r"\b(enterprise[\s-]*grade|enterprise|regulated|soc\s*2|hipaa|pci[\s-]*dss|"
    r"iso\s*27001|fedramp|bank[\s-]*grade|mission[\s-]*critical|gdpr\s+compliant|"
    r"audit[\s-]*ready|compliance[\s-]*grade)\b",
    re.IGNORECASE,
)
_FULL_V1_RE = re.compile(
    r"\b(full\s+working|full\s+version|version\s*1|\bv1\b|production[\s-]*ready|"
    r"complete\s+app|shippable|release[\s-]*ready)\b",
    re.IGNORECASE,
)
_TIER_QUESTION_RE = re.compile(
    r"\b(build[\s_-]*tier|prototype|mvp|enterprise[\s-]*grade|maturity|depth\s+mode)\b",
    re.IGNORECASE,
)
_TIER_APPLICABLE_MISSION_TYPES = frozenset({"BUILD_NEW", "IMPORT_MODERNIZE", "PORT"})


def normalize_build_tier(value: str | None) -> str | None:
    """Normalize arbitrary label/alias strings to a canonical build tier key."""
    raw = str(value or "").strip().lower()
    if not raw:
        return None
    if raw in BUILD_TIERS:
        return raw
    if raw in {"sprint", "prototype", "mvp", "poc"}:
        return "prototype_mvp"
    if raw in {"production", "full", "v1", "full_version", "standard_v1"}:
        return "full_v1"
    if raw in {"regulated", "enterprise", "enterprise_v1", "compliance"}:
        return "enterprise_grade"
    if _ENTERPRISE_RE.search(raw):
        return "enterprise_grade"
    if _PROTOTYPE_RE.search(raw):
        return "prototype_mvp"
    if _FULL_V1_RE.search(raw):
        return "full_v1"
    return None


def _conversation_text(conversation_context: dict[str, Any] | None) -> str:
    if not isinstance(conversation_context, dict) or not conversation_context:
        return ""
    chunks: list[str] = []
    for key in ("answers", "decision_memory", "messages", "history"):
        val = conversation_context.get(key)
        if not val:
            continue
        try:
            chunks.append(json.dumps(val, ensure_ascii=True)[:4000])
        except (TypeError, ValueError):
            chunks.append(str(val)[:2000])
    return "\n".join(chunks)


def detect_explicit_build_tier(
    prompt: str,
    conversation_context: dict[str, Any] | None = None,
    depth_mode: str | None = None,
) -> str | None:
    """Return a build tier only when the operator or depth_mode stated one explicitly."""
    dm = str(depth_mode or "").strip().upper()
    if dm == "SPRINT":
        return "prototype_mvp"
    if dm == "PRODUCTION":
        return "full_v1"
    if dm == "REGULATED":
        return "enterprise_grade"

    text = f"{prompt or ''}\n{_conversation_text(conversation_context)}"
    if _ENTERPRISE_RE.search(text):
        return "enterprise_grade"
    if _PROTOTYPE_RE.search(text):
        return "prototype_mvp"
    if _FULL_V1_RE.search(text):
        return "full_v1"
    return None


def resolve_build_tier(
    prompt: str,
    *,
    depth_mode: str | None = None,
    feature_contract: dict[str, Any] | None = None,
    conversation_context: dict[str, Any] | None = None,
    explicit_build_tier: str | None = None,
) -> str:
    """Resolve the active build tier, defaulting to ``full_v1``."""
    from_explicit = normalize_build_tier(explicit_build_tier)
    if from_explicit:
        return from_explicit
    if isinstance(feature_contract, dict):
        from_contract = normalize_build_tier(str(feature_contract.get("build_tier") or ""))
        if from_contract:
            return from_contract
    explicit = detect_explicit_build_tier(
        prompt,
        conversation_context=conversation_context,
        depth_mode=depth_mode,
    )
    return explicit or "full_v1"


def build_tier_clarifying_question() -> dict[str, Any]:
    """Return the structured PM choice question for build maturity tier."""
    return {
        "id": "build_tier",
        "question": "What maturity level should we build this application to?",
        "recommended_default": (
            "Full Working v1 (Recommended) — complete features, security/tests & standard docs"
        ),
        "options": [
            "Full Working v1 (Recommended) — complete features, security/tests & standard docs",
            "Working Prototype / MVP — fastest build, core happy path & quick README",
            "Enterprise-Grade — industry standards, strict security/crypto audit & full enterprise docs",
        ],
        "impact": (
            "Controls industry standards research (AGENT-06-IS), pre-build security/crypto "
            "spec & bug repair (AGENT-05-SECURITY), compliance checks, and bundled docs."
        ),
    }


def _contract_already_asks_tier(contract: dict[str, Any]) -> bool:
    structured = contract.get("clarifying_questions_structured")
    if isinstance(structured, list):
        for item in structured:
            if not isinstance(item, dict):
                continue
            qid = str(item.get("id") or "").strip().lower()
            qtext = str(item.get("question") or "")
            if qid == "build_tier" or _TIER_QUESTION_RE.search(qtext):
                return True
    raw_qs = contract.get("clarifying_questions")
    if isinstance(raw_qs, list):
        for q in raw_qs:
            if _TIER_QUESTION_RE.search(str(q or "")):
                return True
    return False


def attach_build_tier_to_feature_contract(
    contract: dict[str, Any],
    *,
    prompt: str,
    depth_mode: str | None = None,
    mission_type: str = "BUILD_NEW",
    conversation_context: dict[str, Any] | None = None,
    user_intent: str | None = None,
    explicit_build_tier: str | None = None,
) -> dict[str, Any]:
    """Stamp ``build_tier`` / ``recommended_depth_mode`` and optionally prepend the choice question.

    Preserves ``intake_status == "ready"`` when the LLM/caller already produced
    a ready contract so concrete prompts and existing unit tests never stall.
    Only prepends the structured ``build_tier`` question when the contract is
    already clarifying (``needs_clarification``) or already emitting structured
    questions, and the user did not explicitly state a tier or ask to finalize.
    """
    explicit_tier = normalize_build_tier(explicit_build_tier) or detect_explicit_build_tier(
        prompt,
        conversation_context=conversation_context,
        depth_mode=depth_mode,
    )
    llm_tier = normalize_build_tier(str(contract.get("build_tier") or ""))
    resolved_tier = explicit_tier or llm_tier or "full_v1"

    contract["build_tier"] = resolved_tier
    contract["recommended_depth_mode"] = BUILD_TIER_TO_DEPTH_MODE[resolved_tier]

    mtype = str(mission_type or "BUILD_NEW").strip().upper()
    intent = str(user_intent or "draft").strip().lower()
    intake_status = str(contract.get("intake_status") or "").strip().lower()
    raw_structured = contract.get("clarifying_questions_structured")
    existing_structured: list[Any] = (
        raw_structured if isinstance(raw_structured, list) else []
    )
    should_prepend = (
        mtype in _TIER_APPLICABLE_MISSION_TYPES
        and intent != "finalize_plan"
        and explicit_tier is None
        and not _contract_already_asks_tier(contract)
        and (intake_status == "needs_clarification" or len(existing_structured) > 0)
    )
    if should_prepend:
        q = build_tier_clarifying_question()
        contract["clarifying_questions_structured"] = [q, *existing_structured]
        raw_existing_qs = contract.get("clarifying_questions")
        raw_qs: list[Any] = (
            list(raw_existing_qs) if isinstance(raw_existing_qs, list) else []
        )
        raw_qs.insert(
            0,
            f"{q['question']} (Recommended default: Full Working v1)",
        )
        contract["clarifying_questions"] = raw_qs

    return contract


__all__ = [
    "BUILD_TIERS",
    "BUILD_TIER_LABELS",
    "BUILD_TIER_TO_DEPTH_MODE",
    "attach_build_tier_to_feature_contract",
    "build_tier_clarifying_question",
    "detect_explicit_build_tier",
    "normalize_build_tier",
    "resolve_build_tier",
]

"""Context formatting, PM clarification policy, and text-parser façade."""

from __future__ import annotations

import json
import re
from typing import Any

from ..agent_personas import get_language_guidance, get_language_tooling
from .config import _PROMPT_CONTEXT_MAX_BYTES, _VALID_AGENT_IDS
from .text_parsers import (  # noqa: F401
    _CODE_CONTROL_CHAR_PATTERN,
    _CODE_CONTROL_CHARS,
    _CONTROL_CHAR_PATTERN,
    _EMAIL_PATTERN,
    _FENCED_BLOCK_RE,
    _JSON_CONTENT_FIELD_RE,
    _JSON_UNESCAPE_MAP,
    _JSON_UNESCAPE_RE,
    _LANGUAGE_PATTERN,
    _LOOSE_JSON_CONTENT_FIELD_RE,
    _MAX_CLEAN_INPUT_CHARS,
    _ROUTING_VERSION_PATTERN,
    _SECRET_LIKE_PATTERN,
    JSON_OBJECT_PATTERN,
    _clean_code,
    _clean_prompt_with_truncation_notice,
    _clean_text,
    _cluster_id,
    _extract_anthropic_text,
    _extract_decision_payload,
    _extract_gemini_text,
    _extract_openai_text,
    _find_balanced_json_objects,
    _logicnode_languages,
    _logicnode_payload,
    _logicnode_sources,
    _logicnode_text,
    _normalize_agent_choice,
    _normalize_text_list,
    _pod_standard_coverage_verdict,
    _priority,
    _safe_filename,
    _standard_node_id,
    _string_list,
    _strip_code_fences,
    _unescape_loose_json_string,
    extract_recovered_file_content,
)


def _prompt_context_max_bytes() -> int:
    """Resolve the prompt-context byte cap through the package namespace.

    Tests ``monkeypatch.setattr(llm_delegation, "_PROMPT_CONTEXT_MAX_BYTES", N)``
    on the package; reading it at call time keeps that contract working after
    the monolith was split into this package (issue #186).
    """
    from .. import llm_delegation as pkg

    return getattr(pkg, "_PROMPT_CONTEXT_MAX_BYTES", _PROMPT_CONTEXT_MAX_BYTES)


def _sanitize_context_value(key: str, value: Any) -> Any:
    if key == "routing_enforced":
        return bool(value)
    if key == "requested_target_language":
        language = _clean_text(value, max_length=32).lower()
        return language if _LANGUAGE_PATTERN.fullmatch(language) else "general"
    if key == "routing_version":
        version = _clean_text(value, max_length=32).lower()
        return version if _ROUTING_VERSION_PATTERN.fullmatch(version) else "unknown"
    if key in {
        "intake_agent_id",
        "executive_agent_id",
        "expected_pod_manager_agent_id",
        "expected_specialist_agent_id",
        "selected_agent_id",
        "agent_id",
    }:
        candidate = _clean_text(value, max_length=32).upper()
        return candidate if candidate in _VALID_AGENT_IDS else None
    return _clean_text(value, max_length=96)


def _safe_context_json(mission_context: dict[str, Any]) -> str:
    """Serialize mission_context for prompt embedding with a hard size cap.

    Only the fields needed for routing are kept; all others are dropped before
    serialisation so that user-controlled content (e.g. ``prompt``,
    ``source_code``) cannot inject instructions into the LLM prompt.
    """
    safe_fields = {
        "mission_id",
        "requested_target_language",
        "routing_version",
        "routing_enforced",
        "intake_agent_id",
        "executive_agent_id",
        "expected_pod_manager_agent_id",
        "expected_specialist_agent_id",
        "selected_agent_id",
        "agent_id",
    }
    filtered: dict[str, Any] = {}
    for key in safe_fields:
        if key not in mission_context:
            continue
        sanitized = _sanitize_context_value(key, mission_context.get(key))
        if sanitized is not None:
            filtered[key] = sanitized
    serialized = json.dumps(filtered, sort_keys=True)
    max_bytes = _prompt_context_max_bytes()
    if len(serialized.encode("utf-8")) > max_bytes:
        # Truncate to safe length rather than embedding unbounded data.
        serialized = serialized.encode("utf-8")[:max_bytes].decode(
            "utf-8", errors="replace"
        ) + "...[truncated]"
    return serialized


def _language_context(language: str | None) -> str:
    language_key = _clean_text(language or "", max_length=32).lower()
    guidance = get_language_guidance(language_key)
    tooling = get_language_tooling(language_key)
    if not guidance and not tooling:
        return ""
    lines = ["Language discipline:"]
    if guidance:
        lines.append(f"  - {guidance}")
    if tooling:
        lines.append(f"  - Tooling references: {tooling}")
    return "\n" + "\n".join(lines) + "\n"


_MAX_KNOWLEDGE_CONTEXT_CHARS = 8_000


def _format_knowledge_context(knowledge: Any) -> str:
    """Render Knowledge Lake documentation for injection into a codegen prompt.

    Accepts either the merged string returned by
    ``knowledge_lake.get_language_context`` or the list of records returned by
    ``knowledge_lake.query_documentation``. Returns an empty string when there
    is nothing to inject.
    """
    if isinstance(knowledge, str):
        text = knowledge.strip()
    elif isinstance(knowledge, list):
        parts: list[str] = []
        for item in knowledge:
            if not isinstance(item, dict):
                continue
            content = item.get("content")
            snippet = ""
            if isinstance(content, dict):
                snippet = str(content.get("combined_text") or "").strip()
            elif isinstance(content, str):
                snippet = content.strip()
            if snippet:
                parts.append(snippet)
        text = "\n\n".join(parts)
    else:
        return ""

    if not text:
        return ""
    if len(text) > _MAX_KNOWLEDGE_CONTEXT_CHARS:
        text = text[:_MAX_KNOWLEDGE_CONTEXT_CHARS] + "\n...[truncated]"
    return "\nRelevant documentation from the Knowledge Lake:\n" + text + "\n"


def _format_upstream_risks(metadata: dict[str, Any]) -> str:
    """Summarize upstream PM/CEO risk signals for downstream prompts."""
    lines: list[str] = []
    feature_contract = metadata.get("feature_contract")
    if isinstance(feature_contract, dict):
        risks = _string_list(feature_contract.get("risk_notes"), limit=3)
        questions = _string_list(feature_contract.get("clarifying_questions"), limit=3)
        if risks:
            lines.append("PM risk notes: " + "; ".join(risks))
        if questions:
            lines.append("PM open questions: " + "; ".join(questions))
    mission_contract = metadata.get("mission_contract")
    if isinstance(mission_contract, dict):
        risks = _string_list(mission_contract.get("risk_notes"), limit=3)
        if risks:
            lines.append("CEO risk notes: " + "; ".join(risks))
    if not lines:
        return ""
    return "\nUpstream risk context:\n" + "\n".join(f"  - {line}" for line in lines) + "\n"


def _format_upstream_style(metadata: dict[str, Any]) -> str:
    """Summarize user style directives for downstream prompts."""
    directives = metadata.get("global_style_directives") or []
    if not directives:
        return ""
    return (
        "\nGlobal Team Style Directives (MANDATORY):\n"
        + "\n".join(f"  - {d}" for d in directives)
        + "\n"
    )


def _pm_ambiguity_score(contract: dict[str, Any], prompt: str) -> float:
    """Score feature-contract ambiguity from 0.0 to 1.0."""
    score = 0.0
    intake_status = str(contract.get("intake_status") or "").strip().lower()
    if intake_status == "needs_clarification":
        score += 0.55
    # Only questions the PM could not answer itself make a request ambiguous. A question
    # that carries a "Recommended default" is a confirmation, not a gap, and risk notes /
    # approval flags describe the work, not the clarity of the request. Counting them made
    # every mission score 0.95-1.0 and park for an operator.
    questions = contract.get("clarifying_questions")
    if isinstance(questions, list):
        open_questions = [
            q for q in questions if "recommended default" not in str(q).lower()
        ]
        score += min(len(open_questions) * 0.15, 0.45)
    if len(str(prompt or "").strip()) < 60:
        score += 0.20
    complexity = str(contract.get("estimated_complexity") or "medium").strip().lower()
    requirements = contract.get("functional_requirements")
    if complexity in {"high", "very_high"} and isinstance(requirements, list):
        if len(requirements) <= 2:
            score += 0.20
    return round(min(score, 1.0), 3)


_FRAMEWORK_LABELS: tuple[tuple[str, str], ...] = (
    ("next.js", "Next.js"),
    ("react", "React (Vite)"),
    ("vue", "Vue (Vite)"),
    ("svelte", "Svelte (Vite)"),
    ("angular", "Angular CLI"),
)


def _pm_framework_default(text: str, language_text: str) -> str:
    """Name the framework the plan already chose, rather than assuming one.

    ``text`` should include the contract's existing clarifying questions so a
    stack the PM recommended (e.g. React) is not contradicted by a packaging default.
    """
    lowered = text.lower()
    for token, label in _FRAMEWORK_LABELS:
        if re.search(rf"(?<![a-z0-9]){re.escape(token)}(?![a-z0-9])", lowered):
            return label
    if "typescript" in language_text or "javascript" in language_text:
        return "Vite"
    return "the framework default"


_QUESTION_TOPICS: dict[str, tuple[str, ...]] = {
    "packaging": ("packaged for handoff", "package", "handoff"),
    "acceptance": ("count as done", "acceptance"),
}


def _question_topic(question: str) -> str | None:
    lowered = question.lower()
    for topic, markers in _QUESTION_TOPICS.items():
        if any(marker in lowered for marker in markers):
            return topic
    return None


def _has_boundary_token(text: str, *tokens: str) -> bool:
    return any(
        re.search(rf"(?<![a-z0-9]){re.escape(token)}(?![a-z0-9])", text)
        for token in tokens
    )


_STYLE_TOKENS = (
    "theme", "visual", "style", "brand", "neon", "minimal", "retro", "dark mode", "light mode", "pixel",
)
_GAMEPLAY_TOKENS = (
    "power", "level", "difficulty", "speed", "leaderboard", "save", "pause", "mobile", "touch", "keyboard",
)
_PACKAGING_TOKENS = (
    "start.bat", "docker", "electron", "installer", "zip", "readme", "dev server", "production build",
)
_HEADLESS_TOKENS = (
    "cli", "command-line", "command line", "rest api", "json api", "endpoint", "endpoints",
    "flask", "fastapi", "express", "library", "buffer", "makefile", "stdin", "stdout", "jsonl", "port",
)
_UI_TOKENS = (
    "dashboard", "frontend", "ui", "user interface", "html5", "canvas", "browser", "react", "vue", "angular", "next.js",
)


def _pm_product_clarifying_questions(
    *,
    prompt: str,
    contract: dict[str, Any],
    requested_target_language: str | None = None,
) -> list[str]:
    """Return product-level clarification questions for underspecified UI/app work."""
    text = " ".join([
        str(prompt or ""), str(contract.get("summary") or ""),
        " ".join(str(item) for item in contract.get("functional_requirements") or []),
        " ".join(str(item) for item in contract.get("assumptions") or []),
    ]).lower()
    language_text = f"{str(requested_target_language or '').strip().lower()} " + " ".join(
        str(item).lower() for item in contract.get("target_languages") or []
    )
    non_file_text = re.sub(
        r"\b[\w./-]+\.(?:py|js|ts|tsx|jsx|go|rs|c|h|hpp|cpp|java|cs|php|rb|yaml|yml|json|toml|md|txt|sh)\b",
        " ", text,
    )
    is_game = _has_boundary_token(text, "game", "snake", "pong", "tetris", "rpg", "platformer")
    has_explicit_ui = is_game or _has_boundary_token(text, *_UI_TOKENS)
    if _has_boundary_token(text, *_HEADLESS_TOKENS) and not has_explicit_ui:
        return []
    if not (has_explicit_ui or _has_boundary_token(non_file_text, "app", "application")):
        return []

    specified_stdlib = _has_boundary_token(
        text, "standard library", "stdlib", "no pygame", "no pip", "no pyqt",
        "zero-dependency", "zero dependency", "no third-party",
    )
    specified_single_file = _has_boundary_token(text, "single file", "single python file") or bool(
        re.search(r"\b\w+\.(py|js|ts|go|rs)\b", text)
    )
    specified_controls = _has_boundary_token(text, "wasd", "arrow", "arrows", "keyboard")
    specified_loop = _has_boundary_token(text, "score", "collision", "wall", "game over", "quit")
    specified_terminal = _has_boundary_token(
        text, "terminal", "curses", "msvcrt", "console", "no curses", "windows without curses",
    )
    if is_game and specified_stdlib and specified_single_file and specified_controls:
        return []

    existing_questions = {
        str(q).strip().lower() for q in contract.get("clarifying_questions") or [] if str(q).strip()
    }
    existing_topics = {t for t in (_question_topic(q) for q in existing_questions) if t}
    questions: list[str] = []

    def add(question: str) -> None:
        topic = _question_topic(question)
        if not (topic and topic in existing_topics) and question.strip().lower() not in existing_questions and question not in questions:
            questions.append(question)

    if not specified_terminal and not specified_stdlib and not _has_boundary_token(text, *_STYLE_TOKENS):
        add("What visual direction should the UI use? Recommended default: polished dark arcade style with clear contrast and responsive layout.")
    if is_game and not specified_controls and not specified_loop and not _has_boundary_token(text, *_GAMEPLAY_TOKENS):
        add("What gameplay scope should be included beyond the core loop? Recommended default: keyboard controls, score, pause/resume, restart, and increasing speed.")
    if not specified_single_file and not specified_stdlib and not _has_boundary_token(text, *_PACKAGING_TOKENS):
        fw = _pm_framework_default(" ".join([text, *existing_questions]), language_text)
        add(f"How should the project be packaged for handoff? Recommended default: complete {fw} project with install/start script and run instructions.")
    if not specified_loop and not _has_boundary_token(text, "test", "acceptance", "done", "verify", "lint", "playtest"):
        add("What should count as done for acceptance? Recommended default: app builds, starts locally, and the main user flow can be manually verified.")
    return questions[:3]


def _structured_from_raw_items(raw_structured: Any) -> tuple[list[dict[str, Any]], set[str]]:
    structured: list[dict[str, Any]] = []
    seen: set[str] = set()
    if not isinstance(raw_structured, list):
        return structured, seen
    for idx, item in enumerate(raw_structured[:5], start=1):
        if not isinstance(item, dict):
            continue
        q_text = _clean_text(item.get("question", ""), max_length=1000)
        if not q_text:
            continue
        rec_default = _clean_text(item.get("recommended_default", ""), max_length=400)
        raw_options = _string_list(item.get("options"), limit=5, max_length=300)
        if rec_default and not any(rec_default.lower() in opt.lower() for opt in raw_options):
            raw_options = [f"{rec_default} (Recommended)", *raw_options][:5]
        structured.append({
            "id": _clean_text(item.get("id") or f"q{idx}", max_length=32) or f"q{idx}",
            "question": q_text,
            "recommended_default": rec_default,
            "options": raw_options,
            "impact": _clean_text(item.get("impact", ""), max_length=400),
        })
        seen.add(q_text.lower())
    return structured, seen


def _build_structured_clarifying_questions(
    raw_structured: Any,
    clarifying_questions: list[str],
) -> list[dict[str, Any]]:
    """Build structured clarifying question objects with recommended defaults and option chips."""
    structured, seen_questions = _structured_from_raw_items(raw_structured)
    for question_str in clarifying_questions[:5]:
        cleaned = str(question_str or "").strip()
        if not cleaned or cleaned.lower() in seen_questions:
            continue
        rec_default = ""
        question_part = cleaned
        if match := re.search(r"\(?recommended\s+default\s*:\s*([^)]+?)\)?\.?$", cleaned, flags=re.IGNORECASE):
            rec_default = _clean_text(match.group(1), max_length=400)
            question_part = cleaned[: match.start()].strip().rstrip("—- ") or cleaned
        if any(s["question"].lower() == question_part.lower() for s in structured):
            continue
        structured.append({
            "id": f"q{len(structured) + 1}",
            "question": question_part,
            "recommended_default": rec_default,
            "options": [f"{rec_default} (Recommended)"] if rec_default else [],
            "impact": "",
        })
        seen_questions.add(cleaned.lower())
    return structured[:5]


def _synthesize_pm_conversational_reply(
    contract: dict[str, Any],
    raw_reply: Any = None,
) -> str:
    """Return the PM's natural-language conversational reply or synthesize a clear summary."""
    explicit = (
        _clean_text(raw_reply, max_length=2000, preserve_newlines=True)
        if isinstance(raw_reply, str)
        else ""
    )
    if explicit:
        return explicit
    raw_existing = contract.get("conversational_reply")
    existing = (
        _clean_text(raw_existing, max_length=2000, preserve_newlines=True)
        if isinstance(raw_existing, str)
        else ""
    )
    if existing:
        return existing
    title = _clean_text(contract.get("title") or "your mission", max_length=120)
    questions = contract.get("clarifying_questions") or []
    reqs = contract.get("functional_requirements") or []
    criteria = contract.get("acceptance_criteria") or []
    if contract.get("intake_status") == "needs_clarification" and questions:
        return (
            f"I've drafted the Statement of Work for {title} with {len(reqs)} functional "
            f"requirement(s) and {len(criteria)} acceptance criteria. Before we lock the scope, "
            f"please review the {len(questions)} clarifying question(s) below or accept the "
            "recommended defaults to proceed."
        )
    return (
        f"I've prepared the Statement of Work for {title} with {len(reqs)} functional "
        f"requirement(s) and {len(criteria)} acceptance criteria. Review the contract in the "
        "studio panel and approve when ready to launch."
    )


def _apply_pm_product_clarification_policy(
    *,
    contract: dict[str, Any],
    prompt: str,
    requested_target_language: str | None = None,
    conversation_context: dict[str, Any] | None = None,
    user_intent: str | None = None,
) -> dict[str, Any]:
    is_followup_or_finalize = str(user_intent or "").strip().lower() == "finalize_plan" or (
        isinstance(conversation_context, dict)
        and bool(
            conversation_context.get("decision_memory")
            or conversation_context.get("answered_questions")
            or conversation_context.get("prior_sow")
            or int(conversation_context.get("turn_count") or 0) > 1
        )
    )
    if is_followup_or_finalize:
        # Once the operator has answered clarifications or requested finalization,
        # never re-enter a clarification deadlock with lingering questions or high ambiguity.
        contract["intake_status"] = "ready"
        contract["clarifying_questions"] = []
        contract["clarifying_questions_structured"] = []
        try:
            current_ambiguity = float(contract.get("ambiguity_score") or 0.2)
        except (TypeError, ValueError):
            current_ambiguity = 0.2
        contract["ambiguity_score"] = min(current_ambiguity, 0.35)
        contract["conversational_reply"] = _synthesize_pm_conversational_reply(contract)
        return contract

    questions = _pm_product_clarifying_questions(
        prompt=prompt,
        contract=contract,
        requested_target_language=requested_target_language,
    )
    if not questions:
        contract["clarifying_questions_structured"] = _build_structured_clarifying_questions(
            contract.get("clarifying_questions_structured"),
            list(contract.get("clarifying_questions") or []),
        )
        contract["conversational_reply"] = _synthesize_pm_conversational_reply(contract)
        return contract

    existing = [
        str(question).strip()
        for question in contract.get("clarifying_questions") or []
        if str(question).strip()
    ]
    contract["clarifying_questions"] = [*existing, *questions][:5]
    contract["intake_status"] = "needs_clarification"
    assumptions = [
        str(item).strip()
        for item in contract.get("assumptions") or []
        if str(item).strip()
    ]
    assumptions.append(
        "If the operator says to proceed with assumptions, use the recommended defaults "
        "from the clarifying questions."
    )
    contract["assumptions"] = assumptions[:10]
    contract["ambiguity_score"] = _pm_ambiguity_score(contract, prompt)
    contract["clarifying_questions_structured"] = _build_structured_clarifying_questions(
        contract.get("clarifying_questions_structured"),
        list(contract.get("clarifying_questions") or []),
    )
    contract["conversational_reply"] = _synthesize_pm_conversational_reply(
        contract,
        raw_reply=contract.get("_raw_conversational_reply"),
    )
    contract.pop("_raw_conversational_reply", None)
    return contract

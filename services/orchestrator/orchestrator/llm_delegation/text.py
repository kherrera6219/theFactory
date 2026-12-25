from __future__ import annotations

import importlib
import json
import re
from typing import Any

from ..agent_personas import get_language_guidance, get_language_tooling
from .config import _PROMPT_CONTEXT_MAX_BYTES, _VALID_AGENT_IDS


def _prompt_context_max_bytes() -> int:
    """Resolve the prompt-context byte cap through the package namespace.

    Tests ``monkeypatch.setattr(llm_delegation, "_PROMPT_CONTEXT_MAX_BYTES", N)``
    on the package; reading it at call time keeps that contract working after
    the monolith was split into this package (issue #186).
    """
    pkg = importlib.import_module(__package__)
    return getattr(pkg, "_PROMPT_CONTEXT_MAX_BYTES", _PROMPT_CONTEXT_MAX_BYTES)

JSON_OBJECT_PATTERN = re.compile(r"\{.*\}", re.DOTALL)
_CONTROL_CHAR_PATTERN = re.compile(r"[\u0000-\u001F\u007F]")
_LANGUAGE_PATTERN = re.compile(r"^[a-z0-9#+-]{1,32}$")
_ROUTING_VERSION_PATTERN = re.compile(r"^[a-z0-9._-]{1,32}$")
_EMAIL_PATTERN = re.compile(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}")
_SECRET_LIKE_PATTERN = re.compile(
    r"(?<![A-Za-z0-9_-])(sk-[A-Za-z0-9_-]{8,}|ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})"
)


# Hard cap on the string length fed to the redaction regexes. Inputs are
# uncontrolled (LLM output, mission context) and the email pattern can backtrack
# super-linearly, so we bound the scan length before any regex runs (ReDoS guard).
_MAX_CLEAN_INPUT_CHARS = 120_000


def _clean_text(value: Any, *, max_length: int = 160, preserve_newlines: bool = False) -> str:
    text = str(value)[:_MAX_CLEAN_INPUT_CHARS]
    pattern = _CODE_CONTROL_CHAR_PATTERN if preserve_newlines else _CONTROL_CHAR_PATTERN
    text = pattern.sub("" if preserve_newlines else " ", text).strip()
    text = _EMAIL_PATTERN.sub("[redacted-email]", text)
    text = _SECRET_LIKE_PATTERN.sub("[redacted-secret]", text)
    return text[:max_length]


def _clean_prompt_with_truncation_notice(
    value: Any,
    *,
    max_length: int = 64_000,
) -> tuple[str, bool, int]:
    """Sanitize a user prompt while reporting whether length clamping occurred."""
    raw = str(value or "")
    original_chars = len(raw)
    cleaned = _clean_text(raw, max_length=max_length, preserve_newlines=True)
    was_truncated = len(raw.strip()) > max_length or (
        original_chars > _MAX_CLEAN_INPUT_CHARS
    )
    return cleaned, was_truncated, original_chars


_FENCED_BLOCK_RE = re.compile(r"```[A-Za-z0-9_+-]*\r?\n([\s\S]*?)```")
_JSON_CONTENT_FIELD_RE = re.compile(
    r'"(?:content|code|generated_code)"\s*:\s*"((?:\\.|[^"\\])*)"'
)
_LOOSE_JSON_CONTENT_FIELD_RE = re.compile(
    r'"(?:content|generated_code|code)"\s*:\s*"([\s\S]+?)"\s*(?:,\s*"(?:filename|path|language|description|dependencies|usage_example|files)"|\s*\})',
)
_JSON_UNESCAPE_MAP = {
    "n": "\n",
    "r": "\r",
    "t": "\t",
    '"': '"',
    "\\": "\\",
}
_JSON_UNESCAPE_RE = re.compile(r'\\([nrt"\\])')


def _unescape_loose_json_string(raw: str) -> str:
    return _JSON_UNESCAPE_RE.sub(lambda m: _JSON_UNESCAPE_MAP[m.group(1)], raw)


def extract_recovered_file_content(raw_text: str, target_path: str = "") -> str | None:
    """Best-effort recovery of source code from a reply whose JSON wrapper broke.

    Only returns recovered text when it looks substantial (> 100 chars).
    """
    text = str(raw_text or "").strip()
    if len(text) < 100:
        return None
    # 1. Try unescaping the largest quoted JSON "content"/"code" field
    best_json_body = ""
    for match in _JSON_CONTENT_FIELD_RE.finditer(text):
        raw_escaped = match.group(1)
        try:
            unescaped = json.loads(f'"{raw_escaped}"')
        except Exception:  # noqa: BLE001
            unescaped = _unescape_loose_json_string(raw_escaped)
        if len(unescaped) > len(best_json_body):
            best_json_body = unescaped
    if len(best_json_body.strip()) >= 100:
        return best_json_body
    # 1b. Loose JSON field match when an unescaped inner quote (e.g. HTML attr
    # inside a TS template literal) breaks strict string scanning.
    best_loose_body = ""
    for match in _LOOSE_JSON_CONTENT_FIELD_RE.finditer(text):
        unescaped = _unescape_loose_json_string(match.group(1))
        if len(unescaped) > len(best_loose_body):
            best_loose_body = unescaped
    if len(best_loose_body.strip()) >= 100:
        return best_loose_body
    # 2. Try the largest markdown fenced code block
    fences = [m.group(1) for m in _FENCED_BLOCK_RE.finditer(text) if len(m.group(1).strip()) >= 100]
    if fences:
        return max(fences, key=len)
    # 3. For raw non-JSON source replies (not starting with '{' or '['),
    # return as-is if it looks like code.
    if not text.lstrip().startswith(("{", "[")):
        code_markers = (
            "import ",
            "export ",
            "function ",
            "class ",
            "const ",
            "def ",
            "package ",
            "<!doctype",
            "<html",
        )
        lowered = text.lower()
        if any(marker in lowered for marker in code_markers):
            return text
    return None


# Everything _CONTROL_CHAR_PATTERN covers except tab, newline and carriage
# return. Built from ranges rather than written as a literal class so the source
# of this file never contains a control character itself.
_CODE_CONTROL_CHARS = "".join(
    chr(code) for code in list(range(0x00, 0x20)) + [0x7F] if code not in (0x09, 0x0A, 0x0D)
)
_CODE_CONTROL_CHAR_PATTERN = re.compile(f"[{re.escape(_CODE_CONTROL_CHARS)}]")


def _clean_code(value: Any, *, max_length: int = 10000) -> str:
    """Sanitize a generated *source code* field without destroying its layout.

    ``_clean_text`` collapses every control character to a space. That is right
    for a label and catastrophic for code, because the newline is the statement
    separator. Generated unit tests were stored through it, so every test file
    began ``import inspect import pytest from sum_integers import sum_integers``
    on one line and no generated test could be imported. The mission still
    reported COMPLETE, because a test that cannot load looks much like a test
    that failed on its own merits.

    Tab, newline and carriage return are preserved; every other control
    character is still removed, and the same email/secret redaction and ReDoS
    input cap apply. Per-line trailing whitespace is trimmed so the length cap
    is not spent on padding.
    """
    text = str(value)[:_MAX_CLEAN_INPUT_CHARS]
    text = _CODE_CONTROL_CHAR_PATTERN.sub(" ", text)
    text = _EMAIL_PATTERN.sub("[redacted-email]", text)
    text = _SECRET_LIKE_PATTERN.sub("[redacted-secret]", text)
    normalized = text.replace("\r\n", "\n")
    return "\n".join(line.rstrip() for line in normalized.split("\n")).strip("\n")[:max_length]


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


def _extract_openai_text(payload: dict[str, Any]) -> str | None:
    output_text = payload.get("output_text")
    if isinstance(output_text, str) and output_text.strip():
        return output_text.strip()
    choices = payload.get("choices")
    if isinstance(choices, list):
        for choice in choices:
            if not isinstance(choice, dict):
                continue
            message = choice.get("message")
            if isinstance(message, dict):
                content = message.get("content")
                if isinstance(content, str) and content.strip():
                    return content.strip()
    output = payload.get("output")
    if isinstance(output, list):
        text_chunks: list[str] = []
        for item in output:
            if not isinstance(item, dict):
                continue
            content = item.get("content")
            if not isinstance(content, list):
                continue
            for block in content:
                if not isinstance(block, dict):
                    continue
                text = block.get("text")
                if isinstance(text, str) and text.strip():
                    text_chunks.append(text.strip())
        if text_chunks:
            return "\n".join(text_chunks)
    return None


def _extract_anthropic_text(payload: dict[str, Any]) -> str | None:
    content = payload.get("content")
    if not isinstance(content, list):
        return None
    parts: list[str] = []
    for block in content:
        if not isinstance(block, dict):
            continue
        if block.get("type") != "text":
            continue
        text = block.get("text")
        if isinstance(text, str) and text.strip():
            parts.append(text.strip())
    if not parts:
        return None
    return "\n".join(parts)


def _extract_gemini_text(payload: dict[str, Any]) -> str | None:
    candidates = payload.get("candidates")
    if not isinstance(candidates, list):
        return None
    lines: list[str] = []
    for candidate in candidates:
        if not isinstance(candidate, dict):
            continue
        content = candidate.get("content")
        if not isinstance(content, dict):
            continue
        parts = content.get("parts")
        if not isinstance(parts, list):
            continue
        for part in parts:
            if not isinstance(part, dict):
                continue
            text = part.get("text")
            if isinstance(text, str) and text.strip():
                lines.append(text.strip())
    if not lines:
        return None
    return "\n".join(lines)


def _find_balanced_json_objects(text: str) -> list[str]:
    """Return every top-level balanced ``{...}`` span in ``text``, in order,
    honoring string literals and escapes so braces inside quoted values don't
    prematurely close a span.

    A naive greedy regex (``\\{.*\\}``) spans from the very first ``{`` to the
    very last ``}`` in the whole text, so any second JSON-like block or brace
    inside prose (an example, an aside, a code snippet) merges into one
    unparseable candidate and discards an otherwise valid object.
    """
    spans: list[str] = []
    depth = 0
    in_string = False
    escaped = False
    start = -1
    for index, char in enumerate(text):
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char == "{":
            if depth == 0:
                start = index
            depth += 1
        elif char == "}":
            if depth > 0:
                depth -= 1
                if depth == 0 and start != -1:
                    spans.append(text[start : index + 1])
                    start = -1
    return spans


def _extract_decision_payload(raw_text: str | None) -> dict[str, Any] | None:
    if not isinstance(raw_text, str) or not raw_text.strip():
        return None
    candidate = raw_text.strip()
    spans = _find_balanced_json_objects(candidate)
    # LLMs typically emit reasoning/preamble (which may itself contain example
    # JSON or braces) before the actual decision object, so the answer is most
    # often the LAST top-level object, not the first. Try from the end,
    # falling back through earlier spans, then the raw text itself.
    candidates = list(reversed(spans)) or [candidate]
    for text_candidate in candidates:
        try:
            parsed = json.loads(text_candidate)
        except json.JSONDecodeError:
            continue
        if isinstance(parsed, dict):
            return parsed
    return None


def _normalize_text_list(value: Any, *, limit: int = 5) -> list[str]:
    items: list[str] = []
    if isinstance(value, str) and value.strip():
        items = [_clean_text(value)]
    elif isinstance(value, list):
        items = [_clean_text(item) for item in value if _clean_text(item)]
    return items[:limit]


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


def _string_list(value: Any, *, limit: int, max_length: int = 1000) -> list[str]:
    if not isinstance(value, list):
        return []
    return [
        cleaned
        for item in value[:limit]
        if (cleaned := _clean_text(item, max_length=max_length, preserve_newlines=True))
    ]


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


def _pm_product_clarifying_questions(
    *,
    prompt: str,
    contract: dict[str, Any],
    requested_target_language: str | None = None,
) -> list[str]:
    """Return product-level clarification questions for underspecified UI/app work."""
    text = " ".join(
        [
            str(prompt or ""),
            str(contract.get("summary") or ""),
            " ".join(str(item) for item in contract.get("functional_requirements") or []),
            " ".join(str(item) for item in contract.get("assumptions") or []),
        ]
    ).lower()
    target_language = str(requested_target_language or "").strip().lower()
    target_languages = " ".join(
        str(item).lower() for item in contract.get("target_languages") or []
    )
    language_text = f"{target_language} {target_languages}"

    def has_token(*tokens: str) -> bool:
        return any(
            re.search(rf"(?<![a-z0-9]){re.escape(token)}(?![a-z0-9])", text)
            for token in tokens
        )

    # Strip file paths/extensions so filenames like `app.py` do not misclassify headless
    # backend services as interactive GUI apps.
    non_file_text = re.sub(
        r"\b[\w./-]+\.(?:py|js|ts|tsx|jsx|go|rs|c|h|hpp|cpp|java|cs|php|rb|yaml|yml|json|toml|md|txt|sh)\b",
        " ",
        text,
    )

    def has_non_file_token(*tokens: str) -> bool:
        return any(
            re.search(rf"(?<![a-z0-9]){re.escape(token)}(?![a-z0-9])", non_file_text)
            for token in tokens
        )

    is_game = has_token("game", "snake", "pong", "tetris", "rpg", "platformer")
    has_explicit_ui = is_game or has_token(
        "dashboard",
        "frontend",
        "ui",
        "user interface",
        "html5",
        "canvas",
        "browser",
        "react",
        "vue",
        "angular",
        "next.js",
    )
    is_headless_backend_or_cli = has_token(
        "cli",
        "command-line",
        "command line",
        "rest api",
        "json api",
        "endpoint",
        "endpoints",
        "flask",
        "fastapi",
        "express",
        "library",
        "buffer",
        "makefile",
        "stdin",
        "stdout",
        "jsonl",
        "port",
    )
    if is_headless_backend_or_cli and not has_explicit_ui:
        return []

    is_interactive_app = has_explicit_ui or has_non_file_token("app", "application")
    if not is_interactive_app:
        return []

    # Specified stdlib/CLI/single-file requests are ready; do not add arcade prompts.
    specified_stdlib = has_token(
        "standard library",
        "stdlib",
        "no pygame",
        "no pip",
        "no pyqt",
        "zero-dependency",
        "zero dependency",
        "no third-party",
    )
    specified_single_file = has_token("single file", "single python file") or bool(
        re.search(r"\b\w+\.(py|js|ts|go|rs)\b", text)
    )
    specified_controls = has_token("wasd", "arrow", "arrows", "keyboard")
    specified_loop = has_token("score", "collision", "wall", "game over", "quit")
    specified_terminal = has_token(
        "terminal", "curses", "msvcrt", "console", "no curses", "windows without curses"
    )
    fully_specified_cli_game = (
        is_game and specified_stdlib and specified_single_file and specified_controls
    )
    if fully_specified_cli_game:
        return []

    existing_questions = {
        str(question).strip().lower()
        for question in contract.get("clarifying_questions") or []
        if str(question).strip()
    }
    questions: list[str] = []

    existing_topics = {
        topic for topic in (_question_topic(q) for q in existing_questions) if topic
    }

    def add(question: str) -> None:
        normalized = question.strip().lower()
        topic = _question_topic(question)
        if topic and topic in existing_topics:
            return
        if normalized not in existing_questions and question not in questions:
            questions.append(question)

    style_tokens = (
        "theme",
        "visual",
        "style",
        "brand",
        "neon",
        "minimal",
        "retro",
        "dark mode",
        "light mode",
        "pixel",
    )
    if not specified_terminal and not specified_stdlib and not has_token(*style_tokens):
        add(
            "What visual direction should the UI use? Recommended default: "
            "polished dark arcade style with clear contrast and responsive layout."
        )

    if is_game and not specified_controls and not specified_loop:
        gameplay_tokens = (
            "power",
            "level",
            "difficulty",
            "speed",
            "leaderboard",
            "save",
            "pause",
            "mobile",
            "touch",
            "keyboard",
        )
        if not has_token(*gameplay_tokens):
            add(
                "What gameplay scope should be included beyond the core loop? "
                "Recommended default: keyboard controls, score, pause/resume, "
                "restart, and increasing speed."
            )

    packaging_tokens = (
        "start.bat",
        "docker",
        "electron",
        "installer",
        "zip",
        "readme",
        "dev server",
        "production build",
    )
    if not specified_single_file and not specified_stdlib and not has_token(*packaging_tokens):
        framework_default = _pm_framework_default(
            " ".join([text, *existing_questions]), language_text
        )
        add(
            f"How should the project be packaged for handoff? Recommended default: "
            f"complete {framework_default} project with install/start script "
            "and run instructions."
        )

    # "build" deliberately excluded: it appears in almost every prompt on this
    # code-generation platform ("build a game/app") and is not itself a signal
    # that the user specified acceptance criteria.
    acceptance_tokens = ("test", "acceptance", "done", "verify", "lint", "playtest")
    if not specified_loop and not has_token(*acceptance_tokens):
        add(
            "What should count as done for acceptance? Recommended default: "
            "app builds, starts locally, and the main user flow can be manually verified."
        )

    return questions[:3]


def _build_structured_clarifying_questions(
    raw_structured: Any,
    clarifying_questions: list[str],
) -> list[dict[str, Any]]:
    """Build structured clarifying question objects with recommended defaults and option chips."""
    structured: list[dict[str, Any]] = []
    seen_questions: set[str] = set()

    if isinstance(raw_structured, list):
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
            structured.append(
                {
                    "id": _clean_text(item.get("id") or f"q{idx}", max_length=32) or f"q{idx}",
                    "question": q_text,
                    "recommended_default": rec_default,
                    "options": raw_options,
                    "impact": _clean_text(item.get("impact", ""), max_length=400),
                }
            )
            seen_questions.add(q_text.lower())

    for question_str in clarifying_questions[:5]:
        cleaned = str(question_str or "").strip()
        if not cleaned or cleaned.lower() in seen_questions:
            continue
        rec_default = ""
        question_part = cleaned
        match = re.search(
            r"\(?recommended\s+default\s*:\s*([^)]+?)\)?\.?$",
            cleaned,
            flags=re.IGNORECASE,
        )
        if match:
            rec_default = _clean_text(match.group(1), max_length=400)
            question_part = cleaned[: match.start()].strip().rstrip("—- ") or cleaned
        if any(s["question"].lower() == question_part.lower() for s in structured):
            continue
        options: list[str] = []
        if rec_default:
            options.append(f"{rec_default} (Recommended)")
        structured.append(
            {
                "id": f"q{len(structured) + 1}",
                "question": question_part,
                "recommended_default": rec_default,
                "options": options,
                "impact": "",
            }
        )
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


def _normalize_agent_choice(raw_value: Any, *, allowed_ids: set[str], fallback: str) -> str:
    candidate = _clean_text(raw_value, max_length=32).upper()
    return candidate if candidate in allowed_ids else fallback


def _strip_code_fences(value: str) -> str:
    text = value.strip()
    if not text.startswith("```"):
        return text
    lines = text.splitlines()
    if lines and lines[0].startswith("```"):
        lines = lines[1:]
    if lines and lines[-1].strip() == "```":
        lines = lines[:-1]
    return "\n".join(lines).strip()


def _safe_filename(value: Any, fallback: str) -> str:
    filename = _clean_text(value or fallback, max_length=96)
    filename = filename.replace("\\", "_").replace("/", "_").replace("..", "_").strip()
    return filename or fallback


def _priority(value: Any) -> str:
    priority = _clean_text(value or "MEDIUM", max_length=16).upper()
    if priority not in {"HIGH", "MEDIUM", "LOW"}:
        return "MEDIUM"
    return priority


def _cluster_id(index: int, domain: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", domain.strip().lower()).strip("-")
    return f"cluster-{index:02d}-{slug or 'general'}"


def _logicnode_payload(record: Any) -> dict[str, Any]:
    if not isinstance(record, dict):
        return {}
    nested = record.get("node")
    if isinstance(nested, dict):
        return nested
    return record


def _logicnode_text(value: Any, *keys: str, fallback: str = "") -> str:
    if not isinstance(value, dict):
        return fallback
    for key in keys:
        raw_candidate = value.get(key)
        if raw_candidate is None:
            continue
        candidate = _clean_text(raw_candidate, max_length=120)
        if candidate:
            return candidate
    nested = value.get("payload")
    if isinstance(nested, dict):
        for key in keys:
            raw_candidate = nested.get(key)
            if raw_candidate is None:
                continue
            candidate = _clean_text(raw_candidate, max_length=120)
            if candidate:
                return candidate
    return fallback


def _logicnode_sources(record: Any, payload: dict[str, Any]) -> list[str]:
    sources: list[str] = []
    for container in (record, payload):
        if not isinstance(container, dict):
            continue
        for key in ("node_id", "id", "logicnode_id"):
            raw_candidate = container.get(key)
            if raw_candidate is None:
                continue
            candidate = _clean_text(raw_candidate, max_length=96)
            if candidate and candidate not in sources:
                sources.append(candidate)
    return sources or ["unidentified-logicnode"]


def _logicnode_languages(record: Any, payload: dict[str, Any]) -> list[str]:
    languages: list[str] = []
    for container in (record, payload):
        if not isinstance(container, dict):
            continue
        for key in ("language", "target_language", "requested_target_language", "source_language"):
            raw_candidate = container.get(key)
            if raw_candidate is None:
                continue
            candidate = _clean_text(raw_candidate, max_length=32).lower()
            if candidate and candidate not in languages:
                languages.append(candidate)
    return languages[:6]


def _standard_node_id(index: int, domain: str, concept: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", f"{domain}-{concept}".strip().lower()).strip("-")
    return f"standard-node-{index:02d}-{slug or 'general'}"


def _pod_standard_coverage_verdict(
    *,
    logicnodes: list[dict[str, Any]],
    canonical_logicnodes: list[dict[str, Any]],
    source_code: str | None = None,
) -> dict[str, Any]:
    raw_count = len([node for node in logicnodes if isinstance(node, dict)])
    canonical_count = len(canonical_logicnodes)
    source_line_count = len([line for line in str(source_code or "").splitlines() if line.strip()])
    expected_minimum = max(1, min(20, source_line_count // 25)) if source_line_count else 1
    coverage_thin = canonical_count < expected_minimum or (raw_count > 0 and canonical_count == 0)
    duplicate_ratio = (
        round((max(0, raw_count - canonical_count) / raw_count), 4) if raw_count else 0.0
    )
    findings: list[str] = []
    if coverage_thin:
        findings.append(
            "Canonical LogicNode coverage is thin for the available source and pod evidence."
        )
    if raw_count > 0 and duplicate_ratio >= 0.85:
        findings.append("High duplicate-elimination ratio requires pod-manager review.")
    if not findings:
        findings.append("Canonical LogicNode coverage meets deterministic pod standard checks.")
    return {
        "schema_version": "pod_standard_coverage.v1",
        "raw_logicnode_count": raw_count,
        "canonical_logicnode_count": canonical_count,
        "source_line_count": source_line_count,
        "expected_minimum_canonical_logicnodes": expected_minimum,
        "duplicate_ratio": duplicate_ratio,
        "coverage_thin": coverage_thin,
        "findings": findings,
    }


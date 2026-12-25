"""Builder LLM preview provider helpers and offline preview generation for api-gateway."""

from __future__ import annotations

import re
import sys
import uuid
from datetime import UTC, datetime
from typing import Any, cast

from fastapi import HTTPException

from .schemas import BuilderPreviewRequest

_GEMINI_3_MODEL_PATTERN = re.compile(r"^gemini-(?:3(?:\.\d+)?|4(?:\.\d+)?|4-argon)(?:-|$)")


def _gw() -> Any:
    mod = sys.modules.get("api_gateway.main")
    if mod is None:
        import api_gateway.main as mod
    return mod


def normalize_builder_text(value: str) -> str:
    return " ".join(value.split())


def collect_distinct_lines(value: str, limit: int) -> list[str]:
    lines: list[str] = []
    for raw_line in value.splitlines():
        candidate = raw_line.strip().lstrip("-*").strip()
        if not candidate:
            continue
        if candidate in lines:
            continue
        lines.append(candidate)
        if len(lines) >= limit:
            break
    return lines


def build_offline_builder_preview(
    payload: BuilderPreviewRequest,
    *,
    source: str = "offline",
    notice: str | None = None,
) -> dict[str, Any]:
    normalized_request = normalize_builder_text(payload.request)
    constraints = [
        normalize_builder_text(item)
        for item in payload.constraints
        if isinstance(item, str) and normalize_builder_text(item)
    ][:5]
    key_constraint = constraints[0] if constraints else "Preserve existing architecture boundaries."

    response: dict[str, Any] = {
        "request_id": f"builder-{uuid.uuid4()}",
        "source": source,
        "generated_at": datetime.now(UTC).isoformat(),
        "plan": [
            {
                "title": "Scope and acceptance criteria",
                "description": f"Clarify boundaries for: {normalized_request[:180]}",
            },
            {
                "title": "Implementation slices",
                "description": (
                    "Deliver in thin vertical slices across API, UI, and persistence "
                    "with rollback safety."
                ),
            },
            {
                "title": "Validation and hardening",
                "description": "Add tests, lint, and production checks before merge.",
            },
        ],
        "diff_summary": [
            f"Proposed change request: {normalized_request[:220]}",
            f"Primary constraint: {key_constraint[:180]}",
            f"Viewport target: {payload.view_mode or 'desktop'}",
        ],
        "risk_notes": [
            "Verify backward compatibility for existing mission routes and payload contracts.",
            "Guard UI changes with loading/error states to avoid stale operator actions.",
            "Validate input sanitization and idempotency for mutation endpoints.",
        ],
        "test_plan": [
            "Add unit tests for parsing and route behavior.",
            "Run service tests, lint checks, and frontend build verification.",
            "Run smoke tests against local docker stack before release.",
        ],
    }
    if notice:
        response["notice"] = notice
    return response


def extract_openai_text(payload: dict[str, Any]) -> str | None:
    output_text = payload.get("output_text")
    if isinstance(output_text, str) and output_text.strip():
        return output_text.strip()
    if isinstance(output_text, list):
        collected = [item.strip() for item in output_text if isinstance(item, str) and item.strip()]
        if collected:
            return "\n".join(collected)

    output_items = payload.get("output")
    if isinstance(output_items, list):
        collected_parts: list[str] = []
        for item in output_items:
            if not isinstance(item, dict):
                continue
            content = item.get("content")
            if not isinstance(content, list):
                continue
            for block in content:
                if not isinstance(block, dict):
                    continue
                # Responses API content blocks carry text under "text" for
                # output_text blocks, but under "refusal" when the model
                # declines to answer -- without this, a refusal-only
                # response silently returns None with no diagnostic detail.
                text_value = block.get("text") or block.get("refusal")
                if isinstance(text_value, str) and text_value.strip():
                    collected_parts.append(text_value.strip())
        if collected_parts:
            return "\n".join(collected_parts)

    choices = payload.get("choices")
    if isinstance(choices, list) and choices:
        first = choices[0]
        if isinstance(first, dict):
            message = first.get("message")
            if isinstance(message, dict):
                content = message.get("content")
                if isinstance(content, str) and content.strip():
                    return content.strip()
    return None


def build_builder_prompt(payload: BuilderPreviewRequest) -> str:
    constraints_text = "\n".join(
        f"- {normalize_builder_text(item)}"
        for item in payload.constraints
        if isinstance(item, str) and normalize_builder_text(item)
    )
    user_prompt = payload.request
    if constraints_text:
        user_prompt = f"{payload.request}\n\nConstraints:\n{constraints_text}"
    if payload.view_mode:
        user_prompt = f"{user_prompt}\n\nViewport: {payload.view_mode}"
    return user_prompt


def extract_anthropic_text(payload: dict[str, Any]) -> str | None:
    content = payload.get("content")
    if not isinstance(content, list):
        return None

    collected: list[str] = []
    for item in content:
        if not isinstance(item, dict):
            continue
        if item.get("type") != "text":
            continue
        text = item.get("text")
        if isinstance(text, str) and text.strip():
            collected.append(text.strip())

    if collected:
        return "\n".join(collected)
    return None


def extract_gemini_text(payload: dict[str, Any]) -> str | None:
    candidates = payload.get("candidates")
    if not isinstance(candidates, list):
        return None

    collected: list[str] = []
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
                collected.append(text.strip())

    if collected:
        return "\n".join(collected)
    return None


def is_gemini_3_model(model: str) -> bool:
    # Matches "gemini-3", "gemini-3-*", and "gemini-3.<minor>-*" (e.g. "3.0",
    # "3.1", "3.5") so future minor releases aren't silently missed the way a
    # hardcoded "3.1-"/"3.5-" prefix list would miss "gemini-3.0-pro".
    normalized = model.strip().lower()
    return bool(_GEMINI_3_MODEL_PATTERN.match(normalized))


def to_gemini_thinking_level(reasoning_effort: str | None) -> str:
    effort = (reasoning_effort or "").strip().lower()
    if effort in {"none", "minimal", "low"}:
        return "low"
    if effort in {"high", "xhigh"}:
        return "high"
    return "medium"


def resolve_preview_model_route(provider: str, model: str | None) -> tuple[str, str | None]:
    gw = _gw()
    normalized_provider = provider.strip().lower()
    selected_model = model.strip() if isinstance(model, str) and model.strip() else None
    if selected_model is None:
        return normalized_provider, None
    resolved_provider = gw.ALLOWED_LLM_MODELS.get(selected_model)
    if resolved_provider is None:
        raise HTTPException(
            status_code=400,
            detail="model must be one of: " + ", ".join(sorted(gw.ALLOWED_LLM_MODELS)),
        )
    if normalized_provider not in {"offline", resolved_provider}:
        raise HTTPException(
            status_code=400,
            detail=f"model {selected_model} must use provider {resolved_provider}",
        )
    return resolved_provider, selected_model


async def openai_builder_preview(
    payload: BuilderPreviewRequest,
    *,
    model: str,
    reasoning_effort: str | None,
) -> dict[str, Any] | None:
    gw = _gw()
    user_prompt = build_builder_prompt(payload)

    request_payload: dict[str, Any] = {
        "model": model,
        "input": [
            {
                "role": "system",
                "content": (
                    "You are a software architect. Provide concise implementation guidance "
                    "for a local enterprise application."
                ),
            },
            {
                "role": "user",
                "content": user_prompt,
            },
        ],
    }
    if reasoning_effort:
        request_payload["reasoning"] = {"effort": reasoning_effort}
    headers = {
        "Authorization": f"Bearer {gw.OPENAI_API_KEY}",
        "Content-Type": "application/json",
    }

    try:
        async with gw.httpx.AsyncClient(timeout=gw.OPENAI_TIMEOUT_SECONDS) as client:
            response = await client.post(
                f"{gw.OPENAI_BASE_URL}/responses",
                json=request_payload,
                headers=headers,
            )
    except gw.httpx.RequestError as exc:
        gw.LOGGER.warning("openai preview request failed: %s", exc)
        return None

    if response.status_code >= 400:
        gw.LOGGER.warning(
            "openai preview returned non-success status: %s",
            response.status_code,
        )
        return None

    try:
        payload_json = response.json()
    except ValueError:
        gw.LOGGER.warning("openai preview returned non-json payload")
        return None

    llm_text = extract_openai_text(payload_json)
    if llm_text is None:
        gw.LOGGER.warning("openai preview response did not contain readable text")
        return None

    summary_lines = collect_distinct_lines(llm_text, 8)
    preview = build_offline_builder_preview(payload, source="openai")
    if summary_lines:
        preview["plan"][0]["description"] = summary_lines[0]
        preview["diff_summary"] = summary_lines[:4]
        if len(summary_lines) > 4:
            preview["risk_notes"] = summary_lines[4:7]
    preview["notice"] = "Generated from live LLM output."
    return preview


async def anthropic_builder_preview(
    payload: BuilderPreviewRequest,
    *,
    model: str,
    thinking_mode: str,
    thinking_budget: int,
) -> dict[str, Any] | None:
    gw = _gw()
    user_prompt = build_builder_prompt(payload)
    # Anthropic requires max_tokens > thinking.budget_tokens (thinking tokens
    # count against the same budget as the final answer). thinking_budget is
    # caller-configurable up to 65536 (BuilderPreviewRequest), so max_tokens
    # must scale with it, not stay fixed at 1200 -- otherwise every request
    # with a budget >= 1200 is rejected by Anthropic on every call.
    output_headroom = 1200
    max_tokens = output_headroom
    request_payload: dict[str, Any] = {
        "model": model,
        "messages": [{"role": "user", "content": user_prompt}],
    }
    if thinking_mode == "enabled":
        budget_tokens = max(1024, thinking_budget)
        max_tokens = budget_tokens + output_headroom
        request_payload["thinking"] = {
            "type": "enabled",
            "budget_tokens": budget_tokens,
        }
    elif thinking_mode == "adaptive":
        request_payload["thinking"] = {"type": "adaptive"}
    request_payload["max_tokens"] = max_tokens

    headers = {
        "x-api-key": gw.ANTHROPIC_API_KEY,
        "anthropic-version": gw.ANTHROPIC_VERSION,
        "Content-Type": "application/json",
    }

    try:
        async with gw.httpx.AsyncClient(timeout=gw.ANTHROPIC_TIMEOUT_SECONDS) as client:
            response = await client.post(
                f"{gw.ANTHROPIC_BASE_URL}/messages",
                json=request_payload,
                headers=headers,
            )
    except gw.httpx.RequestError as exc:
        gw.LOGGER.warning("anthropic preview request failed: %s", exc)
        return None

    if response.status_code >= 400:
        gw.LOGGER.warning(
            "anthropic preview returned non-success status: %s",
            response.status_code,
        )
        return None

    try:
        payload_json = response.json()
    except ValueError:
        gw.LOGGER.warning("anthropic preview returned non-json payload")
        return None

    llm_text = extract_anthropic_text(payload_json)
    if llm_text is None:
        gw.LOGGER.warning("anthropic preview response did not contain readable text")
        return None

    summary_lines = collect_distinct_lines(llm_text, 8)
    preview = build_offline_builder_preview(payload, source="anthropic")
    if summary_lines:
        preview["plan"][0]["description"] = summary_lines[0]
        preview["diff_summary"] = summary_lines[:4]
        if len(summary_lines) > 4:
            preview["risk_notes"] = summary_lines[4:7]
    preview["notice"] = "Generated from live LLM output."
    return preview


async def gemini_builder_preview(
    payload: BuilderPreviewRequest,
    *,
    model: str,
    thinking_budget: int,
    thinking_level: str | None,
) -> dict[str, Any] | None:
    gw = _gw()
    user_prompt = build_builder_prompt(payload)
    generation_config: dict[str, Any] = {
        "temperature": 0.2,
        "maxOutputTokens": 1200,
    }
    if is_gemini_3_model(model):
        generation_config["thinkingConfig"] = {
            "thinkingLevel": to_gemini_thinking_level(thinking_level),
        }
    elif thinking_budget >= 0:
        generation_config["thinkingConfig"] = {"thinkingBudget": thinking_budget}

    request_payload = {
        "contents": [{"parts": [{"text": user_prompt}]}],
        "generationConfig": generation_config,
    }
    try:
        async with gw.httpx.AsyncClient(timeout=gw.GEMINI_TIMEOUT_SECONDS) as client:
            response = await client.post(
                f"{gw.GEMINI_BASE_URL}/models/{model}:generateContent",
                json=request_payload,
                headers={
                    "Content-Type": "application/json",
                    "x-goog-api-key": gw.GEMINI_API_KEY,
                },
            )
    except Exception as exc:
        gw.LOGGER.warning("gemini preview request failed: %s", type(exc).__name__)
        return None

    if response.status_code >= 400:
        gw.LOGGER.warning(
            "gemini preview returned non-success status: %s",
            response.status_code,
        )
        return None

    try:
        payload_json = response.json()
    except ValueError:
        gw.LOGGER.warning("gemini preview returned non-json payload")
        return None

    llm_text = extract_gemini_text(payload_json)
    if llm_text is None:
        gw.LOGGER.warning("gemini preview response did not contain readable text")
        return None

    summary_lines = collect_distinct_lines(llm_text, 8)
    preview = build_offline_builder_preview(payload, source="gemini")
    if summary_lines:
        preview["plan"][0]["description"] = summary_lines[0]
        preview["diff_summary"] = summary_lines[:4]
        if len(summary_lines) > 4:
            preview["risk_notes"] = summary_lines[4:7]
    preview["notice"] = "Generated from live LLM output."
    return preview


async def dispatch_llm_preview(
    payload: BuilderPreviewRequest,
    provider: str,
    selected_model: str | None,
) -> dict[str, Any] | None:
    """Unified LLM preview dispatcher."""
    gw = _gw()
    if provider == "openai":
        if not gw.OPENAI_API_KEY:
            return None
        return cast(
            dict[str, Any] | None,
            await gw._openai_builder_preview(
                payload,
                model=selected_model or gw.OPENAI_MODEL,
                reasoning_effort=payload.reasoning_effort or gw.OPENAI_REASONING_EFFORT,
            ),
        )
    if provider == "anthropic":
        if not gw.ANTHROPIC_API_KEY:
            return None
        return cast(
            dict[str, Any] | None,
            await gw._anthropic_builder_preview(
                payload,
                model=selected_model or gw.ANTHROPIC_MODEL,
                thinking_mode=gw.ANTHROPIC_THINKING_MODE,
                thinking_budget=(
                    payload.thinking_budget
                    if payload.thinking_budget is not None
                    else gw.ANTHROPIC_THINKING_BUDGET_TOKENS
                ),
            ),
        )
    if provider == "gemini":
        if not gw.GEMINI_API_KEY:
            return None
        resolved_gemini_model = str(selected_model or gw.GEMINI_MODEL or "").strip()
        if resolved_gemini_model.lower() in {"", "auto", "tiered", "gemini-4-tiered"}:
            resolved_gemini_model = "gemini-4-neon"
        return cast(
            dict[str, Any] | None,
            await gw._gemini_builder_preview(
                payload,
                model=resolved_gemini_model,
                thinking_budget=(
                    payload.thinking_budget
                    if payload.thinking_budget is not None
                    else gw.GEMINI_THINKING_BUDGET
                ),
                thinking_level=payload.reasoning_effort or gw.GEMINI_THINKING_LEVEL,
            ),
        )
    return None

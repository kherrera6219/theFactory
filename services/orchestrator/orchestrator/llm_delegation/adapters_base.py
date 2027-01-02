"""Shared multi-turn adapter data models, outbound safety helpers, and base class."""

from __future__ import annotations

import asyncio
import copy
import json
import logging
import time
from dataclasses import asdict, dataclass, field
from typing import Any

from shared_runtime.pii_guard import redact_pii

from .capabilities import ModelCapabilities, get_model_capabilities
from .config import (
    _record_usage_event,
    current_agent_id,
    current_mission_id,
    current_settings,
)
from .health import (
    _record_provider_health,
    is_circuit_open,
    record_failure,
    record_quota_exhausted,
    record_success,
    release_half_open_probe,
)
from .providers_http import _LAST_NON_PROVIDER_FAILURE, _LAST_QUOTA_EXHAUSTED

LOGGER = logging.getLogger(__name__)


def _adapters_mod() -> Any:
    from . import adapters as mod

    return mod


def _pkg() -> Any:
    from .. import llm_delegation as pkg

    return pkg


@dataclass(frozen=True, slots=True)
class ToolDefinition:
    """Normalized JSON-Schema tool specification passed to provider adapters."""

    name: str
    description: str
    parameters: dict[str, Any] = field(
        default_factory=lambda: {"type": "object", "properties": {}}
    )


@dataclass(frozen=True, slots=True)
class ToolCall:
    """Normalized client tool invocation requested by an LLM."""

    id: str
    name: str
    arguments: dict[str, Any] = field(default_factory=dict)
    raw_arguments: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """Serialize the tool call to a JSON-safe dictionary."""
        return {
            "id": self.id,
            "name": self.name,
            "arguments": copy.deepcopy(self.arguments),
        }


@dataclass(frozen=True, slots=True)
class ServerToolUse:
    """Normalized provider-hosted tool call observed in a model turn."""

    id: str
    name: str
    tool_type: str
    input: dict[str, Any] = field(default_factory=dict)
    output: Any = None

    def to_dict(self) -> dict[str, Any]:
        """Serialize the server tool invocation to a dictionary."""
        return asdict(self)


@dataclass(frozen=True, slots=True)
class Citation:
    """Grounded source citation returned by a model or hosted search tool."""

    url: str
    title: str = ""
    snippet: str = ""

    def to_dict(self) -> dict[str, Any]:
        """Serialize the citation to a dictionary."""
        return asdict(self)


@dataclass(frozen=True, slots=True)
class TokenUsage:
    """Normalized token accounting for one provider turn."""

    input_tokens: int = 0
    output_tokens: int = 0
    cached_input_tokens: int = 0
    cache_write_tokens: int = 0
    thinking_tokens: int = 0
    total_tokens: int = 0

    def to_dict(self) -> dict[str, int]:
        """Serialize token counts to a dictionary."""
        return asdict(self)


@dataclass
class AssistantTurn:
    """Structured response from one multi-turn provider invocation."""

    provider: str
    model: str
    text: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    server_tool_uses: list[ServerToolUse] = field(default_factory=list)
    citations: list[Citation] = field(default_factory=list)
    stop_reason: str = "stop"
    usage: TokenUsage = field(default_factory=TokenUsage)
    raw_blocks: list[dict[str, Any]] = field(default_factory=list)
    thinking_blocks: list[dict[str, Any]] = field(default_factory=list)
    raw_response: dict[str, Any] = field(default_factory=dict)
    safety_flags: list[str] = field(default_factory=list)

    @property
    def has_tool_calls(self) -> bool:
        """Return True when the model requested at least one client tool call."""
        return bool(self.tool_calls)


def _safe_json_dict(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return copy.deepcopy(value)
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped:
            return {}
        try:
            parsed = json.loads(stripped)
            if isinstance(parsed, dict):
                return parsed
            return {"value": parsed}
        except json.JSONDecodeError:
            return {"_raw": stripped}
    return {}


def _scrub_outbound_text(text: str, call_context: str) -> tuple[str, bool]:
    """Redact PII and apply llm_safety outbound scan. Returns (clean_text, allowed)."""
    if not text:
        return "", True
    pkg = _adapters_mod()._pkg()
    block_enabled = bool(getattr(pkg, "LLM_SAFETY_BLOCK_ENABLED", False))
    from ..llm_safety import check_outbound_prompt, sanitize_outbound_prompt  # noqa: PLC0415

    if block_enabled:
        if raw_violations := check_outbound_prompt(text, call_context):
            LOGGER.warning("LLM safety outbound violations [%s]: %s", call_context, raw_violations)
            return "", False
    cleaned, _ = redact_pii(text)
    violations = check_outbound_prompt(cleaned, call_context)
    if violations:
        LOGGER.warning("LLM safety outbound violations [%s]: %s", call_context, violations)
        if block_enabled:
            return "", False
        cleaned = sanitize_outbound_prompt(cleaned)
    return cleaned, True


def _scrub_nested_outbound(
    value: Any, call_context: str, *, depth: int = 0
) -> tuple[Any, bool]:
    """Recursively scrub strings in nested provider payloads (Gemini parts, OpenAI outputs)."""
    if depth > 12:
        return value, True
    if isinstance(value, str):
        return _scrub_outbound_text(value, call_context)
    if isinstance(value, list):
        out_list: list[Any] = []
        for item in value:
            cleaned, ok = _scrub_nested_outbound(item, call_context, depth=depth + 1)
            if not ok:
                return [], False
            out_list.append(cleaned)
        return out_list, True
    if isinstance(value, dict):
        out_dict: dict[str, Any] = {}
        for k, v in value.items():
            cleaned, ok = _scrub_nested_outbound(v, call_context, depth=depth + 1)
            if not ok:
                return {}, False
            out_dict[k] = cleaned
        return out_dict, True
    return value, True


def _sanitize_content_blocks(
    content: list[Any], call_context: str
) -> tuple[list[Any], bool]:
    new_blocks: list[Any] = []
    for block in content:
        if not isinstance(block, dict):
            new_blocks.append(block)
            continue
        b_copy = copy.deepcopy(block)
        key = "text" if b_copy.get("type") == "text" else ("content" if b_copy.get("type") == "tool_result" else "")
        if key and isinstance(b_copy.get(key), str):
            clean_val, allowed = _scrub_outbound_text(b_copy[key], call_context)
            if not allowed:
                return [], False
            b_copy[key] = clean_val
        elif key and isinstance(b_copy.get(key), (list, dict)):
            clean_nested, allowed = _scrub_nested_outbound(b_copy[key], call_context)
            if not allowed:
                return [], False
            b_copy[key] = clean_nested
        new_blocks.append(b_copy)
    return new_blocks, True


def _sanitize_single_message(
    msg: dict[str, Any], call_context: str
) -> tuple[dict[str, Any], bool]:
    cloned = copy.deepcopy(msg)
    content = cloned.get("content")
    if isinstance(content, str):
        clean_text, ok = _scrub_outbound_text(content, call_context)
        if not ok:
            return {}, False
        cloned["content"] = clean_text
    elif isinstance(content, list):
        clean_blocks, ok = _sanitize_content_blocks(content, call_context)
        if not ok:
            return {}, False
        cloned["content"] = clean_blocks
    # Scrub Gemini parts/functionResponse and OpenAI function_call_output/responses_output
    for nested_key in ("parts", "output", "responses_output"):
        if nested_key in cloned and cloned[nested_key] is not None:
            clean_val, ok = _scrub_nested_outbound(cloned[nested_key], call_context)
            if not ok:
                return {}, False
            cloned[nested_key] = clean_val
    return cloned, True


def _sanitize_messages_for_outbound(
    messages: list[dict[str, Any]],
    call_context: str,
) -> tuple[list[dict[str, Any]], bool]:
    sanitized: list[dict[str, Any]] = []
    for msg in messages:
        if not isinstance(msg, dict):
            continue
        cleaned, ok = _sanitize_single_message(msg, call_context)
        if not ok:
            return [], False
        sanitized.append(cleaned)
    return sanitized, True


def _flag_inbound_turn_safety(turn: AssistantTurn, call_context: str) -> None:
    from ..llm_safety import (  # noqa: PLC0415
        check_inbound_response,
        get_blocking_inbound_flags,
    )

    scan_parts = [turn.text] if turn.text else []
    for tc in turn.tool_calls:
        if tc.raw_arguments:
            scan_parts.append(tc.raw_arguments)
        elif tc.arguments:
            scan_parts.append(json.dumps(tc.arguments, ensure_ascii=False))
    if not scan_parts:
        return
    if inbound_flags := check_inbound_response("\n".join(scan_parts), call_context):
        LOGGER.warning("LLM safety inbound flags [%s]: %s", call_context, inbound_flags)
        turn.safety_flags = inbound_flags
        if blocking := get_blocking_inbound_flags(inbound_flags):
            LOGGER.warning(
                "LLM safety blocking hijacked turn/tool calls [%s]: %s",
                call_context,
                blocking,
            )
            turn.tool_calls = []
            turn.stop_reason = "safety_blocked"


def _record_turn_telemetry(
    *,
    provider: str,
    model: str,
    elapsed_seconds: float,
    turn: AssistantTurn | None,
    route: str,
) -> None:
    adp = _adapters_mod()
    rec_health = getattr(adp, "_record_provider_health", _record_provider_health)
    rec_usage = getattr(adp, "_record_usage_event", _record_usage_event)
    try:
        rec_health(
            provider=provider,
            model=model,
            latency_ms=elapsed_seconds * 1000.0,
            success=turn is not None,
        )
    except Exception:
        LOGGER.warning("failed to record adapter provider health", exc_info=True)
    try:
        from .metrics import record_llm_request  # noqa: PLC0415

        record_llm_request(
            provider=provider,
            model=model,
            agent_id=current_agent_id.get() or "unknown",
            status="success" if turn is not None else "error",
            duration_seconds=elapsed_seconds,
        )
    except Exception:
        LOGGER.warning("failed to record adapter llm metric", exc_info=True)

    usage = turn.usage if turn is not None else TokenUsage()
    rec_usage(
        current_settings.get(),
        current_mission_id.get(),
        current_agent_id.get(),
        provider,
        model,
        usage.input_tokens,
        usage.output_tokens,
        turn is not None,
        route,
        thinking_tokens=usage.thinking_tokens,
        duration_ms=int(round(elapsed_seconds * 1000)),
        cached_input_tokens=usage.cached_input_tokens,
        cache_write_tokens=usage.cache_write_tokens,
    )


class ProviderAdapter:
    """Base multi-turn provider adapter protocol & shared telemetry wrapper."""

    provider_name: str = "openai"

    def __init__(self, model: str | None = None, *, provider: str | None = None) -> None:
        self.provider = (provider or self.provider_name).strip().lower()
        self.capabilities: ModelCapabilities = get_model_capabilities(self.provider, model)
        self.model = self.capabilities.model

    def _resolve_api_key(self) -> str:
        return ""

    async def _invoke(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: list[ToolDefinition],
        native_tools: list[str],
        tool_choice: str | dict[str, Any] | None,
        max_output_tokens: int | None,
        thinking: dict[str, Any] | bool | None,
        response_schema: dict[str, Any] | None,
        stream: bool,
        system_prompt: str | None,
        call_context: str,
    ) -> AssistantTurn | None:
        raise NotImplementedError

    def _settle_circuit_outcome(self, turn: AssistantTurn | None, call_context: str) -> None:
        adp = _adapters_mod()
        rec_success = getattr(adp, "record_success", record_success)
        rec_failure = getattr(adp, "record_failure", record_failure)
        if turn is not None:
            _flag_inbound_turn_safety(turn, call_context)
            rec_success(self.provider)
            return
        if quota_reason := _LAST_QUOTA_EXHAUSTED.get():
            record_quota_exhausted(self.provider, quota_reason)
        elif _LAST_NON_PROVIDER_FAILURE.get():
            release_half_open_probe(self.provider)
        else:
            rec_failure(self.provider)

    async def _preflight_send(
        self,
        messages: list[dict[str, Any]],
        *,
        system_prompt: str | None,
        max_output_tokens: int | None,
        call_context: str,
    ) -> tuple[bool, str | None, list[dict[str, Any]], str, str]:
        from .providers import (  # noqa: PLC0415
            _enforce_local_only_policy,
            _reserve_mission_spend_if_needed,
        )

        _enforce_local_only_policy(self.provider, call_context=call_context)
        clean_system = system_prompt
        if clean_system:
            clean_system, sys_ok = _scrub_outbound_text(clean_system, call_context)
            if not sys_ok:
                return False, None, [], "", ""
        clean_messages, msgs_ok = _sanitize_messages_for_outbound(messages, call_context)
        if not msgs_ok:
            return False, None, [], "", ""
        serialized_prompt = json.dumps(clean_messages, default=str)
        allowed, res_mid, res_id = await _reserve_mission_spend_if_needed(
            self.provider,
            self.model,
            serialized_prompt,
            max_output_tokens,
            call_context,
            system_prompt=clean_system,
        )
        if not allowed:
            return False, None, [], "", ""
        return True, clean_system, clean_messages, res_mid, res_id

    @staticmethod
    async def _release_spend_reservation(res_mid: str, res_id: str) -> None:
        if not (res_mid and res_id):
            return
        try:
            from ..llm_cost_ledger import release_mission_spend_reservation  # noqa: PLC0415

            await release_mission_spend_reservation(
                res_mid,
                res_id,
                settings=current_settings.get(),
            )
        except Exception:
            LOGGER.warning("failed to release adapter spend reservation", exc_info=True)

    async def _finalize_spend_reservation(
        self,
        res_mid: str,
        res_id: str,
        *,
        turn: AssistantTurn | None,
        ambiguous_reason: str = "",
    ) -> None:
        if not (res_mid and res_id):
            return
        active_settings = current_settings.get()
        try:
            if ambiguous_reason:
                from ..llm_cost_ledger import mark_mission_spend_ambiguous  # noqa: PLC0415

                marked = await mark_mission_spend_ambiguous(
                    res_mid,
                    res_id,
                    reason=ambiguous_reason,
                    settings=active_settings,
                )
                if not marked:
                    LOGGER.warning(
                        "holding adapter spend reservation %s/%s as ambiguous after mark_mission_spend_ambiguous returned False (reason=%s)",
                        res_mid,
                        res_id,
                        ambiguous_reason[:120],
                    )
                return
            if turn is not None:
                from ..llm_cost_ledger import (  # noqa: PLC0415
                    estimate_cost_with_cache_breakdown,
                    settle_mission_spend_reservation,
                )

                breakdown = estimate_cost_with_cache_breakdown(
                    self.provider,
                    self.model,
                    turn.usage.input_tokens,
                    turn.usage.output_tokens,
                    thinking_tokens=turn.usage.thinking_tokens,
                    cached_input_tokens=turn.usage.cached_input_tokens,
                    cache_write_tokens=turn.usage.cache_write_tokens,
                )
                if breakdown.get("pricing_known") and breakdown.get("cost_usd") is not None:
                    await settle_mission_spend_reservation(
                        res_mid,
                        res_id,
                        actual_usd=float(breakdown["cost_usd"]),
                        settings=active_settings,
                    )
                    return
            await self._release_spend_reservation(res_mid, res_id)
        except Exception:
            LOGGER.warning("failed to finalize adapter spend reservation", exc_info=True)

    async def send(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: list[ToolDefinition] | None = None,
        native_tools: list[str] | None = None,
        tool_choice: str | dict[str, Any] | None = None,
        max_output_tokens: int | None = None,
        thinking: dict[str, Any] | bool | None = None,
        response_schema: dict[str, Any] | None = None,
        stream: bool = False,
        system_prompt: str | None = None,
        call_context: str = "agent_harness",
    ) -> AssistantTurn | None:
        """Send a multi-turn conversation payload and return an ``AssistantTurn``."""
        ok, clean_system, clean_messages, res_mid, res_id = await self._preflight_send(
            messages,
            system_prompt=system_prompt,
            max_output_tokens=max_output_tokens,
            call_context=call_context,
        )
        if not ok:
            return None

        adp = _adapters_mod()
        circuit_open = getattr(adp, "is_circuit_open", is_circuit_open)
        rec_telemetry = getattr(adp, "_record_turn_telemetry", _record_turn_telemetry)

        if circuit_open(self.provider):
            LOGGER.warning("%s skipping provider — circuit breaker open", call_context)
            await self._release_spend_reservation(res_mid, res_id)
            return None

        _LAST_QUOTA_EXHAUSTED.set("")
        _LAST_NON_PROVIDER_FAILURE.set("")
        t0 = time.monotonic()
        turn: AssistantTurn | None = None
        settled = False
        ambiguous_reason = ""
        cancelled = False
        try:
            try:
                turn = await self._invoke(
                    clean_messages,
                    tools=list(tools or []),
                    native_tools=list(native_tools or []),
                    tool_choice=tool_choice,
                    max_output_tokens=max_output_tokens,
                    thinking=thinking,
                    response_schema=response_schema,
                    stream=stream,
                    system_prompt=clean_system,
                    call_context=call_context,
                )
            except asyncio.CancelledError:
                cancelled = True
                ambiguous_reason = "CancelledError: cancelled mid-flight"
                raise
            except Exception as exc:
                from .providers import _is_ambiguous_provider_error  # noqa: PLC0415

                if _is_ambiguous_provider_error(exc):
                    ambiguous_reason = f"{type(exc).__name__}: {str(exc)[:200]}"
                LOGGER.warning("%s adapter invoke failed: %s", call_context, type(exc).__name__)
                turn = None

            elapsed = max(0.0, time.monotonic() - t0)
            self._settle_circuit_outcome(turn, call_context)
            settled = True
            rec_telemetry(
                provider=self.provider,
                model=self.model,
                elapsed_seconds=elapsed,
                turn=turn,
                route=f"adapter:{self.provider}",
            )
            return turn
        finally:
            if not settled:
                release_half_open_probe(self.provider)
            finalize_coro = self._finalize_spend_reservation(
                res_mid,
                res_id,
                turn=turn,
                ambiguous_reason=ambiguous_reason,
            )
            if cancelled:
                try:
                    await asyncio.shield(finalize_coro)
                except asyncio.CancelledError:
                    pass
            else:
                await finalize_coro

    def build_assistant_message(self, turn: AssistantTurn) -> dict[str, Any]:
        """Convert an ``AssistantTurn`` into a replayable assistant history message."""
        return {
            "role": "assistant",
            "content": turn.text,
            "tool_calls": [
                {
                    "id": tc.id,
                    "type": "function",
                    "function": {
                        "name": tc.name,
                        "arguments": json.dumps(tc.arguments),
                    },
                }
                for tc in turn.tool_calls
            ],
        }

    def build_tool_results_messages(
        self,
        turn: AssistantTurn,
        tool_results: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        """Format executed tool results for the next turn in this provider's protocol."""
        del turn
        return [
            {
                "role": "tool",
                "tool_call_id": str(item.get("tool_call_id") or ""),
                "name": str(item.get("name") or ""),
                "content": str(item.get("output_text") or ""),
            }
            for item in tool_results
        ]

"""Shared multi-turn adapter data models, outbound safety helpers, and base class."""

from __future__ import annotations

import copy
import importlib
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
    current_settings,
)
from .health import (
    _record_provider_health,
    is_circuit_open,
    record_failure,
    record_success,
)

LOGGER = logging.getLogger(__name__)


def _adapters_mod() -> Any:
    return importlib.import_module(f"{__package__}.adapters")


def _pkg() -> Any:
    return importlib.import_module(__package__)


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
    cleaned, _ = redact_pii(text)
    from ..llm_safety import check_outbound_prompt, sanitize_outbound_prompt  # noqa: PLC0415

    violations = check_outbound_prompt(cleaned, call_context)
    if violations:
        LOGGER.warning("LLM safety outbound violations [%s]: %s", call_context, violations)
        if bool(getattr(pkg, "LLM_SAFETY_BLOCK_ENABLED", False)):
            return "", False
        cleaned = sanitize_outbound_prompt(cleaned)
    return cleaned, True


def _sanitize_messages_for_outbound(
    messages: list[dict[str, Any]],
    call_context: str,
) -> tuple[list[dict[str, Any]], bool]:
    sanitized: list[dict[str, Any]] = []
    for msg in messages:
        if not isinstance(msg, dict):
            continue
        cloned = copy.deepcopy(msg)
        content = cloned.get("content")
        if isinstance(content, str):
            clean_text, allowed = _scrub_outbound_text(content, call_context)
            if not allowed:
                return [], False
            cloned["content"] = clean_text
        elif isinstance(content, list):
            new_blocks: list[Any] = []
            for block in content:
                if isinstance(block, dict):
                    b_copy = copy.deepcopy(block)
                    if b_copy.get("type") == "text" and isinstance(
                        b_copy.get("text"), str
                    ):
                        clean_b, allowed = _scrub_outbound_text(
                            b_copy["text"], call_context
                        )
                        if not allowed:
                            return [], False
                        b_copy["text"] = clean_b
                    elif b_copy.get("type") == "tool_result" and isinstance(
                        b_copy.get("content"), str
                    ):
                        clean_r, allowed = _scrub_outbound_text(
                            b_copy["content"], call_context
                        )
                        if not allowed:
                            return [], False
                        b_copy["content"] = clean_r
                    new_blocks.append(b_copy)
                else:
                    new_blocks.append(block)
            cloned["content"] = new_blocks
        sanitized.append(cloned)
    return sanitized, True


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
        None,
        None,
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
        adp = _adapters_mod()
        circuit_open = getattr(adp, "is_circuit_open", is_circuit_open)
        rec_success = getattr(adp, "record_success", record_success)
        rec_failure = getattr(adp, "record_failure", record_failure)
        rec_telemetry = getattr(adp, "_record_turn_telemetry", _record_turn_telemetry)

        if circuit_open(self.provider):
            LOGGER.warning(
                "%s skipping provider — circuit breaker open",
                call_context,
            )
            return None

        clean_system = system_prompt
        if clean_system:
            clean_system, sys_ok = _scrub_outbound_text(clean_system, call_context)
            if not sys_ok:
                return None

        clean_messages, msgs_ok = _sanitize_messages_for_outbound(messages, call_context)
        if not msgs_ok:
            return None

        t0 = time.monotonic()
        turn: AssistantTurn | None = None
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
        except Exception as exc:
            LOGGER.warning(
                "%s adapter invoke failed: %s",
                call_context,
                type(exc).__name__,
            )
            turn = None

        elapsed = max(0.0, time.monotonic() - t0)
        if turn is not None:
            from ..llm_safety import check_inbound_response  # noqa: PLC0415

            scan_parts = [turn.text] if turn.text else []
            for tc in turn.tool_calls:
                if tc.raw_arguments:
                    scan_parts.append(tc.raw_arguments)
                elif tc.arguments:
                    scan_parts.append(json.dumps(tc.arguments, ensure_ascii=False))
            if scan_parts:
                inbound_flags = check_inbound_response(
                    "\n".join(scan_parts), call_context
                )
                if inbound_flags:
                    LOGGER.warning(
                        "LLM safety inbound flags [%s]: %s",
                        call_context,
                        inbound_flags,
                    )
                    turn.safety_flags = inbound_flags
            rec_success(self.provider)
        else:
            rec_failure(self.provider)

        rec_telemetry(
            provider=self.provider,
            model=self.model,
            elapsed_seconds=elapsed,
            turn=turn,
            route=f"adapter:{self.provider}",
        )
        return turn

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

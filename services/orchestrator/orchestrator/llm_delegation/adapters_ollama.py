"""Local Ollama / vLLM chat-tools multi-turn provider adapter."""

from __future__ import annotations

import copy
import ipaddress
import logging
import os
import uuid
from typing import Any
from urllib.parse import urlparse

from .adapters_base import (
    AssistantTurn,
    ProviderAdapter,
    TokenUsage,
    ToolCall,
    ToolDefinition,
    _adapters_mod,
    _safe_json_dict,
)

LOGGER = logging.getLogger(__name__)

ALLOWED_OLLAMA_API_PATHS: frozenset[str] = frozenset(
    {"/api/chat", "/api/generate", "/api/tags", "/api/embeddings"}
)
_LOOPBACK_HOSTS: frozenset[str] = frozenset({"localhost", "127.0.0.1", "::1"})
_TRUTHY_VALUES: frozenset[str] = frozenset({"1", "true", "yes", "on"})


def _is_loopback_host(host: str) -> bool:
    lowered = host.strip().lower().rstrip(".")
    if lowered in _LOOPBACK_HOSTS:
        return True
    try:
        return ipaddress.ip_address(lowered).is_loopback
    except ValueError:
        return False


def _parse_and_validate_ollama_url(raw: str) -> str:
    if any(ch in raw for ch in ("\\", "\t", "\r", "\n")) or any(
        ord(ch) < 32 or ord(ch) == 127 for ch in raw
    ):
        raise ValueError("unsafe characters or backslashes are not allowed in Ollama base URL")
    try:
        parsed = urlparse(raw)
        port = parsed.port
    except ValueError as exc:
        raise ValueError(f"invalid Ollama base URL: {exc}") from exc
    if port is not None and not (1 <= port <= 65535):
        raise ValueError(f"invalid Ollama base URL port: {port}")
    if parsed.scheme.lower() not in {"http", "https"}:
        raise ValueError(f"unsupported Ollama URL scheme: {parsed.scheme!r}")
    if parsed.username is not None or parsed.password is not None:
        raise ValueError("credentials are not allowed in Ollama base URL")
    if parsed.query or parsed.fragment:
        raise ValueError("query and fragment are not allowed in Ollama base URL")
    if parsed.path not in {"", "/"}:
        raise ValueError("path is not allowed in Ollama base URL")
    host = (parsed.hostname or "").strip()
    if not host:
        raise ValueError("Ollama base URL must include a hostname")
    return host


def validate_ollama_base_url(
    base_url: str,
    *,
    local_only_enforced: bool = False,
) -> str:
    """Validate an Ollama base URL against scheme, credential, and loopback rules."""
    enforced = local_only_enforced or (
        os.getenv("LOCAL_ONLY_LLM_ENFORCED", "").strip().lower() in _TRUTHY_VALUES
    )
    raw_input = str(base_url or "")
    if any(ch in raw_input for ch in ("\\", "\t", "\r", "\n")) or any(
        ord(ch) < 32 or ord(ch) == 127 for ch in raw_input
    ):
        raise ValueError("unsafe characters or backslashes are not allowed in Ollama base URL")
    raw = raw_input.strip()
    if not raw:
        raise ValueError("OLLAMA_BASE_URL must be non-empty")
    host = _parse_and_validate_ollama_url(raw)
    if enforced and not _is_loopback_host(host):
        raise ValueError(
            f"non-loopback Ollama host {host!r} rejected under LOCAL_ONLY_LLM_ENFORCED"
        )
    return raw.rstrip("/")


class OllamaAdapter(ProviderAdapter):
    """Local Ollama / vLLM chat-tools adapter."""

    provider_name = "ollama"

    @staticmethod
    def _extract_ollama_message(raw_data: dict[str, Any]) -> dict[str, Any]:
        msg = raw_data.get("message")
        if isinstance(msg, dict):
            return msg
        choices = raw_data.get("choices")
        if isinstance(choices, list) and choices and isinstance(choices[0], dict):
            choice_msg = choices[0].get("message")
            if isinstance(choice_msg, dict):
                return choice_msg
        return {}

    @staticmethod
    def _parse_ollama_tool_calls(raw_calls: Any) -> list[ToolCall]:
        tool_calls: list[ToolCall] = []
        for idx, tc in enumerate(raw_calls or []):
            if not isinstance(tc, dict):
                continue
            raw_fn = tc.get("function")
            fn: dict[str, Any] = raw_fn if isinstance(raw_fn, dict) else tc
            raw_args = fn.get("arguments")
            tool_calls.append(ToolCall(
                id=str(tc.get("id") or f"ollama_{uuid.uuid4().hex[:6]}_{idx}"),
                name=str(fn.get("name") or ""),
                arguments=_safe_json_dict(raw_args),
                raw_arguments=raw_args if isinstance(raw_args, str) else None,
            ))
        return tool_calls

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
        del native_tools, tool_choice, thinking, stream
        pkg = _adapters_mod()._pkg()
        chat_messages = (
            [{"role": "system", "content": system_prompt}] if system_prompt else []
        ) + [copy.deepcopy(m) for m in messages if isinstance(m, dict)]
        payload: dict[str, Any] = {"model": self.model, "messages": chat_messages, "stream": False}
        if tools and self.capabilities.supports_tools:
            payload["tools"] = [
                {"type": "function", "function": {"name": t.name, "description": t.description, "parameters": copy.deepcopy(t.parameters)}}
                for t in tools
            ]
        if response_schema:
            payload["format"] = copy.deepcopy(response_schema)
        if max_output_tokens is not None:
            payload["options"] = {"num_predict": int(max_output_tokens)}
        base_url = validate_ollama_base_url(
            str(getattr(pkg, "OLLAMA_BASE_URL", "http://localhost:11434"))
        )
        timeout = float(getattr(pkg, "OLLAMA_TIMEOUT_SECONDS", 60.0))
        response = await pkg._post_with_retry(
            f"{base_url}/api/chat", json_payload=payload,
            headers={"content-type": "application/json"}, timeout=timeout, call_context=call_context,
        )
        if response is None or response.status_code >= 400:
            if response is not None:
                LOGGER.warning("%s ollama returned status %s", call_context, response.status_code)
            return None
        raw_data = response.json()
        if not isinstance(raw_data, dict):
            return None
        msg = self._extract_ollama_message(raw_data)
        text = str(msg.get("content") or raw_data.get("response") or "").strip()
        tool_calls = self._parse_ollama_tool_calls(msg.get("tool_calls"))
        inp = int(raw_data.get("prompt_eval_count") or 0)
        out = int(raw_data.get("eval_count") or 0)
        return AssistantTurn(
            provider=self.provider, model=self.model, text=text, tool_calls=tool_calls,
            stop_reason="tool_use" if tool_calls else str(raw_data.get("done_reason") or "stop"),
            usage=TokenUsage(input_tokens=inp, output_tokens=out, total_tokens=inp + out),
            raw_response=raw_data,
        )

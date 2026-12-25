"""Local Ollama / vLLM chat-tools multi-turn provider adapter."""

from __future__ import annotations

import copy
import logging
import uuid
from typing import Any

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


class OllamaAdapter(ProviderAdapter):
    """Local Ollama / vLLM chat-tools adapter."""

    provider_name = "ollama"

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
        chat_messages: list[dict[str, Any]] = []
        if system_prompt:
            chat_messages.append({"role": "system", "content": system_prompt})
        for msg in messages:
            if not isinstance(msg, dict):
                continue
            chat_messages.append(copy.deepcopy(msg))

        payload: dict[str, Any] = {
            "model": self.model,
            "messages": chat_messages,
            "stream": False,
        }
        if tools and self.capabilities.supports_tools:
            payload["tools"] = [
                {
                    "type": "function",
                    "function": {
                        "name": t.name,
                        "description": t.description,
                        "parameters": copy.deepcopy(t.parameters),
                    },
                }
                for t in tools
            ]
        if response_schema:
            payload["format"] = copy.deepcopy(response_schema)
        if max_output_tokens is not None:
            payload["options"] = {"num_predict": int(max_output_tokens)}

        base_url = getattr(pkg, "OLLAMA_BASE_URL", "http://localhost:11434")
        timeout = float(getattr(pkg, "OLLAMA_TIMEOUT_SECONDS", 60.0))
        response = await pkg._post_with_retry(
            f"{base_url.rstrip('/')}/api/chat",
            json_payload=payload,
            headers={"content-type": "application/json"},
            timeout=timeout,
            call_context=call_context,
        )
        if response is None or response.status_code >= 400:
            if response is not None:
                LOGGER.warning(
                    "%s ollama returned status %s", call_context, response.status_code
                )
            return None

        raw_data = response.json()
        if not isinstance(raw_data, dict):
            return None

        msg = raw_data.get("message")
        if not isinstance(msg, dict):
            choices = raw_data.get("choices")
            if isinstance(choices, list) and choices and isinstance(choices[0], dict):
                choice_msg = choices[0].get("message")
                msg = choice_msg if isinstance(choice_msg, dict) else {}
            else:
                msg = {}

        text = str(msg.get("content") or raw_data.get("response") or "").strip()
        tool_calls: list[ToolCall] = []
        for idx, tc in enumerate(msg.get("tool_calls") or []):
            if not isinstance(tc, dict):
                continue
            fn = tc.get("function") if isinstance(tc.get("function"), dict) else tc
            raw_args = fn.get("arguments")
            tool_calls.append(
                ToolCall(
                    id=str(tc.get("id") or f"ollama_{uuid.uuid4().hex[:6]}_{idx}"),
                    name=str(fn.get("name") or ""),
                    arguments=_safe_json_dict(raw_args),
                    raw_arguments=raw_args if isinstance(raw_args, str) else None,
                )
            )

        inp = int(raw_data.get("prompt_eval_count") or 0)
        out = int(raw_data.get("eval_count") or 0)
        return AssistantTurn(
            provider=self.provider,
            model=self.model,
            text=text,
            tool_calls=tool_calls,
            stop_reason=(
                "tool_use" if tool_calls else str(raw_data.get("done_reason") or "stop")
            ),
            usage=TokenUsage(input_tokens=inp, output_tokens=out, total_tokens=inp + out),
            raw_response=raw_data,
        )

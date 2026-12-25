"""Anthropic Messages API and OpenAI Responses API multi-turn provider adapters."""

from __future__ import annotations

import copy
import json
import logging
from typing import Any

from .adapters_base import (
    AssistantTurn,
    Citation,
    ProviderAdapter,
    ServerToolUse,
    TokenUsage,
    ToolCall,
    ToolDefinition,
    _adapters_mod,
    _safe_json_dict,
)
from .config import current_vault_secrets
from .text import _extract_anthropic_text, _extract_openai_text

LOGGER = logging.getLogger(__name__)


class AnthropicAdapter(ProviderAdapter):
    """Anthropic Messages API (`POST /v1/messages`) multi-turn adapter."""

    provider_name = "anthropic"

    def _resolve_api_key(self) -> str:
        vault = current_vault_secrets.get() or {}
        pkg = _adapters_mod()._pkg()
        return vault.get("anthropic_api_key") or getattr(pkg, "ANTHROPIC_API_KEY", "")

    @staticmethod
    def _to_anthropic_messages(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
        converted: list[dict[str, Any]] = []
        for msg in messages:
            if not isinstance(msg, dict):
                continue
            role = str(msg.get("role") or "user").strip().lower()
            if role == "system":
                continue
            mapped_role = "assistant" if role in {"assistant", "model"} else "user"
            content = msg.get("content")
            if isinstance(content, list):
                converted.append({"role": mapped_role, "content": copy.deepcopy(content)})
            else:
                converted.append(
                    {
                        "role": mapped_role,
                        "content": [{"type": "text", "text": str(content or "")}],
                    }
                )
        return converted

    def build_assistant_message(self, turn: AssistantTurn) -> dict[str, Any]:
        """Preserve Anthropic thinking/signature and tool_use blocks intact on replay."""
        if turn.raw_blocks:
            return {"role": "assistant", "content": copy.deepcopy(turn.raw_blocks)}
        blocks: list[dict[str, Any]] = []
        for tb in turn.thinking_blocks:
            blocks.append(copy.deepcopy(tb))
        if turn.text:
            blocks.append({"type": "text", "text": turn.text})
        for tc in turn.tool_calls:
            blocks.append(
                {
                    "type": "tool_use",
                    "id": tc.id,
                    "name": tc.name,
                    "input": copy.deepcopy(tc.arguments),
                }
            )
        return {"role": "assistant", "content": blocks or [{"type": "text", "text": ""}]}

    def build_tool_results_messages(
        self,
        turn: AssistantTurn,
        tool_results: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        """Format executed tool results as Anthropic ``tool_result`` user blocks."""
        del turn
        return [
            {
                "role": "user",
                "content": [
                    {
                        "type": "tool_result",
                        "tool_use_id": str(item.get("tool_call_id") or ""),
                        "content": str(item.get("output_text") or ""),
                        "is_error": bool(item.get("is_error", False)),
                    }
                    for item in tool_results
                ],
            }
        ]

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
        del response_schema, stream
        api_key = self._resolve_api_key()
        if not api_key:
            return None
        pkg = _adapters_mod()._pkg()
        max_tokens = int(max_output_tokens or 8192)
        payload: dict[str, Any] = {
            "model": self.model,
            "max_tokens": max_tokens,
            "messages": self._to_anthropic_messages(messages),
        }
        if system_prompt:
            if self.capabilities.supports_caching:
                payload["system"] = [
                    {
                        "type": "text",
                        "text": system_prompt,
                        "cache_control": {"type": "ephemeral"},
                    }
                ]
            else:
                payload["system"] = system_prompt

        tool_entries: list[dict[str, Any]] = []
        if tools and self.capabilities.supports_tools:
            for idx, t in enumerate(tools):
                entry: dict[str, Any] = {
                    "name": t.name,
                    "description": t.description,
                    "input_schema": copy.deepcopy(t.parameters),
                }
                if self.capabilities.supports_caching and idx == len(tools) - 1:
                    entry["cache_control"] = {"type": "ephemeral"}
                tool_entries.append(entry)

        beta_flags: list[str] = ["prompt-caching-2024-07-31"]
        for native_name in native_tools:
            norm = native_name.strip().lower()
            if norm in {"web_search", "google_search"} and (
                self.capabilities.supports_native_web_search
            ):
                tool_entries.append({"type": "web_search_20250305", "name": "web_search"})
            elif (
                norm == "code_execution"
                and self.capabilities.supports_native_code_execution
            ):
                tool_entries.append(
                    {"type": "code_execution_20250825", "name": "code_execution"}
                )
                beta_flags.append("code-execution-2025-08-25")

        if tool_entries:
            payload["tools"] = tool_entries
        if tool_choice:
            if isinstance(tool_choice, str):
                payload["tool_choice"] = {"type": tool_choice.lower()}
            elif isinstance(tool_choice, dict):
                payload["tool_choice"] = copy.deepcopy(tool_choice)

        if self.capabilities.supports_thinking and thinking:
            budget_tokens = 2048
            if isinstance(thinking, dict) and isinstance(
                thinking.get("budget_tokens"), int
            ):
                budget_tokens = max(1024, int(thinking["budget_tokens"]))
            payload["thinking"] = {"type": "enabled", "budget_tokens": budget_tokens}
            if max_tokens <= budget_tokens:
                payload["max_tokens"] = budget_tokens + 2048

        base_url = getattr(pkg, "ANTHROPIC_BASE_URL", "https://api.anthropic.com/v1")
        version = getattr(pkg, "ANTHROPIC_VERSION", "2023-06-01")
        timeout = float(getattr(pkg, "ANTHROPIC_TIMEOUT_SECONDS", 180.0))
        response = await pkg._post_with_retry(
            f"{base_url.rstrip('/')}/messages",
            json_payload=payload,
            headers={
                "x-api-key": api_key,
                "anthropic-version": version,
                "anthropic-beta": ",".join(dict.fromkeys(beta_flags)),
                "content-type": "application/json",
            },
            timeout=timeout,
            call_context=call_context,
        )
        if response is None or response.status_code >= 400:
            if response is not None:
                LOGGER.warning(
                    "%s anthropic returned status %s", call_context, response.status_code
                )
            return None

        raw_data = response.json()
        if not isinstance(raw_data, dict):
            return None

        content = raw_data.get("content")
        raw_blocks: list[dict[str, Any]] = []
        thinking_blocks: list[dict[str, Any]] = []
        text_chunks: list[str] = []
        tool_calls: list[ToolCall] = []
        server_uses: list[ServerToolUse] = []
        citations: list[Citation] = []

        if isinstance(content, list):
            for idx, block in enumerate(content):
                if not isinstance(block, dict):
                    continue
                raw_blocks.append(copy.deepcopy(block))
                btype = str(block.get("type") or "")
                if btype in {"thinking", "redacted_thinking"}:
                    thinking_blocks.append(copy.deepcopy(block))
                elif btype == "text":
                    if isinstance(block.get("text"), str):
                        text_chunks.append(block["text"])
                    for cite in block.get("citations") or []:
                        if isinstance(cite, dict) and cite.get("url"):
                            citations.append(
                                Citation(
                                    url=str(cite["url"]),
                                    title=str(cite.get("title") or ""),
                                    snippet=str(cite.get("cited_text") or ""),
                                )
                            )
                elif btype == "tool_use":
                    tool_calls.append(
                        ToolCall(
                            id=str(block.get("id") or f"toolu_{idx}"),
                            name=str(block.get("name") or ""),
                            arguments=_safe_json_dict(block.get("input")),
                        )
                    )
                elif btype == "server_tool_use":
                    server_uses.append(
                        ServerToolUse(
                            id=str(block.get("id") or f"srvtoolu_{idx}"),
                            name=str(block.get("name") or ""),
                            tool_type="server_tool_use",
                            input=_safe_json_dict(block.get("input")),
                        )
                    )
                elif btype == "web_search_tool_result":
                    for item in block.get("content") or []:
                        if isinstance(item, dict) and item.get("url"):
                            citations.append(
                                Citation(
                                    url=str(item["url"]),
                                    title=str(item.get("title") or ""),
                                )
                            )

        usage_raw = raw_data.get("usage")
        inp = (
            int(usage_raw.get("input_tokens") or 0) if isinstance(usage_raw, dict) else 0
        )
        out = (
            int(usage_raw.get("output_tokens") or 0) if isinstance(usage_raw, dict) else 0
        )
        cached = (
            int(usage_raw.get("cache_read_input_tokens") or 0)
            if isinstance(usage_raw, dict)
            else 0
        )
        cache_write = (
            int(usage_raw.get("cache_creation_input_tokens") or 0)
            if isinstance(usage_raw, dict)
            else 0
        )
        usage = TokenUsage(
            input_tokens=inp,
            output_tokens=out,
            cached_input_tokens=cached,
            cache_write_tokens=cache_write,
            total_tokens=inp + out,
        )
        text = "\n".join(c for c in text_chunks if c).strip() or _extract_anthropic_text(
            raw_data
        )
        stop_reason = str(
            raw_data.get("stop_reason") or ("tool_use" if tool_calls else "end_turn")
        )

        return AssistantTurn(
            provider=self.provider,
            model=self.model,
            text=text,
            tool_calls=tool_calls,
            server_tool_uses=server_uses,
            citations=citations,
            stop_reason=stop_reason,
            usage=usage,
            raw_blocks=raw_blocks,
            thinking_blocks=thinking_blocks,
            raw_response=raw_data,
        )


class OpenAIAdapter(ProviderAdapter):
    """OpenAI Responses API (`POST /v1/responses`) multi-turn adapter."""

    provider_name = "openai"

    def _resolve_api_key(self) -> str:
        vault = current_vault_secrets.get() or {}
        pkg = _adapters_mod()._pkg()
        return vault.get("openai_api_key") or getattr(pkg, "OPENAI_API_KEY", "")

    @staticmethod
    def _to_responses_input(
        messages: list[dict[str, Any]],
        *,
        system_prompt: str | None,
    ) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        if system_prompt:
            items.append({"role": "system", "content": system_prompt})
        for msg in messages:
            if not isinstance(msg, dict):
                continue
            item_type = msg.get("type")
            if item_type in {"function_call", "function_call_output"}:
                items.append(copy.deepcopy(msg))
                continue
            role = str(msg.get("role") or "user").strip().lower()
            if role == "tool":
                items.append(
                    {
                        "type": "function_call_output",
                        "call_id": str(msg.get("tool_call_id") or ""),
                        "output": str(msg.get("content") or ""),
                    }
                )
                continue
            if role == "assistant" and isinstance(msg.get("responses_output"), list):
                items.extend(copy.deepcopy(msg["responses_output"]))
                continue
            items.append({"role": role, "content": msg.get("content") or ""})
        return items

    def build_assistant_message(self, turn: AssistantTurn) -> dict[str, Any]:
        """Convert an OpenAI Responses turn into a replayable assistant history item."""
        if turn.raw_blocks:
            return {"role": "assistant", "responses_output": copy.deepcopy(turn.raw_blocks)}
        output_items: list[dict[str, Any]] = []
        if turn.text:
            output_items.append(
                {
                    "type": "message",
                    "role": "assistant",
                    "content": [{"type": "output_text", "text": turn.text}],
                }
            )
        for tc in turn.tool_calls:
            output_items.append(
                {
                    "type": "function_call",
                    "call_id": tc.id,
                    "name": tc.name,
                    "arguments": json.dumps(tc.arguments),
                }
            )
        return {"role": "assistant", "responses_output": output_items}

    def build_tool_results_messages(
        self,
        turn: AssistantTurn,
        tool_results: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        """Format executed tool results as OpenAI ``function_call_output`` items."""
        del turn
        return [
            {
                "type": "function_call_output",
                "call_id": str(item.get("tool_call_id") or ""),
                "output": str(item.get("output_text") or ""),
            }
            for item in tool_results
        ]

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
        del stream
        api_key = self._resolve_api_key()
        if not api_key:
            return None
        pkg = _adapters_mod()._pkg()
        payload: dict[str, Any] = {
            "model": self.model,
            "input": self._to_responses_input(messages, system_prompt=system_prompt),
        }
        if max_output_tokens is not None:
            payload["max_output_tokens"] = int(max_output_tokens)
        if self.capabilities.supports_thinking and thinking is not False:
            effort = "medium"
            if isinstance(thinking, dict) and thinking.get("effort"):
                effort = str(thinking["effort"]).strip().lower()
            payload["reasoning"] = {"effort": effort}

        tool_entries: list[dict[str, Any]] = []
        if tools and self.capabilities.supports_tools:
            for t in tools:
                tool_entries.append(
                    {
                        "type": "function",
                        "name": t.name,
                        "description": t.description,
                        "parameters": copy.deepcopy(t.parameters),
                    }
                )
        for native_name in native_tools:
            norm = native_name.strip().lower()
            if norm in {"web_search", "google_search"} and (
                self.capabilities.supports_native_web_search
            ):
                tool_entries.append({"type": "web_search"})
            elif norm in {"code_execution", "code_interpreter"} and (
                self.capabilities.supports_native_code_execution
            ):
                tool_entries.append(
                    {"type": "code_interpreter", "container": {"type": "auto"}}
                )
        if tool_entries:
            payload["tools"] = tool_entries
            if tool_choice is not None:
                payload["tool_choice"] = copy.deepcopy(tool_choice)
        if response_schema and self.capabilities.supports_structured_output:
            payload["text"] = {
                "format": {
                    "type": "json_schema",
                    "name": "agent_response",
                    "schema": copy.deepcopy(response_schema),
                    "strict": True,
                }
            }

        base_url = getattr(pkg, "OPENAI_BASE_URL", "https://api.openai.com/v1")
        timeout = float(getattr(pkg, "OPENAI_TIMEOUT_SECONDS", 180.0))
        response = await pkg._post_with_retry(
            f"{base_url.rstrip('/')}/responses",
            json_payload=payload,
            headers={
                "Authorization": f"Bearer {api_key}",
                "content-type": "application/json",
            },
            timeout=timeout,
            call_context=call_context,
        )
        if response is None or response.status_code >= 400:
            if response is not None:
                LOGGER.warning(
                    "%s openai returned status %s", call_context, response.status_code
                )
            return None

        raw_data = response.json()
        if not isinstance(raw_data, dict):
            return None

        raw_blocks: list[dict[str, Any]] = []
        thinking_blocks: list[dict[str, Any]] = []
        text_chunks: list[str] = []
        tool_calls: list[ToolCall] = []
        server_uses: list[ServerToolUse] = []
        citations: list[Citation] = []

        output = raw_data.get("output")
        if isinstance(output, list):
            for idx, item in enumerate(output):
                if not isinstance(item, dict):
                    continue
                raw_blocks.append(copy.deepcopy(item))
                itype = str(item.get("type") or "")
                if itype == "reasoning":
                    thinking_blocks.append(copy.deepcopy(item))
                elif itype == "function_call":
                    raw_args = item.get("arguments")
                    tool_calls.append(
                        ToolCall(
                            id=str(
                                item.get("call_id") or item.get("id") or f"call_{idx}"
                            ),
                            name=str(item.get("name") or ""),
                            arguments=_safe_json_dict(raw_args),
                            raw_arguments=raw_args if isinstance(raw_args, str) else None,
                        )
                    )
                elif itype in {"web_search_call", "code_interpreter_call"}:
                    server_uses.append(
                        ServerToolUse(
                            id=str(item.get("id") or f"srv_{idx}"),
                            name=itype,
                            tool_type=itype,
                            input=_safe_json_dict(item.get("action") or item.get("code")),
                            output=item.get("outputs") or item.get("results"),
                        )
                    )
                elif itype == "message":
                    for part in item.get("content") or []:
                        if not isinstance(part, dict):
                            continue
                        if isinstance(part.get("text"), str):
                            text_chunks.append(part["text"])
                        for ann in part.get("annotations") or []:
                            if isinstance(ann, dict) and ann.get("url"):
                                citations.append(
                                    Citation(
                                        url=str(ann["url"]),
                                        title=str(ann.get("title") or ""),
                                    )
                                )

        # Chat Completions compatibility fallback
        choices = raw_data.get("choices")
        if not output and isinstance(choices, list) and choices:
            msg = choices[0].get("message") if isinstance(choices[0], dict) else {}
            if isinstance(msg, dict):
                if isinstance(msg.get("content"), str):
                    text_chunks.append(msg["content"])
                for idx, tc in enumerate(msg.get("tool_calls") or []):
                    if not isinstance(tc, dict):
                        continue
                    fn = tc.get("function") if isinstance(tc.get("function"), dict) else {}
                    raw_args = fn.get("arguments")
                    tool_calls.append(
                        ToolCall(
                            id=str(tc.get("id") or f"call_{idx}"),
                            name=str(fn.get("name") or tc.get("name") or ""),
                            arguments=_safe_json_dict(raw_args),
                            raw_arguments=raw_args if isinstance(raw_args, str) else None,
                        )
                    )

        usage_raw = raw_data.get("usage")
        inp = (
            int(usage_raw.get("input_tokens") or usage_raw.get("prompt_tokens") or 0)
            if isinstance(usage_raw, dict)
            else 0
        )
        out = (
            int(usage_raw.get("output_tokens") or usage_raw.get("completion_tokens") or 0)
            if isinstance(usage_raw, dict)
            else 0
        )
        input_details = (
            (
                usage_raw.get("input_tokens_details")
                or usage_raw.get("prompt_tokens_details")
                or {}
            )
            if isinstance(usage_raw, dict)
            else {}
        )
        cached_openai = (
            int(input_details.get("cached_tokens") or 0)
            if isinstance(input_details, dict)
            else 0
        )
        usage = TokenUsage(
            input_tokens=inp,
            output_tokens=out,
            cached_input_tokens=cached_openai,
            total_tokens=int(usage_raw.get("total_tokens") or (inp + out))
            if isinstance(usage_raw, dict)
            else (inp + out),
        )
        text = "\n".join(c for c in text_chunks if c).strip() or _extract_openai_text(
            raw_data
        )
        stop_reason = "tool_use" if tool_calls else str(raw_data.get("status") or "stop")

        return AssistantTurn(
            provider=self.provider,
            model=self.model,
            text=text,
            tool_calls=tool_calls,
            server_tool_uses=server_uses,
            citations=citations,
            stop_reason=stop_reason,
            usage=usage,
            raw_blocks=raw_blocks,
            thinking_blocks=thinking_blocks,
            raw_response=raw_data,
        )

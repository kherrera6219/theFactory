"""Google Gemini multi-turn provider adapter (`v1beta/models/{model}:generateContent`)."""

from __future__ import annotations

import copy
import logging
import os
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
from .config import _GEMINI_THINKING_LEVEL, current_vault_secrets
from .text import _extract_gemini_text

LOGGER = logging.getLogger(__name__)


class GeminiAdapter(ProviderAdapter):
    """Google Gemini `generateContent` multi-turn adapter (`v1beta`)."""

    provider_name = "gemini"

    def _resolve_api_key(self) -> str:
        vault = current_vault_secrets.get() or {}
        pkg = _adapters_mod()._pkg()
        return (
            vault.get("gemini_api_key")
            or vault.get("google_api_key")
            or getattr(pkg, "GEMINI_API_KEY", "")
            or os.getenv("GOOGLE_API_KEY", "").strip()
        )

    @staticmethod
    def _to_gemini_contents(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
        contents: list[dict[str, Any]] = []
        for msg in messages:
            if not isinstance(msg, dict):
                continue
            role = str(msg.get("role") or "user").strip().lower()
            if role == "system":
                continue
            gemini_role = "model" if role in {"assistant", "model"} else "user"
            if isinstance(msg.get("parts"), list):
                contents.append({"role": gemini_role, "parts": copy.deepcopy(msg["parts"])})
                continue
            parts: list[dict[str, Any]] = []
            content = msg.get("content")
            if isinstance(content, str) and content:
                parts.append({"text": content})
            elif isinstance(content, list):
                for block in content:
                    if isinstance(block, dict):
                        if "text" in block:
                            parts.append({"text": str(block["text"])})
                        elif "functionCall" in block or "functionResponse" in block:
                            parts.append(copy.deepcopy(block))
            if parts:
                contents.append({"role": gemini_role, "parts": parts})
        return contents

    def build_assistant_message(self, turn: AssistantTurn) -> dict[str, Any]:
        """Convert a Gemini turn into a replayable model history message."""
        if turn.raw_blocks:
            return {"role": "assistant", "parts": copy.deepcopy(turn.raw_blocks)}
        parts: list[dict[str, Any]] = []
        if turn.text:
            parts.append({"text": turn.text})
        for tc in turn.tool_calls:
            parts.append(
                {"functionCall": {"name": tc.name, "args": copy.deepcopy(tc.arguments)}}
            )
        return {"role": "assistant", "parts": parts or [{"text": ""}]}

    def build_tool_results_messages(
        self,
        turn: AssistantTurn,
        tool_results: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        """Format executed tool results as Gemini ``functionResponse`` user parts."""
        del turn
        parts = [
            {
                "functionResponse": {
                    "name": str(item.get("name") or ""),
                    "response": {
                        "result": item.get("output_data")
                        if item.get("output_data") is not None
                        else str(item.get("output_text") or ""),
                        "is_error": bool(item.get("is_error", False)),
                    },
                }
            }
            for item in tool_results
        ]
        return [{"role": "user", "parts": parts}]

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
            "contents": self._to_gemini_contents(messages),
        }
        if system_prompt:
            payload["systemInstruction"] = {"parts": [{"text": system_prompt}]}

        tool_entries: list[dict[str, Any]] = []
        if tools and self.capabilities.supports_tools:
            tool_entries.append(
                {
                    "functionDeclarations": [
                        {
                            "name": t.name,
                            "description": t.description,
                            "parameters": copy.deepcopy(t.parameters),
                        }
                        for t in tools
                    ]
                }
            )
        for native_name in native_tools:
            norm_native = native_name.strip().lower()
            if norm_native == "google_search" and self.capabilities.supports_native_web_search:
                tool_entries.append({"google_search": {}})
            elif norm_native == "url_context" and self.capabilities.supports_url_fetch:
                tool_entries.append({"url_context": {}})
            elif (
                norm_native == "code_execution"
                and self.capabilities.supports_native_code_execution
            ):
                tool_entries.append({"code_execution": {}})
        if tool_entries:
            payload["tools"] = tool_entries

        if tool_choice:
            mode = (
                str(tool_choice).upper()
                if isinstance(tool_choice, str)
                else str(tool_choice.get("mode", "AUTO")).upper()
            )
            if mode in {"AUTO", "ANY", "NONE", "VALIDATED"}:
                payload["toolConfig"] = {"functionCallingConfig": {"mode": mode}}

        gen_cfg: dict[str, Any] = {}
        if max_output_tokens is not None:
            gen_cfg["maxOutputTokens"] = int(max_output_tokens)
        if response_schema and self.capabilities.supports_structured_output:
            gen_cfg["responseMimeType"] = "application/json"
            gen_cfg["responseSchema"] = copy.deepcopy(response_schema)
        if self.capabilities.supports_thinking and thinking is not False:
            level = _GEMINI_THINKING_LEVEL.upper()
            if isinstance(thinking, dict) and thinking.get("level"):
                level = str(thinking["level"]).strip().upper()
            gen_cfg["thinkingConfig"] = {"thinkingLevel": level}
        if gen_cfg:
            payload["generationConfig"] = gen_cfg

        base_url = getattr(
            pkg, "GEMINI_BASE_URL", "https://generativelanguage.googleapis.com/v1beta"
        )
        timeout = float(getattr(pkg, "GEMINI_TIMEOUT_SECONDS", 180.0))
        response = await pkg._post_with_retry(
            f"{base_url.rstrip('/')}/models/{self.model}:generateContent",
            json_payload=payload,
            headers={
                "x-goog-api-key": api_key,
                "content-type": "application/json",
            },
            timeout=timeout,
            call_context=call_context,
        )
        if response is None or response.status_code >= 400:
            if response is not None:
                LOGGER.warning(
                    "%s gemini returned status %s", call_context, response.status_code
                )
            return None

        raw_data = response.json()
        if not isinstance(raw_data, dict):
            return None

        candidates = raw_data.get("candidates")
        first_cand = candidates[0] if isinstance(candidates, list) and candidates else {}
        content = first_cand.get("content") if isinstance(first_cand, dict) else {}
        parts = content.get("parts") if isinstance(content, dict) else []
        raw_blocks: list[dict[str, Any]] = []
        text_chunks: list[str] = []
        thinking_blocks: list[dict[str, Any]] = []
        tool_calls: list[ToolCall] = []
        server_uses: list[ServerToolUse] = []

        if isinstance(parts, list):
            for idx, part in enumerate(parts):
                if not isinstance(part, dict):
                    continue
                raw_blocks.append(copy.deepcopy(part))
                if isinstance(part.get("text"), str):
                    if part.get("thought"):
                        thinking_blocks.append({"type": "thought", "text": part["text"]})
                    else:
                        text_chunks.append(part["text"])
                if isinstance(part.get("functionCall"), dict):
                    fc = part["functionCall"]
                    fc_name = str(fc.get("name") or "")
                    fc_args = _safe_json_dict(fc.get("args"))
                    tool_calls.append(
                        ToolCall(
                            id=f"gem-{idx}-{fc_name}",
                            name=fc_name,
                            arguments=fc_args,
                        )
                    )
                if isinstance(part.get("executableCode"), dict):
                    server_uses.append(
                        ServerToolUse(
                            id=f"gem-exec-{idx}",
                            name="code_execution",
                            tool_type="code_execution",
                            input=dict(part["executableCode"]),
                        )
                    )
                if isinstance(part.get("codeExecutionResult"), dict) and server_uses:
                    last = server_uses[-1]
                    server_uses[-1] = ServerToolUse(
                        id=last.id,
                        name=last.name,
                        tool_type=last.tool_type,
                        input=last.input,
                        output=dict(part["codeExecutionResult"]),
                    )

        citations: list[Citation] = []
        grounding = (
            first_cand.get("groundingMetadata") if isinstance(first_cand, dict) else None
        )
        if isinstance(grounding, dict):
            chunks = grounding.get("groundingChunks") or []
            for chunk in chunks:
                if not isinstance(chunk, dict):
                    continue
                web = chunk.get("web")
                if isinstance(web, dict) and web.get("uri"):
                    citations.append(
                        Citation(
                            url=str(web["uri"]),
                            title=str(web.get("title") or ""),
                        )
                    )

        usage_meta = raw_data.get("usageMetadata")
        usage = TokenUsage(
            input_tokens=int(usage_meta.get("promptTokenCount") or 0)
            if isinstance(usage_meta, dict)
            else 0,
            output_tokens=int(usage_meta.get("candidatesTokenCount") or 0)
            if isinstance(usage_meta, dict)
            else 0,
            cached_input_tokens=int(usage_meta.get("cachedContentTokenCount") or 0)
            if isinstance(usage_meta, dict)
            else 0,
            thinking_tokens=int(usage_meta.get("thoughtsTokenCount") or 0)
            if isinstance(usage_meta, dict)
            else 0,
            total_tokens=int(usage_meta.get("totalTokenCount") or 0)
            if isinstance(usage_meta, dict)
            else 0,
        )
        text = "\n".join(chunk for chunk in text_chunks if chunk).strip()
        if not text:
            text = _extract_gemini_text(raw_data)

        finish_reason = (
            str(first_cand.get("finishReason") or "stop").lower()
            if isinstance(first_cand, dict)
            else "stop"
        )
        stop_reason = "tool_use" if tool_calls else finish_reason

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

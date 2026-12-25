"""Provider-native multi-turn LLM adapters for the AgentHarness.

Verified official provider API specifications (checked 2026-11-13):
- Gemini (`gemini-4-neon` / `gemini-4-carbon` / `gemini-4-hydrogen` /
  `v1beta/models/{model}:generateContent`):
  * Auth: `x-goog-api-key` header.
  * Messages: `contents` with `role` in `{"user", "model"}` and `parts`.
  * Client tools: `tools: [{"functionDeclarations": [{"name", "description", "parameters"}]}]`.
  * Hosted tools: `{"google_search": {}}`, `{"url_context": {}}`, `{"code_execution": {}}`.
  * Thinking: `generationConfig.thinkingConfig = {"thinkingLevel": "LOW"|"MEDIUM"|"HIGH"}`.
  * Citations: `candidates[*].groundingMetadata.groundingChunks[*].web.{uri,title}`.
- Anthropic (`claude-opus-5-5` / `POST /v1/messages`):
  * Auth & headers: `x-api-key`, `anthropic-version: 2023-06-01`, optional `anthropic-beta`.
  * Client tools: `tools: [{"name", "description", "input_schema"}]`.
  * Hosted tools: `{"type": "web_search_20250305", "name": "web_search"}`,
    `{"type": "code_execution_20250825", "name": "code_execution"}`.
  * Thinking: `thinking: {"type": "enabled", "budget_tokens": N}`. Assistant `thinking`
    (with `signature`) and `redacted_thinking` blocks MUST be preserved intact on replay.
- OpenAI (`gpt-6.1-terrea` / `POST /v1/responses`, plus Chat Completions compatibility):
  * Auth: `Authorization: Bearer <key>`.
  * Client tools: `tools: [{"type": "function", "name", "description", "parameters"}]`.
  * Hosted tools: `{"type": "web_search"}`,
    `{"type": "code_interpreter", "container": {"type": "auto"}}`.
  * Tool calls: `/responses` `output` items with `type == "function_call"` (`call_id`,
    `name`, `arguments`) paired with `{"type": "function_call_output", "call_id", "output"}`;
    also accepts Chat Completions `choices[0].message.tool_calls` for mock/compat payloads.
- Ollama / vLLM local (`POST /api/chat` or `/v1/chat/completions`):
  * OpenAI-compatible `tools: [{"type": "function", "function": {...}}]` and
    `message.tool_calls` with `{"role": "tool", "tool_call_id", "name", "content"}`.

Implementation lives in cohesive submodules:
- ``adapters_base``             : dataclasses, outbound safety scrubbing, ``ProviderAdapter``
- ``adapters_gemini``           : ``GeminiAdapter``
- ``adapters_anthropic_openai`` : ``AnthropicAdapter`` and ``OpenAIAdapter``
- ``adapters_ollama``           : ``OllamaAdapter``
"""

from __future__ import annotations

import logging

from .adapters_anthropic_openai import AnthropicAdapter, OpenAIAdapter
from .adapters_base import (
    AssistantTurn,
    Citation,
    ProviderAdapter,
    ServerToolUse,
    TokenUsage,
    ToolCall,
    ToolDefinition,
)
from .adapters_base import (
    _pkg as _pkg,
)
from .adapters_base import (
    _record_turn_telemetry as _record_turn_telemetry,
)
from .adapters_base import (
    _safe_json_dict as _safe_json_dict,
)
from .adapters_base import (
    _sanitize_messages_for_outbound as _sanitize_messages_for_outbound,
)
from .adapters_base import (
    _scrub_outbound_text as _scrub_outbound_text,
)
from .adapters_gemini import GeminiAdapter
from .adapters_ollama import OllamaAdapter
from .config import _record_usage_event as _record_usage_event
from .health import (
    _record_provider_health as _record_provider_health,
)
from .health import (
    is_circuit_open as is_circuit_open,
)
from .health import (
    record_failure as record_failure,
)
from .health import (
    record_success as record_success,
)

LOGGER = logging.getLogger(__name__)


def get_provider_adapter(provider: str, model: str | None = None) -> ProviderAdapter:
    """Instantiate the matching ``ProviderAdapter`` for *provider* and *model*."""
    norm = str(provider or "openai").strip().lower() or "openai"
    if norm in {"gemini", "google"}:
        return GeminiAdapter(model=model)
    if norm in {"anthropic", "claude"}:
        return AnthropicAdapter(model=model)
    if norm in {"ollama", "vllm"}:
        return OllamaAdapter(model=model, provider=norm)
    return OpenAIAdapter(model=model)


__all__ = [
    "AnthropicAdapter",
    "AssistantTurn",
    "Citation",
    "GeminiAdapter",
    "OllamaAdapter",
    "OpenAIAdapter",
    "ProviderAdapter",
    "ServerToolUse",
    "TokenUsage",
    "ToolCall",
    "ToolDefinition",
    "get_provider_adapter",
]

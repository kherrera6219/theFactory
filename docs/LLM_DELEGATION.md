# LLM Delegation Layer

Document version: 2026.12.12  
Last updated: 2026-12-12  
Status: Canonical  
Audience: Developers, Architects

This document was rewritten on 2026-07-03 — the previous version described `LLMDelegator`/`DelegationRequest`/`DelegationResponse`/`BaseProvider`/`PROVIDER_REGISTRY` classes, a `router.py`/`retry.py`/`cost_guard.py`/`providers/` submodule layout, and an Ollama/offline mode — none of which exist. The real package (`services/orchestrator/orchestrator/llm_delegation/`) is function-based across 12 flat modules.

## Timeouts and retries

- Each provider call uses its provider timeout (`GEMINI_TIMEOUT_SECONDS`, `OPENAI_TIMEOUT_SECONDS`, `ANTHROPIC_TIMEOUT_SECONDS`, default 180 s), except code generation (`call_context` containing "codegen"), which uses `LLM_CODEGEN_TIMEOUT_SECONDS` (default 600 s) — whole files with high-effort thinking regularly exceed 180 s.
- `_post_with_retry` retries 429/5xx responses and connect/pool errors up to `LLM_MAX_RETRIES` (3). A **read timeout is not retried**: re-sending the identical request takes just as long. Errors are logged with their exception type (an httpx timeout has an empty message).
- Gemini codegen calls also send `maxOutputTokens` = `min(LLM_CODEGEN_MAX_OUTPUT_TOKENS, get_model_capabilities("gemini", model).max_output_tokens)` (`32,768` for `gemini-4-carbon`; `65,536` for `gemini-4-neon` and `gemini-4-hydrogen`) and use `LLM_CODEGEN_THINKING_LEVEL` (`medium`), because thinking tokens share the output budget. Unparseable replies log `finish`, output and thinking token counts. Any sentinel (`gemini-4-tiered`, `tiered`, `auto`) resolves cleanly to `gemini-4-neon` before hitting Google's REST endpoint.
- When a single reply reaches `CONTINUATION`/`MAX_TOKENS`, `_call_gemini` continues up to twice and joins the partial JSON parts, without tripping the provider circuit breaker on truncation alone.
- The codegen prompt scopes sliced work to `active_slice.files` ("Write ONLY these files"), includes files already written, and asks for each file once in `files`.
- A multi-file slice whose reply yields no files is retried one file per reply (`phases_build._execute_sliced_specialist_codegen`), each call seeing the files already written.
- When codegen returns nothing, Mission Flow v2 fails the mission (`MISSION_FAILED`, `metadata.failure_reason`) instead of continuing.

Package Layout

| File | Responsibility |
|---|---|
| `providers.py` | Raw provider HTTP calls (`_call_openai`/`_call_anthropic`/`_call_gemini`/`_call_ollama`), retry-with-backoff (`_post_with_retry`), and the top-level dispatch functions (`_call_provider`, `_call_with_recommendation`, `_call_with_agent_system`) |
| `health.py` | Per-provider circuit breaker (`is_circuit_open`/`record_failure`/`record_success`) and health summary aggregation |
| `config.py` | Module-level flags (`LLM_SAFETY_BLOCK_ENABLED`, `PROMPT_GUARD_BLOCK_ENABLED`/`_BLOCK_LEVEL`), `ContextVar`s for the current mission/settings/agent/vault-secrets, and usage-event recording |
| `agents.py` | Per-agent system-prompt resolution and recommendation building (`_agent_recommendation`, `_ceo_recommendation`, `_pm_recommendation`) |
| `prompts.py` | Prompt template construction for each generator (`_build_prompt`, `_build_pod_manager_prompt`, `_build_codegen_prompt`, etc.) |
| `generators.py` | Public async entry points for core mission-flow LLM calls: `generate_ceo_delegation`, `generate_pod_manager_delegation`, `generate_specialist_plan`, `generate_mission_contract`, `generate_code_from_contract`, `generate_logic_clusters`, `generate_pm_feature_contract`, `generate_pod_group_standard` |
| `generators_artifacts.py` | Public async entry points for delivery-phase, QC research, and escalation LLM calls: `generate_rqca_assessment`, `research_qc_blocker` (`AGENT-41-RQCA`), `build_pm_qc_escalation` (`AGENT-01-PM`), `generate_security_analysis`, `generate_compliance_assessment`, `generate_vc_commit_strategy`, `generate_pm_delivery_summary`, `generate_master_logic_stream`, `generate_pod_audit_verdict`, plus `build_deploy_readiness_assessment` |
| `normalizers.py` | Post-call response normalization/repair for each generator's expected shape |
| `fallbacks.py` | Deterministic non-LLM fallback builders (`_fallback_codegen`, `_fallback_mission_contract`, etc.) used when a provider call fails or is unavailable |
| `text.py` | Text/JSON extraction helpers (`_extract_openai_text`, `_extract_anthropic_text`, `_extract_gemini_text`, `_find_balanced_json_objects`), sanitization, and PM clarification-question heuristics |
| `metrics.py` | Prometheus recording for LLM request/usage counters |

## Provider Dispatch

`_call_provider()` (in `providers.py`) is the low-level dispatcher for a single provider call; `_call_with_recommendation()` wraps it with the agent's resolved provider/model recommendation and retry/fallback handling; `_call_with_agent_system()` is the higher-level entry that resolves an agent ID to its persona, builds the prompt, and calls through. The providers called directly via `httpx` are OpenAI, Anthropic, Gemini, and local Ollama / vLLM (`_call_openai`/`_call_anthropic`/`_call_gemini`/`_call_ollama`; provider names `ollama`, `vllm`, `local`). The agent harness uses the matching tool-calling adapters in `adapters.py` (`OpenAIAdapter`, `AnthropicAdapter`, `GeminiAdapter`, `OllamaAdapter` via `get_provider_adapter`). Local inference reads `OLLAMA_BASE_URL` (default `http://localhost:11434`) and defaults to `qwen2.5-coder:7b` (`capabilities.py`). `hw_agent.py` is unrelated to routing: it only injects a fixed hardware description into prompts (see `SUPPORTING_MODULES.md`).

## Circuit Breaker

`health.py` implements a real per-provider circuit breaker:
- `CIRCUIT_OPEN_THRESHOLD = 5` consecutive non-retryable failures opens the circuit.
- `CIRCUIT_OPEN_SECONDS = 60.0` — once open, calls are skipped (routing straight to the fallback path) for this cooldown window.
- After cooldown, the circuit becomes half-open: the next call is allowed through as a probe; success closes it, failure re-opens it.
- `record_success`/`record_failure`/`is_circuit_open`/`get_circuit_state`/`reset_circuit_breakers` are the public functions; `get_provider_health_summary()` aggregates a rolling 300-second window (`_PROVIDER_HEALTH_WINDOW_SECONDS`, capped at 200 samples) for the `/v1/operations/*` health endpoints.

## Prompt-Injection Guard

`config.py`'s `PROMPT_GUARD_BLOCK_ENABLED` (default `true`) and `PROMPT_GUARD_BLOCK_LEVEL` (default `high`) gate `providers.py`'s `check_user_input()`, which is called before every outbound call to detect and optionally block OWASP LLM01-style prompt injection in user-supplied text (mission prompts, PM feature-contract input, etc.) using `shared_runtime/prompt_guard.py`'s detection — see `LLM_SAFETY_AND_DOCUMENT_PARSER.md` for that module.

## Fallback Behavior

Every `generators.py`/`generators_artifacts.py` entry point degrades to a deterministic fallback builder in `fallbacks.py` when the LLM call fails, the circuit is open, or the response fails normalization — these fallbacks are hand-written heuristics (e.g. `_fallback_codegen` produces a minimal boilerplate file, `_fallback_mission_contract` produces a generic contract skeleton), not another LLM call. Fallback usage is tagged `"source": "fallback"` in the returned dict so downstream consumers (e.g. `port_coordinator.py`'s `extraction_degraded` flag) can detect degraded results.

## Adding a New Provider

There is no plugin registry to implement against. Adding a provider means:
1. Writing a new `_call_<provider>()` function in `providers.py` following the existing `_call_openai`/`_call_anthropic`/`_call_gemini` shape (accepts prompt/model/settings, returns extracted text or `None`).
2. Adding a text-extraction helper in `text.py` if the response shape is novel.
3. Wiring the new provider into `_call_provider()`'s dispatch and `health.py`'s circuit-breaker key space (it's keyed by provider name string, no registration step needed).
4. Adding the provider's API key/model settings to `services/orchestrator/orchestrator/settings.py`.

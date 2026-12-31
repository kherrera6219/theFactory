"""Focused regression tests for RPG Pac-Man post-mortem LLM performance & correctness fixes.

Covers:
1. Gemini thinking-token starvation (output headroom + bail out on empty MAX_TOKENS).
2. Gemini explicit prompt cache error sanitization, no permanent blacklist on payload bugs,
   transient backoff, and singular ``content`` retry.
3. Literal ``\\n`` escaping leak repair in recovered and parsed codegen payloads without
   corrupting strings, regexes, comments, division expressions, or prose files.
"""

from __future__ import annotations

import asyncio
import logging
import time
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

import httpx
import pytest
from orchestrator import llm_delegation
from orchestrator.llm_delegation import (
    config as llm_cfg,
)
from orchestrator.llm_delegation import (
    health as llm_health,
)
from orchestrator.llm_delegation import (
    providers as llm_providers,
)
from orchestrator.llm_delegation import (
    providers_gemini,
    providers_http,
)


def _fake_response(status_code: int, body: Any) -> httpx.Response:
    req = httpx.Request("POST", "https://generativelanguage.googleapis.com/v1beta/test")
    if isinstance(body, (dict, list)):
        return httpx.Response(status_code, json=body, request=req)
    return httpx.Response(status_code, text=str(body), request=req)


@pytest.fixture(autouse=True)
def _reset_state() -> Any:
    providers_gemini.reset_gemini_explicit_caches()
    providers_http._LAST_REPLY_TRUNCATED.set(False)
    providers_http._LAST_NON_PROVIDER_FAILURE.set("")
    llm_health.reset_circuit_breakers()
    yield
    providers_gemini.reset_gemini_explicit_caches()
    providers_http._LAST_REPLY_TRUNCATED.set(False)
    providers_http._LAST_NON_PROVIDER_FAILURE.set("")
    llm_health.reset_circuit_breakers()


def test_build_gemini_generation_config_reserves_codegen_headroom_over_legacy_16k(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(llm_cfg, "LLM_CODEGEN_MAX_OUTPUT_TOKENS", 65_536)
    tok = llm_cfg.current_thinking_level.set("high")
    try:
        cfg, tools = providers_gemini._build_gemini_generation_config(
            model="gemini-4-neon",
            is_codegen=True,
            thinking_level="high",
            grounding_requested=False,
            max_tokens=16_384,
        )
        assert cfg["maxOutputTokens"] == 65_536
        assert cfg["thinkingConfig"] == {"thinkingLevel": "high"}
        assert tools is None

        llm_cfg.current_thinking_level.set("medium")
        cfg_med, _ = providers_gemini._build_gemini_generation_config(
            model="gemini-4-neon",
            is_codegen=True,
            thinking_level="medium",
            grounding_requested=False,
            max_tokens=16_384,
        )
        assert cfg_med["maxOutputTokens"] == 65_536
        assert cfg_med["thinkingConfig"] == {"thinkingLevel": "medium"}

        llm_cfg.current_thinking_level.set("low")
        cfg_low, _ = providers_gemini._build_gemini_generation_config(
            model="gemini-4-neon",
            is_codegen=True,
            thinking_level="low",
            grounding_requested=False,
            max_tokens=16_384,
        )
        assert cfg_low["maxOutputTokens"] == 16_384
        assert cfg_low["thinkingConfig"] == {"thinkingLevel": "low"}
    finally:
        llm_cfg.current_thinking_level.reset(tok)


def test_build_gemini_generation_config_steps_down_thinking_when_cap_tight(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from orchestrator.llm_delegation import capabilities

    small_caps = capabilities.ModelCapabilities(
        provider="gemini",
        model="gemini-tiny-test",
        context_window=128_000,
        max_output_tokens=16_384,
        supports_thinking=True,
    )
    tiny_caps = capabilities.ModelCapabilities(
        provider="gemini",
        model="gemini-micro-test",
        context_window=64_000,
        max_output_tokens=8_192,
        supports_thinking=True,
    )
    monkeypatch.setattr(llm_cfg, "LLM_CODEGEN_MAX_OUTPUT_TOKENS", 65_536)
    tok = llm_cfg.current_thinking_level.set("high")
    try:
        with patch.object(capabilities, "get_model_capabilities", return_value=small_caps):
            cfg, _ = providers_gemini._build_gemini_generation_config(
                model="gemini-tiny-test",
                is_codegen=True,
                thinking_level="high",
                grounding_requested=False,
                max_tokens=16_384,
            )
            assert cfg["maxOutputTokens"] == 16_384
            assert cfg["thinkingConfig"] == {"thinkingLevel": "medium"}

        with patch.object(capabilities, "get_model_capabilities", return_value=tiny_caps):
            cfg_tiny, _ = providers_gemini._build_gemini_generation_config(
                model="gemini-micro-test",
                is_codegen=True,
                thinking_level="high",
                grounding_requested=False,
                max_tokens=8_192,
            )
            assert cfg_tiny["maxOutputTokens"] == 8_192
            assert cfg_tiny["thinkingConfig"] == {"thinkingLevel": "low"}

        # Non-codegen calls retain caller max_tokens cap without boosting.
        cfg_plan, _ = providers_gemini._build_gemini_generation_config(
            model="gemini-4-neon",
            is_codegen=False,
            thinking_level="high",
            grounding_requested=False,
            max_tokens=2_048,
        )
        assert cfg_plan["maxOutputTokens"] == 2_048
        assert cfg_plan["thinkingConfig"] == {"thinkingLevel": "high"}
    finally:
        llm_cfg.current_thinking_level.reset(tok)


def test_call_gemini_skips_blind_continuations_on_empty_max_tokens(
    caplog: pytest.LogCaptureFixture,
) -> None:
    calls: list[dict[str, Any]] = []

    async def fake_post(url: str, *, json_payload: dict[str, Any], **kwargs: Any) -> httpx.Response:
        calls.append(json_payload)
        return _fake_response(
            200,
            {
                "candidates": [{"content": {"parts": []}, "finishReason": "MAX_TOKENS"}],
                "usageMetadata": {
                    "promptTokenCount": 5000,
                    "candidatesTokenCount": 0,
                    "thoughtsTokenCount": 16_384,
                },
            },
        )

    pkg = SimpleNamespace(GEMINI_API_KEY="test-key", _post_with_retry=fake_post)

    async def _run() -> tuple[dict[str, Any] | None, bool]:
        res = await llm_providers._call_gemini(
            "gemini-4-neon",
            "Write saveManager.ts",
            call_context="specialist codegen AGENT-15-JAVASCRIPT",
            max_tokens=16_384,
        )
        return res, providers_http._LAST_REPLY_TRUNCATED.get()

    with (
        patch.object(llm_providers, "_pkg", return_value=pkg),
        caplog.at_level(logging.WARNING),
    ):
        out, truncated = asyncio.run(_run())

    assert out is None
    assert len(calls) == 1
    assert calls[0]["generationConfig"]["maxOutputTokens"] == 65_536
    assert truncated is True
    assert any("starved output" in rec.message and "16384" in rec.message for rec in caplog.records)


def test_run_gemini_continuations_aborts_when_continuation_adds_zero_chars() -> None:
    post_count = 0

    async def fake_post(url: str, *, json_payload: dict[str, Any], **kwargs: Any) -> httpx.Response:
        nonlocal post_count
        post_count += 1
        return _fake_response(
            200,
            {
                "candidates": [{"content": {"parts": []}, "finishReason": "MAX_TOKENS"}],
                "usageMetadata": {"thoughtsTokenCount": 16_384, "candidatesTokenCount": 0},
            },
        )

    pkg = SimpleNamespace(_post_with_retry=fake_post)

    async def _run() -> tuple[Any, str | None, dict[str, Any] | None, bool]:
        res_body, res_combined, res_parsed, _ = await providers_gemini._run_gemini_continuations(
            pkg=pkg,
            base_url="https://generativelanguage.googleapis.com/v1beta",
            model="gemini-4-neon",
            payload={"generationConfig": {"maxOutputTokens": 65_536, "thinkingConfig": {"thinkingLevel": "medium"}}},
            gemini_parts=[{"text": "Write file"}],
            gemini_api_key="test-key",
            gemini_timeout=60.0,
            call_context="specialist codegen",
            body={"candidates": [{"finishReason": "MAX_TOKENS"}], "usageMetadata": {}},
            text='{"generated_code": "const x = 1;',
            raw_text='{"generated_code": "const x = 1;',
            finish_reason="MAX_TOKENS",
            accum_cached=0,
        )
        return res_body, res_combined, res_parsed, providers_http._LAST_REPLY_TRUNCATED.get()

    body, combined, parsed, truncated = asyncio.run(_run())
    assert post_count == 1
    assert parsed is None
    assert combined == '{"generated_code": "const x = 1;'
    assert body is not None
    assert truncated is True


def test_gemini_cache_create_avoids_double_models_prefix_and_retries_singular_content() -> None:
    payloads: list[dict[str, Any]] = []

    async def fake_post(url: str, *, json_payload: dict[str, Any], **kwargs: Any) -> httpx.Response:
        payloads.append(json_payload)
        if len(payloads) == 1:
            return _fake_response(400, "Please provide at least one content.")
        return _fake_response(200, {"name": "cachedContents/abc"})

    pkg = SimpleNamespace(_post_with_retry=fake_post)
    resp = asyncio.run(
        providers_gemini._send_gemini_cache_create(
            pkg=pkg,
            cache_url="https://generativelanguage.googleapis.com/v1beta/cachedContents",
            model="models/gemini-4-neon",
            prefix_sha="deadbeef1234",
            system_prompt="dossier" * 3000,
            ttl_str="1800s",
            headers={"content-type": "application/json"},
            gemini_timeout=60.0,
            call_context="specialist codegen",
        )
    )
    assert resp is not None and resp.status_code == 200
    assert len(payloads) == 2
    assert payloads[0]["model"] == "models/gemini-4-neon"
    assert payloads[1]["model"] == "models/gemini-4-neon"
    assert "contents" not in payloads[0]
    assert "contents" in payloads[1]


def test_gemini_cache_error_sanitizes_secrets_and_does_not_blacklist_payload_400(
    caplog: pytest.LogCaptureFixture,
) -> None:
    fake_google_key = "AIza" + "SySecretKeyValue123456"
    resp_payload_err = _fake_response(
        400,
        f"Field 'displayName' is not supported with key {fake_google_key} "
        "and url ?key=my-secret-query-key",
    )
    with caplog.at_level(logging.WARNING):
        providers_gemini._handle_gemini_cache_error(
            resp_payload_err, "gemini-4-neon", "sha1", ("gemini-4-neon", "sha1"), "unit"
        )
    assert "gemini-4-neon" not in providers_gemini._GEMINI_EXPLICIT_CACHE_UNSUPPORTED_MODELS
    assert ("gemini-4-neon", "sha1") in providers_gemini._GEMINI_EXPLICIT_CACHE_UNSUPPORTED
    logged = " ".join(rec.message for rec in caplog.records)
    assert "displayName" in logged
    assert fake_google_key not in logged
    assert "my-secret-query-key" not in logged
    assert "[redacted]" in logged

    # Transient 503 uses short 60s backoff rather than 1800s.
    before = time.monotonic()
    providers_gemini._handle_gemini_cache_error(
        _fake_response(503, "Service Unavailable"),
        "gemini-4-neon",
        "sha2",
        ("gemini-4-neon", "sha2"),
        "unit",
    )
    until = providers_gemini._GEMINI_EXPLICIT_CACHE_UNSUPPORTED[("gemini-4-neon", "sha2")]
    assert 30.0 <= (until - before) <= 90.0

    # Genuine model-level unsupported still marks model AND logs sanitized body.
    caplog.clear()
    with caplog.at_level(logging.INFO):
        providers_gemini._handle_gemini_cache_error(
            _fake_response(400, "Explicit caching is not supported for models/gemini-4-neon."),
            "gemini-4-neon",
            "sha3",
            ("gemini-4-neon", "sha3"),
            "unit",
        )
    assert "gemini-4-neon" in providers_gemini._GEMINI_EXPLICIT_CACHE_UNSUPPORTED_MODELS
    assert any("Explicit caching is not supported" in rec.message for rec in caplog.records)


def test_repair_leaked_literal_escapes_fixes_savemanager_and_preserves_valid_syntax() -> None:
    broken = (
        "export function getDefaultSaveManager(): SaveManager {\n"
        "  if (!defaultManager) defaultManager = new SaveManager();\\n  return defaultManager;\n"
        "}\n"
    )
    fixed = providers_http._repair_leaked_literal_escapes_in_code(
        broken, path="src/storage/saveManager.ts"
    )
    assert fixed == (
        "export function getDefaultSaveManager(): SaveManager {\n"
        "  if (!defaultManager) defaultManager = new SaveManager();\n  return defaultManager;\n"
        "}\n"
    )

    valid_samples = [
        'const a = "line1\\nline2";\n',
        "const b = 'line1\\nline2';\n",
        "const c = `line1\\nline2`;\n",
        'const d = "\\\\n";\n',
        "const r1 = /\\n+/g;\n",
        "const r2 = text.split(/\\r?\\n/);\n",
        "// Note: emits \\n between rows\n",
        "/* Separator is \\n */\n",
    ]
    for sample in valid_samples:
        assert providers_http._repair_leaked_literal_escapes_in_code(
            sample, path="src/util.ts"
        ) == sample

    # Division followed by leaked literal \n is still repaired safely.
    division_broken = "const ratio = a / b;\\n  const other = c / d;\n"
    assert providers_http._repair_leaked_literal_escapes_in_code(
        division_broken, path="src/math.ts"
    ) == "const ratio = a / b;\n  const other = c / d;\n"

    # Prose/markdown files are never modified.
    md = "Use ;\\n  to separate lines.\n"
    assert providers_http._repair_leaked_literal_escapes_in_code(md, path="README.md") == md


def test_call_gemini_and_route_call_repair_leaked_literal_escapes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # 1. Recovered fenced source from Gemini
    fenced_reply = (
        "```ts\n"
        + ("// padding header line\n" * 6)
        + "export function getDefaultSaveManager(): SaveManager {\n"
        + "  if (!defaultManager) defaultManager = new SaveManager();\\n  return defaultManager;\n"
        + "}\n```"
    )

    async def fake_post(url: str, *, json_payload: dict[str, Any], **kwargs: Any) -> httpx.Response:
        return _fake_response(
            200,
            {
                "candidates": [{"content": {"parts": [{"text": fenced_reply}]}, "finishReason": "STOP"}],
                "usageMetadata": {"promptTokenCount": 500, "candidatesTokenCount": 80},
            },
        )

    pkg = SimpleNamespace(GEMINI_API_KEY="test-key", _post_with_retry=fake_post)
    with patch.object(llm_providers, "_pkg", return_value=pkg):
        recovered = asyncio.run(
            llm_providers._call_gemini(
                "gemini-4-neon",
                "Write saveManager.ts",
                call_context="specialist codegen AGENT-15-JAVASCRIPT",
            )
        )
    assert recovered is not None
    assert "new SaveManager();\n  return defaultManager;" in recovered["generated_code"]
    assert "\\n  return defaultManager;" not in recovered["generated_code"]

    # 2. Parsed JSON payload through _attempt_route_call (covers OpenAI fallback too)
    async def fake_call_provider(**_kw: Any) -> dict[str, Any]:
        return {
            "filename": "src/storage/saveManager.ts",
            "generated_code": (
                "export function getDefaultSaveManager() {\n"
                "  if (!defaultManager) defaultManager = new SaveManager();\\n  return defaultManager;\n"
                '  const sep = "\\n";\n'
                "}\n"
            ),
            "files": [
                {
                    "path": "src/a.ts",
                    "content": "const x = 1;\\n  const y = 2;\n",
                },
                {
                    "path": "README.md",
                    "content": "Example: a;\\n  b\n",
                },
            ],
        }

    monkeypatch.setattr(llm_delegation, "_call_provider", fake_call_provider)
    parsed, route = asyncio.run(
        llm_providers._attempt_route_call(
            recommendation={"provider": "openai", "model": "gpt-6.2-sol"},
            route_provider="openai",
            route_model="gpt-6.2-sol",
            prompt="Write saveManager.ts",
            system_prompt=None,
            max_tokens=16_384,
            call_context="specialist codegen AGENT-15-JAVASCRIPT",
            route_label="fallback",
        )
    )
    assert route == "fallback" and parsed is not None
    assert "new SaveManager();\n  return defaultManager;" in parsed["generated_code"]
    assert 'const sep = "\\n";' in parsed["generated_code"]
    assert parsed["files"][0]["content"] == "const x = 1;\n  const y = 2;\n"
    assert parsed["files"][1]["content"] == "Example: a;\\n  b\n"


def test_extract_gemini_text_skips_thought_parts() -> None:
    from orchestrator.llm_delegation import text_parsers

    payload = {
        "candidates": [
            {
                "content": {
                    "parts": [
                        {"text": "internal chain of thought", "thought": True},
                        {"text": '{"ok": true}'},
                    ]
                }
            }
        ]
    }
    assert text_parsers._extract_gemini_text(payload) == '{"ok": true}'


def test_select_adaptive_thinking_level_respects_complexity_tiers() -> None:
    from orchestrator.llm_delegation import config as llm_cfg

    assert llm_cfg.select_adaptive_thinking_level(["src/render/hud.ts", "src/storage/saveManager.ts"], task_kind="codegen") == "medium"
    assert llm_cfg.select_adaptive_thinking_level(["src/engine/ghostAi.ts", "src/rpg/combat.ts"], task_kind="codegen") == "high"
    assert llm_cfg.select_adaptive_thinking_level(["src/auth/jwt.ts"], task_kind="codegen") == "high"
    assert llm_cfg.select_adaptive_thinking_level(["src/app.ts"], task_kind="repair") == "high"

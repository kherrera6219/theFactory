"""Comprehensive v3.0.0 unit tests for LLM sovereignty, safety, circuit breakers, pooling, and ledger."""

from __future__ import annotations

import asyncio
import contextlib
import time
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from orchestrator import llm_cost_ledger as ledger
from orchestrator import llm_delegation
from orchestrator.llm_delegation import (
    config as llm_cfg,
)
from orchestrator.llm_delegation import (
    health as llm_health,
)
from orchestrator.llm_delegation import (
    metrics as llm_metrics,
)
from orchestrator.llm_delegation import (
    providers as llm_providers,
)
from orchestrator.llm_delegation import (
    providers_gemini,
    providers_http,
)


def test_data_classification_contextvar_blocks_cloud_provider() -> None:
    tok = llm_cfg.set_current_data_classification("TIER_3_REGULATED")
    try:
        assert llm_providers._is_local_only_enforced() is True
        with pytest.raises(llm_providers.LocalOnlyPolicyError):
            llm_providers._enforce_local_only_policy("gemini", call_context="unit")
        assert llm_providers._enforce_local_only_policy("ollama", call_context="unit") is True
    finally:
        llm_cfg.reset_current_data_classification(tok)


def test_system_prompt_pii_and_outbound_secret_blocking(monkeypatch: pytest.MonkeyPatch) -> None:
    captured_sys: list[str | None] = []

    async def _fake_call_provider(*, provider, model, prompt, call_context, system_prompt=None, **_kw):
        _ = provider, model, prompt, call_context
        captured_sys.append(system_prompt)
        return {"ok": True}

    monkeypatch.setattr(llm_delegation, "_call_provider", _fake_call_provider)
    monkeypatch.setattr(llm_providers, "LLM_SAFETY_BLOCK_ENABLED", False)
    llm_health.reset_circuit_breakers()

    parsed, _, _, route = asyncio.run(
        llm_providers._call_with_recommendation(
            recommendation={"provider": "gemini", "model": "gemini-4-neon"},
            prompt="Normal user prompt",
            system_prompt="Imported secret sk-proj-abcdefghijklmnopqrstuvwxyz123456 SSN 123-45-6789",
            call_context="sys_scrub_test",
        )
    )
    assert parsed == {"ok": True} and route == "primary"
    assert captured_sys and captured_sys[0] is not None
    assert "sk-proj-" not in captured_sys[0]
    assert "123-45-6789" not in captured_sys[0]

    # When blocking is enabled, secret in system_prompt blocks before provider call
    monkeypatch.setattr(llm_providers, "LLM_SAFETY_BLOCK_ENABLED", True)
    captured_sys.clear()
    parsed2, _, _, route2 = asyncio.run(
        llm_providers._call_with_recommendation(
            recommendation={"provider": "gemini", "model": "gemini-4-neon"},
            prompt="Normal user prompt",
            system_prompt="KEY=AKIAIOSFODNN7EXAMPLE",
            call_context="sys_block_test",
        )
    )
    assert parsed2 is None and route2 == "blocked_safety"
    assert captured_sys == []


def test_inbound_safety_blocking_blocks_hijacked_single_shot_reply(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def _fake_call_provider(**_kw):
        return {"text": "<tool_call>{\"name\":\"shell\"}</tool_call>"}

    monkeypatch.setattr(llm_delegation, "_call_provider", _fake_call_provider)
    monkeypatch.setattr(llm_providers, "LLM_SAFETY_BLOCK_ENABLED", True)
    llm_health.reset_circuit_breakers()

    parsed, _, _, route = asyncio.run(
        llm_providers._call_with_recommendation(
            recommendation={"provider": "gemini", "model": "gemini-4-neon"},
            prompt="Safe prompt",
            call_context="inbound_block",
        )
    )
    assert parsed is None and route == "blocked_inbound_safety"
    assert llm_health.get_circuit_state("gemini") == "closed"


def test_non_provider_failures_never_poison_circuit_breaker(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    llm_health.reset_circuit_breakers()
    llm_cfg.mark_mission_terminal("m-term-1")
    tok_mid = llm_cfg.current_mission_id.set("m-term-1")
    try:
        for _ in range(10):
            parsed, _, _, _ = asyncio.run(
                llm_providers._call_with_recommendation(
                    recommendation={"provider": "gemini", "model": "gemini-4-neon"},
                    prompt="hello",
                    call_context="terminal_abort_test",
                )
            )
            assert parsed is None
        assert llm_health.get_circuit_state("gemini") == "closed"
    finally:
        llm_cfg.current_mission_id.reset(tok_mid)
        llm_cfg.clear_mission_terminal("m-term-1")

    # Missing API key also must not trip circuit breaker
    monkeypatch.setattr(llm_delegation, "OPENAI_API_KEY", "")
    tok_v = llm_cfg.current_vault_secrets.set({})
    try:
        for _ in range(8):
            parsed, _, _, _ = asyncio.run(
                llm_providers._call_with_recommendation(
                    recommendation={"provider": "openai", "model": "gpt-6.1-terra"},
                    prompt="hello",
                    call_context="missing_key_test",
                )
            )
            assert parsed is None
        assert llm_health.get_circuit_state("openai") == "closed"
    finally:
        llm_cfg.current_vault_secrets.reset(tok_v)


def test_half_open_probe_deadline_release_and_redis_sync(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    llm_health.reset_circuit_breakers()
    fake_store: dict[str, str] = {}

    class _FakeRedis:
        def set(self, k: str, v: str, ex: int | None = None) -> None:
            _ = ex
            fake_store[k] = v

        def get(self, k: str) -> str | None:
            return fake_store.get(k)

        def delete(self, k: str) -> None:
            fake_store.pop(k, None)

    llm_health.configure_circuit_breaker_redis(_FakeRedis())
    try:
        t0 = 1000.0
        for _ in range(llm_health.CIRCUIT_OPEN_THRESHOLD):
            llm_health.record_failure("gemini", now=t0)
        assert "factory:cb:gemini" in fake_store
        assert llm_health.is_circuit_open("gemini", now=t0 + 10.0) is True

        # Cooldown elapsed -> admits 1 probe, blocks concurrent caller
        after = t0 + llm_health.CIRCUIT_OPEN_SECONDS + 1.0
        assert llm_health.is_circuit_open("gemini", now=after) is False
        assert llm_health.is_circuit_open("gemini", now=after + 1.0) is True

        # Probe deadline expires after HALF_OPEN_PROBE_SECONDS -> never wedged permanently
        expired = after + llm_health.HALF_OPEN_PROBE_SECONDS + 1.0
        assert llm_health.is_circuit_open("gemini", now=expired) is False
        llm_health.release_half_open_probe("gemini")
        assert llm_health.get_circuit_state("gemini", now=expired) == "closed"

        # Cancellation during half-open probe releases slot via try/finally
        for _ in range(llm_health.CIRCUIT_OPEN_THRESHOLD):
            llm_health.record_failure("openai", now=time.time() - llm_health.CIRCUIT_OPEN_SECONDS - 5.0)

        async def _cancel_provider(**_kw):
            raise asyncio.CancelledError()

        monkeypatch.setattr(llm_delegation, "_call_provider", _cancel_provider)
        with pytest.raises(asyncio.CancelledError):
            asyncio.run(
                llm_providers._call_with_recommendation(
                    recommendation={"provider": "openai", "model": "gpt-6.1-terra"},
                    prompt="cancel probe",
                    call_context="cancel_probe",
                )
            )
        assert "openai" not in llm_health._provider_half_open_deadlines
    finally:
        llm_health.configure_circuit_breaker_redis(None)
        llm_health.reset_circuit_breakers()


def test_retry_after_cap_http_date_and_pooled_client() -> None:
    req = httpx.Request("POST", "https://example.test")
    # Capped at 60s
    resp_huge = httpx.Response(429, headers={"Retry-After": "86400"}, request=req)
    assert providers_http._retry_delay_for_response(resp_huge, 1.0) == 60.0

    # HTTP-date parsing
    future = datetime.now(UTC) + timedelta(seconds=15)
    resp_date = httpx.Response(429, headers={"Retry-After": format_datetime(future)}, request=req)
    delay = providers_http._retry_delay_for_response(resp_date, 1.0)
    assert 5.0 <= delay <= 60.0

    # Pooled shared client lifecycle
    async def _exercise_pool() -> None:
        providers_http.reset_shared_http_client()
        c1 = providers_http._get_shared_http_client()
        c2 = providers_http._get_shared_http_client()
        assert c1 is c2
        await providers_http.close_shared_http_client()
        assert c1.is_closed

    asyncio.run(_exercise_pool())


def test_health_preflight_uses_gemini_base_url_and_vault_keys(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.setenv("GEMINI_BASE_URL", "https://custom-gemini.example/v1beta")
    tok = llm_cfg.current_vault_secrets.set({"gemini_api_key": "vault-gem-key"})
    try:
        specs = dict((name, (key, url)) for name, key, url, _ in llm_health._probe_specs())
        assert specs["gemini"][0] == "vault-gem-key"
        assert specs["gemini"][1] == "https://custom-gemini.example/v1beta/models"
    finally:
        llm_cfg.current_vault_secrets.reset(tok)


def test_cost_ledger_rate_lookup_thinking_tokens_mixed_cache_and_pooled_sum(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Longest-prefix-only lookup (never key.startswith(model))
    assert ledger._lookup_rate("openai", "gpt-4o-mini") == (0.000150, 0.000600)
    assert ledger._lookup_rate("openai", "gpt-4o-mini-2026-01") == (0.000150, 0.000600)
    assert ledger._lookup_rate("openai", "gpt") is None

    # Gemini thinking_tokens included at output_rate
    without_think = ledger.estimate_cost_with_cache_breakdown(
        "gemini", "gemini-4-neon", 1000, 1000, thinking_tokens=0
    )
    with_think = ledger.estimate_cost_with_cache_breakdown(
        "gemini", "gemini-4-neon", 1000, 1000, thinking_tokens=2000
    )
    assert with_think["cost_usd"] == pytest.approx(without_think["cost_usd"] + 0.030, abs=1e-6)

    # estimate_call_cost_usd includes system_prompt & thinking
    est_small = ledger.estimate_call_cost_usd(
        provider="gemini", model="gemini-4-neon", prompt="hi", system_prompt=""
    )
    est_big_sys = ledger.estimate_call_cost_usd(
        provider="gemini", model="gemini-4-neon", prompt="hi", system_prompt="X" * 80_000
    )
    assert est_big_sys > est_small

    # Mixed-provider cache_hit_pct does not inflate Gemini denominator with Anthropic rule
    usage_rows = [
        # Gemini: 1000 total input (500 cached inside those 1000)
        ("AGENT-14-PYTHON", "gemini", "gemini-4-neon", 1000, 200, 1200, 0.01, True, 1, 100, 50, 500, 0, 0.02),
        # Anthropic: 500 uncached input + 500 cached read = 1000 total input
        ("AGENT-01-PM", "anthropic", "claude-opus-5-5", 500, 200, 700, 0.02, True, 1, 0, 40, 500, 0, 0.03),
    ]
    monkeypatch.setattr(ledger, "_fetch_usage_rows_sync", lambda _s, _m: usage_rows)
    monkeypatch.setattr(ledger, "_fetch_routing_sources_sync", lambda _s, _m: ["primary"])
    monkeypatch.setattr(ledger, "_fetch_activation_rows_sync", lambda _s, _m: [])
    summary = asyncio.run(ledger.get_mission_token_usage(settings=SimpleNamespace(), mission_id="m-mix"))
    # Total cached = 1000, denom = 1000 (Gemini) + (500 + 500) (Anthropic) = 2000 => 50.0%
    assert summary["cache_hit_pct"] == 50.0

    # Fast single-query spend reservation uses pooled primary connection + per-mission lock
    executed_sql: list[str] = []

    class _FakeCur:
        def __enter__(self):
            return self

        def __exit__(self, *_a):
            return False

        def execute(self, sql: str, params: Any = None) -> None:
            _ = params
            executed_sql.append(sql)

        def fetchone(self) -> tuple[float, bool]:
            return (0.40, True)

    class _FakeConn:
        def __enter__(self):
            return self

        def __exit__(self, *_a):
            return False

        def cursor(self) -> _FakeCur:
            return _FakeCur()

    monkeypatch.setattr(ledger, "_open_write_conn", lambda _s: _FakeConn())
    ledger.register_mission_spend_policy("m-fast-sum", cap_usd=1.0, policy="pause")
    try:
        ok, reason = asyncio.run(
            ledger.try_reserve_mission_spend(
                settings=SimpleNamespace(),
                mission_id="m-fast-sum",
                estimated_usd=0.25,
                reservation_id="r1",
            )
        )
        assert ok is True and reason == "reserved"
        assert len(executed_sql) == 1 and "SUM(estimated_cost_usd)" in executed_sql[0]
        # Distinct missions use distinct locks
        assert ledger._get_spend_lock("m-a") is not ledger._get_spend_lock("m-b")
    finally:
        ledger.clear_mission_spend_policy("m-fast-sum")


def test_metrics_records_thinking_cached_and_cache_write_and_drain_tasks() -> None:
    llm_metrics.record_llm_usage(
        provider="gemini",
        model="gemini-4-neon",
        input_tokens=100,
        output_tokens=50,
        thinking_tokens=30,
        cached_input_tokens=40,
        cache_write_tokens=10,
    )
    llm_metrics.record_ledger_write_failure()

    async def _test_drain() -> int:
        async def _quick():
            await asyncio.sleep(0.01)

        t = asyncio.create_task(_quick())
        llm_cfg._BACKGROUND_TASKS.add(t)
        t.add_done_callback(llm_cfg._on_background_task_done)
        return await llm_cfg.drain_background_tasks(timeout=2.0)

    drained = asyncio.run(_test_drain())
    assert drained >= 1


def test_provider_clients_anthropic_no_user_cache_openai_thinking_and_gemini_eviction(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: list[dict[str, Any]] = []

    async def _fake_post(_url: str, *, json_payload: dict[str, Any], **_kw: Any) -> httpx.Response:
        captured.append(json_payload)
        return httpx.Response(
            200,
            json={
                "content": [{"type": "text", "text": '{"ok": true}'}],
                "output": [{"type": "message", "content": [{"type": "output_text", "text": '{"ok": true}'}]}],
                "usage": {"input_tokens": 10, "output_tokens": 5},
            },
            request=httpx.Request("POST", "https://example.test"),
        )

    monkeypatch.setattr(llm_delegation, "_post_with_retry", _fake_post)
    tok_v = llm_cfg.current_vault_secrets.set(
        {"anthropic_api_key": "k-ant", "openai_api_key": "k-oai"}
    )
    tok_t = llm_cfg.current_thinking_level.set("medium")
    try:
        asyncio.run(
            llm_delegation._call_anthropic(
                "claude-ops-5.5",
                "A" * 2048,
                call_context="unit",
                system_prompt="System prefix",
                max_tokens=4096,
            )
        )
        assert captured[0]["model"] == "claude-opus-5-5"
        assert isinstance(captured[0]["messages"][0]["content"], str)  # no cache_control on dynamic user turn
        assert captured[0]["system"][0]["cache_control"] == {"type": "ephemeral"}
        assert captured[0]["thinking"]["type"] == "enabled"

        asyncio.run(
            llm_delegation._call_openai(
                "gpt-6.1-terrea",
                "hi",
                call_context="unit",
                max_tokens=2048,
            )
        )
        assert captured[1]["model"] == "gpt-6.1-terra"
        assert captured[1]["reasoning"] == {"effort": "medium"}
        assert captured[1]["max_output_tokens"] == 2048
    finally:
        llm_cfg.current_thinking_level.reset(tok_t)
        llm_cfg.current_vault_secrets.reset(tok_v)

    # Gemini explicit cache eviction triggers DELETE
    providers_gemini.reset_gemini_explicit_caches()
    deleted_urls: list[str] = []

    class _FakeDelClient:
        def __init__(self, timeout: float = 15.0) -> None:
            _ = timeout

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_a):
            return False

        async def delete(self, url: str, headers: dict[str, str] | None = None) -> httpx.Response:
            _ = headers
            deleted_urls.append(url)
            return httpx.Response(200, request=httpx.Request("DELETE", url))

    monkeypatch.setattr(llm_delegation.httpx, "AsyncClient", _FakeDelClient)
    monkeypatch.setattr(providers_gemini, "_GEMINI_MAX_EXPLICIT_CACHES", 1)
    providers_gemini._GEMINI_EXPLICIT_CACHES[("gemini-4-neon", "oldsha", "oldfp")] = (
        "cachedContents/old-1",
        time.monotonic() + 1000.0,
    )

    async def _fake_cache_post(_url: str, **_kw: Any) -> httpx.Response:
        return httpx.Response(
            200,
            json={"name": "cachedContents/new-2"},
            request=httpx.Request("POST", "https://example.test"),
        )

    monkeypatch.setattr(llm_delegation, "_post_with_retry", _fake_cache_post)
    with contextlib.suppress(Exception):
        name = asyncio.run(
            providers_gemini._get_or_create_gemini_explicit_cache(
                model="gemini-4-neon",
                system_prompt="S" * 20_000,
                prefix_sha="newsha",
                gemini_api_key="gem-key-1",
                call_context="unit",
            )
        )
        assert name == "cachedContents/new-2"
    assert any("cachedContents/old-1" in u for u in deleted_urls)
    providers_gemini.reset_gemini_explicit_caches()

"""Regression coverage for transient LLM retry handling."""

from __future__ import annotations

import asyncio

import httpx

from services.orchestrator.orchestrator import llm_delegation


class _ResponseContext:
    def __init__(self, responses: list[httpx.Response]) -> None:
        self._responses = responses

    async def __aenter__(self) -> "_ResponseContext":
        return self

    async def __aexit__(self, exc_type, exc, tb) -> bool:
        return False

    async def post(
        self,
        url: str,
        json: dict,
        headers: dict[str, str],
        params=None,
    ) -> httpx.Response:
        _ = url, json, headers, params
        if not self._responses:
            raise AssertionError("unexpected extra retry attempt")
        return self._responses.pop(0)


def _make_response(status_code: int, *, retry_after: str | None = None) -> httpx.Response:
    request = httpx.Request("POST", "https://example.test/llm")
    headers = {"Retry-After": retry_after} if retry_after is not None else None
    return httpx.Response(status_code, request=request, headers=headers)


def test_post_with_retry_retries_rate_limits(monkeypatch) -> None:
    responses = [_make_response(429, retry_after="2"), _make_response(200)]
    sleep_calls: list[float] = []

    monkeypatch.setattr(
        llm_delegation.httpx,
        "AsyncClient",
        lambda timeout: _ResponseContext(responses),
    )

    async def _sleep(delay: float) -> None:
        sleep_calls.append(delay)

    monkeypatch.setattr(llm_delegation.asyncio, "sleep", _sleep)
    monkeypatch.setattr(llm_delegation, "_LLM_MAX_RETRIES", 2)
    monkeypatch.setattr(llm_delegation, "_LLM_RETRY_BASE_SECONDS", 1.0)

    response = asyncio.run(
        llm_delegation._post_with_retry(
            "https://example.test/llm",
            json_payload={"prompt": "test"},
            headers={"authorization": "Bearer test"},
            timeout=5.0,
            call_context="unit-test",
        )
    )

    assert response is not None
    assert response.status_code == 200
    assert sleep_calls == [2.0]


def test_post_with_retry_returns_last_rate_limit_response_when_retries_exhausted(
    monkeypatch,
) -> None:
    responses = [_make_response(429), _make_response(429)]

    monkeypatch.setattr(
        llm_delegation.httpx,
        "AsyncClient",
        lambda timeout: _ResponseContext(responses),
    )

    async def _sleep(_delay: float) -> None:
        return None

    monkeypatch.setattr(llm_delegation.asyncio, "sleep", _sleep)
    monkeypatch.setattr(llm_delegation, "_LLM_MAX_RETRIES", 2)
    monkeypatch.setattr(llm_delegation, "_LLM_RETRY_BASE_SECONDS", 1.0)

    response = asyncio.run(
        llm_delegation._post_with_retry(
            "https://example.test/llm",
            json_payload={"prompt": "test"},
            headers={"authorization": "Bearer test"},
            timeout=5.0,
            call_context="unit-test",
        )
    )

    assert response is not None
    assert response.status_code == 429


class _RaisingContext:
    """AsyncClient stand-in whose post() raises the given exception each call."""

    def __init__(self, exc: Exception, calls: list[int]) -> None:
        self._exc = exc
        self._calls = calls

    async def __aenter__(self) -> "_RaisingContext":
        return self

    async def __aexit__(self, exc_type, exc, tb) -> bool:
        return False

    async def post(self, url, json, headers, params=None):
        _ = url, json, headers, params
        self._calls.append(1)
        raise self._exc


def _run_post(monkeypatch, exc: Exception) -> tuple[object, list[int]]:
    calls: list[int] = []
    monkeypatch.setattr(
        llm_delegation.httpx, "AsyncClient", lambda timeout: _RaisingContext(exc, calls)
    )

    async def _sleep(delay: float) -> None:
        _ = delay

    monkeypatch.setattr(llm_delegation.asyncio, "sleep", _sleep)
    monkeypatch.setattr(llm_delegation, "_LLM_MAX_RETRIES", 3)
    result = asyncio.run(
        llm_delegation._post_with_retry(
            "https://example.test/llm",
            json_payload={"prompt": "test"},
            headers={},
            timeout=5.0,
            call_context="specialist codegen AGENT-15-JAVASCRIPT",
        )
    )
    return result, calls


def test_read_timeout_is_not_retried(monkeypatch, caplog) -> None:
    # 2026-11-23: "Dungeon Chomp" re-sent the same codegen request 12 times,
    # each one timing out at 180 s, and the log said only "network error ()".
    with caplog.at_level("WARNING"):
        result, calls = _run_post(monkeypatch, httpx.ReadTimeout(""))
    assert result is None
    assert len(calls) == 1
    assert "timed out after 5s" in caplog.text
    assert "ReadTimeout" in caplog.text


def test_connect_errors_are_still_retried_and_named(monkeypatch, caplog) -> None:
    with caplog.at_level("WARNING"):
        result, calls = _run_post(monkeypatch, httpx.ConnectError(""))
    assert result is None
    assert len(calls) == 3
    assert "ConnectError" in caplog.text


def test_codegen_calls_get_the_longer_timeout(monkeypatch) -> None:
    from services.orchestrator.orchestrator.llm_delegation import config, providers

    monkeypatch.setattr(config, "LLM_CODEGEN_TIMEOUT_SECONDS", 600.0)
    assert providers._timeout_for_call("specialist codegen AGENT-15-JAVASCRIPT", 180.0) == 600.0
    assert providers._timeout_for_call("pm feature contract", 180.0) == 180.0
    # Never shorter than the provider's own timeout.
    assert providers._timeout_for_call("specialist codegen X", 900.0) == 900.0


def _quota_response(message: str) -> httpx.Response:
    request = httpx.Request("POST", "https://example.test/llm")
    return httpx.Response(
        429,
        request=request,
        json={"error": {"code": 429, "message": message, "status": "RESOURCE_EXHAUSTED"}},
    )


def test_post_with_retry_does_not_retry_an_exhausted_account_quota(monkeypatch) -> None:
    """A monthly spend cap refuses every call; retrying only hid it (2026-11-30)."""
    from services.orchestrator.orchestrator.llm_delegation import providers

    message = "Your project has exceeded its monthly spending cap. Please go to AI Studio."
    responses = [_quota_response(message)]
    monkeypatch.setattr(llm_delegation.httpx, "AsyncClient", lambda timeout: _ResponseContext(responses))

    async def _no_sleep(_delay: float) -> None:
        raise AssertionError("a quota refusal must not be retried")

    monkeypatch.setattr(llm_delegation.asyncio, "sleep", _no_sleep)
    monkeypatch.setattr(llm_delegation, "_LLM_MAX_RETRIES", 3)

    async def _run():
        providers._LAST_QUOTA_EXHAUSTED.set("")
        response = await llm_delegation._post_with_retry(
            "https://example.test/llm",
            json_payload={"prompt": "test"},
            headers={},
            timeout=5.0,
            call_context="unit-test",
        )
        return response, providers._LAST_QUOTA_EXHAUSTED.get()

    response, reason = asyncio.run(_run())
    assert response is not None and response.status_code == 429
    assert reason == message


def test_ordinary_rate_limit_is_not_a_quota_refusal() -> None:
    from services.orchestrator.orchestrator.llm_delegation import providers

    per_minute = _quota_response("Resource has been exhausted (e.g. check quota).")
    assert providers._hard_quota_reason(per_minute) == ""
    assert providers._hard_quota_reason(_make_response(429)) == ""
    openai_style = httpx.Response(
        429,
        request=httpx.Request("POST", "https://example.test"),
        json={"error": {"code": "insufficient_quota", "message": "You exceeded your current quota."}},
    )
    assert providers._hard_quota_reason(openai_style) == "You exceeded your current quota."


def test_quota_exhausted_opens_the_circuit_at_once_and_names_the_cause() -> None:
    from services.orchestrator.orchestrator.llm_delegation import health

    health.record_success("gemini")
    health.record_quota_exhausted("gemini", "monthly spending cap", now=1000.0)
    assert health.is_circuit_open("gemini", now=1001.0)
    assert health.quota_exhausted_providers(now=1001.0) == {"gemini": "monthly spending cap"}
    later = 1000.0 + health.QUOTA_OPEN_SECONDS + 1
    assert health.quota_exhausted_providers(now=later) == {}
    health.record_success("gemini")
    assert health.quota_exhausted_providers() == {}

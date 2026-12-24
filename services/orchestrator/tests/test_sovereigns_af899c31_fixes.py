"""Regression tests for fixes uncovered by mission-af899c31 (Sovereigns v2.5.0)."""

from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from orchestrator.llm_delegation import config as llm_config
from orchestrator.llm_delegation import providers as llm_providers
from orchestrator.llm_delegation.text import extract_recovered_file_content
from orchestrator.mission_flow_v2 import phases_build as v2_build


def _fake_response(status_code: int, body: dict[str, Any] | str) -> SimpleNamespace:
    if isinstance(body, dict):
        return SimpleNamespace(
            status_code=status_code,
            json=lambda: body,
            text=str(body),
        )
    return SimpleNamespace(
        status_code=status_code,
        json=lambda: (_ for _ in ()).throw(ValueError("not json")),
        text=body,
    )


def test_single_file_slice_raw_recovery_ignores_synthetic_placeholder(tmp_path: Path) -> None:
    """Wave 5 slice-15 regression: raw-recovered code with filename='generated.typescript'
    must map to slice_expected[0] instead of being dropped as a synthetic placeholder.
    """
    recovered_ts = (
        "export interface MenuScreenProps { onStart: () => void; }\n"
        "export function createMenuScreen(props: MenuScreenProps): HTMLElement {\n"
        "  const root = document.createElement('section');\n"
        "  root.className = 'menu-screen';\n"
        "  root.innerHTML = '<h1>Sovereigns of the Arcane</h1>';\n"
        "  root.addEventListener('click', props.onStart);\n"
        "  return root;\n"
        "}\n"
    )
    captured_slices: list[dict[str, str]] = []

    async def fake_execute_slices(**kwargs: Any) -> dict[str, Any]:
        fn = kwargs["codegen_fn"]
        res = await fn(
            slice_spec={"id": "slice-15:src/ui/menuScreens.ts", "files": ["src/ui/menuScreens.ts"]},
            context_pack={},
            ws=SimpleNamespace(root=tmp_path),
            metadata=metadata,
        )
        captured_slices.append(res)
        return {"status": "completed", "slices_completed": ["slice-15"], "slices_total": 1}

    async def fake_generate_code(**kwargs: Any) -> dict[str, Any]:
        return {
            "code": recovered_ts,
            "generated_code": recovered_ts,
            "filename": "generated.typescript",
            "language": "typescript",
        }

    settings = SimpleNamespace(
        workspace_root=str(tmp_path),
        max_parallel_slice_workers=1,
        mission_default_spend_cap_usd=None,
    )
    metadata: dict[str, Any] = {
        "feature_contract": {
            "slices": [{"id": "slice-15", "files": ["src/ui/menuScreens.ts"]}],
        }
    }
    mission = SimpleNamespace(
        mission_id="mission-af899c31-test",
        prompt="Build game",
        requested_target_language="typescript",
        metadata=metadata,
    )

    with (
        patch("orchestrator.workspace.ensure_mission_workspace", return_value=SimpleNamespace(root=tmp_path, export_tree=lambda: {})),
        patch("orchestrator.sliced_execution.execute_mission_slices", side_effect=fake_execute_slices),
        patch.object(v2_build, "_knowledge_context_for", AsyncMock(return_value="")),
        patch.object(v2_build, "_knowledge_pack_block_for", AsyncMock(return_value=("", []))),
        patch.object(
            v2_build,
            "_pkg",
            return_value=SimpleNamespace(
                generate_code_from_contract=fake_generate_code,
                storage=SimpleNamespace(),
            ),
        ),
    ):
        asyncio.run(
            v2_build._execute_sliced_specialist_codegen(
                mission=mission,
                mission_id=mission.mission_id,
                metadata=metadata,
                settings=settings,
                mission_contract={"contract_summary": "Game"},
                normalized_plan={"deliverables": ["src/ui/menuScreens.ts"]},
                specialist_agent_id="AGENT-15-JAVASCRIPT",
                target_lang="typescript",
                port_source_logicnodes=[],
            )
        )

    assert len(captured_slices) == 1
    assert captured_slices[0].get("files") == {"src/ui/menuScreens.ts": recovered_ts}


def test_multi_file_slice_raw_recovery_still_triggers_per_file_recovery(tmp_path: Path) -> None:
    """When a multi-file slice returns unbundled raw code + generated.typescript,
    it must NOT write generated.typescript and instead recover each file separately.
    """
    raw_ts = "export const hello = 'world';\n" * 20
    calls: list[list[str]] = []

    async def fake_execute_slices(**kwargs: Any) -> dict[str, Any]:
        fn = kwargs["codegen_fn"]
        res = await fn(
            slice_spec={
                "id": "slice-15",
                "files": ["src/ui/menuScreens.ts", "src/ui/campaignScreen.ts"],
            },
            context_pack={},
            ws=SimpleNamespace(root=tmp_path),
            metadata=metadata,
        )
        return {"status": "completed", "captured": res}

    async def fake_generate_code(**kwargs: Any) -> dict[str, Any]:
        active = kwargs["mission_context"].get("active_slice") or {}
        expected = list(active.get("files") or [])
        calls.append(expected)
        return {
            "code": raw_ts,
            "generated_code": raw_ts,
            "filename": "generated.typescript",
            "language": "typescript",
        }

    settings = SimpleNamespace(
        workspace_root=str(tmp_path),
        max_parallel_slice_workers=2,
        mission_default_spend_cap_usd=None,
    )
    metadata: dict[str, Any] = {
        "feature_contract": {
            "slices": [
                {
                    "id": "slice-15",
                    "files": ["src/ui/menuScreens.ts", "src/ui/campaignScreen.ts"],
                }
            ]
        }
    }
    mission = SimpleNamespace(
        mission_id="mission-af899c31-multi",
        prompt="Build game",
        requested_target_language="typescript",
        metadata=metadata,
    )

    with (
        patch("orchestrator.workspace.ensure_mission_workspace", return_value=SimpleNamespace(root=tmp_path, export_tree=lambda: {})),
        patch("orchestrator.sliced_execution.execute_mission_slices", side_effect=fake_execute_slices),
        patch.object(v2_build, "_knowledge_context_for", AsyncMock(return_value="")),
        patch.object(v2_build, "_knowledge_pack_block_for", AsyncMock(return_value=("", []))),
        patch.object(
            v2_build,
            "_pkg",
            return_value=SimpleNamespace(
                generate_code_from_contract=fake_generate_code,
                storage=SimpleNamespace(),
            ),
        ),
    ):
        result, _ = asyncio.run(
            v2_build._execute_sliced_specialist_codegen(
                mission=mission,
                mission_id=mission.mission_id,
                metadata=metadata,
                settings=settings,
                mission_contract={"contract_summary": "Game"},
                normalized_plan={"deliverables": ["src/ui/menuScreens.ts", "src/ui/campaignScreen.ts"]},
                specialist_agent_id="AGENT-15-JAVASCRIPT",
                target_lang="typescript",
                port_source_logicnodes=[],
            )
        )

    assert ["src/ui/menuScreens.ts", "src/ui/campaignScreen.ts"] in calls
    assert ["src/ui/menuScreens.ts"] in calls
    assert ["src/ui/campaignScreen.ts"] in calls
    assert result is not None
    assert "generated.typescript" not in str(result.get("files") or "")


def test_extract_recovered_file_content_handles_broken_json_unescaped_quotes() -> None:
    broken_json = (
        '{\n'
        '  "generated_code": "export function renderMenu(): string {\\n'
        '  const note = \\"escaped\\\\nliteral\\";\\n'
        '  return `<div class="menu-root" data-id="main"><h1>Sovereigns</h1><p>${note}</p></div>`;\\n'
        '}",\n'
        '  "filename": "src/ui/menuScreens.ts",\n'
        '  "language": "typescript"\n'
        '}'
    )
    recovered = extract_recovered_file_content(broken_json, "src/ui/menuScreens.ts")
    assert recovered is not None
    assert 'class="menu-root"' in recovered
    assert 'data-id="main"' in recovered
    assert "\n  const note = " in recovered
    # Escaped \\n inside the code string must remain literal \n, not turn into a newline.
    assert 'escaped\\nliteral' in recovered


@pytest.fixture(autouse=True)
def _clean_gemini_caches():
    llm_providers.reset_gemini_explicit_caches()
    yield
    llm_providers.reset_gemini_explicit_caches()


def test_gemini_explicit_cache_skipped_below_min_chars(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(llm_providers, "GEMINI_EXPLICIT_CACHE_ENABLED", True)
    monkeypatch.setattr(llm_providers, "GEMINI_EXPLICIT_CACHE_MIN_CHARS", 16000)
    monkeypatch.setattr(llm_config, "current_grounding_enabled", llm_config.current_grounding_enabled)
    calls: list[tuple[str, dict[str, Any]]] = []

    async def fake_post(url: str, *, json_payload: dict[str, Any], **kwargs: Any) -> Any:
        calls.append((url, json_payload))
        return _fake_response(
            200,
            {
                "candidates": [{"content": {"parts": [{"text": '{"ok": true}'}]}, "finishReason": "STOP"}],
                "usageMetadata": {"promptTokenCount": 100, "candidatesTokenCount": 10},
            },
        )

    pkg = SimpleNamespace(GEMINI_API_KEY="test-key", _post_with_retry=fake_post)
    with patch.object(llm_providers, "_pkg", return_value=pkg):
        out = asyncio.run(
            llm_providers._call_gemini(
                "gemini-4-neon",
                "Write file",
                call_context="specialist codegen AGENT-15-JAVASCRIPT",
                system_prompt="x" * 2000,
            )
        )

    assert out is not None
    assert len(calls) == 1
    assert "/cachedContents" not in calls[0][0]
    assert "systemInstruction" in calls[0][1]
    assert "cachedContent" not in calls[0][1]


def test_gemini_explicit_cache_dedupes_parallel_calls_and_reports_cached_tokens(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(llm_providers, "GEMINI_EXPLICIT_CACHE_ENABLED", True)
    monkeypatch.setattr(llm_providers, "GEMINI_EXPLICIT_CACHE_MIN_CHARS", 16000)
    cache_calls: list[dict[str, Any]] = []
    gen_calls: list[dict[str, Any]] = []

    async def fake_post(url: str, *, json_payload: dict[str, Any], **kwargs: Any) -> Any:
        if url.endswith("/cachedContents"):
            cache_calls.append(json_payload)
            await asyncio.sleep(0.02)
            return _fake_response(200, {"name": "cachedContents/test-123", "usageMetadata": {"totalTokenCount": 8200}})
        gen_calls.append(json_payload)
        return _fake_response(
            200,
            {
                "candidates": [{"content": {"parts": [{"text": '{"ok": true}'}]}, "finishReason": "STOP"}],
                "usageMetadata": {
                    "promptTokenCount": 9000,
                    "cachedContentTokenCount": 8192,
                    "candidatesTokenCount": 20,
                },
            },
        )

    pkg = SimpleNamespace(GEMINI_API_KEY="test-key", _post_with_retry=fake_post)
    big_prefix = "stable mission dossier\n" * 900

    async def _run_three() -> list[dict[str, Any] | None]:
        with patch.object(llm_providers, "_pkg", return_value=pkg):
            return await asyncio.gather(
                *[
                    llm_providers._call_gemini(
                        "gemini-4-neon",
                        f"Write file {i}",
                        call_context="specialist codegen AGENT-15-JAVASCRIPT",
                        system_prompt=big_prefix,
                    )
                    for i in range(3)
                ]
            )

    results = asyncio.run(_run_three())
    assert len(cache_calls) == 1
    assert len(gen_calls) == 3
    for payload in gen_calls:
        assert payload.get("cachedContent") == "cachedContents/test-123"
        assert "systemInstruction" not in payload
    for res in results:
        assert res is not None
        assert res["__cached_input_tokens__"] == 8192


def test_gemini_explicit_cache_retries_with_contents_on_400(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(llm_providers, "GEMINI_EXPLICIT_CACHE_ENABLED", True)
    monkeypatch.setattr(llm_providers, "GEMINI_EXPLICIT_CACHE_MIN_CHARS", 16000)
    cache_payloads: list[dict[str, Any]] = []

    async def fake_post(url: str, *, json_payload: dict[str, Any], **kwargs: Any) -> Any:
        if url.endswith("/cachedContents"):
            cache_payloads.append(json_payload)
            if len(cache_payloads) == 1:
                return _fake_response(400, "contents field must not be empty")
            return _fake_response(200, {"name": "cachedContents/with-contents"})
        assert json_payload.get("cachedContent") == "cachedContents/with-contents"
        assert "systemInstruction" not in json_payload
        return _fake_response(
            200,
            {
                "candidates": [{"content": {"parts": [{"text": '{"ok": true}'}]}, "finishReason": "STOP"}],
                "usageMetadata": {"promptTokenCount": 9000, "cachedContentTokenCount": 8000, "candidatesTokenCount": 12},
            },
        )

    pkg = SimpleNamespace(GEMINI_API_KEY="test-key", _post_with_retry=fake_post)
    with patch.object(llm_providers, "_pkg", return_value=pkg):
        out = asyncio.run(
            llm_providers._call_gemini(
                "gemini-4-neon",
                "Write file",
                call_context="specialist codegen AGENT-15-JAVASCRIPT",
                system_prompt="dossier\n" * 3000,
            )
        )

    assert len(cache_payloads) == 2
    assert "contents" not in cache_payloads[0]
    assert "contents" in cache_payloads[1]
    assert out is not None and out["__cached_input_tokens__"] == 8000


def test_gemini_explicit_cache_falls_back_inline_on_permanent_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(llm_providers, "GEMINI_EXPLICIT_CACHE_ENABLED", True)
    monkeypatch.setattr(llm_providers, "GEMINI_EXPLICIT_CACHE_MIN_CHARS", 16000)
    cache_attempts = 0
    gen_payloads: list[dict[str, Any]] = []

    async def fake_post(url: str, *, json_payload: dict[str, Any], **kwargs: Any) -> Any:
        nonlocal cache_attempts
        if url.endswith("/cachedContents"):
            cache_attempts += 1
            return _fake_response(403, "caching disabled for model")
        gen_payloads.append(json_payload)
        return _fake_response(
            200,
            {
                "candidates": [{"content": {"parts": [{"text": '{"ok": true}'}]}, "finishReason": "STOP"}],
                "usageMetadata": {"promptTokenCount": 9000, "candidatesTokenCount": 12},
            },
        )

    pkg = SimpleNamespace(GEMINI_API_KEY="test-key", _post_with_retry=fake_post)
    big_prefix = "dossier\n" * 3000
    with patch.object(llm_providers, "_pkg", return_value=pkg):
        out1 = asyncio.run(
            llm_providers._call_gemini(
                "gemini-4-neon",
                "Write file 1",
                call_context="specialist codegen AGENT-15-JAVASCRIPT",
                system_prompt=big_prefix,
            )
        )
        out2 = asyncio.run(
            llm_providers._call_gemini(
                "gemini-4-neon",
                "Write file 2",
                call_context="specialist codegen AGENT-15-JAVASCRIPT",
                system_prompt=big_prefix,
            )
        )

    # Negative cache prevents repeated doomed /cachedContents calls.
    assert cache_attempts == 1
    assert out1 is not None and out2 is not None
    assert all("systemInstruction" in p and "cachedContent" not in p for p in gen_payloads)


def test_gemini_explicit_cache_evicts_and_retries_inline_on_404(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(llm_providers, "GEMINI_EXPLICIT_CACHE_ENABLED", True)
    monkeypatch.setattr(llm_providers, "GEMINI_EXPLICIT_CACHE_MIN_CHARS", 16000)
    gen_payloads: list[dict[str, Any]] = []

    async def fake_post(url: str, *, json_payload: dict[str, Any], **kwargs: Any) -> Any:
        if url.endswith("/cachedContents"):
            return _fake_response(200, {"name": "cachedContents/expired-1"})
        gen_payloads.append(dict(json_payload))
        if len(gen_payloads) == 1:
            return _fake_response(404, "CachedContent not found")
        return _fake_response(
            200,
            {
                "candidates": [{"content": {"parts": [{"text": '{"ok": true}'}]}, "finishReason": "STOP"}],
                "usageMetadata": {"promptTokenCount": 9000, "candidatesTokenCount": 12},
            },
        )

    pkg = SimpleNamespace(GEMINI_API_KEY="test-key", _post_with_retry=fake_post)
    with patch.object(llm_providers, "_pkg", return_value=pkg):
        out = asyncio.run(
            llm_providers._call_gemini(
                "gemini-4-neon",
                "Write file",
                call_context="specialist codegen AGENT-15-JAVASCRIPT",
                system_prompt="dossier\n" * 3000,
            )
        )

    assert out is not None
    assert len(gen_payloads) == 2
    assert gen_payloads[0].get("cachedContent") == "cachedContents/expired-1"
    assert "cachedContent" not in gen_payloads[1]
    assert "systemInstruction" in gen_payloads[1]
    assert llm_providers._GEMINI_EXPLICIT_CACHES == {}


def test_gemini_explicit_cache_marks_model_unsupported_across_prefixes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(llm_providers, "GEMINI_EXPLICIT_CACHE_ENABLED", True)
    monkeypatch.setattr(llm_providers, "GEMINI_EXPLICIT_CACHE_MIN_CHARS", 16000)
    cache_attempts = 0
    gen_payloads: list[dict[str, Any]] = []

    async def fake_post(url: str, *, json_payload: dict[str, Any], **kwargs: Any) -> Any:
        nonlocal cache_attempts
        if url.endswith("/cachedContents"):
            cache_attempts += 1
            return _fake_response(
                400,
                "Explicit caching is not supported for models/gemini-4-neon.",
            )
        gen_payloads.append(json_payload)
        return _fake_response(
            200,
            {
                "candidates": [{"content": {"parts": [{"text": '{"ok": true}'}]}, "finishReason": "STOP"}],
                "usageMetadata": {"promptTokenCount": 9000, "candidatesTokenCount": 12},
            },
        )

    pkg = SimpleNamespace(GEMINI_API_KEY="test-key", _post_with_retry=fake_post)
    with patch.object(llm_providers, "_pkg", return_value=pkg):
        out1 = asyncio.run(
            llm_providers._call_gemini(
                "gemini-4-neon",
                "Write file 1",
                call_context="specialist codegen AGENT-15-JAVASCRIPT",
                system_prompt="dossier-alpha\n" * 1600,
            )
        )
        out2 = asyncio.run(
            llm_providers._call_gemini(
                "gemini-4-neon",
                "Write file 2",
                call_context="specialist codegen AGENT-15-JAVASCRIPT",
                system_prompt="dossier-beta\n" * 1600,
            )
        )

    assert cache_attempts == 1
    assert "gemini-4-neon" in llm_providers._GEMINI_EXPLICIT_CACHE_UNSUPPORTED_MODELS
    assert out1 is not None and out2 is not None
    assert all("systemInstruction" in p and "cachedContent" not in p for p in gen_payloads)


def test_safe_pg_json_dumps_preserves_regex_u0000_and_strips_real_nul_bytes() -> None:
    import json

    from orchestrator.storage_core import safe_pg_json_dumps

    ts_regex = r'const cleaned = input.replace(/[\u0000-\u001f]/g, "");'
    payload = {
        "code": ts_regex,
        "literal": r"\u0000",
        "key\x00with\x00nul": ["a\x00b", {"nested": "x\x00y"}],
        "tuple": ("one\x00two", ts_regex),
    }

    dumped = safe_pg_json_dumps(payload)
    # No encoded NUL escape remains from actual \x00 bytes, while escaped literal
    # \\u0000 survives intact and JSON parses without invalid \- escapes.
    assert r"\-" not in dumped
    assert "\\\\u0000" in dumped
    parsed = json.loads(dumped)
    assert parsed["code"] == ts_regex
    assert parsed["literal"] == r"\u0000"
    assert parsed["keywithnul"] == ["ab", {"nested": "xy"}]
    assert parsed["tuple"] == ["onetwo", ts_regex]

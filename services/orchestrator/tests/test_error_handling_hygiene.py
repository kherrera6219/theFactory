"""Unit tests for Batch A error handling, logging, and silent-catch hygiene."""

from __future__ import annotations

import asyncio
import json
import logging
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from urllib.error import HTTPError

import pytest
from orchestrator import (
    build_artifacts,
    cross_file_check,
    llm_cost_ledger,
    qdrant_store,
    runtime,
    security_engineering,
    visual_qc,
)
from orchestrator.mission_flow_v2 import build_merge_helpers, phases_build
from orchestrator.models import MissionRecord, MissionState
from orchestrator.settings import Settings

from shared_runtime.structured_logging import (
    JsonLogFormatter,
    get_current_mission_id,
)

ROOT = Path(__file__).resolve().parents[3]


def _make_settings(**overrides: Any) -> Settings:
    base = Settings(
        redis_url="redis://redis:6379/0",
        postgres_url="postgresql://postgres:postgres@postgres:5432/ulr",
        intake_stream="missions.intake",
        state_stream="missions.state",
        max_stream_len=1000,
        consumer_group="orchestrator",
        consumer_name="orchestrator-test",
        auto_transition_enabled=True,
        transition_step_seconds=0.01,
        intake_topic="intake.feature_contract.created",
        default_priority="NORMAL",
        producer_name="orchestrator",
        event_schema_path=ROOT / "schemas" / "event.envelope.schema.json",
        topics_path=ROOT / "protocol" / "topics.yaml",
        admin_api_key="admin-key",
        internal_service_api_key="worker-key",
        readonly_api_key="viewer-key",
        extra_api_keys="",
        qdrant_url="http://qdrant:6333",
        qdrant_enabled=True,
        qdrant_collection="mission_knowledge",
        qdrant_vector_size=8,
        qdrant_timeout_seconds=1.0,
    )
    return Settings(**{**base.__dict__, **overrides})


def test_record_llm_usage_logs_warning_on_failure(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    def _boom(*_args: Any, **_kwargs: Any) -> None:
        raise RuntimeError("pg connection lost")

    monkeypatch.setattr(llm_cost_ledger, "_insert_usage_sync", _boom)

    with caplog.at_level(logging.WARNING, logger="orchestrator.llm_cost_ledger"):
        asyncio.run(
            llm_cost_ledger.record_llm_usage(
                settings=object(),
                mission_id="mission-cost-1",
                agent_id="AGENT-14-PYTHON",
                provider="gemini",
                model="gemini-4-neon",
                input_tokens=100,
                output_tokens=50,
            )
        )

    warnings = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 1
    assert "mission-cost-1" in warnings[0]
    assert "AGENT-14-PYTHON" in warnings[0]
    assert "gemini-4-neon" in warnings[0]
    assert "pg connection lost" in warnings[0]


def test_produce_pod_group_standard_surfaces_static_audit_errors(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    captured_audit_ctx: dict[str, Any] = {}

    def _fail_cross_file(_code: str) -> list[dict[str, Any]]:
        raise RuntimeError("bundle parser boom")

    def _fail_security(*_args: Any, **_kwargs: Any) -> dict[str, Any]:
        raise ValueError("crypto scanner crash")

    async def _fake_standard(**_kwargs: Any) -> dict[str, Any]:
        return {
            "canonical_logicnodes": [],
            "eliminated_duplicates": 0,
            "source": "test",
            "model_provider": "test",
            "model": "test",
        }

    async def _fake_audit_event(*_args: Any, **_kwargs: Any) -> None:
        return None

    async def _fake_pod_audit(**kwargs: Any) -> dict[str, Any]:
        captured_audit_ctx.update(kwargs["mission_context"])
        return {
            "agent_id": "AGENT-12-PODA-MGR",
            "verdict": "WARN",
            "passed": False,
            "quality_score": 50,
            "findings": [],
            "source": "test",
        }

    async def _fake_persist(**kwargs: Any) -> Any:
        return MissionRecord(
            mission_id=kwargs["mission_id"],
            prompt="Build app",
            requested_target_language="python",
            metadata=kwargs["metadata"],
            state=MissionState.gating,
            created_at="2026-12-25T00:00:00+00:00",
        )

    async def _fake_send_delta(**_kwargs: Any) -> None:
        return None

    fake_pkg = SimpleNamespace(
        storage=SimpleNamespace(list_logicnodes=lambda *_args, **_kwargs: []),
        generate_pod_group_standard=_fake_standard,
        record_audit_event=_fake_audit_event,
    )
    monkeypatch.setattr(phases_build, "_pkg", lambda: fake_pkg)
    monkeypatch.setattr(phases_build, "generate_pod_audit_verdict", _fake_pod_audit)
    monkeypatch.setattr(phases_build, "_send_delta_audit_verdict", _fake_send_delta)
    monkeypatch.setattr(build_merge_helpers, "_persist_metadata", _fake_persist)
    monkeypatch.setattr(cross_file_check, "check_browser_bundle", _fail_cross_file)
    monkeypatch.setattr(security_engineering, "static_security_crypto_audit", _fail_security)

    mission = MissionRecord(
        mission_id="mission-audit-err",
        prompt="Build app",
        requested_target_language="python",
        metadata={
            "generated_output": {
                "generated_code": "print('hello world')\n",
                "language": "python",
                "filename": "app.py",
            }
        },
        state=MissionState.gating,
        created_at="2026-12-25T00:00:00+00:00",
    )

    with caplog.at_level(
        logging.WARNING,
        logger="orchestrator.mission_flow_v2.build_merge_helpers",
    ):
        asyncio.run(
            build_merge_helpers._produce_pod_group_standard(
                app=SimpleNamespace(state=SimpleNamespace()),
                settings=_make_settings(),
                validator=None,
                emit_state_event_fn=None,
                mission=mission,
            )
        )

    summary = captured_audit_ctx.get("static_audit_summary")
    assert isinstance(summary, dict)
    assert summary["cross_file_audit_error"] == "RuntimeError: bundle parser boom"
    assert summary["security_audit_error"] == "ValueError: crypto scanner crash"
    assert "cross_file_issue_count" not in summary
    assert "security_finding_count" not in summary
    assert "security_high_critical_count" not in summary

    warnings = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert any("bundle parser boom" in msg for msg in warnings)
    assert any("crypto scanner crash" in msg for msg in warnings)


def test_qdrant_payload_index_logs_debug_for_409_and_warning_for_other_failures(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    settings = _make_settings()

    def _raise_409(*_args: Any, **_kwargs: Any) -> dict[str, Any]:
        raise HTTPError(
            url="http://qdrant:6333/collections/mission_knowledge/index",
            code=409,
            msg="Conflict",
            hdrs=None,  # type: ignore[arg-type]
            fp=BytesIO(b"already exists"),
        )

    monkeypatch.setattr(qdrant_store, "_request_json", _raise_409)
    with caplog.at_level(logging.DEBUG, logger="orchestrator.qdrant_store"):
        qdrant_store._ensure_payload_index(settings, "mission_id")

    assert any(r.levelno == logging.DEBUG for r in caplog.records)
    assert not any(r.levelno >= logging.WARNING for r in caplog.records)

    caplog.clear()

    def _raise_500(*_args: Any, **_kwargs: Any) -> dict[str, Any]:
        raise HTTPError(
            url="http://qdrant:6333/collections/mission_knowledge/index",
            code=500,
            msg="Internal Server Error",
            hdrs=None,  # type: ignore[arg-type]
            fp=BytesIO(b"storage fault"),
        )

    monkeypatch.setattr(qdrant_store, "_request_json", _raise_500)
    with caplog.at_level(logging.DEBUG, logger="orchestrator.qdrant_store"):
        qdrant_store._ensure_payload_index(settings, "mission_id")

    warnings = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 1
    assert "mission_id" in warnings[0]
    assert "mission_knowledge" in warnings[0]


def test_advance_mission_lifecycle_binds_and_resets_mission_log_context(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    observed: dict[str, Any] = {}
    formatter = JsonLogFormatter(service_name="orchestrator")

    class _FakeEngine:
        async def advance(self, _app: Any, mission_id: str) -> None:
            observed["mission_id_in_ctx"] = get_current_mission_id()
            rec = logging.LogRecord(
                name="orchestrator.runtime",
                level=logging.INFO,
                pathname=__file__,
                lineno=1,
                msg="inside lifecycle",
                args=(),
                exc_info=None,
            )
            observed["formatted"] = json.loads(formatter.format(rec))
            observed["arg_mission_id"] = mission_id

    async def _no_vault(*_args: Any, **_kwargs: Any) -> dict[str, Any]:
        return {}

    monkeypatch.setattr(runtime, "load_vault", _no_vault)
    monkeypatch.setattr(runtime.storage, "fetch_mission", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(runtime, "get_lifecycle_engine", lambda _settings: _FakeEngine())

    app = SimpleNamespace(state=SimpleNamespace(settings=_make_settings(), redis=None))
    assert get_current_mission_id() is None
    asyncio.run(runtime.advance_mission_lifecycle(app, "mission-ctx-42"))
    assert get_current_mission_id() is None
    assert observed["mission_id_in_ctx"] == "mission-ctx-42"
    assert observed["formatted"]["mission_id"] == "mission-ctx-42"
    assert observed["arg_mission_id"] == "mission-ctx-42"


def test_advance_mission_lifecycle_logs_exception_with_mission_context_on_crash(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    class _CrashingEngine:
        async def advance(self, _app: Any, _mission_id: str) -> None:
            raise RuntimeError("engine exploded")

    async def _no_vault(*_args: Any, **_kwargs: Any) -> dict[str, Any]:
        return {}

    monkeypatch.setattr(runtime, "load_vault", _no_vault)
    monkeypatch.setattr(runtime.storage, "fetch_mission", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(runtime, "get_lifecycle_engine", lambda _settings: _CrashingEngine())

    app = SimpleNamespace(state=SimpleNamespace(settings=_make_settings(), redis=None))
    with caplog.at_level(logging.ERROR, logger="orchestrator.runtime"):
        asyncio.run(runtime.advance_mission_lifecycle(app, "mission-crash-7"))

    assert get_current_mission_id() is None
    error_records = [r for r in caplog.records if r.levelno == logging.ERROR]
    assert len(error_records) == 1
    assert "mission-crash-7" in error_records[0].getMessage()
    assert error_records[0].exc_info is not None
    assert "engine exploded" in str(error_records[0].exc_info[1])


def test_visual_qc_save_screenshots_logs_warning_on_corrupt_base64(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    tmp_path: Path,
) -> None:
    def _bad_decode(*_args: Any, **_kwargs: Any) -> bytes:
        raise ValueError("corrupt base64 padding")

    monkeypatch.setattr(visual_qc.base64, "b64decode", _bad_decode)

    with caplog.at_level(logging.WARNING, logger="orchestrator.visual_qc"):
        saved, inline, refs = visual_qc._save_screenshots(
            [{"label": "hero", "mime_type": "image/jpeg", "base64": "!!!not-valid!!!"}],
            output_dir=tmp_path,
            mission_id="mission-vis-1",
        )

    assert saved == []
    assert inline == []
    assert refs == []
    warnings = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 1
    assert "hero" in warnings[0]
    assert "mission-vis-1" in warnings[0]


def test_build_generated_output_artifact_raises_type_error_on_non_dict() -> None:
    with pytest.raises(TypeError, match="generated_output is required"):
        build_artifacts.build_generated_output_artifact(
            mission_id="mission-type-1",
            requested_target_language="python",
            metadata={"generated_output": "not-a-dict"},
        )

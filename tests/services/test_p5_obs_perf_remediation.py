"""Tests for Phase 5 observability, metrics, streaming, and caching remediation."""

from __future__ import annotations

import io
import json
import subprocess
import sys
import zipfile
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
import yaml
from fastapi import FastAPI
from fastapi.testclient import TestClient
from orchestrator import (
    deepwiki_atlas,
    epic_orchestrator,
    indexer_treesitter,
    local_artifact_store,
    merge_queue,
    metrics_v310,
    nightshift_scheduler,
    sprint_dispatcher,
    workspace_archive,
)
from orchestrator.settings import load_settings
from orchestrator.workspace import MissionWorkspace, WorkspaceSecurityError

from shared_runtime.structured_logging import (
    JsonLogFormatter,
    get_current_epic_id,
    get_current_mission_id,
    get_current_project_id,
    get_current_sprint_id,
    install_mission_log_context_middleware,
    project_log_context,
    sprint_log_context,
)

REPO_ROOT = Path(__file__).resolve().parents[2]


def _counter_value(counter: Any, **labels: str) -> float:
    metric = counter.labels(**labels) if labels else counter
    return float(metric._value.get())


# ---------------------------------------------------------------------------
# P5-5: metrics_v310 & orchestrator wiring
# ---------------------------------------------------------------------------


def test_metrics_v310_cardinality_and_counters() -> None:
    mq_before = _counter_value(metrics_v310.MERGE_QUEUE_OUTCOMES_TOTAL, outcome="merged")
    mq_other_before = _counter_value(metrics_v310.MERGE_QUEUE_OUTCOMES_TOTAL, outcome="other")
    metrics_v310.record_merge_queue_outcome("MERGED")
    metrics_v310.record_merge_queue_outcome("unbounded-user-value-12345")
    assert _counter_value(metrics_v310.MERGE_QUEUE_OUTCOMES_TOTAL, outcome="merged") == mq_before + 1
    assert (
        _counter_value(metrics_v310.MERGE_QUEUE_OUTCOMES_TOTAL, outcome="other")
        == mq_other_before + 1
    )

    ns_before = _counter_value(
        metrics_v310.NIGHTSHIFT_RUNS_TOTAL, status="completed", routing_mode="local_ollama"
    )
    spend_before = _counter_value(metrics_v310.NIGHTSHIFT_SPEND_USD_TOTAL)
    metrics_v310.record_nightshift_run(
        status="completed", routing_mode="local_ollama", spent_usd=0.0
    )
    metrics_v310.record_nightshift_run(
        status="completed", routing_mode="local_ollama", spent_usd=0.42
    )
    assert (
        _counter_value(
            metrics_v310.NIGHTSHIFT_RUNS_TOTAL, status="completed", routing_mode="local_ollama"
        )
        == ns_before + 2
    )
    assert (
        _counter_value(metrics_v310.NIGHTSHIFT_SPEND_USD_TOTAL)
        == pytest.approx(spend_before + 0.42)
    )

    sw_before = _counter_value(metrics_v310.SPRINT_WAVE_DISPATCHES_TOTAL, outcome="empty")
    metrics_v310.record_sprint_wave_dispatch("empty")
    assert _counter_value(metrics_v310.SPRINT_WAVE_DISPATCHES_TOTAL, outcome="empty") == sw_before + 1

    ep_before = _counter_value(metrics_v310.EPIC_INTEGRATIONS_TOTAL, outcome="passed")
    metrics_v310.record_epic_integration("passed")
    assert _counter_value(metrics_v310.EPIC_INTEGRATIONS_TOTAL, outcome="passed") == ep_before + 1


def test_metrics_v310_duplicate_lookup_returns_existing() -> None:
    existing = metrics_v310._get_metric("factory_merge_queue_outcomes_total")
    assert existing is metrics_v310.MERGE_QUEUE_OUTCOMES_TOTAL


def test_dispatch_ready_sprint_wave_records_metric_and_context(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    observed: list[tuple[str | None, str | None]] = []

    def _fake_fetch(_settings: Any, pid: str, sid: str) -> dict[str, Any]:
        observed.append((get_current_project_id(), get_current_sprint_id()))
        return {"sprint_id": sid, "project_id": pid, "status": "paused"}

    monkeypatch.setattr(sprint_dispatcher.storage_sprints, "fetch_project_sprint", _fake_fetch)
    monkeypatch.setattr(sprint_dispatcher.storage_sprints, "list_sprint_items", lambda *_: [])
    before = _counter_value(metrics_v310.SPRINT_WAVE_DISPATCHES_TOTAL, outcome="inactive")

    res = sprint_dispatcher.dispatch_ready_sprint_wave(
        load_settings(), project_id="proj-alpha", sprint_id="spr-42"
    )
    assert res["launched"] == []
    assert observed == [("project-proj-alpha", "spr-42")]
    assert _counter_value(metrics_v310.SPRINT_WAVE_DISPATCHES_TOTAL, outcome="inactive") == before + 1
    assert get_current_project_id() is None
    assert get_current_sprint_id() is None


@pytest.mark.asyncio
async def test_merge_queue_empty_records_metric_and_context(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen_projects: list[str | None] = []

    def _fake_list(_settings: Any, _pid: str, **_kw: Any) -> list[dict[str, Any]]:
        seen_projects.append(get_current_project_id())
        return []

    monkeypatch.setattr(merge_queue.storage_sprints, "list_merge_queue_items", _fake_list)
    before = _counter_value(metrics_v310.MERGE_QUEUE_OUTCOMES_TOTAL, outcome="queue_empty")

    res = await merge_queue.process_next_merge_queue_item(
        load_settings(), project_id="proj-mq"
    )
    assert res == {"processed": False, "reason": "queue_empty"}
    assert _counter_value(metrics_v310.MERGE_QUEUE_OUTCOMES_TOTAL, outcome="queue_empty") == before + 1
    assert get_current_project_id() is None


@pytest.mark.asyncio
async def test_nightshift_emergency_stop_records_metric(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = FastAPI()
    app.state.settings = load_settings()
    monkeypatch.setattr(
        nightshift_scheduler.storage_nightshift,
        "get_nightshift_policy",
        lambda *_a, **_kw: {"emergency_stopped": True},
    )
    before = _counter_value(
        metrics_v310.NIGHTSHIFT_RUNS_TOTAL,
        status="emergency_stopped",
        routing_mode="none",
    )
    res = await nightshift_scheduler.execute_project_nightshift_run(app, project_id="proj-ns")
    assert res["reason"] == "emergency_stopped"
    assert (
        _counter_value(
            metrics_v310.NIGHTSHIFT_RUNS_TOTAL,
            status="emergency_stopped",
            routing_mode="none",
        )
        == before + 1
    )


@pytest.mark.asyncio
async def test_verify_epic_integration_binds_epic_context_and_records_metric(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    seen: list[tuple[str | None, str | None]] = []

    def _fake_fetch(_settings: Any, pid: str, eid: str) -> dict[str, Any]:
        seen.append((get_current_project_id(), get_current_epic_id()))
        return {
            "project_id": pid,
            "epic_id": eid,
            "title": "Demo Epic",
            "contract": {"api_endpoints": [], "sql_migrations": []},
            "contract_digest": "deadbeef" * 8,
            "components": [],
        }

    monkeypatch.setattr(epic_orchestrator.storage_epics, "fetch_project_epic", _fake_fetch)
    monkeypatch.setattr(
        epic_orchestrator.storage_epics, "upsert_project_epic", lambda *_a, **_kw: None
    )
    monkeypatch.setattr(
        epic_orchestrator,
        "run_project_integration",
        lambda **_kw: {"integration_passed": True},
    )

    async def _fake_e2e(**_kw: Any) -> dict[str, Any]:
        return {"passed": True, "backend_mode": "fixture"}

    monkeypatch.setattr(epic_orchestrator, "_run_epic_e2e_sandbox_verification", _fake_e2e)
    monkeypatch.setattr(epic_orchestrator, "workspace_root", lambda: str(tmp_path))

    before = _counter_value(metrics_v310.EPIC_INTEGRATIONS_TOTAL, outcome="passed")
    await epic_orchestrator.verify_epic_integration(
        app=None, settings=load_settings(), project_id="proj-ep", epic_id="epic-99"
    )
    assert any(pair == ("project-proj-ep", "epic-99") for pair in seen)
    assert _counter_value(metrics_v310.EPIC_INTEGRATIONS_TOTAL, outcome="passed") == before + 1
    assert get_current_epic_id() is None


# ---------------------------------------------------------------------------
# P5-6: structured_logging, promtail-config, mission-lifecycle.json
# ---------------------------------------------------------------------------


def test_middleware_extracts_project_sprint_epic_and_nightshift_context() -> None:
    app = FastAPI()
    install_mission_log_context_middleware(app)
    captured: list[dict[str, str | None]] = []

    def _snap() -> dict[str, str | None]:
        return {
            "mission_id": get_current_mission_id(),
            "project_id": get_current_project_id(),
            "sprint_id": get_current_sprint_id(),
            "epic_id": get_current_epic_id(),
        }

    @app.get("/v1/projects/{project_id}/sprints/{sprint_id}")
    async def _sprint(project_id: str, sprint_id: str) -> dict[str, str]:
        captured.append(_snap())
        return {"project_id": project_id, "sprint_id": sprint_id}

    @app.get("/v1/projects/{project_id}/epics/{epic_id}")
    async def _epic(project_id: str, epic_id: str) -> dict[str, str]:
        captured.append(_snap())
        return {"project_id": project_id, "epic_id": epic_id}

    @app.get("/v1/nightshift/{project_id}/status")
    async def _ns_proj(project_id: str) -> dict[str, str]:
        captured.append(_snap())
        return {"project_id": project_id}

    @app.get("/v1/nightshift/inbox")
    async def _ns_inbox() -> dict[str, bool]:
        captured.append(_snap())
        return {"ok": True}

    @app.get("/v1/nightshift/proposals/{proposal_id}")
    async def _ns_prop(proposal_id: str) -> dict[str, str]:
        captured.append(_snap())
        return {"proposal_id": proposal_id}

    @app.get("/v1/healthz")
    async def _hdr() -> dict[str, bool]:
        captured.append(_snap())
        return {"ok": True}

    client = TestClient(app)
    assert client.get("/v1/projects/p-1/sprints/s-2").status_code == 200
    assert client.get("/v1/projects/p-3/epics/e-4").status_code == 200
    assert client.get("/v1/nightshift/p-ns/status").status_code == 200
    assert client.get("/v1/nightshift/inbox").status_code == 200
    assert client.get("/v1/nightshift/proposals/prop-1").status_code == 200
    assert client.get(
        "/v1/healthz",
        headers={"X-Project-Id": "p-hdr", "X-Sprint-Id": "s-hdr", "X-Epic-Id": "e-hdr"},
    ).status_code == 200

    assert captured == [
        {"mission_id": None, "project_id": "p-1", "sprint_id": "s-2", "epic_id": None},
        {"mission_id": None, "project_id": "p-3", "sprint_id": None, "epic_id": "e-4"},
        {"mission_id": None, "project_id": "p-ns", "sprint_id": None, "epic_id": None},
        {"mission_id": None, "project_id": None, "sprint_id": None, "epic_id": None},
        {"mission_id": None, "project_id": None, "sprint_id": None, "epic_id": None},
        {"mission_id": None, "project_id": "p-hdr", "sprint_id": "s-hdr", "epic_id": "e-hdr"},
    ]


def test_json_log_formatter_emits_project_and_sprint_ids_only_when_bound() -> None:
    import logging

    formatter = JsonLogFormatter(service_name="orchestrator")
    rec = logging.LogRecord("t", logging.INFO, __file__, 1, "msg", (), None)
    plain = json.loads(formatter.format(rec))
    assert "project_id" not in plain
    assert "sprint_id" not in plain

    with project_log_context("p-9"), sprint_log_context("s-9"):
        bound = json.loads(formatter.format(rec))
    assert bound["project_id"] == "p-9"
    assert bound["sprint_id"] == "s-9"


def test_promtail_and_mission_lifecycle_dashboard_configs() -> None:
    promtail_path = REPO_ROOT / "deploy" / "monitoring" / "promtail" / "promtail-config.yml"
    promtail_cfg = yaml.safe_load(promtail_path.read_text(encoding="utf-8"))
    stages = promtail_cfg["scrape_configs"][0]["pipeline_stages"]
    exprs = stages[0]["json"]["expressions"]
    meta = stages[2]["structured_metadata"]
    for key in ("trace_id", "span_id", "mission_id", "correlation_id", "agent_id"):
        assert key in exprs
        assert key in meta

    dash_path = (
        REPO_ROOT
        / "deploy"
        / "monitoring"
        / "grafana"
        / "provisioning"
        / "dashboards"
        / "json"
        / "mission-lifecycle.json"
    )
    raw = dash_path.read_text(encoding="utf-8")
    assert "DS_PROMETHEUS" not in raw
    dashboard = json.loads(raw)
    assert dashboard["templating"]["list"] == []
    assert all(p["datasource"]["uid"] == "prometheus" for p in dashboard["panels"])


# ---------------------------------------------------------------------------
# P5-12: deepwiki_atlas batched git cat-file --batch + aggregate byte cap
# ---------------------------------------------------------------------------


def test_deepwiki_read_files_at_commit_batches_cat_file_and_caps_bytes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = replace(load_settings(), workspace_root=tmp_path)
    ws = MissionWorkspace.create_from_files(
        {
            "a.py": "print('v1-a')\n",
            "b.py": "print('v1-b')\n",
            "bin.dat": b"\x00\x01\x02\x03",
        },
        display_name="dw-batch",
        settings=settings,
    )
    v1_commit = ws.current_head()
    ws.write_files({"a.py": "print('v2-a')\n", "b.py": "print('v2-b')\n"}, message="v2")
    v2_commit = ws.current_head()

    popen_calls: list[list[str]] = []
    real_popen = subprocess.Popen

    def _spy_popen(cmd: Any, *args: Any, **kwargs: Any) -> Any:
        popen_calls.append(list(cmd))
        return real_popen(cmd, *args, **kwargs)

    monkeypatch.setattr(deepwiki_atlas.subprocess, "Popen", _spy_popen)
    snap = deepwiki_atlas._read_files_at_commit(ws, v1_commit, v2_commit)
    cat_file_calls = [c for c in popen_calls if "cat-file" in c and "--batch" in c]
    assert len(cat_file_calls) == 1
    assert not any("show" in c for c in popen_calls)
    assert snap == {"a.py": "print('v1-a')\n", "b.py": "print('v1-b')\n"}

    capped = deepwiki_atlas._read_files_at_commit(
        ws, v1_commit, v2_commit, max_total_bytes=len(b"print('v1-a')\n")
    )
    assert list(capped.keys()) == ["a.py"]

    wt_capped = deepwiki_atlas._read_files_at_commit(
        ws, v2_commit, v2_commit, max_total_bytes=len(b"print('v2-a')\n")
    )
    assert list(wt_capped.keys()) == ["a.py"]


# ---------------------------------------------------------------------------
# P5-14: workspace_archive & local_artifact_store streaming
# ---------------------------------------------------------------------------


def _make_zip_bytes(files: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, data in files.items():
            zf.writestr(name, data)
    return buf.getvalue()


def test_extract_zip_streams_cleanly_and_cleans_stage_on_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ws_dir = tmp_path / "ws"
    archive = _make_zip_bytes(
        {
            "repo-root/src/app.py": b"print('hi')\n",
            "repo-root/README.md": b"# Hi\n",
        }
    )
    prefix = workspace_archive.extract_zip_into_workspace(archive, ws_dir)
    assert prefix == "repo-root/"
    assert (ws_dir / "src" / "app.py").read_bytes() == b"print('hi')\n"
    assert (ws_dir / "README.md").read_bytes() == b"# Hi\n"
    assert not list(tmp_path.glob(".zip-stage-*"))

    monkeypatch.setattr(workspace_archive, "MAX_WORKSPACE_UNCOMPRESSED_BYTES", 8)
    bad_dir = tmp_path / "ws-bomb"
    with pytest.raises(WorkspaceSecurityError, match="uncompressed"):
        workspace_archive.extract_zip_into_workspace(
            _make_zip_bytes({"a.txt": b"12345", "b.txt": b"67890"}), bad_dir
        )
    assert not list(tmp_path.glob(".zip-stage-*"))
    assert not (bad_dir / "a.txt").exists()


def test_export_workspace_zip_streams_chunks(tmp_path: Path) -> None:
    settings = replace(load_settings(), workspace_root=tmp_path)
    ws = MissionWorkspace.create_from_files({"hello.txt": "world\n"}, settings=settings)
    chunks = list(workspace_archive.iter_workspace_zip_chunks(ws.workspace_dir, chunk_size=1024))
    assert chunks
    raw = b"".join(chunks)
    with zipfile.ZipFile(io.BytesIO(raw), "r") as zf:
        assert "hello.txt" in zf.namelist()

    exported = workspace_archive.export_workspace_zip_bytes(ws.workspace_dir)
    assert exported == raw
    with pytest.raises(WorkspaceSecurityError, match="export exceeds"):
        workspace_archive.export_workspace_zip_bytes(ws.workspace_dir, max_bytes=4)


def test_local_artifact_store_streaming_hash_and_chunks(tmp_path: Path) -> None:
    lite = replace(
        load_settings(),
        delivery_dir=tmp_path,
        object_storage_enabled=False,
        object_storage_local_fallback_enabled=True,
        environment="development",
    )
    payload = b"chunked-data-" * 6000
    stored = local_artifact_store.put_local_object(
        lite, key="missions/m-s/big.bin", body=payload
    )
    assert local_artifact_store._sha256_file_stream(Path(stored["path"])) == stored["content_sha256"]

    streamed = list(
        local_artifact_store.iter_local_object_chunks(
            lite, "missions/m-s/big.bin", chunk_size=4096
        )
    )
    assert len(streamed) > 1
    assert b"".join(streamed) == payload

    with pytest.raises(FileNotFoundError):
        list(local_artifact_store.iter_local_object_chunks(lite, "missions/m-s/missing.bin"))

    Path(stored["path"]).write_bytes(payload + b"tamper")
    with pytest.raises(ValueError, match="SHA-256 verification failed"):
        list(
            local_artifact_store.iter_local_object_chunks(
                lite,
                "missions/m-s/big.bin",
                expected_sha256=stored["content_sha256"],
            )
        )


# ---------------------------------------------------------------------------
# P5-15: indexer_treesitter positive + negative parser cache
# ---------------------------------------------------------------------------


def test_treesitter_pack_parser_caches_hits_and_misses(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    indexer_treesitter.set_treesitter_parser_factory(None)
    calls: list[str] = []

    def _fake_resolve(alias: str) -> Any:
        calls.append(alias)
        if alias == "fake_present":
            return (lambda a: SimpleNamespace(lang=a), SimpleNamespace(lang=alias))
        return (indexer_treesitter._MISSING, None)

    monkeypatch.setattr(indexer_treesitter, "_resolve_pack_getter", _fake_resolve)
    try:
        assert indexer_treesitter._try_pack_parser("fake_absent") is None
        assert indexer_treesitter._try_pack_parser("fake_absent") is None
        assert calls == ["fake_absent"]

        p1 = indexer_treesitter._try_pack_parser("fake_present")
        p2 = indexer_treesitter._try_pack_parser("fake_present")
        assert p1.lang == "fake_present"
        assert p2.lang == "fake_present"
        assert calls == ["fake_absent", "fake_present"]

        indexer_treesitter.set_treesitter_parser_factory(None)
        assert indexer_treesitter._try_pack_parser("fake_absent") is None
        assert calls == ["fake_absent", "fake_present", "fake_absent"]
    finally:
        indexer_treesitter.set_treesitter_parser_factory(None)
        monkeypatch.undo()
        assert sys.modules  # sanity check

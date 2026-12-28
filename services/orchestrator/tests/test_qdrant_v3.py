"""Unit tests for v3.0.0 Qdrant metrics, live readiness, dim mismatch, and payload filters."""

from __future__ import annotations

from typing import Any

import pytest
from orchestrator import data_plane_metrics, qdrant_store
from orchestrator.settings import Settings, load_settings


def _qsettings(**overrides: Any) -> Settings:
    base = load_settings()
    fields = {f.name: getattr(base, f.name) for f in base.__dataclass_fields__.values()}
    fields.update(
        {
            "qdrant_enabled": True,
            "qdrant_url": "http://qdrant:6333",
            "qdrant_collection": "mission_knowledge",
            "qdrant_vector_size": 8,
            "knowledge_embedding_provider": "deterministic",
        }
    )
    fields.update(overrides)
    return Settings(**fields)


def test_qdrant_ready_live_post_warmup_probe_and_metrics(monkeypatch: pytest.MonkeyPatch) -> None:
    qdrant_store._COLLECTION_CACHE.clear()
    settings = _qsettings()
    state = {"alive": True, "gets": 0}

    def _req(_s: Settings, method: str, path: str, payload: Any = None) -> dict[str, Any]:
        _ = payload
        if method == "GET":
            state["gets"] += 1
            if not state["alive"]:
                raise RuntimeError("qdrant crashed")
            return {"result": {"config": {"params": {"vectors": {"size": 8}}}}}
        return {"status": "ok"}

    monkeypatch.setattr(qdrant_store, "_request_json", _req)
    assert qdrant_store.qdrant_ready(settings) is True
    assert data_plane_metrics.OPTIONAL_ADAPTER_ENABLED.labels(adapter="qdrant")._value.get() == 1
    assert data_plane_metrics.OPTIONAL_ADAPTER_READY.labels(adapter="qdrant")._value.get() == 1

    # Simulate post-warmup crash: live probe MUST detect it and flip ready to 0.
    state["alive"] = False
    assert qdrant_store.qdrant_ready(settings) is False
    assert data_plane_metrics.OPTIONAL_ADAPTER_READY.labels(adapter="qdrant")._value.get() == 0
    assert state["gets"] == 2

    # Recovery without restart.
    state["alive"] = True
    assert qdrant_store.qdrant_ready(settings) is True
    assert data_plane_metrics.OPTIONAL_ADAPTER_READY.labels(adapter="qdrant")._value.get() == 1


def test_qdrant_ensure_collection_logs_error_on_dimension_mismatch(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    qdrant_store._COLLECTION_CACHE.clear()
    settings = _qsettings(qdrant_vector_size=256)
    monkeypatch.setattr(
        qdrant_store,
        "_request_json",
        lambda _s, method, _p, payload=None: (
            {"result": {"config": {"params": {"vectors": {"size": 64}}}}}
            if method == "GET"
            else {"status": "ok"}
        ),
    )
    with caplog.at_level("ERROR", logger="orchestrator.qdrant_store"):
        qdrant_store.ensure_collection(settings)
    assert any("vector size mismatch" in m and "existing=64" in m for m in caplog.messages)


def test_qdrant_search_knowledge_applies_scope_owner_and_pack_key_filters(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: list[dict[str, Any]] = []
    monkeypatch.setattr(qdrant_store, "ensure_collection", lambda _s: None)
    monkeypatch.setattr(
        qdrant_store,
        "_request_json",
        lambda _s, _m, _p, payload=None: captured.append(payload or {}) or {"result": []},
    )
    qdrant_store.search_knowledge(
        _qsettings(),
        [0.1] * 8,
        scope="project",
        owner="tenant-a",
        pack_key="project:tenant-a:p1",
        kind="knowledge_pack",
        top_k=5,
    )
    must = captured[0]["filter"]["must"]
    assert {"key": "scope", "match": {"value": "project"}} in must
    assert {"key": "owner", "match": {"value": "tenant-a"}} in must
    assert {"key": "pack_key", "match": {"value": "project:tenant-a:p1"}} in must
    assert {"key": "kind", "match": {"value": "knowledge_pack"}} in must


def test_qdrant_upsert_refuses_unavailable_embedding(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(qdrant_store, "ensure_collection", lambda _s: None)
    monkeypatch.setattr(qdrant_store, "_vector_for_content", lambda *_a: None)
    with pytest.raises(RuntimeError, match="embedding vector unavailable"):
        qdrant_store.upsert_knowledge(_qsettings(), "m1", "k1", {"combined_text": "hi"}, "2026-12-28T00:00:00Z")


def test_qdrant_point_exists_and_search_results(monkeypatch: pytest.MonkeyPatch) -> None:
    from urllib.error import HTTPError

    monkeypatch.setattr(qdrant_store, "ensure_collection", lambda _s: None)
    assert qdrant_store.point_exists(_qsettings(qdrant_enabled=False), "m1", "k1") is False

    monkeypatch.setattr(
        qdrant_store,
        "_request_json",
        lambda *_a, **_kw: (_ for _ in ()).throw(HTTPError("http://q", 404, "not found", {}, None)),  # type: ignore[arg-type]
    )
    assert qdrant_store.point_exists(_qsettings(), "m1", "k1") is False

    monkeypatch.setattr(
        qdrant_store,
        "_request_json",
        lambda *_a, **_kw: (_ for _ in ()).throw(RuntimeError("boom")),
    )
    assert qdrant_store.point_exists(_qsettings(), "m1", "k1") is False

    monkeypatch.setattr(
        qdrant_store,
        "_request_json",
        lambda *_a, **_kw: {
            "result": [
                {
                    "id": "pt-1",
                    "score": 0.91,
                    "payload": {
                        "mission_id": "m1",
                        "knowledge_id": "k1",
                        "content": {"title": "T"},
                        "created_at": "2026-12-28T00:00:00Z",
                    },
                }
            ]
        },
    )
    hits = qdrant_store.search_knowledge(_qsettings(), [0.1] * 8, mission_id="m1", top_k=3)
    assert len(hits) == 1
    assert hits[0]["knowledge_id"] == "k1"
    assert hits[0]["score"] == 0.91

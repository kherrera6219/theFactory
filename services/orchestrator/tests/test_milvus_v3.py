"""Unit tests for v3.0.0 Milvus metrics, dim mismatch, compaction attribution, and filters."""

from __future__ import annotations

import json
from typing import Any

import pytest
from orchestrator import data_plane_metrics, milvus_store
from orchestrator.settings import Settings, load_settings


def _msettings(**overrides: Any) -> Settings:
    base = load_settings()
    fields = {f.name: getattr(base, f.name) for f in base.__dataclass_fields__.values()}
    fields.update(
        {
            "milvus_enabled": True,
            "milvus_uri": "http://milvus:19530",
            "milvus_collection": "mission_knowledge",
            "milvus_vector_size": 256,
            "knowledge_embedding_provider": "deterministic",
        }
    )
    fields.update(overrides)
    return Settings(**fields)


def test_milvus_compact_content_preserves_attribution_and_v015_ids() -> None:
    big_content = {
        "language": "python",
        "category": "playbook",
        "kind": "knowledge_pack",
        "mission_id": "pack:org:default:phase-01",
        "doc_version_id": "dv-123",
        "logical_doc_id": "P1-02",
        "revision_id": "krev-999",
        "pack_key": "organization:default:phase-01",
        "scope": "organization",
        "owner": "default",
        "title": "User Story Playbook",
        "source": "Internal Standards",
        "url": "https://docs.example.test/p1-02",
        "agents": ["AGENT-01-PM"],
        "deliverable": "Feature Contract",
        "summary": "Write testable acceptance criteria.",
        "combined_text": "A" * 80_000,
    }
    compacted_raw = milvus_store._compact_milvus_content(big_content)
    assert len(compacted_raw.encode("utf-8")) <= milvus_store._MILVUS_MAX_CONTENT_BYTES
    compacted = json.loads(compacted_raw)
    assert compacted["_milvus_truncated"] is True
    for key in (
        "doc_version_id",
        "logical_doc_id",
        "revision_id",
        "pack_key",
        "title",
        "source",
        "url",
        "agents",
        "deliverable",
        "summary",
    ):
        assert compacted[key] == big_content[key]


def test_milvus_ensure_collection_logs_dimension_mismatch_and_records_metrics(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    milvus_store._COLLECTION_CACHE.clear()
    milvus_store._CLIENT_CACHE.clear()

    class _DimClient:
        def has_collection(self, **_kw: Any) -> bool:
            return True

        def describe_collection(self, **_kw: Any) -> dict[str, Any]:
            return {"fields": [{"name": "vector", "params": {"dim": 64}}]}

    monkeypatch.setattr(milvus_store, "MilvusClient", lambda **_kw: _DimClient())
    settings = _msettings(milvus_vector_size=256)
    with caplog.at_level("ERROR", logger="orchestrator.milvus_store"):
        assert milvus_store.milvus_ready(settings) is True
    assert any("vector dimension mismatch" in m and "existing=64" in m for m in caplog.messages)
    assert data_plane_metrics.OPTIONAL_ADAPTER_ENABLED.labels(adapter="milvus")._value.get() == 1
    assert data_plane_metrics.OPTIONAL_ADAPTER_READY.labels(adapter="milvus")._value.get() == 1


def test_milvus_search_applies_scope_owner_and_pack_key_filters(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: list[dict[str, Any]] = []

    class _SearchClient:
        def search(self, **kwargs: Any) -> list[list[dict[str, Any]]]:
            captured.append(kwargs)
            return [[]]

    monkeypatch.setattr(milvus_store, "ensure_collection", lambda _s: None)
    monkeypatch.setattr(milvus_store, "_client", lambda _s: _SearchClient())
    milvus_store.search_knowledge(
        _msettings(milvus_vector_size=4),
        [0.1, 0.2, 0.3, 0.4],
        scope="project",
        owner="tenant-b",
        pack_key="project:tenant-b:custom",
        kind="knowledge_pack",
        top_k=5,
    )
    expr = captured[0]["filter"]
    assert 'scope == "project"' in expr
    assert 'owner == "tenant-b"' in expr
    assert 'pack_key == "project:tenant-b:custom"' in expr
    assert 'kind == "knowledge_pack"' in expr


def test_milvus_load_state_unloaded_search_hits_and_point_exists_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    milvus_store._COLLECTION_CACHE.clear()
    milvus_store._CLIENT_CACHE.clear()

    class _FullClient:
        def __init__(self) -> None:
            self.load_state = "Loaded"

        def has_collection(self, **_kw: Any) -> bool:
            return True

        def get_load_state(self, **_kw: Any) -> dict[str, Any]:
            return {"state": self.load_state}

        def query(self, **_kw: Any) -> list[dict[str, Any]]:
            raise RuntimeError("query failed")

        def search(self, **_kw: Any) -> list[list[dict[str, Any]]]:
            return [
                [
                    {
                        "distance": 0.88,
                        "entity": {
                            "mission_id": "m1",
                            "knowledge_id": "k1",
                            "content": '{"combined_text": "hello"}',
                            "created_at": "2026-12-28T00:00:00Z",
                        },
                    }
                ]
            ]

    client = _FullClient()
    monkeypatch.setattr(milvus_store, "MilvusClient", lambda **_kw: client)
    settings = _msettings(milvus_vector_size=4)
    assert milvus_store.milvus_ready(settings) is True
    client.load_state = "NotLoad"
    assert milvus_store.milvus_ready(settings) is False

    client.load_state = "Loaded"
    assert milvus_store.point_exists(_msettings(milvus_enabled=False), "m1", "k1") is False
    assert milvus_store.point_exists(settings, "m1", "k1") is False

    hits = milvus_store.search_knowledge(settings, [0.1, 0.2, 0.3, 0.4], mission_id="m1", top_k=3)
    assert len(hits) == 1
    assert hits[0]["knowledge_id"] == "k1"
    assert hits[0]["score"] == 0.88

    monkeypatch.setattr(milvus_store, "_vector_for_content", lambda *_a: None)
    with pytest.raises(RuntimeError, match="embedding vector unavailable"):
        milvus_store.upsert_knowledge(settings, "m1", "k1", {"combined_text": "hi"}, "2026-12-28T00:00:00Z")

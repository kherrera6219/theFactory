"""Unit tests for v3.0.0 Neo4j bounded traversal and stale DEPENDS_ON edge pruning."""

from __future__ import annotations

from typing import Any

import pytest
from orchestrator import neo4j_store
from orchestrator.settings import load_settings


def test_upsert_logicnode_prunes_stale_edges_and_batches_current_deps(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[str, dict[str, Any]]] = []
    monkeypatch.setattr(neo4j_store, "ensure_schema", lambda _s: None)
    monkeypatch.setattr(
        neo4j_store,
        "_execute_cypher",
        lambda _s, stmt, params=None: calls.append((stmt, dict(params or {}))) or [],
    )

    neo4j_store.upsert_logicnode(
        load_settings(),
        "m-graph",
        "node-c",
        {"dependencies": ["node-a", "node-b"]},
        "2026-12-28T00:00:00Z",
    )

    assert len(calls) == 3
    assert "DELETE rel" in calls[1][0]
    assert "NOT dep.node_id IN $dependencies" in calls[1][0]
    assert calls[1][1]["dependencies"] == ["node-a", "node-b"]
    assert "UNWIND $dependencies AS dep_id" in calls[2][0]


def test_list_logicnodes_by_depth_bounds_traversal_to_32_hops(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: list[str] = []
    monkeypatch.setattr(neo4j_store, "ensure_schema", lambda _s: None)
    monkeypatch.setattr(
        neo4j_store,
        "_query_rows",
        lambda _s, stmt, _params=None: captured.append(stmt) or [{"node_id": "n1", "node_json": "{}", "depth": 2}],
    )

    rows = neo4j_store.list_logicnodes_by_depth(load_settings(), "m-graph", 10)
    assert len(rows) == 1
    assert "DEPENDS_ON*1..32" in captured[0]
    assert "DEPENDS_ON*]" not in captured[0]

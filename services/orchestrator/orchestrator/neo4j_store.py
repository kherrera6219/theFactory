from __future__ import annotations

import base64
import json
import time
from typing import Any
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from .data_plane_metrics import (
    observe_optional_adapter_operation,
    set_optional_adapter_enabled,
    set_optional_adapter_ready,
)
from .settings import Settings
from .storage_core import factory_json_dumps

_SCHEMA_CACHE: set[str] = set()
_ADAPTER = "neo4j"


def _cache_key(settings: Settings) -> str:
    return (
        f"{settings.neo4j_url.rstrip('/')}:"
        f"{settings.neo4j_database}:"
        f"{settings.neo4j_username}"
    )


def _request_json(
    settings: Settings,
    path: str,
    payload: dict[str, Any],
) -> dict[str, Any]:
    from .tracing import current_span_id, current_trace_id
    url = _validated_http_url(settings.neo4j_url, path, service="neo4j")
    auth = f"{settings.neo4j_username}:{settings.neo4j_password}".encode("utf-8")
    token = base64.b64encode(auth).decode("ascii")
    body = factory_json_dumps(payload).encode("utf-8")
    headers = {
        "Accept": "application/json",
        "Content-Type": "application/json",
        "Authorization": f"Basic {token}",
    }
    trace_id = current_trace_id()
    if trace_id:
        headers["x-trace-id"] = trace_id
    span_id = current_span_id()
    if span_id:
        headers["x-span-id"] = span_id

    request = Request(
        url,
        method="POST",
        data=body,
        headers=headers,
    )
    with urlopen(request, timeout=settings.neo4j_timeout_seconds) as response:  # nosec B310
        raw = response.read().decode("utf-8")
    if not raw:
        return {}
    data = json.loads(raw)
    return data if isinstance(data, dict) else {}


def _validated_http_url(base_url: str, path: str, *, service: str) -> str:
    parsed = urlparse(base_url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError(f"{service} url must use http or https")
    if not path.startswith("/"):
        raise ValueError("request path must start with '/'")
    return f"{base_url.rstrip('/')}{path}"


def _execute_cypher(
    settings: Settings,
    statement: str,
    parameters: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    payload = {
        "statements": [
            {
                "statement": statement,
                "parameters": parameters or {},
            }
        ]
    }
    response = _request_json(
        settings,
        f"/db/{settings.neo4j_database}/tx/commit",
        payload,
    )

    errors = response.get("errors", []) if isinstance(response, dict) else []
    if errors:
        first = errors[0] if isinstance(errors[0], dict) else {}
        code = str(first.get("code", "Neo4jError"))
        message = str(first.get("message", "unknown neo4j error"))
        raise RuntimeError(f"{code}: {message}")

    results = response.get("results", []) if isinstance(response, dict) else []
    return results if isinstance(results, list) else []


def _query_rows(
    settings: Settings,
    statement: str,
    parameters: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    results = _execute_cypher(settings, statement, parameters)
    if not results:
        return []
    first = results[0] if isinstance(results[0], dict) else {}
    columns = first.get("columns", []) if isinstance(first, dict) else []
    data = first.get("data", []) if isinstance(first, dict) else []
    if not isinstance(columns, list) or not isinstance(data, list):
        return []

    rows: list[dict[str, Any]] = []
    for entry in data:
        if not isinstance(entry, dict):
            continue
        row = entry.get("row", [])
        if not isinstance(row, list):
            continue
        rows.append({str(columns[i]): row[i] for i in range(min(len(columns), len(row)))})
    return rows


def ensure_schema(settings: Settings) -> None:
    set_optional_adapter_enabled(_ADAPTER, enabled=settings.neo4j_enabled)
    if not settings.neo4j_enabled:
        return

    cache_key = _cache_key(settings)
    if cache_key in _SCHEMA_CACHE:
        return

    started = time.perf_counter()
    success = False
    try:
        _execute_cypher(
            settings,
            "CREATE CONSTRAINT mission_id_unique IF NOT EXISTS "
            "FOR (m:Mission) REQUIRE m.mission_id IS UNIQUE",
        )
        _execute_cypher(
            settings,
            "CREATE CONSTRAINT knowledge_composite_unique IF NOT EXISTS "
            "FOR (k:Knowledge) REQUIRE (k.mission_id, k.knowledge_id) IS UNIQUE",
        )
        _execute_cypher(
            settings,
            "CREATE CONSTRAINT audit_composite_unique IF NOT EXISTS "
            "FOR (a:AuditReport) REQUIRE (a.mission_id, a.audit_id) IS UNIQUE",
        )
        _execute_cypher(
            settings,
            "CREATE CONSTRAINT logicnode_composite_unique IF NOT EXISTS "
            "FOR (l:LogicNode) REQUIRE (l.mission_id, l.node_id) IS UNIQUE",
        )
        _execute_cypher(
            settings,
            "CREATE CONSTRAINT codemodule_composite_unique IF NOT EXISTS "
            "FOR (cm:CodeModule) REQUIRE (cm.workspace_id, cm.commit_sha, cm.path) IS UNIQUE",
        )
        _SCHEMA_CACHE.add(cache_key)
        success = True
    finally:
        observe_optional_adapter_operation(
            adapter=_ADAPTER,
            operation="ensure_schema",
            duration_seconds=time.perf_counter() - started,
            success=success,
        )


def neo4j_ready(settings: Settings) -> bool:
    set_optional_adapter_enabled(_ADAPTER, enabled=settings.neo4j_enabled)
    if not settings.neo4j_enabled:
        set_optional_adapter_ready(_ADAPTER, ready=False)
        return False

    started = time.perf_counter()
    ready = False
    try:
        ensure_schema(settings)
        rows = _query_rows(settings, "RETURN 1 AS ok")
        ready = bool(rows and rows[0].get("ok") == 1)
    except Exception:
        set_optional_adapter_ready(_ADAPTER, ready=False)
        observe_optional_adapter_operation(
            adapter=_ADAPTER,
            operation="ready_check",
            duration_seconds=time.perf_counter() - started,
            success=False,
        )
        return False
    set_optional_adapter_ready(_ADAPTER, ready=ready)
    observe_optional_adapter_operation(
        adapter=_ADAPTER,
        operation="ready_check",
        duration_seconds=time.perf_counter() - started,
        success=ready,
    )
    return ready


def upsert_knowledge(
    settings: Settings,
    mission_id: str,
    knowledge_id: str,
    content: dict[str, Any],
    created_at: str,
) -> None:
    set_optional_adapter_enabled(_ADAPTER, enabled=settings.neo4j_enabled)
    if not settings.neo4j_enabled:
        return
    started = time.perf_counter()
    success = False
    try:
        ensure_schema(settings)
        _execute_cypher(
            settings,
            "MERGE (m:Mission {mission_id: $mission_id}) "
            "ON CREATE SET m.created_at = $created_at "
            "SET m.updated_at = $created_at "
            "MERGE (k:Knowledge {mission_id: $mission_id, knowledge_id: $knowledge_id}) "
            "SET k.content_json = $content_json, "
            "    k.created_at = $created_at, "
            "    k.updated_at = $created_at "
            "MERGE (m)-[:HAS_KNOWLEDGE]->(k)",
            {
                "mission_id": mission_id,
                "knowledge_id": knowledge_id,
                "content_json": json.dumps(content, separators=(",", ":"), sort_keys=True),
                "created_at": created_at,
            },
        )
        success = True
    finally:
        observe_optional_adapter_operation(
            adapter=_ADAPTER,
            operation="upsert_knowledge",
            duration_seconds=time.perf_counter() - started,
            success=success,
        )


def upsert_audit_report(
    settings: Settings,
    mission_id: str,
    audit_id: str,
    status: str,
    report: dict[str, Any],
    created_at: str,
) -> None:
    set_optional_adapter_enabled(_ADAPTER, enabled=settings.neo4j_enabled)
    if not settings.neo4j_enabled:
        return
    started = time.perf_counter()
    success = False
    try:
        ensure_schema(settings)
        _execute_cypher(
            settings,
            "MERGE (m:Mission {mission_id: $mission_id}) "
            "ON CREATE SET m.created_at = $created_at "
            "SET m.updated_at = $created_at "
            "MERGE (a:AuditReport {mission_id: $mission_id, audit_id: $audit_id}) "
            "SET a.status = $status, "
            "    a.report_json = $report_json, "
            "    a.created_at = $created_at, "
            "    a.updated_at = $created_at "
            "MERGE (m)-[:HAS_AUDIT_REPORT]->(a)",
            {
                "mission_id": mission_id,
                "audit_id": audit_id,
                "status": status,
                "report_json": json.dumps(report, separators=(",", ":"), sort_keys=True),
                "created_at": created_at,
            },
        )
        success = True
    finally:
        observe_optional_adapter_operation(
            adapter=_ADAPTER,
            operation="upsert_audit_report",
            duration_seconds=time.perf_counter() - started,
            success=success,
        )


def upsert_logicnode(
    settings: Settings,
    mission_id: str,
    node_id: str,
    node: dict[str, Any],
    created_at: str,
) -> None:
    """Write a LogicNode into the graph with DEPENDS_ON edges to its dependencies.

    ``node.get("dependencies")`` should be a list of node_id strings that this
    node depends on. Edges are created in the direction dependency→this-node
    (dependency must be resolved first).
    """
    set_optional_adapter_enabled(_ADAPTER, enabled=settings.neo4j_enabled)
    if not settings.neo4j_enabled:
        return
    started = time.perf_counter()
    success = False
    try:
        ensure_schema(settings)
        dependencies: list[str] = []
        raw_deps = node.get("dependencies")
        if isinstance(raw_deps, list):
            dependencies = [str(d).strip() for d in raw_deps if d and str(d).strip()]

        # Upsert the LogicNode itself
        _execute_cypher(
            settings,
            "MERGE (m:Mission {mission_id: $mission_id}) "
            "ON CREATE SET m.created_at = $created_at "
            "SET m.updated_at = $created_at "
            "MERGE (l:LogicNode {mission_id: $mission_id, node_id: $node_id}) "
            "SET l.node_json = $node_json, "
            "    l.created_at = $created_at, "
            "    l.updated_at = $created_at "
            "MERGE (m)-[:HAS_LOGICNODE]->(l)",
            {
                "mission_id": mission_id,
                "node_id": node_id,
                "node_json": json.dumps(node, separators=(",", ":"), sort_keys=True),
                "created_at": created_at,
            },
        )

        # Prune stale DEPENDS_ON edges that are no longer declared for this node.
        _execute_cypher(
            settings,
            "MATCH (dep:LogicNode {mission_id: $mission_id})-[rel:DEPENDS_ON]->"
            "(this:LogicNode {mission_id: $mission_id, node_id: $node_id}) "
            "WHERE NOT dep.node_id IN $dependencies "
            "DELETE rel",
            {
                "mission_id": mission_id,
                "node_id": node_id,
                "dependencies": dependencies,
            },
        )

        # Upsert current DEPENDS_ON edges in one batched Cypher call:
        # dep_node -[:DEPENDS_ON]-> this_node
        if dependencies:
            _execute_cypher(
                settings,
                "UNWIND $dependencies AS dep_id "
                "MERGE (dep:LogicNode {mission_id: $mission_id, node_id: dep_id}) "
                "ON CREATE SET dep.mission_id = $mission_id, dep.node_id = dep_id "
                "MERGE (this:LogicNode {mission_id: $mission_id, node_id: $node_id}) "
                "MERGE (dep)-[:DEPENDS_ON]->(this)",
                {
                    "mission_id": mission_id,
                    "dependencies": dependencies,
                    "node_id": node_id,
                },
            )
        success = True
    finally:
        observe_optional_adapter_operation(
            adapter=_ADAPTER,
            operation="upsert_logicnode",
            duration_seconds=time.perf_counter() - started,
            success=success,
        )


def list_logicnodes_by_depth(
    settings: Settings, mission_id: str, limit: int
) -> list[dict[str, Any]]:
    """Return LogicNodes for a mission ordered by dependency depth (deepest first).

    Uses a variable-length DEPENDS_ON path to calculate depth.  Nodes with no
    outbound DEPENDS_ON edges have depth 0 (leaf nodes); those that many other
    nodes depend on have higher depth values and should be processed first
    during FUSION so downstream nodes have their inputs available.
    """
    set_optional_adapter_enabled(_ADAPTER, enabled=settings.neo4j_enabled)
    if not settings.neo4j_enabled:
        return []
    started = time.perf_counter()
    success = False
    try:
        ensure_schema(settings)
        query_limit = max(1, min(limit, 2000))
        rows = _query_rows(
            settings,
            "MATCH (m:Mission {mission_id: $mission_id})-[:HAS_LOGICNODE]->(l:LogicNode) "
            "OPTIONAL MATCH path = (l)-[:DEPENDS_ON*1..32]->(dep:LogicNode) "
            "WITH l, coalesce(max(length(path)), 0) AS depth "
            "RETURN l.node_id AS node_id, l.node_json AS node_json, depth "
            "ORDER BY depth DESC "
            "LIMIT $limit",
            {"mission_id": mission_id, "limit": query_limit},
        )
        results: list[dict[str, Any]] = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            try:
                node_data = json.loads(str(row.get("node_json") or "{}"))
            except (ValueError, TypeError):
                node_data = {}
            results.append(
                {
                    "node_id": str(row.get("node_id", "")),
                    "node": node_data,
                    "depth": int(row.get("depth") or 0),
                }
            )
        success = True
        return results
    finally:
        observe_optional_adapter_operation(
            adapter=_ADAPTER,
            operation="list_logicnodes_by_depth",
            duration_seconds=time.perf_counter() - started,
            success=success,
        )


def list_mission_graph(settings: Settings, mission_id: str, limit: int) -> list[dict[str, Any]]:
    set_optional_adapter_enabled(_ADAPTER, enabled=settings.neo4j_enabled)
    if not settings.neo4j_enabled:
        return []
    started = time.perf_counter()
    success = False
    try:
        ensure_schema(settings)
        query_limit = max(1, min(limit, 500))
        rows = _query_rows(
            settings,
            "MATCH (m:Mission {mission_id: $mission_id})-[rel]->(n) "
            "RETURN type(rel) AS relation_type, "
            "       labels(n) AS target_labels, "
            "       properties(n) AS target_properties "
            "ORDER BY coalesce(n.created_at, '') DESC "
            "LIMIT $limit",
            {
                "mission_id": mission_id,
                "limit": query_limit,
            },
        )

        results: list[dict[str, Any]] = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            labels = row.get("target_labels", [])
            props = row.get("target_properties", {})
            results.append(
                {
                    "relation_type": str(row.get("relation_type", "")),
                    "target_labels": labels if isinstance(labels, list) else [],
                    "target_properties": props if isinstance(props, dict) else {},
                }
            )
        success = True
        return results
    finally:
        observe_optional_adapter_operation(
            adapter=_ADAPTER,
            operation="list_mission_graph",
            duration_seconds=time.perf_counter() - started,
            success=success,
        )


def upsert_workspace_code_graph(
    settings: Settings,
    *,
    workspace_id: str,
    commit_sha: str,
    modules: list[dict[str, Any]],
    import_edges: list[dict[str, Any]],
    business_rules: list[dict[str, Any]],
    created_at: str,
) -> bool:
    """Project commit-pinned workspace modules, imports, and business rules into Neo4j."""
    set_optional_adapter_enabled(_ADAPTER, enabled=settings.neo4j_enabled)
    if not settings.neo4j_enabled:
        return False
    started = time.perf_counter()
    success = False
    try:
        ensure_schema(settings)
        mod_rows = [
            {
                "path": str(m.get("path") or ""),
                "language": str(m.get("language") or "text"),
                "fan_in": int(m.get("fan_in") or 0),
                "symbol_count": len(m.get("symbols") or []),
            }
            for m in modules[:400]
            if m.get("path")
        ]
        if mod_rows:
            _execute_cypher(
                settings,
                "UNWIND $mods AS mod "
                "MERGE (cm:CodeModule {workspace_id: $ws_id, commit_sha: $sha, path: mod.path}) "
                "SET cm.language = mod.language, cm.fan_in = mod.fan_in, "
                "    cm.symbol_count = mod.symbol_count, cm.updated_at = $ts",
                {"ws_id": workspace_id, "sha": commit_sha, "mods": mod_rows, "ts": created_at},
            )
        internal_edges = [
            {"source": str(e["source"]), "target": str(e["target"])}
            for e in import_edges[:800]
            if e.get("internal") and e.get("source") and e.get("target")
        ]
        if internal_edges:
            _execute_cypher(
                settings,
                "UNWIND $edges AS edge "
                "MERGE (src:CodeModule {workspace_id: $ws_id, commit_sha: $sha, path: edge.source}) "
                "MERGE (dst:CodeModule {workspace_id: $ws_id, commit_sha: $sha, path: edge.target}) "
                "MERGE (src)-[:IMPORTS]->(dst)",
                {"ws_id": workspace_id, "sha": commit_sha, "edges": internal_edges},
            )
        rule_rows = [
            {
                "rule_id": str(r.get("rule_id") or ""),
                "title": str(r.get("title") or "")[:160],
                "category": str(r.get("category") or ""),
                "source_path": str(r.get("source_path") or ""),
            }
            for r in business_rules[:200]
            if r.get("rule_id") and r.get("source_path")
        ]
        if rule_rows:
            _execute_cypher(
                settings,
                "UNWIND $rules AS rl "
                "MERGE (br:BusinessRule {workspace_id: $ws_id, commit_sha: $sha, rule_id: rl.rule_id}) "
                "SET br.title = rl.title, br.category = rl.category "
                "MERGE (cm:CodeModule {workspace_id: $ws_id, commit_sha: $sha, path: rl.source_path}) "
                "MERGE (br)-[:EXTRACTED_FROM]->(cm)",
                {"ws_id": workspace_id, "sha": commit_sha, "rules": rule_rows},
            )
        success = True
        return True
    finally:
        observe_optional_adapter_operation(
            adapter=_ADAPTER,
            operation="upsert_workspace_code_graph",
            duration_seconds=time.perf_counter() - started,
            success=success,
        )


def query_workspace_neighborhood(
    settings: Settings,
    *,
    workspace_id: str,
    commit_sha: str,
    focus_path: str = "",
    limit: int = 50,
) -> list[dict[str, Any]]:
    """Query 1-hop Neo4j module imports and business rules around *focus_path*."""
    set_optional_adapter_enabled(_ADAPTER, enabled=settings.neo4j_enabled)
    if not settings.neo4j_enabled or not focus_path:
        return []
    started = time.perf_counter()
    success = False
    try:
        ensure_schema(settings)
        rows = _query_rows(
            settings,
            "MATCH (cm:CodeModule {workspace_id: $ws_id, commit_sha: $sha, path: $path})-[rel]-(n) "
            "RETURN type(rel) AS relation_type, labels(n) AS labels, properties(n) AS props "
            "LIMIT $limit",
            {
                "ws_id": workspace_id,
                "sha": commit_sha,
                "path": focus_path,
                "limit": max(1, min(limit, 200)),
            },
        )
        success = True
        return rows
    finally:
        observe_optional_adapter_operation(
            adapter=_ADAPTER,
            operation="query_workspace_neighborhood",
            duration_seconds=time.perf_counter() - started,
            success=success,
        )

"""Interface contract synthesis, freezing, stub materialization, and disjoint ownership (Pillar 3).

Produces frozen ``epic_interface_contract.v1`` specifications via ``AGENT-44-ARCHITECT``
(OpenAPI 3.1 + JSON Schema + ordered SQL UP/DOWN migrations) so linked single-specialist
child missions build against an immutable contract while honoring Decision D1.
"""

from __future__ import annotations

import copy
import hashlib
import json
import re
from datetime import UTC, datetime
from pathlib import PurePosixPath
from typing import Any

from .expanded_roles_contracts import build_architect_blueprint

EPIC_CONTRACT_SCHEMA_VERSION = "epic_interface_contract.v1"

_FETCH_CALL_RE = re.compile(
    r"""fetch\(\s*[`'"](/[A-Za-z0-9_./:-]+)[`'"]\s*(?:,\s*\{[^}]*?\bmethod\s*:\s*[`'"]([A-Za-z]+)[`'"])?""",
    re.DOTALL,
)
_TS_TYPE_MAP: dict[str, str] = {
    "string": "string",
    "str": "string",
    "integer": "number",
    "int": "number",
    "number": "number",
    "float": "number",
    "boolean": "boolean",
    "bool": "boolean",
    "array": "unknown[]",
    "object": "Record<string, unknown>",
}
_PY_TYPE_MAP: dict[str, str] = {
    "string": "str",
    "str": "str",
    "integer": "int",
    "int": "int",
    "number": "float",
    "float": "float",
    "boolean": "bool",
    "bool": "bool",
    "array": "list[Any]",
    "object": "dict[str, Any]",
}


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def normalize_component_subpath(raw_subpath: str, fallback: str) -> str:
    """Normalize and validate a relative directory prefix for a child mission."""
    candidate = str(raw_subpath or fallback).strip().replace("\\", "/").strip("/")
    if not candidate:
        candidate = str(fallback).strip().replace("\\", "/").strip("/")
    parts = [p for p in candidate.split("/") if p and p != "."]
    if not parts or any(p == ".." for p in parts):
        raise ValueError(f"Invalid component subpath: {raw_subpath!r}")
    normalized = "/".join(parts)
    if normalized == "contracts" or normalized.startswith("contracts/"):
        raise ValueError("Component subpath cannot overlap reserved 'contracts/' directory")
    return normalized


def validate_disjoint_subpaths(component_subpaths: dict[str, str]) -> dict[str, str]:
    """Reject overlapping component directory trees across an Epic."""
    normalized: dict[str, str] = {}
    for cid, sub in component_subpaths.items():
        clean_cid = str(cid).strip()
        if not clean_cid:
            raise ValueError("Component ID must not be empty")
        normalized[clean_cid] = normalize_component_subpath(sub, clean_cid)

    items = sorted(normalized.items(), key=lambda kv: kv[1])
    for idx, (cid_a, path_a) in enumerate(items):
        for cid_b, path_b in items[idx + 1 :]:
            if path_a == path_b or path_b.startswith(path_a + "/") or path_a.startswith(path_b + "/"):
                raise ValueError(
                    f"Components {cid_a!r} ({path_a!r}) and {cid_b!r} ({path_b!r}) have overlapping subpaths"
                )
    return normalized


def compute_epic_contract_digest(contract: dict[str, Any]) -> str:
    """Compute a canonical SHA-256 digest over the immutable contract fields."""
    canonical = {
        "schema_version": EPIC_CONTRACT_SCHEMA_VERSION,
        "openapi_spec": contract.get("openapi_spec") or {},
        "json_schemas": contract.get("json_schemas") or {},
        "sql_migrations": contract.get("sql_migrations") or [],
        "api_endpoints": contract.get("api_endpoints") or [],
        "ui_consumers": contract.get("ui_consumers") or [],
        "component_subpaths": contract.get("component_subpaths") or {},
    }
    payload = json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _default_endpoints(raw_endpoints: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    if isinstance(raw_endpoints, list) and raw_endpoints:
        cleaned: list[dict[str, Any]] = []
        for ep in raw_endpoints[:30]:
            if not isinstance(ep, dict):
                continue
            method = str(ep.get("method") or "GET").strip().upper()
            path = "/" + str(ep.get("path") or "/api/items").strip().lstrip("/")
            resp_fields = dict(ep.get("response_fields") or {"id": "string"})
            req_fields = dict(ep.get("request_fields") or {})
            cleaned.append(
                {
                    "method": method,
                    "path": path,
                    "summary": str(ep.get("summary") or f"{method} {path}")[:160],
                    "request_fields": {str(k): str(v) for k, v in req_fields.items()},
                    "response_fields": {str(k): str(v) for k, v in resp_fields.items()},
                }
            )
        if cleaned:
            return cleaned
    return [
        {
            "method": "GET",
            "path": "/api/items",
            "summary": "List domain items",
            "request_fields": {},
            "response_fields": {"id": "string", "title": "string", "status": "string"},
        },
        {
            "method": "POST",
            "path": "/api/items",
            "summary": "Create domain item",
            "request_fields": {"title": "string"},
            "response_fields": {"id": "string", "title": "string", "status": "string"},
        },
    ]


def _build_openapi_31_document(
    title: str,
    endpoints: list[dict[str, Any]],
) -> tuple[dict[str, Any], dict[str, Any]]:
    paths_obj: dict[str, dict[str, Any]] = {}
    schemas_obj: dict[str, Any] = {}
    for idx, ep in enumerate(endpoints, start=1):
        method_lower = str(ep["method"]).lower()
        path = str(ep["path"])
        resp_schema_name = f"Endpoint{idx}Response"
        resp_props = {
            fname: {"type": str(ftype).lower()}
            for fname, ftype in (ep.get("response_fields") or {}).items()
        }
        schemas_obj[resp_schema_name] = {
            "type": "object",
            "required": sorted(resp_props.keys()),
            "properties": resp_props,
        }
        operation: dict[str, Any] = {
            "summary": ep.get("summary") or f"{ep['method']} {path}",
            "responses": {
                "200": {
                    "description": "Successful response",
                    "content": {
                        "application/json": {
                            "schema": {"$ref": f"#/components/schemas/{resp_schema_name}"}
                        }
                    },
                }
            },
        }
        req_fields = ep.get("request_fields") or {}
        if req_fields and method_lower in {"post", "put", "patch"}:
            req_schema_name = f"Endpoint{idx}Request"
            req_props = {fname: {"type": str(ftype).lower()} for fname, ftype in req_fields.items()}
            schemas_obj[req_schema_name] = {
                "type": "object",
                "required": sorted(req_props.keys()),
                "properties": req_props,
            }
            operation["requestBody"] = {
                "required": True,
                "content": {
                    "application/json": {
                        "schema": {"$ref": f"#/components/schemas/{req_schema_name}"}
                    }
                },
            }
        paths_obj.setdefault(path, {})[method_lower] = operation

    openapi_doc = {
        "openapi": "3.1.0",
        "info": {"title": title, "version": "1.0.0"},
        "paths": paths_obj,
        "components": {"schemas": schemas_obj},
    }
    return openapi_doc, schemas_obj


def _default_sql_migrations(raw_migrations: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    if isinstance(raw_migrations, list) and raw_migrations:
        out: list[dict[str, Any]] = []
        for idx, mig in enumerate(raw_migrations[:20], start=1):
            if not isinstance(mig, dict):
                continue
            ver = str(mig.get("version") or f"{idx:03d}_migration").strip()
            up_sql = str(mig.get("up_sql") or "").strip()
            down_sql = str(mig.get("down_sql") or "").strip()
            if up_sql:
                out.append({"version": ver, "up_sql": up_sql, "down_sql": down_sql})
        if out:
            return out
    return [
        {
            "version": "001_create_items",
            "up_sql": (
                "CREATE TABLE IF NOT EXISTS items ("
                "id TEXT PRIMARY KEY, "
                "title TEXT NOT NULL, "
                "status TEXT NOT NULL DEFAULT 'open'"
                ");"
            ),
            "down_sql": "DROP TABLE IF EXISTS items;",
        }
    ]


def draft_epic_interface_contract(
    *,
    project_id: str,
    title: str,
    prompt: str,
    components: list[dict[str, Any]],
    api_endpoints: list[dict[str, Any]] | None = None,
    ui_consumers: list[dict[str, Any]] | None = None,
    sql_migrations: list[dict[str, Any]] | None = None,
    build_tier: str = "full_v1",
) -> dict[str, Any]:
    """Generate an ``epic_interface_contract.v1`` specification via ``AGENT-44-ARCHITECT``."""
    del prompt
    raw_subpaths = {
        str(comp.get("component_id") or f"comp_{idx}"): str(
            comp.get("subpath") or comp.get("component_id") or f"comp_{idx}"
        )
        for idx, comp in enumerate(components, start=1)
        if isinstance(comp, dict)
    }
    subpaths = validate_disjoint_subpaths(raw_subpaths)
    endpoints = _default_endpoints(api_endpoints)
    openapi_doc, json_schemas = _build_openapi_31_document(title, endpoints)
    migrations = _default_sql_migrations(sql_migrations)

    ui_comp_ids = [
        str(c.get("component_id"))
        for c in components
        if isinstance(c, dict)
        and str(c.get("target_language") or "").strip().lower() in {"typescript", "javascript"}
    ]
    default_ui_cid = ui_comp_ids[0] if ui_comp_ids else "ui"
    resolved_consumers = (
        copy.deepcopy(ui_consumers)
        if isinstance(ui_consumers, list) and ui_consumers
        else [
            {
                "component_id": default_ui_cid,
                "method": ep["method"],
                "path": ep["path"],
                "expected_response_fields": dict(ep["response_fields"]),
            }
            for ep in endpoints
        ]
    )

    blueprint = build_architect_blueprint(
        reason="multi_department_contract_epic",
        target_language="polyglot_single_specialist_children",
        build_tier=build_tier,
        feature_contract={
            "title": title,
            "slices": [
                {
                    "id": str(c.get("component_id")),
                    "title": str(c.get("title") or c.get("component_id")),
                    "files": [f"{subpaths[str(c.get('component_id'))]}/"],
                    "depends_on": [
                        str(d.get("component_id") if isinstance(d, dict) else d)
                        for d in (c.get("depends_on") or [])
                    ],
                }
                for c in components
                if isinstance(c, dict) and str(c.get("component_id") or "") in subpaths
            ],
        },
    )

    contract: dict[str, Any] = {
        "schema_version": EPIC_CONTRACT_SCHEMA_VERSION,
        "project_id": str(project_id),
        "title": str(title).strip(),
        "architect_agent_id": "AGENT-44-ARCHITECT",
        "architect_blueprint": blueprint,
        "openapi_spec": openapi_doc,
        "json_schemas": json_schemas,
        "sql_migrations": migrations,
        "api_endpoints": endpoints,
        "ui_consumers": resolved_consumers,
        "component_subpaths": subpaths,
        "generated_at": _utc_now(),
    }
    contract["contract_digest"] = compute_epic_contract_digest(contract)
    return contract


def materialize_frozen_contract_files(contract: dict[str, Any]) -> dict[str, str]:
    """Render read-only frozen contract files injected into every child mission workspace."""
    digest = str(contract.get("contract_digest") or compute_epic_contract_digest(contract))
    openapi_json = json.dumps(contract.get("openapi_spec") or {}, indent=2, sort_keys=True) + "\n"
    sql_lines = [f"-- Frozen Epic Contract {digest[:16]}"]
    for mig in contract.get("sql_migrations") or []:
        if isinstance(mig, dict) and mig.get("up_sql"):
            sql_lines.append(f"-- Migration: {mig.get('version')}")
            sql_lines.append(str(mig["up_sql"]))
    sql_text = "\n".join(sql_lines) + "\n"

    ts_lines = [f"// Frozen Epic Interface Contract ({digest[:16]}) — DO NOT EDIT"]
    py_lines = [
        f'"""Frozen Epic Interface Contract ({digest[:16]}) — DO NOT EDIT."""',
        "from __future__ import annotations",
        "from typing import Any, TypedDict",
        "",
    ]
    for schema_name, schema_def in sorted((contract.get("json_schemas") or {}).items()):
        props = (schema_def.get("properties") if isinstance(schema_def, dict) else None) or {}
        ts_lines.append(f"export interface {schema_name} {{")
        py_lines.append(f"class {schema_name}(TypedDict):")
        if not props:
            py_lines.append("    pass")
        for prop_name, prop_spec in sorted(props.items()):
            raw_t = str((prop_spec or {}).get("type") or "string").lower()
            ts_lines.append(f"  {prop_name}: {_TS_TYPE_MAP.get(raw_t, 'unknown')};")
            py_lines.append(f"    {prop_name}: {_PY_TYPE_MAP.get(raw_t, 'Any')}")
        ts_lines.append("}")
        py_lines.append("")

    return {
        "contracts/openapi.json": openapi_json,
        "contracts/schema.sql": sql_text,
        "contracts/types.d.ts": "\n".join(ts_lines) + "\n",
        "contracts/schemas.py": "\n".join(py_lines) + "\n",
    }


def extract_ui_api_consumers_from_files(
    files: dict[str, str],
    *,
    component_id: str,
    fallback_consumers: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Extract ``fetch('/api/...')`` consumer calls from generated UI files for schema verification."""
    expected_by_key = {
        (str(c.get("method") or "GET").upper(), str(c.get("path") or "")): dict(
            c.get("expected_response_fields") or {}
        )
        for c in (fallback_consumers or [])
        if isinstance(c, dict)
    }
    discovered: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for rel_path, content in sorted(files.items()):
        if not rel_path.lower().endswith((".ts", ".tsx", ".js", ".jsx")):
            continue
        for match in _FETCH_CALL_RE.finditer(content or ""):
            api_path = match.group(1).strip()
            method = (match.group(2) or "GET").strip().upper()
            key = (method, api_path)
            if key in seen:
                continue
            seen.add(key)
            discovered.append(
                {
                    "component_id": component_id,
                    "method": method,
                    "path": api_path,
                    "expected_response_fields": expected_by_key.get(key, {}),
                }
            )
    return discovered if discovered else list(fallback_consumers or [])


def verify_disjoint_component_ownership(
    *,
    subpath: str,
    modified_paths: list[str],
) -> dict[str, Any]:
    """Ensure a child mission only wrote inside its assigned *subpath* and left ``contracts/`` untouched."""
    prefix = normalize_component_subpath(subpath, subpath)
    violations: list[str] = []
    for raw_path in modified_paths:
        clean = PurePosixPath(str(raw_path or "").replace("\\", "/").lstrip("/")).as_posix()
        if not clean or clean == ".":
            continue
        if clean == "contracts" or clean.startswith("contracts/"):
            violations.append(f"{clean} (mutated frozen contracts/)")
        elif not (clean == prefix or clean.startswith(prefix + "/")):
            violations.append(f"{clean} (outside assigned subpath {prefix}/)")
    return {
        "passed": len(violations) == 0,
        "subpath": prefix,
        "checked_count": len(modified_paths),
        "violations": violations,
    }


__all__ = [
    "EPIC_CONTRACT_SCHEMA_VERSION",
    "compute_epic_contract_digest",
    "draft_epic_interface_contract",
    "extract_ui_api_consumers_from_files",
    "materialize_frozen_contract_files",
    "normalize_component_subpath",
    "validate_disjoint_subpaths",
    "verify_disjoint_component_ownership",
]

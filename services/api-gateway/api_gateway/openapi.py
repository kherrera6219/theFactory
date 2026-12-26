"""OpenAPI schema metadata, tagging, and security enrichment for api-gateway."""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI

OPENAPI_TAGS = [
    {
        "name": "system",
        "description": "Liveness, readiness, and Prometheus metrics. Public, unauthenticated.",
    },
    {
        "name": "missions",
        "description": "Mission lifecycle: create, inspect, stream state, and retrieve artifacts.",
    },
    {
        "name": "mission-evidence",
        "description": "Per-mission audit reports, build artifacts, knowledge, and logic nodes.",
    },
    {
        "name": "operations",
        "description": "Operator/console aggregate views across all missions and agents.",
    },
    {
        "name": "builder",
        "description": "Builder and PM authoring endpoints (feature contracts, previews).",
    },
    {
        "name": "maintenance",
        "description": "Operator maintenance actions (diagnostics, backups).",
    },
    {
        "name": "knowledge-packs",
        "description": "Governed Knowledge Lake pack lifecycle, preview, query, and publishing.",
    },
    {
        "name": "audit",
        "description": "Tamper-evident audit chain verification endpoints.",
    },
    {
        "name": "compliance",
        "description": "DSAR export and GDPR erasure endpoints.",
    },
    {
        "name": "auth",
        "description": "Authentication and bearer token revocation endpoints.",
    },
]

# Paths that are intentionally public (no X-API-Key required). Everything else
# is gated by an api_key dependency in the route body and is documented as such.
PUBLIC_PATHS = {"/", "/health", "/readyz", "/metrics"}


def openapi_tag_for_path(path: str) -> str:
    if path in PUBLIC_PATHS:
        return "system"
    if path.startswith("/v1/operations"):
        return "operations"
    if path.startswith("/v1/maintenance"):
        return "maintenance"
    if path.startswith("/v1/knowledge-packs"):
        return "knowledge-packs"
    if path.startswith("/v1/audit"):
        return "audit"
    if path.startswith("/v1/compliance"):
        return "compliance"
    if path.startswith("/v1/auth"):
        return "auth"
    if path.startswith("/v1/builder") or path.startswith("/v1/pm"):
        return "builder"
    if path.startswith("/v1/missions") and any(
        path.endswith(suffix) or f"/{suffix}" in path
        for suffix in (
            "audit-reports",
            "audit-artifacts",
            "audit-events",
            "build-artifacts",
            "knowledge",
            "knowledge-graph",
            "logicnodes",
            "token-usage",
            "chain-trace",
            "pod-assignment",
        )
    ):
        return "mission-evidence"
    return "missions"


def build_custom_openapi(app: FastAPI) -> dict[str, Any]:
    """Enrich the generated schema with security, tags, and auth error responses.

    Authentication is enforced inside route bodies via the ``X-API-Key`` header
    dependency rather than FastAPI ``Security`` objects, so the generated schema
    would otherwise show no security requirement and omit 401/403. This hook
    declares the ``api_key`` scheme, applies it to every non-public operation,
    groups operations by tag, and documents the auth failure responses.
    """
    if app.openapi_schema:
        return app.openapi_schema
    from fastapi.openapi.utils import get_openapi

    schema = get_openapi(
        title=app.title,
        version=app.version,
        description=app.description,
        routes=app.routes,
        tags=OPENAPI_TAGS,
    )
    schema.setdefault("components", {}).setdefault("securitySchemes", {})["api_key"] = {
        "type": "apiKey",
        "in": "header",
        "name": "X-API-Key",
        "description": "Gateway API key. Role (read/mutate/admin) is derived from the key.",
    }
    auth_responses = {
        "401": {"description": "Missing or invalid X-API-Key header."},
        "403": {"description": "API key lacks the required role for this operation."},
    }
    for path, operations in schema.get("paths", {}).items():
        tag = openapi_tag_for_path(path)
        is_public = path in PUBLIC_PATHS
        for method, operation in operations.items():
            if method not in {"get", "post", "put", "delete", "patch"}:
                continue
            operation["tags"] = [tag]
            if not is_public:
                operation["security"] = [{"api_key": []}]
                operation.setdefault("responses", {})
                for code, body in auth_responses.items():
                    operation["responses"].setdefault(code, body)
    app.openapi_schema = schema
    return schema

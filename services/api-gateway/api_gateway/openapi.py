"""OpenAPI schema metadata, tagging, and security enrichment for api-gateway."""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI

from shared_runtime.http_errors import PROBLEM_JSON_MEDIA_TYPE

_PROBLEM_DETAILS_REF = "#/components/schemas/ProblemDetails"
_PROBLEM_STATUS_CODES = ("400", "401", "403", "404", "409", "413", "422", "429", "500", "502", "503")
_HTTP_METHODS = frozenset({"get", "post", "put", "delete", "patch"})
_DEFAULT_ERROR_RESPONSES: dict[str, str] = {
    "400": "Malformed request parameters or headers.",
    "404": "Requested resource was not found.",
    "409": "Resource state or idempotency conflict.",
    "429": "Rate limit exceeded.",
    "500": "Unexpected internal gateway error.",
    "502": "Upstream orchestrator returned an error.",
    "503": "Required gateway dependency is unavailable.",
}

PROBLEM_DETAILS_SCHEMA: dict[str, Any] = {
    "type": "object",
    "title": "ProblemDetails",
    "description": (
        "RFC 9457 Problem Details payload returned when Accept includes "
        "application/problem+json or API_PROBLEM_JSON_DEFAULT is enabled."
    ),
    "required": [
        "type",
        "title",
        "status",
        "detail",
        "instance",
        "error_code",
        "correlation_id",
    ],
    "properties": {
        "type": {
            "type": "string",
            "format": "uri",
            "description": "URI reference identifying the problem type.",
        },
        "title": {
            "type": "string",
            "description": "Short human-readable summary of the problem type.",
        },
        "status": {
            "type": "integer",
            "description": "HTTP status code generated for this error occurrence.",
        },
        "detail": {
            "description": "Human-readable or structured error detail (redacted).",
        },
        "instance": {
            "type": "string",
            "description": "Request path identifying this specific error occurrence.",
        },
        "error_code": {
            "type": "string",
            "description": "Stable machine-readable Factory error code.",
        },
        "correlation_id": {
            "type": "string",
            "description": "Correlation identifier echoed in the X-Correlation-Id header.",
        },
    },
}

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
PUBLIC_PATHS = {"/", "/livez", "/health", "/readyz", "/metrics"}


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


def _attach_problem_details_content(responses: dict[str, Any]) -> None:
    for code in _PROBLEM_STATUS_CODES:
        response_spec = responses.get(code)
        if isinstance(response_spec, dict):
            content = response_spec.setdefault("content", {})
            content.setdefault(
                PROBLEM_JSON_MEDIA_TYPE,
                {"schema": {"$ref": _PROBLEM_DETAILS_REF}},
            )


def _enrich_operation(
    operation: dict[str, Any],
    *,
    tag: str,
    is_public: bool,
    auth_responses: dict[str, dict[str, str]],
) -> None:
    operation["tags"] = [tag]
    responses = operation.setdefault("responses", {})
    if not is_public:
        operation["security"] = [{"api_key": []}, {"bearerAuth": []}]
        for code, body in auth_responses.items():
            responses.setdefault(code, dict(body))
        for code, desc in _DEFAULT_ERROR_RESPONSES.items():
            responses.setdefault(code, {"description": desc})
    else:
        for code in ("500", "503"):
            responses.setdefault(code, {"description": _DEFAULT_ERROR_RESPONSES[code]})
    _attach_problem_details_content(responses)


def build_custom_openapi(app: FastAPI) -> dict[str, Any]:
    """Enrich the generated schema with security, ProblemDetails, tags, and auth errors.

    Authentication is enforced inside route bodies via ``X-API-Key`` or OIDC
    bearer JWT dependencies rather than FastAPI ``Security`` objects, so the
    generated schema would otherwise show no security requirement and omit
    401/403. This hook declares ``api_key`` and ``bearerAuth``, registers the
    RFC 9457 ``ProblemDetails`` schema, applies security to non-public
    operations, groups operations by tag, and attaches problem+json references.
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
    components = schema.setdefault("components", {})
    security_schemes = components.setdefault("securitySchemes", {})
    security_schemes["api_key"] = {
        "type": "apiKey",
        "in": "header",
        "name": "X-API-Key",
        "description": "Gateway API key. Role (read/mutate/admin) is derived from the key.",
    }
    security_schemes["bearerAuth"] = {
        "type": "http",
        "scheme": "bearer",
        "bearerFormat": "JWT",
        "description": "OIDC JWT bearer token (hybrid or oidc AUTH_MODE).",
    }
    components.setdefault("schemas", {})["ProblemDetails"] = PROBLEM_DETAILS_SCHEMA
    auth_responses = {
        "401": {"description": "Missing or invalid X-API-Key header."},
        "403": {"description": "API key lacks the required role for this operation."},
    }
    for path, operations in schema.get("paths", {}).items():
        tag = openapi_tag_for_path(path)
        is_public = path in PUBLIC_PATHS
        for method, operation in operations.items():
            if method in _HTTP_METHODS:
                _enrich_operation(
                    operation,
                    tag=tag,
                    is_public=is_public,
                    auth_responses=auth_responses,
                )
    app.openapi_schema = schema
    return schema

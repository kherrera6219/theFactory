"""API versioning and RFC 8594/9745 deprecation header helpers for api-gateway."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from fastapi.responses import Response

API_SCHEMA_VERSION = "2.8.0"
API_MAJOR_VERSION = "v1"


@dataclass(frozen=True)
class DeprecatedRoutePolicy:
    """Deprecation, sunset, and successor policy for a retiring API route."""

    sunset_http_date: str
    successor_path: str
    notice: str = ""


DEPRECATED_ROUTES: dict[str, DeprecatedRoutePolicy] = {}


def _is_versioned_api_path(path: str) -> bool:
    prefix = f"/{API_MAJOR_VERSION}"
    return path == prefix or path.startswith(f"{prefix}/")


def apply_api_version_headers(
    path: str,
    response: Response,
    *,
    deprecated_routes: Mapping[str, DeprecatedRoutePolicy] | None = None,
) -> None:
    """Attach API version headers on ``/v1/*`` paths and deprecation headers when retiring."""
    if _is_versioned_api_path(path):
        response.headers["API-Version"] = API_SCHEMA_VERSION
        response.headers["X-API-Major-Version"] = API_MAJOR_VERSION

    policies = DEPRECATED_ROUTES if deprecated_routes is None else deprecated_routes
    policy = policies.get(path)
    if policy is not None:
        response.headers["Deprecation"] = "true"
        response.headers["Sunset"] = policy.sunset_http_date
        response.headers["Link"] = f'<{policy.successor_path}>; rel="successor-version"'

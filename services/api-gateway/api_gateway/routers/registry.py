"""Central sub-router registration spine for HolyGrail API Gateway."""

from __future__ import annotations

import sys
from collections.abc import Callable, Coroutine
from typing import Any, cast

from fastapi import FastAPI

from .admin import build_admin_router
from .builder import build_builder_router
from .deepwiki import build_deepwiki_router
from .epics import build_epics_router
from .knowledge_postmortem import build_knowledge_postmortem_router
from .mission_mutations import build_mission_mutations_router
from .missions import build_missions_router
from .nightshift import build_nightshift_router
from .operations import build_operations_router
from .sprints import build_sprints_router
from .system import build_system_router
from .workflows import build_workflows_router


def _gw() -> Any:
    mod = sys.modules.get("api_gateway.main")
    if mod is None:
        import api_gateway.main as mod
    return mod


async def _default_dependency_status() -> dict[str, bool]:
    return cast(dict[str, bool], await _gw()._dependency_status())


def _default_health_payload(dependency_status: dict[str, bool]) -> dict[str, Any]:
    return cast(dict[str, Any], _gw()._health_payload(dependency_status))


def register_gateway_routers(
    app: FastAPI,
    *,
    dependency_status_fn: Callable[[], Coroutine[Any, Any, dict[str, bool]]] | None = None,
    health_payload_fn: Callable[[dict[str, bool]], dict[str, Any]] | None = None,
) -> None:
    """Mount all canonical API Gateway sub-routers onto ``app``."""
    app.include_router(
        build_system_router(
            dependency_status_fn=dependency_status_fn or _default_dependency_status,
            health_payload_fn=health_payload_fn or _default_health_payload,
        )
    )
    app.include_router(build_mission_mutations_router())
    app.include_router(build_missions_router())
    app.include_router(build_operations_router())
    app.include_router(build_builder_router())
    app.include_router(build_admin_router())
    app.include_router(build_deepwiki_router())
    app.include_router(build_knowledge_postmortem_router())
    app.include_router(build_sprints_router())
    app.include_router(build_epics_router())
    app.include_router(build_workflows_router())
    app.include_router(build_nightshift_router())

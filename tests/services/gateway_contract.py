"""Check that what the gateway forwards is something the orchestrator accepts."""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from typing import Any

import jsonschema
from fastapi import FastAPI


def _check_body(app: FastAPI, path: str, body: Any) -> None:
    spec = app.openapi()
    for template, operations in spec["paths"].items():
        pattern = re.sub(r"\{[^}]+\}", "[^/]+", template)
        if "post" not in operations or not re.fullmatch(pattern, path):
            continue
        request_body = operations["post"].get("requestBody")
        if request_body is None or (body is None and not request_body.get("required")):
            return
        schema = request_body["content"]["application/json"]["schema"]
        jsonschema.validate(body, {**schema, "components": spec["components"]})
        return
    raise AssertionError(f"the orchestrator has no POST route for {path}")


def forwarding_to(app: FastAPI, reply: Any) -> Callable[..., Awaitable[Any]]:
    """Stand in for ``call_proxy_post_with_identity``, checking each body against *app*."""

    async def post(
        _gw: Any, path: str, *, json_body: Any = None, params: Any = None,
        timeout: float | None = None, extra_headers: Any = None,
    ) -> Any:
        _check_body(app, path, json_body)
        return reply

    return post

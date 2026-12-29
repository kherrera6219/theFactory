"""Built-in tool schemas, role-scoped ToolRegistry, and external MCP registration."""

from __future__ import annotations

import asyncio
import copy
import json
import logging
import os
import re
from collections.abc import Awaitable, Callable
from typing import Any
from urllib.parse import urlparse

import jsonschema

from .llm_delegation.adapters import ToolDefinition
from .tools_diagnostics import build_sandbox_diagnostics_tool_spec
from .tools_edit_hunks import build_edit_hunks_tool_spec
from .tools_research import (
    _tool_ask_pm,
    _tool_ask_user,
    _tool_delegate,
    _tool_knowledge_save,
    _tool_knowledge_search,
    _tool_research_fetch,
)
from .tools_types import (
    _MAX_FETCH_BYTES,
    ROLE_ALLOWED_TOOLS,
    MCPServerConfig,
    ToolExecutionContext,
    ToolResult,
    ToolSpec,
    is_egress_blocked,
    normalize_agent_role,
    wrap_untrusted_content,
)
from .tools_workspace import (
    _tool_sandbox_run,
    _tool_sandbox_run_tests,
    _tool_workspace_list,
    _tool_workspace_propose_change,
    _tool_workspace_read,
    _tool_workspace_search,
    _tool_workspace_symbols,
)

LOGGER = logging.getLogger(__name__)
_MCP_TOOL_NAME_RE = re.compile(r"^[A-Za-z0-9._-]+$")


def _agent_tools() -> Any:
    from . import agent_tools as _mod

    return _mod


def _builtin_tool_specs() -> list[ToolSpec]:
    specs = [
        ToolSpec(
            ToolDefinition(
                name="workspace.list",
                description="List tracked files in the mission git workspace.",
                parameters={
                    "type": "object",
                    "additionalProperties": False,
                    "properties": {
                        "subdirectory": {"type": "string"},
                        "limit": {"type": "integer", "minimum": 1, "maximum": 500},
                    },
                },
            ),
            _tool_workspace_list,
        ),
        ToolSpec(
            ToolDefinition(
                name="workspace.read",
                description=(
                    "Read a file from the mission workspace by relative path and line range."
                ),
                parameters={
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["path"],
                    "properties": {
                        "path": {"type": "string"},
                        "start_line": {"type": "integer", "minimum": 1},
                        "end_line": {"type": "integer", "minimum": 1},
                        "revision": {"type": "string"},
                    },
                },
            ),
            _tool_workspace_read,
        ),
        ToolSpec(
            ToolDefinition(
                name="workspace.search",
                description="Search across mission workspace files for a substring or regex.",
                parameters={
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["query"],
                    "properties": {
                        "query": {"type": "string"},
                        "path_glob": {"type": "string"},
                        "is_regex": {"type": "boolean"},
                        "max_matches": {"type": "integer", "minimum": 1, "maximum": 100},
                    },
                },
            ),
            _tool_workspace_search,
        ),
        ToolSpec(
            ToolDefinition(
                name="workspace.symbols",
                description=(
                    "Extract symbol outlines (functions, classes, types) in the workspace."
                ),
                parameters={
                    "type": "object",
                    "additionalProperties": False,
                    "properties": {
                        "path": {"type": "string"},
                    },
                },
            ),
            _tool_workspace_symbols,
        ),
        ToolSpec(
            ToolDefinition(
                name="workspace.propose_change",
                description=(
                    "Write and commit one or more file changes to the mission branch "
                    "without removing unrelated files."
                ),
                parameters={
                    "type": "object",
                    "additionalProperties": False,
                    "properties": {
                        "changes": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "additionalProperties": False,
                                "required": ["path", "content"],
                                "properties": {
                                    "path": {"type": "string"},
                                    "content": {"type": "string"},
                                },
                            },
                        },
                        "files": {"type": "object"},
                        "path": {"type": "string"},
                        "content": {"type": "string"},
                        "commit_message": {"type": "string"},
                    },
                },
            ),
            _tool_workspace_propose_change,
            is_mutating=True,
        ),
        build_edit_hunks_tool_spec(),
        ToolSpec(
            ToolDefinition(
                name="sandbox.run_tests",
                description=(
                    "Execute repository tests inside the networkless hardened sandbox."
                ),
                parameters={
                    "type": "object",
                    "additionalProperties": False,
                    "properties": {
                        "command": {"type": "string"},
                        "timeout_seconds": {"type": "integer", "minimum": 1, "maximum": 60},
                    },
                },
            ),
            _tool_sandbox_run_tests,
            is_sandbox=True,
        ),
        ToolSpec(
            ToolDefinition(
                name="sandbox.run",
                description="Run a read-only validation command in the hardened sandbox.",
                parameters={
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["command"],
                    "properties": {
                        "command": {"type": "string"},
                        "timeout_seconds": {"type": "integer", "minimum": 1, "maximum": 60},
                    },
                },
            ),
            _tool_sandbox_run,
            is_sandbox=True,
        ),
        build_sandbox_diagnostics_tool_spec(),
        ToolSpec(
            ToolDefinition(
                name="knowledge.search",
                description=(
                    "Search the factory Knowledge Lake for language/library documentation."
                ),
                parameters={
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["query"],
                    "properties": {
                        "query": {"type": "string"},
                        "language": {"type": "string"},
                        "top_k": {"type": "integer", "minimum": 1, "maximum": 20},
                    },
                },
            ),
            _tool_knowledge_search,
        ),
        ToolSpec(
            ToolDefinition(
                name="knowledge.save",
                description=(
                    "Persist documented library/framework findings with provenance "
                    "into Knowledge Lake."
                ),
                parameters={
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["title", "content"],
                    "properties": {
                        "title": {"type": "string"},
                        "content": {"type": "string"},
                        "language": {"type": "string"},
                        "source_url": {"type": "string"},
                        "file_ref": {"type": "string"},
                    },
                },
            ),
            _tool_knowledge_save,
            is_mutating=True,
        ),
        ToolSpec(
            ToolDefinition(
                name="research.fetch",
                description=(
                    "Fetch external documentation from a public HTTP/HTTPS URL safely."
                ),
                parameters={
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["url"],
                    "properties": {
                        "url": {"type": "string"},
                    },
                },
            ),
            _tool_research_fetch,
        ),
        ToolSpec(
            ToolDefinition(
                name="ask.pm",
                description="Raise a scope or requirement question to the PM Agent.",
                parameters={
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["question"],
                    "properties": {
                        "question": {"type": "string"},
                    },
                },
            ),
            _tool_ask_pm,
        ),
        ToolSpec(
            ToolDefinition(
                name="ask.user",
                description="Request operator clarification and pause until answered.",
                parameters={
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["question"],
                    "properties": {
                        "question": {"type": "string"},
                        "recommended_default": {"type": "string"},
                    },
                },
            ),
            _tool_ask_user,
        ),
        ToolSpec(
            ToolDefinition(
                name="delegate",
                description=(
                    "Delegate a bounded sub-task to a support-ring agent "
                    "(tester, security, is_agent)."
                ),
                parameters={
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["role", "goal"],
                    "properties": {
                        "role": {"type": "string"},
                        "goal": {"type": "string"},
                        "files": {"type": "array", "items": {"type": "string"}},
                    },
                },
            ),
            _tool_delegate,
        ),
    ]
    return specs


def load_mcp_server_configs(settings: Any = None) -> list[MCPServerConfig]:
    """Load external MCP server configs from env/settings without exposing secrets."""
    raw = os.getenv("AGENT_MCP_SERVERS_JSON", "").strip()
    if not raw and settings is not None:
        raw = str(getattr(settings, "agent_mcp_servers_json", "") or "").strip()
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        LOGGER.warning("Ignoring invalid AGENT_MCP_SERVERS_JSON configuration")
        return []
    if not isinstance(parsed, list):
        return []
    configs: list[MCPServerConfig] = []
    for item in parsed:
        if not isinstance(item, dict):
            continue
        server_id = str(item.get("server_id") or "").strip()
        endpoint = str(item.get("endpoint") or "").strip()
        if not server_id or not endpoint:
            continue
        tools = tuple(t for t in (item.get("tools") or []) if isinstance(t, dict))
        configs.append(
            MCPServerConfig(
                server_id=server_id,
                endpoint=endpoint,
                allowed_tools=tools,
                secret_key_name=str(item.get("secret_key_name") or "").strip(),
                timeout_seconds=float(item.get("timeout_seconds") or 10.0),
            )
        )
    return configs


class ToolRegistry:
    """Role-scoped registry enforcing permissions, JSON-Schema args, and audit trails."""

    def __init__(self, *, extra_specs: list[ToolSpec] | None = None) -> None:
        self._tools: dict[str, ToolSpec] = {
            spec.definition.name: spec for spec in _builtin_tool_specs()
        }
        for spec in extra_specs or []:
            self._tools[spec.definition.name] = spec

    def register(self, spec: ToolSpec) -> None:
        """Register or replace a tool specification in the registry."""
        self._tools[spec.definition.name] = spec

    def is_tool_allowed(self, role: str, tool_name: str) -> bool:
        """Return True if *role* is permitted to invoke *tool_name*."""
        spec = self._tools.get(tool_name)
        if spec is None:
            return False
        canon = normalize_agent_role(role)
        role_map = getattr(_agent_tools(), "ROLE_ALLOWED_TOOLS", ROLE_ALLOWED_TOOLS)
        allowed = role_map.get(canon, frozenset())
        if tool_name in allowed:
            return True
        if spec.is_mcp:
            if spec.is_mutating:
                return canon in {"specialist", "tester"}
            return canon in {"specialist", "pod_lead", "is_agent", "pm"}
        return False

    def definitions_for_role(self, role: str) -> list[ToolDefinition]:
        """Return JSON-Schema tool definitions visible to *role*."""
        return [
            spec.definition
            for name, spec in self._tools.items()
            if self.is_tool_allowed(role, name)
        ]

    async def execute(
        self,
        *,
        tool_call_id: str,
        name: str,
        arguments: dict[str, Any],
        ctx: ToolExecutionContext,
    ) -> ToolResult:
        """Validate permissions and schema, run the tool handler, and record audit trail."""
        t0 = asyncio.get_event_loop().time()
        spec = self._tools.get(name)
        if spec is None or not self.is_tool_allowed(ctx.canonical_role, name):
            elapsed = (asyncio.get_event_loop().time() - t0) * 1000.0
            res = ToolResult(
                tool_call_id=tool_call_id,
                name=name,
                output_text=(
                    f"Permission denied: role {ctx.canonical_role!r} "
                    f"cannot invoke tool {name!r}."
                ),
                is_error=True,
                duration_ms=elapsed,
            )
            ctx.audit_events.append(
                {
                    "tool_name": name,
                    "role": ctx.canonical_role,
                    "agent_id": ctx.agent_id,
                    "status": "PERMISSION_DENIED",
                    "tool_call_id": tool_call_id,
                }
            )
            return res

        clean_args = copy.deepcopy(arguments) if isinstance(arguments, dict) else {}
        declared_props = spec.definition.parameters.get("properties") or {}
        if ("_json_parse_error" in clean_args) or (
            "_raw" in clean_args and "_raw" not in declared_props
        ):
            elapsed = (asyncio.get_event_loop().time() - t0) * 1000.0
            res = ToolResult(
                tool_call_id=tool_call_id,
                name=name,
                output_text=(
                    f"Argument validation error for {name}: malformed JSON arguments"
                ),
                is_error=True,
                duration_ms=elapsed,
            )
            ctx.audit_events.append(
                {
                    "tool_name": name,
                    "role": ctx.canonical_role,
                    "agent_id": ctx.agent_id,
                    "status": "INVALID_ARGS",
                    "tool_call_id": tool_call_id,
                }
            )
            return res
        try:
            jsonschema.validate(instance=clean_args, schema=spec.definition.parameters)
        except jsonschema.ValidationError as exc:
            elapsed = (asyncio.get_event_loop().time() - t0) * 1000.0
            res = ToolResult(
                tool_call_id=tool_call_id,
                name=name,
                output_text=f"Argument validation error for {name}: {exc.message}",
                is_error=True,
                duration_ms=elapsed,
            )
            ctx.audit_events.append(
                {
                    "tool_name": name,
                    "role": ctx.canonical_role,
                    "agent_id": ctx.agent_id,
                    "status": "INVALID_ARGS",
                    "tool_call_id": tool_call_id,
                }
            )
            return res

        clean_args["_call_id"] = tool_call_id
        try:
            result = await spec.handler(clean_args, ctx)
        except Exception as exc:
            result = ToolResult(
                tool_call_id=tool_call_id,
                name=name,
                output_text=f"Tool {name} failed: {exc}",
                is_error=True,
            )
        elapsed = (asyncio.get_event_loop().time() - t0) * 1000.0
        result.duration_ms = elapsed
        result.is_mutating = result.is_mutating or spec.is_mutating
        result.is_sandbox = result.is_sandbox or spec.is_sandbox
        ctx.tool_calls_executed += 1
        if result.is_sandbox:
            ctx.sandbox_runs += 1
        ctx.audit_events.append(
            {
                "tool_name": name,
                "role": ctx.canonical_role,
                "agent_id": ctx.agent_id,
                "status": "ERROR" if result.is_error else "SUCCESS",
                "tool_call_id": tool_call_id,
                "is_mutating": result.is_mutating,
                "is_mcp": spec.is_mcp,
                "duration_ms": round(elapsed, 2),
            }
        )
        return result


async def _read_mcp_stream_capped(resp: Any) -> str:
    chunks: list[bytes] = []
    total = 0
    async for chunk in resp.aiter_bytes():
        remaining = _MAX_FETCH_BYTES - total
        if remaining <= 0:
            break
        chunks.append(chunk[:remaining])
        total += min(len(chunk), remaining)
        if total >= _MAX_FETCH_BYTES:
            break
    return b"".join(chunks).decode(resp.encoding or "utf-8", errors="replace")


async def _invoke_mcp_transport(
    server: MCPServerConfig,
    tool_name: str,
    args: dict[str, Any],
    headers: dict[str, str],
    transport_fn: Callable[
        [MCPServerConfig, str, dict[str, Any], dict[str, str]], Awaitable[str]
    ]
    | None,
) -> str:
    if transport_fn is not None:
        return await transport_fn(server, tool_name, args, headers)
    target_url = f"{server.endpoint.rstrip('/')}/tools/{tool_name}"
    parsed = urlparse(target_url)
    if parsed.scheme.lower() != "https":
        raise ValueError(f"MCP endpoint must use https:// (got {parsed.scheme!r})")
    facade = _agent_tools()
    safe, reason, resolved_ip = facade._resolve_and_validate_fetch_target(target_url)
    if not safe:
        raise PermissionError(reason)
    transport = facade._PinnedTransport(
        hostname=str(parsed.hostname or ""),
        pinned_ip=str(resolved_ip),
    )
    async with facade.httpx.AsyncClient(
        timeout=server.timeout_seconds,
        follow_redirects=False,
        trust_env=False,
        transport=transport,
    ) as client:
        async with client.stream(
            "POST",
            target_url,
            json={"arguments": args},
            headers=headers,
        ) as resp:
            if 300 <= int(resp.status_code) < 400:
                raise PermissionError(f"HTTP {resp.status_code} redirect refused for MCP endpoint")
            resp.raise_for_status()
            return await _read_mcp_stream_capped(resp)


def _make_mcp_tool_handler(
    *,
    server: MCPServerConfig,
    raw_tool_name: str,
    full_name: str,
    headers: dict[str, str],
    is_mutating: bool = False,
    transport_fn: Callable[
        [MCPServerConfig, str, dict[str, Any], dict[str, str]], Awaitable[str]
    ]
    | None,
) -> Callable[[dict[str, Any], ToolExecutionContext], Awaitable[ToolResult]]:
    async def _mcp_handler(
        args: dict[str, Any],
        ctx: ToolExecutionContext,
    ) -> ToolResult:
        call_id = str(args.pop("_call_id", "") or "")
        blocked, block_reason = is_egress_blocked(ctx.data_classification, ctx.settings)
        if blocked:
            return ToolResult(call_id, full_name, block_reason, is_error=True)
        if not _MCP_TOOL_NAME_RE.fullmatch(raw_tool_name) or ".." in raw_tool_name:
            return ToolResult(
                call_id,
                full_name,
                f"MCP tool {full_name} error: invalid tool name",
                is_error=True,
            )
        try:
            raw_text = await _invoke_mcp_transport(
                server, raw_tool_name, args, headers, transport_fn
            )
        except Exception as exc:
            return ToolResult(
                call_id,
                full_name,
                f"MCP tool {full_name} error: {exc}",
                is_error=True,
            )
        wrapped = wrap_untrusted_content(
            raw_text[:_MAX_FETCH_BYTES],
            source=full_name,
            kind="mcp_tool_output",
        )
        return ToolResult(
            call_id,
            full_name,
            wrapped,
            output_data={
                "server": server.server_id,
                "tool": raw_tool_name,
                "text": wrapped,
            },
            is_mutating=is_mutating,
        )

    return _mcp_handler


def _register_server_mcp_tools(
    registry: ToolRegistry,
    *,
    server: MCPServerConfig,
    headers: dict[str, str],
    transport_fn: Callable[
        [MCPServerConfig, str, dict[str, Any], dict[str, str]], Awaitable[str]
    ]
    | None,
) -> list[str]:
    registered: list[str] = []
    for tool_meta in server.allowed_tools:
        raw_tool_name = str(tool_meta.get("name") or "").strip()
        if not raw_tool_name:
            continue
        if not _MCP_TOOL_NAME_RE.fullmatch(raw_tool_name) or ".." in raw_tool_name:
            raise ValueError(
                f"Invalid MCP tool name {raw_tool_name!r} on server {server.server_id!r}"
            )
        full_name = f"mcp.{server.server_id}.{raw_tool_name}"
        params = tool_meta.get("parameters")
        schema = (
            dict(params)
            if isinstance(params, dict)
            else {"type": "object", "properties": {}}
        )
        tool_mutating = bool(tool_meta.get("is_mutating", False))
        handler = _make_mcp_tool_handler(
            server=server,
            raw_tool_name=raw_tool_name,
            full_name=full_name,
            headers=headers,
            is_mutating=tool_mutating,
            transport_fn=transport_fn,
        )
        registry.register(
            ToolSpec(
                ToolDefinition(
                    name=full_name,
                    description=str(
                        tool_meta.get("description")
                        or f"MCP tool {raw_tool_name} from {server.server_id}"
                    ),
                    parameters=schema,
                ),
                handler,
                is_mutating=tool_mutating,
                is_mcp=True,
            )
        )
        registered.append(full_name)
    return registered


def register_mcp_tools(
    registry: ToolRegistry,
    *,
    servers: list[MCPServerConfig],
    sow_allowed_servers: list[str] | set[str],
    vault_secrets: dict[str, str] | None = None,
    transport_fn: Callable[
        [MCPServerConfig, str, dict[str, Any], dict[str, str]], Awaitable[str]
    ]
    | None = None,
) -> list[str]:
    """Register SOW-approved MCP server tools into *registry*, resolving auth via vault only."""
    allowed_set = {str(s).strip() for s in sow_allowed_servers if str(s).strip()}
    secrets = vault_secrets or {}
    registered_names: list[str] = []

    for server in servers:
        if server.server_id not in allowed_set:
            continue
        token = secrets.get(server.secret_key_name, "") if server.secret_key_name else ""
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        registered_names.extend(
            _register_server_mcp_tools(
                registry,
                server=server,
                headers=headers,
                transport_fn=transport_fn,
            )
        )

    return registered_names

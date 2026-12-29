"""Factory ToolRegistry, role permissions, data-classification gate, and MCP tools.

All client tool executions requested by an AgentHarness turn go through this
façade and its cohesive submodules so that:
- Role-based allow-lists strictly separate read/audit roles from mutating roles.
- Workspace mutations commit through :class:`MissionWorkspace.write_files`.
- Sandbox execution goes strictly through :func:`orchestrator.sandbox_exec.run_in_sandbox`.
- Provider-hosted tools are gated by ``data_classification``.
- External web/MCP/documentation outputs are wrapped as untrusted data.

Submodules:
- ``tools_types``     : shared dataclasses, role permissions, untrusted content wrapper
- ``tools_workspace`` : workspace inspection/mutation & sandbox execution handlers
- ``tools_research``  : DNS-pinned SSRF-guarded fetch, Knowledge Lake & escalation handlers
- ``tools_registry``  : built-in tool schemas, ``ToolRegistry``, and MCP registration
"""

from __future__ import annotations

import logging
import socket as socket

import httpx as httpx

from . import knowledge_lake as knowledge_lake
from . import storage as storage
from .llm_delegation.adapters import ToolDefinition as ToolDefinition
from .llm_delegation.capabilities import ModelCapabilities as ModelCapabilities
from .sandbox_exec import run_in_sandbox as run_in_sandbox
from .tools_diagnostics import (
    _tool_sandbox_diagnostics as _tool_sandbox_diagnostics,
)
from .tools_diagnostics import (
    build_sandbox_diagnostics_tool_spec as build_sandbox_diagnostics_tool_spec,
)
from .tools_edit_hunks import (
    _tool_workspace_edit_hunks as _tool_workspace_edit_hunks,
)
from .tools_edit_hunks import (
    build_edit_hunks_tool_spec as build_edit_hunks_tool_spec,
)
from .tools_registry import (
    ToolRegistry,
    load_mcp_server_configs,
    register_mcp_tools,
)
from .tools_registry import (
    _builtin_tool_specs as _builtin_tool_specs,
)
from .tools_research import (
    _is_non_public_ip as _is_non_public_ip,
)
from .tools_research import (
    _is_safe_fetch_url as _is_safe_fetch_url,
)
from .tools_research import (
    _PinnedNetworkBackend as _PinnedNetworkBackend,
)
from .tools_research import (
    _PinnedTransport as _PinnedTransport,
)
from .tools_research import (
    _resolve_and_validate_fetch_target as _resolve_and_validate_fetch_target,
)
from .tools_research import (
    _tool_ask_pm as _tool_ask_pm,
)
from .tools_research import (
    _tool_ask_user as _tool_ask_user,
)
from .tools_research import (
    _tool_delegate as _tool_delegate,
)
from .tools_research import (
    _tool_knowledge_save as _tool_knowledge_save,
)
from .tools_research import (
    _tool_knowledge_search as _tool_knowledge_search,
)
from .tools_research import (
    _tool_research_fetch as _tool_research_fetch,
)
from .tools_types import (
    _DEFAULT_WORKSPACE_IMAGE as _DEFAULT_WORKSPACE_IMAGE,
)
from .tools_types import (
    _HOSTED_CODE_TOOLS as _HOSTED_CODE_TOOLS,
)
from .tools_types import (
    _HOSTED_NETWORK_TOOLS as _HOSTED_NETWORK_TOOLS,
)
from .tools_types import (
    _LOW_RISK_CLASSIFICATIONS as _LOW_RISK_CLASSIFICATIONS,
)
from .tools_types import (
    _MAX_FETCH_BYTES as _MAX_FETCH_BYTES,
)
from .tools_types import (
    _MAX_READ_CHARS as _MAX_READ_CHARS,
)
from .tools_types import (
    _SUPPORT_DELEGATION_ROLES as _SUPPORT_DELEGATION_ROLES,
)
from .tools_types import (
    ROLE_ALLOWED_TOOLS,
    MCPServerConfig,
    ToolExecutionContext,
    ToolResult,
    ToolSpec,
    normalize_agent_role,
    resolve_allowed_native_tools,
    wrap_untrusted_content,
)
from .tools_types import (
    _is_untrusted_doc_path as _is_untrusted_doc_path,
)
from .tools_workspace import (
    _SYMBOL_RE as _SYMBOL_RE,
)
from .tools_workspace import (
    _extract_symbols_from_text as _extract_symbols_from_text,
)
from .tools_workspace import (
    _resolve_sandbox_runtime as _resolve_sandbox_runtime,
)
from .tools_workspace import (
    _tool_sandbox_run as _tool_sandbox_run,
)
from .tools_workspace import (
    _tool_sandbox_run_tests as _tool_sandbox_run_tests,
)
from .tools_workspace import (
    _tool_workspace_list as _tool_workspace_list,
)
from .tools_workspace import (
    _tool_workspace_propose_change as _tool_workspace_propose_change,
)
from .tools_workspace import (
    _tool_workspace_read as _tool_workspace_read,
)
from .tools_workspace import (
    _tool_workspace_search as _tool_workspace_search,
)
from .tools_workspace import (
    _tool_workspace_symbols as _tool_workspace_symbols,
)
from .workspace import (
    MissionWorkspace as MissionWorkspace,
)
from .workspace import (
    WorkspaceError as WorkspaceError,
)
from .workspace import (
    validate_workspace_rel_path as validate_workspace_rel_path,
)

LOGGER = logging.getLogger(__name__)

__all__ = [
    "MCPServerConfig",
    "ROLE_ALLOWED_TOOLS",
    "ToolExecutionContext",
    "ToolRegistry",
    "ToolResult",
    "ToolSpec",
    "load_mcp_server_configs",
    "normalize_agent_role",
    "register_mcp_tools",
    "resolve_allowed_native_tools",
    "wrap_untrusted_content",
]

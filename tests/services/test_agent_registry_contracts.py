"""100% line and branch coverage tests for agent_registry_helpers and RoleContracts."""

from __future__ import annotations

from orchestrator.agent_registry_helpers import (
    _READ_WORKSPACE_AND_KL_TOOLS,
    _READ_WORKSPACE_KL_AND_DIAG_TOOLS,
    _READ_WORKSPACE_TOOLS,
    ROLE_CONTRACTS_BY_AGENT_ID,
    default_execution_mode,
    normalize_language,
)
from orchestrator.expanded_roles_contracts import (
    valid_registry_tool_names,
    validate_role_contract_preconditions,
)


def test_agent_registry_helpers_full_coverage() -> None:
    assert "sandbox.diagnostics" in _READ_WORKSPACE_KL_AND_DIAG_TOOLS
    assert "workspace.symbols" in _READ_WORKSPACE_KL_AND_DIAG_TOOLS
    assert "sandbox.diagnostics" not in _READ_WORKSPACE_TOOLS
    assert "sandbox.diagnostics" not in _READ_WORKSPACE_AND_KL_TOOLS

    # Explicit map lookups
    assert default_execution_mode("AGENT-01-PM", "interface") == "llm_agent"
    assert default_execution_mode("AGENT-03-BROKER", "support") == "deterministic_analyzer"
    assert default_execution_mode("AGENT-09-HW", "support") == "reserved_stub"
    assert default_execution_mode("AGENT-44-ARCHITECT", "expanded") == "llm_optional_brief"

    # Category fallbacks for specialist / pod_manager / pod_audit / unknown
    assert default_execution_mode("AGENT-12-PYTHON", "specialist") == "llm_agent"
    assert default_execution_mode("AGENT-18-POD-B", "pod_manager") == "llm_agent"
    assert default_execution_mode("AGENT-19-AUDIT-B", "pod_audit") == "llm_agent"
    assert default_execution_mode("AGENT-99-CUSTOM", "unknown_cat") == "deterministic_analyzer"

    # Language normalization branches (empty, alias, passthrough)
    assert normalize_language(None) == ""
    assert normalize_language("") == ""
    assert normalize_language("  Type Script ") == "javascript"
    assert normalize_language("C++") == "cpp"
    assert normalize_language("C#") == "csharp"
    assert normalize_language("cobol") == "cobol"

    # Verify all RoleContracts reference valid registered tools
    known_tools = valid_registry_tool_names()
    assert "workspace.edit_hunks" in known_tools
    assert "sandbox.diagnostics" in known_tools
    for role_id, contract in ROLE_CONTRACTS_BY_AGENT_ID.items():
        assert set(contract.allowed_tools).issubset(known_tools), role_id
        pre = validate_role_contract_preconditions(
            role_id,
            {req: "present" for req in contract.required_inputs},
            budget_remaining_usd=5.0,
        )
        assert pre["ok"] is True
        assert pre["invalid_tools"] == []

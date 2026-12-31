"""Tests for Pillar 5: workspace.edit_hunks, universal tree-sitter, and sandbox.diagnostics."""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from orchestrator import agent_tools
from orchestrator.agent_harness import ActivationBudget, run_activation
from orchestrator.indexer_ast_extractors import chunk_workspace_file
from orchestrator.indexer_treesitter import (
    _parse_import_clause_targets,
    _try_pack_parser,
    extract_treesitter_workspace_unit,
    is_workspace_treesitter_enabled,
    set_treesitter_parser_factory,
)
from orchestrator.llm_delegation.adapters import AssistantTurn, TokenUsage, ToolCall
from orchestrator.llm_delegation.capabilities import ModelCapabilities
from orchestrator.sandbox_exec import SandboxResult
from orchestrator.tools_diagnostics import _build_diagnostic_command, _parse_line_diagnostics
from orchestrator.tools_registry import ToolRegistry
from orchestrator.tools_types import ToolExecutionContext
from orchestrator.workspace import MissionWorkspace
from orchestrator.workspace_indexer import index_workspace


def _make_workspace(tmp_path: Path, files: dict[str, str]) -> MissionWorkspace:
    ws = MissionWorkspace.create_from_files(
        files,
        workspace_id="ws-p5test01",
        root=tmp_path,
        display_name="p5-demo",
    )
    ws.branch("m-p5")
    return ws


class TestWorkspaceEditHunks:
    def test_multi_file_atomic_commit_and_three_tier_matching(self, tmp_path: Path) -> None:
        ws = _make_workspace(
            tmp_path,
            {
                "src/calc.py": (
                    "class Calculator:\n"
                    "    def compute(self, x: int) -> int:\n"
                    "        if x > 0:\n"
                    "            total = x + 1   \n"
                    "            return total\n"
                    "        return 0\n"
                ),
                "src/util.ts": "export function greet(name: string): string {\r\n  return name;   \r\n}\r\n",
            },
        )
        base_head = ws.current_head()
        reg = ToolRegistry()
        ctx = ToolExecutionContext(
            role="specialist",
            agent_id="AGENT-12-PYTHON",
            mission_id="m-p5",
            workspace=ws,
            target_language="python",
        )
        res = asyncio.run(
            reg.execute(
                tool_call_id="tc-1",
                name="workspace.edit_hunks",
                arguments={
                    "commit_message": "surgical multi-file hunk update",
                    "edits": [
                        {
                            "path": "src/calc.py",
                            "hunks": [
                                {
                                    "search": "  total = x + 1\n  return total",
                                    "replace": "  total = x * 2\n\n  if total > 10:\n      return 10\n  return total",
                                    "context_before": "if x > 0:",
                                    "context_after": "return 0",
                                }
                            ],
                        },
                        {
                            "path": "src/util.ts",
                            "hunks": [{"search": "  return name;", "replace": "  return `Hello, ${name}`;"}],
                        },
                        {
                            "path": "src/created.py",
                            "create_if_missing": True,
                            "hunks": [{"search": "", "replace": "VALUE = 42\n"}],
                        },
                    ],
                },
                ctx=ctx,
            )
        )
        assert not res.is_error, res.output_text
        assert res.is_mutating is True
        assert ws.current_head() != base_head
        updated_py = ws.read_file("src/calc.py")
        assert "            total = x * 2\n" in updated_py
        assert "                return 10\n" in updated_py
        assert b"\r\n" in (ws.workspace_dir / "src/util.ts").read_bytes()
        assert ws.read_file("src/created.py") == "VALUE = 42\n"

        res_prop = asyncio.run(
            reg.execute(
                tool_call_id="tc-2",
                name="workspace.propose_change",
                arguments={"path": "src/created.py", "content": "VALUE = 99\n"},
                ctx=ctx,
            )
        )
        assert not res_prop.is_error and ws.read_file("src/created.py") == "VALUE = 99\n"

    def test_conflict_overlap_slice_occurrence_and_error_guards(self, tmp_path: Path) -> None:
        ws = _make_workspace(
            tmp_path,
            {
                "app.py": "def a():\n    return 1\n\ndef b():\n    return 1\n",
                "other.py": "X = 1\n",
            },
        )
        (ws.workspace_dir / "bin.dat").write_bytes(b"\x00\x01\x02")
        head_before = ws.current_head()
        reg = ToolRegistry()
        ctx = ToolExecutionContext(
            role="specialist",
            agent_id="AGENT-12-PYTHON",
            mission_id="m-p5",
            workspace=ws,
            slice_files=["app.py", "bin.dat", "missing.py"],
        )

        def _exec(args: dict[str, Any], active_ctx: ToolExecutionContext = ctx) -> Any:
            return asyncio.run(reg.execute(tool_call_id="tc", name="workspace.edit_hunks", arguments=args, ctx=active_ctx))

        assert _exec({"edits": [{"path": "app.py", "hunks": [{"search": "return 1", "replace": "return 2"}]}]}).output_data["error_code"] == "AMBIGUOUS_HUNK"
        hint_ok = _exec({"dry_run": True, "edits": [{"path": "app.py", "hunks": [{"search": "return 1", "replace": "return 2", "start_line_hint": 5}]}]})
        assert not hint_ok.is_error and hint_ok.output_data["dry_run"] is True
        first_ok = _exec({"dry_run": True, "edits": [{"path": "app.py", "hunks": [{"search": "return 1", "replace": "return 2", "occurrence": "first"}]}]})
        assert not first_ok.is_error and len(first_ok.output_data["applied_hunks"]["app.py"]) == 1
        all_ok = _exec({"dry_run": True, "edits": [{"path": "app.py", "hunks": [{"search": "return 1", "replace": "return 2", "occurrence": "all"}]}]})
        assert not all_ok.is_error and len(all_ok.output_data["applied_hunks"]["app.py"]) == 2

        assert _exec({"edits": [{"path": "other.py", "hunks": [{"search": "X = 1", "replace": "X = 2"}]}]}).output_data["error_code"] == "OUTSIDE_SLICE_SCOPE"
        assert _exec({"edits": [{"path": "app.py", "hunks": [{"search": "def a():\n    return 1", "replace": "pass"}, {"search": "return 1\n\ndef b():", "replace": "pass"}]}]}).output_data["error_code"] == "OVERLAPPING_HUNKS"
        nf = _exec({"edits": [{"path": "app.py", "hunks": [{"search": "return 1", "replace": "return 2", "context_before": "nonexistent_anchor", "start_line_hint": 2}]}]})
        assert nf.output_data["error_code"] == "HUNK_NOT_FOUND" and "<untrusted_external_content" in nf.output_data["nearest_context"]
        assert _exec({"edits": [{"path": "app.py", "expected_file_sha256": "0" * 64, "hunks": [{"search": "def a():", "replace": "def a2():"}]}]}).output_data["error_code"] == "SHA256_CONFLICT"
        assert _exec({"edits": [{"path": "app.py", "hunks": [{"search": "", "replace": "X = 1"}]}]}).output_data["error_code"] == "EMPTY_SEARCH"
        assert _exec({"edits": [{"path": "missing.py", "hunks": [{"search": "a", "replace": "b"}]}]}).output_data["error_code"] == "FILE_NOT_FOUND"
        assert _exec({"edits": [{"path": "bin.dat", "hunks": [{"search": "a", "replace": "b"}]}]}).output_data["error_code"] == "BINARY_FILE_REJECTED"
        assert _exec({"edits": [{"path": "app.py", "hunks": [{"search": "def a():", "replace": "def a():"}]}, {"path": "app.py", "hunks": [{"search": "def b():", "replace": "def b():"}]}]}).output_data["error_code"] == "DUPLICATE_FILE_ENTRY"
        assert _exec({"edits": [{"path": "app.py", "hunks": [{"search": "def a():\n    return 1", "replace": "# ... rest of file unchanged ..."}]}]}).output_data["error_code"] == "TRUNCATED_REPLACEMENT"
        assert _exec({"edits": []}).is_error
        assert _exec({"edits": []}, ToolExecutionContext(role="specialist", agent_id="A", mission_id="m", workspace=None)).is_error
        assert ws.current_head() == head_before

    def test_role_permissions_and_feature_flag_disable(self, tmp_path: Path) -> None:
        ws = _make_workspace(tmp_path, {"a.py": "X = 1\n"})
        reg = ToolRegistry()
        for role, tool, expected in [
            ("specialist", "workspace.edit_hunks", True),
            ("tester", "workspace.edit_hunks", True),
            ("specialist", "sandbox.diagnostics", True),
            ("pod_auditor", "sandbox.diagnostics", True),
            ("security", "sandbox.diagnostics", True),
            ("pod_auditor", "workspace.edit_hunks", False),
            ("security", "workspace.edit_hunks", False),
            ("pm", "workspace.edit_hunks", False),
            ("legacy_analyst", "sandbox.diagnostics", False),
        ]:
            assert reg.is_tool_allowed(role, tool) is expected

        disabled_ctx = ToolExecutionContext(
            role="specialist",
            agent_id="AGENT-12-PYTHON",
            mission_id="m-p5",
            workspace=ws,
            settings=SimpleNamespace(agent_tools_edit_hunks_enabled=False),
        )
        res = asyncio.run(
            reg.execute(
                tool_call_id="tc-dis",
                name="workspace.edit_hunks",
                arguments={"edits": [{"path": "a.py", "hunks": [{"search": "X = 1", "replace": "X = 2"}]}]},
                ctx=disabled_ctx,
            )
        )
        assert res.is_error and "AGENT_TOOLS_EDIT_HUNKS_ENABLED=false" in res.output_text


class TestSandboxDiagnostics:
    def test_multi_language_commands_parsers_and_sandbox_routing(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        for lang, sample_path, expected_tool in [
            ("javascript", "app.js", "node_check"),
            ("rust", "lib.rs", "rustc_check"),
            ("go", "pkg/svc.go", "go_vet"),
            ("csharp", "Program.cs", "dotnet_build"),
            ("c", "main.c", "gcc_syntax"),
            ("cpp", "main.cpp", "gxx_syntax"),
            ("java", "Main.java", "javac"),
            ("php", "index.php", "php_lint"),
            ("ruby", "app.rb", "ruby_syntax"),
            ("zig", "main.zig", "zig_ast_check"),
            ("haskell", "Main.hs", "ghc_typecheck"),
            ("ocaml", "main.ml", "ocamlc_typecheck"),
        ]:
            cmd, tool_kind = _build_diagnostic_command(lang, [sample_path], {sample_path})
            assert tool_kind == expected_tool and cmd
        # No checker exists for this language, so there must be no command that "passes".
        assert _build_diagnostic_command("cobol", ["acct.cbl"], {"acct.cbl"}) == ("", "noop")

        colon_out = "/workspace/pkg/svc.go:12:5: warning: unreachable code\n/workspace/pkg/svc.go:12:5: note: skipped\n/workspace/pkg/svc.go:18:2: error: undefined: run\n"
        parsed_col = _parse_line_diagnostics(colon_out, "go_vet")
        assert len(parsed_col) == 2 and parsed_col[0]["severity"] == "warning" and parsed_col[1]["severity"] == "error"

        dep_root = tmp_path / "deps"
        (dep_root / "ws-p5test01").mkdir(parents=True)
        ws = _make_workspace(
            tmp_path,
            {
                "src/app.ts": "export const x: number = 'bad';\n",
                "src/check.py": "import os\n",
                "Cargo.toml": "[package]\nname = 'demo'\nversion = '0.1.0'\n",
                "src/lib.rs": "pub fn broken() -> i32 { 'x' }\n",
            },
        )
        mode = {"state": "normal"}

        async def _fake_sandbox(**kwargs: Any) -> SandboxResult:
            if mode["state"] == "timeout":
                return SandboxResult(124, "", "timed out", True, 5, 256, str(kwargs["base_image"]))
            if mode["state"] == "infra":
                return SandboxResult(125, "", "docker down", False, 5, 256, str(kwargs["base_image"]), infrastructure_error=True)
            cmd = str(kwargs["command"])
            if "tsc" in cmd:
                return SandboxResult(2, "src/app.ts(1,14): error TS2322: Type mismatch.\n", "__THEFACTORY_STUBBED_DEPS__=zod\n", False, 25, 256, str(kwargs["base_image"]), warm_pool_hit=True)
            if "ruff" in cmd:
                return SandboxResult(1, json.dumps([{"code": "F401", "filename": "/workspace/src/check.py", "location": {"row": 1, "column": 8}, "message": "unused os"}]), "", False, 25, 256, str(kwargs["base_image"]))
            cargo_line = json.dumps({"reason": "compiler-message", "message": {"level": "error", "code": {"code": "E0308"}, "message": "mismatched types", "spans": [{"file_name": "src/lib.rs", "line_start": 1, "column_start": 26, "is_primary": True}]}})
            return SandboxResult(101, cargo_line, "", False, 25, 256, str(kwargs["base_image"]))

        monkeypatch.setattr(agent_tools, "run_in_sandbox", _fake_sandbox)
        reg = ToolRegistry()
        ctx = ToolExecutionContext(
            role="specialist",
            agent_id="AGENT-15-TS",
            mission_id="m-diag",
            workspace=ws,
            target_language="typescript",
            settings=SimpleNamespace(sandbox_vendored_test_images_enabled=True, dep_cache_root=str(dep_root)),
        )

        ts_res = asyncio.run(reg.execute(tool_call_id="d1", name="sandbox.diagnostics", arguments={"paths": ["src/app.ts"]}, ctx=ctx))
        assert ts_res.output_data["status"] == "FAIL" and ts_res.output_data["diagnostics"][0]["code"] == "TS2322"
        py_res = asyncio.run(reg.execute(tool_call_id="d2", name="sandbox.diagnostics", arguments={"paths": ["src/check.py"]}, ctx=ctx))
        assert py_res.output_data["diagnostics"][0]["code"] == "F401"
        rs_res = asyncio.run(reg.execute(tool_call_id="d3", name="sandbox.diagnostics", arguments={"language": "rust"}, ctx=ctx))
        assert rs_res.output_data["diagnostics"][0]["code"] == "E0308"

        mode["state"] = "timeout"
        to_res = asyncio.run(reg.execute(tool_call_id="d4", name="sandbox.diagnostics", arguments={}, ctx=ctx))
        assert to_res.output_data["status"] == "TIMEOUT"
        mode["state"] = "infra"
        inf_res = asyncio.run(reg.execute(tool_call_id="d5", name="sandbox.diagnostics", arguments={}, ctx=ctx))
        assert inf_res.is_error and inf_res.output_data["status"] == "INFRA_ERROR"

        bad_path = asyncio.run(reg.execute(tool_call_id="d6", name="sandbox.diagnostics", arguments={"paths": ["../escape.py"]}, ctx=ctx))
        assert bad_path.is_error
        dis_ctx = ToolExecutionContext(role="specialist", agent_id="A", mission_id="m", workspace=ws, settings=SimpleNamespace(agent_tools_sandbox_diagnostics_enabled=False))
        assert asyncio.run(reg.execute(tool_call_id="d7", name="sandbox.diagnostics", arguments={}, ctx=dis_ctx)).is_error
        no_ws_ctx = ToolExecutionContext(role="specialist", agent_id="A", mission_id="m", workspace=None)
        assert asyncio.run(reg.execute(tool_call_id="d8", name="sandbox.diagnostics", arguments={}, ctx=no_ws_ctx)).is_error

    def test_activation_budget_caps_sandbox_diagnostics(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        ws = _make_workspace(tmp_path, {"main.go": "package main\nfunc main() {}\n"})

        async def _ok_sandbox(**kwargs: Any) -> SandboxResult:
            return SandboxResult(0, "", "", False, 10, 256, str(kwargs["base_image"]))

        monkeypatch.setattr(agent_tools, "run_in_sandbox", _ok_sandbox)

        class _FakeAdapter:
            provider = "gemini"
            model = "gemini-4-neon"
            capabilities = ModelCapabilities(
                provider="gemini",
                model="gemini-4-neon",
                context_window=128_000,
                max_output_tokens=8_192,
                supports_tools=True,
            )

            def __init__(self) -> None:
                self.turn_num = 0

            async def send(self, *args: Any, **kwargs: Any) -> AssistantTurn:
                self.turn_num += 1
                return AssistantTurn(
                    provider="gemini",
                    model="gemini-4-neon",
                    text="",
                    stop_reason="tool_use",
                    usage=TokenUsage(input_tokens=20, output_tokens=10),
                    tool_calls=[ToolCall(id=f"diag-{self.turn_num}", name="sandbox.diagnostics", arguments={"language": "go"})],
                )

            def build_assistant_message(self, turn: AssistantTurn) -> dict[str, Any]:
                return {"role": "assistant", "content": turn.text}

            def build_tool_results_messages(self, turn: AssistantTurn, payloads: list[dict[str, Any]]) -> list[dict[str, Any]]:
                return [{"role": "user", "content": json.dumps(payloads)}]

        outcome = asyncio.run(
            run_activation(
                role="specialist",
                agent_id="AGENT-22-GO",
                goal="Verify go diagnostics budget",
                workspace=ws,
                target_language="go",
                budget=ActivationBudget(max_sandbox_runs=1, max_turns=5),
                adapter=_FakeAdapter(),  # type: ignore[arg-type]
            )
        )
        assert outcome.status == "budget_exhausted" and outcome.sandbox_runs_count == 1
        assert "max_sandbox_runs exceeded" in str(outcome.budget_reason)


@dataclass
class _FakeTsNode:
    type: str
    start_byte: int
    end_byte: int
    start_point: tuple[int, int]
    end_point: tuple[int, int]
    children: list[_FakeTsNode] = field(default_factory=list)
    fields: dict[str, _FakeTsNode] = field(default_factory=dict)
    has_error: bool = False

    def child_by_field_name(self, name: str) -> _FakeTsNode | None:
        return self.fields.get(name)


class TestUniversalTreeSitterIndexer:
    def test_cst_extraction_rust_imports_and_workspace_projection(self, tmp_path: Path) -> None:
        assert _parse_import_clause_targets("use crate::db::{load, save as persist, self};") == ["crate::db::load", "crate::db::save"]
        assert _parse_import_clause_targets("use std::collections::HashMap;") == ["std::collections::HashMap"]
        assert _parse_import_clause_targets("import com.acme.billing.Ledger;") == ["com.acme.billing.Ledger"]
        assert _try_pack_parser("nonexistent_grammar_xyz") is None
        assert extract_treesitter_workspace_unit("a.unknown", "unknown", "x") is None
        assert extract_treesitter_workspace_unit("a.ts", "typescript", "   ") is None

        ts_code = (
            "import { User } from './types.js';\n"
            "export interface ServiceConfig {\n  retries: number;\n}\n"
            "export class UserService {\n"
            "  fetchUser(id: string): User {\n"
            "    // ignoredCommentCall(123)\n"
            "    return loadFromDb(id);\n"
            "  }\n"
            "}\n"
        )
        encoded = ts_code.encode("utf-8")

        def _span(needle: str) -> tuple[int, int, tuple[int, int], tuple[int, int]]:
            s = encoded.index(needle.encode("utf-8"))
            e = s + len(needle.encode("utf-8"))
            return s, e, (ts_code[:s].count("\n"), 0), (ts_code[:e].count("\n"), 0)

        call_node = _FakeTsNode("call_expression", *_span("loadFromDb(id)"), fields={"function": _FakeTsNode("identifier", *_span("loadFromDb"))})
        method_node = _FakeTsNode("method_definition", *_span("fetchUser(id: string): User {\n    // ignoredCommentCall(123)\n    return loadFromDb(id);\n  }"), children=[call_node], fields={"name": _FakeTsNode("property_identifier", *_span("fetchUser"))})
        class_node = _FakeTsNode("class_declaration", *_span("export class UserService {\n  fetchUser(id: string): User {\n    // ignoredCommentCall(123)\n    return loadFromDb(id);\n  }\n}"), children=[method_node], fields={"name": _FakeTsNode("type_identifier", *_span("UserService"))})
        iface_node = _FakeTsNode("interface_declaration", *_span("export interface ServiceConfig {\n  retries: number;\n}"), children=[_FakeTsNode("type_identifier", *_span("ServiceConfig"))])
        import_node = _FakeTsNode("import_statement", *_span("import { User } from './types.js';"))
        root = _FakeTsNode("program", 0, len(encoded), (0, 0), (9, 0), [import_node, iface_node, class_node])

        class _FakeParser:
            def __init__(self, node: Any, fail: bool = False) -> None:
                self._node = node
                self._fail = fail

            def parse(self, _b: bytes) -> Any:
                if self._fail:
                    raise RuntimeError("parse boom")
                return SimpleNamespace(root_node=self._node)

        err_root = _FakeTsNode("program", 0, 5, (0, 0), (0, 5), has_error=True)
        set_treesitter_parser_factory(
            lambda lang, _tsx: _FakeParser(root) if lang == "typescript" else (_FakeParser(err_root) if lang == "rust" else _FakeParser(None, fail=True))
        )
        try:
            assert extract_treesitter_workspace_unit("src/lib.rs", "rust", "fn ???") is None
            assert extract_treesitter_workspace_unit("src/main.go", "go", "package main") is None
            unit = extract_treesitter_workspace_unit("src/service.tsx", "typescript", ts_code)
            assert unit is not None and unit.projection_method == "tree-sitter"
            assert {"ServiceConfig", "UserService", "UserService.fetchUser"}.issubset({s["name"] for s in unit.symbols})
            fetch_sym = next(s for s in unit.symbols if s["name"] == "UserService.fetchUser")
            assert fetch_sym["calls"] == ["loadFromDb"] and "ignoredCommentCall" not in fetch_sym["calls"]

            ws = MissionWorkspace.create_from_files({"src/types.ts": "export interface User { id: string; }\n", "src/service.tsx": ts_code}, workspace_id="ws-ts5", root=tmp_path)
            idx = index_workspace(ws)
            assert idx["symbol_graph"]["projection_methods"]["src/service.tsx"] == "tree-sitter"
            assert idx["symbol_graph"]["imports_by_path"]["src/service.tsx"] == ["src/types.ts"]
        finally:
            set_treesitter_parser_factory(None)

        disabled_settings = SimpleNamespace(workspace_indexer_treesitter_enabled=False)
        assert is_workspace_treesitter_enabled(disabled_settings) is False
        assert chunk_workspace_file("src/demo.rs", "pub fn run() -> i32 { 1 }\n", settings=disabled_settings)["projection_method"] in {"structural_ast", "tree-sitter", "regex"}

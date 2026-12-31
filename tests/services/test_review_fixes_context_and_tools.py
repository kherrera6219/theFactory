"""Regression tests for review context, editing tools, indexing and operations fixes."""

from __future__ import annotations

import asyncio
import json
import os
import re
import subprocess
import time
from dataclasses import fields, replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
import yaml
from orchestrator import (
    agent_tools,  # noqa: F401  (loaded first, as the application does)
    cto_review_hunks,
    expanded_roles_execution,
    knowledge_postmortem,
    merge_queue,
    source_literals,
    storage_sprints,
    tools_diagnostics,
    tools_edit_hunks,
    workspace_git_worktree,
    workspace_versions,
)
from orchestrator.auth import AuthContext
from orchestrator.file_tree import detect_truncated_source
from orchestrator.indexer_delta_sync import index_workspace_delta
from orchestrator.knowledge_pack_catalog import PackValidationError
from orchestrator.mission_flow_v2 import build_codegen_helpers
from orchestrator.routes._deps import _actor_label
from orchestrator.settings import Settings, load_settings
from orchestrator.workspace import MissionWorkspace

ROOT = Path(__file__).resolve().parents[2]


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=cwd, check=True, capture_output=True, text=True
    ).stdout.strip()


def _workspace(tmp_path: Path, files: dict[str, bytes]) -> MissionWorkspace:
    root = tmp_path / "workspaces"
    settings = replace(load_settings(), workspace_root=root)
    return MissionWorkspace.create_from_files(files, root=root, settings=settings)


# --- truncated-source detection -------------------------------------------------------------


@pytest.mark.parametrize(
    ("path", "source"),
    [
        ("a.tsx", "export const A = () => <p>Don't stop {x}</p>;\n"),
        ("b.tsx", 'const f = <T,>(x: T) => x;\nexport default () => <a href="x">it\'s (fine</a>;\n'),
        ("c.tsx", "const f = <T>(x: T) => x;\nif (a < b && c > d) {}\n"),
        ("d.jsx", "<div>/* not (a comment */ it's</div>\n"),
        ("e.rs", "fn f<'a>(x: &'a str) -> &'a str { x }\nfn g() { let c = '{'; }\n"),
        ("f.rs", 'fn m() { let s = r#"a " { b"#; }\n'),
    ],
)
def test_complete_source_is_not_called_truncated(path: str, source: str) -> None:
    assert not detect_truncated_source(path, source)


@pytest.mark.parametrize(
    ("path", "source"),
    [
        ("a.tsx", "export const A = () => (<div><p>it"),
        ("b.tsx", "const g = <T>(x: T) => { return x; "),
        ("c.rs", "fn f<'a>() { let x = \"abc"),
        ("d.rs", 'fn m() { let s = r#"a " {'),
    ],
)
def test_cut_off_source_is_still_caught(path: str, source: str) -> None:
    assert detect_truncated_source(path, source)


# --- hunk edits -----------------------------------------------------------------------------


def _edit(ws: MissionWorkspace, path: str, search: str, new: str) -> str:
    _, text, _ = tools_edit_hunks._apply_file_edit(
        ws, {"path": path, "hunks": [{"search": search, "replace": new}]}, None
    )
    return text


def test_edit_leaves_other_line_endings_alone(tmp_path: Path) -> None:
    ws = _workspace(tmp_path, {"mixed.txt": b"one\r\ntwo\nthree\r\nfour\n"})
    assert _edit(ws, "mixed.txt", "two\n", "TWO\n") == "one\r\nTWO\nthree\r\nfour\n"


def test_edit_refuses_a_file_it_would_damage(tmp_path: Path) -> None:
    ws = _workspace(tmp_path, {"latin.txt": "café = 1\n".encode("latin-1")})
    with pytest.raises(tools_edit_hunks.HunkApplyError) as exc:
        _edit(ws, "latin.txt", "= 1", "= 2")
    assert exc.value.code == "NON_UTF8_FILE_REJECTED"


# --- diagnostics ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("exit_code", "status"), [(127, "NOT_CHECKED"), (0, "PASS"), (1, "FAIL")]
)
@pytest.mark.asyncio
async def test_missing_checker_is_not_a_pass_or_a_failure(
    exit_code: int, status: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def run(**_kw: Any) -> Any:
        return SimpleNamespace(
            stdout="", stderr="", exit_code=exit_code, timed_out=False, base_image="img",
            infrastructure_error=None, warm_pool_hit=False,
        )

    monkeypatch.setattr(
        tools_diagnostics, "_agent_tools", lambda: SimpleNamespace(run_in_sandbox=run)
    )
    ctx: Any = SimpleNamespace(
        settings=None, workspace=_workspace(tmp_path, {"app.rb": b"puts 1\n"}),
        target_language="ruby",
    )
    result = await tools_diagnostics._tool_sandbox_diagnostics({"paths": ["app.rb"]}, ctx)
    assert result.output_data["status"] == status


# --- indexing -------------------------------------------------------------------------------


def test_delta_index_reparses_only_what_changed(tmp_path: Path) -> None:
    ws = _workspace(tmp_path, {"a.py": b"def one():\n    return 1\n", "b.py": b"def two(): ...\n"})
    first = ws.current_head()
    index = index_workspace_delta(ws, old_commit=None, new_commit=first)
    assert index["indexed_commit"] == first

    ws.write_files({"a.py": "def renamed():\n    return 1\n"}, "rename")
    second = ws.current_head()
    updated = index_workspace_delta(ws, old_commit=first, new_commit=second, prior_index=index)
    stats = updated["index_stats"]
    assert (stats["files_reparsed"], stats["files_reused"]) == (1, 1)
    text = json.dumps(updated)
    assert "renamed" in text and "two" in text and '"one"' not in text


def test_hub_maintenance_drops_only_old_index_files(tmp_path: Path) -> None:
    hub = tmp_path / "p.git"
    subprocess.run(["git", "init", "--bare", "-q", str(hub)], check=True)
    for i in range(14):
        path = workspace_git_worktree.cache_hub_artifact(hub, "index", f"{i:07x}", {"n": i})
        os.utime(path, (time.time() - 1000 + i, time.time() - 1000 + i))
    keep = workspace_git_worktree.cache_hub_artifact(hub, "aim", "abcdef0", {})
    workspace_git_worktree.maintain_hub_storage(hub, keep_per_kind=10)
    left = {p.name for p in (tmp_path / "p.cache").glob("index-*.json")}
    assert left == {f"index-{i:07x}.json" for i in range(4, 14)}
    assert keep.exists()


def test_abandoned_worktrees_are_removed_and_live_ones_kept(tmp_path: Path) -> None:
    hub, seed = tmp_path / "p.git", tmp_path / "seed"
    subprocess.run(["git", "init", "-q", "-b", "main", str(seed)], check=True)
    _git(seed, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "x")
    subprocess.run(["git", "clone", "-q", "--bare", str(seed), str(hub)], check=True)
    for name in ("mq-old", "mq-new", "ws-old"):
        _git(hub, "worktree", "add", "-q", "--detach", str(tmp_path / name), "main")
    for name in ("mq-old", "ws-old"):
        os.utime(tmp_path / name, (time.time() - 9000, time.time() - 9000))
    removed = workspace_git_worktree.prune_abandoned_worktrees(
        hub, name_prefix="mq-", max_age_seconds=3600
    )
    assert removed == 1
    assert [(tmp_path / n).exists() for n in ("mq-old", "mq-new", "ws-old")] == [False, True, True]


@pytest.mark.parametrize(
    ("owner", "tenant", "allowed"),
    [("a", "a", True), ("a", "b", False), ("a", None, False), ("", "b", True), (None, "b", False)],
)
def test_bound_code_is_only_for_the_tenant_that_bound_it(
    owner: str | None, tenant: str | None, allowed: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    binding = None if owner is None else {"tenant_id": owner}
    monkeypatch.setattr(storage_sprints, "fetch_project_repo_binding", lambda *_a: binding)
    assert workspace_versions._may_use_bound_code("p", {"tenant_id": tenant}, None) is allowed


# --- prompts and roles ----------------------------------------------------------------------


def test_only_approved_repository_rules_reach_codegen() -> None:
    def rule(text: str, status: str, source: str = "import") -> dict[str, Any]:
        return {"decision_key": text, "title": text, "value": text, "status": status, "source": source}

    block = build_codegen_helpers._approved_repo_rules_block(
        {"project_bus": {"active_decisions": [
            rule("USE-TABS", "approved"), rule("NOT-REVIEWED", "suggested"), rule("OWNER", "approved", "owner"),
        ]}}
    )
    assert "USE-TABS" in block
    assert "NOT-REVIEWED" not in block and "OWNER" not in block
    assert build_codegen_helpers._approved_repo_rules_block({}) == ""


def test_legacy_rules_are_credited_to_their_own_file() -> None:
    bundle = "## FILE: a.cbl\n```\nAAA\n```\n\n## FILE: b.cbl\n```\nBBB\n```\n"
    sources = expanded_roles_execution._legacy_source_map(bundle, ["a.cbl", "b.cbl"])
    assert set(sources) == {"a.cbl", "b.cbl"}
    assert "BBB" in sources["b.cbl"] and "BBB" not in sources["a.cbl"]
    assert expanded_roles_execution._legacy_source_map("X", ["only.cbl"]) == {"only.cbl": "X"}


def test_failed_draft_leaves_the_existing_pack_untouched(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pack = tmp_path / "house"
    pack.mkdir()
    (pack / "manifest.json").write_text("good", encoding="utf-8")
    monkeypatch.setattr(
        knowledge_postmortem, "preview_pack",
        lambda *_a, **_k: {"valid": False, "validation_errors": ["bad"]},
    )
    with pytest.raises(PackValidationError):
        knowledge_postmortem._write_validated_pack(
            pack, {"manifest.json": "bad", "PM-1.md": "x"}, base_generation=0
        )
    assert [p.name for p in pack.iterdir()] == ["manifest.json"]
    assert (pack / "manifest.json").read_text(encoding="utf-8") == "good"


# --- identity and leases --------------------------------------------------------------------


def test_a_name_in_the_request_is_not_recorded_as_the_approver() -> None:
    signed_in = AuthContext(api_key="k", roles={"admin"}, operator_id="alice")
    anonymous = AuthContext(api_key="k", roles={"admin"})
    assert _actor_label(signed_in, "mallory") == "alice"
    assert _actor_label(anonymous, "mallory") == "unverified:mallory"
    assert _actor_label(anonymous) == "cto-operator"


@pytest.mark.parametrize("outcome", [True, False, RuntimeError("redis down")])
@pytest.mark.asyncio
async def test_promotion_needs_a_renewed_lease(
    outcome: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def renew(*_a: Any) -> bool:
        await asyncio.sleep(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    monkeypatch.setattr(merge_queue, "renew_distributed_lease", renew)
    lease: Any = SimpleNamespace(mode="redis", name="mq")
    assert await merge_queue._still_holds_lease(object(), lease) is (outcome is True)


# --- settings that must agree across files --------------------------------------------------


def _coding_company_flags() -> dict[str, str]:
    text = (ROOT / ".env.example").read_text(encoding="utf-8")
    block = text.split("Additive Local-First Internal Coding Company flags", 1)[1]
    block = block.split("OBJECT_STORAGE_LOCAL_FALLBACK_ENABLED", 1)[0]
    flags = dict(re.findall(r"^([A-Z0-9_]+)=(.*)$", block, re.M))
    return {**flags, "OBJECT_STORAGE_LOCAL_FALLBACK_ENABLED": "false"}


def test_every_coding_company_flag_reaches_the_orchestrator() -> None:
    flags = _coding_company_flags()
    assert len(flags) == 23
    known = {f.name.upper() for f in fields(Settings)}
    assert set(flags) <= known

    compose = yaml.safe_load((ROOT / "deploy/docker-compose.yaml").read_text(encoding="utf-8"))
    compose_env = compose["services"]["orchestrator"]["environment"]
    helm = yaml.safe_load((ROOT / "deploy/helm/thefactory/values.yaml").read_text(encoding="utf-8"))
    for name, default in flags.items():
        assert compose_env[name] == f"${{{name}:-{default}}}"
        assert helm["orchestrator"]["env"][name] == default


def test_screen_and_server_number_hunks_the_same_way() -> None:
    source = (ROOT / "apps/mission-control/app/lib/file-tree.ts").read_text(encoding="utf-8")
    limit = re.search(r"MAX_LCS_DIFF_LINES = ([\d_]+)", source)
    assert limit is not None
    assert int(limit.group(1).replace("_", "")) == cto_review_hunks.MAX_LCS_DIFF_LINES


def _skip_braces(text: str, i: int) -> tuple[int, bool]:
    end = text.find("}", i)
    return (len(text), False) if end == -1 else (end + 1, True)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("<></>;", (5, True)),
        ("<A b='>' c={1}/>;", (16, True)),
        ("<a><b/><>x</>{y}</a>;", (20, True)),
        ("<T>(x)", None),
        ("< b", None),
        ("<a b='x", None),
        ("<a b={x", None),
        ("<a>{x</a>", (9, False)),
        ("<a><b></a>", (10, False)),
        ("<a><b c='</a>", (13, False)),
        ("<a><a></a></a", (13, False)),
    ],
)
def test_jsx_is_stepped_over_as_one_element(text: str, expected: Any) -> None:
    assert source_literals.skip_jsx_element(text, 0, _skip_braces) == expected


def test_rust_raw_strings_and_lifetimes() -> None:
    assert source_literals.skip_rust_raw_string('#"a"b"#;', 0) == (7, True)
    assert source_literals.skip_rust_raw_string('#"open', 0) == (6, False)
    assert source_literals.skip_rust_raw_string("result", 1) is None
    assert source_literals.skip_rust_quote("'a>", 0) == 1
    assert source_literals.skip_rust_quote("'{'", 0) == 3

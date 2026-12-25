"""Permanent CI structural guards for theFactory Python services.

Enforces repository-wide hygiene rules validated in v2.8.0:
1. No production Python file >= 1,000 lines under ``services/`` or ``shared_runtime/``.
2. No ``importlib.import_module(`` shims in production Python.
3. No ``# noqa: C901`` suppressions in production Python.
4. ``pyproject.toml`` keeps Ruff ``C901`` enabled with ``max-complexity == 10`` and
   never ignores ``C901`` for production code under ``services/`` or ``shared_runtime/``.
5. No top-level Python import cycles across service packages and ``shared_runtime``.
6. ``"--network=none"`` appears in executable code only inside ``sandbox_exec.py``.
"""

from __future__ import annotations

import ast
import collections
import re
import sys
import tokenize
import tomllib
from io import StringIO
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]

PROD_ROOTS: tuple[Path, ...] = (
    REPO_ROOT / "services",
    REPO_ROOT / "shared_runtime",
)

SERVICE_PACKAGE_ROOTS: dict[str, Path] = {
    "orchestrator": REPO_ROOT / "services" / "orchestrator" / "orchestrator",
    "api_gateway": REPO_ROOT / "services" / "api-gateway" / "api_gateway",
    "pod_worker": REPO_ROOT / "services" / "pod-worker" / "pod_worker",
    "audit_worker": REPO_ROOT / "services" / "audit-worker" / "audit_worker",
    "agent_runtime": REPO_ROOT / "services" / "agent-runtime" / "agent_runtime",
    "protocol_bus": REPO_ROOT / "services" / "protocol-bus-mcp" / "protocol_bus",
    "dashboard": REPO_ROOT / "services" / "dashboard" / "dashboard",
    "shared_runtime": REPO_ROOT / "shared_runtime",
}

_EXCLUDED_PARTS = frozenset({"tests", "__pycache__"})
_MAX_PROD_LINES = 1000
_NOQA_C901_RE = re.compile(r"#\s*noqa\b.*\bC901\b")


def _iter_prod_python_files() -> list[Path]:
    files: list[Path] = []
    for root in PROD_ROOTS:
        assert root.is_dir(), f"Expected production root to exist: {root}"
        for path in sorted(root.rglob("*.py")):
            if _EXCLUDED_PARTS & set(path.parts):
                continue
            files.append(path)
    assert len(files) > 100, f"Unexpectedly few production Python files found: {len(files)}"
    return files


def _rel(path: Path) -> str:
    return path.relative_to(REPO_ROOT).as_posix()


def _docstring_node_ids(tree: ast.AST) -> set[int]:
    ids: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(
            node,
            (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef),
        ):
            if (
                node.body
                and isinstance(node.body[0], ast.Expr)
                and isinstance(node.body[0].value, ast.Constant)
                and isinstance(node.body[0].value.value, str)
            ):
                ids.add(id(node.body[0].value))
    return ids


def test_no_production_python_monoliths() -> None:
    """Every production Python file under services/ and shared_runtime/ stays < 1,000 lines."""
    offenders: list[tuple[str, int]] = []
    for path in _iter_prod_python_files():
        line_count = len(path.read_text(encoding="utf-8", errors="replace").splitlines())
        if line_count >= _MAX_PROD_LINES:
            offenders.append((_rel(path), line_count))
    assert not offenders, (
        f"Production Python files >= {_MAX_PROD_LINES} lines detected: {offenders}"
    )


def test_no_importlib_import_module_in_production_python() -> None:
    """Production Python must use explicit imports, never importlib.import_module() shims."""
    offenders: list[str] = []
    for path in _iter_prod_python_files():
        source = path.read_text(encoding="utf-8", errors="replace")
        if "importlib.import_module(" in source:
            offenders.append(_rel(path))
    assert not offenders, (
        f"importlib.import_module( call(s) found in production Python: {offenders}"
    )


def test_no_noqa_c901_comments_in_production_python() -> None:
    """Complexity limit C901 must not be suppressed with # noqa comments in production code."""
    offenders: list[str] = []
    for path in _iter_prod_python_files():
        source = path.read_text(encoding="utf-8", errors="replace")
        for token in tokenize.generate_tokens(StringIO(source).readline):
            if token.type == tokenize.COMMENT and _NOQA_C901_RE.search(token.string):
                offenders.append(f"{_rel(path)}:{token.start[0]}: {token.string.strip()}")
    assert not offenders, (
        f"# noqa: C901 comment(s) found in production Python: {offenders}"
    )


def test_pyproject_enforces_ruff_c901_on_production_code() -> None:
    """pyproject.toml keeps C901 active with max-complexity == 10 for all prod Python."""
    pyproject_path = REPO_ROOT / "pyproject.toml"
    data = tomllib.loads(pyproject_path.read_text(encoding="utf-8"))

    lint_cfg = data.get("tool", {}).get("ruff", {}).get("lint", {})
    select = lint_cfg.get("select", [])
    assert "C901" in select, f"Expected 'C901' in [tool.ruff.lint] select, got {select!r}"

    max_complexity = lint_cfg.get("mccabe", {}).get("max-complexity")
    assert max_complexity == 10, (
        f"Expected [tool.ruff.lint.mccabe] max-complexity == 10, got {max_complexity!r}"
    )

    per_file_ignores = lint_cfg.get("per-file-ignores", {})
    bad_ignores: dict[str, list[str]] = {}
    for pattern, rules in per_file_ignores.items():
        if not isinstance(rules, list) or "C901" not in rules:
            continue
        norm = str(pattern).replace("\\", "/")
        is_test_or_script = (
            norm.startswith("tests/")
            or norm.startswith("scripts/")
            or "/tests/" in norm
        )
        if not is_test_or_script:
            bad_ignores[pattern] = rules
        elif norm.startswith(("services/", "shared_runtime/")) and "/tests/" not in norm:
            bad_ignores[pattern] = rules

    assert not bad_ignores, (
        f"C901 must not be ignored for production services/ or shared_runtime/: {bad_ignores}"
    )


def _collect_service_modules() -> dict[str, tuple[str, Path]]:
    all_mods: dict[str, tuple[str, Path]] = {}
    for pkg, pkg_dir in SERVICE_PACKAGE_ROOTS.items():
        assert pkg_dir.is_dir(), f"Expected package directory to exist: {pkg_dir}"
        for py in sorted(pkg_dir.rglob("*.py")):
            if _EXCLUDED_PARTS & set(py.parts):
                continue
            rel = py.relative_to(pkg_dir)
            if rel.name == "__init__.py":
                mod = pkg if len(rel.parts) == 1 else f"{pkg}." + ".".join(rel.parts[:-1])
            else:
                mod = f"{pkg}." + ".".join(rel.with_suffix("").parts)
            all_mods[mod] = (pkg, py)
    return all_mods


def _resolve_top_level_import_targets(
    mod: str,
    py: Path,
    all_mods: dict[str, tuple[str, Path]],
) -> set[str]:
    tree = ast.parse(py.read_text(encoding="utf-8", errors="replace"), filename=str(py))
    pkg_prefix = mod if py.name == "__init__.py" else mod.rsplit(".", 1)[0]
    targets: set[str] = set()
    for node in tree.body:
        candidates: list[str] = []
        if isinstance(node, ast.Import):
            candidates.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level > 0:
                parts = pkg_prefix.split(".")
                base = ".".join(parts[: max(0, len(parts) - (node.level - 1))])
                if node.module:
                    full = f"{base}.{node.module}" if base else node.module
                    candidates.append(full)
                    candidates.extend(
                        f"{full}.{alias.name}"
                        for alias in node.names
                        if alias.name != "*"
                    )
                else:
                    candidates.extend(
                        f"{base}.{alias.name}" if base else alias.name
                        for alias in node.names
                        if alias.name != "*"
                    )
            elif node.module:
                candidates.append(node.module)
                candidates.extend(
                    f"{node.module}.{alias.name}"
                    for alias in node.names
                    if alias.name != "*"
                )
        for cand in candidates:
            if cand in all_mods and cand != mod:
                targets.add(cand)
    return targets


def _find_import_cycles(
    nodes: list[str],
    graph: dict[str, set[str]],
) -> list[list[str]]:
    sys.setrecursionlimit(max(sys.getrecursionlimit(), 5000))
    index_counter = [0]
    indices: dict[str, int] = {}
    lowlink: dict[str, int] = {}
    stack: list[str] = []
    on_stack: set[str] = set()
    cycles: list[list[str]] = []

    def strongconnect(vertex: str) -> None:
        indices[vertex] = lowlink[vertex] = index_counter[0]
        index_counter[0] += 1
        stack.append(vertex)
        on_stack.add(vertex)
        for neighbor in sorted(graph.get(vertex, ())):
            if neighbor not in indices:
                strongconnect(neighbor)
                lowlink[vertex] = min(lowlink[vertex], lowlink[neighbor])
            elif neighbor in on_stack:
                lowlink[vertex] = min(lowlink[vertex], indices[neighbor])
        if lowlink[vertex] == indices[vertex]:
            component: list[str] = []
            while True:
                member = stack.pop()
                on_stack.remove(member)
                component.append(member)
                if member == vertex:
                    break
            if len(component) > 1:
                cycles.append(sorted(component))

    for node in nodes:
        if node not in indices:
            strongconnect(node)
    return cycles


def test_no_top_level_python_import_cycles() -> None:
    """Zero top-level import cycles across all 7 service packages and shared_runtime."""
    all_mods = _collect_service_modules()
    graph: dict[str, set[str]] = collections.defaultdict(set)
    for mod, (_pkg, py) in all_mods.items():
        graph[mod] = _resolve_top_level_import_targets(mod, py, all_mods)

    cycles = _find_import_cycles(sorted(all_mods), graph)
    assert not cycles, f"Top-level Python import cycle(s) detected: {cycles}"


def test_network_none_only_in_sandbox_exec() -> None:
    """'--network=none' code literals must live exclusively in sandbox_exec.py."""
    allowed = "services/orchestrator/orchestrator/sandbox_exec.py"
    code_hits: set[str] = set()
    for path in _iter_prod_python_files():
        source = path.read_text(encoding="utf-8", errors="replace")
        if "--network=none" not in source:
            continue
        tree = ast.parse(source, filename=str(path))
        doc_ids = _docstring_node_ids(tree)
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Constant)
                and isinstance(node.value, str)
                and id(node) not in doc_ids
                and "--network=none" in node.value
            ):
                code_hits.add(_rel(path))
    assert code_hits == {allowed}, (
        f"Expected '--network=none' code literal only in {allowed!r}, found {sorted(code_hits)}"
    )

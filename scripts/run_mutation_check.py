"""Stdlib-only deterministic AST mutation check for critical security/resilience modules.

Generates guard, arithmetic, and boundary mutants in memory, isolates each
mutant via a temporary ``sitecustomize.py`` ``sys.meta_path`` finder (never
modifying working-tree files or shadowing sibling package imports), executes
focused pytest targets with a bounded timeout, and reports per-module and
aggregate mutation scores.

Timeout accounting policy:
    Timed-out mutant runs are tracked explicitly under ``timeout`` and excluded
    from the ``score_pct`` denominator (``scored_total = killed + survived``),
    AND exceeding ``max_timeout_ratio`` fails the gate so pervasive timeouts
    cannot mask untested code.
"""

from __future__ import annotations

import argparse
import ast
import copy
import json
import os
import subprocess
import sys
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Literal

Outcome = Literal["killed", "survived", "timeout"]
DEFAULT_TIMEOUT_SECONDS = 30.0
DEFAULT_MIN_SCORE = 80.0
DEFAULT_MAX_MUTANTS_PER_FILE = 8
DEFAULT_MAX_TIMEOUT_RATIO = 0.25
LOGGER_ROOT_NAMES = frozenset({"LOGGER", "logger"})

REPO_ROOT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class MutationTarget:
    """Pairs a production module with its dotted import name and focused tests."""

    module_name: str
    relative_path: str
    test_files: tuple[str, ...]


DEFAULT_TARGETS: tuple[MutationTarget, ...] = (
    MutationTarget(
        module_name="shared_runtime.distributed_lock",
        relative_path="shared_runtime/distributed_lock.py",
        test_files=("tests/services/test_phase2_distributed_locks_and_fallback_metrics.py",),
    ),
    MutationTarget(
        module_name="shared_runtime.pagination",
        relative_path="shared_runtime/pagination.py",
        test_files=("tests/services/test_phase3_pagination_and_filtering.py",),
    ),
    MutationTarget(
        module_name="shared_runtime.redis_stream_consumer",
        relative_path="shared_runtime/redis_stream_consumer.py",
        test_files=("tests/services/test_enterprise_resilience_and_stream_consumer.py",),
    ),
    MutationTarget(
        module_name="api_gateway.token_revocation",
        relative_path="services/api-gateway/api_gateway/token_revocation.py",
        test_files=("tests/services/test_phase1_gateway_zero_trust.py",),
    ),
    MutationTarget(
        module_name="orchestrator.auth",
        relative_path="services/orchestrator/orchestrator/auth.py",
        test_files=(
            "tests/services/test_auth_unit.py",
            "tests/services/test_phase1_orchestrator_abac_and_strict_auth.py",
        ),
    ),
    MutationTarget(
        module_name="orchestrator.llm_safety",
        relative_path="services/orchestrator/orchestrator/llm_safety.py",
        test_files=(
            "tests/eval/test_safety_evals.py",
            "tests/eval/test_llm_adversarial_safety.py",
        ),
    ),
    MutationTarget(
        module_name="shared_runtime.pii_guard",
        relative_path="shared_runtime/pii_guard.py",
        test_files=(
            "tests/services/test_pii_guard.py",
            "tests/shared_runtime/test_v300_shared_runtime_hardening.py",
        ),
    ),
    MutationTarget(
        module_name="orchestrator.sandbox_validators",
        relative_path="services/orchestrator/orchestrator/sandbox_validators.py",
        test_files=(
            "tests/services/test_sandbox_hardening_aplus.py",
            "tests/services/test_sandbox_workspace_containment.py",
            "services/orchestrator/tests/test_sandbox_hardening.py",
        ),
    ),
    MutationTarget(
        module_name="orchestrator.llm_cost_ledger",
        relative_path="services/orchestrator/orchestrator/llm_cost_ledger.py",
        test_files=(
            "tests/services/test_llm_cost_ledger_unit.py",
            "tests/services/test_p2_ai_knowledge_remediation.py",
        ),
    ),
    MutationTarget(
        module_name="orchestrator.cross_file_check",
        relative_path="services/orchestrator/orchestrator/cross_file_check.py",
        test_files=(
            "tests/services/test_cross_file_check.py",
            "tests/services/test_qc_blocker_research_and_escalation.py",
            "services/orchestrator/tests/test_post_build_gap_and_sweep.py",
        ),
    ),
    MutationTarget(
        module_name="orchestrator.nightshift_budget",
        relative_path="services/orchestrator/orchestrator/nightshift_budget.py",
        test_files=("tests/services/test_pillar7_nightshift_and_company_lite.py",),
    ),
    MutationTarget(
        module_name="orchestrator.workspace_git_worktree",
        relative_path="services/orchestrator/orchestrator/workspace_git_worktree.py",
        test_files=(
            "tests/services/test_pillar1_local_git_binding.py",
            "tests/services/test_pillar2_worktree_sprints_and_merge_queue.py",
            "tests/services/test_p3_runtime_locks_remediation.py",
        ),
    ),
    MutationTarget(
        module_name="orchestrator.merge_queue",
        relative_path="services/orchestrator/orchestrator/merge_queue.py",
        test_files=(
            "tests/services/test_pillar2_worktree_sprints_and_merge_queue.py",
            "tests/services/test_p3_sprints_epics_mq_remediation.py",
        ),
    ),
    MutationTarget(
        module_name="orchestrator.local_artifact_store",
        relative_path="services/orchestrator/orchestrator/local_artifact_store.py",
        test_files=(
            "tests/services/test_pillar7_nightshift_and_company_lite.py",
            "tests/scripts/test_p2_backup_dr_remediation.py",
        ),
    ),
)

_COMPARE_OP_SWAPS: dict[type[ast.cmpop], tuple[type[ast.cmpop], str, str]] = {
    ast.Eq: (ast.NotEq, "cmp_eq_neq", "== -> !="),
    ast.NotEq: (ast.Eq, "cmp_neq_eq", "!= -> =="),
    ast.LtE: (ast.Lt, "cmp_lte_lt", "<= -> <"),
    ast.Lt: (ast.LtE, "cmp_lt_lte", "< -> <="),
    ast.GtE: (ast.Gt, "cmp_gte_gt", ">= -> >"),
    ast.Gt: (ast.GtE, "cmp_gt_gte", "> -> >="),
    ast.Is: (ast.IsNot, "cmp_is_isnot", "is -> is not"),
    ast.IsNot: (ast.Is, "cmp_isnot_is", "is not -> is"),
    ast.In: (ast.NotIn, "cmp_in_notin", "in -> not in"),
    ast.NotIn: (ast.In, "cmp_notin_in", "not in -> in"),
}

_ARITH_OP_SWAPS: dict[type[ast.operator], tuple[type[ast.operator], str, str]] = {
    ast.Add: (ast.Sub, "arith_add_sub", "+ -> -"),
    ast.Sub: (ast.Add, "arith_sub_add", "- -> +"),
    ast.Mult: (ast.FloorDiv, "arith_mul_floordiv", "* -> //"),
    ast.FloorDiv: (ast.Mult, "arith_floordiv_mul", "// -> *"),
}


@dataclass(frozen=True)
class _MutationSite:
    """Internal locator pointing to one AST node mutation."""

    node_order: int
    op_index: int | None
    line: int
    operator: str
    description: str


@dataclass(frozen=True)
class MutantSpec:
    """Structured description of one generated AST mutant."""

    mutant_id: str
    line: int
    operator: str
    description: str
    source: str


@dataclass(frozen=True)
class MutantResult:
    """Outcome of running focused unit tests against one mutant."""

    mutant_id: str
    line: int
    operator: str
    description: str
    outcome: Outcome
    exit_code: int | None
    detail: str = ""


@dataclass(frozen=True)
class ModuleReport:
    """Aggregated mutation check results for a single module."""

    module_name: str
    relative_path: str
    test_files: tuple[str, ...]
    killed: int
    survived: int
    timeout: int
    total: int
    scored_total: int
    score_pct: float
    results: tuple[MutantResult, ...]


@dataclass(frozen=True)
class MutationSummary:
    """Aggregate mutation check summary across all selected targets."""

    min_score: float
    max_mutants_per_file: int
    timeout_policy: str
    killed: int
    survived: int
    timeout: int
    total: int
    scored_total: int
    score_pct: float
    passed: bool
    modules: tuple[ModuleReport, ...]
    max_timeout_ratio: float = DEFAULT_MAX_TIMEOUT_RATIO
    timeout_ratio: float = 0.0
    timeout_limit_exceeded: bool = False


def _is_type_checking_expr(expr: ast.expr) -> bool:
    if isinstance(expr, ast.Name) and expr.id == "TYPE_CHECKING":
        return True
    return isinstance(expr, ast.Attribute) and expr.attr == "TYPE_CHECKING"


def _root_name(expr: ast.expr) -> str | None:
    current = expr
    while isinstance(current, ast.Attribute):
        current = current.value
    if isinstance(current, ast.Name):
        return current.id
    return None


def _is_logger_call(node: ast.AST) -> bool:
    if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
        return False
    return _root_name(node.func.value) in LOGGER_ROOT_NAMES


def _is_non_numeric_constant(node: ast.expr) -> bool:
    return isinstance(node, ast.Constant) and isinstance(node.value, (str, bytes, bool, type(None)))


def _is_numeric_boundary_int(node: ast.expr) -> bool:
    return isinstance(node, ast.Constant) and isinstance(node.value, int) and not isinstance(node.value, bool)


def _docstring_expr_ids(tree: ast.Module) -> set[int]:
    ids: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            if node.body and isinstance(node.body[0], ast.Expr):
                val = node.body[0].value
                if isinstance(val, ast.Constant) and isinstance(val.value, str):
                    ids.add(id(node.body[0]))
    return ids


def _index_nodes(tree: ast.AST) -> list[ast.AST]:
    """Return AST nodes in deterministic pre-order."""
    nodes: list[ast.AST] = []
    stack: list[ast.AST] = [tree]
    while stack:
        current = stack.pop()
        nodes.append(current)
        children = list(ast.iter_child_nodes(current))
        stack.extend(reversed(children))
    return nodes


class _SiteCollector:
    """Walks an AST with explicit skip context to discover mutation sites."""

    def __init__(self, tree: ast.Module) -> None:
        self._docstring_ids = _docstring_expr_ids(tree)
        self._order_map = {id(node): idx for idx, node in enumerate(_index_nodes(tree))}
        self.sites: list[_MutationSite] = []

    def _add(
        self,
        node: ast.AST,
        *,
        operator: str,
        description: str,
        op_index: int | None = None,
    ) -> None:
        self.sites.append(
            _MutationSite(
                node_order=self._order_map[id(node)],
                op_index=op_index,
                line=int(getattr(node, "lineno", 0)),
                operator=operator,
                description=description,
            )
        )

    def collect(self, node: ast.AST, *, in_bool_ctx: bool = False) -> None:
        if id(node) in self._docstring_ids or _is_logger_call(node):
            return
        if isinstance(node, ast.If) and _is_type_checking_expr(node.test):
            return
        if self._visit_special(node, in_bool_ctx=in_bool_ctx):
            return
        self._record_expression_sites(node, in_bool_ctx=in_bool_ctx)
        for child in ast.iter_child_nodes(node):
            self.collect(child, in_bool_ctx=in_bool_ctx)

    def _visit_special(self, node: ast.AST, *, in_bool_ctx: bool) -> bool:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            self._visit_function(node)
            return True
        if isinstance(node, (ast.If, ast.While)):
            self._visit_branch(node)
            return True
        if isinstance(node, ast.IfExp):
            self._visit_ifexp(node, in_bool_ctx=in_bool_ctx)
            return True
        if isinstance(node, ast.Call):
            self._visit_call(node)
            return True
        if isinstance(node, ast.AnnAssign):
            self._collect_optional(node.value, in_bool_ctx=False)
            return True
        if isinstance(node, ast.Return):
            self._collect_optional(node.value, in_bool_ctx=True)
            return True
        return False

    def _collect_optional(self, node: ast.AST | None, *, in_bool_ctx: bool) -> None:
        if node is not None:
            self.collect(node, in_bool_ctx=in_bool_ctx)

    def _visit_branch(self, node: ast.If | ast.While) -> None:
        self.collect(node.test, in_bool_ctx=True)
        for stmt in (*node.body, *node.orelse):
            self.collect(stmt, in_bool_ctx=False)

    def _visit_ifexp(self, node: ast.IfExp, *, in_bool_ctx: bool) -> None:
        self.collect(node.test, in_bool_ctx=True)
        self.collect(node.body, in_bool_ctx=in_bool_ctx)
        self.collect(node.orelse, in_bool_ctx=in_bool_ctx)

    def _visit_call(self, node: ast.Call) -> None:
        self.collect(node.func, in_bool_ctx=False)
        for arg in node.args:
            self.collect(arg, in_bool_ctx=False)
        for kw in node.keywords:
            self.collect(kw.value, in_bool_ctx=False)

    def _visit_function(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        for decorator in node.decorator_list:
            self.collect(decorator, in_bool_ctx=False)
        for default in (*node.args.defaults, *node.args.kw_defaults):
            if default is not None:
                self.collect(default, in_bool_ctx=False)
        for stmt in node.body:
            self.collect(stmt, in_bool_ctx=False)

    def _record_expression_sites(self, node: ast.AST, *, in_bool_ctx: bool) -> None:
        if isinstance(node, ast.Compare):
            for idx, op in enumerate(node.ops):
                spec = _COMPARE_OP_SWAPS.get(type(op))
                if spec is not None:
                    self._add(node, op_index=idx, operator=spec[1], description=spec[2])
            for idx, comp in enumerate(node.comparators):
                if _is_numeric_boundary_int(comp):
                    assert isinstance(comp, ast.Constant) and isinstance(comp.value, int)
                    self._add(
                        node,
                        op_index=idx,
                        operator="boundary_int_inc",
                        description=f"{comp.value} -> {comp.value + 1}",
                    )
        elif isinstance(node, ast.BinOp):
            arith_spec = _ARITH_OP_SWAPS.get(type(node.op))
            if (
                arith_spec is not None
                and not _is_non_numeric_constant(node.left)
                and not _is_non_numeric_constant(node.right)
            ):
                self._add(node, operator=arith_spec[1], description=arith_spec[2])
        elif isinstance(node, ast.BoolOp):
            if isinstance(node.op, ast.And):
                self._add(node, operator="bool_and_or", description="and -> or")
            elif isinstance(node.op, ast.Or):
                self._add(node, operator="bool_or_and", description="or -> and")
        elif isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
            self._add(node, operator="remove_not", description="not x -> x")
        elif in_bool_ctx and isinstance(node, ast.Constant) and isinstance(node.value, bool):
            target = not node.value
            self._add(
                node,
                operator="flip_bool",
                description=f"{node.value} -> {target}",
            )


def _select_sites(sites: list[_MutationSite], max_mutants: int) -> list[_MutationSite]:
    if max_mutants <= 0 or not sites:
        return []
    ordered = sorted(sites, key=lambda s: (s.line, s.node_order, s.op_index or -1, s.operator))
    if len(ordered) <= max_mutants:
        return ordered
    return [ordered[(idx * len(ordered)) // max_mutants] for idx in range(max_mutants)]


def _replace_child(parent: ast.AST, target: ast.AST, replacement: ast.AST) -> bool:
    for field_name, value in ast.iter_fields(parent):
        if value is target:
            setattr(parent, field_name, replacement)
            return True
        if isinstance(value, list):
            for idx, item in enumerate(value):
                if item is target:
                    value[idx] = replacement
                    return True
    return False


def _apply_remove_not(tree: ast.AST, target: ast.UnaryOp) -> bool:
    for parent in ast.walk(tree):
        if _replace_child(parent, target, target.operand):
            return True
    return False


def _mutate_node(tree: ast.AST, node: ast.AST, site: _MutationSite) -> bool:
    if isinstance(node, ast.Compare) and site.op_index is not None:
        if site.operator == "boundary_int_inc":
            comp = node.comparators[site.op_index]
            if _is_numeric_boundary_int(comp):
                assert isinstance(comp, ast.Constant) and isinstance(comp.value, int)
                comp.value = comp.value + 1
                return True
            return False
        swap = _COMPARE_OP_SWAPS.get(type(node.ops[site.op_index]))
        if swap is None:
            return False
        node.ops[site.op_index] = swap[0]()
        return True
    if isinstance(node, ast.BinOp):
        arith_swap = _ARITH_OP_SWAPS.get(type(node.op))
        if arith_swap is None:
            return False
        node.op = arith_swap[0]()
        return True
    if isinstance(node, ast.BoolOp):
        node.op = ast.Or() if isinstance(node.op, ast.And) else ast.And()
        return True
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
        return _apply_remove_not(tree, node)
    if isinstance(node, ast.Constant) and isinstance(node.value, bool):
        node.value = not node.value
        return True
    return False


def generate_mutants(source: str, max_mutants: int = DEFAULT_MAX_MUTANTS_PER_FILE) -> list[MutantSpec]:
    """Generate deterministic AST mutants for guard, arithmetic, and boundary expressions."""
    if max_mutants <= 0:
        return []
    tree = ast.parse(source)
    collector = _SiteCollector(tree)
    collector.collect(tree, in_bool_ctx=False)
    selected = _select_sites(collector.sites, max_mutants)
    mutants: list[MutantSpec] = []
    for idx, site in enumerate(selected, start=1):
        mutated_tree = copy.deepcopy(tree)
        indexed = _index_nodes(mutated_tree)
        if not _mutate_node(mutated_tree, indexed[site.node_order], site):
            continue
        ast.fix_missing_locations(mutated_tree)
        mutated_source = ast.unparse(mutated_tree) + "\n"
        mutants.append(
            MutantSpec(
                mutant_id=f"M{idx:03d}-L{site.line}-{site.operator}",
                line=site.line,
                operator=site.operator,
                description=site.description,
                source=mutated_source,
            )
        )
    return mutants


def build_sitecustomize_source(target_module_name: str, mutant_file: Path) -> str:
    """Return ``sitecustomize.py`` redirecting only ``target_module_name`` (and qualified aliases)."""
    return (
        "from __future__ import annotations\n"
        "import importlib.abc\n"
        "import importlib.util\n"
        "import sys\n"
        f"_TARGET_MODULE = {target_module_name!r}\n"
        f"_TARGET_SUFFIX = '.' + _TARGET_MODULE\n"
        f"_MUTANT_FILE = {str(mutant_file.resolve())!r}\n"
        "class _SingleModuleMutantFinder(importlib.abc.MetaPathFinder):\n"
        "    def find_spec(self, fullname, path, target=None):\n"
        "        if fullname != _TARGET_MODULE and not fullname.endswith(_TARGET_SUFFIX):\n"
        "            return None\n"
        "        return importlib.util.spec_from_file_location(fullname, _MUTANT_FILE)\n"
        "sys.meta_path.insert(0, _SingleModuleMutantFinder())\n"
    )


def write_isolated_mutant_env(
    temp_dir: Path,
    target_module_name: str,
    mutated_source: str,
) -> Path:
    """Write mutant source and ``sitecustomize.py`` inside ``temp_dir``."""
    mutant_path = temp_dir / "_mutant_target.py"
    mutant_path.write_text(mutated_source, encoding="utf-8")
    sitecustomize_path = temp_dir / "sitecustomize.py"
    sitecustomize_path.write_text(
        build_sitecustomize_source(target_module_name, mutant_path),
        encoding="utf-8",
    )
    return mutant_path


def _build_subprocess_env(temp_dir: Path) -> dict[str, str]:
    env = dict(os.environ)
    existing = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = f"{temp_dir}{os.pathsep}{existing}" if existing else str(temp_dir)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


def classify_exit(returncode: int | None, *, timed_out: bool) -> Outcome:
    """Classify a pytest mutant execution exit state."""
    if timed_out:
        return "timeout"
    if returncode == 0:
        return "survived"
    return "killed"


def compute_score_pct(killed: int, survived: int) -> float:
    """Compute kill rate percentage excluding timed-out runs."""
    scored = killed + survived
    if scored <= 0:
        return 0.0
    return round((killed / scored) * 100.0, 1)


def _extract_failure_detail(stdout: str, stderr: str) -> str:
    combined = (stdout or stderr).strip().splitlines()
    return combined[-1][:180] if combined else ""


def run_mutant(
    target: MutationTarget,
    mutant: MutantSpec,
    *,
    repo_root: Path = REPO_ROOT,
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
) -> MutantResult:
    """Run focused pytest files against one isolated mutant without editing the repo."""
    cmd = [
        sys.executable,
        "-m",
        "pytest",
        *target.test_files,
        "-x",
        "-q",
        "--no-cov",
        "-o",
        "addopts=",
    ]
    with tempfile.TemporaryDirectory(prefix="thefactory_mut_") as tmp:
        temp_dir = Path(tmp)
        write_isolated_mutant_env(temp_dir, target.module_name, mutant.source)
        env = _build_subprocess_env(temp_dir)
        try:
            proc = subprocess.run(
                cmd,
                cwd=str(repo_root),
                env=env,
                shell=False,
                capture_output=True,
                text=True,
                timeout=timeout_seconds,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return MutantResult(
                mutant_id=mutant.mutant_id,
                line=mutant.line,
                operator=mutant.operator,
                description=mutant.description,
                outcome=classify_exit(None, timed_out=True),
                exit_code=None,
                detail=f"timed out after {timeout_seconds:.1f}s",
            )
    outcome = classify_exit(proc.returncode, timed_out=False)
    detail = "" if outcome == "survived" else _extract_failure_detail(proc.stdout, proc.stderr)
    return MutantResult(
        mutant_id=mutant.mutant_id,
        line=mutant.line,
        operator=mutant.operator,
        description=mutant.description,
        outcome=outcome,
        exit_code=proc.returncode,
        detail=detail,
    )


def _summarize_module(target: MutationTarget, results: list[MutantResult]) -> ModuleReport:
    killed = sum(1 for r in results if r.outcome == "killed")
    survived = sum(1 for r in results if r.outcome == "survived")
    timeout = sum(1 for r in results if r.outcome == "timeout")
    scored_total = killed + survived
    return ModuleReport(
        module_name=target.module_name,
        relative_path=target.relative_path,
        test_files=target.test_files,
        killed=killed,
        survived=survived,
        timeout=timeout,
        total=len(results),
        scored_total=scored_total,
        score_pct=compute_score_pct(killed, survived),
        results=tuple(results),
    )


def summarize_results(
    module_reports: list[ModuleReport],
    *,
    min_score: float,
    max_mutants_per_file: int,
    max_timeout_ratio: float = DEFAULT_MAX_TIMEOUT_RATIO,
) -> MutationSummary:
    """Aggregate per-module mutation reports into an overall summary."""
    killed = sum(m.killed for m in module_reports)
    survived = sum(m.survived for m in module_reports)
    timeout = sum(m.timeout for m in module_reports)
    total = sum(m.total for m in module_reports)
    scored_total = killed + survived
    score_pct = compute_score_pct(killed, survived)
    timeout_ratio = round(timeout / total, 4) if total > 0 else 0.0
    timeout_limit_exceeded = total > 0 and (timeout / total) > max_timeout_ratio
    passed = (
        total > 0
        and scored_total > 0
        and score_pct >= min_score
        and not timeout_limit_exceeded
    )
    return MutationSummary(
        min_score=min_score,
        max_mutants_per_file=max_mutants_per_file,
        timeout_policy="excluded_from_denominator",
        killed=killed,
        survived=survived,
        timeout=timeout,
        total=total,
        scored_total=scored_total,
        score_pct=score_pct,
        passed=passed,
        modules=tuple(module_reports),
        max_timeout_ratio=max_timeout_ratio,
        timeout_ratio=timeout_ratio,
        timeout_limit_exceeded=timeout_limit_exceeded,
    )


def filter_targets(
    targets: tuple[MutationTarget, ...],
    filters: list[str] | None,
) -> list[MutationTarget]:
    """Filter targets by repeatable case-insensitive substring match."""
    if not filters:
        return list(targets)
    needles = [f.lower() for f in filters if f]
    if not needles:
        return list(targets)
    return [
        t
        for t in targets
        if any(
            needle in t.module_name.lower() or needle in t.relative_path.lower()
            for needle in needles
        )
    ]


def format_text_report(summary: MutationSummary) -> str:
    """Render a concise human-readable summary of mutation check scores."""
    lines = ["Mutation Check Summary (timeouts excluded from score_pct denominator):"]
    for mod in summary.modules:
        suffix = f" (timeouts={mod.timeout}, total={mod.total})" if mod.timeout else ""
        lines.append(
            f"  {mod.relative_path}: {mod.killed}/{mod.scored_total} = {mod.score_pct:.1f}%{suffix}"
        )
        for res in mod.results:
            if res.outcome != "killed":
                lines.append(
                    f"    [{res.outcome}] {res.mutant_id} line {res.line}: {res.description}"
                )
    agg_suffix = f" (timeouts={summary.timeout}, total={summary.total})" if summary.timeout else ""
    status = "PASS" if summary.passed else "FAIL"
    if summary.timeout_limit_exceeded:
        agg_suffix += (
            f" [TIMEOUT_LIMIT_EXCEEDED: {summary.timeout_ratio:.1%} > "
            f"{summary.max_timeout_ratio:.1%}]"
        )
    lines.append(
        f"Aggregate: {summary.killed}/{summary.scored_total} = {summary.score_pct:.1f}%"
        f"{agg_suffix} [min={summary.min_score:.1f}%] -> {status}"
    )
    return "\n".join(lines)


def build_json_report(summary: MutationSummary) -> str:
    """Serialize ``MutationSummary`` as deterministic indented JSON."""
    return json.dumps(asdict(summary), indent=2, sort_keys=False)


def run_mutation_suite(
    targets: list[MutationTarget],
    *,
    repo_root: Path = REPO_ROOT,
    min_score: float = DEFAULT_MIN_SCORE,
    max_mutants_per_file: int = DEFAULT_MAX_MUTANTS_PER_FILE,
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
    max_timeout_ratio: float = DEFAULT_MAX_TIMEOUT_RATIO,
) -> MutationSummary:
    """Run mutation checks across ``targets`` and return the aggregate summary."""
    module_reports: list[ModuleReport] = []
    for target in targets:
        source_path = repo_root / target.relative_path
        source = source_path.read_text(encoding="utf-8")
        mutants = generate_mutants(source, max_mutants=max_mutants_per_file)
        results = [
            run_mutant(target, mutant, repo_root=repo_root, timeout_seconds=timeout_seconds)
            for mutant in mutants
        ]
        module_reports.append(_summarize_module(target, results))
    return summarize_results(
        module_reports,
        min_score=min_score,
        max_mutants_per_file=max_mutants_per_file,
        max_timeout_ratio=max_timeout_ratio,
    )


def build_parser() -> argparse.ArgumentParser:
    """Build the CLI argument parser."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--min-score",
        type=float,
        default=DEFAULT_MIN_SCORE,
        help="Minimum aggregate mutation kill rate percentage required to exit 0.",
    )
    parser.add_argument(
        "--max-mutants-per-file",
        type=int,
        default=DEFAULT_MAX_MUTANTS_PER_FILE,
        help="Maximum number of deterministically sampled mutants per target module.",
    )
    parser.add_argument(
        "--target",
        action="append",
        dest="targets",
        default=None,
        help="Optional substring filter on module name or file path (repeatable).",
    )
    parser.add_argument(
        "--timeout-seconds",
        type=float,
        default=DEFAULT_TIMEOUT_SECONDS,
        help="Per-mutant pytest execution timeout in seconds.",
    )
    parser.add_argument(
        "--max-timeout-ratio",
        type=float,
        default=DEFAULT_MAX_TIMEOUT_RATIO,
        help="Maximum fraction of timed-out mutants allowed before failing the gate (default 0.25).",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit structured JSON report instead of concise text summary.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Optional path to write the rendered report output.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint returning 0 iff aggregate score meets ``--min-score`` and timeout ratio."""
    args = build_parser().parse_args(argv)
    selected_targets = filter_targets(DEFAULT_TARGETS, args.targets)
    summary = run_mutation_suite(
        selected_targets,
        repo_root=REPO_ROOT,
        min_score=args.min_score,
        max_mutants_per_file=args.max_mutants_per_file,
        timeout_seconds=args.timeout_seconds,
        max_timeout_ratio=args.max_timeout_ratio,
    )
    rendered = build_json_report(summary) if args.json else format_text_report(summary)
    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered + "\n", encoding="utf-8")
    print(rendered)
    return 0 if summary.passed else 1


if __name__ == "__main__":
    raise SystemExit(main())

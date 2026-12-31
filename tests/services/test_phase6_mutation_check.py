"""Unit tests for the stdlib Phase 6 mutation check runner."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

from scripts import run_mutation_check as mc


def test_default_targets_exist_and_have_focused_tests() -> None:
    # v3.0.0: 10 security-critical targets; v3.1.0 Phase 5: +4 (nightshift_budget, workspace_git_worktree, merge_queue, local_artifact_store).
    assert len(mc.DEFAULT_TARGETS) == 14
    assert len({target.relative_path for target in mc.DEFAULT_TARGETS}) == 14
    for target in mc.DEFAULT_TARGETS:
        assert (mc.REPO_ROOT / target.relative_path).is_file(), target.relative_path
        assert target.test_files
        for test_file in target.test_files:
            assert (mc.REPO_ROOT / test_file).is_file(), test_file


def test_generate_mutants_covers_all_operators_and_is_deterministic() -> None:
    source = (
        "def check(a, b, items):\n"
        "    if a == b and a <= 10 and b >= 0 and a is None and a in items:\n"
        "        return True\n"
        "    if a != b or a < 10 or b > 0 or a is not None or a not in items:\n"
        "        return False\n"
        "    if not a:\n"
        "        return False if b else True\n"
        "    return False\n"
    )
    first = mc.generate_mutants(source, max_mutants=50)
    second = mc.generate_mutants(source, max_mutants=50)
    assert first == second

    operators = {m.operator for m in first}
    assert {
        "cmp_eq_neq",
        "cmp_neq_eq",
        "cmp_lte_lt",
        "cmp_lt_lte",
        "cmp_gte_gt",
        "cmp_gt_gte",
        "cmp_is_isnot",
        "cmp_isnot_is",
        "cmp_in_notin",
        "cmp_notin_in",
        "bool_and_or",
        "bool_or_and",
        "remove_not",
        "flip_bool",
    }.issubset(operators)
    assert mc.generate_mutants(source, max_mutants=0) == []


def test_generate_mutants_skips_docstrings_annotations_type_checking_and_loggers() -> None:
    source = (
        '"""Module docstring with a == b."""\n'
        "from __future__ import annotations\n"
        "import logging\n"
        "from typing import TYPE_CHECKING\n"
        "LOGGER = logging.getLogger(__name__)\n"
        "logger = logging.getLogger('alt')\n"
        "if TYPE_CHECKING:\n"
        "    x: bool = (1 == 2) and True\n"
        "def fn(flag: bool = True) -> bool:\n"
        '    """Docstring 1 <= 2 and not x."""\n'
        "    local: bool = 3 == 4\n"
        "    LOGGER.warning('x=%s', 5 == 6 or True)\n"
        "    logger.debug('y=%s', 7 != 8 and False)\n"
        "    if flag:\n"
        "        return True\n"
        "    return False\n"
    )
    mutants = mc.generate_mutants(source, max_mutants=50)
    lines = {m.line for m in mutants}
    # Docstrings (1, 10), TYPE_CHECKING (7, 8), default kw/arg (9), logger calls (12, 13) skipped.
    assert 1 not in lines
    assert 7 not in lines
    assert 8 not in lines
    assert 9 not in lines
    assert 10 not in lines
    assert 12 not in lines
    assert 13 not in lines
    # Real logic lines remain mutated.
    assert 11 in lines
    assert 15 in lines
    assert 16 in lines


def test_sitecustomize_redirects_only_target_and_preserves_sibling_relative_imports(
    tmp_path: Path,
) -> None:
    pkg_dir = tmp_path / "fakepkg"
    pkg_dir.mkdir()
    (pkg_dir / "__init__.py").write_text("", encoding="utf-8")
    (pkg_dir / "sibling.py").write_text("VALUE = 40\n", encoding="utf-8")
    (pkg_dir / "target.py").write_text(
        "from .sibling import VALUE\n"
        "def compute() -> int:\n"
        "    return VALUE + 2\n",
        encoding="utf-8",
    )

    mut_dir = tmp_path / "mut_env"
    mut_dir.mkdir()
    mc.write_isolated_mutant_env(
        mut_dir,
        "fakepkg.target",
        "from .sibling import VALUE\ndef compute() -> int:\n    return VALUE + 99\n",
    )

    env = dict(os.environ)
    env["PYTHONPATH"] = f"{mut_dir}{os.pathsep}{tmp_path}"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    probe = (
        "import fakepkg.sibling as s, fakepkg.target as t; "
        "assert s.VALUE == 40; "
        "assert t.compute() == 139; "
        "print('OK')"
    )
    proc = subprocess.run(
        [sys.executable, "-c", probe],
        env=env,
        shell=False,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.strip() == "OK"
    # Original file untouched.
    assert "VALUE + 2" in (pkg_dir / "target.py").read_text(encoding="utf-8")


def test_classify_exit_and_run_mutant_outcomes(tmp_path: Path) -> None:
    assert mc.classify_exit(0, timed_out=False) == "survived"
    assert mc.classify_exit(1, timed_out=False) == "killed"
    assert mc.classify_exit(None, timed_out=True) == "timeout"
    assert mc.compute_score_pct(0, 0) == 0.0
    assert mc.compute_score_pct(4, 1) == 80.0

    target = mc.MutationTarget("pkg.mod", "pkg/mod.py", ("tests/test_x.py",))
    mutant = mc.MutantSpec("M001-L1-eq", 1, "cmp_eq_neq", "== -> !=", "x = 1\n")

    with patch.object(
        mc.subprocess,
        "run",
        return_value=subprocess.CompletedProcess(["pytest"], 1, stdout="1 failed\n", stderr=""),
    ):
        res_killed = mc.run_mutant(target, mutant, repo_root=tmp_path)
    assert res_killed.outcome == "killed"
    assert res_killed.exit_code == 1
    assert "1 failed" in res_killed.detail

    with patch.object(
        mc.subprocess,
        "run",
        return_value=subprocess.CompletedProcess(["pytest"], 0, stdout="1 passed\n", stderr=""),
    ):
        res_survived = mc.run_mutant(target, mutant, repo_root=tmp_path)
    assert res_survived.outcome == "survived"
    assert res_survived.exit_code == 0

    with patch.object(
        mc.subprocess,
        "run",
        side_effect=subprocess.TimeoutExpired(cmd=["pytest"], timeout=1.0),
    ):
        res_timeout = mc.run_mutant(target, mutant, repo_root=tmp_path, timeout_seconds=1.0)
    assert res_timeout.outcome == "timeout"
    assert res_timeout.exit_code is None


def test_cli_min_score_exit_codes_json_and_output(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    report_pass = mc.ModuleReport(
        module_name="m.a",
        relative_path="m/a.py",
        test_files=("tests/t.py",),
        killed=4,
        survived=1,
        timeout=1,
        total=6,
        scored_total=5,
        score_pct=80.0,
        results=(
            mc.MutantResult("M001", 2, "cmp_eq_neq", "== -> !=", "survived", 0),
            mc.MutantResult("M002", 4, "remove_not", "not x -> x", "timeout", None),
        ),
    )
    summary_pass = mc.summarize_results([report_pass], min_score=80.0, max_mutants_per_file=6)
    out_file = tmp_path / "mutation-report.json"

    with patch.object(mc, "run_mutation_suite", return_value=summary_pass):
        code = mc.main(["--min-score", "80", "--json", "--output", str(out_file)])
    assert code == 0
    stdout = capsys.readouterr().out
    payload = json.loads(stdout)
    assert payload["passed"] is True
    assert payload["score_pct"] == 80.0
    assert payload["timeout"] == 1
    assert payload["timeout_policy"] == "excluded_from_denominator"
    assert json.loads(out_file.read_text(encoding="utf-8")) == payload

    summary_fail = mc.summarize_results([report_pass], min_score=85.0, max_mutants_per_file=6)
    with patch.object(mc, "run_mutation_suite", return_value=summary_fail):
        fail_code = mc.main(["--min-score", "85"])
    assert fail_code == 1
    text = capsys.readouterr().out
    assert "FAIL" in text
    assert "[survived] M001" in text
    assert "[timeout] M002" in text

    # Empty targets / zero scored mutants must fail even when min_score is 0.
    empty_summary = mc.summarize_results([], min_score=0.0, max_mutants_per_file=6)
    assert empty_summary.passed is False
    assert mc.filter_targets(mc.DEFAULT_TARGETS, ["pagination"])[0].module_name == "shared_runtime.pagination"

#!/usr/bin/env python3
"""Prove each vendored test-runner image can tell a correct artifact from a broken one.

For every image in deploy/sandbox-images this runs a tiny artifact and its
generated-style tests through the *real* hardened sandbox
(`sandbox_exec.run_in_sandbox`: read-only workspace, --network=none,
--cap-drop=ALL) twice -- once correct, once with an off-by-one bug -- and
requires exit 0 for the first and a non-zero exit for the second.

A runner that passes both, or fails both, is not a test runner. This is the
check that would have caught every defect found while building these images:
a CRLF shebang (exit 127 for both), vitest not collecting test_*.ts (exit 1 for
both), and a vite cache write into the read-only vendored node_modules.

Usage:  python scripts/verify_sandbox_images.py [case ...]
Needs a Docker daemon and the images built (`make sandbox-images`).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "services" / "orchestrator"))

from orchestrator.sandbox_exec import run_in_sandbox, workspace_root  # noqa: E402


@dataclass(frozen=True)
class Case:
    image: str
    artifact: tuple[str, str]
    tests: tuple[str, str]
    bug: tuple[str, str]


CASES: dict[str, Case] = {
    "python-pytest": Case(
        image="thefactory/sandbox-test-python:1",
        artifact=("adder.py", "def add(a, b):\n    return a + b\n"),
        tests=(
            "test_adder.py",
            "import pytest\nimport adder\n\n\ndef test_add():\n    assert adder.add(2, 3) == 5\n",
        ),
        bug=("return a + b", "return a + b + 1"),
    ),
    "python-unittest": Case(
        image="thefactory/sandbox-test-python:1",
        artifact=("adder.py", "def add(a, b):\n    return a + b\n"),
        tests=(
            "test_adder.py",
            "import unittest\nimport adder\n\n\nclass T(unittest.TestCase):\n"
            "    def test_add(self):\n        self.assertEqual(adder.add(2, 3), 5)\n",
        ),
        bug=("return a + b", "return a + b + 1"),
    ),
    "java": Case(
        image="thefactory/sandbox-test-java:1",
        artifact=(
            "Main.java",
            "public class Main {\n"
            "  public static int add(int a, int b) { return a + b; }\n"
            "  public static void main(String[] args) { System.out.println(add(2, 3)); }\n"
            "}\n",
        ),
        tests=(
            "test_Main.java",
            "import org.junit.jupiter.api.Test;\n"
            "import static org.junit.jupiter.api.Assertions.assertEquals;\n\n"
            "public class MainTest {\n"
            "  @Test\n  void addsTwoNumbers() { assertEquals(5, Main.add(2, 3)); }\n}\n",
        ),
        bug=("return a + b;", "return a + b + 1;"),
    ),
    "kotlin": Case(
        image="thefactory/sandbox-test-kotlin:1",
        artifact=("main.kt", "fun add(a: Int, b: Int): Int = a + b\n\nfun main() { println(add(2, 3)) }\n"),
        tests=(
            "test_main.kt",
            "import kotlin.test.Test\nimport kotlin.test.assertEquals\n\n"
            "class MainTest {\n    @Test\n    fun addsTwoNumbers() { assertEquals(5, add(2, 3)) }\n}\n",
        ),
        bug=("= a + b", "= a + b + 1"),
    ),
    "scala": Case(
        image="thefactory/sandbox-test-scala:1",
        artifact=(
            "Main.scala",
            "object Main {\n  def add(a: Int, b: Int): Int = a + b\n"
            "  def main(args: Array[String]): Unit = println(add(2, 3))\n}\n",
        ),
        tests=(
            "test_Main.scala",
            "import org.scalatest.funsuite.AnyFunSuite\n\n"
            'class MainSuite extends AnyFunSuite {\n  test("adds") { assert(Main.add(2, 3) == 5) }\n}\n',
        ),
        bug=("= a + b", "= a + b + 1"),
    ),
    "php": Case(
        image="thefactory/sandbox-test-php:1",
        artifact=("calc.php", "<?php\nfunction add(int $a, int $b): int { return $a + $b; }\n"),
        tests=(
            "test_calc.php",
            "<?php\nuse PHPUnit\\Framework\\TestCase;\nrequire_once __DIR__ . '/calc.php';\n\n"
            "final class CalcTest extends TestCase\n{\n"
            "    public function testAdd(): void\n    {\n        $this->assertSame(5, add(2, 3));\n    }\n}\n",
        ),
        bug=("return $a + $b;", "return $a + $b + 1;"),
    ),
    "r": Case(
        image="thefactory/sandbox-test-r:1",
        artifact=("calc.R", "add <- function(a, b) a + b\n"),
        tests=(
            "test_calc.R",
            "library(testthat)\nsource('calc.R')\n\ntest_that('adds', { expect_equal(add(2, 3), 5) })\n",
        ),
        bug=("a + b", "a + b + 1"),
    ),
    "csharp": Case(
        image="thefactory/sandbox-csharp:1",
        artifact=(
            "Calc.cs",
            "public static class Calc\n{\n    public static int Add(int a, int b) => a + b;\n}\n\n"
            "public static class Program\n{\n    public static void Main(string[] args) =>\n"
            "        System.Console.WriteLine(Calc.Add(2, 3));\n}\n",
        ),
        tests=(
            "test_Calc.cs",
            "using Xunit;\n\npublic class CalcTests\n{\n"
            "    [Fact]\n    public void Adds() => Assert.Equal(5, Calc.Add(2, 3));\n}\n",
        ),
        bug=("=> a + b;", "=> a + b + 1;"),
    ),
    "typescript-vitest": Case(
        image="thefactory/sandbox-test-node:1",
        artifact=("calc.ts", "export function add(a: number, b: number): number {\n  return a + b;\n}\n"),
        tests=(
            "test_calc.ts",
            "import { describe, it, expect } from 'vitest';\nimport { add } from './calc';\n\n"
            "describe('add', () => {\n  it('adds', () => { expect(add(2, 3)).toBe(5); });\n});\n",
        ),
        bug=("return a + b;", "return a + b + 1;"),
    ),
    "javascript-node-test": Case(
        image="thefactory/sandbox-test-node:1",
        artifact=("calc.js", "function add(a, b) { return a + b; }\nmodule.exports = { add };\n"),
        tests=(
            "test_calc.js",
            "const test = require('node:test');\nconst assert = require('node:assert');\n"
            "const { add } = require('./calc');\n\n"
            "test('adds', () => { assert.strictEqual(add(2, 3), 5); });\n",
        ),
        bug=("return a + b;", "return a + b + 1;"),
    ),
    "zig": Case(
        image="thefactory/sandbox-zig:1",
        artifact=(
            "calc.zig",
            "pub fn add(a: i64, b: i64) i64 { return a + b; }\n",
        ),
        tests=(
            "test_calc.zig",
            'const std = @import("std");\nconst calc = @import("calc.zig");\n\n'
            'test "adds" { try std.testing.expectEqual(@as(i64, 5), calc.add(2, 3)); }\n',
        ),
        bug=("return a + b;", "return a + b + 1;"),
    ),
    "mathematica": Case(
        image="thefactory/sandbox-mathematica:1",
        artifact=("calc.wl", "addNums[a_, b_] := a + b\n"),
        tests=(
            "test_calc.wls",
            'Get["/workspace/calc.wl"];\n'
            'If[addNums[2, 3] =!= 5, WriteString["stderr", "FAIL\\n"]; Exit[1]];\n'
            'Exit[0];\n',
        ),
        bug=("a + b", "a + b + 1"),
    ),
    "go": Case(
        image="thefactory/sandbox-test-go:1",
        artifact=(
            "main.go",
            "package main\n\nimport \"fmt\"\n\nfunc Add(a, b int) int { return a + b }\n"
            "func main() { fmt.Println(Add(2, 3)) }\n",
        ),
        tests=(
            "main_test.go",
            "package main\n\nimport \"testing\"\n\n"
            "func TestAdd(t *testing.T) {\n\tif Add(2, 3) != 5 { t.Fatalf(\"want 5\") }\n}\n",
        ),
        bug=("return a + b", "return a + b + 1"),
    ),
}


REPLAY_CASE = "workflow-replay"
REPLAY_IMAGE = "thefactory/sandbox-browser:1"
ALL_CASES = (*CASES, REPLAY_CASE)


async def _exit_code(case: Case, *, broken: bool) -> tuple[int, str]:
    name, code = case.artifact
    if broken:
        assert case.bug[0] in code, f"bug marker missing for {case.image}"
        code = code.replace(*case.bug)
    test_name, test_code = case.tests
    with tempfile.TemporaryDirectory(prefix="hgr-imgcheck-", dir=workspace_root()) as tmp:
        await asyncio.to_thread(Path(tmp, name).write_text, code, encoding="utf-8", newline="\n")
        await asyncio.to_thread(
            Path(tmp, test_name).write_text, test_code, encoding="utf-8", newline="\n"
        )
        result = await run_in_sandbox(
            docker_bin="docker",
            workspace_dir=tmp,
            base_image=case.image,
            command=f"/opt/factory/run-tests /workspace/{name} {test_name}",
            timeout_seconds=60,
            memory_mb=512,
        )
    if result.infrastructure_error:
        return -1, result.infrastructure_error
    tail = (result.stdout + result.stderr).strip().splitlines()[-3:]
    return (124 if result.timed_out else result.exit_code), " | ".join(tail)


async def _replay_verdict(*, broken: bool) -> tuple[bool, str]:
    """Replay a saved workflow in the browser image, against a page whose button works or not."""
    label = "Nothing happened" if broken else "Order saved"
    page = (
        "<!doctype html><html><body><button id='b'>Save order</button><p id='out'>Idle</p>"
        "<script>document.getElementById('b').addEventListener('click',()=>{"
        f"document.getElementById('out').textContent='{label}';}});</script></body></html>"
    )
    recording = {
        "steps": [
            {"action": "click", "target": {"role": "button", "label": "Save order"}},
            {"action": "assert_text", "target": {"selector": "#out"}, "expected_text": "Order saved"},
        ]
    }
    with tempfile.TemporaryDirectory(prefix="hgr-replay-", dir=workspace_root()) as tmp:
        await asyncio.to_thread(Path(tmp, "index.html").write_text, page, encoding="utf-8")
        await asyncio.to_thread(
            Path(tmp, "recording.json").write_text, json.dumps(recording), encoding="utf-8"
        )
        result = await run_in_sandbox(
            docker_bin="docker",
            workspace_dir=tmp,
            base_image=REPLAY_IMAGE,
            command="/opt/factory/workflow-replay index.html recording.json",
            timeout_seconds=60,
            memory_mb=512,
        )
    marker = "WORKFLOW_REPLAY_RESULT "
    lines = [ln for ln in result.stdout.splitlines() if ln.startswith(marker)]
    if not lines:
        return False, (result.infrastructure_error or result.stdout + result.stderr)[-300:]
    report = json.loads(lines[-1][len(marker):])
    steps = [step.get("status") for step in report.get("step_results") or []]
    if broken:
        return report["verdict"] == "FAIL" and steps == ["passed", "failed"], lines[-1][:300]
    return report["verdict"] == "PASS" and steps == ["passed", "passed"], lines[-1][:300]


async def _check_replay() -> bool:
    good, good_tail = await _replay_verdict(broken=False)
    bad, bad_tail = await _replay_verdict(broken=True)
    ok = good and bad
    print(f"{'OK  ' if ok else 'FAIL'} {REPLAY_CASE:22} correct={good} broken={bad} {REPLAY_IMAGE}")
    if not ok:
        print(f"      correct: {good_tail}\n      broken:  {bad_tail}")
    return ok


async def _main(selected: list[str]) -> int:
    failures = 0
    for key in selected:
        if key == REPLAY_CASE:
            failures += not await _check_replay()
            continue
        case = CASES[key]
        good, good_tail = await _exit_code(case, broken=False)
        bad, bad_tail = await _exit_code(case, broken=True)
        ok = good == 0 and bad not in (0, -1, 124)
        failures += not ok
        print(f"{'OK  ' if ok else 'FAIL'} {key:22} correct={good:<4} broken={bad:<4} {case.image}")
        if not ok:
            print(f"      correct: {good_tail[:300]}\n      broken:  {bad_tail[:300]}")
    return 1 if failures else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("cases", nargs="*", help=f"subset of: {', '.join(ALL_CASES)}")
    args = parser.parse_args()
    unknown = [c for c in args.cases if c not in ALL_CASES]
    if unknown:
        parser.error(f"unknown case(s) {unknown}; choose from {list(ALL_CASES)}")
    return asyncio.run(_main(args.cases or list(ALL_CASES)))


if __name__ == "__main__":
    raise SystemExit(main())

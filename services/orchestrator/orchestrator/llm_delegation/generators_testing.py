"""Integration test generation, test-failure triage, and contract oracle generators."""

from __future__ import annotations

import json
import logging
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .config import bind_prompt_asset_metadata
from .fallbacks import _fallback_integration_tests
from .text import _clean_code, _clean_text, _string_list

LOGGER = logging.getLogger(__name__)

_VACUOUS_ASSERT_RE = re.compile(
    r"(?i)\b("
    r"assert\s+True\b|"
    r"assert\s+1\s*==\s*1\b|"
    r"expect\(\s*true\s*\)\.toBe\(\s*true\s*\)|"
    r"expect\(\s*true\s*\)\.toBeTruthy\(\s*\)"
    r")"
)
_REAL_ASSERT_RE = re.compile(
    r"("
    r"\bassert\b|\bassertEqual\b|\bassertRaises\b|\bpytest\.raises\b|"
    r"\bexpect\s*\(|\bassert_eq!\b|\bassert_ne!\b|"
    r"\bt\.(?:Error|Errorf|Fatal|Fatalf)\b|\bassertEquals\b|\bAssert\."
    r")"
)

# The framework each language's vendored sandbox runner executes
# (rqca_agent._VENDORED_TEST_RUNTIMES). The Tester was offered
# "pytest|jest|mocha|..." without being told which runner would run its tests;
# Dungeon Chomp's Jest tests all failed under Vitest ("jest is not defined").
_VITEST_GUIDANCE = (
    "vitest — import { describe, it, expect, vi, beforeEach } from 'vitest'; use "
    "vi.fn() / vi.spyOn() / vi.useFakeTimers(), never jest.*. Never let process.exit() "
    "execute unmocked inside a Vitest worker (that crashes the worker fork): import and test "
    "pure functions directly, mock process.exit, or spawn a child process for CLI exit-code "
    "checks. NEVER call vi.spyOn on node:fs (openSync, readFileSync, etc.) or any imported "
    "Node/ESM module namespace — in Vitest ESM mode that throws 'Module namespace is not "
    "configurable'. Test exported pure functions directly or pass input strings/streams without "
    "spying on fs. Never invoke a CLI entrypoint that calls fs.readFileSync(0) synchronously "
    "inside a Vitest test without passing an explicit input string or reader callback (fd 0 can "
    "remain open in containers and time out); if spawning a child process, always pass an "
    "explicit input string or stdio: ['ignore', 'pipe', 'pipe']. Tests that touch the "
    "browser run in a real jsdom DOM (document, window, localStorage, CSSStyleDeclaration "
    "all work): build the page with document.body.innerHTML and use the real DOM — do NOT "
    "hand-write document/window/element stubs. jsdom has no canvas: stub only "
    "HTMLCanvasElement.prototype.getContext with vi.fn() returning the 2D methods your code "
    "calls, and drive requestAnimationFrame with vi.useFakeTimers(). jsdom has already fired "
    "DOMContentLoaded and load before your test evaluates a script, so after evaluating "
    "page scripts dispatch document.dispatchEvent(new Event('DOMContentLoaded', { bubbles: "
    "true })) and window.dispatchEvent(new Event('load')) to start code that waits for them"
)
_RUNNER_TEST_FRAMEWORK: dict[str, str] = {
    "python": "pytest",
    "javascript": _VITEST_GUIDANCE,
    "typescript": _VITEST_GUIDANCE,
    "go": "go test (standard testing package, file ends in _test.go)",
    "ruby": "Minitest (minitest/autorun)",
    "java": "JUnit 5",
    "kotlin": "kotlin.test / JUnit 5",
    "scala": "ScalaTest",
    "php": "PHPUnit",
    "r": "testthat",
    "csharp": "xUnit",
    "c#": "xUnit",
}

# Tester output cap. It was 10,000 chars, which cut Dungeon Chomp's test file
# mid-statement (2026-11-30): vite could not parse it and no test ran. The cap
# stays under text._MAX_CLEAN_INPUT_CHARS, and the prompt asks for less.
_TEST_CODE_MAX_CHARS = 48_000
_TEST_CODE_PROMPT_LIMIT = "40,000"
# How much of the artifact the Tester sees. 8,000 chars showed it the first
# fraction of one file of a multi-file game, so it guessed at the rest.
_TESTER_FILE_MAX_CHARS = 40_000
_TESTER_CODE_BUDGET_CHARS = 120_000
_BUNDLE_HEADER_RE = re.compile(r"^## FILE (.+)$", re.MULTILINE)
_TRIAGE_FAULTS = frozenset({"test", "code", "both"})


def _facade() -> Any:
    from . import generators_artifacts as mod

    return mod


def _has_meaningful_assertions(test_code: str, language: str = "python") -> bool:
    """Return True when test_code contains at least one non-vacuous assertion."""
    _ = language
    if not isinstance(test_code, str) or not test_code.strip():
        return False
    scrubbed = _VACUOUS_ASSERT_RE.sub("", test_code)
    return bool(_REAL_ASSERT_RE.search(scrubbed))


def _required_test_framework(language: str) -> str | None:
    return _RUNNER_TEST_FRAMEWORK.get(str(language or "").strip().lower())


def _tester_code_view(generated_code: str, filename: str) -> tuple[str, list[str]]:
    """Render the artifact for the Tester and list the files the sandbox stages.

    Runtime QC stages a ``## FILE`` bundle flat in the test's working directory:
    the primary section under ``filename``, every other one under its basename
    (rqca_agent._unbundle_source / _execute_in_sandbox), and files in a
    subdirectory also at their bundle path (rqca_agent._bundle_tree_files). The
    Tester is shown the same names so its tests load the files that will
    actually be there.
    """
    text = str(generated_code or "")
    matches = list(_BUNDLE_HEADER_RE.finditer(text))
    if not matches:
        return _clean_code(text, max_length=_TESTER_FILE_MAX_CHARS), [filename]
    sections: list[tuple[str, str]] = []
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        sections.append((match.group(1).strip(), text[match.end() : end].lstrip("\r\n")))
    wanted = Path(filename).name
    primary = next(
        (
            i
            for i, (path, _) in enumerate(sections)
            if wanted in {Path(path).name, path.replace("\\", "_").replace("/", "_")}
        ),
        0,
    )
    staged: list[str] = []
    blocks: list[str] = []
    budget = _TESTER_CODE_BUDGET_CHARS
    for index, (path, body) in enumerate(sections):
        name = filename if index == primary else Path(path).name
        if not name or (index != primary and not body.strip()):
            continue
        staged.append(name)
        if budget <= 0:
            blocks.append(f"## FILE {name} (from {path}) -- omitted, prompt budget spent\n")
            continue
        cleaned = _clean_code(body, max_length=min(_TESTER_FILE_MAX_CHARS, budget))
        budget -= len(cleaned)
        blocks.append(f"## FILE {name} (from {path})\n{cleaned}\n")
    # Subdirectory files are also staged at their bundle path.
    staged.extend(
        path.replace("\\", "/")
        for path, body in sections
        if "/" in path.replace("\\", "/") and body.strip()
    )
    return "\n".join(blocks), staged


def _previous_attempt_block(previous_attempt: dict[str, Any] | None) -> str:
    if not isinstance(previous_attempt, dict) or not previous_attempt:
        return ""
    fault_mode = str(previous_attempt.get("fault_mode") or "test").strip().lower()
    if fault_mode == "both":
        header = (
            "SOME OF YOUR PREVIOUS TESTS FAILED BECAUSE OF TEST BUGS WHILE OTHER FAILURES "
            "EXPOSED REAL ARTIFACT DEFECTS.\n"
            "Fix ONLY the broken test assumptions (such as invalid coordinates, "
            "missing globals, or nonexistent test helpers), and PRESERVE every valid "
            "SOW requirement assertion that is failing due to a real bug in the "
            "artifact so specialist repair can fix the artifact.\n"
        )
    else:
        header = (
            "YOUR PREVIOUS TESTS FAILED BECAUSE OF THE TESTS, NOT THE ARTIFACT.\n"
            "Write corrected tests against the artifact exactly as it is.\n"
        )
    return (
        f"{header}"
        f"Reviewer's reason: {_clean_text(previous_attempt.get('reason', ''), max_length=600)}\n"
        "Failure output:\n```\n"
        f"{_clean_code(previous_attempt.get('failure', ''), max_length=4000)}\n```\n"
        "Previous test code:\n```\n"
        f"{_clean_code(previous_attempt.get('test_code', ''), max_length=20000)}\n```\n\n"
    )


async def triage_test_failure(
    *,
    mission_id: str,
    language: str,
    test_code: str,
    failure_output: str,
    generated_code: str,
    filename: str,
) -> dict[str, Any]:
    """Decide whether failing generated tests point at the tests or the artifact.

    Repair can only change the artifact, so a wrong test used to burn every
    repair attempt and still fail the mission. Returns ``{"fault": "test" |
    "code" | "both" | "unknown", "reason": str, "source": ...}``; "unknown"
    (no model answer) keeps the old behaviour of repairing the artifact.
    """
    ga = _facade()
    code_view, _staged = _tester_code_view(generated_code, filename)
    prompt = (
        "You are a senior reviewer triaging a failed automated test run.\n"
        "Decide whether the failures are caused by mistakes in the TEST code (wrong API "
        "names, wrong assumptions about startup, file layout or behaviour the contract does "
        "not require) or by defects in the ARTIFACT under test.\n"
        'Return only JSON: {"fault": "test" | "code" | "both", '
        '"reason": "one or two sentences naming the decisive failure"}.\n\n'
        f"Mission ID: {_clean_text(mission_id, max_length=96)}\n"
        f"Language: {_clean_text(language, max_length=32)}\n"
        f"Failure output:\n```\n{_clean_code(failure_output, max_length=6000)}\n```\n"
        f"Test code:\n```\n{_clean_code(test_code, max_length=24000)}\n```\n"
        f"Artifact:\n```\n{code_view[:60000]}\n```\n"
    )
    parsed, provider, model, _route = await ga._call_with_agent_system(
        recommendation=ga._pkg()._agent_recommendation("AGENT-10-TESTER"),
        prompt=prompt,
        call_context="runtime QC failure triage",
        agent_id="AGENT-10-TESTER",
    )
    answer = parsed if isinstance(parsed, dict) else {}
    fault = str(answer.get("fault") or "").strip().lower()
    if fault not in _TRIAGE_FAULTS:
        return {"fault": "unknown", "reason": "no triage answer", "source": "unavailable"}
    return {
        "fault": fault,
        "reason": _clean_text(answer.get("reason", ""), max_length=600),
        "source": "llm",
        "model_provider": provider,
        "model": model,
    }


async def generate_integration_tests(
    *,
    mission_id: str,
    mission_context: dict[str, Any],
    generated_output: dict[str, Any] | None,
    mission_contract: dict[str, Any] | None,
    previous_attempt: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Ask AGENT-10-TESTER to generate integration tests for the generated artifact.

    ``previous_attempt`` (``test_code``, ``failure``, ``reason``) is set when a
    triage judged the previous tests, not the artifact, to be at fault; the
    Tester is shown them and asked to correct the tests.

    Returns an ``integration_tests.v1`` document containing test code and a
    manifest of test cases.  Falls back to a stub test when LLM is unavailable.
    """
    ga = _facade()
    bind_prompt_asset_metadata("integration_tests.v1")
    recommendation = ga._pkg()._agent_recommendation("AGENT-10-TESTER")
    provider = str(recommendation.get("provider", "gemini")).strip().lower()
    model = str(recommendation.get("model", "gemini-4-neon")).strip()

    language = _clean_text(
        str(
            (generated_output or {}).get("language")
            or mission_context.get("requested_target_language")
            or "python"
        ),
        max_length=32,
    ).lower()
    filename = _clean_text(
        str((generated_output or {}).get("filename") or "output"), max_length=128
    )
    code_snippet, staged_files = _tester_code_view(
        str((generated_output or {}).get("generated_code") or ""), filename
    )
    contract_summary = _clean_text(
        str((mission_contract or {}).get("contract_summary") or ""), max_length=500
    )
    raw_fc = mission_context.get("feature_contract")
    fc: dict[str, Any] = raw_fc if isinstance(raw_fc, dict) else {}
    acceptance_criteria = _string_list(
        (mission_contract or {}).get("acceptance_criteria") or fc.get("acceptance_criteria"),
        limit=12,
        max_length=1000,
    )
    functional_requirements = _string_list(
        (mission_contract or {}).get("functional_requirements")
        or fc.get("functional_requirements"),
        limit=16,
        max_length=1000,
    )

    required_framework = _required_test_framework(language)
    runner_line = (
        f"The tests are executed by the sandbox's {language} runner: write them for "
        f'{required_framework}. Set "framework" accordingly. Other frameworks are not '
        "installed and their tests will fail.\n"
        if required_framework
        else ""
    )
    files_line = (
        "The sandbox puts these files in the test's working directory "
        f"(process.cwd()): {json.dumps(staged_files)} -- each file flat next to the test, "
        "and subdirectory files also at their own path. Load the real "
        "files with fs.readFileSync(path.join(process.cwd(), name)) instead of re-typing "
        "their contents (evaluate browser scripts that have no exports with window.eval "
        "after building the DOM).\n"
        if len(staged_files) > 1
        else ""
    )
    prompt = (
        "You are AGENT-10-TESTER generating adversarial and contract-aligned "
        "integration tests.\n"
        f"Recommended model: {provider}/{model}\n"
        "Write tests that verify the SOW functional requirements and acceptance "
        "criteria of the generated artifact.\n"
        "Include nominal happy-path tests, boundary-value tests, empty/null input "
        "tests, and malformed/adversarial input tests.\n"
        "Every test MUST contain real, non-vacuous assertions (never write "
        "`assert True` or `expect(true).toBe(true)`).\n"
        "Never assert on build/project metadata files on disk (`.csproj`, "
        "`Cargo.toml`, `build.gradle.kts`, `package.json`, `go.mod`) because the "
        "offline sandbox compiles and runs source/test files in an isolated temp "
        "directory.\n"
        "Never import an existing test file and invoke its test_* functions directly "
        "via reflection (for example, getattr(mod, name)() crashes on "
        "@pytest.mark.parametrize or fixture-injected tests). Import the application "
        "module under test and write standalone tests directly.\n"
        "If the artifact is an interactive game or a process that does not exit, "
        "write unit tests of extractable logic (collision, score, movement) — "
        "do not spawn the interactive process.\n"
        f"{runner_line}"
        f"{files_line}"
        f"Keep test_code under {_TEST_CODE_PROMPT_LIMIT} characters.\n"
        "Return only JSON. No markdown.\n\n"
        f"Mission ID: {_clean_text(mission_id, max_length=96)}\n"
        f"Language: {language}\n"
        f"Artifact filename: {filename}\n"
        f"Contract summary: {contract_summary}\n"
        f"Functional requirements: {json.dumps(functional_requirements)}\n"
        f"Acceptance criteria: {json.dumps(acceptance_criteria)}\n"
        f"Code artifact:\n```\n{code_snippet}\n```\n\n"
        f"{_previous_attempt_block(previous_attempt)}"
        "Required JSON keys:\n"
        "{\n"
        '  "schema_version": "integration_tests.v1",\n'
        '  "test_filename": "test_output.py",\n'
        '  "test_code": "import ...",\n'
        '  "test_cases": [\n'
        '    {"name": "test_happy_path", "description": "...", '
        '"expected_outcome": "..."}\n'
        "  ],\n"
        '  "framework": "pytest|jest|mocha|gtest|junit|rspec"\n'
        "}\n\n"
        "Limit test_cases to 8. test_code must be runnable in the target language.\n"
    )

    parsed, resolved_provider, resolved_model, _route = await ga._call_with_agent_system(
        recommendation=recommendation,
        prompt=prompt,
        call_context="integration test generation",
        agent_id="AGENT-10-TESTER",
    )

    if not isinstance(parsed, dict):
        return _fallback_integration_tests(
            mission_id=mission_id, language=language, filename=filename
        )

    test_cases_raw = parsed.get("test_cases") or []
    test_cases: list[dict[str, Any]] = []
    if isinstance(test_cases_raw, list):
        for item in test_cases_raw[:8]:
            if not isinstance(item, dict):
                continue
            test_cases.append(
                {
                    "name": _clean_text(item.get("name", ""), max_length=120),
                    "description": _clean_text(item.get("description", ""), max_length=240),
                    "expected_outcome": _clean_text(
                        item.get("expected_outcome", ""), max_length=240
                    ),
                }
            )

    max_test_chars = int(getattr(ga, "_TEST_CODE_MAX_CHARS", _TEST_CODE_MAX_CHARS))
    raw_test_code = str(parsed.get("test_code", "") or "")
    cleaned_test_code = _clean_code(raw_test_code, max_length=max_test_chars)
    test_code_truncated = len(raw_test_code.strip()) > max_test_chars
    non_vacuous = _has_meaningful_assertions(cleaned_test_code, language)
    result: dict[str, Any] = {
        "schema_version": "integration_tests.v1",
        "mission_id": _clean_text(mission_id, max_length=96),
        "agent_id": "AGENT-10-TESTER",
        "test_filename": _clean_text(
            parsed.get("test_filename", f"test_{filename}"), max_length=200
        ),
        # _clean_code, not _clean_text: the latter replaces every control
        # character with a space, which flattens generated tests onto one
        # line and makes them unimportable. See text._clean_code.
        "test_code": cleaned_test_code,
        "test_cases": test_cases,
        "framework": _clean_text(parsed.get("framework", "pytest"), max_length=32),
        "non_vacuous": non_vacuous,
        "source": "llm",
        "model_provider": resolved_provider,
        "model": resolved_model,
        "created_at": datetime.now(UTC).isoformat(),
    }
    if not non_vacuous:
        result["quality_warning"] = "vacuous_or_missing_assertions"
    if test_code_truncated:
        # A cut-off file cannot parse; say so instead of leaving runtime QC to
        # report a bare syntax error at 1:0.
        result["quality_warning"] = "test_code_truncated"
    return result


async def generate_contract_vectors(
    *,
    mission_id: str,
    acceptance_criteria: list[str],
    contract_summary: str,
    interface: dict[str, Any],
) -> dict[str, Any]:
    """Derive behavioural test vectors from the contract alone (WQ7).

    The prompt carries the acceptance criteria and the artifact's *interface*
    (``contract_oracle.interface_for_oracle``) and deliberately **not** its
    code, so the expectations are the contract's, not a transcript of whatever
    the implementation does.

    There is no fallback. When no model answers, the result has zero vectors
    and ``source="unavailable"``, which the executor reports as ``skipped``.
    A stub vector would be counted as evidence; an absent one cannot be.
    """
    from ..contract_oracle import CONTRACT_VECTORS_SCHEMA_VERSION, validate_vectors

    ga = _facade()
    base: dict[str, Any] = {
        "schema_version": CONTRACT_VECTORS_SCHEMA_VERSION,
        "mission_id": _clean_text(mission_id, max_length=96),
        "agent_id": "AGENT-10-TESTER",
        "criteria_total": len(acceptance_criteria),
        "vectors": [],
        "rejections": [],
        "created_at": datetime.now(UTC).isoformat(),
    }
    if not acceptance_criteria:
        return {
            **base,
            "source": "unavailable",
            "reason": "the contract has no acceptance criteria",
        }
    if not interface.get("supports_call_vectors") and not interface.get(
        "supports_cli_vectors"
    ):
        return {
            **base,
            "source": "unavailable",
            "reason": (
                f"a {interface.get('artifact_kind') or 'non-cli'} artifact exposes no "
                "interface the contract oracle can exercise"
            ),
        }

    recommendation = ga._pkg()._agent_recommendation("AGENT-10-TESTER")
    numbered = "\n".join(f"{i}. {c}" for i, c in enumerate(acceptance_criteria))
    prompt = (
        "You are the CONTRACT ORACLE for a software factory. You write behavioural "
        "test vectors from an approved specification. You have NOT seen the "
        "implementation and must not guess how it works: derive every expected "
        "result from the acceptance criteria alone.\n"
        "Return only JSON. No markdown.\n\n"
        f"Contract summary: {_clean_text(contract_summary, max_length=400)}\n"
        f"Acceptance criteria (0-indexed):\n{numbered}\n\n"
        f"Artifact interface:\n{json.dumps(interface, indent=2)[:4000]}\n\n"
        "Rules:\n"
        "- Every vector cites exactly one criterion by criterion_index.\n"
        "- Only write a vector when the criterion determines the result "
        "unambiguously. Skip criteria about style, performance or internals.\n"
        '- kind "call": only for a function listed in callable_functions; args is a '
        "positional JSON list matching its params; expected is the exact JSON return value.\n"
        '- kind "cli": only when supports_cli_vectors is true; argv excludes the program '
        "name; optional stdin; expected_exit_code; expected_stdout with stdout_match "
        '"exact", "contains" or "json". Prefer "contains" when the criterion does '
        "not fix exact wording. Any file the program reads must be supplied via stdin.\n"
        "- Include edge cases the criteria name (empty input, invalid input, boundaries).\n"
        f"- At most {12} vectors.\n\n"
        "Required JSON:\n"
        '{"vectors": [{"kind": "call", "criterion_index": 0, "function": "name", '
        '"args": [], "expected": null, "rationale": "..."}, {"kind": "cli", '
        '"criterion_index": 1, "argv": [], "stdin": "", "expected_exit_code": 0, '
        '"expected_stdout": "...", "stdout_match": "contains", "rationale": "..."}]}\n'
    )
    parsed, resolved_provider, resolved_model, _route = await ga._call_with_agent_system(
        recommendation=recommendation,
        prompt=prompt,
        call_context="contract oracle vectors",
        agent_id="AGENT-10-TESTER",
    )
    if not isinstance(parsed, dict):
        return {
            **base,
            "source": "unavailable",
            "reason": "no model returned contract vectors",
        }

    vectors, rejections = validate_vectors(
        parsed.get("vectors"), interface=interface, criteria=acceptance_criteria
    )
    result = {
        **base,
        "source": "llm",
        "model_provider": resolved_provider,
        "model": resolved_model,
        "vectors": vectors,
        "rejections": rejections[:24],
    }
    if not vectors:
        result["reason"] = (
            "the oracle's reply held no vector that could be executed as written"
        )
    return result

"""Tests for Phase 1 post-build Gap Analysis, universal truncation guard,
full-workspace repair delta merge, and multi-control live error sweep telemetry.
"""

from __future__ import annotations

import json

import pytest
from orchestrator.cross_file_check import check_browser_bundle
from orchestrator.entrypoint_sweep import (
    detect_non_ui_entrypoint,
    run_non_ui_entrypoint_sweep,
)
from orchestrator.file_tree import (
    detect_truncated_source,
    parse_file_tree,
    scan_bundle_truncation,
    serialize_file_tree,
)
from orchestrator.gap_analysis import run_post_build_gap_analysis
from orchestrator.rqca_repair import merge_repaired_files
from orchestrator.visual_qc import (
    VISUAL_QC_RESULT_PREFIX,
    _deterministic_evaluation,
    parse_visual_qc_result,
)


def _valid_html() -> str:
    return (
        "<!DOCTYPE html><html><head><style>body { margin: 0; }</style>"
        '<link rel="stylesheet" href="styles.css"></head>'
        '<body><div id="app"></div><script src="app.js"></script></body></html>'
    )


def _clean_bundle() -> str:
    return serialize_file_tree(
        [
            {"path": "index.html", "content": _valid_html()},
            {"path": "styles.css", "content": "#app { color: #fff; background: #111; }"},
            {
                "path": "app.js",
                "content": "const el = document.getElementById('app');\nif (el) { el.textContent = 'ok'; }\n",
            },
        ]
    )


def test_detect_truncated_source_catches_html_css_and_markers() -> None:
    trunc_html = (
        "<!DOCTYPE html><html><head><style>\n"
        "html, body { margin: 0; p\n...[truncated]"
    )
    issues = detect_truncated_source("index.html", trunc_html)
    assert "contains_truncation_marker" in issues
    assert "unclosed_style_tag:1" in issues
    assert "missing_closing_html_tag" in issues

    trunc_css = "body { color: #fff;\n/* unclosed comment"
    css_issues = detect_truncated_source("src/styles.css", trunc_css)
    assert "unclosed_block_comment" in css_issues
    assert "unbalanced_css_braces:1" in css_issues

    assert detect_truncated_source("index.html", _valid_html()) == []
    assert detect_truncated_source("src/styles.css", "body { color: #fff; }") == []
    assert detect_truncated_source("notes.md", "Cut off here...[truncated]") == [
        "contains_truncation_marker"
    ]
    assert detect_truncated_source("src/main.ts", "export function ok(): number { return 1; }\n") == []


def test_scan_bundle_truncation_supports_bundle_string_and_file_list() -> None:
    files = [
        {"path": "index.html", "content": "<!DOCTYPE html><html><head><style>body{"},
        {"path": "src/ok.ts", "content": "export const x = 42;\n"},
    ]
    by_list = scan_bundle_truncation(files)
    assert len(by_list) == 1
    assert by_list[0]["file"] == "index.html"
    assert "unclosed_style_tag:1" in by_list[0]["issues"]

    by_str = scan_bundle_truncation(serialize_file_tree(files))
    assert by_str == by_list


def test_merge_repaired_files_preserves_full_baseline_on_partial_delta() -> None:
    baseline_files = [
        {"path": f"src/mod{i}.ts", "content": f"export const v{i} = {i};\n"}
        for i in range(10)
    ]
    original_bundle = serialize_file_tree(baseline_files)
    partial_repair = serialize_file_tree(
        [
            {"path": "src/mod2.ts", "content": "export const v2 = 200;\n"},
            {"path": "src/mod7.ts", "content": "export const v7 = 700;\n"},
        ]
    )
    merged = merge_repaired_files(original_bundle, partial_repair)
    parsed = {item["path"]: item["content"] for item in parse_file_tree(merged)}
    assert len(parsed) == 10
    assert parsed["src/mod2.ts"].strip() == "export const v2 = 200;"
    assert parsed["src/mod7.ts"].strip() == "export const v7 = 700;"
    assert parsed["src/mod0.ts"].strip() == "export const v0 = 0;"


def test_merge_repaired_files_handles_headerless_and_original_files_list() -> None:
    baseline_files = [
        {"path": "index.html", "content": _valid_html()},
        {"path": "src/main.ts", "content": "export const old = 1;\n"},
    ]
    # Headerless reply with safe single fallback target patches only that file.
    merged = merge_repaired_files(
        "",
        "export const fixed = 2;\n",
        original_files=baseline_files,
        fallback_target_path="src/main.ts",
    )
    parsed = {item["path"]: item["content"] for item in parse_file_tree(merged)}
    assert len(parsed) == 2
    assert parsed["src/main.ts"].strip() == "export const fixed = 2;"
    assert parsed["index.html"].strip() == _valid_html().strip()

    # Headerless reply with NO target against multi-file baseline refuses to wipe tree.
    unchanged = merge_repaired_files(
        serialize_file_tree(baseline_files),
        "raw text without headers",
    )
    unchanged_parsed = {item["path"]: item["content"] for item in parse_file_tree(unchanged)}
    assert len(unchanged_parsed) == 2
    assert unchanged_parsed["src/main.ts"].strip() == "export const old = 1;"


def test_merge_repaired_files_rejects_truncated_replacement() -> None:
    original_bundle = serialize_file_tree(
        [
            {"path": "index.html", "content": _valid_html()},
            {"path": "src/main.ts", "content": "export const a = 1;\n"},
        ]
    )
    bad_repair = serialize_file_tree(
        [
            {"path": "index.html", "content": "<!DOCTYPE html><html>\n...[truncated]"},
            {"path": "src/new_bad.html", "content": "<html>\n...[truncated]"},
        ]
    )
    merged = merge_repaired_files(original_bundle, bad_repair)
    parsed = {item["path"]: item["content"] for item in parse_file_tree(merged)}
    assert parsed["index.html"].strip() == _valid_html().strip()
    assert "src/new_bad.html" not in parsed


def test_cross_file_check_catches_truncation_and_missing_stylesheet() -> None:
    broken = serialize_file_tree(
        [
            {
                "path": "index.html",
                "content": (
                    '<!DOCTYPE html><html><head><link rel="stylesheet" href="missing.css">'
                    "<style>body { margin: 0;\n...[truncated]"
                ),
            },
            {"path": "app.js", "content": "console.log('hi');\n"},
        ]
    )
    findings = check_browser_bundle(broken)
    kinds = {item["kind"] for item in findings}
    assert "truncated_file" in kinds
    assert "missing_stylesheet_href" in kinds

    assert check_browser_bundle(_clean_bundle()) == []


def test_gap_analysis_pass_and_fail_modes() -> None:
    clean = run_post_build_gap_analysis(
        mission_id="m-clean",
        generated_output={"generated_code": _clean_bundle()},
        error_sweep_report={
            "verdict": "PASS",
            "pageErrors": [],
            "consoleErrors": [],
            "deadClicks": [],
            "failedRequests": [],
        },
    )
    assert clean["verdict"] == "PASS"
    assert clean["passed"] is True
    assert clean["counts"]["blocking"] == 0

    broken_bundle = serialize_file_tree(
        [
            {
                "path": "index.html",
                "content": '<!DOCTYPE html><html><head><link rel="stylesheet" href="nope.css"><style>body{...[truncated]',
            },
            {
                "path": "src/main.ts",
                "content": "const mods = import.meta.glob('./ui/*.ts');\nconsole.log(mods);\n",
            },
            {
                "path": "src/ui/menuController.ts",
                "content": "export class MenuController {}\n",
            },
        ]
    )
    failed = run_post_build_gap_analysis(
        mission_id="m-broken",
        generated_output={"generated_code": broken_bundle},
        error_sweep_report={
            "verdict": "FAIL",
            "pageErrors": ["TypeError: Cannot read properties of null (reading 'gameState')"],
            "consoleErrors": ["Failed to load resource: 404"],
            "deadClicks": ["Custom Skirmish (vs Local AI)"],
            "failedRequests": ["http://127.0.0.1:4173/missing.css (net::ERR_ABORTED)"],
        },
    )
    assert failed["verdict"] == "FAIL"
    assert failed["passed"] is False
    gap_kinds = {g["kind"] for g in failed["blocking_gaps"]}
    warn_kinds = {w["kind"] for w in failed["warnings"]}
    assert "truncated_file" in gap_kinds
    assert "missing_stylesheet_href" in gap_kinds
    assert "uncaught_page_error" in gap_kinds
    assert "dead_ui_control" in gap_kinds
    assert "speculative_dynamic_wiring" in warn_kinds
    assert "console_error" in warn_kinds
    assert "index.html" in failed["repair_target_files"]


def test_visual_qc_propagates_sweep_fields_and_flags_repair() -> None:
    payload = {
        "verdict": "FAIL",
        "errorSweepVerdict": "FAIL",
        "page": "index.html",
        "clickedLabels": ["Custom Skirmish"],
        "interactionSweep": [
            {
                "label": "Custom Skirmish",
                "domChanged": False,
                "newPageErrors": 1,
                "newConsoleErrors": 0,
            }
        ],
        "deadClicks": ["Custom Skirmish"],
        "pageErrors": ["Cannot read properties of undefined (reading 'onPlayCue')"],
        "consoleErrors": ["TypeError in menu handler"],
    }
    parsed = parse_visual_qc_result(f"noise\n{VISUAL_QC_RESULT_PREFIX}{json.dumps(payload)}\n")
    assert parsed["errorSweepVerdict"] == "FAIL"
    assert parsed["deadClicks"] == ["Custom Skirmish"]
    assert parsed["interactionSweep"][0]["newPageErrors"] == 1

    evaluation = _deterministic_evaluation(
        telemetry={
            "capture_mode": "chromium_live",
            "metrics": parsed,
            "audio": {},
            "static_audit": {},
        },
        visual_brief=None,
        audio_brief=None,
    )
    assert evaluation["needs_visual_repair"] is True
    assert any("Dead/errored UI control" in f for f in evaluation["journey_findings"])
    assert any("Console error" in f for f in evaluation["journey_findings"])
    assert any("Uncaught page errors" in f for f in evaluation["layout_defects"])


@pytest.mark.parametrize("bad_text", ["...[truncated]", " ... [TRUNCATED]", "[truncated at 4000]"])
def test_truncation_marker_variants(bad_text: str) -> None:
    assert "contains_truncation_marker" in detect_truncated_source("app.txt", f"abc\n{bad_text}")


def test_detect_non_ui_entrypoint_by_language() -> None:
    assert detect_non_ui_entrypoint({"index.html": "<html></html>", "main.py": "x=1"}, "python") is None
    py = detect_non_ui_entrypoint({"src/main.py": "print('ok')\n"}, "python")
    assert py is not None and py[0] == "src/main.py"
    js = detect_non_ui_entrypoint({"cli.js": "console.log(1);\n"}, "javascript")
    assert js is not None and js[0] == "cli.js"
    go = detect_non_ui_entrypoint({"cmd/app/main.go": "package main\nfunc main(){}\n"}, "go")
    assert go is not None and go[0] == "cmd/app/main.go" and go[1] == "go vet ./..."
    rs = detect_non_ui_entrypoint({"src/main.rs": "fn main() {}\n"}, "rust")
    assert rs is not None and rs[0] == "src/main.rs"


@pytest.mark.asyncio
async def test_run_non_ui_entrypoint_sweep_pass_fail_and_skipped(monkeypatch: pytest.MonkeyPatch) -> None:
    from types import SimpleNamespace

    from orchestrator import entrypoint_sweep
    from orchestrator.sandbox_exec import SandboxResult

    out = {"files": [{"path": "main.py", "content": "print('hello')\n"}]}

    async def _pass(**_kwargs):
        return SandboxResult(
            exit_code=0, stdout="ok", stderr="", timed_out=False,
            timeout_seconds=15, memory_limit_mb=256, base_image="thefactory/sandbox-python:1",
            duration_ms=42.0,
        )

    monkeypatch.setattr(entrypoint_sweep, "run_in_sandbox", _pass)
    passed = await run_non_ui_entrypoint_sweep(
        mission_id="m-py-ok", generated_output=out, language="python", settings=SimpleNamespace(),
    )
    assert passed["verdict"] == "PASS"
    assert passed["entrypoint"] == "main.py"

    async def _fail(**_kwargs):
        return SandboxResult(
            exit_code=1, stdout="", stderr="Traceback (most recent call last):\nSyntaxError: invalid syntax\n",
            timed_out=False, timeout_seconds=15, memory_limit_mb=256,
            base_image="thefactory/sandbox-python:1", duration_ms=19.0,
        )

    monkeypatch.setattr(entrypoint_sweep, "run_in_sandbox", _fail)
    failed = await run_non_ui_entrypoint_sweep(
        mission_id="m-py-fail", generated_output=out, language="python", settings=SimpleNamespace(),
    )
    assert failed["verdict"] == "FAIL"
    assert any("SyntaxError" in tb for tb in failed["tracebacks"])

    gap = run_post_build_gap_analysis(
        mission_id="m-py-fail",
        generated_output=out,
        entrypoint_sweep_report=failed,
    )
    assert gap["verdict"] == "FAIL"
    assert gap["counts"]["entrypoint_errors"] == 1
    assert "main.py" in gap["repair_target_files"]
    assert any(g["kind"] == "entrypoint_boot_error" for g in gap["blocking_gaps"])

    async def _infra(**_kwargs):
        return SandboxResult(
            exit_code=125, stdout="", stderr="", timed_out=False,
            timeout_seconds=15, memory_limit_mb=256, base_image="thefactory/sandbox-python:1",
            infrastructure_error="docker unavailable",
        )

    monkeypatch.setattr(entrypoint_sweep, "run_in_sandbox", _infra)
    skipped = await run_non_ui_entrypoint_sweep(
        mission_id="m-py-skip", generated_output=out, language="python", settings=SimpleNamespace(),
    )
    assert skipped["verdict"] == "SKIPPED"
    assert skipped["reason"] == "sandbox_unavailable"

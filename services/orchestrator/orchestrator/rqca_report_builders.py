"""HTML/script smoke parsers, verdict helpers, and report builders for RQCA."""

from __future__ import annotations

import tempfile
from contextlib import suppress
from datetime import UTC, datetime
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

from .rqca_sandbox_commands import (
    _BROWSER_SMOKE_LANGUAGES,
    _artifact_kind,
    _browser_page_in_bundle,
)

RQCA_SCHEMA_VERSION = "runtime_qc_report.v1"
#: Version of the QC *harness* -- how an artifact is prepared and invoked --
#: stamped on every stored report. Bump it whenever a change means an old
#: verdict can no longer be trusted, so missions blocked by that verdict are
#: re-qualified instead of re-reading it forever.
#:   1  reports before this field existed
#:   2  2026-09-27: bundle headers stripped, source-code usage examples no
#:      longer shell-split into argv, generated tests stored with newlines,
#:      test-only dependencies separated, vendored offline test runners,
#:      sandbox infrastructure errors never a FAIL
#:   3  2026-09-28: derived program arguments no longer appended to test
#:      commands; Python tests run on pytest (vendored image)
RQCA_HARNESS_VERSION = 3


def _rqca() -> Any:
    """Resolve the live ``rqca_agent`` facade module so test monkeypatches apply."""
    from . import rqca_agent  # noqa: PLC0415

    return rqca_agent


class _HtmlArtifactParser(HTMLParser):
    """Collect lightweight HTML smoke metadata without treating regex as a parser."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=False)
        self.has_html_tag = False
        self.has_body_tag = False
        self.external_script_count = 0
        self.external_stylesheet_count = 0
        self.inline_scripts: list[str] = []
        self._in_inline_script = False
        self._script_parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag_name = tag.lower()
        attr_map = {name.lower(): value for name, value in attrs}
        if tag_name == "html":
            self.has_html_tag = True
        elif tag_name == "body":
            self.has_body_tag = True
        elif tag_name == "script":
            if attr_map.get("src"):
                self.external_script_count += 1
                self._in_inline_script = False
                self._script_parts = []
            else:
                self._in_inline_script = True
                self._script_parts = []
        elif tag_name == "link":
            rel = attr_map.get("rel") or ""
            if "stylesheet" in rel.lower().split():
                self.external_stylesheet_count += 1

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() == "script" and self._in_inline_script:
            self.inline_scripts.append("".join(self._script_parts))
            self._in_inline_script = False
            self._script_parts = []

    def handle_data(self, data: str) -> None:
        if self._in_inline_script:
            self._script_parts.append(data)


def _parse_html_artifact(html: str) -> _HtmlArtifactParser:
    parser = _HtmlArtifactParser()
    parser.feed(html)
    parser.close()
    return parser


def _extract_inline_scripts(html: str) -> list[str]:
    return _parse_html_artifact(html).inline_scripts


_TRANSPILED_SCRIPT_SUFFIXES = frozenset({".ts", ".tsx", ".jsx", ".mts", ".cts"})


async def _node_syntax_check(
    *,
    code: str,
    filename: str,
    settings: Any,
    timeout_seconds: float = 10.0,
) -> dict[str, Any]:
    facade = _rqca()
    asyncio_mod = facade.asyncio
    node_bin = str(getattr(settings, "node_bin", "node") or "node")
    suffix = Path(filename).suffix or ".js"
    started_at = datetime.now(UTC).isoformat()
    if suffix.lower() in _TRANSPILED_SCRIPT_SUFFIXES:
        return {
            "verdict": "SKIPPED",
            "passed": True,
            "execution_type": "node_check_skipped_transpiled",
            "reason": (
                f"Skipped node --check for transpiled source ({suffix}); "
                "verified by TypeScript/sandbox execution."
            ),
            "started_at": started_at,
            "completed_at": datetime.now(UTC).isoformat(),
        }
    with tempfile.TemporaryDirectory(
        prefix="hgr-rqca-node-check-", dir=facade.workspace_root()
    ) as tmpdir:
        check_file = Path(tmpdir) / f"artifact{suffix}"
        check_file.write_text(code, encoding="utf-8")
        try:
            proc = await asyncio_mod.create_subprocess_exec(
                node_bin,
                "--check",
                str(check_file),
                stdout=asyncio_mod.subprocess.PIPE,
                stderr=asyncio_mod.subprocess.PIPE,
            )
        except FileNotFoundError:
            return {
                "verdict": "DRY_RUN",
                "passed": False,
                "execution_type": "node_check_unavailable",
                "reason": f"{node_bin} not available for syntax check.",
                "started_at": started_at,
                "completed_at": datetime.now(UTC).isoformat(),
            }
        try:
            stdout_bytes, stderr_bytes = await asyncio_mod.wait_for(
                proc.communicate(), timeout=timeout_seconds
            )
        except asyncio_mod.TimeoutError:
            proc.kill()
            with suppress(Exception):
                await asyncio_mod.wait_for(proc.communicate(), timeout=5.0)
            return {
                "verdict": "TIMEOUT",
                "passed": False,
                "execution_type": "node_check",
                "stdout_preview": "",
                "stderr_preview": "node --check timed out",
                "started_at": started_at,
                "completed_at": datetime.now(UTC).isoformat(),
            }
    passed = proc.returncode == 0
    return {
        "verdict": "PASS" if passed else "FAIL",
        "passed": passed,
        "execution_type": "node_check",
        "exit_code": int(proc.returncode or 0),
        "stdout_preview": stdout_bytes.decode("utf-8", errors="replace")[:1000],
        "stderr_preview": stderr_bytes.decode("utf-8", errors="replace")[:1000],
        "started_at": started_at,
        "completed_at": datetime.now(UTC).isoformat(),
    }


async def _build_artifact_smoke_report(
    *,
    code: str,
    filename: str,
    language: str,
    settings: Any,
) -> dict[str, Any]:
    facade = _rqca()
    kind = _artifact_kind(filename, language)
    if kind == "script":
        if (
            Path(filename).suffix.lower() in _TRANSPILED_SCRIPT_SUFFIXES
            or str(language or "").strip().lower() == "typescript"
        ):
            return {
                "schema_version": "artifact_runtime_smoke.v1",
                "artifact_kind": "script",
                "filename": filename,
                "language": language,
                "verdict": "SKIPPED",
                "passed": True,
                "skip_reason": (
                    "TypeScript/JSX requires transpilation; verified by sandbox "
                    "compile/test execution instead of node --check."
                ),
                "source": "skipped_transpiled_script",
                "generated_at": datetime.now(UTC).isoformat(),
            }
        node_check = await facade._node_syntax_check(
            code=code,
            filename=filename,
            settings=settings,
        )
        return {
            "schema_version": "artifact_runtime_smoke.v1",
            "artifact_kind": "script",
            "filename": filename,
            "language": language,
            "verdict": node_check["verdict"],
            "passed": bool(node_check.get("passed", False)),
            "checks": {"node_syntax": node_check},
            "source": "node_check",
            "generated_at": datetime.now(UTC).isoformat(),
        }
    if kind == "html":
        parser = _parse_html_artifact(code)
        lower = code.lower()
        structure = {
            "has_doctype": "<!doctype html" in lower,
            "has_html_tag": parser.has_html_tag and "</html>" in lower,
            "has_body_tag": parser.has_body_tag and "</body>" in lower,
            "external_script_count": parser.external_script_count,
            "external_stylesheet_count": parser.external_stylesheet_count,
        }
        inline_scripts = parser.inline_scripts
        script_checks = [
            await facade._node_syntax_check(
                code=script,
                filename=f"{Path(filename).stem or 'inline'}-{index}.js",
                settings=settings,
            )
            for index, script in enumerate(inline_scripts, start=1)
            if script.strip()
        ]
        structure_passed = structure["has_html_tag"] and structure["has_body_tag"]
        scripts_passed = all(check.get("passed") for check in script_checks)
        syntax_degraded = any(check.get("verdict") == "DRY_RUN" for check in script_checks)
        verdict = "PASS" if structure_passed and scripts_passed else "FAIL"
        if syntax_degraded and structure_passed:
            verdict = "DRY_RUN"
        return {
            "schema_version": "artifact_runtime_smoke.v1",
            "artifact_kind": "html",
            "filename": filename,
            "language": language,
            "verdict": verdict,
            "passed": verdict == "PASS",
            "checks": {
                "html_structure": structure,
                "inline_script_syntax": script_checks,
                "browser_load": {
                    "verdict": "DRY_RUN",
                    "passed": False,
                    "reason": "Headless browser runtime is not installed in orchestrator.",
                },
            },
            "source": "static_html_and_node_check",
            "generated_at": datetime.now(UTC).isoformat(),
        }
    return {
        "schema_version": "artifact_runtime_smoke.v1",
        "artifact_kind": "generic",
        "filename": filename,
        "language": language,
        "verdict": "SKIPPED",
        "passed": True,
        "skip_reason": "No artifact smoke is defined for this artifact type.",
        "source": "skipped",
        "generated_at": datetime.now(UTC).isoformat(),
    }


def _cross_file_consistency_report(
    *,
    mission_id: str,
    generated_output: dict[str, Any],
    language: str,
) -> dict[str, Any] | None:
    """FAIL report for a browser bundle with cross-file inconsistencies, else None.

    Runs before anything executes: it needs no sandbox, and each finding names
    the file and line, which is what the surgical repair needs.
    """
    from .cross_file_check import check_browser_bundle

    normalized_language = str(language or generated_output.get("language") or "").lower()
    if normalized_language not in _BROWSER_SMOKE_LANGUAGES:
        return None
    bundle = str(generated_output.get("generated_code") or "")
    if _browser_page_in_bundle(bundle) is None:
        return None
    findings = check_browser_bundle(bundle)
    if not findings:
        return None
    lines = "\n".join(f"{f['file']}:{f['line']}: {f['message']}" for f in findings[:30])
    now = datetime.now(UTC).isoformat()
    return {
        "schema_version": RQCA_SCHEMA_VERSION,
        "mission_id": mission_id,
        "verdict": "FAIL",
        "passed": False,
        "execution_type": "static_check",
        "exit_code": 1,
        "expected_exit_code": 0,
        "stdout_preview": f"Cross-file consistency check found {len(findings)} problem(s):\n{lines}"[:2000],
        "stderr_preview": lines[:1000],
        "verified_scope": "cross-file-consistency",
        "verified_scope_detail": "static_check",
        "cross_file_findings": findings[:30],
        "language": normalized_language,
        "filename": str(generated_output.get("filename") or ""),
        "started_at": now,
        "completed_at": now,
        "source": "static_analysis",
    }


def _merge_browser_smoke_pass(smoke: dict[str, Any], report: dict[str, Any]) -> dict[str, Any]:
    """A passing smoke check gates a browser app; generated tests are advisory."""
    if report.get("verdict") == "PASS":
        return {**report, "browser_smoke": smoke.get("browser_smoke"), "browser_smoke_verdict": "PASS"}
    advisory_keys = (
        "verdict", "exit_code", "stdout_preview", "stderr_preview", "verified_scope",
        "verified_scope_detail", "tests_not_run_reason", "dry_run_reason", "not_exercised_note",
    )
    return {
        **smoke,
        "artifact_smoke": report.get("artifact_smoke"),
        "browser_smoke_verdict": "PASS",
        "advisory_tests": {key: report.get(key) for key in advisory_keys},
        "qc_note": (
            "Browser app: the deterministic browser smoke check is the gate; the generated "
            f"tests are advisory (their verdict: {report.get('verdict')})."
        ),
    }


def _sandbox_verdict(
    *,
    exit_matched: bool,
    exercised: bool,
    syntax_only: bool,
    matched_failure_pattern: str | None,
) -> tuple[str, bool, str | None]:
    """Decide PASS / FAIL / DRY_RUN from what the sandbox actually observed."""
    if matched_failure_pattern:
        return "FAIL", False, None
    if syntax_only:
        if not exit_matched:
            return "FAIL", False, None
        return (
            "DRY_RUN",
            False,
            "syntax-only check passed; no tests were executed",
        )
    if not exercised:
        return (
            "DRY_RUN",
            False,
            (
                "executed with no arguments because no invocation could be "
                "derived from the artifact's usage example, so its exit code "
                "is not evidence of correctness or of a defect"
            ),
        )
    return ("PASS" if exit_matched else "FAIL"), exit_matched, None


def _dry_run_report(
    *,
    mission_id: str,
    language: str,
    filename: str,
    testdata_manifest: dict[str, Any],
    reason: str,
    artifact_smoke: dict[str, Any] | None = None,
    unmet_dependency_reasons: dict[str, str] | None = None,
) -> dict[str, Any]:
    manifest_valid = bool(
        testdata_manifest.get("base_image") and testdata_manifest.get("run_command")
    )
    report: dict[str, Any] = {
        "schema_version": RQCA_SCHEMA_VERSION,
        "mission_id": mission_id,
        "verdict": "DRY_RUN",
        "passed": manifest_valid,
        "execution_type": "dry_run",
        "dry_run_reason": reason,
        "not_exercised_note": reason,
        "manifest_valid": manifest_valid,
        "language": language,
        "filename": filename,
        "artifact_smoke": artifact_smoke,
        "source": "dry_run",
        "generated_at": datetime.now(UTC).isoformat(),
    }
    if unmet_dependency_reasons:
        report["unmet_dependency_reasons"] = dict(unmet_dependency_reasons)
    return report


def _artifact_smoke_failure_report(
    *,
    mission_id: str,
    language: str,
    filename: str,
    artifact_smoke: dict[str, Any],
) -> dict[str, Any]:
    return {
        "schema_version": RQCA_SCHEMA_VERSION,
        "mission_id": mission_id,
        "verdict": "FAIL",
        "passed": False,
        "execution_type": "artifact_smoke",
        "language": language,
        "filename": filename,
        "artifact_smoke": artifact_smoke,
        "source": "artifact_smoke",
        "generated_at": datetime.now(UTC).isoformat(),
    }


def _timeout_report(
    *,
    mission_id: str,
    language: str,
    filename: str,
    timeout_seconds: int,
    started_at: str,
) -> dict[str, Any]:
    return {
        "schema_version": RQCA_SCHEMA_VERSION,
        "mission_id": mission_id,
        "verdict": "TIMEOUT",
        "passed": False,
        "execution_type": "docker_live",
        "language": language,
        "filename": filename,
        "timeout_seconds": timeout_seconds,
        "started_at": started_at,
        "completed_at": datetime.now(UTC).isoformat(),
        "source": "live_execution",
    }


def _skipped_report(
    *,
    mission_id: str,
    language: str,
    filename: str,
    reason: str,
) -> dict[str, Any]:
    return {
        "schema_version": RQCA_SCHEMA_VERSION,
        "mission_id": mission_id,
        "verdict": "SKIPPED",
        "passed": True,
        "execution_type": "skipped",
        "skip_reason": reason,
        "language": language,
        "filename": filename,
        "source": "skipped",
        "generated_at": datetime.now(UTC).isoformat(),
    }

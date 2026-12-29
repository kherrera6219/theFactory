"""entrypoint_sweep.py — Non-UI Entrypoint Boot & Smoke Sweep (AGENT-10-TESTER).

Validates non-browser software (CLIs, Python/Node/Go/Rust apps) inside the
existing hardened Docker sandbox (strictly via ``sandbox_exec.run_in_sandbox``;
never a second ``docker run`` command and never relaxing ``SANDBOX_SECURITY_FLAGS``).
"""

from __future__ import annotations

import asyncio
import logging
import re
import shlex
import tempfile
from contextlib import suppress
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .file_tree import parse_file_tree
from .sandbox_exec import run_in_sandbox, workspace_root

LOGGER = logging.getLogger(__name__)

ENTRYPOINT_SWEEP_SCHEMA_VERSION = "entrypoint_sweep_report.v1"
_HTML_EXTS = (".html", ".htm")
_TRACEBACK_RE = re.compile(
    r"(?:Traceback \(most recent call last\)|"
    r"\b(?:SyntaxError|ImportError|ModuleNotFoundError|NameError|TypeError|ReferenceError|AttributeError)\s*:|"
    r"^\s*error(?:\[E\d+\])?:|"
    r"^\S+\.go:\d+:\d+:)",
    re.MULTILINE,
)

_PY_ENTRYPOINTS = ("main.py", "cli.py", "app.py", "src/main.py", "src/cli.py", "__main__.py")
_NODE_ENTRYPOINTS = ("index.js", "cli.js", "src/index.js", "bin/cli.js")
_TS_ENTRYPOINTS = ("index.ts", "cli.ts", "main.ts", "src/index.ts", "src/cli.ts", "src/main.ts", "bin/cli.ts")


def _extract_files_map(generated_output: dict[str, Any] | None) -> dict[str, str]:
    files_map: dict[str, str] = {}
    if not isinstance(generated_output, dict):
        return files_map
    raw_files = generated_output.get("files")
    if isinstance(raw_files, list):
        for item in raw_files:
            if isinstance(item, dict):
                rel = str(item.get("path") or "").strip().replace("\\", "/").lstrip("/")
                if rel and ".." not in Path(rel).parts:
                    files_map[rel] = str(item.get("content") or "")
    if files_map:
        return files_map
    bundle = str(generated_output.get("generated_code") or generated_output.get("code") or "")
    for item in parse_file_tree(bundle):
        rel = str(item.get("path") or "").strip().replace("\\", "/").lstrip("/")
        if rel and ".." not in Path(rel).parts:
            files_map[rel] = str(item.get("content") or "")
    return files_map


def _has_browser_page(files: dict[str, str]) -> bool:
    return any(p.lower().endswith(_HTML_EXTS) for p in files)


def _detect_python_entrypoint(norm_to_orig: dict[str, str]) -> tuple[str, str] | None:
    for cand in _PY_ENTRYPOINTS:
        if cand in norm_to_orig:
            entry = norm_to_orig[cand]
            quoted = shlex.quote(entry)
            cmd = (
                f"PYTHONPYCACHEPREFIX=/tmp/pycache python3 -m py_compile {quoted} && "
                f"(if grep -qE 'argparse|click|typer|__main__' {quoted}; then "
                f"timeout 10 python3 {quoted} --help; "
                f"fi)"
            )
            return entry, cmd
    return None


def _detect_node_entrypoint(norm_to_orig: dict[str, str]) -> tuple[str, str] | None:
    for cand in _NODE_ENTRYPOINTS:
        if cand in norm_to_orig:
            entry = norm_to_orig[cand]
            return entry, f"node --check {shlex.quote(entry)}"
    return None


def _detect_typescript_entrypoint(norm_to_orig: dict[str, str]) -> tuple[str, str] | None:
    for cand in _TS_ENTRYPOINTS:
        if cand in norm_to_orig:
            entry = norm_to_orig[cand]
            cmd = (
                "/node_modules/.bin/tsc --noEmit --target es2022 --module esnext "
                f"--moduleResolution bundler --skipLibCheck {shlex.quote(entry)}"
            )
            return entry, cmd
    return _detect_node_entrypoint(norm_to_orig)


def _detect_go_entrypoint(norm_to_orig: dict[str, str]) -> tuple[str, str] | None:
    if "main.go" in norm_to_orig:
        return norm_to_orig["main.go"], "go vet ./..."
    for lower_path, orig_path in sorted(norm_to_orig.items()):
        if lower_path.startswith("cmd/") and lower_path.endswith("/main.go"):
            return orig_path, "go vet ./..."
    return None


def _detect_rust_entrypoint(norm_to_orig: dict[str, str]) -> tuple[str, str] | None:
    if "src/main.rs" in norm_to_orig:
        entry = norm_to_orig["src/main.rs"]
        return entry, f"rustc --crate-type bin --emit=metadata -o /tmp/check.rmeta {shlex.quote(entry)}"
    return None


def detect_non_ui_entrypoint(files: dict[str, str], language: str) -> tuple[str, str] | None:
    """Return ``(relative_entrypoint, sandbox_command)`` for non-UI projects, or None."""
    if not files or _has_browser_page(files):
        return None
    lang = str(language or "").strip().lower()
    norm_to_orig = {p.lower(): p for p in files}
    detectors = {
        "python": _detect_python_entrypoint,
        "py": _detect_python_entrypoint,
        "javascript": _detect_node_entrypoint,
        "js": _detect_node_entrypoint,
        "typescript": _detect_typescript_entrypoint,
        "ts": _detect_typescript_entrypoint,
        "go": _detect_go_entrypoint,
        "golang": _detect_go_entrypoint,
        "rust": _detect_rust_entrypoint,
        "rs": _detect_rust_entrypoint,
    }
    detector = detectors.get(lang)
    return detector(norm_to_orig) if detector is not None else None


def _rust_sandbox_image() -> str:
    from .rqca_agent import _LANGUAGE_RUNTIMES

    runtime = _LANGUAGE_RUNTIMES.get("rust") or {}
    return str(runtime.get("base_image") or "rust:1.78-slim-bookworm")


def _resolve_sandbox_image(language: str, settings: Any) -> str:
    lang = str(language or "").strip().lower()
    if lang in {"python", "py"}:
        return str(getattr(settings, "sandbox_python_image", "") or "thefactory/sandbox-test-python:1")
    if lang in {"javascript", "js", "typescript", "ts"}:
        return str(getattr(settings, "sandbox_node_image", "") or "thefactory/sandbox-test-node:1")
    if lang in {"go", "golang"}:
        return str(getattr(settings, "sandbox_go_image", "") or "thefactory/sandbox-test-go:1")
    if lang in {"rust", "rs"}:
        return str(getattr(settings, "sandbox_rust_image", "") or _rust_sandbox_image())
    return ""


def _stage_files(target_dir: Path, files: dict[str, str]) -> None:
    target_dir.mkdir(parents=True, exist_ok=True)
    base = target_dir.resolve()
    for rel, content in files.items():
        clean_rel = str(rel).strip().replace("\\", "/").lstrip("/")
        if not clean_rel or ".." in Path(clean_rel).parts:
            continue
        dest = (base / clean_rel).resolve()
        if base not in dest.parents:
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(content, encoding="utf-8")


def _extract_tracebacks(stderr: str, stdout: str) -> list[str]:
    combined = f"{stderr or ''}\n{stdout or ''}"
    found: list[str] = []
    for line in combined.splitlines():
        stripped = line.strip()
        if stripped and _TRACEBACK_RE.search(stripped) and stripped not in found:
            found.append(stripped[:280])
            if len(found) >= 10:
                break
    return found


async def run_non_ui_entrypoint_sweep(
    *,
    mission_id: str,
    generated_output: dict[str, Any] | None,
    language: str,
    settings: Any,
) -> dict[str, Any]:
    """Run a bounded non-UI entrypoint boot/syntax smoke sweep in the hardened sandbox."""
    base_report: dict[str, Any] = {
        "schema_version": ENTRYPOINT_SWEEP_SCHEMA_VERSION,
        "agent_id": "AGENT-10-TESTER",
        "mission_id": mission_id,
        "language": str(language or "").strip().lower(),
        "entrypoint": None,
        "verdict": "SKIPPED",
        "reason": "",
        "exit_code": None,
        "duration_ms": 0.0,
        "stdout_preview": "",
        "stderr_preview": "",
        "tracebacks": [],
        "checked_at": datetime.now(UTC).isoformat(),
    }
    files = _extract_files_map(generated_output)
    if not files:
        base_report["reason"] = "no_files"
        return base_report
    if _has_browser_page(files):
        base_report["reason"] = "browser_app_present"
        return base_report

    detected = detect_non_ui_entrypoint(files, language)
    if not detected:
        base_report["reason"] = "no_non_ui_entrypoint_detected"
        return base_report
    entry, command = detected
    base_report["entrypoint"] = entry

    image = _resolve_sandbox_image(language, settings)
    if not image:
        base_report["reason"] = "no_sandbox_image"
        return base_report

    docker_bin = str(getattr(settings, "docker_bin", "docker") or "docker")
    ws_parent = workspace_root()
    tmp_dir_obj = tempfile.TemporaryDirectory(
        prefix=f"entry-sweep-{mission_id[:12]}-",
        dir=ws_parent,
    )
    try:
        stage_path = Path(tmp_dir_obj.name)
        await asyncio.to_thread(_stage_files, stage_path, files)
        prov_manifest = (
            generated_output.get("provisioning_manifest")
            if isinstance(generated_output, dict)
            and isinstance(generated_output.get("provisioning_manifest"), dict)
            else None
        )
        deps_dir = str((prov_manifest or {}).get("dep_cache_dir") or "").strip() or None
        result = await run_in_sandbox(
            workspace_dir=stage_path,
            base_image=image,
            command=command,
            timeout_seconds=15,
            memory_mb=256,
            docker_bin=docker_bin,
            deps_dir=deps_dir,
            env_vars={
                "HOME": "/tmp",  # nosec B108 — container-internal tmpfs mount
                "TMPDIR": "/tmp",  # nosec B108 — container-internal tmpfs mount
                "PYTHONDONTWRITEBYTECODE": "1",
            },
        )
        if result.infrastructure_error:
            base_report["reason"] = "sandbox_unavailable"
            base_report["stderr_preview"] = str(result.infrastructure_error)[:400]
            return base_report

        tracebacks = _extract_tracebacks(result.stderr, result.stdout)
        verdict = "PASS" if result.succeeded else "FAIL"
        return {
            **base_report,
            "verdict": verdict,
            "reason": "timed_out" if result.timed_out else ("ok" if result.succeeded else "entrypoint_failed"),
            "exit_code": result.exit_code,
            "duration_ms": float(result.duration_ms or 0.0),
            "stdout_preview": str(result.stdout or "")[:1200],
            "stderr_preview": str(result.stderr or "")[:1200],
            "tracebacks": tracebacks,
        }
    except Exception as exc:  # noqa: BLE001
        LOGGER.info("non-UI entrypoint sweep unavailable for %s: %s", mission_id, exc)
        base_report["reason"] = "sandbox_unavailable"
        base_report["stderr_preview"] = str(exc)[:400]
        return base_report
    finally:
        with suppress(OSError):
            tmp_dir_obj.cleanup()


__all__ = [
    "ENTRYPOINT_SWEEP_SCHEMA_VERSION",
    "detect_non_ui_entrypoint",
    "run_non_ui_entrypoint_sweep",
]

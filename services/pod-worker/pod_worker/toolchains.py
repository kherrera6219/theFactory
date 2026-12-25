"""toolchains.py — Compiler/linter pre-flight check wrappers for Pod Workers.

Provides language-specific toolchain checks (Pod A/B/C/D) before submitting
LogicNodes to verification streams.
Falls back gracefully when local compilers are not present on PATH.
"""
from __future__ import annotations

import logging
import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

LOGGER = logging.getLogger(__name__)

TOOLCHAINS_ENABLED: bool = (
    os.getenv("POD_WORKER_TOOLCHAINS_ENABLED", "true").strip().lower()
    in {"1", "true", "yes", "on"}
)
TOOLCHAIN_TIMEOUT_SECONDS: float = max(
    1.0,
    float(os.getenv("POD_WORKER_TOOLCHAIN_TIMEOUT_SECONDS", "60")),
)


@dataclass(frozen=True, slots=True)
class ToolchainCheckResult:
    language: str
    passed: bool
    compiler_found: bool
    output: str


def _safe_temp_filename(filename: str | None, fallback_ext: str) -> str:
    """Validate and resolve a single basename filename inside the temp workspace."""
    if not filename:
        return f"main{fallback_ext}"
    raw = str(filename).strip()
    if not raw:
        return f"main{fallback_ext}"
    if "\x00" in raw or raw.startswith(("/", "\\")) or ":" in raw:
        raise ValueError(f"invalid toolchain filename: {filename!r}")
    parts = [part for part in re.split(r"[/\\]+", raw) if part not in {"", "."}]
    if not parts or any(part == ".." for part in parts):
        raise ValueError(f"invalid toolchain filename traversal: {filename!r}")
    return parts[-1]


def _run_toolchain_command(argv: list[str], language: str) -> ToolchainCheckResult:
    """Execute a local syntax/lint command with bounded timeout."""
    try:
        res = subprocess.run(
            argv,
            capture_output=True,
            text=True,
            check=False,
            timeout=TOOLCHAIN_TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired:
        LOGGER.warning(
            "toolchain check timed out after %ss for language=%s",
            TOOLCHAIN_TIMEOUT_SECONDS,
            language,
        )
        return ToolchainCheckResult(
            language=language,
            passed=False,
            compiler_found=True,
            output=f"Toolchain check timed out after {TOOLCHAIN_TIMEOUT_SECONDS:g}s",
        )
    return ToolchainCheckResult(
        language=language,
        passed=(res.returncode == 0),
        compiler_found=True,
        output=res.stderr or res.stdout,
    )


_TOOLCHAIN_EXTENSIONS: dict[str, str] = {
    "python": ".py",
    "javascript": ".js",
    "typescript": ".ts",
    "ruby": ".rb",
    "php": ".php",
    "c": ".c",
    "cpp": ".cpp",
    "rust": ".rs",
    "go": ".go",
    "zig": ".zig",
    "java": ".java",
    "csharp": ".cs",
    "scala": ".scala",
    "kotlin": ".kt",
    "haskell": ".hs",
    "ocaml": ".ml",
    "julia": ".jl",
}


def _toolchain_command_for(lang: str, file_path: str, tmpdir: str) -> list[str] | None:
    if lang == "python":
        py_bin = "python3" if shutil.which("python3") else ("python" if shutil.which("python") else None)
        return [py_bin, "-m", "py_compile", file_path] if py_bin else None
    static_commands: dict[str, list[str]] = {
        "javascript": ["node", "--check", file_path],
        "typescript": ["tsc", "--noEmit", file_path],
        "go": ["go", "vet", file_path],
        "rust": ["rustc", "--crate-type=lib", "--emit=metadata", "--out-dir", tmpdir, file_path],
        "c": ["gcc", "-fsyntax-only", file_path],
        "cpp": ["g++", "-fsyntax-only", file_path],
        "java": ["javac", file_path],
        "haskell": ["ghc", "-fno-code", file_path],
        "ocaml": ["ocamlc", "-c", file_path],
    }
    argv = static_commands.get(lang)
    return argv if (argv is not None and shutil.which(argv[0])) else None


def run_toolchain_check(
    language: str, source_code: str, filename: str | None = None
) -> ToolchainCheckResult:
    """Run pre-flight syntax/compiler check for *language* using available local toolchains.

    Returns ToolchainCheckResult with compiler_found=False if toolchain binary is absent.
    """
    lang = language.strip().lower()
    if not TOOLCHAINS_ENABLED or not source_code or not source_code.strip():
        return ToolchainCheckResult(
            language=lang,
            passed=True,
            compiler_found=False,
            output="Toolchain disabled or empty source",
        )

    ext = _TOOLCHAIN_EXTENSIONS.get(lang, ".txt")
    file_name = _safe_temp_filename(filename, ext)
    if lang == "java":
        m = re.search(r"public\s+class\s+(\w+)", source_code)
        if m:
            file_name = f"{m.group(1)}.java"

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_root = Path(tmpdir).resolve()
        candidate_path = (tmp_root / file_name).resolve()
        if not candidate_path.is_relative_to(tmp_root):
            raise ValueError(f"filename escapes temporary workspace: {filename!r}")
        file_path = str(candidate_path)
        candidate_path.write_text(source_code, encoding="utf-8")
        argv = _toolchain_command_for(lang, file_path, tmpdir)
        if argv is not None:
            return _run_toolchain_command(argv, lang)

    return ToolchainCheckResult(
        language=lang,
        passed=True,
        compiler_found=False,
        output="Compiler not installed on local host",
    )

"""RQCA Agent helpers for sandboxed runtime QC.

Cohesive helper submodules:
- ``rqca_classification``  : artifact classification and dependency filtering.
- ``rqca_sandbox_commands``: bundle unpacking, workspace staging, test-command
                             selection, and hardened compose YAML generation.
- ``rqca_report_builders`` : HTML/Node smoke checks, verdict selection, and
                             structured report builders.
- ``rqca_checks``          : browser smoke and TypeScript compile pre-gates.

All runtime tables, sandbox execution entrypoints, and helper symbols remain
exported from this module so existing imports and monkeypatches continue to
reach the live call sites.
"""
from __future__ import annotations

import asyncio
import shlex
import tempfile
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .rqca_checks import (  # noqa: F401
    _maybe_browser_smoke,
    _maybe_typescript_compile_check,
    run_typescript_compile_check,
)
from .rqca_classification import (  # noqa: F401
    _GUI_TOOLKITS,
    _INTERACTIVE_INPUT_MARKERS,
    _NODE_BUILTIN_MODULES,
    _SERVER_APP_RUN_FRAMEWORKS,
    _SERVER_MARKERS,
    _SERVER_SOURCE_MARKERS,
    _STDLIB_PREFIXES,
    _SYNTAX_ONLY_COMMANDS,
    _TEST_FRAMEWORK_TOKENS,
    _classify_artifact,
    _is_gui_artifact,
    _is_interactive_artifact,
    _is_library_artifact,
    _is_server_artifact,
    _provisioned_package_index,
    _split_test_dependencies,
    _unmet_dependencies,
    classify_unmet_dependencies,
    strip_local_bundle_dependencies,
)
from .rqca_report_builders import (  # noqa: F401
    RQCA_HARNESS_VERSION,
    RQCA_SCHEMA_VERSION,
    _artifact_smoke_failure_report,
    _build_artifact_smoke_report,
    _cross_file_consistency_report,
    _dry_run_report,
    _extract_inline_scripts,
    _HtmlArtifactParser,
    _merge_browser_smoke_pass,
    _node_syntax_check,
    _parse_html_artifact,
    _sandbox_verdict,
    _skipped_report,
    _timeout_report,
)
from .rqca_sandbox_commands import (  # noqa: F401
    _BROWSER_SMOKE_COMMAND,
    _BROWSER_SMOKE_LANGUAGES,
    _BROWSER_SMOKE_RESULT_PREFIX,
    _BROWSER_SMOKE_UNSUPPORTED_EXIT,
    _BUNDLE_FILE_PATTERN,
    _DEFAULT_TEST_COMMAND_TEMPLATES,
    _HTML_EXTENSIONS,
    _MAX_MEMORY_MB,
    _MAX_TIMEOUT_SECONDS,
    _NODE_CHECK_LANGUAGES,
    _RUNNER_TOKENS,
    _SAFE_TREE_SEGMENT_RE,
    _SCRIPT_EXTENSIONS,
    _SERVICE_NAME_RE,
    _SOURCE_CODE_LEAD_KEYWORDS,
    _SOURCE_CODE_MARKERS,
    _TS_COMPILE_CHECK_COMMAND,
    _TS_EXTERNAL_DEPS_STUB_SCRIPT,
    _TS_STUBBED_DEPS_SENTINEL,
    _USAGE_RUNNER_TOKENS,
    _VENDORED_TEST_COMMAND,
    _artifact_extension,
    _artifact_kind,
    _browser_page_in_bundle,
    _build_rqca_compose_yml,
    _bundle_tree_files,
    _default_run_command,
    _extract_stubbed_deps_from_stderr,
    _fixture_content,
    _has_makefile_test_target,
    _invocation_from_usage_example,
    _looks_like_shell_invocation,
    _parse_browser_smoke_result,
    _resolve_test_command,
    _safe_service_name,
    _select_sandbox_command,
    _stage_rqca_workspace,
    _test_filename_for_language,
    _unbundle_source,
    _vendored_framework_satisfies,
)
from .sandbox_exec import (
    MAX_MEMORY_MB as _SHARED_MAX_MEMORY_MB,  # noqa: F401
)
from .sandbox_exec import (
    MAX_TIMEOUT_SECONDS as _SHARED_MAX_TIMEOUT_SECONDS,  # noqa: F401
)
from .sandbox_exec import (
    run_compose_in_sandbox,
    run_in_sandbox,
    sandbox_executor_url,
    workspace_root,
)

# --- Language runtimes -----------------------------------------------------
#
# One table per language: the image to run in, and the complete shell snippet
# that turns the artifact into a running program. `{filename}` is the generated
# file, `{stem}` its basename without extension (JVM languages need the class
# name). Anything not listed here returns DRY_RUN rather than executing.
#
# Constraints every command must respect, all of them enforced by
# SANDBOX_SECURITY_FLAGS and each one having broken a language during bring-up:
#   * /workspace is READ-ONLY -- build output and caches go under /tmp
#     (SANDBOX_BUILD_DIR), the only writable+executable location.
#   * There is no network, so nothing may fetch a compiler, package or toolchain
#     at run time.
#   * HOME is not writable, so toolchains that scribble into it (go, ghc,
#     kotlinc, julia, R, zig) need it pointed at /tmp explicitly.
_LANGUAGE_RUNTIMES: dict[str, dict[str, Any]] = {
    # -- interpreted ---------------------------------------------------------
    "python": {
        "base_image": "python:3.11-slim",
        "run_command": "python /workspace/{filename}",
    },
    "javascript": {
        "base_image": "node:20-slim",
        "run_command": "node /workspace/{filename}",
    },
    "typescript": {
        "base_image": "denoland/deno:latest@sha256:b429777c3dcff34a6488f365a1537db1640b2d48379b60f5e6206be034472463",
        "run_command": (
            "env HOME=/tmp DENO_DIR=/tmp/deno deno run --quiet --sloppy-imports /workspace/{filename}"
        ),
    },
    "ruby": {
        "base_image": "ruby:3.3-slim",
        "run_command": "ruby /workspace/{filename}",
    },
    "php": {
        "base_image": "php:8.3-cli",
        "run_command": (
            "grep -qF '<?php' /workspace/{filename} "
            "&& php -l /workspace/{filename} > /dev/null "
            "&& php /workspace/{filename}"
        ),
    },
    "r": {
        "base_image": "r-base:4.4.1",
        "run_command": "env HOME=/tmp Rscript /workspace/{filename}",
    },
    "julia": {
        "base_image": "julia:1.10",
        "run_command": (
            "env HOME=/tmp JULIA_DEPOT_PATH=/tmp/.julia julia /workspace/{filename}"
        ),
    },
    "ocaml": {
        "base_image": "ocaml/opam:debian-12-ocaml-5.1@sha256:441d5fcf1d8d9d1ffab06b651f6bf9f87c4562c3b9d7adf774dbb876d503acc5",
        "run_command": (
            "export HOME=/tmp; export PATH=/home/opam/.opam/5.1/bin:$PATH; "
            "mkdir -p /tmp/oc; cp /workspace/*.ml /workspace/*.mli /tmp/oc/ 2>/dev/null || true; "
            'srcs=""; for f in /tmp/oc/*.ml; do [ -f "$f" ] || continue; '
            'b=$(basename "$f"); [ "$b" = "{filename}" ] && continue; '
            'case "$b" in test_*|*_test.ml|*_tests.ml|*Test.ml) continue;; esac; '
            'iface="$(dirname "$f")/$(basename "$f" .ml).mli"; '
            '[ -f "$iface" ] && srcs="$srcs $iface"; srcs="$srcs $f"; done; '
            "ocamlc -I /tmp/oc -o /tmp/a.out $srcs /tmp/oc/{filename} && /tmp/a.out"
        ),
    },
    # -- compiled ------------------------------------------------------------
    "c": {
        "base_image": "gcc:13-bookworm",
        "run_command": (
            'srcs="/workspace/{filename}"; '
            'for f in /workspace/*.c; do [ -f "$f" ] || continue; '
            'b=$(basename "$f"); [ "$b" = "{filename}" ] && continue; '
            'case "$b" in test_*|*_test.c|*_tests.c|*Test.c) continue;; esac; '
            "grep -Eq '^[[:space:]]*int[[:space:]]+main[[:space:]]*\\(' \"$f\" && continue; "
            'srcs="$srcs $f"; done; '
            "gcc -Wall -Wextra -I/workspace -o /tmp/a.out $srcs && /tmp/a.out"
        ),
    },
    "cpp": {
        "base_image": "gcc:13-bookworm",
        "run_command": (
            'srcs="/workspace/{filename}"; '
            'for f in /workspace/*.cpp /workspace/*.cc /workspace/*.cxx; do '
            '[ -f "$f" ] || continue; '
            'b=$(basename "$f"); [ "$b" = "{filename}" ] && continue; '
            'case "$b" in test_*|*_test.*|*_tests.*|*Test.*) continue;; esac; '
            "grep -Eq '^[[:space:]]*int[[:space:]]+main[[:space:]]*\\(' \"$f\" && continue; "
            'srcs="$srcs $f"; done; '
            "g++ -std=c++20 -Wall -Wextra -I/workspace -o /tmp/a.out $srcs && /tmp/a.out"
        ),
    },
    "c++": {
        "base_image": "gcc:13-bookworm",
        "run_command": (
            'srcs="/workspace/{filename}"; '
            'for f in /workspace/*.cpp /workspace/*.cc /workspace/*.cxx; do '
            '[ -f "$f" ] || continue; '
            'b=$(basename "$f"); [ "$b" = "{filename}" ] && continue; '
            'case "$b" in test_*|*_test.*|*_tests.*|*Test.*) continue;; esac; '
            "grep -Eq '^[[:space:]]*int[[:space:]]+main[[:space:]]*\\(' \"$f\" && continue; "
            'srcs="$srcs $f"; done; '
            "g++ -std=c++20 -Wall -Wextra -I/workspace -o /tmp/a.out $srcs && /tmp/a.out"
        ),
    },
    "rust": {
        "base_image": "rust:1.78-slim-bookworm",
        "run_command": "rustc /workspace/{filename} -o /tmp/a.out && /tmp/a.out",
    },
    "go": {
        "base_image": "golang:1.22-bookworm",
        "run_command": (
            "env HOME=/tmp GOCACHE=/tmp/gocache "
            "go build -o /tmp/a.out /workspace/{filename} && /tmp/a.out"
        ),
    },
    "zig": {
        "base_image": "thefactory/sandbox-zig:1",
        "run_command": (
            "env HOME=/tmp zig run /workspace/{filename} "
            "--cache-dir /tmp/zig-cache --global-cache-dir /tmp/zig-global"
        ),
    },
    "haskell": {
        "base_image": "haskell:9.6-slim",
        "run_command": (
            "env HOME=/tmp ghc -v0 -i/workspace -outputdir /tmp -o /tmp/a.out /workspace/{filename} "
            "&& /tmp/a.out"
        ),
    },
    # -- JVM: the entry class is the filename stem ---------------------------
    "java": {
        "base_image": "eclipse-temurin:21-jdk",
        "run_command": "javac -d /tmp /workspace/{filename} && java -cp /tmp {stem}",
    },
    "kotlin": {
        "base_image": "thefactory/sandbox-test-kotlin:1",
        "run_command": (
            "env HOME=/tmp kotlinc /workspace/{filename} -include-runtime -d /tmp/a.jar "
            "&& java -jar /tmp/a.jar"
        ),
    },
    # -- licence-free subset runtimes ----------------------------------------
    "matlab": {
        "base_image": "gnuoctave/octave:9.2.0@sha256:100d394c57b86469748d26ddafcf73a1074338a66dabcababe2e4e05146772b9",
        "run_command": (
            "env HOME=/tmp octave --no-gui --no-history -q /workspace/{filename}"
        ),
        "runtime_substitute": "octave",
        "verified_scope": "matlab-subset",
    },
    "mathematica": {
        "base_image": "thefactory/sandbox-mathematica:1",
        "run_command": "env HOME=/tmp mathics --quiet --file /workspace/{filename}",
        "runtime_substitute": "mathics",
        "verified_scope": "wolfram-language-subset",
        "failure_patterns": ["Syntax::"],
    },
    "scala": {
        "base_image": "sbtscala/scala-sbt:eclipse-temurin-jammy-21.0.2_13_1.9.9_3.4.0@sha256:6a1a1c8f9881cf4d2b9963cb9945e6209087538e79d9237072c6ef09ca4c3ef6",
        "run_command": (
            "env HOME=/tmp scalac -d /tmp /workspace/{filename} "
            "&& env HOME=/tmp scala -cp /tmp {stem}"
        ),
    },
}

for _csharp_key in ("csharp", "c#"):
    _LANGUAGE_RUNTIMES[_csharp_key] = {
        "base_image": "thefactory/sandbox-csharp:1",
        "run_command": "/opt/factory/run-program /workspace/{filename}",
    }

#: Images not published by Docker Official Images or the language's own vendor.
_UNOFFICIAL_IMAGE_LANGUAGES = frozenset({"kotlin", "scala", "zig", "ocaml"})
_ALL_LIVE_LANGUAGES = frozenset(_LANGUAGE_RUNTIMES)

#: Factory-built images with a test framework vendored in (see deploy/sandbox-images).
_VENDORED_TEST_RUNTIMES: dict[str, dict[str, Any]] = {
    "java": {"image": "thefactory/sandbox-test-java:1", "frameworks": ("junit",)},
    "kotlin": {
        "image": "thefactory/sandbox-test-kotlin:1",
        "frameworks": ("kotlin-test", "kotlin.test", "junit"),
    },
    "scala": {"image": "thefactory/sandbox-test-scala:1", "frameworks": ("scalatest", "scalactic")},
    "php": {"image": "thefactory/sandbox-test-php:1", "frameworks": ("phpunit",)},
    "r": {"image": "thefactory/sandbox-test-r:1", "frameworks": ("testthat",)},
    "python": {"image": "thefactory/sandbox-test-python:1", "frameworks": ("pytest",)},
    "javascript": {
        "image": "thefactory/sandbox-test-node:1",
        "frameworks": ("vitest", "jsdom", "vite", "@types/"),
    },
    "typescript": {
        "image": "thefactory/sandbox-test-node:1",
        "frameworks": ("vitest", "jsdom", "typescript", "vite", "@types/", "@vitejs/"),
    },
    "csharp": {"image": "thefactory/sandbox-csharp:1", "frameworks": ("xunit", "microsoft.net.test.sdk")},
    "c#": {"image": "thefactory/sandbox-csharp:1", "frameworks": ("xunit", "microsoft.net.test.sdk")},
    "go": {"image": "thefactory/sandbox-test-go:1", "frameworks": ("testing", "go-test")},
}

_BROWSER_SMOKE_IMAGE = "thefactory/sandbox-test-node:1"


def _compose_available() -> bool:
    """True when the docker CLI has a working ``compose`` subcommand."""
    import shutil  # noqa: PLC0415
    import subprocess  # noqa: PLC0415

    docker_bin = shutil.which("docker")
    if not docker_bin:
        return False
    try:
        completed = subprocess.run(  # noqa: S603
            [docker_bin, "compose", "version"],
            capture_output=True,
            check=False,
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return completed.returncode == 0


async def _check_docker_available(docker_bin: str = "docker") -> bool:
    """True when the sandbox executor can run containers."""
    from .sandbox_exec import check_docker_available

    return await check_docker_available(docker_bin=docker_bin)


def _vendored_test_runtime(language: str, settings: Any) -> dict[str, Any] | None:
    if not bool(getattr(settings, "sandbox_vendored_test_images_enabled", False)):
        return None
    return _VENDORED_TEST_RUNTIMES.get(str(language or "").strip().lower())


async def run_runtime_qc(
    *,
    mission_id: str,
    generated_output: dict[str, Any],
    testdata_manifest: dict[str, Any],
    integration_tests: dict[str, Any] | None,
    language: str,
    settings: Any,
) -> dict[str, Any]:
    consistency = _cross_file_consistency_report(
        mission_id=mission_id, generated_output=generated_output, language=language
    )
    if consistency is not None:
        return consistency
    ts_compile = await _maybe_typescript_compile_check(
        mission_id=mission_id,
        generated_output=generated_output,
        language=language,
        settings=settings,
        testdata_manifest=testdata_manifest,
    )
    if ts_compile is not None:
        return ts_compile
    smoke = await _maybe_browser_smoke(
        mission_id=mission_id,
        generated_output=generated_output,
        language=language,
        settings=settings,
    )
    if smoke is not None and smoke["verdict"] == "FAIL":
        return smoke
    report = await _run_runtime_qc_core(
        mission_id=mission_id,
        generated_output=generated_output,
        testdata_manifest=testdata_manifest,
        integration_tests=integration_tests,
        language=language,
        settings=settings,
    )
    if smoke is not None:
        return _merge_browser_smoke_pass(smoke, report)
    return report


async def _run_runtime_qc_core(
    *,
    mission_id: str,
    generated_output: dict[str, Any],
    testdata_manifest: dict[str, Any],
    integration_tests: dict[str, Any] | None,
    language: str,
    settings: Any,
) -> dict[str, Any]:
    normalized_language = str(language or generated_output.get("language") or "python").lower()
    filename = str(generated_output.get("filename") or f"output.{normalized_language}")
    code, bundle_siblings = _unbundle_source(
        str(generated_output.get("generated_code") or ""), filename
    )
    bundle_tree = _bundle_tree_files(str(generated_output.get("generated_code") or ""))
    if not code.strip():
        return _skipped_report(
            mission_id=mission_id,
            language=normalized_language,
            filename=filename,
            reason="No generated code artifact to execute.",
        )
    artifact_smoke = await _build_artifact_smoke_report(
        code=code,
        filename=filename,
        language=normalized_language,
        settings=settings,
    )
    if artifact_smoke.get("verdict") in {"FAIL", "TIMEOUT"}:
        return _artifact_smoke_failure_report(
            mission_id=mission_id,
            language=normalized_language,
            filename=filename,
            artifact_smoke=artifact_smoke,
        )
    if _artifact_kind(filename, normalized_language) == "html":
        return _dry_run_report(
            mission_id=mission_id,
            language=normalized_language,
            filename=filename,
            testdata_manifest=testdata_manifest,
            reason="HTML browser smoke unavailable in orchestrator runtime.",
            artifact_smoke=artifact_smoke,
        )
    if normalized_language not in _ALL_LIVE_LANGUAGES:
        return _dry_run_report(
            mission_id=mission_id,
            language=normalized_language,
            filename=filename,
            testdata_manifest=testdata_manifest,
            reason=f"Live execution not supported for {normalized_language}.",
            artifact_smoke=artifact_smoke,
        )
    docker_bin = str(getattr(settings, "docker_bin", "docker") or "docker")
    if not await _check_docker_available(docker_bin):
        return _dry_run_report(
            mission_id=mission_id,
            language=normalized_language,
            filename=filename,
            testdata_manifest=testdata_manifest,
            reason="Docker not available.",
            artifact_smoke=artifact_smoke,
        )
    prov_manifest: Mapping[str, Any] | None = None
    if isinstance(generated_output.get("provisioning_manifest"), Mapping):
        prov_manifest = generated_output["provisioning_manifest"]
    elif isinstance(testdata_manifest.get("provisioning_manifest"), Mapping):
        prov_manifest = testdata_manifest["provisioning_manifest"]
    if prov_manifest is not None and "provisioning_manifest" not in testdata_manifest:
        testdata_manifest = {**testdata_manifest, "provisioning_manifest": dict(prov_manifest)}

    bundle_raw = str(generated_output.get("generated_code") or "")
    filtered_deps = strip_local_bundle_dependencies(
        generated_output.get("dependencies"), bundle_raw
    )
    declared_dependencies, test_only_dependencies = _split_test_dependencies(
        normalized_language, filtered_deps, code
    )
    artifact_class = _classify_artifact(
        dependencies=declared_dependencies,
        generated_code=code,
        generated_output=generated_output if isinstance(generated_output, dict) else None,
    )
    test_code = str((integration_tests or {}).get("test_code") or "")
    unavailable_test_dependencies = [
        dependency
        for dependency in _unmet_dependencies(
            normalized_language,
            test_only_dependencies,
            provisioning_manifest=prov_manifest,
        )
        if not _vendored_framework_satisfies(normalized_language, dependency, settings)
    ]
    if unavailable_test_dependencies and test_code.strip():
        testdata_manifest = {
            **testdata_manifest,
            "tests_not_run_reason": (
                "generated tests need test frameworks the offline sandbox image does "
                f"not provide: {', '.join(sorted(unavailable_test_dependencies))}"
            ),
        }
        test_code = ""
    test_filename = (
        _test_filename_for_language(filename, normalized_language)
        if test_code.strip()
        else ""
    )
    if normalized_language in {"c", "cpp", "c++"} and _has_makefile_test_target(
        bundle_tree, bundle_siblings
    ):
        testdata_manifest = {
            **testdata_manifest,
            "base_image": testdata_manifest.get("base_image")
            or (_LANGUAGE_RUNTIMES.get(normalized_language) or {}).get("base_image"),
            "run_command": (
                "mkdir -p /tmp/work && cp -R /workspace/. /tmp/work/ && cd /tmp/work && make test"
            ),
            "verified_scope": f"{normalized_language}-tests",
            "makefile_test": True,
        }
    test_command = (
        str(testdata_manifest["run_command"])
        if testdata_manifest.get("makefile_test")
        else _resolve_test_command(
            filename=filename,
            test_filename=test_filename,
            language=normalized_language,
            settings=settings,
        )
    )
    syntax_command = _SYNTAX_ONLY_COMMANDS.get(normalized_language)
    if artifact_class in {"gui", "library", "server", "interactive"}:
        if test_command:
            testdata_manifest = {
                **testdata_manifest,
                "base_image": testdata_manifest.get("base_image")
                or (_LANGUAGE_RUNTIMES.get(normalized_language) or {}).get("base_image"),
                "run_command": test_command,
                "verified_scope": f"{normalized_language}-tests",
                "artifact_class": artifact_class,
            }
        elif syntax_command:
            testdata_manifest = {
                **testdata_manifest,
                "base_image": testdata_manifest.get("base_image")
                or (_LANGUAGE_RUNTIMES.get(normalized_language) or {}).get("base_image"),
                "run_command": syntax_command.format(filename=filename),
                "install_commands": [],
                "verified_scope": f"{normalized_language}-syntax-only",
                "artifact_class": artifact_class,
            }
        else:
            return _dry_run_report(
                mission_id=mission_id,
                language=normalized_language,
                filename=filename,
                testdata_manifest=testdata_manifest,
                reason=(
                    f"{artifact_class} artifact cannot be executed to completion "
                    "in this sandbox"
                ),
                artifact_smoke=artifact_smoke,
            )

    elif unmet := _unmet_dependencies(
        normalized_language,
        declared_dependencies,
        provisioning_manifest=prov_manifest,
    ):
        unmet_reasons = classify_unmet_dependencies(
            normalized_language,
            unmet,
            provisioning_manifest=prov_manifest,
        )
        formatted = ", ".join(
            f"{name} ({unmet_reasons.get(name, 'not_in_registry')})"
            for name in sorted(unmet)
        )
        return _dry_run_report(
            mission_id=mission_id,
            language=normalized_language,
            filename=filename,
            testdata_manifest=testdata_manifest,
            reason=(
                "artifact requires dependencies that cannot be installed in an "
                f"offline sandbox: {formatted}"
            ),
            artifact_smoke=artifact_smoke,
            unmet_dependency_reasons=unmet_reasons,
        )

    derived_args = _invocation_from_usage_example(
        generated_output.get("usage_example"), filename
    )
    if derived_args and not testdata_manifest.get("invocation_args"):
        testdata_manifest = {**testdata_manifest, "invocation_args": derived_args}

    runtime = _LANGUAGE_RUNTIMES.get(normalized_language)
    if runtime is not None:
        stem = Path(filename).stem
        testdata_manifest = {**testdata_manifest}
        testdata_manifest.setdefault("base_image", runtime["base_image"])
        testdata_manifest.setdefault(
            "run_command", runtime["run_command"].format(filename=filename, stem=stem)
        )
        for carried in ("failure_patterns", "runtime_substitute", "verified_scope"):
            if runtime.get(carried) is not None:
                testdata_manifest.setdefault(carried, runtime[carried])

    result = await _execute_in_sandbox(
        docker_bin=docker_bin,
        mission_id=mission_id,
        filename=filename,
        code=code,
        test_code=test_code,
        testdata_manifest=testdata_manifest,
        language=normalized_language,
        settings=settings,
        bundle_siblings=bundle_siblings,
        bundle_tree=bundle_tree,
    )
    result["artifact_smoke"] = artifact_smoke
    return result


async def _execute_in_sandbox(
    *,
    docker_bin: str,
    mission_id: str,
    filename: str,
    code: str,
    test_code: str,
    testdata_manifest: dict[str, Any],
    language: str,
    settings: Any = None,
    bundle_siblings: dict[str, str] | None = None,
    bundle_tree: dict[str, str] | None = None,
) -> dict[str, Any]:
    base_image = str(testdata_manifest.get("base_image") or "python:3.11-slim")
    test_filename = (
        _test_filename_for_language(filename, language) if test_code.strip() else ""
    )
    run_command, tests_selected = _select_sandbox_command(
        filename=filename,
        test_filename=test_filename,
        language=language,
        settings=settings,
        testdata_manifest=testdata_manifest,
    )
    vendored = _vendored_test_runtime(language, settings) if tests_selected else None
    if vendored is not None and run_command.startswith("/opt/factory/run-tests"):
        base_image = str(vendored["image"])
    install_commands = [
        str(command) for command in (testdata_manifest.get("install_commands") or [])[:10]
    ]
    try:
        timeout = int(testdata_manifest.get("timeout_seconds") or 30)
    except (TypeError, ValueError):
        timeout = 30
    try:
        memory_mb = int(testdata_manifest.get("memory_limit_mb") or 256)
    except (TypeError, ValueError):
        memory_mb = 256
    timeout = max(1, min(timeout, _MAX_TIMEOUT_SECONDS))
    memory_mb = max(64, min(memory_mb, _MAX_MEMORY_MB))
    started_at = datetime.now(UTC).isoformat()
    multi_container = bool(testdata_manifest.get("multi_container"))
    single_container_exit_code: int | None = None
    with tempfile.TemporaryDirectory(
        prefix=f"hgr-rqca-{mission_id[:8]}-", dir=workspace_root()
    ) as tmpdir:
        workspace = Path(tmpdir)
        raw_args = testdata_manifest.get("invocation_args")
        invocation_args = [str(a) for a in raw_args] if isinstance(raw_args, list) else []
        await asyncio.to_thread(
            _stage_rqca_workspace,
            tmpdir=tmpdir,
            filename=filename,
            code=code,
            test_code=test_code,
            testdata_manifest=testdata_manifest,
            bundle_siblings=bundle_siblings,
            bundle_tree=bundle_tree,
            language=language,
        )

        if multi_container and testdata_manifest.get("services") and (
            sandbox_executor_url() or not _compose_available()
        ):
            return _dry_run_report(
                mission_id=mission_id,
                language=language,
                filename=filename,
                testdata_manifest=testdata_manifest,
                reason=(
                    "Multi-container runtime QC needs the docker compose plugin "
                    "and cannot run when SANDBOX_EXECUTOR_URL isolates docker.sock."
                ),
            )

        if multi_container and testdata_manifest.get("services"):
            raw_services = testdata_manifest.get("services") or []
            services_with_command: list[Any] = []
            for idx, svc in enumerate(raw_services):
                if idx == 0 and isinstance(svc, dict) and not svc.get("command"):
                    svc = {**svc, "command": run_command}
                services_with_command.append(svc)
            compose_manifest = {**testdata_manifest, "services": services_with_command}
            compose_yml = _build_rqca_compose_yml(
                mission_id=mission_id,
                filename=filename,
                code_tmpdir=tmpdir,
                testdata_manifest=compose_manifest,
            )
            compose_file = workspace / "docker-compose.rqca.yml"
            compose_file.write_text(compose_yml, encoding="utf-8")
            services = services_with_command
            runner_name = (
                _safe_service_name(
                    services[0].get("name") if isinstance(services[0], dict) else None,
                    "svc0",
                )
                if services else "svc0"
            )
            sandbox_result = await run_compose_in_sandbox(
                docker_bin=docker_bin,
                compose_file=compose_file,
                runner_service=runner_name,
                timeout_seconds=timeout,
                memory_mb=memory_mb,
            )
            if sandbox_result.infrastructure_error:
                return _dry_run_report(
                    mission_id=mission_id,
                    language=language,
                    filename=filename,
                    testdata_manifest=testdata_manifest,
                    reason=f"sandbox infrastructure error: {sandbox_result.infrastructure_error}",
                )
            if sandbox_result.timed_out:
                return _timeout_report(
                    mission_id=mission_id,
                    language=language,
                    filename=filename,
                    timeout_seconds=timeout,
                    started_at=started_at,
                )
            stdout_bytes = sandbox_result.stdout.encode("utf-8", errors="replace")
            stderr_bytes = sandbox_result.stderr.encode("utf-8", errors="replace")
            single_container_exit_code = sandbox_result.exit_code
        else:
            install_script = "#!/bin/sh\nset -e\n" + "\n".join(install_commands)
            (workspace / "install.sh").write_text(install_script, encoding="utf-8")
            invoked_command = run_command
            if invocation_args and not tests_selected:
                invoked_command = run_command + " " + " ".join(
                    shlex.quote(argument) for argument in invocation_args
                )
            full_command = (
                f"sh /workspace/install.sh && {invoked_command}"
                if install_commands
                else invoked_command
            )
            prov_manifest = testdata_manifest.get("provisioning_manifest")
            sandbox_kwargs: dict[str, Any] = {
                "docker_bin": docker_bin,
                "workspace_dir": tmpdir,
                "base_image": base_image,
                "command": full_command,
                "timeout_seconds": timeout,
                "memory_mb": memory_mb,
            }
            if isinstance(prov_manifest, Mapping):
                cache_dir = str(prov_manifest.get("dep_cache_dir") or "").strip()
                if cache_dir:
                    sandbox_kwargs["deps_dir"] = cache_dir
                offline_env = prov_manifest.get("offline_env")
                if isinstance(offline_env, Mapping) and offline_env:
                    sandbox_kwargs["env_vars"] = {
                        str(k): str(v) for k, v in offline_env.items()
                    }
            sandbox_result = await run_in_sandbox(**sandbox_kwargs)
            if sandbox_result.infrastructure_error:
                return _dry_run_report(
                    mission_id=mission_id,
                    language=language,
                    filename=filename,
                    testdata_manifest=testdata_manifest,
                    reason=f"sandbox infrastructure error: {sandbox_result.infrastructure_error}",
                )
            if sandbox_result.timed_out:
                return _timeout_report(
                    mission_id=mission_id,
                    language=language,
                    filename=filename,
                    timeout_seconds=timeout,
                    started_at=started_at,
                )
            stdout_bytes = sandbox_result.stdout.encode("utf-8", errors="replace")
            stderr_bytes = sandbox_result.stderr.encode("utf-8", errors="replace")
            single_container_exit_code = sandbox_result.exit_code
    exit_code = int(single_container_exit_code or 0)
    expected_exit_code = int(testdata_manifest.get("expected_exit_code") or 0)
    exit_matched = exit_code == expected_exit_code
    exercised = bool(testdata_manifest.get("invocation_args")) or tests_selected
    syntax_only = (
        str(testdata_manifest.get("verified_scope") or "").endswith("syntax-only")
        and not tests_selected
    )

    full_stdout = stdout_bytes.decode("utf-8", errors="replace")
    full_stderr_raw = stderr_bytes.decode("utf-8", errors="replace")
    full_stderr, external_deps_stubbed = _extract_stubbed_deps_from_stderr(full_stderr_raw)

    matched_failure_pattern: str | None = None
    raw_patterns = testdata_manifest.get("failure_patterns") or []
    if isinstance(raw_patterns, (list, tuple)):
        combined_output = full_stdout + full_stderr
        for pattern in raw_patterns:
            if str(pattern) and str(pattern) in combined_output:
                matched_failure_pattern = str(pattern)
                break

    from .rqca_repair import summarize_diagnostics

    diag = summarize_diagnostics(full_stderr, full_stdout, exit_code=exit_code)
    verdict, passed, not_exercised_note = _sandbox_verdict(
        exit_matched=exit_matched,
        exercised=exercised,
        syntax_only=syntax_only,
        matched_failure_pattern=matched_failure_pattern,
    )
    report: dict[str, Any] = {
        "schema_version": RQCA_SCHEMA_VERSION,
        "mission_id": mission_id,
        "verdict": verdict,
        "passed": passed,
        "execution_type": "docker_live",
        "exit_code": exit_code,
        "expected_exit_code": expected_exit_code,
        "stdout_preview": full_stdout[:6000],
        "stderr_preview": full_stderr[:4000],
        "stdout_total_chars": len(full_stdout),
        "stderr_total_chars": len(full_stderr),
        "diagnostic_error_count": diag["error_count"],
        "diagnostic_errors_by_file": diag["errors_by_file"],
        "base_image": base_image,
        "base_image_official": language.strip().lower() not in _UNOFFICIAL_IMAGE_LANGUAGES,
        "verified_scope_detail": (
            "tests"
            if tests_selected
            else ("syntax_only" if syntax_only else ("executed" if exercised else "started_only"))
        ),
        "artifact_class": testdata_manifest.get("artifact_class"),
        "invocation_args": testdata_manifest.get("invocation_args") or [],
        "not_exercised_note": not_exercised_note,
        "tests_not_run_reason": testdata_manifest.get("tests_not_run_reason"),
        "runtime_substitute": testdata_manifest.get("runtime_substitute"),
        "verified_scope": testdata_manifest.get("verified_scope") or language.strip().lower(),
        "failed_on_pattern": matched_failure_pattern,
        "language": language,
        "filename": filename,
        "timeout_seconds": timeout,
        "memory_limit_mb": memory_mb,
        "started_at": started_at,
        "completed_at": datetime.now(UTC).isoformat(),
        "source": "live_execution",
    }
    if external_deps_stubbed:
        report["external_deps_stubbed"] = external_deps_stubbed
    return report

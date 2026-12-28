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
    _clamp_sandbox_limits,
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
_PINNED_OFFICIAL_IMAGE_DIGESTS: dict[str, str] = {
    "python:3.11-slim": "python:3.11-slim@sha256:9a7765b36773a37061455b332f18e265e7f58f6fea9c419a550d2a8b0e9db834",
    "node:20-slim": "node:20-slim@sha256:2cf067cfed83d5ea958367df9f966191a942351a2df77d6f0193e162b5febfc0",
    "ruby:3.3-slim": "ruby:3.3-slim@sha256:235852a5d3529a82660db16a96a8fb0360674bda461c2a031ade70a390da2039",
    "php:8.3-cli": "php:8.3-cli@sha256:ea7f9ff498ef56523495d718934df94fec07e96b59c6ad9dd895e7be8b0afcd1",
    "r-base:4.4.1": "r-base:4.4.1@sha256:e7032f2f6fd273ee944a717b436bc66d1a89b1b90a9bbcaafcf1318d68a7d8b2",
    "julia:1.10": "julia:1.10@sha256:e9e18c42a943e051fbb863e5145e4f09f641da463b67b662d8b924829d0c9390",
    "gcc:13-bookworm": "gcc:13-bookworm@sha256:8b415224ed9c921155ad877fe7439d5437c0679915e383cc25c7d3ccc7590866",
    "rust:1.78-slim-bookworm": "rust:1.78-slim-bookworm@sha256:0fea967628dc796a2b9d1d57ddb3af3b3f0a35b6c8c0e23690dbe0ceb71a2dc9",
    "golang:1.22-bookworm": "golang:1.22-bookworm@sha256:3d699e4d15d0f8f13c9195c0632a16702b8cbdece2955af1c23b37ae5d55a253",
    "haskell:9.6-slim": "haskell:9.6-slim@sha256:3abe1175a5466fe760ed90937b32b42be340281b6707dace6d5addea2148d05e",
    "eclipse-temurin:21-jdk": "eclipse-temurin:21-jdk@sha256:efd34b940f2d5a621605c8531c2afb7759c936b6c2ef637a69aa3bf3e1e789d1",
}


def _resolve_pinned_base_image(image: str) -> str:
    clean = str(image or "").strip()
    return _PINNED_OFFICIAL_IMAGE_DIGESTS.get(clean, clean)


_LANGUAGE_RUNTIMES: dict[str, dict[str, Any]] = {
    # -- interpreted ---------------------------------------------------------
    "python": {
        "base_image": "python:3.11-slim",
        "pinned_image": _PINNED_OFFICIAL_IMAGE_DIGESTS["python:3.11-slim"],
        "run_command": "python /workspace/{filename}",
    },
    "javascript": {
        "base_image": _PINNED_OFFICIAL_IMAGE_DIGESTS["node:20-slim"],
        "run_command": "node /workspace/{filename}",
    },
    "typescript": {
        "base_image": "denoland/deno:latest@sha256:b429777c3dcff34a6488f365a1537db1640b2d48379b60f5e6206be034472463",
        "run_command": (
            "env HOME=/tmp DENO_DIR=/tmp/deno deno run --quiet --sloppy-imports /workspace/{filename}"
        ),
    },
    "ruby": {
        "base_image": _PINNED_OFFICIAL_IMAGE_DIGESTS["ruby:3.3-slim"],
        "run_command": "ruby /workspace/{filename}",
    },
    "php": {
        "base_image": _PINNED_OFFICIAL_IMAGE_DIGESTS["php:8.3-cli"],
        "run_command": (
            "grep -qF '<?php' /workspace/{filename} "
            "&& php -l /workspace/{filename} > /dev/null "
            "&& php /workspace/{filename}"
        ),
    },
    "r": {
        "base_image": _PINNED_OFFICIAL_IMAGE_DIGESTS["r-base:4.4.1"],
        "run_command": "env HOME=/tmp Rscript /workspace/{filename}",
    },
    "julia": {
        "base_image": _PINNED_OFFICIAL_IMAGE_DIGESTS["julia:1.10"],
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
        "base_image": _PINNED_OFFICIAL_IMAGE_DIGESTS["gcc:13-bookworm"],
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
        "base_image": _PINNED_OFFICIAL_IMAGE_DIGESTS["gcc:13-bookworm"],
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
        "base_image": _PINNED_OFFICIAL_IMAGE_DIGESTS["gcc:13-bookworm"],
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
        "base_image": _PINNED_OFFICIAL_IMAGE_DIGESTS["rust:1.78-slim-bookworm"],
        "run_command": "rustc /workspace/{filename} -o /tmp/a.out && /tmp/a.out",
    },
    "go": {
        "base_image": _PINNED_OFFICIAL_IMAGE_DIGESTS["golang:1.22-bookworm"],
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
        "base_image": _PINNED_OFFICIAL_IMAGE_DIGESTS["haskell:9.6-slim"],
        "run_command": (
            "env HOME=/tmp ghc -v0 -i/workspace -outputdir /tmp -o /tmp/a.out /workspace/{filename} "
            "&& /tmp/a.out"
        ),
    },
    # -- JVM: the entry class is the filename stem ---------------------------
    "java": {
        "base_image": _PINNED_OFFICIAL_IMAGE_DIGESTS["eclipse-temurin:21-jdk"],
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


def _extract_provisioning_manifest(
    generated_output: dict[str, Any], testdata_manifest: dict[str, Any]
) -> tuple[Mapping[str, Any] | None, dict[str, Any]]:
    prov_manifest: Mapping[str, Any] | None = None
    if isinstance(generated_output.get("provisioning_manifest"), Mapping):
        prov_manifest = generated_output["provisioning_manifest"]
    elif isinstance(testdata_manifest.get("provisioning_manifest"), Mapping):
        prov_manifest = testdata_manifest["provisioning_manifest"]
    if prov_manifest is not None and "provisioning_manifest" not in testdata_manifest:
        testdata_manifest = {**testdata_manifest, "provisioning_manifest": dict(prov_manifest)}
    return prov_manifest, testdata_manifest


def _prepare_runtime_manifest(
    *,
    mission_id: str,
    filename: str,
    normalized_language: str,
    generated_output: dict[str, Any],
    code: str,
    bundle_siblings: dict[str, str],
    bundle_tree: dict[str, str],
    testdata_manifest: dict[str, Any],
    integration_tests: dict[str, Any] | None,
    prov_manifest: Mapping[str, Any] | None,
    settings: Any,
    artifact_smoke: dict[str, Any],
) -> tuple[dict[str, Any], str] | dict[str, Any]:
    bundle_raw = str(generated_output.get("generated_code") or "")
    filtered_deps = strip_local_bundle_dependencies(generated_output.get("dependencies"), bundle_raw)
    declared_deps, test_only_deps = _split_test_dependencies(normalized_language, filtered_deps, code)
    artifact_class = _classify_artifact(
        dependencies=declared_deps,
        generated_code=code,
        generated_output=generated_output if isinstance(generated_output, dict) else None,
    )
    test_code = str((integration_tests or {}).get("test_code") or "")
    unavailable_test_deps = [
        dep for dep in _unmet_dependencies(normalized_language, test_only_deps, provisioning_manifest=prov_manifest)
        if not _vendored_framework_satisfies(normalized_language, dep, settings)
    ]
    if unavailable_test_deps and test_code.strip():
        testdata_manifest = {
            **testdata_manifest,
            "tests_not_run_reason": (
                "generated tests need test frameworks the offline sandbox image does "
                f"not provide: {', '.join(sorted(unavailable_test_deps))}"
            ),
        }
        test_code = ""
    test_filename = _test_filename_for_language(filename, normalized_language) if test_code.strip() else ""
    if normalized_language in {"c", "cpp", "c++"} and _has_makefile_test_target(bundle_tree, bundle_siblings):
        testdata_manifest = {
            **testdata_manifest,
            "base_image": testdata_manifest.get("base_image")
            or (_LANGUAGE_RUNTIMES.get(normalized_language) or {}).get("base_image"),
            "run_command": "mkdir -p /tmp/work && cp -R /workspace/. /tmp/work/ && cd /tmp/work && make test",
            "verified_scope": f"{normalized_language}-tests",
            "makefile_test": True,
        }
    test_command = (
        str(testdata_manifest["run_command"])
        if testdata_manifest.get("makefile_test")
        else _resolve_test_command(
            filename=filename, test_filename=test_filename, language=normalized_language, settings=settings
        )
    )
    resolved = _apply_artifact_class_or_deps(
        mission_id=mission_id,
        filename=filename,
        normalized_language=normalized_language,
        artifact_class=artifact_class,
        declared_dependencies=declared_deps,
        test_command=test_command,
        prov_manifest=prov_manifest,
        testdata_manifest=testdata_manifest,
        artifact_smoke=artifact_smoke,
    )
    if "verdict" in resolved:
        return resolved
    return resolved, test_code


def _apply_artifact_class_or_deps(
    *,
    mission_id: str,
    filename: str,
    normalized_language: str,
    artifact_class: str,
    declared_dependencies: list[str],
    test_command: str | None,
    prov_manifest: Mapping[str, Any] | None,
    testdata_manifest: dict[str, Any],
    artifact_smoke: dict[str, Any],
) -> dict[str, Any]:
    syntax_command = _SYNTAX_ONLY_COMMANDS.get(normalized_language)
    base_image = testdata_manifest.get("base_image") or (_LANGUAGE_RUNTIMES.get(normalized_language) or {}).get("base_image")
    if artifact_class in {"gui", "library", "server", "interactive"}:
        if test_command:
            return {
                **testdata_manifest,
                "base_image": base_image,
                "run_command": test_command,
                "verified_scope": f"{normalized_language}-tests",
                "artifact_class": artifact_class,
            }
        if syntax_command:
            return {
                **testdata_manifest,
                "base_image": base_image,
                "run_command": syntax_command.format(filename=filename),
                "install_commands": [],
                "verified_scope": f"{normalized_language}-syntax-only",
                "artifact_class": artifact_class,
            }
        return _dry_run_report(
            mission_id=mission_id,
            language=normalized_language,
            filename=filename,
            testdata_manifest=testdata_manifest,
            reason=f"{artifact_class} artifact cannot be executed to completion in this sandbox",
            artifact_smoke=artifact_smoke,
        )
    unmet = _unmet_dependencies(normalized_language, declared_dependencies, provisioning_manifest=prov_manifest)
    if not unmet:
        return testdata_manifest
    unmet_reasons = classify_unmet_dependencies(normalized_language, unmet, provisioning_manifest=prov_manifest)
    formatted = ", ".join(f"{n} ({unmet_reasons.get(n, 'not_in_registry')})" for n in sorted(unmet))
    return _dry_run_report(
        mission_id=mission_id,
        language=normalized_language,
        filename=filename,
        testdata_manifest=testdata_manifest,
        reason=f"artifact requires dependencies that cannot be installed in an offline sandbox: {formatted}",
        artifact_smoke=artifact_smoke,
        unmet_dependency_reasons=unmet_reasons,
    )


def _apply_runtime_defaults(
    manifest: dict[str, Any], generated_output: dict[str, Any], filename: str, language: str
) -> dict[str, Any]:
    derived_args = _invocation_from_usage_example(generated_output.get("usage_example"), filename)
    if derived_args and not manifest.get("invocation_args"):
        manifest = {**manifest, "invocation_args": derived_args}
    runtime = _LANGUAGE_RUNTIMES.get(language)
    if runtime is None:
        return manifest
    out = {**manifest}
    out.setdefault("base_image", runtime["base_image"])
    out.setdefault("run_command", runtime["run_command"].format(filename=filename, stem=Path(filename).stem))
    for carried in ("failure_patterns", "runtime_substitute", "verified_scope"):
        if runtime.get(carried) is not None:
            out.setdefault(carried, runtime[carried])
    return out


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
    raw_bundle = str(generated_output.get("generated_code") or "")
    code, bundle_siblings = _unbundle_source(raw_bundle, filename)
    bundle_tree = _bundle_tree_files(raw_bundle)
    if not code.strip():
        return _skipped_report(
            mission_id=mission_id, language=normalized_language, filename=filename,
            reason="No generated code artifact to execute.",
        )
    artifact_smoke = await _build_artifact_smoke_report(
        code=code, filename=filename, language=normalized_language, settings=settings
    )
    if artifact_smoke.get("verdict") in {"FAIL", "TIMEOUT"}:
        return _artifact_smoke_failure_report(
            mission_id=mission_id, language=normalized_language, filename=filename, artifact_smoke=artifact_smoke
        )
    docker_bin = str(getattr(settings, "docker_bin", "docker") or "docker")
    dry_reason = (
        "HTML browser smoke unavailable in orchestrator runtime."
        if _artifact_kind(filename, normalized_language) == "html"
        else f"Live execution not supported for {normalized_language}."
        if normalized_language not in _ALL_LIVE_LANGUAGES
        else "Docker not available."
        if not await _check_docker_available(docker_bin)
        else ""
    )
    if dry_reason:
        return _dry_run_report(
            mission_id=mission_id, language=normalized_language, filename=filename,
            testdata_manifest=testdata_manifest, reason=dry_reason, artifact_smoke=artifact_smoke,
        )
    prov_manifest, testdata_manifest = _extract_provisioning_manifest(generated_output, testdata_manifest)
    prepared = _prepare_runtime_manifest(
        mission_id=mission_id, filename=filename, normalized_language=normalized_language,
        generated_output=generated_output, code=code, bundle_siblings=bundle_siblings,
        bundle_tree=bundle_tree, testdata_manifest=testdata_manifest,
        integration_tests=integration_tests, prov_manifest=prov_manifest,
        settings=settings, artifact_smoke=artifact_smoke,
    )
    if isinstance(prepared, dict):
        return prepared
    testdata_manifest, test_code = prepared
    testdata_manifest = _apply_runtime_defaults(testdata_manifest, generated_output, filename, normalized_language)
    result = await _execute_in_sandbox(
        docker_bin=docker_bin, mission_id=mission_id, filename=filename, code=code,
        test_code=test_code, testdata_manifest=testdata_manifest, language=normalized_language,
        settings=settings, bundle_siblings=bundle_siblings, bundle_tree=bundle_tree,
    )
    result["artifact_smoke"] = artifact_smoke
    return result


async def _run_compose_execution(
    *,
    docker_bin: str,
    mission_id: str,
    filename: str,
    tmpdir: str,
    workspace: Path,
    language: str,
    testdata_manifest: dict[str, Any],
    run_command: str,
    timeout: int,
    memory_mb: int,
) -> Any:
    raw_services = testdata_manifest.get("services") or []
    services_with_command = [
        {**svc, "command": run_command} if idx == 0 and isinstance(svc, dict) and not svc.get("command") else svc
        for idx, svc in enumerate(raw_services)
    ]
    compose_yml = _build_rqca_compose_yml(
        mission_id=mission_id, filename=filename, code_tmpdir=tmpdir,
        testdata_manifest={**testdata_manifest, "services": services_with_command},
    )
    compose_file = workspace / "docker-compose.rqca.yml"
    compose_file.write_text(compose_yml, encoding="utf-8")
    runner_name = (
        _safe_service_name(services_with_command[0].get("name") if isinstance(services_with_command[0], dict) else None, "svc0")
        if services_with_command else "svc0"
    )
    return await run_compose_in_sandbox(
        docker_bin=docker_bin, compose_file=compose_file, runner_service=runner_name,
        timeout_seconds=timeout, memory_mb=memory_mb,
    )


async def _run_single_container_execution(
    *,
    docker_bin: str,
    workspace: Path,
    tmpdir: str,
    base_image: str,
    run_command: str,
    install_commands: list[str],
    invocation_args: list[str],
    tests_selected: bool,
    timeout: int,
    memory_mb: int,
    testdata_manifest: dict[str, Any],
) -> Any:
    (workspace / "install.sh").write_text("#!/bin/sh\nset -e\n" + "\n".join(install_commands), encoding="utf-8")
    invoked = (
        run_command + " " + " ".join(shlex.quote(arg) for arg in invocation_args)
        if invocation_args and not tests_selected else run_command
    )
    full_command = f"sh /workspace/install.sh && {invoked}" if install_commands else invoked
    sandbox_kwargs: dict[str, Any] = {
        "docker_bin": docker_bin,
        "workspace_dir": tmpdir,
        "base_image": _resolve_pinned_base_image(base_image),
        "command": full_command,
        "timeout_seconds": timeout,
        "memory_mb": memory_mb,
    }
    prov_manifest = testdata_manifest.get("provisioning_manifest")
    if isinstance(prov_manifest, Mapping):
        cache_dir = str(prov_manifest.get("dep_cache_dir") or "").strip()
        if cache_dir:
            sandbox_kwargs["deps_dir"] = cache_dir
        offline_env = prov_manifest.get("offline_env")
        if isinstance(offline_env, Mapping) and offline_env:
            sandbox_kwargs["env_vars"] = {str(k): str(v) for k, v in offline_env.items()}
    return await run_in_sandbox(**sandbox_kwargs)


def _finalize_sandbox_report(
    *,
    mission_id: str,
    language: str,
    filename: str,
    base_image: str,
    testdata_manifest: dict[str, Any],
    exit_code: int,
    full_stdout: str,
    full_stderr_raw: str,
    tests_selected: bool,
    timeout: int,
    memory_mb: int,
    started_at: str,
) -> dict[str, Any]:
    expected_exit_code = int(testdata_manifest.get("expected_exit_code") or 0)
    exercised = bool(testdata_manifest.get("invocation_args")) or tests_selected
    syntax_only = str(testdata_manifest.get("verified_scope") or "").endswith("syntax-only") and not tests_selected
    full_stderr, external_deps_stubbed = _extract_stubbed_deps_from_stderr(full_stderr_raw)
    raw_patterns = testdata_manifest.get("failure_patterns") or []
    combined_output = full_stdout + full_stderr
    matched_failure_pattern = (
        next((str(p) for p in raw_patterns if str(p) and str(p) in combined_output), None)
        if isinstance(raw_patterns, (list, tuple)) else None
    )
    from .rqca_repair import summarize_diagnostics

    diag = summarize_diagnostics(full_stderr, full_stdout, exit_code=exit_code)
    verdict, passed, not_exercised_note = _sandbox_verdict(
        exit_matched=exit_code == expected_exit_code, exercised=exercised,
        syntax_only=syntax_only, matched_failure_pattern=matched_failure_pattern,
    )
    report: dict[str, Any] = {
        "schema_version": RQCA_SCHEMA_VERSION, "mission_id": mission_id,
        "verdict": verdict, "passed": passed, "execution_type": "docker_live",
        "exit_code": exit_code, "expected_exit_code": expected_exit_code,
        "stdout_preview": full_stdout[:6000], "stderr_preview": full_stderr[:4000],
        "stdout_total_chars": len(full_stdout), "stderr_total_chars": len(full_stderr),
        "diagnostic_error_count": diag["error_count"], "diagnostic_errors_by_file": diag["errors_by_file"],
        "base_image": base_image,
        "base_image_official": language.strip().lower() not in _UNOFFICIAL_IMAGE_LANGUAGES,
        "verified_scope_detail": (
            "tests" if tests_selected else ("syntax_only" if syntax_only else ("executed" if exercised else "started_only"))
        ),
        "artifact_class": testdata_manifest.get("artifact_class"),
        "invocation_args": testdata_manifest.get("invocation_args") or [],
        "not_exercised_note": not_exercised_note,
        "tests_not_run_reason": testdata_manifest.get("tests_not_run_reason"),
        "runtime_substitute": testdata_manifest.get("runtime_substitute"),
        "verified_scope": testdata_manifest.get("verified_scope") or language.strip().lower(),
        "failed_on_pattern": matched_failure_pattern, "language": language, "filename": filename,
        "timeout_seconds": timeout, "memory_limit_mb": memory_mb,
        "started_at": started_at, "completed_at": datetime.now(UTC).isoformat(),
        "source": "live_execution",
    }
    if external_deps_stubbed:
        report["external_deps_stubbed"] = external_deps_stubbed
    return report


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
    test_filename = _test_filename_for_language(filename, language) if test_code.strip() else ""
    run_command, tests_selected = _select_sandbox_command(
        filename=filename, test_filename=test_filename, language=language,
        settings=settings, testdata_manifest=testdata_manifest,
    )
    vendored = _vendored_test_runtime(language, settings) if tests_selected else None
    if vendored is not None and run_command.startswith("/opt/factory/run-tests"):
        base_image = str(vendored["image"])
    install_commands = [str(c) for c in (testdata_manifest.get("install_commands") or [])[:10]]
    timeout, memory_mb, _cpus = _clamp_sandbox_limits(testdata_manifest)
    started_at = datetime.now(UTC).isoformat()
    use_compose = bool(testdata_manifest.get("multi_container") and testdata_manifest.get("services"))
    with tempfile.TemporaryDirectory(prefix=f"hgr-rqca-{mission_id[:8]}-", dir=workspace_root()) as tmpdir:
        workspace = Path(tmpdir)
        raw_args = testdata_manifest.get("invocation_args")
        invocation_args = [str(a) for a in raw_args] if isinstance(raw_args, list) else []
        await asyncio.to_thread(
            _stage_rqca_workspace, tmpdir=tmpdir, filename=filename, code=code, test_code=test_code,
            testdata_manifest=testdata_manifest, bundle_siblings=bundle_siblings,
            bundle_tree=bundle_tree, language=language,
        )
        if use_compose and (sandbox_executor_url() or not _compose_available()):
            return _dry_run_report(
                mission_id=mission_id, language=language, filename=filename,
                testdata_manifest=testdata_manifest,
                reason="Multi-container runtime QC needs the docker compose plugin and cannot run when SANDBOX_EXECUTOR_URL isolates docker.sock.",
            )
        sandbox_result = (
            await _run_compose_execution(
                docker_bin=docker_bin, mission_id=mission_id, filename=filename, tmpdir=tmpdir,
                workspace=workspace, language=language, testdata_manifest=testdata_manifest,
                run_command=run_command, timeout=timeout, memory_mb=memory_mb,
            )
            if use_compose
            else await _run_single_container_execution(
                docker_bin=docker_bin, workspace=workspace, tmpdir=tmpdir, base_image=base_image,
                run_command=run_command, install_commands=install_commands,
                invocation_args=invocation_args, tests_selected=tests_selected,
                timeout=timeout, memory_mb=memory_mb, testdata_manifest=testdata_manifest,
            )
        )
        if sandbox_result.infrastructure_error:
            return _dry_run_report(
                mission_id=mission_id, language=language, filename=filename,
                testdata_manifest=testdata_manifest,
                reason=f"sandbox infrastructure error: {sandbox_result.infrastructure_error}",
            )
        if sandbox_result.timed_out:
            return _timeout_report(
                mission_id=mission_id, language=language, filename=filename,
                timeout_seconds=timeout, started_at=started_at,
            )
    return _finalize_sandbox_report(
        mission_id=mission_id, language=language, filename=filename, base_image=base_image,
        testdata_manifest=testdata_manifest, exit_code=int(sandbox_result.exit_code or 0),
        full_stdout=sandbox_result.stdout.encode("utf-8", errors="replace").decode("utf-8", errors="replace"),
        full_stderr_raw=sandbox_result.stderr.encode("utf-8", errors="replace").decode("utf-8", errors="replace"),
        tests_selected=tests_selected, timeout=timeout, memory_mb=memory_mb, started_at=started_at,
    )

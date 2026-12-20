"""RQCA Agent helpers for sandboxed runtime QC."""
from __future__ import annotations

import asyncio
import json
import re
import shlex
import tempfile
from collections.abc import Mapping
from contextlib import suppress
from datetime import UTC, datetime
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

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
from .sandbox_exec import (
    MAX_MEMORY_MB as _SHARED_MAX_MEMORY_MB,
)
from .sandbox_exec import (
    MAX_TIMEOUT_SECONDS as _SHARED_MAX_TIMEOUT_SECONDS,
)
from .sandbox_exec import (
    run_compose_in_sandbox,
    run_in_sandbox,
    sandbox_executor_url,
    workspace_root,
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
#
# Every entry below was verified by executing a hello-world through the real
# sandbox; see test_every_live_language_has_a_runtime for the guard that keeps
# this table and _ALL_LIVE_LANGUAGES in step.
#
# A language listed here but unable to run is worse than one that is absent: it
# yields FAIL, and RQCA_ENFORCEMENT_ENABLED turns FAIL into a blocked mission,
# whereas an absent language degrades to an honest DRY_RUN.
#
# csharp/c# (added 2026-09-27, WQ12): the old config called `dotnet-script`,
#   absent from the SDK image and uninstallable offline. The factory image
#   (deploy/sandbox-images/csharp, .NET 10 LTS) restores a console host and an
#   xUnit project at BUILD time; at run time sources are built --no-restore.
#
# LICENCE-FREE SUBSTITUTES (matlab, mathematica): the vendor runtimes need a
# paid licence (MathWorks) or network activation (Wolfram Engine), and this
# product must run with no external requirements, so neither is an option at any
# price. They run on open-source subset interpreters instead. That is honest
# because of what this gate is actually for: catching a specialist that silently
# emitted Python under the target language's label. Detecting that needs a
# *parser for the language*, not bit-exact vendor semantics -- and both subsets
# reject Python source. Entries carry `runtime_substitute` and `verified_scope`,
# which are copied onto every report so a pass can never be read as full vendor
# compatibility.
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
        # Deno, not node: node cannot parse type annotations, so every genuinely
        # typed artifact FAILED and only TypeScript that happened to be valid
        # JavaScript passed. Deno also type-checks, which is a stronger check
        # than stripping types would give; --sloppy-imports allows extensionless
        # relative imports emitted in multi-file Node/TS slices (`./sum_integers`).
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
        # The grep guard is load bearing. PHP treats a file with no `<?php` tag
        # as plain text and simply echoes it, exit 0 -- so a Python artifact
        # renamed .php PASSED, the exact substitution this gate exists to catch.
        # Found by the negative-control audit, not by review.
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
        # The opam switch is not on PATH once the image entrypoint is bypassed.
        # Stage all non-test .ml/.mli modules into /tmp/oc and compile them in
        # dependency-friendly order with the primary entrypoint last.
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
        # Factory-built (deploy/sandbox-images/kotlin): Kotlin 2.4.20 on the
        # pinned Temurin 21 base. Replaced zenika/kotlin -- Oracle Linux 7.6,
        # JRE 12 and kotlinc 1.4.10, all end-of-life -- on 2026-09-27, so the
        # program and its tests compile with the same compiler.
        "base_image": "thefactory/sandbox-test-kotlin:1",
        "run_command": (
            "env HOME=/tmp kotlinc /workspace/{filename} -include-runtime -d /tmp/a.jar "
            "&& java -jar /tmp/a.jar"
        ),
    },
    # -- licence-free subset runtimes ----------------------------------------
    "matlab": {
        # GNU Octave. Verified 2026-08-11 under the real sandbox flags: runs a
        # MATLAB hello-world, and rejects a realistic Python-fallback artifact
        # with a parse error and exit 1.
        "base_image": "gnuoctave/octave:9.2.0@sha256:100d394c57b86469748d26ddafcf73a1074338a66dabcababe2e4e05146772b9",
        "run_command": (
            "env HOME=/tmp octave --no-gui --no-history -q /workspace/{filename}"
        ),
        "runtime_substitute": "octave",
        "verified_scope": "matlab-subset",
    },
    "mathematica": {
        # Mathics3. `--file` is required: `-script` silently does nothing.
        #
        # failure_patterns is not optional here. Wolfram is an expression
        # language, so an undefined symbol evaluates to itself rather than
        # erroring: fed Python source, mathics printed Syntax::sntxf and still
        # exited 0. An exit-code-only verdict would therefore return a FALSE
        # PASS -- strictly worse than the DRY_RUN it replaces, because it would
        # assert a verification that never happened.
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
        # Arguments RQCA appends are forwarded to the program by run-program.
        "run_command": "/opt/factory/run-program /workspace/{filename}",
    }

# Every image outside Docker Official Images is pinned by digest above.
# `repo:tag@sha256:...` keeps the tag readable while making the daemon resolve
# the exact content: three of them were floating tags (`:master`, two `:latest`)
# and these images are the containment for untrusted generated code, so a
# silently-moved tag changes what executes it. Re-pin deliberately when
# upgrading -- `docker buildx imagetools inspect <ref> --format '{{.Manifest.Digest}}'`.
#
#: Images not published by Docker Official Images or the language's own vendor.
#: Recorded on every report so a surprising verdict can be traced to a
#: third-party toolchain rather than to the generated code. These languages
#: publish no official image; the sandbox's containment (no network, no
#: capabilities, read-only rootfs) applies to them exactly as to the rest.
_UNOFFICIAL_IMAGE_LANGUAGES = frozenset({"kotlin", "scala", "zig", "ocaml"})

_ALL_LIVE_LANGUAGES = frozenset(_LANGUAGE_RUNTIMES)
# Aliased to the shared sandbox ceilings (UPG-50) so RQCA and behavioural
# equivalence cannot drift apart on resource limits.
_MAX_TIMEOUT_SECONDS = _SHARED_MAX_TIMEOUT_SECONDS
_MAX_MEMORY_MB = _SHARED_MAX_MEMORY_MB
_HTML_EXTENSIONS = {"html", "htm"}
_SCRIPT_EXTENSIONS = {"js", "mjs", "cjs", "ts", "tsx", "jsx"}
_NODE_CHECK_LANGUAGES = {"javascript", "typescript"}


def _compose_available() -> bool:
    """True when the docker CLI has a working `compose` subcommand.

    Only consulted on the multi-container branch, so the subprocess cost is paid
    at most once per such mission.
    """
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


#: Tokens that introduce a program rather than being an argument to it.
_USAGE_RUNNER_TOKENS = frozenset({
    "go", "run", "python", "python3", "node", "deno", "ruby", "php", "java",
    "julia", "rscript", "cargo", "dotnet", "ghc", "runghc", "ocaml", "scala",
    "kotlin", "zig", "octave", "mathics", "sh", "bash", "a.out",
})


#: Same delimiter build_artifacts.py packages with. Kept as its own compiled
#: copy so runtime QC takes no dependency on the packaging module, but the
#: literal must not drift from build_artifacts._SOURCE_BUNDLE_FILE_PATTERN.
_BUNDLE_FILE_PATTERN = re.compile(r"^## FILE (.+)$", re.MULTILINE)


def _unbundle_source(code: str, filename: str) -> tuple[str, dict[str, str]]:
    """Split a ``## FILE <path>`` bundle into the artifact body plus siblings.

    Specialists return generated code in the source-bundle format, and runtime
    QC used to write that text to the workspace verbatim -- header line and all.
    Most languages in the matrix treat ``#`` as a line comment and silently
    swallowed it, so the defect stayed invisible until OCaml, which has no ``#``
    line comment, failed to compile on ``## FILE sum_integers.ml``. The header is
    packaging metadata, never source, so it must be stripped before execution.

    Returns ``(primary_code, extra_files)``. The primary is the section whose
    path matches ``filename`` when one does, else the first section -- a
    single-file bundle, the common case, has exactly one either way. Text with
    no header is returned unchanged, so a specialist replying with bare source
    is unaffected.
    """
    text = str(code or "")
    matches = list(_BUNDLE_FILE_PATTERN.finditer(text))
    if not matches:
        return text, {}

    sections: list[tuple[str, str]] = []
    for index, match in enumerate(matches):
        path = str(match.group(1)).strip()
        start = match.end()
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        sections.append((path, text[start:end].lstrip("\r\n")))

    wanted = Path(filename).name
    # Codegen's filename is the bundle path flattened ("js/game.js" ->
    # "js_game.js", llm_delegation.text._safe_filename), so match that too --
    # otherwise a multi-file bundle silently promotes its first file
    # (index.html) to the artifact under test.
    primary_index = next(
        (
            i
            for i, (path, _) in enumerate(sections)
            if wanted in {Path(path).name, path.replace("\\", "_").replace("/", "_")}
        ),
        0,
    )
    primary = sections[primary_index][1]
    extras: dict[str, str] = {
        Path(path).name: body
        for i, (path, body) in enumerate(sections)
        if i != primary_index and Path(path).name and body.strip()
    }
    return primary, extras


_SAFE_TREE_SEGMENT_RE = re.compile(r"^[A-Za-z0-9._-]+$")


def _bundle_tree_files(code: str) -> dict[str, str]:
    """Bundle sections that live in a subdirectory, keyed by safe relative path.

    The flat basename copies (``_unbundle_source``) keep sibling imports
    working, but a page that loads ``js/config.js`` -- and a test that checks
    it -- needs the file at that path too: Dungeon Chomp's contract test failed
    "Script referenced in index.html (js/config.js) must exist" (2026-11-30).
    Paths are untrusted model output: only plain relative segments are kept
    (no absolute paths, drive letters, ``..`` or odd characters).
    """
    tree: dict[str, str] = {}
    matches = list(_BUNDLE_FILE_PATTERN.finditer(str(code or "")))
    text = str(code or "")
    for index, match in enumerate(matches):
        raw = str(match.group(1)).strip().replace("\\", "/")
        if raw.startswith("/") or ":" in raw:
            continue
        parts = [part for part in raw.split("/") if part not in ("", ".")]
        if len(parts) < 2 or len(parts) > 8:
            continue
        if any(part == ".." or not _SAFE_TREE_SEGMENT_RE.match(part) for part in parts):
            continue
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        body = text[match.end():end].lstrip("\r\n")
        if body.strip():
            tree["/".join(parts)] = body
    return tree


#: Tokens that begin a genuine shell invocation. Anything else is read as source
#: code rather than a command line -- see _looks_like_shell_invocation.
_RUNNER_TOKENS = frozenset(
    {
        "python", "python3", "py", "node", "deno", "bun", "ruby", "php", "rscript",
        "julia", "ocaml", "dotnet", "java", "javac", "kotlin", "kotlinc", "scala",
        "go", "cargo", "rustc", "zig", "gcc", "g++", "clang", "clang++", "make",
        "ghc", "runghc", "runhaskell", "octave", "matlab", "mathics", "wolframscript",
        "sh", "bash", "zsh", "npm", "npx", "yarn", "pnpm", "pip", "uv", "poetry",
        "a.out",
    }
)

#: Punctuation that a "usage example" is source code rather than a command line.
_SOURCE_CODE_MARKERS = ("=", "(", ";", "{", "}", "<-", "::", "=>", "->")

#: Leading keywords that mark source code with no punctuation to give it away.
#: `from math_utilities import sum_integers` has no marker character at all, so
#: punctuation alone is not enough to classify it.
_SOURCE_CODE_LEAD_KEYWORDS = frozenset(
    {
        "from", "import", "let", "const", "var", "val", "def", "fn", "func",
        "require", "using", "include", "package", "module", "open", "use",
        "class", "struct", "type", "return", "print", "println", "echo",
    }
)


def _looks_like_shell_invocation(line: str, tokens: list[str], filename: str) -> bool:
    """True when ``line`` reads as a command line rather than as source code.

    ``_invocation_from_usage_example`` derives arguments by taking every token
    after the one naming the artifact. That is right for ``go run main.go in.txt``
    and wrong for a library example such as
    ``let total = sum_integers [1; 2; 3; 4]``, where the artifact's name appears
    as an *identifier* rather than as a command operand -- which produced the
    argv ``["[1;", "2;", "3;", "4]", ...]`` observed live on OCaml, and
    ``python -m unittest discover: error: unrecognized arguments`` on Python.

    The artifact-is-named guard cannot catch that, because the artifact genuinely
    is named. So require positive evidence of a command line instead: a known
    runner, or the artifact invoked directly as the program.
    """
    if not tokens:
        return False
    head = tokens[0]
    head_base = Path(head).name.lower()
    if head_base in _RUNNER_TOKENS or head.lower() in _RUNNER_TOKENS:
        return True
    # ./tool.py style, or the artifact named as the executable itself.
    if head.startswith("./") or head.startswith("/"):
        return True
    if head_base == Path(filename).name.lower():
        return True
    # No runner led the line: reject anything that reads as source, by
    # punctuation or by a leading language keyword.
    if head.lower() in _SOURCE_CODE_LEAD_KEYWORDS:
        return False
    return not any(marker in line for marker in _SOURCE_CODE_MARKERS)


def _invocation_from_usage_example(usage_example: Any, filename: str) -> list[str]:
    """Derive the program's arguments from the specialist's own usage example.

    The codegen prompt already asks for "one short usage example", and the
    specialist answers with things like ``go run main.go input.txt``. That is
    the only place in the system that knows this artifact takes a file operand,
    and runtime QC ignored it -- invoking every program bare. A CLI tool asked
    for a file path then exits non-zero with a usage message, which is *correct*
    behaviour being recorded as a FAIL. Observed live on a Go word counter.

    Conservative by construction: arguments are taken only from after the token
    naming the artifact. When that token is absent the example is not understood
    and an empty list is returned rather than a guess -- callers treat "no
    invocation derived" as "not exercised", never as a failure.
    """
    text = str(usage_example or "").strip()
    if not text:
        return []
    # A usage example may span lines or carry a shell prompt.
    line = next(
        (ln.strip().lstrip("$").strip() for ln in text.splitlines() if ln.strip()), ""
    )
    try:
        tokens = shlex.split(line)
    except ValueError:
        return []
    if not tokens:
        return []

    # The artifact-is-named guard below cannot tell a command operand from an
    # identifier in source code, so gate on the line actually reading as a
    # command line first. Without this, a library usage example such as
    # `let total = sum_integers [1; 2; 3; 4]` matched on its own stem and
    # yielded argv `["[1;", "2;", "3;", "4]", ...]`.
    if not _looks_like_shell_invocation(line, tokens, filename):
        return []

    stem = Path(filename).stem
    for index, token in enumerate(tokens):
        base = Path(token).name
        if base == filename or Path(base).stem == stem:
            return [t for t in tokens[index + 1 :] if t]

    # The artifact is not named in the example, so which tokens are arguments
    # and which are tooling cannot be told apart. An earlier version guessed by
    # stripping known runner words, and turned the nonsense example "just run
    # it" into the arguments ["run", "it"] -- fabricating an invocation, which
    # is worse than deriving none: it would create files called `run` and `it`
    # and hand them to the program. Deriving nothing degrades to "not
    # exercised", which is safe.
    return []





def _fixture_content(testdata_manifest: dict[str, Any]) -> str:
    """Content for any input file the derived invocation refers to.

    ``synthetic_inputs`` has been in the manifest all along and was never
    written anywhere -- decorative. This is that field finally being used.
    """
    inputs = testdata_manifest.get("synthetic_inputs")
    if isinstance(inputs, list):
        for entry in inputs:
            if isinstance(entry, dict) and str(entry.get("input_data") or "").strip():
                return str(entry["input_data"])
    # Deterministic default with repeated tokens, so a counting or aggregating
    # tool produces something more interesting than a single line.
    return "the quick brown fox\nthe lazy dog\nthe quick fox\n"


async def _check_docker_available(docker_bin: str = "docker") -> bool:
    """True when the sandbox executor can run containers.

    After docker.sock moved off the orchestrator, a local ``docker info`` is
    the wrong probe: it is always false in compose and every mission becomes
    an honest-looking DRY_RUN that cannot fail QC. Ask the shared sandbox
    module, which POSTs to ``SANDBOX_EXECUTOR_URL`` when configured.
    """
    from .sandbox_exec import check_docker_available

    return await check_docker_available(docker_bin=docker_bin)


def _default_run_command(filename: str, language: str) -> str:
    return {
        "python": f"python /workspace/{filename}",
        "javascript": f"node /workspace/{filename}",
        "typescript": f"node /workspace/{filename}",
    }.get(language.lower(), f"cat /workspace/{filename}")


def _artifact_extension(filename: str) -> str:
    return filename.rsplit(".", 1)[-1].lower() if "." in filename else ""


def _artifact_kind(filename: str, language: str) -> str:
    ext = _artifact_extension(filename)
    if ext in _HTML_EXTENSIONS:
        return "html"
    if ext in _SCRIPT_EXTENSIONS or language.lower() in _NODE_CHECK_LANGUAGES:
        return "script"
    return "generic"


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


async def _node_syntax_check(
    *,
    code: str,
    filename: str,
    settings: Any,
    timeout_seconds: float = 10.0,
) -> dict[str, Any]:
    node_bin = str(getattr(settings, "node_bin", "node") or "node")
    suffix = Path(filename).suffix or ".js"
    started_at = datetime.now(UTC).isoformat()
    with tempfile.TemporaryDirectory(
        prefix="hgr-rqca-node-check-", dir=workspace_root()
    ) as tmpdir:
        check_file = Path(tmpdir) / f"artifact{suffix}"
        check_file.write_text(code, encoding="utf-8")
        try:
            proc = await asyncio.create_subprocess_exec(
                node_bin,
                "--check",
                str(check_file),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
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
            stdout_bytes, stderr_bytes = await asyncio.wait_for(
                proc.communicate(), timeout=timeout_seconds
            )
        except asyncio.TimeoutError:
            proc.kill()
            with suppress(Exception):
                await asyncio.wait_for(proc.communicate(), timeout=5.0)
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
    kind = _artifact_kind(filename, language)
    if kind == "script":
        node_check = await _node_syntax_check(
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
            await _node_syntax_check(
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


def _test_filename_for_language(filename: str, language: str = "") -> str:
    """Return the staged test filename for *language* (Go requires ``*_test.go``)."""
    lang = str(language or "").strip().lower()
    if lang == "go":
        return f"{Path(filename).stem}_test.go"
    return f"test_{filename}"


def _has_makefile_test_target(
    bundle_tree: Mapping[str, str] | None,
    bundle_siblings: Mapping[str, str] | None = None,
) -> bool:
    """True when staged root siblings or tree entries contain a Makefile with a ``test:`` target."""
    for mapping in (bundle_tree or {}, bundle_siblings or {}):
        for rel_path, content in mapping.items():
            if str(rel_path).replace("\\", "/").lstrip("./").lower() in {"makefile", "gnumakefile"}:
                if re.search(r"(?m)^test\s*:", str(content or "")):
                    return True
    return False


# Per-language commands that run the generated test file via the language's
# test framework so pass/fail reflects assertions, not just "artifact exited 0".
# "{filename}" and "{test_filename}" are substituted with shell-quoted paths.
_DEFAULT_TEST_COMMAND_TEMPLATES: dict[str, str] = {
    "python": "python -m unittest discover -s /workspace -p {test_filename}",
    "javascript": "node --test /workspace/{test_filename}",
    "typescript": "node --test /workspace/{test_filename}",
    "c": (
        'mkdir -p /tmp/work && cp -R /workspace/. /tmp/work/ && '
        'srcs="/tmp/work/{test_filename}"; '
        'for f in /tmp/work/*.c /tmp/work/src/*.c; do '
        '[ -f "$f" ] || continue; '
        'b=$(basename "$f"); '
        '[ "$b" = "{test_filename}" ] && continue; '
        'case "$b" in test_*|*_test.c|*_tests.c|*Test.c) continue;; esac; '
        "grep -Eq '^[[:space:]]*int[[:space:]]+main[[:space:]]*\\(' \"$f\" && continue; "
        'srcs="$srcs $f"; done; '
        'gcc -Wall -Wextra -I/tmp/work -I/tmp/work/src -o /tmp/a.out $srcs && /tmp/a.out'
    ),
    "cpp": (
        'mkdir -p /tmp/work && cp -R /workspace/. /tmp/work/ && '
        'srcs="/tmp/work/{test_filename}"; '
        'for f in /tmp/work/*.cpp /tmp/work/*.cc /tmp/work/*.cxx /tmp/work/src/*.cpp /tmp/work/src/*.cc; do '
        '[ -f "$f" ] || continue; '
        'b=$(basename "$f"); '
        '[ "$b" = "{test_filename}" ] && continue; '
        'case "$b" in test_*|*_test.*|*_tests.*|*Test.*) continue;; esac; '
        "grep -Eq '^[[:space:]]*int[[:space:]]+main[[:space:]]*\\(' \"$f\" && continue; "
        'srcs="$srcs $f"; done; '
        'g++ -std=c++20 -Wall -Wextra -I/tmp/work -I/tmp/work/src -o /tmp/a.out $srcs && /tmp/a.out'
    ),
    "c++": (
        'mkdir -p /tmp/work && cp -R /workspace/. /tmp/work/ && '
        'srcs="/tmp/work/{test_filename}"; '
        'for f in /tmp/work/*.cpp /tmp/work/*.cc /tmp/work/*.cxx /tmp/work/src/*.cpp /tmp/work/src/*.cc; do '
        '[ -f "$f" ] || continue; '
        'b=$(basename "$f"); '
        '[ "$b" = "{test_filename}" ] && continue; '
        'case "$b" in test_*|*_test.*|*_tests.*|*Test.*) continue;; esac; '
        "grep -Eq '^[[:space:]]*int[[:space:]]+main[[:space:]]*\\(' \"$f\" && continue; "
        'srcs="$srcs $f"; done; '
        'g++ -std=c++20 -Wall -Wextra -I/tmp/work -I/tmp/work/src -o /tmp/a.out $srcs && /tmp/a.out'
    ),
    # Both frameworks ship inside the pinned images (verified offline
    # 2026-09-27): minitest is a Ruby bundled gem, Test is a Julia stdlib.
    "ruby": "ruby -I/workspace /workspace/{test_filename}",
    "julia": "env HOME=/tmp JULIA_DEPOT_PATH=/tmp/.julia julia /workspace/{test_filename}",
}


#: Factory-built images with a test framework vendored in (see
#: deploy/sandbox-images). Each carries /opt/factory/run-tests, whose exit code
#: is the verdict. `frameworks` are the dependency tokens the image satisfies,
#: so tests declaring them are no longer set aside as uninstallable.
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
_VENDORED_TEST_COMMAND = "/opt/factory/run-tests {filename} {test_filename}"


def _vendored_test_runtime(language: str, settings: Any) -> dict[str, Any] | None:
    if not bool(getattr(settings, "sandbox_vendored_test_images_enabled", False)):
        return None
    return _VENDORED_TEST_RUNTIMES.get(str(language or "").strip().lower())


def _vendored_framework_satisfies(language: str, dependency: str, settings: Any) -> bool:
    runtime = _vendored_test_runtime(language, settings)
    if runtime is None:
        return False
    lowered = dependency.lower()
    return any(token in lowered for token in runtime["frameworks"])


def _resolve_test_command(
    *,
    filename: str,
    test_filename: str,
    language: str,
    settings: Any,
) -> str | None:
    """Resolve the command RQCA should run to determine pass/fail.

    Prefers an operator-supplied ``RQCA_TEST_COMMAND_TEMPLATE`` then a built-in
    per-language test-framework template. Returns ``None`` when no test file was
    generated or no template applies, in which case the caller falls back to
    executing the artifact directly. Substituted values are shell-quoted.
    """
    if not test_filename:
        return None
    template = str(getattr(settings, "rqca_test_command_template", "") or "").strip()
    if not template and _vendored_test_runtime(language, settings):
        template = _VENDORED_TEST_COMMAND
    if not template:
        template = _DEFAULT_TEST_COMMAND_TEMPLATES.get(language.lower(), "")
    if not template:
        return None
    return template.format(
        filename=shlex.quote(f"/workspace/{filename}").strip("'"),
        test_filename=shlex.quote(test_filename).strip("'"),
    )


def _select_sandbox_command(
    *,
    filename: str,
    test_filename: str,
    language: str,
    settings: Any,
    testdata_manifest: dict[str, Any],
) -> tuple[str, bool]:
    """Choose the sandbox command. Generated tests beat a default run_command.

    ``RQCA_TEST_COMMAND_TEMPLATE`` is already preferred inside
    ``_resolve_test_command``. A testdata default that just launches the
    artifact must not hide pytest (or the language equivalent).
    """
    if testdata_manifest.get("makefile_test") and testdata_manifest.get("run_command"):
        return str(testdata_manifest["run_command"]), True
    test_command = _resolve_test_command(
        filename=filename,
        test_filename=test_filename,
        language=language,
        settings=settings,
    )
    if test_command:
        return test_command, True
    return (
        str(
            testdata_manifest.get("run_command")
            or _default_run_command(filename, language)
        ),
        False,
    )


_BROWSER_SMOKE_IMAGE = "thefactory/sandbox-test-node:1"
_BROWSER_SMOKE_COMMAND = "/opt/factory/browser-smoke {page}"
_BROWSER_SMOKE_LANGUAGES = frozenset({"javascript", "typescript"})
_BROWSER_SMOKE_UNSUPPORTED_EXIT = 3
_BROWSER_SMOKE_RESULT_PREFIX = "BROWSER_SMOKE_RESULT "


def _browser_page_in_bundle(code: str) -> str | None:
    """The page a JS/TS bundle ships (``index.html`` first), as staged for the sandbox."""
    pages = [
        str(match.group(1)).strip().replace("\\", "/")
        for match in _BUNDLE_FILE_PATTERN.finditer(str(code or ""))
        if str(match.group(1)).strip().lower().endswith((".html", ".htm"))
    ]
    if not pages:
        return None
    pages.sort(key=lambda p: (Path(p).name.lower() != "index.html", p.count("/"), p))
    page = pages[0]
    # A subdirectory page is staged at its path; a root page at its name.
    return page if page in _bundle_tree_files(code) else Path(page).name


def _parse_browser_smoke_result(stdout: str) -> dict[str, Any]:
    for line in reversed(str(stdout or "").splitlines()):
        if line.startswith(_BROWSER_SMOKE_RESULT_PREFIX):
            with suppress(ValueError):
                parsed = json.loads(line[len(_BROWSER_SMOKE_RESULT_PREFIX):])
                return parsed if isinstance(parsed, dict) else {}
    return {}


async def _maybe_browser_smoke(
    *,
    mission_id: str,
    generated_output: dict[str, Any],
    language: str,
    settings: Any,
) -> dict[str, Any] | None:
    """Run the deterministic jsdom smoke check for a browser-app bundle.

    Returns ``None`` when it does not apply or could not run (no page, not
    JS/TS, no Docker, sandbox infrastructure error, ES modules); otherwise a
    runtime-QC report whose verdict is the smoke verdict.
    """
    normalized_language = str(language or generated_output.get("language") or "").lower()
    if normalized_language not in _BROWSER_SMOKE_LANGUAGES:
        return None
    bundle = str(generated_output.get("generated_code") or "")
    page = _browser_page_in_bundle(bundle)
    if page is None:
        return None
    docker_bin = str(getattr(settings, "docker_bin", "docker") or "docker")
    if not await _check_docker_available(docker_bin):
        return None
    filename = str(generated_output.get("filename") or f"output.{normalized_language}")
    code, bundle_siblings = _unbundle_source(bundle, filename)
    smoke_manifest: dict[str, Any] = {
        "base_image": _BROWSER_SMOKE_IMAGE,
        "run_command": _BROWSER_SMOKE_COMMAND.format(page=shlex.quote(page)),
        "verified_scope": "browser-smoke",
    }
    if isinstance(generated_output.get("provisioning_manifest"), dict):
        smoke_manifest["provisioning_manifest"] = generated_output["provisioning_manifest"]
    raw = await _execute_in_sandbox(
        docker_bin=docker_bin,
        mission_id=mission_id,
        filename=filename,
        code=code,
        test_code="",
        testdata_manifest=smoke_manifest,
        language=normalized_language,
        settings=settings,
        bundle_siblings=bundle_siblings,
        bundle_tree=_bundle_tree_files(bundle),
    )
    if raw.get("execution_type") != "docker_live":
        return None
    exit_code = raw.get("exit_code")
    if exit_code == _BROWSER_SMOKE_UNSUPPORTED_EXIT:
        return None
    # The generic verdict reads an argument-less launch as "not exercised"
    # (DRY_RUN); the smoke script's own exit code is the verdict here.
    verdict = "PASS" if exit_code == 0 and raw.get("verdict") != "TIMEOUT" else "FAIL"
    return {
        **raw,
        "verdict": verdict,
        "passed": verdict == "PASS",
        "verified_scope": "browser-smoke",
        "verified_scope_detail": "browser_smoke",
        "not_exercised_note": None,
        "browser_page": page,
        "browser_smoke": _parse_browser_smoke_result(str(raw.get("stdout_preview") or "")),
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
    """A passing smoke check gates a browser app; generated tests are advisory.

    Model-written tests of a multi-file browser app mostly failed on their own
    guesses about its API and startup (Dungeon Chomp reruns 4-6), and repair
    can only change the app, never a wrong test. Their outcome is kept, and
    shown, but does not decide the verdict.
    """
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


_TS_STUBBED_DEPS_SENTINEL = "__THEFACTORY_STUBBED_DEPS__="
_TS_EXTERNAL_DEPS_STUB_SCRIPT = (
    "const fs=require('fs'),path=require('path');"
    "const stripJsonc=s=>s.replace(/\\/\\*[\\s\\S]*?\\*\\//g,'').replace(/(^|[^:])\\/\\/.*$/gm,'$1').replace(/,\\s*([}\\]])/g,'$1');"
    "if(fs.existsSync('package.json')){"
    "let pkg={};try{pkg=JSON.parse(fs.readFileSync('package.json','utf8'));}catch{}"
    "const names=new Set([...Object.keys(pkg.dependencies||{}),...Object.keys(pkg.devDependencies||{})]);"
    "const stubbed=[];const lines=[];"
    "for(const n of [...names].sort()){"
    "if(!n||n.startsWith('@types/')||n.startsWith('.')||n.includes('\\\\'))continue;"
    "const ok=[path.join('node_modules',n),path.join('/node_modules',n),path.join('/deps/node_modules',n)].some(p=>fs.existsSync(p));"
    "if(!ok){stubbed.push(n);lines.push('declare module '+JSON.stringify(n)+';');lines.push('declare module '+JSON.stringify(n+'/*')+';');}"
    "}"
    "if(stubbed.length){"
    "fs.writeFileSync('__thefactory_external_deps.d.ts',lines.join('\\n')+'\\n');"
    "fs.writeFileSync('__thefactory_stubbed_deps.txt',stubbed.join(','));"
    "if(fs.existsSync('tsconfig.json')){"
    "let cfg={};try{cfg=JSON.parse(stripJsonc(fs.readFileSync('tsconfig.json','utf8')));}catch{}"
    "const ext={extends:'./tsconfig.json'};"
    "if(Array.isArray(cfg.include)){ext.include=[...cfg.include,'__thefactory_external_deps.d.ts'];}"
    "if(Array.isArray(cfg.files)){ext.files=[...cfg.files,'__thefactory_external_deps.d.ts'];}"
    "if(!ext.include&&!ext.files){ext.include=['src','tests','vite.config.ts','__thefactory_external_deps.d.ts'];}"
    "fs.writeFileSync('__thefactory_tsconfig.json',JSON.stringify(ext,null,2)+'\\n');"
    "}"
    "}"
    "}"
)


_TS_COMPILE_CHECK_COMMAND = (
    "mkdir -p /tmp/tscw && cp -R /workspace/. /tmp/tscw/ && cd /tmp/tscw && "
    "if [ -d /deps/node_modules ] && [ ! -e node_modules ]; then ln -s /deps/node_modules node_modules; "
    "elif [ -d /node_modules ] && [ ! -e node_modules ]; then ln -s /node_modules node_modules; fi && "
    f"node -e {_TS_EXTERNAL_DEPS_STUB_SCRIPT!r} >/dev/null 2>&1 || true; "
    "if [ -f __thefactory_stubbed_deps.txt ]; then echo \"__THEFACTORY_STUBBED_DEPS__=$(cat __thefactory_stubbed_deps.txt)\" >&2; fi; "
    "if [ -f __thefactory_tsconfig.json ]; then /node_modules/.bin/tsc -p __thefactory_tsconfig.json --noEmit --skipLibCheck; "
    "elif [ -f tsconfig.json ]; then /node_modules/.bin/tsc -p tsconfig.json --noEmit --skipLibCheck; "
    "else "
    "srcs=$(find . -maxdepth 4 -type f \\( -name '*.ts' -o -name '*.tsx' \\) ! -name 'test_*' | tr '\\n' ' '); "
    "[ -n \"$srcs\" ] && /node_modules/.bin/tsc --noEmit --skipLibCheck --target ES2022 --module ESNext "
    "--moduleResolution bundler --lib ES2022,DOM,DOM.Iterable $srcs; "
    "fi"
)


def _extract_stubbed_deps_from_stderr(stderr_text: str) -> tuple[str, list[str]]:
    """Extract and strip ``__THEFACTORY_STUBBED_DEPS__=...`` sentinel lines from stderr."""
    if _TS_STUBBED_DEPS_SENTINEL not in str(stderr_text or ""):
        return stderr_text, []
    cleaned_lines: list[str] = []
    stubbed: list[str] = []
    for line in str(stderr_text).splitlines():
        if line.strip().startswith(_TS_STUBBED_DEPS_SENTINEL):
            raw_list = line.strip()[len(_TS_STUBBED_DEPS_SENTINEL):]
            for item in raw_list.split(","):
                name = item.strip()
                if name and name not in stubbed:
                    stubbed.append(name)
        else:
            cleaned_lines.append(line)
    return "\n".join(cleaned_lines), stubbed


async def run_typescript_compile_check(
    *,
    mission_id: str,
    generated_output: dict[str, Any],
    language: str,
    settings: Any,
    testdata_manifest: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Run ``tsc --noEmit`` and always return an explicit status: PASS, FAIL, BLOCKED, or NOT_EXECUTED."""
    normalized_language = str(language or generated_output.get("language") or "").lower()
    if normalized_language != "typescript":
        return {"status": "NOT_EXECUTED", "reason": "non_typescript_target", "execution_type": "not_run"}
    if _vendored_test_runtime("typescript", settings) is None:
        return {"status": "NOT_EXECUTED", "reason": "typescript_runtime_unavailable", "execution_type": "not_run"}
    bundle = str(generated_output.get("generated_code") or "")
    bundle_tree = _bundle_tree_files(bundle)
    ts_files = [p for p in bundle_tree if p.lower().endswith((".ts", ".tsx"))]
    if len(ts_files) <= 1 and "tsconfig.json" not in bundle_tree:
        return {"status": "NOT_EXECUTED", "reason": "insufficient_typescript_files", "execution_type": "not_run"}
    docker_bin = str(getattr(settings, "docker_bin", "docker") or "docker")
    if not await _check_docker_available(docker_bin):
        return {"status": "BLOCKED", "reason": "docker_unavailable", "execution_type": "docker_unavailable"}
    filename = str(generated_output.get("filename") or "output.ts")
    code, bundle_siblings = _unbundle_source(bundle, filename)
    ts_manifest: dict[str, Any] = {
        "base_image": _BROWSER_SMOKE_IMAGE,
        "run_command": _TS_COMPILE_CHECK_COMMAND,
        "verified_scope": "typescript-typecheck",
    }
    prov = (
        testdata_manifest.get("provisioning_manifest")
        if isinstance(testdata_manifest, dict)
        and isinstance(testdata_manifest.get("provisioning_manifest"), dict)
        else (
            generated_output.get("provisioning_manifest")
            if isinstance(generated_output.get("provisioning_manifest"), dict)
            else None
        )
    )
    if prov is not None:
        ts_manifest["provisioning_manifest"] = prov
    raw = await _execute_in_sandbox(
        docker_bin=docker_bin,
        mission_id=mission_id,
        filename=filename,
        code=code,
        test_code="",
        testdata_manifest=ts_manifest,
        language="typescript",
        settings=settings,
        bundle_siblings=bundle_siblings,
        bundle_tree=bundle_tree,
    )
    if raw.get("execution_type") != "docker_live":
        return {
            **raw,
            "status": "BLOCKED",
            "reason": f"non_live_execution:{raw.get('execution_type') or 'unknown'}",
        }
    stubbed = raw.get("external_deps_stubbed")
    has_stubs = isinstance(stubbed, list) and bool(stubbed)
    exit_code = raw.get("exit_code")
    passed = exit_code == 0 and raw.get("verdict") != "TIMEOUT"
    return {
        **raw,
        "status": "PASS" if passed else "FAIL",
        "verdict": "PASS" if passed else "FAIL",
        "passed": passed,
        "verified_scope": "typescript-typecheck",
        "verified_scope_detail": (
            "typecheck_with_external_stubs" if has_stubs else "typecheck"
        ),
        "not_exercised_note": (
            f"External packages stubbed for offline typecheck ({', '.join(stubbed)}); "
            "runtime compatibility of stubbed packages is not proven here."
            if has_stubs
            else None
        ),
    }


async def _maybe_typescript_compile_check(
    *,
    mission_id: str,
    generated_output: dict[str, Any],
    language: str,
    settings: Any,
    testdata_manifest: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Short-circuit helper for ``run_runtime_qc``: returns a report dict only on FAIL."""
    result = await run_typescript_compile_check(
        mission_id=mission_id,
        generated_output=generated_output,
        language=language,
        settings=settings,
        testdata_manifest=testdata_manifest,
    )
    if result.get("status") != "FAIL":
        return None
    return result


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
    # Strip the packaging bundle header before anything compiles or lints this.
    # Every downstream consumer -- the artifact smoke check, the syntax check and
    # the workspace write -- reads `code`, so unbundling once here fixes all of
    # them, and keeps any sibling files for the workspace.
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

    # GUI/library/server/interactive cannot be judged by run-to-exit. Prefer
    # unit tests when present; otherwise parse-or-compile, or DRY_RUN.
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
    # Frameworks the generated tests need but the offline image lacks. Those
    # tests cannot run here; the artifact itself still can, and the report says
    # which tests were set aside and why rather than silently dropping them.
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

    # An artifact needing a third-party package cannot run here at all: the
    # sandbox is --network=none by design and nothing can be fetched. Saying so
    # is the honest outcome unless the dependency provisioner supplied it.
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

    # Fill in the runtime for this language when the manifest does not pin one.
    # Both the image and the command must come from the same entry: supplying an
    # image without its command (or vice versa) is how a JavaScript artifact
    # ended up running `node` inside the Python image.
    # Carry the specialist's own usage example through to the sandbox, so the
    # artifact is invoked the way it was documented to be invoked.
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


# Service names must be valid compose keys; anything else is rejected/sanitized.
_SERVICE_NAME_RE = re.compile(r"[^A-Za-z0-9_-]")


def _safe_service_name(value: Any, fallback: str) -> str:
    name = _SERVICE_NAME_RE.sub("-", str(value or "").strip()) or fallback
    return name[:63]


def _build_rqca_compose_yml(
    mission_id: str,
    filename: str,
    code_tmpdir: str,
    testdata_manifest: dict[str, Any],
) -> str:
    """Build a minimal, hardened docker-compose YAML for multi-container RQCA.

    The manifest's ``services`` list should be a list of dicts with at least
    ``name`` (str) and ``image`` (str).  The first entry is treated as the
    test-runner; additional entries are supporting services (e.g. Postgres).

    Every service carries the same sandbox hardening as the single-container
    path: dropped capabilities, no-new-privileges, read-only root filesystem,
    and CPU/memory caps. All operator-supplied values (image, command, env,
    names) are passed through ``json.dumps`` so they are emitted as quoted YAML
    scalars rather than interpolated verbatim — this prevents manifest
    injection via crafted images/commands/env values.

    Example manifest shape::

        {
          "multi_container": true,
          "services": [
            {"name": "test-runner", "image": "python:3.11-slim",
             "command": "python /workspace/output.py"},
            {"name": "db", "image": "postgres:16-alpine",
             "environment": {"POSTGRES_PASSWORD": "test"}}
          ]
        }

    Supporting services (index > 0) keep an internal network so the test-runner
    can reach them; the test-runner itself has no published ports and a
    read-only mount of the workspace.
    """
    services = testdata_manifest.get("services") or []
    try:
        timeout = int(testdata_manifest.get("timeout_seconds") or 30)
    except (TypeError, ValueError):
        timeout = 30
    try:
        memory_mb = int(testdata_manifest.get("memory_limit_mb") or 256)
    except (TypeError, ValueError):
        memory_mb = 256
    try:
        cpus = float(testdata_manifest.get("cpus") or 1.0)
    except (TypeError, ValueError):
        cpus = 1.0
    timeout = max(1, min(timeout, _MAX_TIMEOUT_SECONDS))
    memory_mb = max(64, min(memory_mb, _MAX_MEMORY_MB))
    cpus = max(0.25, min(cpus, 2.0))

    def _q(value: Any) -> str:
        # Emit any scalar as a JSON string, which is valid YAML and prevents the
        # value from being interpreted as YAML structure or shell tokens.
        return json.dumps(str(value))

    lines: list[str] = ["services:"]
    for i, svc in enumerate(services):
        if not isinstance(svc, dict):
            continue
        name = _safe_service_name(svc.get("name"), f"svc{i}")
        image = str(svc.get("image") or "python:3.11-slim")
        command = svc.get("command", "")
        env = svc.get("environment") or {}

        lines.append(f"  {name}:")
        lines.append(f"    image: {_q(image)}")
        lines.append('    user: "65534:65534"')
        lines.append(f"    mem_limit: {memory_mb}m")
        lines.append(f"    memswap_limit: {memory_mb}m")
        lines.append(f"    cpus: {cpus}")
        lines.append("    pids_limit: 64")
        lines.append("    read_only: true")
        lines.append("    tmpfs:")
        lines.append("      - /tmp:size=64m,mode=1777")
        lines.append("    cap_drop:")
        lines.append("      - ALL")
        lines.append("    security_opt:")
        lines.append("      - no-new-privileges:true")
        lines.append("    networks:")
        lines.append("      - rqca_internal")
        if i == 0:
            # test-runner mounts the workspace read-only and is the exit-code source
            lines.append("    working_dir: /workspace")
            lines.append("    volumes:")
            lines.append(f"      - {_q(code_tmpdir + ':/workspace:ro')}")
        if command:
            lines.append(f"    command: {_q(command)}")
        if isinstance(env, dict) and env:
            lines.append("    environment:")
            for k, v in env.items():
                lines.append(f"      {_q(str(k))}: {_q(v)}")
        if i == 0 and len(services) > 1:
            # test-runner waits for supporting services
            dep_names = [
                _safe_service_name(s.get("name"), f"svc{j}")
                for j, s in enumerate(services[1:], start=1)
            ]
            lines.append("    depends_on:")
            for dep in dep_names:
                lines.append(f"      {dep}:")
                lines.append("        condition: service_started")
    lines.append("networks:")
    lines.append("  rqca_internal:")
    lines.append("    internal: true")
    return "\n".join(lines) + "\n"


def _sandbox_verdict(
    *,
    exit_matched: bool,
    exercised: bool,
    syntax_only: bool,
    matched_failure_pattern: str | None,
) -> tuple[str, bool, str | None]:
    """Decide PASS / FAIL / DRY_RUN from what the sandbox actually observed.

    A bare launch (no derived invocation) is not evidence either way: a CLI
    asked for a file path *should* exit non-zero when given none, and exit 0
    only proves the process started. Promoting that to PASS is how
    ``started_only`` authorized delivery. A syntax-only compile success is
    also not a functional PASS -- fail still means the artifact is broken.
    """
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


def _stage_rqca_workspace(
    *,
    tmpdir: str,
    filename: str,
    code: str,
    test_code: str,
    testdata_manifest: dict[str, Any],
    bundle_siblings: dict[str, str] | None,
    bundle_tree: dict[str, str] | None,
    language: str = "",
) -> None:
    """Materialise primary artifact, safe sibling/nested tree files, tests, and fixtures."""
    workspace = Path(tmpdir)
    resolved_test_name = _test_filename_for_language(filename, language)
    (workspace / filename).write_text(code, encoding="utf-8")
    for sibling_name, sibling_body in (bundle_siblings or {}).items():
        safe_name = Path(sibling_name).name
        if not safe_name or safe_name in {filename, resolved_test_name, f"test_{filename}"}:
            continue
        (workspace / safe_name).write_text(sibling_body, encoding="utf-8")
    root = workspace.resolve()
    for rel_path, body in (bundle_tree or {}).items():
        target = (workspace / rel_path).resolve()
        if root not in target.parents:
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(body, encoding="utf-8")
    if test_code.strip():
        (workspace / resolved_test_name).write_text(test_code, encoding="utf-8")

    # Materialise any file the derived invocation names. /workspace is
    # mounted read-only inside the sandbox, but it is writable here, before
    # the mount -- and the program only reads these.
    raw_args = testdata_manifest.get("invocation_args")
    invocation_args = [str(a) for a in raw_args] if isinstance(raw_args, list) else []
    for argument in invocation_args:
        if argument.startswith("-") or "/" in argument or argument in {".", ".."}:
            continue
        fixture = workspace / argument
        if not fixture.exists():
            fixture.write_text(_fixture_content(testdata_manifest), encoding="utf-8")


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
        # The framework lives only in the factory image; the language image
        # would report "run-tests: not found" as if the artifact had failed.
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
    # Set only by the single-container path, which no longer holds a `proc`.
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
            # The compose plugin is not shipped in the orchestrator image (see
            # services/orchestrator/Dockerfile for why) and compose execution
            # must never bypass SANDBOX_EXECUTOR_URL.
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
            # ── Multi-container path: build hardened compose file, delegate to sandbox_exec ──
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
            # ── Single-container path (default) ─────────────────────────────────
            install_script = "#!/bin/sh\nset -e\n" + "\n".join(install_commands)
            (workspace / "install.sh").write_text(install_script, encoding="utf-8")
            # Appending targets the RUN step: every entry in _LANGUAGE_RUNTIMES
            # puts it last, with any build step joined ahead of it by ' && '.
            invoked_command = run_command
            # Derived arguments belong to the PROGRAM. Appended to a test-runner
            # command they became `unittest discover ... --mock`, which the
            # runner rejects: a FAIL that said nothing about the artifact.
            if invocation_args and not tests_selected:
                invoked_command = run_command + " " + " ".join(
                    shlex.quote(argument) for argument in invocation_args
                )
            full_command = (
                f"sh /workspace/install.sh && {invoked_command}"
                if install_commands
                else invoked_command
            )
            # UPG-50: the hardened docker-run invocation now lives in
            # sandbox_exec so RQCA and behavioural equivalence share exactly one
            # set of security flags. Do not re-inline a docker command here.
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
                # The artifact never ran. Not a PASS, and never a FAIL of the
                # generated code: see sandbox_exec.ensure_sandbox_image.
                return _dry_run_report(
                    mission_id=mission_id,
                    language=language,
                    filename=filename,
                    testdata_manifest=testdata_manifest,
                    reason=f"sandbox infrastructure error: {sandbox_result.infrastructure_error}",
                )
            if sandbox_result.timed_out:
                return _timeout_report(
                    mission_id=mission_id, language=language, filename=filename,
                    timeout_seconds=timeout, started_at=started_at,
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

    # Some runtimes report a fatal problem without a non-zero exit code, so the
    # exit code alone is not a verdict. Mathics is the case that forced this:
    # Wolfram evaluates an undefined symbol to itself instead of erroring, so
    # Python source produced Syntax::sntxf messages and exit 0. Treating that as
    # a pass would assert a verification that never happened.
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
        # Recorded so a surprising verdict can be traced to a third-party
        # toolchain image rather than assumed to be a defect in the artifact.
        "base_image_official": language.strip().lower() not in _UNOFFICIAL_IMAGE_LANGUAGES,
        # Present only when a licence-free subset interpreter stood in for the
        # vendor runtime, so nothing downstream can read this pass as full
        # vendor compatibility.
        # What this verdict actually covers. "executed" means the artifact was
        # invoked the way its own usage example documents; "started_only" means
        # it was launched bare, so only startup was observed.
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
        # Mirrored into not_exercised_note so one field answers "why is there no
        # correctness evidence?" across both non-executing paths. They diverged:
        # the live-but-no-arguments path set only not_exercised_note and this one
        # set only dry_run_reason, so a reader checking one saw None and could
        # reasonably conclude the reason was never recorded at all.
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

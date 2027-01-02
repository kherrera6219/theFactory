"""Sandbox workspace staging, bundle unpacking, and command-selection helpers for RQCA."""

from __future__ import annotations

import json
import re
import shlex
from collections.abc import Mapping
from contextlib import suppress
from pathlib import Path
from typing import Any

from .sandbox_exec import (
    MAX_MEMORY_MB as _SHARED_MAX_MEMORY_MB,
)
from .sandbox_exec import (
    MAX_TIMEOUT_SECONDS as _SHARED_MAX_TIMEOUT_SECONDS,
)
from .sandbox_validators import (
    configured_seccomp_profile,
    validate_seccomp_profile,
)

_MAX_TIMEOUT_SECONDS = _SHARED_MAX_TIMEOUT_SECONDS
_MAX_MEMORY_MB = _SHARED_MAX_MEMORY_MB
_HTML_EXTENSIONS = {"html", "htm"}
_SCRIPT_EXTENSIONS = {"js", "mjs", "cjs", "ts", "tsx", "jsx"}
_NODE_CHECK_LANGUAGES = {"javascript", "typescript"}


def _rqca() -> Any:
    """Resolve the live ``rqca_agent`` facade module so test monkeypatches apply."""
    from . import rqca_agent  # noqa: PLC0415

    return rqca_agent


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

    if not _looks_like_shell_invocation(line, tokens, filename):
        return []

    stem = Path(filename).stem
    for index, token in enumerate(tokens):
        base = Path(token).name
        if base == filename or Path(base).stem == stem:
            return [t for t in tokens[index + 1 :] if t]

    return []


def _fixture_content(testdata_manifest: dict[str, Any]) -> str:
    """Content for any input file the derived invocation refers to."""
    inputs = testdata_manifest.get("synthetic_inputs")
    if isinstance(inputs, list):
        for entry in inputs:
            if isinstance(entry, dict) and str(entry.get("input_data") or "").strip():
                return str(entry["input_data"])
    # Deterministic default with repeated tokens, so a counting or aggregating
    # tool produces something more interesting than a single line.
    return "the quick brown fox\nthe lazy dog\nthe quick fox\n"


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

_VENDORED_TEST_COMMAND = "/opt/factory/run-tests {filename} {test_filename}"


def _vendored_framework_satisfies(language: str, dependency: str, settings: Any) -> bool:
    runtime = _rqca()._vendored_test_runtime(language, settings)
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
    if not template and _rqca()._vendored_test_runtime(language, settings):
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
    """Choose the sandbox command. Generated tests beat a default run_command."""
    if testdata_manifest.get("makefile_test") and testdata_manifest.get("run_command"):
        return str(testdata_manifest["run_command"]), True
    test_command = _rqca()._resolve_test_command(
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


# Service names must be valid compose keys; anything else is rejected/sanitized.
_SERVICE_NAME_RE = re.compile(r"[^A-Za-z0-9_-]")


def _safe_service_name(value: Any, fallback: str) -> str:
    name = _SERVICE_NAME_RE.sub("-", str(value or "").strip()) or fallback
    return name[:63]


def _clamp_sandbox_limits(testdata_manifest: dict[str, Any]) -> tuple[int, int, float]:
    """Parse and clamp timeout, memory MB, and CPU limits from a manifest."""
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
    return (
        max(1, min(timeout, _MAX_TIMEOUT_SECONDS)),
        max(64, min(memory_mb, _MAX_MEMORY_MB)),
        max(0.25, min(cpus, 2.0)),
    )


def _format_compose_service_lines(
    index: int,
    svc: dict[str, Any],
    services: list[Any],
    code_tmpdir: str,
    memory_mb: int,
    cpus: float,
    security_opts: list[str] | None = None,
) -> list[str]:
    """Render a single hardened docker-compose service block."""
    def _q(value: Any) -> str:
        return json.dumps(str(value))

    name = _safe_service_name(svc.get("name"), f"svc{index}")
    image = str(svc.get("image") or _rqca()._PINNED_OFFICIAL_IMAGE_DIGESTS["python:3.11-slim"])
    command = svc.get("command", "")
    env = svc.get("environment") or {}
    if security_opts is None:
        resolved_seccomp = configured_seccomp_profile()
        effective_security_opts = ["no-new-privileges:true"]
        if resolved_seccomp:
            effective_security_opts.append(f"seccomp={resolved_seccomp}")
    else:
        effective_security_opts = list(security_opts)
    lines = [
        f"  {name}:",
        f"    image: {_q(image)}",
        '    user: "65534:65534"',
        f"    mem_limit: {memory_mb}m",
        f"    memswap_limit: {memory_mb}m",
        f"    cpus: {cpus}",
        "    pids_limit: 256",
        "    read_only: true",
        "    tmpfs:",
        "      - /tmp:size=64m,mode=1777,exec",
        "    cap_drop:",
        "      - ALL",
        "    security_opt:",
        *[f"      - {_q(opt)}" for opt in effective_security_opts],
        "    networks:",
        "      - epic_internal",
    ]
    if index == 0:
        lines.extend([
            "    working_dir: /workspace",
            "    volumes:",
            f"      - {_q(code_tmpdir + ':/workspace:ro')}",
        ])
    if command:
        lines.append(f"    command: {_q(command)}")
    if isinstance(env, dict) and env:
        lines.append("    environment:")
        for k, v in env.items():
            lines.append(f"      {_q(str(k))}: {_q(v)}")
    if index == 0 and len(services) > 1:
        dep_names = [
            _safe_service_name(s.get("name"), f"svc{j}")
            for j, s in enumerate(services[1:], start=1)
        ]
        lines.append("    depends_on:")
        for dep in dep_names:
            lines.append(f"      {dep}:")
            lines.append("        condition: service_started")
    return lines


def _build_rqca_compose_yml(
    mission_id: str,
    filename: str,
    code_tmpdir: str,
    testdata_manifest: dict[str, Any],
    *,
    seccomp_profile: str | Path | None = None,
) -> str:
    """Build a minimal, hardened docker-compose YAML for multi-container RQCA."""
    services = testdata_manifest.get("services") or []
    _timeout, memory_mb, cpus = _clamp_sandbox_limits(testdata_manifest)
    resolved_seccomp = (
        configured_seccomp_profile()
        if seccomp_profile is None
        else (validate_seccomp_profile(seccomp_profile) if str(seccomp_profile).strip() else None)
    )
    security_opts = ["no-new-privileges:true"]
    if resolved_seccomp:
        security_opts.append(f"seccomp={resolved_seccomp}")
    lines: list[str] = ["services:"]
    for i, svc in enumerate(services):
        if isinstance(svc, dict):
            lines.extend(
                _format_compose_service_lines(
                    i,
                    svc,
                    services,
                    code_tmpdir,
                    memory_mb,
                    cpus,
                    security_opts=security_opts,
                )
            )
    lines.extend(["networks:", "  epic_internal:", "    internal: true"])
    return "\n".join(lines) + "\n"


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

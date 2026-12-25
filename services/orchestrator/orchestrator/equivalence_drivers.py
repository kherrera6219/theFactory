"""Language driver builders, classifiers, and staging helpers for equivalence execution.

Extracted from :mod:`orchestrator.equivalence_execution` to keep each module
focused and maintainable. Nothing here starts a container or invokes Docker —
all sandbox execution remains solely in :mod:`orchestrator.sandbox_exec`.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

BEHAVIOURAL_SCHEMA_VERSION = "1.0.0"

# Polyglot direct-call behavioural equivalence across Python, JavaScript, and TypeScript.
SUPPORTED_LANGUAGES = frozenset({"python", "javascript", "typescript"})

_DEFAULT_IMAGE = "python:3.11-slim"
_PER_VECTOR_TIMEOUT_SECONDS = 15
_PER_VECTOR_MEMORY_MB = 256
# Bound total work: a module with hundreds of functions must not turn one
# mission into hundreds of container starts.
_MAX_VECTORS = 25

_DRIVER_FILENAME = "__equivalence_driver__.py"
_STDIN_FILENAME = "__contract_stdin__.txt"
_CLI_TIMEOUT_SECONDS = 60
_CLI_MEMORY_MB = 512

_TEST_PATH_MARKERS = ("/tests/", "/test/", "/__tests__/")
_TEST_FILE_SUFFIXES = (
    "test.java",
    "tests.java",
    "test.cs",
    "tests.cs",
    "test.php",
    "tests.php",
    "test.go",
    "test.kt",
    "test.scala",
)


def _normalise_language(value: Any) -> str:
    return str(value or "").strip().lower()


def _extract_executable_vector(
    function: dict[str, Any], vector: Any
) -> dict[str, Any] | None:
    if not isinstance(vector, dict):
        return None
    raw_out = vector.get("out")
    if not isinstance(raw_out, dict) or not raw_out.get("executable"):
        return None
    raw_in = vector.get("in")
    inputs = raw_in if isinstance(raw_in, dict) else {}
    args = inputs.get("args")
    if not isinstance(args, dict):
        return None
    return {
        "fn_id": str(function.get("fn_id") or ""),
        "fn_name": str(function.get("name") or ""),
        "case": str(inputs.get("case") or "nominal"),
        "args": args,
        "expected": raw_out.get("expected"),
        "expected_type": raw_out.get("expected_type"),
    }


def collect_executable_vectors(
    rir_module: dict[str, Any], *, limit: int = _MAX_VECTORS
) -> list[dict[str, Any]]:
    """Return the executable equivalence vectors in *rir_module*.

    Each entry carries the owning function's identity so a failure can be
    attributed to a specific function rather than to the mission as a whole.
    """
    collected: list[dict[str, Any]] = []
    functions = rir_module.get("fns")
    if not isinstance(functions, list):
        return collected

    for function in functions:
        if not isinstance(function, dict) or function.get("projection_method") != "ast_v1":
            continue
        tests = function.get("tests")
        vectors = tests.get("equivalence_vectors") if isinstance(tests, dict) else None
        if not isinstance(vectors, list):
            continue
        for vector in vectors:
            entry = _extract_executable_vector(function, vector)
            if entry is None:
                continue
            collected.append(entry)
            if len(collected) >= limit:
                return collected
    return collected


def _build_js_ts_driver(
    *, artifact_filename: str, fn_name: str, args: dict[str, Any] | list[Any]
) -> str:
    """Return a JavaScript/TypeScript driver that imports the artifact and calls one function."""
    payload = json.dumps(json.dumps(args))
    target_path = json.dumps(f"/workspace/{artifact_filename}")
    fn_literal = json.dumps(fn_name)
    return f"""\
const _ARGS = JSON.parse({payload});
const _TARGET_PATH = {target_path};
const _FN_NAME = {fn_literal};

async function _main() {{
  let mod;
  try {{
    mod = await import("file://" + _TARGET_PATH);
  }} catch (err) {{
    return {{ status: "import_error", error: String(err && err.message ? err.message : err) }};
  }}
  const target = (mod && mod[_FN_NAME]) || (mod && mod.default && mod.default[_FN_NAME]);
  if (typeof target !== "function") {{
    return {{ status: "missing_function", error: _FN_NAME }};
  }}
  const argList = Array.isArray(_ARGS) ? _ARGS : Object.values(_ARGS || {{}});
  try {{
    const result = await target(...argList);
    return {{ status: "ok", result: result, result_type: typeof result }};
  }} catch (err) {{
    return {{
      status: "raised",
      error: String(err && err.message ? err.message : err),
      traceback: String(err && err.stack ? err.stack : "").slice(-800),
    }};
  }}
}}

_main().then((verdict) => {{
  console.log("__EQV__" + JSON.stringify(verdict));
}});
"""


def _driver_spec_for_language(language: str) -> tuple[str, str, str]:
    """Return (driver_filename, base_image, command) for direct-call equivalence."""
    normalized = _normalise_language(language)
    if normalized in {"javascript", "typescript"}:
        from .rqca_agent import _LANGUAGE_RUNTIMES

        runtime = _LANGUAGE_RUNTIMES.get(normalized, {})
        base_image = str(runtime.get("base_image") or "node:20-slim")
        driver_filename = (
            "__equivalence_driver__.ts"
            if normalized == "typescript"
            else "__equivalence_driver__.mjs"
        )
        run_cmd = str(runtime.get("run_command") or "node /workspace/{filename}").format(
            filename=driver_filename,
            stem=Path(driver_filename).stem,
        )
        return driver_filename, base_image, run_cmd
    return _DRIVER_FILENAME, _DEFAULT_IMAGE, f"python /workspace/{_DRIVER_FILENAME}"


def _build_driver(
    *,
    artifact_filename: str,
    fn_name: str,
    args: dict[str, Any] | list[Any],
    language: str = "python",
) -> str:
    """Return a language driver that imports the artifact and calls one function.

    The driver is written into the read-only workspace alongside the artifact
    and prints a single JSON line, so the harness never has to parse arbitrary
    program output.

    Argument values are injected via ``json.loads`` of an embedded literal
    rather than interpolated as source, so a hostile value cannot escape into
    executable code inside the sandbox.
    """
    if _normalise_language(language) in {"javascript", "typescript"}:
        return _build_js_ts_driver(
            artifact_filename=artifact_filename, fn_name=fn_name, args=args
        )
    module_name = Path(artifact_filename).stem
    payload = json.dumps(json.dumps(args))  # double-encoded: a safe str literal
    return f'''\
import importlib.util, json, sys, traceback

_ARGS = json.loads({payload})

def _main():
    spec = importlib.util.spec_from_file_location(
        {module_name!r}, "/workspace/{artifact_filename}"
    )
    if spec is None or spec.loader is None:
        return {{"status": "import_error", "error": "cannot load artifact"}}
    module = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(module)
    except Exception as exc:
        return {{"status": "import_error", "error": f"{{type(exc).__name__}}: {{exc}}"}}

    target = getattr(module, {fn_name!r}, None)
    if target is None or not callable(target):
        return {{"status": "missing_function", "error": {fn_name!r}}}

    try:
        result = target(*(_ARGS if isinstance(_ARGS, list) else list(_ARGS.values())))
    except Exception as exc:
        return {{
            "status": "raised",
            "error": f"{{type(exc).__name__}}: {{exc}}",
            "traceback": traceback.format_exc()[-800:],
        }}

    try:
        json.dumps(result)
        serialisable = result
    except (TypeError, ValueError):
        serialisable = repr(result)
    return {{"status": "ok", "result": serialisable, "result_type": type(result).__name__}}

print("__EQV__" + json.dumps(_main()))
'''


def _parse_driver_output(stdout: str) -> dict[str, Any]:
    """Extract the driver's JSON verdict from *stdout*.

    The artifact may print anything it likes; only the sentinel-prefixed final
    line is trusted.
    """
    for line in reversed(stdout.splitlines()):
        if line.startswith("__EQV__"):
            try:
                parsed = json.loads(line[len("__EQV__") :])
            except json.JSONDecodeError:
                return {"status": "unparseable", "error": "driver output not JSON"}
            return parsed if isinstance(parsed, dict) else {"status": "unparseable"}
    return {"status": "no_output", "error": "driver produced no verdict line"}


def _classify(vector: dict[str, Any], verdict: dict[str, Any]) -> tuple[str, str]:
    """Return ``(outcome, message)`` for one executed vector.

    ``passed`` is reserved for a vector with a recorded expectation that the
    artifact actually matched. A vector with ``expected = null`` can only reach
    ``executed_without_error`` — it is evidence the function runs on that input,
    not evidence it is correct.
    """
    status = verdict.get("status")
    label = f"{vector['fn_name']}[{vector['case']}]"

    if status == "ok":
        if vector.get("expected") is None:
            return "executed_without_error", f"{label}: returned {verdict.get('result')!r}"
        if verdict.get("result") == vector.get("expected"):
            return "passed", f"{label}: matched expected output"
        return (
            "failed",
            f"{label}: expected {vector['expected']!r}, got {verdict.get('result')!r}",
        )
    if status == "raised":
        return "failed", f"{label}: raised {verdict.get('error')}"
    if status == "missing_function":
        return "skipped", f"{label}: function not found in artifact"
    if status == "import_error":
        return "failed", f"{label}: artifact failed to import — {verdict.get('error')}"
    return "skipped", f"{label}: {verdict.get('error') or status}"


def _vector_identity(vector: dict[str, Any]) -> dict[str, Any]:
    return {
        "fn_id": vector.get("fn_id"),
        "fn_name": vector.get("fn_name"),
        "case": vector.get("case"),
        "args": vector.get("args"),
    }


def _contract_base(
    *, mission_id: str, language: str, vectors: list[dict[str, Any]]
) -> dict[str, Any]:
    return {
        "schema_version": BEHAVIOURAL_SCHEMA_VERSION,
        "verification_scope": "behavioural",
        # What the expectations were derived from. "contract_oracle" vectors come
        # from the approved acceptance criteria, authored without sight of the
        # implementation; "refined_ir" vectors come from source being ported.
        "verification_basis": "contract_oracle",
        "oracle_independence": "interface_only",
        "mission_id": mission_id,
        "language": language,
        "equivalence_vectors_passed": 0,
        "equivalence_vectors_total": len(vectors),
        "equivalence_vectors_executed_without_error": 0,
        "equivalence_vectors_skipped": 0,
        "equivalence_vectors_failed": 0,
        "criteria_total": 0,
        "criteria_with_vectors": 0,
        "findings": [],
        "vector_results": [],
    }


def _resolve_scala_main_class(source: str, default_stem: str) -> str:
    """Resolve the Scala entrypoint class/object name (with optional package)."""
    text = str(source or "")
    pkg_match = re.search(r"(?m)^\s*package\s+([A-Za-z_][\w.]*)", text)
    pkg = pkg_match.group(1).strip() if pkg_match else ""

    main_match = re.search(r"@main\s+def\s+([A-Za-z_]\w*)", text)
    entry = main_match.group(1) if main_match else ""

    if not entry:
        objects = list(re.finditer(r"(?m)^\s*(?:case\s+)?object\s+([A-Za-z_]\w*)", text))
        if objects:
            for idx, match in enumerate(objects):
                end = objects[idx + 1].start() if idx + 1 < len(objects) else len(text)
                body = text[match.start() : end]
                if re.search(r"\bdef\s+main\s*\(|\bextends\s+App\b", body):
                    entry = match.group(1)
                    break
            if not entry:
                entry = objects[0].group(1)

    if not entry:
        return default_stem
    if pkg and not entry.startswith(f"{pkg}."):
        return f"{pkg}.{entry}"
    return entry


def _classify_contract_call(vector: dict[str, Any], verdict: dict[str, Any]) -> tuple[str, str]:
    from .contract_oracle import values_equal

    status = verdict.get("status")
    label = f"{vector['vector_id']} {vector['function']}()"
    if status == "ok":
        if values_equal(vector.get("expected"), verdict.get("result")):
            return "passed", f"{label}: matched the contract's expected value"
        return (
            "failed",
            f"{label}: criterion {vector['criterion_index'] + 1} expected "
            f"{vector.get('expected')!r}, got {verdict.get('result')!r}",
        )
    if status == "raised":
        return "failed", f"{label}: raised {verdict.get('error')}"
    if status == "import_error":
        return "failed", f"{label}: artifact failed to import: {verdict.get('error')}"
    if status == "missing_function":
        return "failed", f"{label}: function named in the interface is missing"
    return "skipped", f"{label}: {verdict.get('error') or status}"


def _classify_contract_cli(vector: dict[str, Any], result: Any) -> tuple[str, str]:
    from .contract_oracle import stdout_matches

    label = f"{vector['vector_id']} argv={vector['argv']!r}"
    problems: list[str] = []
    if result.exit_code != vector["expected_exit_code"]:
        problems.append(
            f"exit code {result.exit_code}, expected {vector['expected_exit_code']}"
        )
    expected_stdout = vector.get("expected_stdout")
    mode = vector.get("stdout_match", "exact")
    if expected_stdout is not None and not stdout_matches(expected_stdout, result.stdout, mode):
        problems.append(
            f"stdout ({mode}) expected {expected_stdout[:120]!r}, got {result.stdout[:120]!r}"
        )
    if problems:
        stderr = str(getattr(result, "stderr", "") or "").strip()
        if stderr:
            # The tail carries the compiler or runtime error an operator needs.
            problems.append(f"stderr: {stderr[-240:]!r}")
        return (
            "failed",
            f"{label}: criterion {vector['criterion_index'] + 1}: " + "; ".join(problems),
        )
    return "passed", f"{label}: matched the contract's expected behaviour"


def _is_test_source_path(rel_path: str) -> bool:
    norm = "/" + str(rel_path or "").lower().replace("\\", "/").lstrip("/")
    base = norm.rsplit("/", 1)[-1]
    return (
        any(marker in norm for marker in _TEST_PATH_MARKERS)
        or base.startswith("test_")
        or ".test." in base
        or ".spec." in base
        or "_test." in base
        or base.endswith(_TEST_FILE_SUFFIXES)
    )


def _is_library_without_cli_entrypoint(
    language: str,
    primary: str,
    siblings: dict[str, str],
    bundle_tree: dict[str, str] | None = None,
) -> bool:
    """Return True when a non-CALL_LANGUAGES bundle is a library with no CLI entrypoint.

    Prevents invoking raw ``java ClassName test`` / ``php tests/FooTest.php`` /
    ``gcc lib.c`` against library projects built with Maven, Composer, Make, or
    dotnet test while preserving strict checks for genuine CLI/PORT binaries.
    """
    lang = _normalise_language(language)
    all_files: dict[str, str] = {}
    if bundle_tree:
        all_files.update(bundle_tree)
    for name, body in (siblings or {}).items():
        if name not in all_files:
            all_files[name] = body
    all_files.setdefault("__primary__", primary)

    lower_names = {p.replace("\\", "/").lower() for p in all_files}
    lower_bases = {p.rsplit("/", 1)[-1] for p in lower_names}
    non_test_bodies = [
        body for path, body in all_files.items() if not _is_test_source_path(path)
    ]
    joined = "\n".join(non_test_bodies)

    if lang == "java":
        has_manifest_or_pkg = (
            "pom.xml" in lower_bases
            or "build.gradle" in lower_bases
            or "build.gradle.kts" in lower_bases
            or bool(re.search(r"^\s*package\s+[A-Za-z_]", joined, re.MULTILINE))
        )
        has_main = bool(re.search(r"\bpublic\s+static\s+void\s+main\s*\(", joined))
        return has_manifest_or_pkg and not has_main
    if lang == "php":
        has_manifest_or_ns = (
            "composer.json" in lower_bases
            or bool(re.search(r"^\s*(?:namespace|class)\s+[A-Za-z_]", joined, re.MULTILINE))
        )
        has_cli = bool(
            re.search(r"\$argv\b|\bgetopt\s*\(|php://stdin|\bSTDIN\b|#!/usr/bin/env\s+php", joined)
        )
        return has_manifest_or_ns and not has_cli
    if lang in {"c", "cpp"}:
        has_lib_markers = (
            "makefile" in lower_bases
            or any(name.endswith((".h", ".hpp")) for name in lower_bases)
        )
        has_main = bool(re.search(r"\bint\s+main\s*\(", joined))
        return has_lib_markers and not has_main
    if lang == "csharp":
        has_proj = any(name.endswith(".csproj") for name in lower_bases)
        has_main = bool(
            re.search(
                r"\bstatic\s+(?:async\s+)?(?:Task(?:<[^>]+>)?|void|int)\s+Main\s*\(",
                joined,
            )
        )
        has_top_cli = bool(re.search(r"\bConsole\.Read|\bargs\s*\[", joined))
        return has_proj and not has_main and not has_top_cli
    if lang == "go":
        return not bool(re.search(r"\bfunc\s+main\s*\(", joined))
    return False


def _write_safe_relative(
    workspace: Path,
    ws_resolved: Path,
    raw_rel: str,
    body: str,
    reserved_names: set[str],
    *,
    nested_only: bool = False,
) -> None:
    clean_rel = str(raw_rel or "").replace("\\", "/").lstrip("/")
    clean_rel = re.sub(r"^[A-Za-z]:", "", clean_rel)
    parts = [p for p in clean_rel.split("/") if p and p not in {".", ".."}]
    if not parts or (nested_only and len(parts) <= 1):
        return
    joined_rel = "/".join(parts)
    if joined_rel in reserved_names:
        return
    dest = workspace / joined_rel
    if dest.resolve().is_relative_to(ws_resolved):
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(body, encoding="utf-8")


def _stage_equivalence_workspace(
    *,
    tmpdir: str,
    artifact_filename: str,
    primary: str,
    siblings: dict[str, str],
    reserved_names: set[str],
    driver_filename: str | None = None,
    driver_code: str | None = None,
    stdin_text: str | None = None,
    bundle_tree: dict[str, str] | None = None,
    suppress_flat_tree_duplicates: bool = False,
) -> str | None:
    """Materialise primary, sibling, nested tree, driver, and stdin files synchronously."""
    workspace = Path(tmpdir)
    ws_resolved = workspace.resolve()
    (workspace / artifact_filename).write_text(primary, encoding="utf-8")
    tree = bundle_tree or {}
    tree_basenames = {Path(p).name for p in tree}
    for name, body in siblings.items():
        safe = Path(name).name
        skip_flat = suppress_flat_tree_duplicates and safe in tree_basenames
        if safe and safe not in reserved_names and not skip_flat:
            (workspace / safe).write_text(body, encoding="utf-8")
        _write_safe_relative(
            workspace, ws_resolved, name, body, reserved_names, nested_only=True
        )
    for rel_path, body in tree.items():
        _write_safe_relative(workspace, ws_resolved, rel_path, body, reserved_names)
    if driver_filename and driver_code is not None:
        (workspace / driver_filename).write_text(driver_code, encoding="utf-8")
    if stdin_text:
        (workspace / _STDIN_FILENAME).write_text(stdin_text, encoding="utf-8")
        return f"/workspace/{_STDIN_FILENAME}"
    return None


def _normalize_paired_value(value: Any, rules: dict[str, Any]) -> Any:
    """Apply approved normalization rules to reference/candidate outputs before comparison."""
    ignore_fields = {str(f) for f in (rules.get("ignore_fields") or []) if str(f or "").strip()}
    norm_ws = bool(rules.get("normalize_whitespace", False))
    ignore_order = bool(rules.get("ignore_key_order", False))

    if isinstance(value, dict):
        items = {
            k: _normalize_paired_value(v, rules)
            for k, v in value.items()
            if str(k) not in ignore_fields
        }
        return dict(sorted(items.items())) if ignore_order else items
    if isinstance(value, list):
        mapped = [_normalize_paired_value(v, rules) for v in value]
        if ignore_order:
            return sorted(mapped, key=lambda x: json.dumps(x, sort_keys=True, default=str))
        return mapped
    if isinstance(value, float):
        return round(value, int(rules.get("float_precision") or 6))
    if isinstance(value, str) and norm_ws:
        return " ".join(value.split())
    return value


def _outputs_equivalent(ref_val: Any, cand_val: Any, rules: dict[str, Any]) -> bool:
    norm_ref = _normalize_paired_value(ref_val, rules)
    norm_cand = _normalize_paired_value(cand_val, rules)
    tol = float(rules.get("float_tolerance") or 0.0)
    if tol > 0.0 and isinstance(norm_ref, (int, float)) and isinstance(norm_cand, (int, float)):
        return abs(float(norm_ref) - float(norm_cand)) <= tol
    if tol > 0.0 and isinstance(norm_ref, dict) and isinstance(norm_cand, dict):
        if set(norm_ref.keys()) != set(norm_cand.keys()):
            return False
        return all(_outputs_equivalent(norm_ref[k], norm_cand[k], rules) for k in norm_ref)
    if tol > 0.0 and isinstance(norm_ref, list) and isinstance(norm_cand, list):
        return len(norm_ref) == len(norm_cand) and all(
            _outputs_equivalent(a, b, rules) for a, b in zip(norm_ref, norm_cand, strict=True)
        )
    return bool(norm_ref == norm_cand)

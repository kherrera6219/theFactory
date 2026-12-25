"""Pure classification, manifest-parsing, and splicing helpers for dependency absorption."""

from __future__ import annotations

import ast
import json
import logging
import re
import subprocess
import tempfile
from pathlib import Path
from typing import Any

LOGGER = logging.getLogger(__name__)

DEPENDENCY_SURVIVAL_SCHEMA_VERSION = "dependency_survival_justification.v1"

_PACKAGE_JSON_PATTERN = re.compile(
    r"(?im)^## FILE (?P<path>[^\n]*package\.json)\s*\n(?P<body>.*?)(?=^## FILE |\Z)",
    re.DOTALL,
)
_REQUIREMENTS_PATTERN = re.compile(
    r"(?im)^## FILE (?P<path>[^\n]*(requirements[^/\n\\]*\.txt|constraints[^/\n\\]*\.txt))\s*\n"
    r"(?P<body>.*?)(?=^## FILE |\Z)",
    re.DOTALL,
)
_PYPROJECT_PATTERN = re.compile(
    r"(?im)^## FILE (?P<path>[^\n]*pyproject\.toml)\s*\n(?P<body>.*?)(?=^## FILE |\Z)",
    re.DOTALL,
)

_PYTHON_STDLIB = {
    "argparse",
    "asyncio",
    "collections",
    "csv",
    "datetime",
    "functools",
    "hashlib",
    "hmac",
    "http",
    "importlib",
    "itertools",
    "json",
    "logging",
    "math",
    "os",
    "pathlib",
    "random",
    "re",
    "sqlite3",
    "ssl",
    "subprocess",
    "sys",
    "typing",
    "uuid",
}
_SECURITY_CRITICAL = {
    "argon2-cffi",
    "bcrypt",
    "certifi",
    "cryptography",
    "jose",
    "passlib",
    "pyjwt",
    "pyopenssl",
    "python-jose",
    "ssl",
}
_PLATFORM_RUNTIME = {
    "aiomysql",
    "asyncpg",
    "azure-identity",
    "boto3",
    "google-auth",
    "motor",
    "psycopg2",
    "pymongo",
    "redis",
    "redis-py",
}
_VALIDATION_SERIALIZATION = {"attrs", "marshmallow", "pydantic", "zod"}
_HTTP_CLIENTS = {"aiohttp", "axios", "httpx", "requests"}
_FRAMEWORK_CORE = {
    "django",
    "express",
    "fastapi",
    "flask",
    "next",
    "nextjs",
    "react",
    "starlette",
    "vue",
}
_COMPLEX_PARSERS = {
    "acorn",
    "babel",
    "esbuild",
    "esprima",
    "javalang",
    "parser",
    "typescript",
    "webpack",
}
_SAFETY_CRITICAL_MATH = {"numpy", "scipy", "sympy"}
_OBSERVABILITY = {"loguru", "structlog"}
_SMALL_PURE_UTILITIES = {
    "camelcase",
    "classnames",
    "clsx",
    "is-even",
    "is-odd",
    "kebabcase",
    "left-pad",
    "lodash.camelcase",
    "lodash.kebabcase",
    "lodash.snakecase",
    "slugify",
    "snakecase",
}
_BLOCKED_LICENSES = {"agpl", "agpl-3.0", "gpl", "gpl-2.0", "gpl-3.0", "proprietary"}


def _detect_used_symbols(source: str, library: str, language: str) -> list[str]:
    normalized = library.strip()
    if not normalized:
        return []
    if language == "python":
        symbols: list[str] = []
        for pattern in (
            rf"(?m)^\s*import\s+{re.escape(normalized)}(?:\s+as\s+(\w+))?",
            rf"(?m)^\s*from\s+{re.escape(normalized)}\s+import\s+([^\n#]+)",
        ):
            for match in re.finditer(pattern, source):
                captured = match.group(1)
                if captured:
                    symbols.extend(
                        item.strip().split(" as ")[-1]
                        for item in captured.split(",")
                        if item.strip()
                    )
                else:
                    symbols.append(normalized)
        return sorted(set(symbols)) or [normalized]
    if language in {"javascript", "typescript"}:
        if _js_import_present(source, normalized):
            return [normalized]
    return []


def validate_js_syntax(code: str) -> bool:
    """Validate JS/TS syntax with ``node --check``.

    Returns True when the code parses, or when Node.js is unavailable (so the
    splice is not blocked in environments without a Node runtime).
    """
    if not code.strip():
        return True
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".js", delete=False, encoding="utf-8"
        ) as handle:
            handle.write(code)
            tmp_path = handle.name
        try:
            result = subprocess.run(
                ["node", "--check", tmp_path],
                capture_output=True,
                text=True,
                timeout=5,
            )
            return result.returncode == 0
        finally:
            Path(tmp_path).unlink(missing_ok=True)
    except FileNotFoundError:
        return True  # node not available — skip validation rather than block
    except subprocess.TimeoutExpired as exc:
        LOGGER.warning(
            "validate_js_syntax timed out after %ss: %s",
            exc.timeout,
            exc,
        )
        return False
    except OSError as exc:
        LOGGER.warning("validate_js_syntax OS error; skipping validation: %s", exc)
        return True


def _js_import_present(source: str, library: str) -> bool:
    """Detect whether ``library`` is imported/required in JS/TS source."""
    lib = re.escape(library)
    patterns = (
        rf"\bfrom\s+['\"]{lib}['\"]",
        rf"\bimport\s+['\"]{lib}['\"]",
        rf"\brequire\(\s*['\"]{lib}['\"]\s*\)",
    )
    return any(re.search(pattern, source) for pattern in patterns)


def _splice_replacement(
    *,
    source: str,
    library: str,
    language: str,
    replacement: dict[str, Any],
) -> tuple[str, str, str]:
    replacement_code = str(replacement.get("replacement_code") or "")
    if not replacement_code.strip():
        return source, "skipped", "Replacement code is empty."

    if language == "python":
        import_pattern = re.compile(
            rf"(?m)^\s*(?:import\s+{re.escape(library)}(?:\s+as\s+\w+)?|"
            rf"from\s+{re.escape(library)}\s+import\s+[^\n#]+)\s*(?:#.*)?$"
        )
        modified = import_pattern.sub("", source).rstrip() + replacement_code + "\n"
        try:
            ast.parse(modified)
        except SyntaxError as exc:
            return source, "syntax_error", str(exc)
        return modified, "ok", "Replacement spliced into source."

    if language in {"javascript", "typescript"}:
        # Match: import X from 'lib'; import {X} from 'lib'; import 'lib'; const X = require('lib')
        lib_esc = re.escape(library)
        js_import_pattern = re.compile(
            rf"(?m)^\s*(?:"
            rf"import\s+(?:\*\s+as\s+\w+|\{{[^}}]*\}}|\w+(?:\s*,\s*\{{[^}}]*\}})?)\s+from\s+['\"]"
            rf"{lib_esc}['\"]"
            rf"|import\s+['\"]{lib_esc}['\"]"
            rf"|(?:const|let|var)\s+(?:\w+|\{{[^}}]*\}})\s*=\s*require\(\s*['\"]{lib_esc}['\"]\s*\))"
            rf"\s*;?\s*(?://.*)?$"
        )
        modified = js_import_pattern.sub("", source).rstrip() + replacement_code + "\n"
        if language == "javascript" and not validate_js_syntax(modified):
            return source, "syntax_error", "node --check rejected spliced JavaScript."
        return modified, "ok", "Replacement spliced into source."

    return source, "unsupported", f"Splicing not supported for language: {language}."


_FAMILY_CLASSIFICATION_RULES: tuple[tuple[set[str], str, str, str, bool, str], ...] = (
    (
        _SECURITY_CRITICAL,
        "keep",
        "Keep",
        "high",
        True,
        "Security-critical dependency is on the safety block list.",
    ),
    (
        _PLATFORM_RUNTIME,
        "wrap",
        "Wrap",
        "high",
        True,
        "Platform/runtime driver should be isolated, not absorbed.",
    ),
    (
        _VALIDATION_SERIALIZATION,
        "pin",
        "Pin",
        "medium",
        True,
        "Validation and serialization behavior is edge-case heavy.",
    ),
    (
        _HTTP_CLIENTS,
        "wrap",
        "Wrap",
        "medium",
        True,
        "HTTP client behavior includes TLS, pooling, and retry semantics.",
    ),
    (
        _FRAMEWORK_CORE,
        "keep",
        "Keep",
        "high",
        True,
        "Framework core dependency should not be auto-absorbed.",
    ),
    (
        _COMPLEX_PARSERS,
        "pin",
        "Pin",
        "medium",
        True,
        "Parser/compiler behavior is complex and version-sensitive.",
    ),
    (
        _SAFETY_CRITICAL_MATH,
        "keep",
        "Keep",
        "high",
        True,
        "Safety-critical math dependency must remain vetted.",
    ),
    (
        _OBSERVABILITY,
        "wrap",
        "Wrap",
        "medium",
        True,
        "Observability-impacting dependency should remain controlled.",
    ),
)


def _classification_outcome(
    name: str, license_id: str | None
) -> tuple[str, str, str, bool, bool, str]:
    if _license_blocks_absorption(license_id):
        return (
            "block",
            "Block",
            "high",
            False,
            True,
            "License blocks absorption or redistribution without legal review.",
        )
    if name in _PYTHON_STDLIB:
        return (
            "keep",
            "Keep",
            "low",
            name in {"hashlib", "hmac", "random", "ssl", "subprocess"},
            False,
            "Runtime or standard-library dependency should not be absorbed.",
        )
    for family, decision, category, risk_level, safety_blocked, rationale in _FAMILY_CLASSIFICATION_RULES:
        if _in_family(name, family):
            return decision, category, risk_level, safety_blocked, False, rationale
    if name == "lodash":
        return (
            "replace",
            "Replace",
            "medium",
            False,
            False,
            "Broad utility package should be replaced with narrower utilities "
            "or first-party helpers.",
        )
    if name in _SMALL_PURE_UTILITIES:
        return (
            "absorb",
            "Absorbable",
            "low",
            False,
            False,
            "Small deterministic utility is eligible for first-party replacement planning.",
        )
    return (
        "keep",
        "Keep",
        "medium",
        False,
        False,
        "Dependency survival requires explicit justification.",
    )


def _classify_dependency(entry: dict[str, Any], *, metadata: dict[str, Any]) -> dict[str, Any]:
    name = str(entry["normalized_name"])
    license_id = _license_for_dependency(name, metadata)
    decision, category, risk_level, safety_blocked, blocking, rationale = _classification_outcome(
        name, license_id
    )

    return {
        "dependency_id": entry["dependency_id"],
        "name": entry["name"],
        "normalized_name": name,
        "decision": decision,
        "category": category,
        "risk_level": risk_level,
        "safety_blocked": safety_blocked,
        "blocking": blocking,
        "license": license_id,
        "rationale": rationale,
        "source_refs": entry.get("source_refs", []),
        "usage_hints": entry.get("usage_hints", []),
    }


def _replacement_plan(
    classification: dict[str, Any],
    equivalence_passed: bool,
    security_passed: bool,
) -> dict[str, Any]:
    blocked_by = []
    if not equivalence_passed:
        blocked_by.append("equivalence_report")
    if not security_passed:
        blocked_by.append("security_compliance_report")
    return {
        "dependency_id": classification["dependency_id"],
        "name": classification["name"],
        "decision": "absorb",
        "status": "ready_for_planning" if not blocked_by else "gated",
        "blocked_by": blocked_by,
        "replacement_scope": "small pure utility helper",
        "requires_operator_approval": False,
        "modified_output_created": False,
        "rationale": classification["rationale"],
    }


def _survival_justification(mission_id: str, classification: dict[str, Any]) -> dict[str, Any]:
    return {
        "schema_version": DEPENDENCY_SURVIVAL_SCHEMA_VERSION,
        "justification_id": (
            f"dependency-survival-{mission_id}-{classification['normalized_name']}"
        ),
        "mission_id": mission_id,
        "dependency_id": classification["dependency_id"],
        "name": classification["name"],
        "decision": classification["decision"],
        "risk_level": classification["risk_level"],
        "safety_blocked": classification["safety_blocked"],
        "rationale": classification["rationale"],
        "review_required": classification["risk_level"] in {"medium", "high"},
    }


def _absorption_status(
    classification_report: dict[str, Any],
    planned_replacements: list[dict[str, Any]],
) -> str:
    if classification_report["blocking"]:
        return "blocked"
    if any(plan["status"] == "ready_for_planning" for plan in planned_replacements):
        return "planned"
    if planned_replacements:
        return "gated"
    return "not_applicable"


def _recommendations(
    classifications: list[dict[str, Any]],
    planned_replacements: list[dict[str, Any]],
) -> list[str]:
    recommendations: list[str] = []
    if any(item["safety_blocked"] for item in classifications):
        recommendations.append("Keep safety-blocked dependencies out of automatic absorption.")
    if any(item["decision"] == "wrap" for item in classifications):
        recommendations.append("Introduce internal adapters for wrapped dependencies.")
    if any(item["decision"] == "pin" for item in classifications):
        recommendations.append("Pin retained dependencies and attach CVE monitoring.")
    if planned_replacements:
        recommendations.append(
            "Generate first-party replacements only after equivalence and security evidence passes."
        )
    return recommendations


def _add_package_metadata(package_metadata: dict[str, Any], add: Any) -> None:
    for key in ("dependencies", "devDependencies", "optionalDependencies"):
        section = package_metadata.get(key)
        if isinstance(section, dict):
            for name, version in section.items():
                add(name, source=f"package_metadata.{key}", ecosystem="javascript", version=version)
        elif isinstance(section, list):
            for name in section:
                add(name, source=f"package_metadata.{key}")


def _add_bundle_package_json(source_code: str, add: Any) -> None:
    for match in _PACKAGE_JSON_PATTERN.finditer(source_code):
        try:
            payload = json.loads(match.group("body"))
        except json.JSONDecodeError:
            continue
        if not isinstance(payload, dict):
            continue
        for section in ("dependencies", "devDependencies", "optionalDependencies"):
            dependencies = payload.get(section)
            if not isinstance(dependencies, dict):
                continue
            for name, version in dependencies.items():
                add(
                    name,
                    source=f"{match.group('path')}:{section}",
                    ecosystem="javascript",
                    version=version,
                )


def _add_bundle_requirements(source_code: str, add: Any) -> None:
    for match in _REQUIREMENTS_PATTERN.finditer(source_code):
        for line in match.group("body").splitlines():
            name, version = _parse_requirement_line(line)
            if name:
                add(name, source=match.group("path"), ecosystem="python", version=version)


def _add_bundle_pyproject(source_code: str, add: Any) -> None:
    for match in _PYPROJECT_PATTERN.finditer(source_code):
        for name, version in _parse_pyproject_dependencies(match.group("body")):
            add(name, source=match.group("path"), ecosystem="python", version=version)


def _add_source_bundle_manifests(source_code: str, add: Any) -> None:
    _add_bundle_package_json(source_code, add)
    _add_bundle_requirements(source_code, add)
    _add_bundle_pyproject(source_code, add)


def _parse_requirement_line(line: str) -> tuple[str | None, str | None]:
    candidate = line.strip()
    if not candidate or candidate.startswith("#") or candidate.startswith("-"):
        return None, None
    candidate = candidate.split("#", 1)[0].strip()
    match = re.match(r"([A-Za-z0-9_.-]+)\s*([<>=!~]{1,2}.+)?$", candidate)
    if not match:
        return None, None
    return match.group(1), (match.group(2) or "").strip() or None


def _parse_pyproject_dependencies(body: str) -> list[tuple[str, str | None]]:
    dependencies: list[tuple[str, str | None]] = []
    in_dependencies = False
    for line in body.splitlines():
        stripped = line.strip()
        if stripped.startswith("dependencies") and "[" in stripped:
            in_dependencies = True
            stripped = stripped.split("[", 1)[1]
        if in_dependencies:
            for value in re.findall(r'"([^"]+)"|\'([^\']+)\'', stripped):
                raw = value[0] or value[1]
                name, version = _parse_requirement_line(raw)
                if name:
                    dependencies.append((name, version))
            if "]" in stripped:
                in_dependencies = False
    return dependencies


def _usage_hints(entry: dict[str, Any], metadata: dict[str, Any]) -> list[str]:
    hints = []
    name = str(entry.get("normalized_name") or "")
    source_code = str(metadata.get("source_code") or "").lower()
    if name and source_code and name in source_code:
        hints.append("referenced_in_source_bundle")
    if entry.get("version"):
        hints.append("version_declared")
    return hints


def _license_for_dependency(name: str, metadata: dict[str, Any]) -> str | None:
    licenses = _dict_value(metadata.get("dependency_licenses"))
    raw = licenses.get(name) or licenses.get(name.replace("-", "_"))
    return str(raw).strip().lower() if raw else None


def _license_blocks_absorption(license_id: str | None) -> bool:
    if not license_id:
        return False
    normalized = license_id.lower().replace("only", "").replace("-or-later", "").strip()
    return normalized in _BLOCKED_LICENSES


def _in_family(name: str, family: set[str]) -> bool:
    return name in family or any(name.startswith(f"{item}.") for item in family)


def _clean_name(value: Any) -> str:
    candidate = str(value or "").strip()
    if not candidate:
        return ""
    if candidate.startswith("@"):
        parts = candidate.split("@")
        return "@".join(parts[:2]).strip()
    return candidate.split("@", 1)[0].strip()


def _normalize_name(value: str) -> str:
    return value.strip().lower().replace("_", "-").replace("/", "-")


def _clean_version(value: Any) -> str | None:
    candidate = str(value or "").strip()
    return candidate or None


def _string_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item).strip() for item in value if str(item).strip()]


def _dict_value(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _evidence_refs(metadata: dict[str, Any]) -> list[dict[str, Any]]:
    refs = []
    for key in (
        "application_intelligence_map",
        "equivalence_report",
        "security_compliance_report",
        "generated_output",
        "package_metadata",
    ):
        if isinstance(metadata.get(key), dict):
            refs.append({"type": "metadata", "ref": key})
    if isinstance(metadata.get("source_code"), str) and metadata["source_code"].strip():
        refs.append({"type": "metadata", "ref": "source_code"})
    return refs

"""Mission-local dependency inventory and absorption planning."""

from __future__ import annotations

import json
import logging
import re
from datetime import UTC, datetime
from typing import Any

from .dependency_absorption_helpers import (
    _BLOCKED_LICENSES,
    _COMPLEX_PARSERS,
    _FRAMEWORK_CORE,
    _HTTP_CLIENTS,
    _OBSERVABILITY,
    _PACKAGE_JSON_PATTERN,
    _PLATFORM_RUNTIME,
    _PYPROJECT_PATTERN,
    _PYTHON_STDLIB,
    _REQUIREMENTS_PATTERN,
    _SAFETY_CRITICAL_MATH,
    _SECURITY_CRITICAL,
    _SMALL_PURE_UTILITIES,
    _VALIDATION_SERIALIZATION,
    DEPENDENCY_SURVIVAL_SCHEMA_VERSION,
    _absorption_status,
    _add_package_metadata,
    _add_source_bundle_manifests,
    _classify_dependency,
    _clean_name,
    _clean_version,
    _detect_used_symbols,
    _dict_value,
    _evidence_refs,
    _in_family,
    _js_import_present,
    _license_blocks_absorption,
    _license_for_dependency,
    _normalize_name,
    _parse_pyproject_dependencies,
    _parse_requirement_line,
    _recommendations,
    _replacement_plan,
    _splice_replacement,
    _string_list,
    _survival_justification,
    _usage_hints,
    validate_js_syntax,
)

LOGGER = logging.getLogger(__name__)

DEPENDENCY_INVENTORY_SCHEMA_VERSION = "dependency_inventory.v1"
DEPENDENCY_CLASSIFICATION_SCHEMA_VERSION = "dependency_classification_report.v1"
DEPENDENCY_ABSORPTION_SCHEMA_VERSION = "dependency_absorption_report.v1"


def mission_requires_dependency_absorption(metadata: Any) -> bool:
    if not isinstance(metadata, dict):
        return False
    mission_type = str(metadata.get("mission_type") or "").strip().upper()
    output_mode = str(metadata.get("output_mode") or "").strip().upper()
    if mission_type == "REDUCE_DEPENDENCIES" or output_mode == "DEPENDENCY_REDUCTION":
        return True
    return bool(build_dependency_inventory(mission_id="probe", metadata=metadata)["dependencies"])


def build_dependency_absorption_reports(
    *,
    mission_id: str,
    metadata: dict[str, Any],
) -> dict[str, Any]:
    inventory = build_dependency_inventory(mission_id=mission_id, metadata=metadata)
    classifications = [
        _classify_dependency(entry, metadata=metadata)
        for entry in inventory["dependencies"]
    ]
    equivalence_report = _dict_value(metadata.get("equivalence_report"))
    security_report = _dict_value(metadata.get("security_compliance_report"))
    equivalence_passed = equivalence_report.get("passed") is True
    security_passed = security_report.get("passed") is True and not bool(
        security_report.get("blocking")
    )

    classification_report = {
        "schema_version": DEPENDENCY_CLASSIFICATION_SCHEMA_VERSION,
        "report_id": f"dependency-classification-{mission_id}",
        "mission_id": mission_id,
        "generated_at": datetime.now(UTC).isoformat(),
        "status": "blocked" if any(item["blocking"] for item in classifications) else "classified",
        "blocking": any(item["blocking"] for item in classifications),
        "classification_count": len(classifications),
        "classifications": classifications,
        "source": "deterministic",
    }
    survival_justifications = [
        _survival_justification(mission_id, item)
        for item in classifications
        if item["decision"] != "absorb"
    ]
    planned_replacements = [
        _replacement_plan(item, equivalence_passed, security_passed)
        for item in classifications
        if item["decision"] == "absorb"
    ]
    absorption_report = {
        "schema_version": DEPENDENCY_ABSORPTION_SCHEMA_VERSION,
        "report_id": f"dependency-absorption-{mission_id}",
        "mission_id": mission_id,
        "generated_at": datetime.now(UTC).isoformat(),
        "status": _absorption_status(classification_report, planned_replacements),
        "blocking": bool(classification_report["blocking"]),
        "modified_output_created": False,
        "equivalence_required": bool(planned_replacements),
        "equivalence_passed": equivalence_passed,
        "security_compliance_required": bool(planned_replacements),
        "security_compliance_passed": security_passed,
        "planned_replacements": planned_replacements,
        "survival_justification_count": len(survival_justifications),
        "safety_block_count": sum(
            1 for item in classifications if item.get("safety_blocked")
        ),
        "recommendations": _recommendations(classifications, planned_replacements),
        "evidence_refs": _evidence_refs(metadata),
        "source": "deterministic",
    }
    return {
        "dependency_inventory": inventory,
        "dependency_classification_report": classification_report,
        "dependency_absorption_report": absorption_report,
        "dependency_survival_justifications": survival_justifications,
    }


def _populate_inventory_entries(metadata: dict[str, Any], add: Any) -> None:
    aim = _dict_value(metadata.get("application_intelligence_map"))
    for dependency in _string_list(aim.get("detected_dependencies")):
        add(dependency, source="application_intelligence_map.detected_dependencies")

    generated_output = _dict_value(metadata.get("generated_output"))
    for dependency in _string_list(generated_output.get("dependencies")):
        add(dependency, source="generated_output.dependencies")

    for dependency in _string_list(metadata.get("dependencies")):
        add(dependency, source="metadata.dependencies")

    package_metadata = _dict_value(metadata.get("package_metadata"))
    _add_package_metadata(package_metadata, add)
    provisioning_manifest = _dict_value(metadata.get("provisioning_manifest"))
    for pkg in provisioning_manifest.get("packages") or []:
        if not isinstance(pkg, dict):
            continue
        add(
            pkg.get("name"),
            source="provisioning_manifest.packages",
            ecosystem=str(pkg.get("ecosystem") or "unknown"),
            version=pkg.get("version"),
        )
    source_code = str(metadata.get("source_code") or "")
    _add_source_bundle_manifests(source_code, add)


def build_dependency_inventory(
    *,
    mission_id: str,
    metadata: dict[str, Any],
) -> dict[str, Any]:
    entries: dict[str, dict[str, Any]] = {}

    def add(name: Any, *, source: str, ecosystem: str = "unknown", version: Any = None) -> None:
        clean = _clean_name(name)
        if not clean:
            return
        normalized = _normalize_name(clean)
        entry = entries.setdefault(
            normalized,
            {
                "dependency_id": f"dep-{normalized}",
                "name": clean,
                "normalized_name": normalized,
                "ecosystem": ecosystem,
                "version": _clean_version(version),
                "source_refs": [],
                "usage_hints": [],
            },
        )
        if entry["version"] is None and version is not None:
            entry["version"] = _clean_version(version)
        if ecosystem != "unknown" and entry["ecosystem"] == "unknown":
            entry["ecosystem"] = ecosystem
        if source not in entry["source_refs"]:
            entry["source_refs"].append(source)

    _populate_inventory_entries(metadata, add)

    dependencies = sorted(entries.values(), key=lambda item: item["normalized_name"])
    for entry in dependencies:
        entry["usage_hints"] = _usage_hints(entry, metadata)

    return {
        "schema_version": DEPENDENCY_INVENTORY_SCHEMA_VERSION,
        "inventory_id": f"dependency-inventory-{mission_id}",
        "mission_id": mission_id,
        "generated_at": datetime.now(UTC).isoformat(),
        "dependency_count": len(dependencies),
        "dependencies": dependencies,
        "sources": sorted(
            {
                source
                for entry in dependencies
                for source in entry.get("source_refs", [])
            }
        ),
        "source": "deterministic",
    }


async def execute_absorption(
    *,
    mission_id: str,
    source_code: str,
    language: str,
    absorption_report: dict[str, Any],
    settings: Any,
) -> dict[str, Any]:
    """Execute conservative first-party replacement splices for ready plans."""
    normalized_language = str(language or "").strip().lower()
    if normalized_language not in {"python", "javascript", "typescript"}:
        return {
            "schema_version": "depabs_execution.v1",
            "mission_id": mission_id,
            "status": "skipped",
            "reason": f"Absorption execution not supported for {language}.",
            "modified_source": source_code,
            "splices": [],
            "absorption_count": 0,
            "source": "deterministic",
            "executed_at": datetime.now(UTC).isoformat(),
        }

    candidates = [
        item
        for item in (absorption_report.get("planned_replacements") or [])
        if isinstance(item, dict) and item.get("status") == "ready_for_planning"
    ][:3]
    if not candidates:
        return {
            "schema_version": "depabs_execution.v1",
            "mission_id": mission_id,
            "status": "nothing_to_absorb",
            "modified_source": source_code,
            "splices": [],
            "absorption_count": 0,
            "source": "deterministic",
            "executed_at": datetime.now(UTC).isoformat(),
        }

    modified = source_code
    splices: list[dict[str, Any]] = []
    for candidate in candidates:
        library = str(candidate.get("name") or "").strip()
        used_symbols = _detect_used_symbols(modified, library, normalized_language)
        replacement = await _generate_replacement_code(
            library=library,
            used_symbols=used_symbols,
            language=normalized_language,
            settings=settings,
            mission_id=mission_id,
        )
        if not replacement.get("replacement_code"):
            splices.append(
                {
                    "library": library,
                    "symbols_replaced": used_symbols,
                    "status": "unsupported",
                    "reason": "No deterministic replacement available.",
                }
            )
            continue
        next_source, status, reason = _splice_replacement(
            source=modified,
            library=library,
            language=normalized_language,
            replacement=replacement,
        )
        splices.append(
            {
                "library": library,
                "symbols_replaced": used_symbols,
                "filename": replacement.get("filename"),
                "status": status,
                "reason": reason,
            }
        )
        if status == "ok":
            modified = next_source

    absorption_count = sum(1 for item in splices if item.get("status") == "ok")
    return {
        "schema_version": "depabs_execution.v1",
        "mission_id": mission_id,
        "status": "executed" if absorption_count else "no_splices_applied",
        "modified_source": modified,
        "splices": splices,
        "absorption_count": absorption_count,
        "source": "deterministic",
        "executed_at": datetime.now(UTC).isoformat(),
    }


def build_sbom_delta(
    *,
    original_dependencies: list[dict[str, Any]],
    absorption_result: dict[str, Any],
    survival_justifications: list[dict[str, Any]],
) -> dict[str, Any]:
    original_names = [
        str(item.get("name") or "").strip()
        for item in original_dependencies
        if isinstance(item, dict) and str(item.get("name") or "").strip()
    ]
    removed = [
        str(item.get("library") or "").strip()
        for item in absorption_result.get("splices", [])
        if isinstance(item, dict) and item.get("status") == "ok"
    ]
    kept = [
        str(item.get("name") or "").strip()
        for item in survival_justifications
        if isinstance(item, dict) and str(item.get("name") or "").strip()
    ]
    remaining = [name for name in original_names if name not in removed]
    return {
        "schema_version": "sbom_delta.v1",
        "original_dependency_count": len(original_names),
        "removed": removed,
        "remaining": remaining,
        "kept_with_justification": kept,
        "reduction_percent": round(len(removed) / max(len(original_names), 1) * 100, 1),
        "generated_at": datetime.now(UTC).isoformat(),
    }


async def _generate_replacement_code(
    *,
    library: str,
    used_symbols: list[str],
    language: str,
    settings: Any = None,
    mission_id: str = "",
) -> dict[str, Any]:
    normalized = library.strip().lower()
    if language == "python" and normalized in {"left-pad", "left_pad"}:
        return {
            "filename": "depabs_left_pad.py",
            "replacement_code": (
                "\n\n# DEPABS replacement for left-pad\n"
                "def left_pad(value, width, fillchar=' '):\n"
                "    text = str(value)\n"
                "    pad = str(fillchar or ' ')[:1]\n"
                "    if len(text) >= int(width):\n"
                "        return text\n"
                "    return pad * (int(width) - len(text)) + text\n"
            ),
        }
    if language == "python" and normalized in {"slugify", "snakecase", "kebabcase"}:
        helper_name = normalized.replace("-", "_")
        separator = "-" if normalized in {"slugify", "kebabcase"} else "_"
        return {
            "filename": f"depabs_{helper_name}.py",
            "replacement_code": (
                f"\n\n# DEPABS replacement for {normalized}\n"
                f"def {helper_name}(value):\n"
                "    import re\n"
                "    text = re.sub(r'[^A-Za-z0-9]+', '"
                f"{separator}"
                "', str(value)).strip('"
                f"{separator}"
                "')\n"
                "    return text.lower()\n"
            ),
        }
    return await _llm_generate_replacement(
        library=library,
        normalized=normalized,
        used_symbols=used_symbols,
        language=language,
        settings=settings,
        mission_id=mission_id,
    )


def _extract_replacement_code_text(parsed: Any) -> str:
    if isinstance(parsed, dict):
        for key in ("replacement_code", "code", "source", "content"):
            candidate = str(parsed.get(key) or "").strip()
            if len(candidate) > 10:
                return candidate
        return ""
    if isinstance(parsed, str):
        return parsed.strip()
    return ""


def _replacement_syntax_valid(code: str, language: str) -> bool:
    if language != "python":
        return True
    try:
        import ast as _ast

        _ast.parse(code)
        return True
    except SyntaxError:
        return False


async def _llm_generate_replacement(
    *,
    library: str,
    normalized: str,
    used_symbols: list[str],
    language: str,
    settings: Any,
    mission_id: str,
) -> dict[str, Any]:
    """Call the LLM to generate a first-party replacement for an absorbable dependency."""
    if not settings or language not in {"python", "javascript", "typescript"}:
        return {"filename": "", "replacement_code": ""}

    symbols_str = ", ".join(used_symbols[:10]) if used_symbols else library
    ext = {"python": "py", "javascript": "js", "typescript": "ts"}.get(language, "py")
    filename = f"depabs_{normalized.replace('-', '_').replace('.', '_')}.{ext}"

    prompt = (
        "You are AGENT-39-DEPABS performing dependency absorption.\n"
        f"Generate a minimal, self-contained first-party replacement for the '{library}' library.\n"
        f"Language: {language}\n"
        f"Symbols used by the codebase: {symbols_str}\n"
        "Requirements:\n"
        "- Only implement the symbols listed above\n"
        "- Zero external imports (stdlib only)\n"
        "- Match the public API exactly so existing call sites work without modification\n"
        "- Include a module docstring stating this is a DEPABS replacement\n"
        "- Keep it under 80 lines\n"
        "Return ONLY the raw source code. No markdown fences. No explanation.\n"
        f"Start with: # DEPABS replacement for {library}\n"
    )

    try:
        from .llm_delegation import _agent_recommendation, _call_with_recommendation

        recommendation = _agent_recommendation("AGENT-39-DEPABS")
        recommendation["__mission_id__"] = mission_id
        recommendation["__agent_id__"] = "AGENT-39-DEPABS"
        recommendation["__settings__"] = settings

        parsed, _provider, _model, _route = await _call_with_recommendation(
            recommendation=recommendation,
            prompt=prompt,
            call_context="depabs_llm_replacement",
        )

        code = _extract_replacement_code_text(parsed)
        if len(code) < 10 or not _replacement_syntax_valid(code, language):
            return {"filename": "", "replacement_code": ""}

        return {
            "filename": filename,
            "replacement_code": f"\n\n{code}\n",
            "source": "llm",
        }

    except Exception as exc:  # noqa: BLE001
        LOGGER.warning(
            "dependency_absorption: LLM replacement call failed for %s/%s: %s",
            language,
            library,
            exc,
        )
        return {"filename": "", "replacement_code": "", "error": str(exc)}


def _collect_hygiene_files(generated_output: dict[str, Any] | None) -> dict[str, str]:
    from .file_tree import parse_file_tree

    files: dict[str, str] = {}
    if not isinstance(generated_output, dict):
        return files
    raw_files = generated_output.get("files")
    if isinstance(raw_files, list):
        for item in raw_files:
            if isinstance(item, dict) and item.get("path"):
                files[str(item["path"]).replace("\\", "/")] = str(item.get("content") or "")
    bundle = str(generated_output.get("generated_code") or "")
    if bundle:
        for item in parse_file_tree(bundle):
            p = str(item.get("path") or "").replace("\\", "/")
            if p and p not in files:
                files[p] = str(item.get("content") or "")
    return files


def _unpinned_in_requirements(path: str, content: str) -> list[dict[str, str]]:
    findings: list[dict[str, str]] = []
    for raw_line in content.splitlines():
        line = raw_line.strip()
        if not line or line.startswith(("#", "-")):
            continue
        if not re.search(r"==|~=|>=|<=|!=|@|<|>", line):
            findings.append({"file": path, "dependency": line, "reason": "No version pin specified"})
    return findings


def _unpinned_in_package_json(path: str, content: str) -> list[dict[str, str]]:
    try:
        parsed = json.loads(content)
    except ValueError:
        return []
    if not isinstance(parsed, dict):
        return []
    findings: list[dict[str, str]] = []
    for section in ("dependencies", "devDependencies"):
        deps = parsed.get(section)
        if not isinstance(deps, dict):
            continue
        for dep_name, dep_ver in deps.items():
            ver = str(dep_ver or "").strip().lower()
            if ver in {"*", "latest", "x", ""}:
                findings.append(
                    {
                        "file": path,
                        "dependency": f"{dep_name}:{dep_ver}",
                        "reason": f"Unpinned version spec '{dep_ver}'",
                    }
                )
    return findings


def _unpinned_in_cargo_toml(path: str, content: str) -> list[dict[str, str]]:
    return [
        {
            "file": path,
            "dependency": f"{m.group(1)}={m.group(2)}",
            "reason": f"Wildcard version '{m.group(2)}'",
        }
        for m in re.finditer(r'(?m)^\s*([a-zA-Z0-9_-]+)\s*=\s*"(\*|latest)"', content)
    ]


def run_dependency_hygiene_check(
    generated_output: dict[str, Any] | None,
    *,
    language: str,
) -> dict[str, Any]:
    """Zero-LLM dependency hygiene check (AGENT-39-DEPABS)."""
    lang = str(language or "python").strip().lower()
    files = _collect_hygiene_files(generated_output)
    manifest_names = {"requirements.txt", "package.json", "pyproject.toml", "cargo.toml", "go.mod", "pom.xml"}
    checkers = {
        "requirements.txt": _unpinned_in_requirements,
        "package.json": _unpinned_in_package_json,
        "cargo.toml": _unpinned_in_cargo_toml,
    }

    unpinned: list[dict[str, str]] = []
    manifests_found: list[str] = []
    for path, content in sorted(files.items()):
        base = path.rsplit("/", 1)[-1].lower()
        if base in manifest_names:
            manifests_found.append(path)
        checker = checkers.get(base)
        if checker is not None:
            unpinned.extend(checker(path, content))

    declared_deps = _string_list(
        generated_output.get("dependencies") if isinstance(generated_output, dict) else []
    )
    missing_manifest = bool(declared_deps) and not manifests_found
    findings_count = len(unpinned) + (1 if missing_manifest else 0)
    return {
        "schema_version": "dependency_hygiene.v1",
        "agent_id": "AGENT-39-DEPABS",
        "language": lang,
        "manifests_found": manifests_found,
        "declared_dependencies": declared_deps,
        "missing_manifest": missing_manifest,
        "unpinned_dependencies": unpinned,
        "findings_count": findings_count,
        "passed": findings_count == 0,
    }


__all__ = [
    "DEPENDENCY_ABSORPTION_SCHEMA_VERSION",
    "DEPENDENCY_CLASSIFICATION_SCHEMA_VERSION",
    "DEPENDENCY_INVENTORY_SCHEMA_VERSION",
    "DEPENDENCY_SURVIVAL_SCHEMA_VERSION",
    "_BLOCKED_LICENSES",
    "_COMPLEX_PARSERS",
    "_FRAMEWORK_CORE",
    "_HTTP_CLIENTS",
    "_OBSERVABILITY",
    "_PACKAGE_JSON_PATTERN",
    "_PLATFORM_RUNTIME",
    "_PYPROJECT_PATTERN",
    "_PYTHON_STDLIB",
    "_REQUIREMENTS_PATTERN",
    "_SAFETY_CRITICAL_MATH",
    "_SECURITY_CRITICAL",
    "_SMALL_PURE_UTILITIES",
    "_VALIDATION_SERIALIZATION",
    "_absorption_status",
    "_add_package_metadata",
    "_add_source_bundle_manifests",
    "_classify_dependency",
    "_clean_name",
    "_clean_version",
    "_detect_used_symbols",
    "_dict_value",
    "_evidence_refs",
    "_generate_replacement_code",
    "_in_family",
    "_js_import_present",
    "_license_blocks_absorption",
    "_license_for_dependency",
    "_llm_generate_replacement",
    "_normalize_name",
    "_parse_pyproject_dependencies",
    "_parse_requirement_line",
    "_recommendations",
    "_replacement_plan",
    "_splice_replacement",
    "_string_list",
    "_survival_justification",
    "_usage_hints",
    "build_dependency_absorption_reports",
    "build_dependency_inventory",
    "build_sbom_delta",
    "execute_absorption",
    "mission_requires_dependency_absorption",
    "run_dependency_hygiene_check",
    "validate_js_syntax",
]

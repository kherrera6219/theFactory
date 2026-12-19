"""Deterministic open-source license & manifest compliance scanner (AGENT-08-COMPLIANCE)."""

from __future__ import annotations

import json
import re
from typing import Any

from .file_tree import parse_file_tree

_COPYLEFT_PATTERNS: tuple[tuple[str, str], ...] = (
    (r"\bAGPL(?:-\d+(?:\.\d+)?)?(?:-only|-or-later)?\b", "AGPL"),
    (r"\bSSPL(?:-\d+(?:\.\d+)?)?\b", "SSPL"),
    (r"\bGPL(?:-\d+(?:\.\d+)?)?(?:-only|-or-later)?\b", "GPL"),
    (r"\bLGPL-3\.0-only\b", "LGPL-3.0-only"),
    (r"\bBUSL(?:-\d+(?:\.\d+)?)?\b", "BUSL"),
)
_MANIFEST_NAMES: frozenset[str] = frozenset(
    {"package.json", "requirements.txt", "pyproject.toml", "cargo.toml", "go.mod", "pom.xml"}
)


def _extract_files_map(generated_output: dict[str, Any] | None) -> dict[str, str]:
    out: dict[str, str] = {}
    if not isinstance(generated_output, dict):
        return out
    raw_files = generated_output.get("files")
    if isinstance(raw_files, list):
        for item in raw_files:
            if isinstance(item, dict) and item.get("path"):
                out[str(item["path"]).replace("\\", "/")] = str(item.get("content") or "")
    bundle = str(generated_output.get("generated_code") or "")
    if bundle:
        for item in parse_file_tree(bundle):
            path = str(item.get("path") or "").replace("\\", "/")
            if path and path not in out:
                out[path] = str(item.get("content") or "")
    return out


def _detect_copyleft(text: str) -> list[str]:
    hits: list[str] = []
    for pattern, label in _COPYLEFT_PATTERNS:
        if re.search(pattern, text or "", flags=re.IGNORECASE) and label not in hits:
            hits.append(label)
    return hits


def scan_license_compliance(
    generated_output: dict[str, Any] | None,
    *,
    build_tier: str = "full_v1",
) -> dict[str, Any]:
    """Scan generated manifests deterministically for restrictive/unknown licenses."""
    tier = str(build_tier or "full_v1").strip().lower()
    files = _extract_files_map(generated_output)
    manifests_scanned: list[str] = []
    declared_licenses: list[dict[str, str]] = []
    conflicts: list[dict[str, str]] = []

    for path, content in sorted(files.items()):
        base = path.rsplit("/", 1)[-1].lower()
        if base not in _MANIFEST_NAMES:
            continue
        manifests_scanned.append(path)

        if base == "package.json":
            try:
                parsed = json.loads(content)
            except ValueError:
                parsed = {}
            if isinstance(parsed, dict):
                lic = str(parsed.get("license") or "").strip()
                if lic:
                    declared_licenses.append({"file": path, "license": lic})
                    for hit in _detect_copyleft(lic):
                        conflicts.append(
                            {
                                "file": path,
                                "license": hit,
                                "severity": "high",
                                "reason": f"Restrictive license '{hit}' declared in {path}",
                            }
                        )
                elif tier == "enterprise_grade":
                    conflicts.append(
                        {
                            "file": path,
                            "license": "MISSING",
                            "severity": "medium",
                            "reason": f"Missing license field in {path} (required for enterprise_grade)",
                        }
                    )
                for dep_section in ("dependencies", "devDependencies"):
                    deps = parsed.get(dep_section)
                    if isinstance(deps, dict):
                        for dep_name, dep_ver in deps.items():
                            for hit in _detect_copyleft(f"{dep_name} {dep_ver}"):
                                conflicts.append(
                                    {
                                        "file": path,
                                        "license": hit,
                                        "severity": "high",
                                        "reason": f"Potentially restrictive dependency '{dep_name}' ({hit}) in {path}",
                                    }
                                )
        elif base == "pyproject.toml":
            match = re.search(r'(?im)^\s*license\s*=\s*(?:"([^"]+)"|\'([^\']+)\'|\{[^}]*text\s*=\s*"([^"]+)")', content)
            if match:
                lic = next((g for g in match.groups() if g), "").strip()
                declared_licenses.append({"file": path, "license": lic})
                for hit in _detect_copyleft(lic):
                    conflicts.append(
                        {
                            "file": path,
                            "license": hit,
                            "severity": "high",
                            "reason": f"Restrictive license '{hit}' declared in {path}",
                        }
                    )
            elif tier == "enterprise_grade":
                conflicts.append(
                    {
                        "file": path,
                        "license": "MISSING",
                        "severity": "medium",
                        "reason": f"Missing license field in {path} (required for enterprise_grade)",
                    }
                )
        elif base == "cargo.toml":
            match = re.search(r'(?im)^\s*license\s*=\s*"([^"]+)"', content)
            if match:
                lic = match.group(1).strip()
                declared_licenses.append({"file": path, "license": lic})
                for hit in _detect_copyleft(lic):
                    conflicts.append(
                        {
                            "file": path,
                            "license": hit,
                            "severity": "high",
                            "reason": f"Restrictive license '{hit}' declared in {path}",
                        }
                    )
            elif tier == "enterprise_grade":
                conflicts.append(
                    {
                        "file": path,
                        "license": "MISSING",
                        "severity": "medium",
                        "reason": f"Missing license field in {path} (required for enterprise_grade)",
                    }
                )
        elif base == "pom.xml":
            lic_matches = re.findall(r"<license>.*?<name>\s*([^<]+?)\s*</name>", content, flags=re.IGNORECASE | re.DOTALL)
            if lic_matches:
                for lic in lic_matches:
                    declared_licenses.append({"file": path, "license": lic.strip()})
                    for hit in _detect_copyleft(lic):
                        conflicts.append(
                            {
                                "file": path,
                                "license": hit,
                                "severity": "high",
                                "reason": f"Restrictive license '{hit}' declared in {path}",
                            }
                        )
            elif tier == "enterprise_grade":
                conflicts.append(
                    {
                        "file": path,
                        "license": "MISSING",
                        "severity": "medium",
                        "reason": f"Missing <license> element in {path} (required for enterprise_grade)",
                    }
                )
        elif base == "requirements.txt":
            for raw_line in content.splitlines():
                line = raw_line.strip()
                if not line or line.startswith("#"):
                    continue
                for hit in _detect_copyleft(line):
                    conflicts.append(
                        {
                            "file": path,
                            "license": hit,
                            "severity": "high",
                            "reason": f"Restrictive license marker '{hit}' in {path}: {line[:80]}",
                        }
                    )
        elif base == "go.mod":
            for hit in _detect_copyleft(content):
                conflicts.append(
                    {
                        "file": path,
                        "license": hit,
                        "severity": "high",
                        "reason": f"Restrictive license marker '{hit}' found in {path}",
                    }
                )

    # Also detect LICENSE file copyleft declarations when present.
    for path, content in sorted(files.items()):
        base = path.rsplit("/", 1)[-1].upper()
        if base in {"LICENSE", "LICENSE.MD", "LICENSE.TXT"}:
            for hit in _detect_copyleft(content[:1000]):
                conflicts.append(
                    {
                        "file": path,
                        "license": hit,
                        "severity": "high",
                        "reason": f"Restrictive license '{hit}' detected in {path}",
                    }
                )

    has_conflicts = bool(conflicts)
    return {
        "schema_version": "license_compliance.v1",
        "agent_id": "AGENT-08-COMPLIANCE",
        "build_tier": tier,
        "manifests_scanned": manifests_scanned,
        "declared_licenses": declared_licenses,
        "conflicts": conflicts,
        "has_conflicts": has_conflicts,
        "conflict_count": len(conflicts),
        "passed": not has_conflicts,
    }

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
    {
        "package.json",
        "package-lock.json",
        "requirements.txt",
        "pyproject.toml",
        "poetry.lock",
        "cargo.toml",
        "cargo.lock",
        "go.mod",
        "go.sum",
        "pom.xml",
    }
)
_KNOWN_COPYLEFT_PACKAGES: dict[str, str] = {
    "pymupdf": "AGPL",
    "fitz": "AGPL",
    "mysqlclient": "GPL",
    "pyqt5": "GPL",
    "pyqt6": "GPL",
    "scapy": "GPL",
    "ansible": "GPL",
    "unidecode": "GPL",
    "tinymce": "GPL",
    "ckeditor5": "GPL",
    "itext": "AGPL",
    "fftw": "GPL",
    "fftw-src": "GPL",
    "gsl": "GPL",
    "github.com/minio/minio": "AGPL",
    "github.com/grafana/grafana": "AGPL",
    "github.com/mongodb/mongo": "SSPL",
    "github.com/elastic/elasticsearch": "SSPL",
    "github.com/cockroachdb/cockroach": "BUSL",
    "github.com/hashicorp/vault": "BUSL",
    "github.com/hashicorp/terraform": "BUSL",
}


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


def _append_copyleft_conflicts(
    conflicts: list[dict[str, str]],
    *,
    path: str,
    text: str,
    reason_fn: Any,
) -> None:
    for hit in _detect_copyleft(text):
        conflicts.append(
            {
                "file": path,
                "license": hit,
                "severity": "high",
                "reason": reason_fn(hit),
            }
        )


def _append_missing_license(
    conflicts: list[dict[str, str]],
    *,
    path: str,
    tier: str,
    reason: str,
) -> None:
    if tier == "enterprise_grade":
        conflicts.append(
            {
                "file": path,
                "license": "MISSING",
                "severity": "medium",
                "reason": reason,
            }
        )


def _check_known_copyleft_package(
    conflicts: list[dict[str, str]],
    *,
    path: str,
    pkg_name: str,
) -> None:
    norm = str(pkg_name or "").strip().lower()
    if not norm:
        return
    lic = _KNOWN_COPYLEFT_PACKAGES.get(norm)
    if lic is None:
        return
    conflicts.append(
        {
            "file": path,
            "license": lic,
            "severity": "high",
            "reason": f"Known copyleft/restrictive package '{pkg_name}' ({lic}) detected in {path}",
        }
    )


def _scan_package_json(
    path: str,
    content: str,
    tier: str,
    declared_licenses: list[dict[str, str]],
    conflicts: list[dict[str, str]],
) -> None:
    try:
        parsed = json.loads(content)
    except ValueError:
        parsed = {}
    if not isinstance(parsed, dict):
        return
    lic = str(parsed.get("license") or "").strip()
    if lic:
        declared_licenses.append({"file": path, "license": lic})
        _append_copyleft_conflicts(
            conflicts,
            path=path,
            text=lic,
            reason_fn=lambda hit: f"Restrictive license '{hit}' declared in {path}",
        )
    else:
        _append_missing_license(
            conflicts,
            path=path,
            tier=tier,
            reason=f"Missing license field in {path} (required for enterprise_grade)",
        )
    for dep_section in ("dependencies", "devDependencies"):
        deps = parsed.get(dep_section)
        if not isinstance(deps, dict):
            continue
        for dep_name, dep_ver in deps.items():
            _check_known_copyleft_package(conflicts, path=path, pkg_name=str(dep_name))
            _append_copyleft_conflicts(
                conflicts,
                path=path,
                text=f"{dep_name} {dep_ver}",
                reason_fn=lambda hit, name=dep_name: (
                    f"Potentially restrictive dependency '{name}' ({hit}) in {path}"
                ),
            )


def _scan_package_lock_packages(
    path: str,
    packages: Any,
    conflicts: list[dict[str, str]],
) -> None:
    if not isinstance(packages, dict):
        return
    for pkg_key, pkg_meta in packages.items():
        if not isinstance(pkg_meta, dict):
            continue
        pkg_name = str(pkg_meta.get("name") or pkg_key.rsplit("node_modules/", 1)[-1]).strip()
        if pkg_key:
            _check_known_copyleft_package(conflicts, path=path, pkg_name=pkg_name)
        pkg_lic = str(pkg_meta.get("license") or "").strip()
        if pkg_lic:
            _append_copyleft_conflicts(
                conflicts,
                path=path,
                text=pkg_lic,
                reason_fn=lambda hit, name=pkg_name or pkg_key: (
                    f"Restrictive lockfile dependency '{name}' ({hit}) in {path}"
                ),
            )


def _scan_package_lock_deps(
    path: str,
    deps: Any,
    conflicts: list[dict[str, str]],
) -> None:
    if not isinstance(deps, dict):
        return
    for dep_name, dep_meta in deps.items():
        _check_known_copyleft_package(conflicts, path=path, pkg_name=str(dep_name))
        if isinstance(dep_meta, dict) and dep_meta.get("license"):
            _append_copyleft_conflicts(
                conflicts,
                path=path,
                text=str(dep_meta["license"]),
                reason_fn=lambda hit, name=dep_name: (
                    f"Restrictive lockfile dependency '{name}' ({hit}) in {path}"
                ),
            )


def _scan_package_lock_json(
    path: str,
    content: str,
    conflicts: list[dict[str, str]],
) -> None:
    try:
        parsed = json.loads(content)
    except ValueError:
        return
    if not isinstance(parsed, dict):
        return
    _scan_package_lock_packages(path, parsed.get("packages"), conflicts)
    _scan_package_lock_deps(path, parsed.get("dependencies"), conflicts)


def _scan_toml_lockfile(
    path: str,
    content: str,
    conflicts: list[dict[str, str]],
) -> None:
    for match in re.finditer(r'(?im)^\s*name\s*=\s*"([^"]+)"', content):
        pkg_name = match.group(1).strip()
        _check_known_copyleft_package(conflicts, path=path, pkg_name=pkg_name)
    for match in re.finditer(r'(?im)^\s*license\s*=\s*"([^"]+)"', content):
        _append_copyleft_conflicts(
            conflicts,
            path=path,
            text=match.group(1),
            reason_fn=lambda hit: f"Restrictive lockfile license '{hit}' in {path}",
        )


def _scan_go_sum(
    path: str,
    content: str,
    conflicts: list[dict[str, str]],
) -> None:
    seen_mods: set[str] = set()
    for raw_line in content.splitlines():
        parts = raw_line.strip().split()
        if not parts:
            continue
        mod = parts[0].strip()
        if mod in seen_mods:
            continue
        seen_mods.add(mod)
        _check_known_copyleft_package(conflicts, path=path, pkg_name=mod)
        _append_copyleft_conflicts(
            conflicts,
            path=path,
            text=mod,
            reason_fn=lambda hit, m=mod: f"Restrictive Go module '{m}' ({hit}) in {path}",
        )


def _scan_toml_license(
    path: str,
    content: str,
    pattern: str,
    tier: str,
    declared_licenses: list[dict[str, str]],
    conflicts: list[dict[str, str]],
) -> None:
    match = re.search(pattern, content)
    if match:
        lic = next((g for g in match.groups() if g), "").strip()
        declared_licenses.append({"file": path, "license": lic})
        _append_copyleft_conflicts(
            conflicts,
            path=path,
            text=lic,
            reason_fn=lambda hit: f"Restrictive license '{hit}' declared in {path}",
        )
    else:
        _append_missing_license(
            conflicts,
            path=path,
            tier=tier,
            reason=f"Missing license field in {path} (required for enterprise_grade)",
        )


def _scan_pom_xml(
    path: str,
    content: str,
    tier: str,
    declared_licenses: list[dict[str, str]],
    conflicts: list[dict[str, str]],
) -> None:
    lic_matches = re.findall(
        r"<license>.*?<name>\s*([^<]+?)\s*</name>",
        content,
        flags=re.IGNORECASE | re.DOTALL,
    )
    if lic_matches:
        for lic in lic_matches:
            declared_licenses.append({"file": path, "license": lic.strip()})
            _append_copyleft_conflicts(
                conflicts,
                path=path,
                text=lic,
                reason_fn=lambda hit: f"Restrictive license '{hit}' declared in {path}",
            )
    else:
        _append_missing_license(
            conflicts,
            path=path,
            tier=tier,
            reason=f"Missing <license> element in {path} (required for enterprise_grade)",
        )


def _scan_requirements_txt(
    path: str,
    content: str,
    conflicts: list[dict[str, str]],
) -> None:
    for raw_line in content.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        pkg_name = re.split(r"[=<>!~\[;\s]", line, maxsplit=1)[0].strip()
        _check_known_copyleft_package(conflicts, path=path, pkg_name=pkg_name)
        _append_copyleft_conflicts(
            conflicts,
            path=path,
            text=line,
            reason_fn=lambda hit, ln=line: f"Restrictive license marker '{hit}' in {path}: {ln[:80]}",
        )


def _scan_manifest_file(
    base: str,
    path: str,
    content: str,
    tier: str,
    declared_licenses: list[dict[str, str]],
    conflicts: list[dict[str, str]],
) -> None:
    if base == "package.json":
        _scan_package_json(path, content, tier, declared_licenses, conflicts)
    elif base == "package-lock.json":
        _scan_package_lock_json(path, content, conflicts)
    elif base == "pyproject.toml":
        _scan_toml_license(
            path,
            content,
            r'(?im)^\s*license\s*=\s*(?:"([^"]+)"|\'([^\']+)\'|\{[^}]*text\s*=\s*"([^"]+)")',
            tier,
            declared_licenses,
            conflicts,
        )
    elif base == "cargo.toml":
        _scan_toml_license(
            path,
            content,
            r'(?im)^\s*license\s*=\s*"([^"]+)"',
            tier,
            declared_licenses,
            conflicts,
        )
    elif base in {"cargo.lock", "poetry.lock"}:
        _scan_toml_lockfile(path, content, conflicts)
    elif base == "pom.xml":
        _scan_pom_xml(path, content, tier, declared_licenses, conflicts)
    elif base == "requirements.txt":
        _scan_requirements_txt(path, content, conflicts)
    elif base == "go.mod":
        _append_copyleft_conflicts(
            conflicts,
            path=path,
            text=content,
            reason_fn=lambda hit: f"Restrictive license marker '{hit}' found in {path}",
        )
    elif base == "go.sum":
        _scan_go_sum(path, content, conflicts)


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
        if base in _MANIFEST_NAMES:
            manifests_scanned.append(path)
            _scan_manifest_file(base, path, content, tier, declared_licenses, conflicts)
        if base.upper() in {"LICENSE", "LICENSE.MD", "LICENSE.TXT"}:
            _append_copyleft_conflicts(
                conflicts,
                path=path,
                text=content[:1000],
                reason_fn=lambda hit, p=path: f"Restrictive license '{hit}' detected in {p}",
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

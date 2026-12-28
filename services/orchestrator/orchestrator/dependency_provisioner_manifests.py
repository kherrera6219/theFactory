"""Manifest parsing, registry policy, and dependency specifier validation helpers.

Extracted from ``dependency_provisioner.py``. Performs strictly static parsing
and validation — never imports or executes code from untrusted workspaces.
"""

from __future__ import annotations

import ast
import json
import os
import re
import urllib.parse
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from defusedxml import ElementTree as ET

PROVISIONING_MANIFEST_SCHEMA_VERSION = "provisioning_manifest.v1"

ALLOWED_REGISTRIES: frozenset[str] = frozenset(
    {
        "pypi.org",
        "files.pythonhosted.org",
        "registry.npmjs.org",
        "repo.maven.apache.org",
        "api.nuget.org",
        "proxy.golang.org",
        "sum.golang.org",
        "crates.io",
        "static.crates.io",
        "repo.packagist.org",
        "rubygems.org",
    }
)

_ECOSYSTEM_BY_LANGUAGE: dict[str, str] = {
    "python": "pypi",
    "javascript": "npm",
    "typescript": "npm",
    "java": "maven",
    "kotlin": "maven",
    "scala": "maven",
    "csharp": "nuget",
    "c#": "nuget",
    "go": "golang",
    "rust": "cargo",
    "php": "composer",
    "ruby": "gem",
}

_LANGUAGE_BY_MANIFEST: dict[str, str] = {
    "requirements.txt": "python",
    "pyproject.toml": "python",
    "package.json": "javascript",
    "package-lock.json": "javascript",
    "pom.xml": "java",
    "build.gradle": "java",
    "build.gradle.kts": "kotlin",
    "gradle.lockfile": "java",
    "packages.lock.json": "csharp",
    "go.mod": "go",
    "go.sum": "go",
    "cargo.toml": "rust",
    "cargo.lock": "rust",
    "composer.json": "php",
    "composer.lock": "php",
    "gemfile": "ruby",
    "gemfile.lock": "ruby",
}

# Frameworks already baked into vendored offline sandbox images (see rqca_agent.py).
_VENDORED_TEST_PACKAGES: dict[str, frozenset[str]] = {
    "java": frozenset({"junit", "junit:junit", "org.junit.jupiter:junit-jupiter"}),
    "kotlin": frozenset({"kotlin-test", "kotlin.test", "junit"}),
    "scala": frozenset({"scalatest", "scalactic"}),
    "php": frozenset({"phpunit", "phpunit/phpunit"}),
    "r": frozenset({"testthat"}),
    "python": frozenset({"pytest"}),
    "javascript": frozenset({"vitest", "esbuild", "jsdom", "typescript"}),
    "typescript": frozenset({"vitest", "esbuild", "jsdom", "typescript"}),
    "csharp": frozenset(
        {"xunit", "xunit.runner.visualstudio", "microsoft.net.test.sdk"}
    ),
    "c#": frozenset({"xunit", "xunit.runner.visualstudio", "microsoft.net.test.sdk"}),
}

_FORBIDDEN_NPM_SPEC_PREFIXES: tuple[str, ...] = (
    "git+",
    "git://",
    "ssh://",
    "github:",
    "gitlab:",
    "bitbucket:",
    "gist:",
    "file:",
    "link:",
    "portal:",
    "patch:",
)
_FORBIDDEN_PIP_VCS_PREFIXES: tuple[str, ...] = (
    "git+",
    "hg+",
    "svn+",
    "bzr+",
    "file://",
    "file:",
)
_WINDOWS_DRIVE_RE = re.compile(r"^[A-Za-z]:[/\\]")


@dataclass(frozen=True, slots=True)
class ProvisionedPackage:
    """Single dependency record inside a provisioning manifest."""

    name: str
    version: str
    ecosystem: str
    sha256: str = ""
    status: str = "provisioned"  # provisioned | needs_build | not_in_registry | blocked_by_policy
    reason: str = ""
    cache_path: str = ""
    scope: str = "runtime"

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "version": self.version,
            "ecosystem": self.ecosystem,
            "sha256": self.sha256,
            "status": self.status,
            "reason": self.reason,
            "cache_path": self.cache_path,
            "scope": self.scope,
        }


def normalize_package_name(name: str) -> str:
    """Canonical lowercase key matching across pip/npm/maven/nuget coordinates."""
    cleaned = str(name or "").strip().lower()
    if not cleaned:
        return ""
    for sep in ("==", ">=", "<=", "~=", "!=", "[", " "):
        if sep in cleaned and not (cleaned.startswith("@") and sep == "@"):
            cleaned = cleaned.split(sep, 1)[0].strip()
    return cleaned.replace("_", "-")


def is_regulated_classification(data_classification: str | None) -> bool:
    """True when data classification requires an internal mirror for external lookups."""
    norm = str(data_classification or "").strip().upper()
    return norm in {"TIER_3_REGULATED", "REGULATED", "RESTRICTED"}


def validate_registry_url(
    url: str,
    *,
    allowed_hosts: Iterable[str] = ALLOWED_REGISTRIES,
    internal_mirror_url: str = "",
) -> tuple[bool, str]:
    """Allow-list guard rejecting unapproved egress hosts or non-HTTP schemes."""
    raw = str(url or "").strip()
    if not raw:
        return False, "empty registry URL"
    parsed = urllib.parse.urlparse(raw)
    if parsed.scheme not in {"https", "http"} or not parsed.hostname:
        return False, f"invalid registry URL scheme or host: {raw}"
    host = parsed.hostname.lower()
    allowed = {h.lower() for h in allowed_hosts}
    mirror_host = ""
    if internal_mirror_url:
        raw_mirror_host = urllib.parse.urlparse(internal_mirror_url.strip()).hostname
        if raw_mirror_host:
            mirror_host = raw_mirror_host.lower()
            allowed.add(mirror_host)
    if host not in allowed:
        return False, f"registry host {host!r} is not in ALLOWED_REGISTRIES"
    if parsed.scheme == "http" and (not mirror_host or host != mirror_host):
        # Public registries must always use HTTPS; plain HTTP is permitted only
        # for the explicitly configured internal_mirror_url host.
        return False, f"public registry must use https: {raw}"
    return True, ""


def check_provisioning_policy(
    data_classification: str | None,
    *,
    internal_mirror_url: str = "",
) -> tuple[bool, str]:
    """Verify whether outbound dependency resolution is permitted by policy."""
    mirror = str(internal_mirror_url or "").strip()
    if is_regulated_classification(data_classification):
        if not mirror:
            return (
                False,
                "TIER_3_REGULATED missions require DEPENDENCY_PROVISIONER_INTERNAL_MIRROR_URL",
            )
        ok, detail = validate_registry_url(mirror, internal_mirror_url=mirror)
        if not ok:
            return False, detail
    return True, ""


def offline_sandbox_env(language: str, deps_mount: str = "/deps") -> dict[str, str]:
    """Environment variables configuring offline package resolution in ``sandbox_exec``."""
    mount = str(deps_mount or "/deps").rstrip("/") or "/deps"
    lang = str(language or "").strip().lower()
    if lang == "python":
        return {
            "PIP_NO_INDEX": "1",
            "PIP_FIND_LINKS": f"{mount}/pip",
            "PYTHONPATH": f"{mount}/site-packages:/workspace",
        }
    if lang in {"javascript", "typescript"}:
        return {
            "NPM_CONFIG_OFFLINE": "true",
            "NPM_CONFIG_CACHE": f"{mount}/npm",
            "NODE_PATH": f"{mount}/node_modules:/workspace/node_modules",
        }
    if lang in {"java", "kotlin", "scala"}:
        return {
            "MAVEN_OPTS": f"-Dmaven.repo.local={mount}/m2 -o",
            "GRADLE_USER_HOME": f"{mount}/gradle",
        }
    if lang in {"csharp", "c#"}:
        return {
            "NUGET_PACKAGES": f"{mount}/nuget",
            "DOTNET_CLI_TELEMETRY_OPTOUT": "1",
        }
    if lang == "go":
        return {
            "GOFLAGS": "-mod=mod",
            "GOPROXY": "off",
            "GOMODCACHE": f"{mount}/go",
        }
    if lang == "rust":
        return {
            "CARGO_NET_OFFLINE": "true",
            "CARGO_HOME": f"{mount}/cargo",
        }
    if lang == "php":
        return {
            "COMPOSER_CACHE_DIR": f"{mount}/composer",
            "COMPOSER_DISABLENETWORK": "1",
        }
    if lang == "ruby":
        return {
            "BUNDLE_LOCAL": "true",
            "BUNDLE_CACHE_PATH": f"{mount}/gem",
        }
    return {}


_SIMPLE_PROVISION_COMMANDS: dict[str, tuple[str, ...]] = {
    "go": ("go", "mod", "download"),
    "rust": ("cargo", "fetch", "--locked"),
    "php": ("composer", "install", "--no-scripts", "--no-plugins", "--no-autoloader"),
}


def _build_python_provision_cmd(
    cache: str, manifest_file: str, pkg_list: list[str], only_binary: bool
) -> list[str]:
    cmd = ["pip", "download", "--dest", f"{cache}/pip"]
    if only_binary:
        cmd.append("--only-binary=:all:")
    if manifest_file and manifest_file.endswith(".txt"):
        cmd.extend(["-r", manifest_file])
    elif pkg_list:
        cmd.extend(pkg_list)
    return cmd


def _build_js_provision_cmd(cache: str, manifest_file: str, pkg_list: list[str]) -> list[str]:
    if manifest_file.endswith("package-lock.json"):
        return ["npm", "ci", "--ignore-scripts", "--cache", f"{cache}/npm"]
    cmd = ["npm", "pack", "--ignore-scripts", "--pack-destination", f"{cache}/npm"]
    if pkg_list:
        cmd.extend(pkg_list)
    return cmd


def build_provision_command(
    language: str,
    *,
    cache_dir: str | Path,
    manifest_file: str = "",
    packages: Iterable[str] = (),
    only_binary: bool = True,
) -> list[str]:
    """Return an argv list that fetches dependencies without executing project code."""
    lang = str(language or "").strip().lower()
    cache = str(cache_dir)
    pkg_list = [str(p).strip() for p in packages if str(p).strip()]
    if lang == "python":
        return _build_python_provision_cmd(cache, manifest_file, pkg_list, only_binary)
    if lang in {"javascript", "typescript"}:
        return _build_js_provision_cmd(cache, manifest_file, pkg_list)
    if lang in {"java", "kotlin", "scala"}:
        if manifest_file.endswith((".gradle", ".gradle.kts")):
            return ["gradle", "--offline", "dependencies", f"--gradle-user-home={cache}/gradle"]
        return ["mvn", "-B", "dependency:go-offline", f"-Dmaven.repo.local={cache}/m2"]
    if lang in {"csharp", "c#"}:
        return ["dotnet", "restore", manifest_file or ".", "--packages", f"{cache}/nuget"]
    if lang == "ruby":
        return ["bundle", "cache", "--no-install", "--path", f"{cache}/gem"]
    simple = _SIMPLE_PROVISION_COMMANDS.get(lang)
    return list(simple) if simple is not None else []


def _looks_like_local_path(spec: str) -> bool:
    s = spec.strip()
    if not s:
        return False
    if s.startswith((".", "/", "\\", "~")) or _WINDOWS_DRIVE_RE.match(s):
        return True
    if ".." in Path(s.replace("\\", "/")).parts:
        return True
    low = s.lower()
    return ("://" not in low) and low.endswith((".whl", ".tar.gz", ".tgz", ".zip"))


def _parse_requirements_txt(path: Path) -> list[dict[str, Any]]:
    deps: list[dict[str, Any]] = []
    for raw_line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw_line.split("#", 1)[0].strip()
        if not line or line.startswith("-"):
            continue
        lower = line.lower()
        if (
            "@" in line
            or "://" in lower
            or any(prefix in lower for prefix in ("git+", "hg+", "svn+", "bzr+", "file:"))
            or _looks_like_local_path(line)
        ):
            continue
        match = re.match(r"([A-Za-z0-9_.-]+)(?:\[[^\]]+\])?\s*([<>=!~]{1,2}\s*[^\s;]+)?", line)
        if not match:
            continue
        deps.append(
            {
                "name": match.group(1),
                "version": (match.group(2) or "latest").replace("==", "").strip() or "latest",
                "ecosystem": "pypi",
                "scope": "runtime",
            }
        )
    return deps


def _parse_pyproject_toml(path: Path) -> list[dict[str, Any]]:
    text = path.read_text(encoding="utf-8", errors="replace")
    deps: list[dict[str, Any]] = []
    in_deps = False
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("dependencies") and "[" in stripped:
            in_deps = True
            stripped = stripped.split("[", 1)[1]
        if in_deps:
            for m in re.findall(r'"([^"]+)"|\'([^\']+)\'', stripped):
                spec = m[0] or m[1]
                req_match = re.match(
                    r"([A-Za-z0-9_.-]+)(?:\[[^\]]+\])?\s*([<>=!~]{1,2}\s*[^\s;]+)?",
                    spec.strip(),
                )
                if req_match:
                    deps.append(
                        {
                            "name": req_match.group(1),
                            "version": (req_match.group(2) or "latest").replace("==", "").strip()
                            or "latest",
                            "ecosystem": "pypi",
                            "scope": "runtime",
                        }
                    )
            if "]" in stripped:
                in_deps = False
    return deps


def _parse_package_json(path: Path) -> list[dict[str, Any]]:
    try:
        data = json.loads(path.read_text(encoding="utf-8", errors="replace"))
    except json.JSONDecodeError:
        return []
    if not isinstance(data, dict):
        return []
    deps: list[dict[str, Any]] = []
    for section, scope in (("dependencies", "runtime"), ("devDependencies", "test")):
        mapping = data.get(section)
        if isinstance(mapping, dict):
            for name, ver in mapping.items():
                deps.append(
                    {
                        "name": str(name),
                        "version": str(ver or "latest"),
                        "ecosystem": "npm",
                        "scope": scope,
                    }
                )
    return deps


def _parse_pom_xml(path: Path) -> list[dict[str, Any]]:
    deps: list[dict[str, Any]] = []
    try:
        root = ET.fromstring(path.read_text(encoding="utf-8", errors="replace"))
    except Exception:
        return []
    for dep_el in root.findall(".//{*}dependency"):
        group_el = dep_el.find("{*}groupId")
        art_el = dep_el.find("{*}artifactId")
        ver_el = dep_el.find("{*}version")
        scope_el = dep_el.find("{*}scope")
        group = (group_el.text or "").strip() if group_el is not None else ""
        art = (art_el.text or "").strip() if art_el is not None else ""
        if not art:
            continue
        coord = f"{group}:{art}" if group else art
        version = (ver_el.text or "latest").strip() if ver_el is not None else "latest"
        scope = (scope_el.text or "runtime").strip().lower() if scope_el is not None else "runtime"
        deps.append(
            {
                "name": coord,
                "version": version,
                "ecosystem": "maven",
                "scope": "test" if scope == "test" else "runtime",
            }
        )
    return deps


def _parse_csproj(path: Path) -> list[dict[str, Any]]:
    deps: list[dict[str, Any]] = []
    try:
        root = ET.fromstring(path.read_text(encoding="utf-8", errors="replace"))
    except Exception:
        return []
    for ref in root.findall(".//PackageReference"):
        name = str(ref.attrib.get("Include") or "").strip()
        version = str(ref.attrib.get("Version") or "latest").strip()
        if not name:
            continue
        scope = "test" if any(t in name.lower() for t in ("xunit", "test", "nunit", "mstest")) else "runtime"
        deps.append(
            {
                "name": name,
                "version": version,
                "ecosystem": "nuget",
                "scope": scope,
            }
        )
    return deps


def _parse_composer_json(path: Path) -> list[dict[str, Any]]:
    try:
        data = json.loads(path.read_text(encoding="utf-8", errors="replace"))
    except json.JSONDecodeError:
        return []
    if not isinstance(data, dict):
        return []
    deps: list[dict[str, Any]] = []
    for section, scope in (("require", "runtime"), ("require-dev", "test")):
        mapping = data.get(section)
        if isinstance(mapping, dict):
            for name, ver in mapping.items():
                if name.lower() == "php" or name.startswith("ext-"):
                    continue
                deps.append(
                    {
                        "name": str(name),
                        "version": str(ver or "latest"),
                        "ecosystem": "composer",
                        "scope": scope,
                    }
                )
    return deps


def _parse_go_mod(path: Path) -> list[dict[str, Any]]:
    deps: list[dict[str, Any]] = []
    in_require = False
    for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.split("//", 1)[0].strip()
        if line == "require (":
            in_require = True
            continue
        if line == ")":
            in_require = False
            continue
        if line.startswith("require ") and not in_require:
            line = line[len("require ") :].strip()
        elif not in_require:
            continue
        parts = line.split()
        if len(parts) >= 2:
            deps.append(
                {
                    "name": parts[0],
                    "version": parts[1],
                    "ecosystem": "golang",
                    "scope": "runtime",
                }
            )
    return deps


def _parse_cargo_toml(path: Path) -> list[dict[str, Any]]:
    deps: list[dict[str, Any]] = []
    section = ""
    for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.split("#", 1)[0].strip()
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1].strip().lower()
            continue
        if section not in {"dependencies", "dev-dependencies"} or "=" not in line:
            continue
        name, val = [p.strip() for p in line.split("=", 1)]
        version = val.strip().strip('"').strip("'")
        if version.startswith("{"):
            m = re.search(r'version\s*=\s*["\']([^"\']+)["\']', version)
            version = m.group(1) if m else "latest"
        deps.append(
            {
                "name": name,
                "version": version or "latest",
                "ecosystem": "cargo",
                "scope": "test" if section == "dev-dependencies" else "runtime",
            }
        )
    return deps


def _parse_gemfile(path: Path) -> list[dict[str, Any]]:
    deps: list[dict[str, Any]] = []
    for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
        m = re.match(r"""^\s*gem\s+['"]([^'"]+)['"](?:\s*,\s*['"]([^'"]+)['"])?""", raw)
        if m:
            deps.append(
                {
                    "name": m.group(1),
                    "version": (m.group(2) or "latest").strip(),
                    "ecosystem": "gem",
                    "scope": "runtime",
                }
            )
    return deps


def _detect_gradle_unpinned_warnings(workspace: Path) -> list[str]:
    """Flag imperative Gradle build scripts when no gradle.lockfile exists."""
    warnings: list[str] = []
    has_gradle = any((workspace / name).is_file() for name in ("build.gradle", "build.gradle.kts"))
    if has_gradle and not (workspace / "gradle.lockfile").is_file():
        warnings.append("Gradle build script treated as executable code; lockfile missing")
    return warnings


_MANIFEST_PARSERS: dict[str, Any] = {
    "pyproject.toml": _parse_pyproject_toml,
    "package.json": _parse_package_json,
    "pom.xml": _parse_pom_xml,
    "composer.json": _parse_composer_json,
    "go.mod": _parse_go_mod,
    "cargo.toml": _parse_cargo_toml,
    "gemfile": _parse_gemfile,
}
_SKIP_SCAN_PARTS = frozenset({".git", "node_modules", "__pycache__", ".venv", "venv"})


def _parse_manifest_if_matched(rel_path: Path) -> list[dict[str, Any]] | None:
    fname = rel_path.name.lower()
    if re.fullmatch(r"(requirements|constraints)[^/]*\.txt", fname):
        return _parse_requirements_txt(rel_path)
    if fname.endswith(".csproj"):
        return _parse_csproj(rel_path)
    parser = _MANIFEST_PARSERS.get(fname)
    return parser(rel_path) if parser is not None else None


def _scan_python_ast_imports(ws: Path) -> list[dict[str, Any]]:
    import sys  # noqa: PLC0415

    deps: list[dict[str, Any]] = []
    stdlib = {m.lower() for m in getattr(sys, "stdlib_module_names", frozenset())}
    local_modules = {p.stem.lower() for p in ws.glob("*.py")}
    for py_file in sorted(ws.rglob("*.py")):
        if _SKIP_SCAN_PARTS & set(py_file.parts):
            continue
        try:
            tree = ast.parse(py_file.read_text(encoding="utf-8", errors="replace"))
        except SyntaxError:
            continue
        scope = "test" if py_file.name.startswith("test_") else "runtime"
        deps.extend(_extract_ast_deps(tree, stdlib, local_modules, scope))
    return deps


def _extract_ast_deps(
    tree: ast.AST, stdlib: set[str], local_modules: set[str], scope: str
) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    for node in ast.walk(tree):
        mod = ""
        if isinstance(node, ast.Import):
            for alias in node.names:
                mod = alias.name.split(".")[0].strip()
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            mod = node.module.split(".")[0].strip()
        if mod and mod.lower() not in stdlib and mod.lower() not in local_modules:
            found.append({"name": mod, "version": "latest", "ecosystem": "pypi", "scope": scope})
    return found


def _dedupe_dependencies(deps: list[dict[str, Any]]) -> list[dict[str, Any]]:
    deduped: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for item in deps:
        key = (item["ecosystem"], normalize_package_name(item["name"]))
        if key[1] and key not in seen:
            seen.add(key)
            deduped.append(item)
    return deduped


def scan_workspace_manifests(
    workspace_dir: str | Path,
    *,
    language_hint: str | None = None,
    declared_dependencies: Iterable[str] = (),
) -> tuple[list[dict[str, Any]], list[str], list[str]]:
    """Inspect manifests/lockfiles statically inside *workspace_dir*.

    Returns ``(dependencies, manifests_found, warnings)`` and never imports or
    executes any code from *workspace_dir*.
    """
    ws_abs = os.path.abspath(str(workspace_dir))
    ws = Path(ws_abs)
    deps: list[dict[str, Any]] = []
    manifests: list[str] = []
    warnings: list[str] = _detect_gradle_unpinned_warnings(ws)

    for rel_path in sorted(ws.rglob("*")):
        rel_abs = os.path.normpath(str(rel_path))
        if not rel_abs.startswith(ws_abs + os.sep) or not rel_path.is_file():
            continue
        if _SKIP_SCAN_PARTS & set(rel_path.parts):
            continue
        parsed_deps = _parse_manifest_if_matched(rel_path)
        if parsed_deps is not None:
            manifests.append(rel_path.relative_to(ws).as_posix())
            deps.extend(parsed_deps)

    lang = str(language_hint or "").strip().lower()
    if lang == "python" and not any(m.endswith((".txt", "pyproject.toml")) for m in manifests):
        deps.extend(_scan_python_ast_imports(ws))

    ecosystem = _ECOSYSTEM_BY_LANGUAGE.get(lang, "generic")
    for raw in declared_dependencies:
        clean = str(raw or "").strip()
        if clean:
            deps.append({"name": clean, "version": "latest", "ecosystem": ecosystem, "scope": "runtime"})
    return _dedupe_dependencies(deps), sorted(set(manifests)), warnings


def _validate_requirement_line(
    raw_line: str,
    *,
    internal_mirror_url: str = "",
    regulated: bool = False,
) -> tuple[str | None, str | None]:
    """Return ``(safe_line, None)`` or ``(None, rejection_reason)`` for a requirements.txt entry."""
    line = raw_line.split("#", 1)[0].strip()
    if not line:
        return None, None
    if line.startswith("-"):
        return None, f"rejected pip option flag: {line[:80]!r}"
    lower = line.lower()
    if any(lower.startswith(p) or f" {p}" in lower or f"@{p}" in lower for p in _FORBIDDEN_PIP_VCS_PREFIXES):
        return None, f"rejected VCS/file requirement: {line[:80]!r}"
    allowed_hosts: Iterable[str] = () if regulated else ALLOWED_REGISTRIES
    if "@" in line:
        _pkg_part, url_part = line.split("@", 1)
        url = url_part.strip().split(";", 1)[0].strip()
        ok, reason = validate_registry_url(
            url,
            allowed_hosts=allowed_hosts,
            internal_mirror_url=internal_mirror_url,
        )
        if not ok:
            return None, f"rejected direct URL requirement ({reason}): {line[:80]!r}"
        return line, None
    if lower.startswith(("http://", "https://")) or "://" in lower:
        url = line.split(";", 1)[0].strip()
        ok, reason = validate_registry_url(
            url,
            allowed_hosts=allowed_hosts,
            internal_mirror_url=internal_mirror_url,
        )
        if not ok:
            return None, f"rejected URL requirement ({reason}): {line[:80]!r}"
        return line, None
    if _looks_like_local_path(line):
        return None, f"rejected local path requirement: {line[:80]!r}"
    return line, None


def _sanitize_requirements_file(
    req_path: Path,
    stage_dir: Path,
    *,
    internal_mirror_url: str = "",
    regulated: bool = False,
    warnings: list[str] | None = None,
) -> tuple[Path | None, list[str]]:
    """Validate requirements.txt and write a policy-clean staging file under *stage_dir*."""
    safe_lines: list[str] = []
    rejections: list[str] = []
    text = req_path.read_text(encoding="utf-8", errors="replace")
    # Rejoin escaped line continuations before validating so split flags cannot sneak past.
    raw_lines: list[str] = []
    buf = ""
    for chunk in text.splitlines():
        if chunk.rstrip().endswith("\\"):
            buf += chunk.rstrip()[:-1] + " "
        else:
            raw_lines.append(buf + chunk)
            buf = ""
    if buf:
        raw_lines.append(buf)
    for raw in raw_lines:
        safe, reason = _validate_requirement_line(
            raw,
            internal_mirror_url=internal_mirror_url,
            regulated=regulated,
        )
        if reason:
            rejections.append(reason)
            if warnings is not None:
                warnings.append(reason)
        elif safe:
            safe_lines.append(safe)
    if not safe_lines:
        return None, rejections
    stage_dir.mkdir(parents=True, exist_ok=True)
    staged_path = stage_dir / "requirements.txt"
    staged_path.write_text("\n".join(safe_lines) + "\n", encoding="utf-8")
    return staged_path, rejections


def _validate_npm_string_spec(
    name: str, spec: str, *, internal_mirror_url: str, regulated: bool
) -> list[str]:
    lower = spec.lower()
    if any(lower.startswith(p) for p in _FORBIDDEN_NPM_SPEC_PREFIXES):
        return [f"rejected npm dependency {name!r} with disallowed specifier: {spec[:80]!r}"]
    if lower.startswith("npm:"):
        alias_target = spec[4:].strip()
        if any(tok in alias_target.lower() for tok in ("://", *_FORBIDDEN_NPM_SPEC_PREFIXES)) or (
            "/" in alias_target and not alias_target.startswith("@")
        ):
            return [f"rejected npm alias {name!r} referencing disallowed URL/path: {spec[:80]!r}"]
        return []
    if lower.startswith(("http://", "https://")):
        ok, reason = validate_registry_url(
            spec,
            allowed_hosts=() if regulated else ALLOWED_REGISTRIES,
            internal_mirror_url=internal_mirror_url,
        )
        return [] if ok else [f"rejected npm URL dependency {name!r} ({reason}): {spec[:80]!r}"]
    if "://" in lower:
        return [f"rejected npm dependency {name!r} with disallowed URL scheme: {spec[:80]!r}"]
    if not lower.startswith("workspace:") and "/" in spec:
        return [f"rejected npm dependency {name!r} with disallowed VCS/path shorthand: {spec[:80]!r}"]
    return []


def _validate_npm_spec_value(
    name: str,
    val: Any,
    *,
    internal_mirror_url: str = "",
    regulated: bool = False,
    depth: int = 0,
) -> list[str]:
    if depth > 4:
        return []
    if isinstance(val, dict):
        errors: list[str] = []
        for sub_name, sub_val in val.items():
            errors.extend(
                _validate_npm_spec_value(
                    f"{name}>{sub_name}",
                    sub_val,
                    internal_mirror_url=internal_mirror_url,
                    regulated=regulated,
                    depth=depth + 1,
                )
            )
        return errors
    if not isinstance(val, str):
        return []
    return _validate_npm_string_spec(
        name, val.strip(), internal_mirror_url=internal_mirror_url, regulated=regulated
    )


def _validate_bundle_dependencies(data: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    for bundle_key in ("bundleDependencies", "bundledDependencies"):
        bundle_val = data.get(bundle_key)
        if not isinstance(bundle_val, list):
            continue
        for entry in bundle_val:
            if isinstance(entry, str) and entry.strip().lower().startswith(
                ("http://", "https://", *_FORBIDDEN_NPM_SPEC_PREFIXES)
            ):
                errors.append(f"rejected {bundle_key} URL/path entry: {entry[:80]!r}")
    return errors


def _validate_package_json_deps(
    pkg_json_path: Path,
    *,
    internal_mirror_url: str = "",
    regulated: bool = False,
) -> list[str]:
    """Validate package.json dependency values and bundleDependencies before npm runs."""
    try:
        data = json.loads(pkg_json_path.read_text(encoding="utf-8", errors="replace"))
    except (OSError, json.JSONDecodeError) as exc:
        return [f"invalid package.json: {exc}"]
    if not isinstance(data, dict):
        return ["invalid package.json: root must be an object"]
    errors: list[str] = []
    sections = (
        "dependencies",
        "devDependencies",
        "optionalDependencies",
        "peerDependencies",
        "overrides",
        "resolutions",
    )
    for section in sections:
        mapping = data.get(section)
        if not isinstance(mapping, dict):
            continue
        for name, val in mapping.items():
            errors.extend(
                _validate_npm_spec_value(
                    str(name),
                    val,
                    internal_mirror_url=internal_mirror_url,
                    regulated=regulated,
                )
            )
    errors.extend(_validate_bundle_dependencies(data))
    return errors


def _validate_npm_lock_resolved_url(
    entry_name: str, resolved: Any, *, internal_mirror_url: str = "", regulated: bool = False
) -> list[str]:
    if resolved is None:
        return []
    if not isinstance(resolved, str):
        return [f"rejected package-lock entry {entry_name!r} with non-string resolved value"]
    cleaned = resolved.strip()
    if not cleaned:
        return []
    if any(cleaned.lower().startswith(p) for p in _FORBIDDEN_NPM_SPEC_PREFIXES):
        return [f"rejected package-lock entry {entry_name!r} disallowed URL: {cleaned[:80]!r}"]
    allowed_hosts: tuple[str, ...] = () if regulated else ("registry.npmjs.org",)
    ok, reason = validate_registry_url(
        cleaned, allowed_hosts=allowed_hosts, internal_mirror_url=internal_mirror_url
    )
    if not ok:
        return [f"rejected package-lock entry {entry_name!r} ({reason}): {cleaned[:80]!r}"]
    parsed = urllib.parse.urlparse(cleaned)
    if parsed.scheme == "http":
        mirror = urllib.parse.urlparse(internal_mirror_url.strip())
        if not (mirror.scheme == "http" and (parsed.hostname or "").lower() == (mirror.hostname or "").lower()):
            return [f"rejected package-lock entry {entry_name!r}: non-HTTPS URL: {cleaned[:80]!r}"]
    return []


def _validate_lock_dependencies_map(
    deps: Any, *, internal_mirror_url: str = "", regulated: bool = False, depth: int = 0
) -> list[str]:
    if not isinstance(deps, dict) or depth > 12:
        return []
    errors: list[str] = []
    for name, entry in deps.items():
        if not isinstance(entry, dict):
            continue
        errors.extend(_validate_npm_lock_resolved_url(str(name), entry.get("resolved"), internal_mirror_url=internal_mirror_url, regulated=regulated))
        nested = entry.get("dependencies")
        if isinstance(nested, dict):
            errors.extend(_validate_lock_dependencies_map(nested, internal_mirror_url=internal_mirror_url, regulated=regulated, depth=depth + 1))
    return errors


def _validate_package_lock_deps(
    lock_json_path: Path, *, internal_mirror_url: str = "", regulated: bool = False
) -> list[str]:
    """Validate package-lock.json ``resolved`` URLs before ``npm ci`` runs."""
    try:
        data = json.loads(lock_json_path.read_text(encoding="utf-8", errors="replace"))
    except (OSError, json.JSONDecodeError) as exc:
        return [f"invalid package-lock.json: {exc}"]
    if not isinstance(data, dict):
        return ["invalid package-lock.json: root must be an object"]
    errors: list[str] = []
    packages = data.get("packages")
    if isinstance(packages, dict):
        for pkg_key, entry in packages.items():
            if isinstance(entry, dict):
                errors.extend(_validate_npm_lock_resolved_url(str(pkg_key), entry.get("resolved"), internal_mirror_url=internal_mirror_url, regulated=regulated))
    errors.extend(_validate_lock_dependencies_map(data.get("dependencies"), internal_mirror_url=internal_mirror_url, regulated=regulated))
    return errors

"""Offline dependency provisioning service and cache manifest builder (Phase 4).

Separates untrusted project dependency acquisition into two isolated steps:
1. Provision (network-enabled for allow-listed registries, NO execution of
   project code, setup.py, npm postinstall scripts, or Gradle scripts) -> writes
   content-addressed artifacts and ``provisioning_manifest.v1`` into ``dep-cache``.
2. Execute (``--network=none`` sandbox in ``sandbox_exec.py``) -> mounts the
   mission's ``dep_cache_dir`` read-only at ``/deps:ro`` with offline ecosystem
   environment variables.
"""

from __future__ import annotations

import ast
import asyncio
import hashlib
import hmac
import json
import logging
import os
import re
import subprocess
import tempfile
import urllib.parse
import zipfile
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
from defusedxml import ElementTree as ET
from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

from shared_runtime.http_errors import install_standard_error_handlers

from .sandbox_paths import make_workspace_readable

LOGGER = logging.getLogger(__name__)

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


def check_provisioning_policy(
    data_classification: str | None,
    *,
    internal_mirror_url: str = "",
) -> tuple[bool, str]:
    """Verify whether outbound dependency resolution is permitted by policy.

    Regulated tiers must never send dependency names to public registries; they
    require an operator-configured internal mirror URL.
    """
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
    if internal_mirror_url:
        mirror_host = urllib.parse.urlparse(internal_mirror_url.strip()).hostname
        if mirror_host:
            allowed.add(mirror_host.lower())
    if host not in allowed:
        return False, f"registry host {host!r} is not in ALLOWED_REGISTRIES"
    if parsed.scheme == "http" and not internal_mirror_url:
        # Public registries must use HTTPS; private mirrors may run plain HTTP in cluster.
        return False, f"public registry must use https: {raw}"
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
        cmd = ["pip", "download", "--dest", f"{cache}/pip"]
        if only_binary:
            cmd.append("--only-binary=:all:")
        if manifest_file and manifest_file.endswith(".txt"):
            cmd.extend(["-r", manifest_file])
        elif pkg_list:
            cmd.extend(pkg_list)
        return cmd

    if lang in {"javascript", "typescript"}:
        if manifest_file.endswith("package-lock.json"):
            return ["npm", "ci", "--ignore-scripts", "--cache", f"{cache}/npm"]
        cmd = ["npm", "pack", "--ignore-scripts", "--pack-destination", f"{cache}/npm"]
        if pkg_list:
            cmd.extend(pkg_list)
        return cmd

    if lang in {"java", "kotlin", "scala"}:
        if manifest_file.endswith(".gradle") or manifest_file.endswith(".gradle.kts"):
            return ["gradle", "--offline", "dependencies", f"--gradle-user-home={cache}/gradle"]
        return [
            "mvn",
            "-B",
            "dependency:go-offline",
            f"-Dmaven.repo.local={cache}/m2",
        ]

    if lang in {"csharp", "c#"}:
        target = manifest_file or "."
        return ["dotnet", "restore", target, "--packages", f"{cache}/nuget"]

    if lang == "go":
        return ["go", "mod", "download"]

    if lang == "rust":
        return ["cargo", "fetch", "--locked"]

    if lang == "php":
        return ["composer", "install", "--no-scripts", "--no-plugins", "--no-autoloader"]

    if lang == "ruby":
        return ["bundle", "cache", "--no-install", "--path", f"{cache}/gem"]

    return []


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
        if not rel_abs.startswith(ws_abs + os.sep):
            continue
        if not rel_path.is_file():
            continue
        rel = rel_path.relative_to(ws).as_posix()
        if any(part in {".git", "node_modules", "__pycache__", ".venv", "venv"} for part in rel_path.parts):
            continue
        fname = rel_path.name.lower()
        if re.fullmatch(r"(requirements|constraints)[^/]*\.txt", fname):
            manifests.append(rel)
            deps.extend(_parse_requirements_txt(rel_path))
        elif fname == "pyproject.toml":
            manifests.append(rel)
            deps.extend(_parse_pyproject_toml(rel_path))
        elif fname == "package.json":
            manifests.append(rel)
            deps.extend(_parse_package_json(rel_path))
        elif fname == "pom.xml":
            manifests.append(rel)
            deps.extend(_parse_pom_xml(rel_path))
        elif fname.endswith(".csproj"):
            manifests.append(rel)
            deps.extend(_parse_csproj(rel_path))
        elif fname == "composer.json":
            manifests.append(rel)
            deps.extend(_parse_composer_json(rel_path))
        elif fname == "go.mod":
            manifests.append(rel)
            deps.extend(_parse_go_mod(rel_path))
        elif fname == "cargo.toml":
            manifests.append(rel)
            deps.extend(_parse_cargo_toml(rel_path))
        elif fname == "gemfile":
            manifests.append(rel)
            deps.extend(_parse_gemfile(rel_path))

    # Fallback: if no Python requirements file exists, scan .py AST imports statically (stdlib excluded).
    lang = str(language_hint or "").strip().lower()
    if lang == "python" and not any(m.endswith((".txt", "pyproject.toml")) for m in manifests):
        import sys  # noqa: PLC0415

        stdlib = {m.lower() for m in getattr(sys, "stdlib_module_names", frozenset())}
        local_modules = {p.stem.lower() for p in ws.glob("*.py")}
        for py_file in sorted(ws.rglob("*.py")):
            if any(part in {".git", "__pycache__", ".venv"} for part in py_file.parts):
                continue
            try:
                tree = ast.parse(py_file.read_text(encoding="utf-8", errors="replace"))
            except SyntaxError:
                continue
            scope = "test" if py_file.name.startswith("test_") else "runtime"
            for node in ast.walk(tree):
                mod = ""
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        mod = alias.name.split(".")[0].strip()
                elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                    mod = node.module.split(".")[0].strip()
                if mod and mod.lower() not in stdlib and mod.lower() not in local_modules:
                    deps.append(
                        {
                            "name": mod,
                            "version": "latest",
                            "ecosystem": "pypi",
                            "scope": scope,
                        }
                    )

    ecosystem = _ECOSYSTEM_BY_LANGUAGE.get(lang, "generic")
    for raw in declared_dependencies:
        clean = str(raw or "").strip()
        if clean:
            deps.append(
                {
                    "name": clean,
                    "version": "latest",
                    "ecosystem": ecosystem,
                    "scope": "runtime",
                }
            )

    deduped: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for item in deps:
        key = (item["ecosystem"], normalize_package_name(item["name"]))
        if key[1] and key not in seen:
            seen.add(key)
            deduped.append(item)
    return deduped, sorted(set(manifests)), warnings


def _find_cached_artifact(cache_dir: Path, name: str, ecosystem: str) -> Path | None:
    """Locate a matching cached wheel/tarball/nupkg/jar under *cache_dir*."""
    if not cache_dir.exists():
        return None
    norm = normalize_package_name(name)
    alt = norm.replace("-", "_")
    short = norm.split("/")[-1].split(":")[-1]
    excluded_parts = {"_npm_stage", "node_modules", "site-packages"}
    candidates = [
        p
        for p in cache_dir.rglob("*")
        if p.is_file()
        and p.name != "provisioning_manifest.json"
        and not (excluded_parts & set(p.relative_to(cache_dir).parts))
    ]
    for path in sorted(candidates):
        low = path.name.lower()
        if low.startswith((f"{norm}-", f"{alt}-", f"{short}-")) or f"/{short}/" in path.as_posix().lower():
            return path
    return None


def _is_vendored_satisfaction(name: str, language: str) -> bool:
    lang = str(language or "").strip().lower()
    vendored = _VENDORED_TEST_PACKAGES.get(lang, frozenset())
    low = str(name or "").strip().lower()
    norm = normalize_package_name(low)
    return low in vendored or norm in vendored or any(token in low for token in vendored)


def _default_dep_cache_root() -> Path:
    configured = os.getenv("DEP_CACHE_ROOT", "").strip() or os.getenv("SANDBOX_DEPS_ROOT", "").strip()
    if configured:
        return Path(configured)
    return Path(tempfile.gettempdir()) / "thefactory-dep-cache"


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _safe_cache_key(mission_id: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_-]", "-", str(mission_id or "mission")).strip("-")
    return cleaned[:96] or "mission"


_ALLOWED_PM_ENV_EXACT: frozenset[str] = frozenset(
    {
        "PATH",
        "HOME",
        "TMPDIR",
        "TEMP",
        "TMP",
        "LANG",
        "LC_ALL",
        "SSL_CERT_FILE",
        "REQUESTS_CA_BUNDLE",
        "HTTP_PROXY",
        "HTTPS_PROXY",
        "NO_PROXY",
        "http_proxy",
        "https_proxy",
        "no_proxy",
        "GOPATH",
        "GOMODCACHE",
        "CARGO_HOME",
        "RUSTUP_HOME",
        "DOTNET_CLI_HOME",
        "SYSTEMROOT",
        "COMSPEC",
        "PATHEXT",
    }
)
_ALLOWED_PM_ENV_EXACT_UPPER: frozenset[str] = frozenset(k.upper() for k in _ALLOWED_PM_ENV_EXACT)
_ALLOWED_PM_ENV_PREFIXES: tuple[str, ...] = ("PIP_", "NPM_CONFIG_")
_MAX_WHEEL_MEMBER_BYTES = 64 * 1024 * 1024
_MAX_WHEEL_TOTAL_BYTES = 256 * 1024 * 1024
_WHEEL_CHUNK_BYTES = 65536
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


def _sanitized_pm_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    """Build a minimal allow-listed environment for package-manager subprocesses."""
    env: dict[str, str] = {}
    for key, value in os.environ.items():
        upper = key.upper()
        if (
            key in _ALLOWED_PM_ENV_EXACT
            or upper in _ALLOWED_PM_ENV_EXACT_UPPER
            or upper.startswith(_ALLOWED_PM_ENV_PREFIXES)
        ):
            env[key] = value
    if extra:
        env.update(extra)
    return env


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
    spec = val.strip()
    lower = spec.lower()
    if any(lower.startswith(p) for p in _FORBIDDEN_NPM_SPEC_PREFIXES):
        return [f"rejected npm dependency {name!r} with disallowed specifier: {spec[:80]!r}"]
    if lower.startswith("npm:"):
        alias_target = spec[4:].strip()
        alias_lower = alias_target.lower()
        if any(tok in alias_lower for tok in ("://", *_FORBIDDEN_NPM_SPEC_PREFIXES)) or (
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
        if not ok:
            return [f"rejected npm URL dependency {name!r} ({reason}): {spec[:80]!r}"]
        return []
    if "://" in lower:
        return [f"rejected npm dependency {name!r} with disallowed URL scheme: {spec[:80]!r}"]
    if not lower.startswith("workspace:") and "/" in spec:
        return [f"rejected npm dependency {name!r} with disallowed VCS/path shorthand: {spec[:80]!r}"]
    return []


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
    for section in (
        "dependencies",
        "devDependencies",
        "optionalDependencies",
        "peerDependencies",
        "overrides",
        "resolutions",
    ):
        mapping = data.get(section)
        if isinstance(mapping, dict):
            for name, val in mapping.items():
                errors.extend(
                    _validate_npm_spec_value(
                        str(name),
                        val,
                        internal_mirror_url=internal_mirror_url,
                        regulated=regulated,
                    )
                )
    for bundle_key in ("bundleDependencies", "bundledDependencies"):
        bundle_val = data.get(bundle_key)
        if isinstance(bundle_val, list):
            for entry in bundle_val:
                if isinstance(entry, str):
                    low = entry.strip().lower()
                    if low.startswith(("http://", "https://", *_FORBIDDEN_NPM_SPEC_PREFIXES)):
                        errors.append(
                            f"rejected {bundle_key} URL/path entry: {entry[:80]!r}"
                        )
    return errors


def _unpack_python_wheels(mission_cache_dir: Path) -> int:
    """Safely extract binary Python ``.whl`` archives into ``site-packages`` without executing code."""
    pip_dir = mission_cache_dir / "pip"
    if not pip_dir.is_dir():
        return 0
    site_packages = mission_cache_dir / "site-packages"
    site_packages.mkdir(parents=True, exist_ok=True)
    target_abs = os.path.realpath(str(site_packages))
    extracted = 0
    total_bytes = 0
    for wheel in sorted(pip_dir.glob("*.whl")):
        if not zipfile.is_zipfile(wheel):
            continue
        with zipfile.ZipFile(wheel, "r") as zf:
            for member in zf.infolist():
                if member.is_dir():
                    continue
                unix_mode = (member.external_attr >> 16) & 0o170000
                if unix_mode == 0o120000:
                    continue
                if member.file_size > _MAX_WHEEL_MEMBER_BYTES:
                    raise ValueError(
                        f"wheel member exceeds {_MAX_WHEEL_MEMBER_BYTES} byte limit: {member.filename}"
                    )
                rel_posix = member.filename.replace("\\", "/").lstrip("/")
                if not rel_posix or ".." in Path(rel_posix).parts:
                    continue
                dest_path = os.path.realpath(os.path.join(target_abs, *Path(rel_posix).parts))
                if not dest_path.startswith(target_abs + os.sep):
                    continue
                Path(dest_path).parent.mkdir(parents=True, exist_ok=True)
                member_bytes = 0
                try:
                    with zf.open(member, "r") as src, open(dest_path, "wb") as dst:
                        while True:
                            chunk = src.read(_WHEEL_CHUNK_BYTES)
                            if not chunk:
                                break
                            member_bytes += len(chunk)
                            total_bytes += len(chunk)
                            if member_bytes > _MAX_WHEEL_MEMBER_BYTES:
                                raise ValueError(
                                    f"wheel member exceeded {_MAX_WHEEL_MEMBER_BYTES} bytes during extraction: {member.filename}"
                                )
                            if total_bytes > _MAX_WHEEL_TOTAL_BYTES:
                                raise ValueError(
                                    f"total unpacked wheel size exceeded {_MAX_WHEEL_TOTAL_BYTES} bytes"
                                )
                            dst.write(chunk)
                except ValueError:
                    try:
                        Path(dest_path).unlink(missing_ok=True)
                    except OSError:
                        pass
                    raise
        extracted += 1
    return extracted


def _unpack_npm_packages(
    mission_cache_dir: Path,
    ws: Path,
    warnings: list[str],
    *,
    internal_mirror_url: str = "",
    regulated: bool = False,
) -> int:
    """Install ``package.json`` deps into ``mission_cache_dir/node_modules`` with zero lifecycle scripts."""
    npm_dir = mission_cache_dir / "npm"
    npm_dir.mkdir(parents=True, exist_ok=True)
    # Copy only package.json / lockfile into a staging subdir inside cache so the
    # source workspace is never mutated.
    stage_dir = mission_cache_dir / "_npm_stage"
    stage_dir.mkdir(parents=True, exist_ok=True)
    for fname in ("package.json", "package-lock.json"):
        src = ws / fname
        if src.is_file():
            (stage_dir / fname).write_bytes(src.read_bytes())
    staged_pkg = stage_dir / "package.json"
    if not staged_pkg.is_file():
        return 0
    dep_errors = _validate_package_json_deps(
        staged_pkg,
        internal_mirror_url=internal_mirror_url,
        regulated=regulated,
    )
    if dep_errors:
        warnings.extend(dep_errors)
        return 0
    cmd = (
        ["npm", "ci", "--ignore-scripts", "--no-audit", "--no-fund", "--cache", str(npm_dir)]
        if (stage_dir / "package-lock.json").is_file()
        else ["npm", "install", "--ignore-scripts", "--no-audit", "--no-fund", "--no-package-lock", "--cache", str(npm_dir)]
    )
    clean_env = _sanitized_pm_env(
        {
            "HOME": str(mission_cache_dir),
            "NPM_CONFIG_IGNORE_SCRIPTS": "true",
            "NPM_CONFIG_USERCONFIG": os.devnull,
            "NPM_CONFIG_GLOBALCONFIG": os.devnull,
        }
    )
    if internal_mirror_url:
        clean_env["NPM_CONFIG_REGISTRY"] = internal_mirror_url
    rc, _stdout, stderr = _run_no_exec_command(cmd, cwd=stage_dir, env=clean_env, timeout_s=120.0)
    staged_nm = stage_dir / "node_modules"
    target_nm = mission_cache_dir / "node_modules"
    if rc == 0 and staged_nm.is_dir():
        if target_nm.exists():
            import shutil

            shutil.rmtree(target_nm, ignore_errors=True)
        staged_nm.rename(target_nm)
        return 1
    if rc != 0 and stderr.strip():
        warnings.append(f"npm node_modules install exited {rc}: {stderr.strip()[:220]}")
    return 0


_ALLOWED_PM_BIN_MAP: dict[str, str] = {
    "pip": "pip",
    "python": "python",
    "python3": "python3",
    "npm": "npm",
    "mvn": "mvn",
    "dotnet": "dotnet",
    "go": "go",
    "cargo": "cargo",
    "composer": "composer",
    "bundle": "bundle",
}
_SAFE_CLI_ARG_RE = re.compile(r"^[A-Za-z0-9._/:=@+,~\\ -]+$")


def _sanitize_provision_command(command: list[str]) -> list[str]:
    """Validate and reconstruct a package-manager command from static allow-lists."""
    if not command:
        raise ValueError("Provision command cannot be empty")
    bin_key = Path(str(command[0])).name.lower()
    if bin_key not in _ALLOWED_PM_BIN_MAP:
        raise ValueError(f"Disallowed package manager binary: {command[0]!r}")
    safe_cmd: list[str] = [_ALLOWED_PM_BIN_MAP[bin_key]]
    for arg in command[1:]:
        part = str(arg)
        if not _SAFE_CLI_ARG_RE.fullmatch(part):
            raise ValueError(f"Disallowed character in command argument: {part!r}")
        rebuilt = "".join(ch for ch in part if ch.isalnum() or ch in "._/:=@+,~\\ -")
        if rebuilt != part:
            raise ValueError(f"Disallowed character in command argument: {part!r}")
        safe_cmd.append(rebuilt)
    return safe_cmd


def _run_no_exec_command(
    command: list[str],
    *,
    cwd: Path,
    env: dict[str, str],
    timeout_s: float = 120.0,
) -> tuple[int, str, str]:
    """Execute a package-manager fetch command inside a clean no-script env."""
    safe_cmd = _sanitize_provision_command(command)
    cwd_norm = os.path.normpath(os.path.abspath(str(cwd)))
    if not os.path.isdir(cwd_norm):
        raise FileNotFoundError(f"Working directory does not exist: {cwd_norm}")
    try:
        proc = subprocess.run(  # noqa: S603 - validated allow-listed package manager binary & args
            safe_cmd,
            cwd=cwd_norm,
            env=env,
            capture_output=True,
            text=True,
            timeout=timeout_s,
            shell=False,
            check=False,
        )
    except FileNotFoundError as exc:
        return (
            127,
            "",
            f"package manager binary unavailable in provisioner: {safe_cmd[0]} ({exc})",
        )
    except subprocess.TimeoutExpired as exc:
        return (
            124,
            "",
            f"package manager fetch timed out after {timeout_s:.0f}s: {exc}",
        )
    return proc.returncode, proc.stdout or "", proc.stderr or ""


def _prepare_workspace_provisioning_context(
    workspace_dir: str | Path,
    *,
    mission_id: str,
    language: str | None = None,
    data_classification: str = "TIER_1_INTERNAL",
    dep_cache_root: str | Path | None = None,
    internal_mirror_url: str = "",
    declared_dependencies: Iterable[str] = (),
) -> tuple[Path, list[dict[str, Any]], list[str], list[str], str, Path, str, bool, str]:
    ws_abs = os.path.normpath(os.path.abspath(str(workspace_dir)))
    if not os.path.isdir(ws_abs):
        raise FileNotFoundError(f"Workspace directory not found: {ws_abs}")
    ws = Path(ws_abs)

    deps, manifests, warnings = scan_workspace_manifests(
        ws,
        language_hint=language,
        declared_dependencies=declared_dependencies,
    )
    inferred_lang = str(language or "").strip().lower()
    if not inferred_lang and manifests:
        inferred_lang = _LANGUAGE_BY_MANIFEST.get(Path(manifests[0]).name.lower(), "python")
    inferred_lang = inferred_lang or "python"

    root = Path(dep_cache_root) if dep_cache_root is not None else _default_dep_cache_root()
    root_abs = os.path.abspath(str(root))
    cache_abs = os.path.normpath(os.path.join(root_abs, _safe_cache_key(mission_id)))
    if not cache_abs.startswith(root_abs + os.sep):
        raise ValueError("Invalid cache path escapes dep_cache_root")
    mission_cache_dir = Path(cache_abs)
    try:
        mission_cache_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        warnings.append(f"dep cache directory not writable ({exc}); continuing read-only")

    mirror = str(
        internal_mirror_url or os.getenv("DEPENDENCY_PROVISIONER_INTERNAL_MIRROR_URL", "")
    ).strip()
    policy_ok, policy_reason = check_provisioning_policy(
        data_classification,
        internal_mirror_url=mirror,
    )
    return (
        ws,
        deps,
        manifests,
        warnings,
        inferred_lang,
        mission_cache_dir,
        cache_abs,
        policy_ok,
        policy_reason,
    )


def _provision_workspace_offline(
    workspace_dir: str | Path,
    *,
    mission_id: str,
    workspace_id: str = "",
    language: str | None = None,
    data_classification: str = "TIER_1_INTERNAL",
    dep_cache_root: str | Path | None = None,
    internal_mirror_url: str = "",
    declared_dependencies: Iterable[str] = (),
) -> dict[str, Any]:
    (
        _ws,
        deps,
        manifests,
        warnings,
        inferred_lang,
        mission_cache_dir,
        cache_abs,
        policy_ok,
        policy_reason,
    ) = _prepare_workspace_provisioning_context(
        workspace_dir,
        mission_id=mission_id,
        language=language,
        data_classification=data_classification,
        dep_cache_root=dep_cache_root,
        internal_mirror_url=internal_mirror_url,
        declared_dependencies=declared_dependencies,
    )
    return _finalize_provisioning_manifest(
        mission_id=mission_id,
        workspace_id=workspace_id,
        data_classification=data_classification,
        inferred_lang=inferred_lang,
        deps=deps,
        manifests=manifests,
        warnings=warnings,
        mission_cache_dir=mission_cache_dir,
        cache_abs=cache_abs,
        policy_ok=policy_ok,
        policy_reason=policy_reason,
    )


def provision_workspace_dependencies(
    workspace_dir: str | Path,
    *,
    mission_id: str,
    workspace_id: str = "",
    language: str | None = None,
    data_classification: str = "TIER_1_INTERNAL",
    dep_cache_root: str | Path | None = None,
    internal_mirror_url: str = "",
    declared_dependencies: Iterable[str] = (),
    execute_fetch: bool = False,
    fetcher: Callable[[list[str], Path, dict[str, str]], tuple[int, str, str]] | None = None,
) -> dict[str, Any]:
    """Provision dependencies for *workspace_dir* without running any project code.

    When ``execute_fetch`` is True, invokes no-exec fetch commands against
    allow-listed registries (or checks ``fetcher`` in tests). When False, resolves
    already-cached artifacts in ``dep_cache_dir`` and vendored offline frameworks.
    """
    (
        ws,
        deps,
        manifests,
        warnings,
        inferred_lang,
        mission_cache_dir,
        cache_abs,
        policy_ok,
        policy_reason,
    ) = _prepare_workspace_provisioning_context(
        workspace_dir,
        mission_id=mission_id,
        language=language,
        data_classification=data_classification,
        dep_cache_root=dep_cache_root,
        internal_mirror_url=internal_mirror_url,
        declared_dependencies=declared_dependencies,
    )
    mirror = str(
        internal_mirror_url or os.getenv("DEPENDENCY_PROVISIONER_INTERNAL_MIRROR_URL", "")
    ).strip()

    all_cached_or_vendored = bool(deps) and all(
        _is_vendored_satisfaction(str(d["name"]), inferred_lang)
        or _find_cached_artifact(
            mission_cache_dir,
            str(d["name"]),
            str(d.get("ecosystem") or _ECOSYSTEM_BY_LANGUAGE.get(inferred_lang, "generic")),
        )
        is not None
        for d in deps
    )

    regulated = is_regulated_classification(data_classification)
    if execute_fetch and policy_ok and deps and not all_cached_or_vendored:
        manifest_arg = manifests[0] if manifests else ""
        fetch_packages = [d["name"] for d in deps]
        skip_fetch = False
        if inferred_lang == "python" and manifest_arg.endswith(".txt"):
            req_candidate = (ws / manifest_arg).resolve()
            ws_real = Path(os.path.realpath(str(ws)))
            if ws_real in req_candidate.parents and req_candidate.is_file():
                staged_req, _rejections = _sanitize_requirements_file(
                    req_candidate,
                    mission_cache_dir / "_pip_stage",
                    internal_mirror_url=mirror,
                    regulated=regulated,
                    warnings=warnings,
                )
                if staged_req is None:
                    warnings.append("no valid requirements remained after policy sanitization; skipping pip fetch")
                    skip_fetch = True
                else:
                    manifest_arg = str(staged_req)
            else:
                warnings.append(f"requirements manifest escapes workspace or missing: {manifest_arg!r}")
                skip_fetch = True
        elif inferred_lang == "python":
            safe_pkgs: list[str] = []
            for pkg in fetch_packages:
                safe_line, rej = _validate_requirement_line(
                    str(pkg),
                    internal_mirror_url=mirror,
                    regulated=regulated,
                )
                if rej:
                    warnings.append(rej)
                elif safe_line:
                    safe_pkgs.append(safe_line)
            fetch_packages = safe_pkgs
            if not fetch_packages:
                skip_fetch = True
        elif inferred_lang in {"javascript", "typescript"} and (ws / "package.json").is_file():
            pkg_errors = _validate_package_json_deps(
                ws / "package.json",
                internal_mirror_url=mirror,
                regulated=regulated,
            )
            if pkg_errors:
                warnings.extend(pkg_errors)
                skip_fetch = True

        run_fetch = fetcher or (lambda cmd, cwd, env: _run_no_exec_command(cmd, cwd=cwd, env=env))
        fetch_cmd = (
            []
            if skip_fetch
            else build_provision_command(
                inferred_lang,
                cache_dir=mission_cache_dir,
                manifest_file=manifest_arg,
                packages=fetch_packages,
                only_binary=True,
            )
        )
        if fetch_cmd:
            fetch_cwd = ws
            extra_env: dict[str, str] = {
                "HOME": os.environ.get("HOME") or tempfile.gettempdir(),
                "PIP_CACHE_DIR": os.environ.get("PIP_CACHE_DIR")
                or str(Path(tempfile.gettempdir()) / "pip-cache"),
                "NPM_CONFIG_IGNORE_SCRIPTS": "true",
                "PIP_ONLY_BINARY": ":all:",
                "PIP_NO_BUILD_ISOLATION": "1",
            }
            if inferred_lang in {"javascript", "typescript"}:
                stage_dir = mission_cache_dir / "_npm_stage"
                stage_dir.mkdir(parents=True, exist_ok=True)
                for fname in ("package.json", "package-lock.json"):
                    src = ws / fname
                    if src.is_file():
                        (stage_dir / fname).write_bytes(src.read_bytes())
                fetch_cwd = stage_dir
                extra_env["NPM_CONFIG_USERCONFIG"] = os.devnull
                extra_env["NPM_CONFIG_GLOBALCONFIG"] = os.devnull
            clean_env = _sanitized_pm_env(extra_env)
            if mirror and inferred_lang == "python":
                clean_env["PIP_INDEX_URL"] = mirror
            elif mirror and inferred_lang in {"javascript", "typescript"}:
                clean_env["NPM_CONFIG_REGISTRY"] = mirror
            rc, _stdout, stderr = run_fetch(fetch_cmd, fetch_cwd, clean_env)
            if rc != 0:
                lower_err = stderr.lower()
                if "no matching distribution" in lower_err or "only-binary" in lower_err or "sdist" in lower_err:
                    warnings.append("source distribution skipped (--only-binary=:all:): needs_build")
                elif stderr.strip():
                    warnings.append(f"provision fetch exited {rc}: {stderr.strip()[:240]}")

    if inferred_lang == "python" and mission_cache_dir.exists():
        try:
            _unpack_python_wheels(mission_cache_dir)
        except (OSError, ValueError) as exc:
            warnings.append(f"python wheel unpack skipped ({exc})")
    if (
        inferred_lang in {"javascript", "typescript"}
        and execute_fetch
        and policy_ok
        and mission_cache_dir.exists()
        and (ws / "package.json").is_file()
        and not (mission_cache_dir / "node_modules").is_dir()
    ):
        try:
            _unpack_npm_packages(
                mission_cache_dir,
                ws,
                warnings,
                internal_mirror_url=mirror,
                regulated=regulated,
            )
        except OSError as exc:
            warnings.append(f"npm offline unpack skipped ({exc})")
    if mission_cache_dir.exists():
        try:
            make_workspace_readable(mission_cache_dir, workspace_root=str(mission_cache_dir.parent))
        except OSError:
            pass

    return _finalize_provisioning_manifest(
        mission_id=mission_id,
        workspace_id=workspace_id,
        data_classification=data_classification,
        inferred_lang=inferred_lang,
        deps=deps,
        manifests=manifests,
        warnings=warnings,
        mission_cache_dir=mission_cache_dir,
        cache_abs=cache_abs,
        policy_ok=policy_ok,
        policy_reason=policy_reason,
    )


def _finalize_provisioning_manifest(
    *,
    mission_id: str,
    workspace_id: str,
    data_classification: str,
    inferred_lang: str,
    deps: list[dict[str, Any]],
    manifests: list[str],
    warnings: list[str],
    mission_cache_dir: Path,
    cache_abs: str,
    policy_ok: bool,
    policy_reason: str,
) -> dict[str, Any]:

    package_records: list[ProvisionedPackage] = []
    for entry in deps:
        pkg_name = str(entry["name"])
        pkg_ver = str(entry.get("version") or "latest")
        pkg_eco = str(entry.get("ecosystem") or _ECOSYSTEM_BY_LANGUAGE.get(inferred_lang, "generic"))
        pkg_scope = str(entry.get("scope") or "runtime")

        cached_file = _find_cached_artifact(mission_cache_dir, pkg_name, pkg_eco)
        vendored_ok = _is_vendored_satisfaction(pkg_name, inferred_lang)

        if not policy_ok and not vendored_ok and cached_file is None:
            package_records.append(
                ProvisionedPackage(
                    name=pkg_name,
                    version=pkg_ver,
                    ecosystem=pkg_eco,
                    status="blocked_by_policy",
                    reason="blocked_by_policy",
                    scope=pkg_scope,
                )
            )
            continue

        if cached_file is not None:
            sha256 = _sha256_file(cached_file)
            package_records.append(
                ProvisionedPackage(
                    name=pkg_name,
                    version=pkg_ver,
                    ecosystem=pkg_eco,
                    sha256=sha256,
                    status="provisioned",
                    reason="cached_artifact",
                    cache_path=str(cached_file.relative_to(mission_cache_dir).as_posix()),
                    scope=pkg_scope,
                )
            )
            continue

        if vendored_ok:
            digest = hashlib.sha256(f"vendored:{inferred_lang}:{pkg_name}:{pkg_ver}".encode()).hexdigest()
            package_records.append(
                ProvisionedPackage(
                    name=pkg_name,
                    version=pkg_ver,
                    ecosystem=pkg_eco,
                    sha256=digest,
                    status="provisioned",
                    reason="vendored_sandbox_image",
                    scope=pkg_scope,
                )
            )
            continue

        # Classify unprovisioned dependencies honestly.
        needs_build = any("needs_build" in w for w in warnings)
        status = "needs_build" if needs_build else "not_in_registry"
        package_records.append(
            ProvisionedPackage(
                name=pkg_name,
                version=pkg_ver,
                ecosystem=pkg_eco,
                status=status,
                reason=status,
                scope=pkg_scope,
            )
        )

    pkg_dicts = [p.to_dict() for p in package_records]
    provisioned_names = [p.name for p in package_records if p.status == "provisioned"]
    unmet_reasons = {p.name: p.reason or p.status for p in package_records if p.status != "provisioned"}
    runtime_unmet = [
        p.name for p in package_records if p.scope == "runtime" and p.status != "provisioned"
    ]

    manifest = {
        "schema_version": PROVISIONING_MANIFEST_SCHEMA_VERSION,
        "mission_id": mission_id,
        "workspace_id": workspace_id or None,
        "language": inferred_lang,
        "data_classification": str(data_classification or "TIER_1_INTERNAL"),
        "policy_allowed": policy_ok,
        "policy_reason": policy_reason,
        "dep_cache_dir": str(mission_cache_dir),
        "manifests": manifests,
        "warnings": warnings,
        "packages": pkg_dicts,
        "provisioned_packages": provisioned_names,
        "unmet_reasons": unmet_reasons,
        "executable_with_cache": len(runtime_unmet) == 0,
        "offline_env": offline_sandbox_env(inferred_lang, deps_mount="/deps"),
        "allowed_registries": sorted(ALLOWED_REGISTRIES),
        "generated_at": datetime.now(UTC).isoformat(),
    }
    manifest_abs = os.path.normpath(os.path.join(cache_abs, "provisioning_manifest.json"))
    if not manifest_abs.startswith(cache_abs + os.sep):
        raise ValueError("Invalid manifest path escapes cache directory")
    manifest_path = Path(manifest_abs)
    try:
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    except OSError as exc:
        warnings.append(f"provisioning_manifest.json not persisted on read-only cache ({exc})")
    return manifest


def _provisioner_url(settings: Any = None) -> str:
    raw = str(
        getattr(settings, "dependency_provisioner_url", "")
        or os.getenv("DEPENDENCY_PROVISIONER_URL", "")
    ).strip()
    return raw.rstrip("/") if raw.startswith(("http://", "https://")) else ""


async def request_workspace_provisioning(
    workspace_dir: str | Path,
    *,
    mission_id: str,
    workspace_id: str = "",
    language: str | None = None,
    data_classification: str = "TIER_1_INTERNAL",
    declared_dependencies: Iterable[str] = (),
    execute_fetch: bool = True,
    settings: Any = None,
) -> dict[str, Any]:
    """Provision dependencies via the dedicated ``dependency-provisioner`` service or locally.

    Prefers ``DEPENDENCY_PROVISIONER_URL`` (over HTTP with ``INTERNAL_SERVICE_API_KEY``)
    so network egress stays isolated in the provisioner container; falls back to
    in-process cache resolution when offline or unconfigured.
    """
    base_url = _provisioner_url(settings)
    api_key = _expected_service_key()
    dep_list = [str(item).strip() for item in declared_dependencies if str(item).strip()]
    if base_url and api_key:
        try:
            async with httpx.AsyncClient(timeout=120.0) as client:
                resp = await client.post(
                    f"{base_url}/internal/provision",
                    json={
                        "workspace_dir": str(workspace_dir),
                        "mission_id": mission_id,
                        "workspace_id": workspace_id,
                        "language": str(language or ""),
                        "data_classification": str(data_classification or "TIER_1_INTERNAL"),
                        "declared_dependencies": dep_list,
                        "execute_fetch": bool(execute_fetch),
                    },
                    headers={"Authorization": f"Bearer {api_key}"},
                )
            if resp.status_code == 200:
                data = resp.json()
                if isinstance(data, dict):
                    return data
            LOGGER.warning(
                "dependency provisioner returned HTTP %s for %s; falling back to local cache scan",
                resp.status_code,
                mission_id,
            )
        except Exception as exc:
            LOGGER.warning(
                "dependency provisioner request failed for %s (%s); falling back to local cache scan",
                mission_id,
                exc,
            )

    return await asyncio.to_thread(
        _provision_workspace_offline,
        workspace_dir,
        mission_id=mission_id,
        workspace_id=workspace_id,
        language=language,
        data_classification=data_classification,
        declared_dependencies=dep_list,
    )


# --- Optional standalone microservice API -----------------------------------

app = FastAPI(title="HGR dependency provisioner", docs_url=None, redoc_url=None)
install_standard_error_handlers(app, component="dependency-provisioner")


class ProvisionRequest(BaseModel):
    workspace_dir: str = Field(min_length=1, max_length=1024)
    mission_id: str = Field(min_length=1, max_length=128)
    workspace_id: str = Field(default="", max_length=128)
    language: str = Field(default="", max_length=64)
    data_classification: str = Field(default="TIER_1_INTERNAL", max_length=64)
    declared_dependencies: list[str] = Field(default_factory=list)
    execute_fetch: bool = False


def _expected_service_key() -> str:
    key = os.getenv("INTERNAL_SERVICE_API_KEY", "").strip()
    if not key or key.lower().startswith("change_me"):
        return ""
    return key


def _authorize(authorization: str | None) -> None:
    expected = _expected_service_key()
    if not expected:
        raise HTTPException(status_code=503, detail="dependency provisioner key is not configured")
    provided = (authorization or "").strip()
    if provided.lower().startswith("bearer "):
        provided = provided[7:].strip()
    if not provided or not hmac.compare_digest(provided, expected):
        raise HTTPException(status_code=401, detail="unauthorized")


@app.get("/livez")
async def livez() -> dict[str, bool]:
    return {"ok": True}


def _sanitize_provision_workspace_dir(raw_dir: str) -> Path:
    base_tmp = os.path.realpath(tempfile.gettempdir())
    configured_root = os.getenv("WORKSPACE_ROOT", "").strip()
    base_ws = os.path.realpath(configured_root) if configured_root else base_tmp
    candidate = os.path.realpath(str(raw_dir))
    cand_norm = os.path.normcase(candidate)
    for root_real in (base_ws, base_tmp):
        root_norm = os.path.normcase(root_real)
        try:
            common = os.path.commonpath([root_norm, cand_norm])
        except ValueError:
            continue
        if common == root_norm and cand_norm != root_norm:
            return Path(candidate)
    raise HTTPException(
        status_code=403,
        detail="workspace_dir must reside under WORKSPACE_ROOT or tempdir",
    )


@app.post("/internal/provision")
async def provision_endpoint(
    payload: ProvisionRequest,
    authorization: str | None = Header(default=None),
) -> dict[str, Any]:
    _authorize(authorization)
    safe_ws_dir = _sanitize_provision_workspace_dir(payload.workspace_dir)
    safe_deps = [
        cleaned
        for item in payload.declared_dependencies
        if (cleaned := re.sub(r"[^A-Za-z0-9._/:=@+,~-]", "", str(item).strip()))
    ]
    safe_lang_map = {
        "python": "python",
        "javascript": "javascript",
        "typescript": "typescript",
        "java": "java",
        "csharp": "csharp",
        "go": "go",
        "rust": "rust",
        "php": "php",
        "ruby": "ruby",
    }
    safe_lang = safe_lang_map.get(str(payload.language or "").strip().lower())
    try:
        return provision_workspace_dependencies(
            safe_ws_dir,
            mission_id=_safe_cache_key(payload.mission_id),
            workspace_id=_safe_cache_key(payload.workspace_id) if payload.workspace_id else "",
            language=safe_lang,
            data_classification=payload.data_classification,
            declared_dependencies=safe_deps,
            execute_fetch=bool(payload.execute_fetch),
        )
    except FileNotFoundError as exc:
        LOGGER.warning("workspace directory not found during provisioning: %s", exc)
        raise HTTPException(status_code=404, detail="Workspace directory not found") from exc


__all__ = [
    "ALLOWED_REGISTRIES",
    "PROVISIONING_MANIFEST_SCHEMA_VERSION",
    "ProvisionedPackage",
    "app",
    "build_provision_command",
    "check_provisioning_policy",
    "normalize_package_name",
    "offline_sandbox_env",
    "provision_workspace_dependencies",
    "request_workspace_provisioning",
    "scan_workspace_manifests",
    "validate_registry_url",
]

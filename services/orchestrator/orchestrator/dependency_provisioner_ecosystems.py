"""Registry allowlist and manifest policy checks for Go, Rust, Java, C#, PHP, and Ruby.

Complements the Python/JS manifest sanitizers in ``dependency_provisioner_manifests.py``
so untrusted brownfield workspaces cannot redirect package managers to unapproved
registries or bypass ``DEPENDENCY_PROVISIONER_INTERNAL_MIRROR_URL`` under
``TIER_3_REGULATED`` classification.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from defusedxml import ElementTree as ET

from .dependency_provisioner_manifests import validate_registry_url

_URL_RE = re.compile(r"""https?://[^\s"'<>`]+""", re.IGNORECASE)
_GRADLE_URL_RE = re.compile(r"""url\s*(?:=|\s)\s*(?:uri\()?\s*["'](https?://[^"']+)["']""", re.IGNORECASE)
_RUBY_SOURCE_RE = re.compile(r"""^\s*source\s+["'](https?://[^"']+)["']""", re.IGNORECASE)
_RUBY_FORBIDDEN_SPEC_RE = re.compile(r"""(?:^|[\s,])(?:git|github|path)\s*(?::|=>)""", re.IGNORECASE)
_CARGO_URL_RE = re.compile(r"""(?:index|registry|git)\s*=\s*["'](https?://[^"']+)["']""", re.IGNORECASE)
_CARGO_FORBIDDEN_DEP_RE = re.compile(r"""\b(?:git|path)\s*=\s*["'][^"']+["']""", re.IGNORECASE)
_GO_LOCAL_REPLACE_RE = re.compile(r"""^\s*replace\s+\S+\s*=>\s*(?:\.|/|\\|[A-Za-z]:)""", re.IGNORECASE)
_GO_LINE_COMMENT_RE = re.compile(r"""(?:^|\s)//.*$""")


def _check_url(
    url: str,
    *,
    source_label: str,
    internal_mirror_url: str,
    regulated: bool,
) -> str | None:
    if regulated:
        if not internal_mirror_url:
            return f"{source_label}: TIER_3_REGULATED requires DEPENDENCY_PROVISIONER_INTERNAL_MIRROR_URL"
        ok, detail = validate_registry_url(
            url,
            allowed_hosts=(),
            internal_mirror_url=internal_mirror_url,
        )
        return None if ok else f"{source_label}: {detail}"
    ok, detail = validate_registry_url(url, internal_mirror_url=internal_mirror_url)
    return None if ok else f"{source_label}: {detail}"


def _validate_go_manifests(ws: Path, *, mirror: str, regulated: bool) -> list[str]:
    errors: list[str] = []
    go_mod = ws / "go.mod"
    if not go_mod.is_file():
        return errors
    if go_mod.is_symlink():
        return ["rejected symlinked go.mod in workspace"]
    for line in go_mod.read_text(encoding="utf-8", errors="replace").splitlines():
        cleaned = _GO_LINE_COMMENT_RE.sub("", line).strip()
        if not cleaned:
            continue
        if _GO_LOCAL_REPLACE_RE.match(cleaned):
            errors.append(f"go.mod local replace directive rejected: {cleaned[:120]}")
        for match in _URL_RE.finditer(cleaned):
            err = _check_url(
                match.group(0),
                source_label="go.mod",
                internal_mirror_url=mirror,
                regulated=regulated,
            )
            if err:
                errors.append(err)
    return errors


def _validate_rust_manifests(ws: Path, *, mirror: str, regulated: bool) -> list[str]:
    errors: list[str] = []
    for rel in ("Cargo.toml", ".cargo/config.toml", ".cargo/config"):
        path = ws / rel
        if not path.is_file():
            continue
        if path.is_symlink():
            errors.append(f"rejected symlinked {rel} in workspace")
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        if rel == "Cargo.toml" and _CARGO_FORBIDDEN_DEP_RE.search(text):
            errors.append("Cargo.toml git/path dependency spec rejected by provisioning policy")
        for match in _CARGO_URL_RE.finditer(text):
            err = _check_url(
                match.group(1),
                source_label=rel,
                internal_mirror_url=mirror,
                regulated=regulated,
            )
            if err:
                errors.append(err)
    return errors


def _validate_maven_pom(pom_path: Path, *, mirror: str, regulated: bool) -> list[str]:
    errors: list[str] = []
    if pom_path.is_symlink():
        return ["rejected symlinked pom.xml in workspace"]
    try:
        root = ET.fromstring(pom_path.read_text(encoding="utf-8", errors="replace"))
    except Exception:
        return ["pom.xml could not be safely parsed for repository allowlist validation"]
    for elem in root.iter():
        tag = elem.tag.split("}", 1)[-1].lower()
        if tag not in {"repository", "pluginrepository"}:
            continue
        for child in elem:
            if child.tag.split("}", 1)[-1].lower() == "url" and child.text:
                err = _check_url(
                    child.text.strip(),
                    source_label="pom.xml",
                    internal_mirror_url=mirror,
                    regulated=regulated,
                )
                if err:
                    errors.append(err)
    return errors


def _validate_java_manifests(ws: Path, *, mirror: str, regulated: bool) -> list[str]:
    errors: list[str] = []
    pom = ws / "pom.xml"
    if pom.is_file():
        errors.extend(_validate_maven_pom(pom, mirror=mirror, regulated=regulated))
    for gradle_name in ("build.gradle", "build.gradle.kts", "settings.gradle", "settings.gradle.kts"):
        gpath = ws / gradle_name
        if not gpath.is_file():
            continue
        if gpath.is_symlink():
            errors.append(f"rejected symlinked {gradle_name} in workspace")
            continue
        text = gpath.read_text(encoding="utf-8", errors="replace")
        for match in _GRADLE_URL_RE.finditer(text):
            err = _check_url(
                match.group(1),
                source_label=gradle_name,
                internal_mirror_url=mirror,
                regulated=regulated,
            )
            if err:
                errors.append(err)
    return errors


def _validate_nuget_config(cfg_path: Path, *, mirror: str, regulated: bool) -> list[str]:
    errors: list[str] = []
    if cfg_path.is_symlink():
        return [f"rejected symlinked {cfg_path.name} in workspace"]
    try:
        root = ET.fromstring(cfg_path.read_text(encoding="utf-8", errors="replace"))
    except Exception:
        return [f"{cfg_path.name} could not be safely parsed for packageSource validation"]
    for elem in root.iter():
        if elem.tag.split("}", 1)[-1].lower() != "add":
            continue
        val = (elem.attrib.get("value") or "").strip()
        if val.lower().startswith(("http://", "https://")):
            err = _check_url(
                val,
                source_label=cfg_path.name,
                internal_mirror_url=mirror,
                regulated=regulated,
            )
            if err:
                errors.append(err)
        elif val:
            errors.append(f"{cfg_path.name}: non-HTTP packageSource rejected: {val[:120]}")
    return errors


def _validate_csharp_manifests(ws: Path, *, mirror: str, regulated: bool) -> list[str]:
    errors: list[str] = []
    for name in ("NuGet.Config", "nuget.config"):
        cfg = ws / name
        if cfg.is_file():
            errors.extend(_validate_nuget_config(cfg, mirror=mirror, regulated=regulated))
    return errors


def _validate_php_manifests(ws: Path, *, mirror: str, regulated: bool) -> list[str]:
    errors: list[str] = []
    composer = ws / "composer.json"
    if not composer.is_file():
        return errors
    if composer.is_symlink():
        return ["rejected symlinked composer.json in workspace"]
    try:
        parsed = json.loads(composer.read_text(encoding="utf-8", errors="replace"))
    except ValueError:
        return ["composer.json is not valid JSON"]
    if not isinstance(parsed, dict):
        return errors
    repos = parsed.get("repositories")
    entries: list[Any] = (
        list(repos.values()) if isinstance(repos, dict) else (repos if isinstance(repos, list) else [])
    )
    for repo in entries:
        if not isinstance(repo, dict):
            continue
        repo_type = str(repo.get("type") or "").strip().lower()
        if repo_type in {"vcs", "git", "path", "artifact", "package"}:
            errors.append(f"composer.json forbids repository type {repo_type!r}")
            continue
        url = str(repo.get("url") or "").strip()
        if url:
            err = _check_url(
                url,
                source_label="composer.json",
                internal_mirror_url=mirror,
                regulated=regulated,
            )
            if err:
                errors.append(err)
    return errors


def _validate_ruby_manifests(ws: Path, *, mirror: str, regulated: bool) -> list[str]:
    errors: list[str] = []
    gemfile = ws / "Gemfile"
    if not gemfile.is_file():
        return errors
    if gemfile.is_symlink():
        return ["rejected symlinked Gemfile in workspace"]
    for raw_line in gemfile.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw_line.split("#", 1)[0].strip()
        if not line:
            continue
        if _RUBY_FORBIDDEN_SPEC_RE.search(line):
            errors.append(f"Gemfile git/path gem spec rejected: {line[:120]}")
        src_match = _RUBY_SOURCE_RE.match(line)
        if src_match:
            err = _check_url(
                src_match.group(1),
                source_label="Gemfile",
                internal_mirror_url=mirror,
                regulated=regulated,
            )
            if err:
                errors.append(err)
    return errors


def validate_ecosystem_manifest_registries(
    ws: Path,
    language: str,
    *,
    internal_mirror_url: str = "",
    regulated: bool = False,
) -> list[str]:
    """Validate registry URLs and VCS/path directives across Go/Rust/Java/C#/PHP/Ruby."""
    lang = str(language or "").strip().lower()
    mirror = str(internal_mirror_url or "").strip()
    if lang == "go":
        return _validate_go_manifests(ws, mirror=mirror, regulated=regulated)
    if lang == "rust":
        return _validate_rust_manifests(ws, mirror=mirror, regulated=regulated)
    if lang in {"java", "kotlin", "scala"}:
        return _validate_java_manifests(ws, mirror=mirror, regulated=regulated)
    if lang in {"csharp", "c#"}:
        return _validate_csharp_manifests(ws, mirror=mirror, regulated=regulated)
    if lang == "php":
        return _validate_php_manifests(ws, mirror=mirror, regulated=regulated)
    if lang == "ruby":
        return _validate_ruby_manifests(ws, mirror=mirror, regulated=regulated)
    return []


def build_ecosystem_mirror_env(
    *,
    language: str,
    mission_cache_dir: Path,
    mirror: str,
) -> dict[str, str]:
    """Build mirror override environment variables for non-Python/JS package managers."""
    if not mirror:
        return {}
    lang = str(language or "").strip().lower()
    if lang == "go":
        return {"GOPROXY": f"{mirror},off", "GOSUMDB": "off"}
    if lang == "rust":
        return {
            "CARGO_REGISTRIES_CRATES_IO_INDEX": mirror,
            "CARGO_NET_GIT_FETCH_WITH_CLI": "false",
        }
    if lang in {"java", "kotlin", "scala"}:
        stage_dir = mission_cache_dir / "_maven_stage"
        stage_dir.mkdir(parents=True, exist_ok=True)
        settings_xml = stage_dir / "settings.xml"
        safe_url = mirror.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        settings_xml.write_text(
            "<settings><mirrors><mirror>"
            "<id>internal-mirror</id><mirrorOf>*</mirrorOf>"
            f"<url>{safe_url}</url>"
            "</mirror></mirrors></settings>\n",
            encoding="utf-8",
        )
        return {"MAVEN_ARGS": f"-s {settings_xml}"}
    if lang in {"csharp", "c#"}:
        stage_dir = mission_cache_dir / "_nuget_stage"
        stage_dir.mkdir(parents=True, exist_ok=True)
        nuget_cfg = stage_dir / "NuGet.Config"
        safe_url = mirror.replace("&", "&amp;").replace('"', "&quot;").replace("<", "&lt;")
        nuget_cfg.write_text(
            "<configuration><packageSources><clear/>"
            f'<add key="internal-mirror" value="{safe_url}" />'
            "</packageSources></configuration>\n",
            encoding="utf-8",
        )
        return {"NUGET_CONFIG_FILE": str(nuget_cfg)}
    if lang == "php":
        return {"COMPOSER_MIRROR_PATH_REPOS": "0", "COMPOSER_HOME": str(mission_cache_dir / "_composer_stage")}
    if lang == "ruby":
        return {"BUNDLE_MIRROR__ALL": mirror}
    return {}

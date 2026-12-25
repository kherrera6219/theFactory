"""Artifact cache lookup, wheel/npm extraction, and sanitized PM execution helpers.

Extracted from ``dependency_provisioner.py``.
"""

from __future__ import annotations

import hashlib
import os
import re
import subprocess
import tempfile
import zipfile
from collections.abc import Callable
from pathlib import Path

from .dependency_provisioner_manifests import (
    _VENDORED_TEST_PACKAGES,
    _validate_package_json_deps,
    _validate_package_lock_deps,
    normalize_package_name,
)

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


def _find_cached_artifact(cache_dir: Path, name: str, ecosystem: str) -> Path | None:
    """Locate a matching cached wheel/tarball/nupkg/jar under *cache_dir*."""
    del ecosystem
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


def _resolve_wheel_member_dest(
    member: zipfile.ZipInfo,
    target_abs: str,
    max_member_bytes: int,
) -> str | None:
    if member.is_dir():
        return None
    unix_mode = (member.external_attr >> 16) & 0o170000
    if unix_mode == 0o120000:
        return None
    if member.file_size > max_member_bytes:
        raise ValueError(
            f"wheel member exceeds {max_member_bytes} byte limit: {member.filename}"
        )
    rel_posix = member.filename.replace("\\", "/").lstrip("/")
    if not rel_posix or ".." in Path(rel_posix).parts:
        return None
    dest_path = os.path.realpath(os.path.join(target_abs, *Path(rel_posix).parts))
    if not dest_path.startswith(target_abs + os.sep):
        return None
    return dest_path


def _extract_wheel_member(
    zf: zipfile.ZipFile,
    member: zipfile.ZipInfo,
    dest_path: str,
    *,
    total_bytes: int,
    max_member_bytes: int,
    max_total_bytes: int,
    chunk_bytes: int,
) -> int:
    Path(dest_path).parent.mkdir(parents=True, exist_ok=True)
    member_bytes = 0
    try:
        with zf.open(member, "r") as src, open(dest_path, "wb") as dst:
            while True:
                chunk = src.read(chunk_bytes)
                if not chunk:
                    break
                member_bytes += len(chunk)
                total_bytes += len(chunk)
                if member_bytes > max_member_bytes:
                    raise ValueError(
                        f"wheel member exceeded {max_member_bytes} bytes during extraction: {member.filename}"
                    )
                if total_bytes > max_total_bytes:
                    raise ValueError(
                        f"total unpacked wheel size exceeded {max_total_bytes} bytes"
                    )
                dst.write(chunk)
    except ValueError:
        try:
            Path(dest_path).unlink(missing_ok=True)
        except OSError:
            pass
        raise
    return total_bytes


def _unpack_python_wheels_impl(
    mission_cache_dir: Path,
    *,
    max_member_bytes: int,
    max_total_bytes: int,
    chunk_bytes: int,
) -> int:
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
                dest_path = _resolve_wheel_member_dest(member, target_abs, max_member_bytes)
                if dest_path is None:
                    continue
                total_bytes = _extract_wheel_member(
                    zf,
                    member,
                    dest_path,
                    total_bytes=total_bytes,
                    max_member_bytes=max_member_bytes,
                    max_total_bytes=max_total_bytes,
                    chunk_bytes=chunk_bytes,
                )
        extracted += 1
    return extracted


def _stage_npm_manifest_files(ws: Path, stage_dir: Path) -> None:
    """Safely copy ``package.json`` / ``package-lock.json`` into *stage_dir*."""
    stage_dir.mkdir(parents=True, exist_ok=True)
    ws_real = os.path.realpath(str(ws))
    for fname in ("package.json", "package-lock.json"):
        src = ws / fname
        if src.is_symlink():
            raise ValueError(f"rejected symlinked npm manifest: {fname}")
        if not src.is_file():
            continue
        src_real = os.path.realpath(str(src))
        if not src_real.startswith(ws_real + os.sep):
            raise ValueError(f"rejected npm manifest escaping workspace: {fname}")
        (stage_dir / fname).write_bytes(src.read_bytes())


def _unpack_npm_packages_impl(
    mission_cache_dir: Path,
    ws: Path,
    warnings: list[str],
    *,
    internal_mirror_url: str = "",
    regulated: bool = False,
    run_command_fn: Callable[..., tuple[int, str, str]] = _run_no_exec_command,
) -> int:
    """Install ``package.json`` deps into ``mission_cache_dir/node_modules`` with zero lifecycle scripts."""
    npm_dir = mission_cache_dir / "npm"
    npm_dir.mkdir(parents=True, exist_ok=True)
    # Copy only package.json / lockfile into a staging subdir inside cache so the
    # source workspace is never mutated.
    stage_dir = mission_cache_dir / "_npm_stage"
    try:
        _stage_npm_manifest_files(ws, stage_dir)
    except ValueError as exc:
        warnings.append(str(exc))
        return 0
    staged_pkg = stage_dir / "package.json"
    if not staged_pkg.is_file():
        return 0
    dep_errors = _validate_package_json_deps(
        staged_pkg,
        internal_mirror_url=internal_mirror_url,
        regulated=regulated,
    )
    staged_lock = stage_dir / "package-lock.json"
    if staged_lock.is_file():
        dep_errors.extend(
            _validate_package_lock_deps(
                staged_lock,
                internal_mirror_url=internal_mirror_url,
                regulated=regulated,
            )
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
    rc, _stdout, stderr = run_command_fn(cmd, cwd=stage_dir, env=clean_env, timeout_s=120.0)
    staged_nm = stage_dir / "node_modules"
    target_nm = mission_cache_dir / "node_modules"
    if rc == 0 and staged_nm.is_dir():
        if target_nm.exists():
            import shutil  # noqa: PLC0415

            shutil.rmtree(target_nm, ignore_errors=True)
        staged_nm.rename(target_nm)
        return 1
    if rc != 0 and stderr.strip():
        warnings.append(f"npm node_modules install exited {rc}: {stderr.strip()[:220]}")
    return 0

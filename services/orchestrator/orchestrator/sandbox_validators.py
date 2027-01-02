"""Pure validation and containment helpers for the hardened Docker sandbox.

Extracted from ``sandbox_exec.py`` so callers and tests can reuse strict image,
runtime, seccomp, path-containment, and compose hardening checks without pulling
in process-execution or HTTP client logic. ``yaml`` is imported lazily inside
:func:`_validate_rqca_compose_file` so ``sandbox_exec`` stays importable when
PyYAML is unavailable (e.g. ``verify_sandbox_images.py``).
"""

from __future__ import annotations

import os
import posixpath
import re
from pathlib import Path, PurePosixPath
from typing import Any

# Hard ceilings. A caller may request less, never more.
MAX_TIMEOUT_SECONDS = 60
MAX_MEMORY_MB = 512
MIN_MEMORY_MB = 64

_ENV_KEY_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")

#: Strict allowlist of OCI runtimes accepted by ``SANDBOX_RUNTIME``.
#: Empty string selects the Docker daemon's default runtime.
ALLOWED_SANDBOX_RUNTIMES: frozenset[str] = frozenset(
    {"", "runc", "runsc", "kata-runtime", "kata"}
)

_TRUTHY_ENV_VALUES: frozenset[str] = frozenset({"1", "true", "yes", "on"})
_FALSY_ENV_VALUES: frozenset[str] = frozenset({"0", "false", "no", "off"})
DEFAULT_SECCOMP_PROFILE_RELPATH = Path("deploy") / "sandbox-seccomp.json"

_SANDBOX_IMAGE_REF_RE = re.compile(
    r"^[a-z0-9][a-z0-9._/-]*(?::[A-Za-z0-9._-]+)?(?:@sha256:[0-9a-f]{64})?$"
)

DEFAULT_ALLOWED_IMAGE_PREFIXES: tuple[str, ...] = (
    "thefactory/sandbox-",
    "thefactory/",
    "python:",
    "node:",
    "golang:",
    "rust:",
    "gcc:",
    "php:",
    "ruby:",
    "eclipse-temurin:",
    "mcr.microsoft.com/dotnet/",
    "haskell:",
    "ocaml/",
    "elixir:",
    "swift:",
    "julia:",
    "rocker/",
    "denoland/",
    "r-base:",
    "gnuoctave/",
    "sbtscala/",
)

_COMPOSE_MEM_RE = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*([bkmg]?)\s*$", re.IGNORECASE)
_FORBIDDEN_HOST_MOUNT_PREFIXES: tuple[str, ...] = (
    "/etc",
    "/proc",
    "/sys",
    "/dev",
    "/var/run",
    "/var/lib/docker",
    "/run",
    "/root",
    "/boot",
    "/usr",
    "/lib",
    "/bin",
    "/sbin",
)
_WINDOWS_DRIVE_PREFIX_RE = re.compile(r"^[A-Za-z]:[/\\]?")
_FORBIDDEN_COMPOSE_SERVICE_KEYS: tuple[str, ...] = (
    "build",
    "extends",
    "volumes_from",
    "extra_hosts",
    "ports",
    "cgroup_parent",
    "cap_add",
    "devices",
)
# Docker interprets memswap_limit=0 (or 0b/0k/0m/0g) as "unset", allowing default
# swap up to 2x mem_limit. Zero swap requires memswap_limit == mem_limit.
_ZERO_SWAP_VALUES: frozenset[str] = frozenset()


def _is_within_real_root(real_candidate: str, real_root: str) -> bool:
    cand_norm = os.path.normcase(real_candidate)
    root_norm = os.path.normcase(real_root)
    return cand_norm == root_norm or cand_norm.startswith(root_norm + os.sep)


def _verify_ancestor_symlinks(
    candidate_str: str,
    root_base: str,
    real_root: str,
    *,
    raw: str,
    root_raw: str,
    label: str,
) -> None:
    cur = os.path.dirname(candidate_str)
    while cur != root_base and cur.startswith(root_base + os.sep):
        if os.path.lexists(cur):
            if not _is_within_real_root(os.path.realpath(cur), real_root):
                raise ValueError(
                    f"{label} {raw!r} resolves outside allowed root {root_raw!r}"
                )
            return
        parent = os.path.dirname(cur)
        if parent == cur:
            return
        cur = parent


def _verify_symlink_containment(
    raw: str,
    root_raw: str,
    *,
    label: str,
    relative: PurePosixPath | None = None,
) -> None:
    root_base = os.path.normpath(os.path.abspath(root_raw.strip()))
    real_root = os.path.realpath(root_base)
    if relative is not None:
        candidate_str = (
            os.path.normpath(os.path.join(root_base, *relative.parts))
            if relative.parts
            else root_base
        )
    else:
        candidate_str = os.path.normpath(os.path.abspath(raw.strip()))
    if candidate_str == root_base:
        return
    if not candidate_str.startswith(root_base + os.sep):
        raise ValueError(
            f"{label} {raw!r} resolves outside allowed root {root_raw!r}"
        )
    if os.path.lexists(candidate_str):
        if not _is_within_real_root(os.path.realpath(candidate_str), real_root):
            raise ValueError(
                f"{label} {raw!r} resolves outside allowed root {root_raw!r}"
            )
        return
    _verify_ancestor_symlinks(
        candidate_str,
        root_base,
        real_root,
        raw=raw,
        root_raw=root_raw,
        label=label,
    )


def _normalize_and_contain(
    raw_path: str | Path,
    root_path: str | Path,
    *,
    label: str = "path",
) -> PurePosixPath:
    """Validate *raw_path* stays strictly within *root_path* without traversal.

    Rejects control characters, ``..`` segments, paths outside *root_path*
    after ``posixpath.normpath``, and symlink escapes when both paths exist on
    the local filesystem. Returns the normalized path relative to *root_path*.
    """
    raw = str(raw_path)
    root_raw = str(root_path)
    if any(ch in raw for ch in ("\x00", "\r", "\n")):
        raise ValueError(f"Disallowed control character in {label}: {raw!r}")
    if any(ch in root_raw for ch in ("\x00", "\r", "\n")):
        raise ValueError(f"Disallowed control character in {label} root: {root_raw!r}")
    raw_posix = raw.replace("\\", "/").strip()
    root_posix = root_raw.replace("\\", "/").strip()
    if not raw_posix or not root_posix:
        raise ValueError(f"{label} and root must not be empty")
    if ".." in raw_posix.split("/"):
        raise ValueError(f"{label} contains disallowed '..' traversal: {raw!r}")
    root_p = PurePosixPath(posixpath.normpath(root_posix))
    path_p = PurePosixPath(posixpath.normpath(raw_posix))
    try:
        relative = path_p.relative_to(root_p)
    except ValueError as exc:
        raise ValueError(f"{label} {raw!r} is outside allowed root {root_raw!r}") from exc
    _verify_symlink_containment(raw, root_raw, label=label, relative=relative)
    return relative


def clamp_timeout(value: int | None, default: int = 30) -> int:
    """Clamp a requested timeout into the permitted range."""
    try:
        candidate = int(value) if value is not None else default
    except (TypeError, ValueError):
        candidate = default
    return max(1, min(candidate, MAX_TIMEOUT_SECONDS))


def clamp_memory_mb(value: int | None, default: int = 256) -> int:
    """Clamp a requested memory limit into the permitted range."""
    try:
        candidate = int(value) if value is not None else default
    except (TypeError, ValueError):
        candidate = default
    return max(MIN_MEMORY_MB, min(candidate, MAX_MEMORY_MB))


def _allowed_sandbox_image_prefixes() -> tuple[str, ...]:
    extra_raw = os.getenv("SANDBOX_ALLOWED_IMAGE_PREFIXES", "").strip()
    if not extra_raw:
        return DEFAULT_ALLOWED_IMAGE_PREFIXES
    extras = tuple(p.strip() for p in extra_raw.split(",") if p.strip())
    return DEFAULT_ALLOWED_IMAGE_PREFIXES + extras


def validate_sandbox_base_image(image: str) -> str:
    """Validate a sandbox container image reference against syntax and prefix allowlists."""
    raw = str(image)
    if any(ch in raw for ch in ("\x00", "\n", "\r", " ", "\t")):
        raise ValueError(f"Disallowed whitespace or control character in sandbox image: {image!r}")
    cleaned = raw.strip()
    if not cleaned:
        raise ValueError("Sandbox base image must not be empty")
    if cleaned.startswith("-"):
        raise ValueError(f"Sandbox base image must not start with '-': {image!r}")
    if ".." in cleaned or "//" in cleaned:
        raise ValueError(f"Disallowed path sequence in sandbox base image: {image!r}")
    if not _SANDBOX_IMAGE_REF_RE.fullmatch(cleaned):
        raise ValueError(f"Invalid sandbox base image reference: {image!r}")
    allowed_prefixes = _allowed_sandbox_image_prefixes()
    if not any(cleaned.startswith(prefix) for prefix in allowed_prefixes):
        raise ValueError(f"Disallowed sandbox base image prefix: {image!r}")
    return cleaned


def validate_docker_bin(docker_bin: str) -> str:
    """Restrict container runtime executable to an allow-listed binary name."""
    bin_key = Path(str(docker_bin)).name.lower()
    safe_bin_map = {"docker": "docker", "docker.exe": "docker.exe", "podman": "podman"}
    safe_bin = safe_bin_map.get(bin_key)
    if safe_bin is None:
        raise ValueError(f"Disallowed container runtime binary: {docker_bin!r}")
    return safe_bin


def default_seccomp_profile_path() -> Path:
    """Return the default repository path for ``deploy/sandbox-seccomp.json``."""
    for parent in Path(__file__).resolve().parents:
        candidate = parent / DEFAULT_SECCOMP_PROFILE_RELPATH
        if candidate.is_file():
            return candidate
    return Path.cwd() / DEFAULT_SECCOMP_PROFILE_RELPATH


def validate_sandbox_runtime(runtime: str | None) -> str:
    """Validate an OCI runtime name against :data:`ALLOWED_SANDBOX_RUNTIMES`."""
    if runtime is None:
        return ""
    raw = str(runtime)
    if any(ch in raw for ch in ("\x00", "\n", "\r")):
        raise ValueError(f"Disallowed control character in sandbox runtime: {runtime!r}")
    cleaned = raw.strip()
    if cleaned not in ALLOWED_SANDBOX_RUNTIMES:
        raise ValueError(f"Disallowed sandbox runtime: {runtime!r}")
    return cleaned


def configured_sandbox_runtime() -> str:
    """Return the validated runtime configured via ``SANDBOX_RUNTIME``."""
    return validate_sandbox_runtime(os.getenv("SANDBOX_RUNTIME", ""))


def validate_seccomp_profile(profile_path: str | Path) -> str:
    """Validate that *profile_path* resolves to an existing ``.json`` file."""
    raw = str(profile_path)
    if any(ch in raw for ch in ("\x00", "\n", "\r")):
        raise ValueError(
            f"Disallowed control character in seccomp profile path: {profile_path!r}"
        )
    cleaned = raw.strip()
    if not cleaned:
        raise ValueError("Seccomp profile path must not be empty")
    if cleaned.lower() == "unconfined":
        raise ValueError("Disallowed seccomp profile: 'unconfined' is forbidden")
    resolved = Path(cleaned).expanduser().resolve()
    if resolved.suffix.lower() != ".json":
        raise ValueError(f"Seccomp profile must be a .json file: {profile_path!r}")
    if not resolved.is_file():
        raise ValueError(f"Seccomp profile file does not exist: {profile_path!r}")
    return str(resolved)


def _is_strict_sandbox_environment() -> bool:
    env = os.getenv("ENVIRONMENT", "").strip().lower()
    return env in {"production", "prod", "staging"}


def configured_seccomp_profile() -> str | None:
    """Return the validated seccomp profile path unless explicitly opted out.

    Honors ``SANDBOX_SECCOMP_ENABLED`` and ``SANDBOX_SECCOMP_PROFILE``:
    - In production/staging (``ENVIRONMENT=production|prod|staging``), fails
      closed if seccomp is disabled or the profile file is missing.
    - In development, explicit falsy ``SANDBOX_SECCOMP_ENABLED`` disables custom seccomp.
    - Non-empty ``SANDBOX_SECCOMP_PROFILE`` validates and enables that file.
    - Truthy ``SANDBOX_SECCOMP_ENABLED`` without a custom path requires and
      validates ``deploy/sandbox-seccomp.json`` (fail-closed if missing).
    - Unset ``SANDBOX_SECCOMP_ENABLED`` defaults to ``deploy/sandbox-seccomp.json``
      when the bundled profile exists (and fails closed in prod/staging if absent).
    """
    is_strict = _is_strict_sandbox_environment()
    enabled_raw = os.getenv("SANDBOX_SECCOMP_ENABLED", "").strip().lower()
    if enabled_raw in _FALSY_ENV_VALUES:
        if is_strict:
            raise ValueError(
                "SANDBOX_SECCOMP_ENABLED cannot be disabled in production/staging"
            )
        return None
    profile_raw = os.getenv("SANDBOX_SECCOMP_PROFILE", "").strip()
    if profile_raw:
        return validate_seccomp_profile(profile_raw)
    default_profile = default_seccomp_profile_path()
    if enabled_raw in _TRUTHY_ENV_VALUES or is_strict:
        return validate_seccomp_profile(default_profile)
    if default_profile.is_file():
        return validate_seccomp_profile(default_profile)
    return None


def _parse_mem_limit_mb(value: Any) -> float | None:
    match = _COMPOSE_MEM_RE.fullmatch(str(value or ""))
    if not match:
        return None
    amount = float(match.group(1))
    unit = match.group(2).lower()
    if unit == "g":
        return amount * 1024.0
    if unit == "m":
        return amount
    if unit == "k":
        return amount / 1024.0
    return amount / (1024.0 * 1024.0)


def _validate_compose_forbidden_keys(svc_name: str, svc: dict[str, Any]) -> None:
    for key in _FORBIDDEN_COMPOSE_SERVICE_KEYS:
        if svc.get(key):
            raise ValueError(f"compose service {svc_name!r} forbids {key}")
    for swap_key in ("mem_swap_limit", "memswap_limit"):
        swap_val = svc.get(swap_key)
        if swap_val is None:
            continue
        limit_mb = _parse_mem_limit_mb(svc.get("mem_limit"))
        no_swap = swap_key == "memswap_limit" and limit_mb is not None and limit_mb > 0
        if no_swap and _parse_mem_limit_mb(swap_val) == limit_mb:
            continue
        raise ValueError(
            f"compose service {svc_name!r} forbids {swap_key}: {swap_val!r} "
            "(must equal mem_limit to disable swap)"
        )


def _validate_compose_isolation(svc_name: str, svc: dict[str, Any]) -> None:
    if svc.get("privileged") is True:
        raise ValueError(f"compose service {svc_name!r} forbids privileged: true")
    for ns_key in ("pid", "ipc", "uts", "userns_mode"):
        if str(svc.get(ns_key) or "").strip().lower() == "host":
            raise ValueError(f"compose service {svc_name!r} forbids {ns_key}: host")
    _validate_compose_forbidden_keys(svc_name, svc)
    net_mode = str(svc.get("network_mode") or "").strip().lower()
    if net_mode == "host":
        raise ValueError(f"compose service {svc_name!r} forbids network_mode: host")
    if net_mode:
        raise ValueError(f"compose service {svc_name!r} forbids custom network_mode {net_mode!r}")


def _validate_compose_security_opts(svc_name: str, svc: dict[str, Any]) -> None:
    if svc.get("read_only") is not True:
        raise ValueError(f"compose service {svc_name!r} must set read_only: true")
    if str(svc.get("user") or "").strip() != "65534:65534":
        raise ValueError(f"compose service {svc_name!r} must set user: '65534:65534'")
    cap_drop = svc.get("cap_drop")
    if not isinstance(cap_drop, list) or not any(
        str(item).strip().upper() == "ALL" for item in cap_drop
    ):
        raise ValueError(f"compose service {svc_name!r} must set cap_drop: ['ALL']")
    sec_opts = svc.get("security_opt")
    if not isinstance(sec_opts, list) or not any(
        str(item).strip().lower() == "no-new-privileges:true" for item in sec_opts
    ):
        raise ValueError(
            f"compose service {svc_name!r} must set security_opt: ['no-new-privileges:true']"
        )


def _validate_compose_resources(svc_name: str, svc: dict[str, Any]) -> None:
    pids_raw = svc.get("pids_limit")
    if isinstance(pids_raw, bool) or not isinstance(pids_raw, int) or not (1 <= pids_raw <= 256):
        raise ValueError(
            f"compose service {svc_name!r} must set pids_limit between 1 and 256"
        )
    mem_mb = _parse_mem_limit_mb(svc.get("mem_limit"))
    if mem_mb is None or mem_mb <= 0 or mem_mb > float(MAX_MEMORY_MB):
        raise ValueError(
            f"compose service {svc_name!r} must set mem_limit <= {MAX_MEMORY_MB}m"
        )
    raw_cpus = svc.get("cpus")
    if raw_cpus is None:
        raise ValueError(f"compose service {svc_name!r} must set numeric cpus limit")
    try:
        cpus_val = float(raw_cpus)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"compose service {svc_name!r} must set numeric cpus limit") from exc
    if not (0.0 < cpus_val <= 2.0):
        raise ValueError(f"compose service {svc_name!r} must set cpus between 0 and 2.0")


def _validate_compose_tmpfs(svc_name: str, svc: dict[str, Any]) -> None:
    tmpfs = svc.get("tmpfs")
    if not isinstance(tmpfs, list):
        raise ValueError(f"compose service {svc_name!r} must set tmpfs for /tmp")
    allowed_opts = {"size=64m", "mode=1777"}
    for entry in tmpfs:
        entry_str = str(entry).strip().lower()
        if not entry_str.startswith("/tmp:"):  # nosec B108 -- validating container tmpfs spec, not host temp path
            continue
        opts = {part.strip() for part in entry_str[5:].split(",") if part.strip()}
        if allowed_opts.issubset(opts) and opts.issubset(allowed_opts | {"exec", "noexec"}):
            return
    raise ValueError(f"compose service {svc_name!r} must mount /tmp:size=64m,mode=1777[,exec]")


_ALLOWED_RO_BIND_TARGETS: frozenset[str] = frozenset({"/workspace", "/deps"})


def _extract_workspace_ro_source(svc_name: str, vol: Any) -> str:
    if isinstance(vol, dict):
        vol_type = str(vol.get("type") or "").strip().lower()
        if vol_type and vol_type != "bind":
            raise ValueError(
                f"compose service {svc_name!r} forbids non-bind volume type {vol_type!r}"
            )
        source = str(vol.get("source") or "").strip()
        target = str(vol.get("target") or "").strip()
        if target not in _ALLOWED_RO_BIND_TARGETS or not bool(vol.get("read_only")):
            raise ValueError(
                f"compose service {svc_name!r} forbids non-workspace or rw mount {vol!r}"
            )
        return source
    vol_str = str(vol).strip()
    for suffix in (":/workspace:ro", ":/deps:ro"):
        if vol_str.endswith(suffix):
            return vol_str[: -len(suffix)]
    raise ValueError(
        f"compose service {svc_name!r} forbids non-workspace or rw mount {vol_str!r}"
    )


def _validate_volume_source(svc_name: str, source: str) -> None:
    if not source:
        raise ValueError(f"compose service {svc_name!r} volume source must not be empty")
    if _WINDOWS_DRIVE_PREFIX_RE.match(source):
        raise ValueError(
            f"compose service {svc_name!r} forbids Windows drive path mount: {source!r}"
        )
    src_posix = source.replace("\\", "/")
    if ".." in src_posix.split("/"):
        raise ValueError(
            f"compose service {svc_name!r} volume source contains invalid traversal: {source!r}"
        )
    if not src_posix.startswith("/"):
        raise ValueError(
            f"compose service {svc_name!r} forbids named or relative volume source: {source!r}"
        )
    norm_src = posixpath.normpath(src_posix)
    if norm_src == "/" or any(
        norm_src == prefix or norm_src.startswith(prefix + "/")
        for prefix in _FORBIDDEN_HOST_MOUNT_PREFIXES
    ):
        raise ValueError(
            f"compose service {svc_name!r} forbids host bind mount from {source!r}"
        )


def _validate_compose_volumes(svc_name: str, svc: dict[str, Any]) -> None:
    volumes = svc.get("volumes") or []
    if not isinstance(volumes, list):
        raise ValueError(f"compose service {svc_name!r} volumes must be a list")
    for vol in volumes:
        _validate_volume_source(svc_name, _extract_workspace_ro_source(svc_name, vol))


def _validate_compose_networks(parsed: dict[str, Any]) -> None:
    top_networks = parsed.get("networks")
    if top_networks is None:
        return
    if not isinstance(top_networks, dict):
        raise ValueError("compose networks must be a YAML mapping")
    for net_name, net_cfg in top_networks.items():
        if not isinstance(net_cfg, dict):
            raise ValueError(
                f"compose network {net_name!r} must be a mapping with internal: true"
            )
        if net_cfg.get("external"):
            raise ValueError(f"compose network {net_name!r} forbids external networks")
        if net_cfg.get("internal") is not True:
            raise ValueError(f"compose network {net_name!r} must set internal: true")


def _validate_rqca_compose_service(svc_name: str, svc: Any) -> None:
    """Validate hardening parity for a single RQCA compose service entry."""
    if not isinstance(svc, dict):
        raise ValueError(f"compose service {svc_name!r} must be a mapping")
    validate_sandbox_base_image(str(svc.get("image") or ""))
    _validate_compose_isolation(svc_name, svc)
    _validate_compose_security_opts(svc_name, svc)
    _validate_compose_resources(svc_name, svc)
    _validate_compose_tmpfs(svc_name, svc)
    _validate_compose_volumes(svc_name, svc)


def _validate_rqca_compose_file(compose_path: str | Path) -> None:
    """Enforce single-container hardening parity on RQCA compose manifests."""
    import yaml  # noqa: PLC0415 - lazy so sandbox_exec imports without PyYAML

    raw_text = Path(compose_path).read_text(encoding="utf-8")
    parsed = yaml.safe_load(raw_text)
    if not isinstance(parsed, dict):
        raise ValueError("compose manifest must be a YAML mapping")
    _validate_compose_networks(parsed)
    services = parsed.get("services")
    if not isinstance(services, dict) or not services:
        raise ValueError("compose manifest must define at least one service")
    for svc_name, svc in services.items():
        _validate_rqca_compose_service(svc_name, svc)

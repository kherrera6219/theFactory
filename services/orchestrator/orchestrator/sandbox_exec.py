"""Shared hardened Docker sandbox for executing untrusted generated code.

Extracted from ``rqca_agent._execute_in_sandbox`` by UPG-50 so that RQCA runtime
QC and behavioural equivalence verification run through **one** invocation with
**one** set of security flags.

Why this module exists rather than a second executor: the upgrade plan's risk
table rates "sandbox execution runs untrusted generated code" as the highest
impact risk in the whole programme, and names a second, less-hardened execution
path as the most likely way that risk is realised. Anything that needs to run
generated code calls :func:`run_in_sandbox`; nothing else builds a ``docker run``
command line.

**Do not relax any flag in :data:`SANDBOX_SECURITY_FLAGS`.** Each one is load
bearing:

``--network=none``
    Generated code cannot exfiltrate the workspace, reach internal services, or
    pull further payloads.
``--read-only`` + ``--volume=…:ro``
    The container filesystem and the mounted workspace are immutable, so a
    sample cannot rewrite the artifact it is being judged against.
``--tmpfs=/tmp:size=64m,mode=1777,exec``
    The one writable location, capped and discarded with the container.

    ``exec`` is required, not a relaxation. Docker mounts tmpfs ``noexec`` by
    default, and a compiled language has to put its binary *somewhere* writable
    and then run it: with ``/workspace`` read-only and ``/tmp`` noexec there is
    no such place, so every C/C++/Rust run failed — first at link time
    (``cannot open output file /workspace/a.out: Read-only file system``,
    because the compile commands targeted the read-only mount) and then at exec
    time (``/tmp/a.out: Permission denied``). Both were verified by hand against
    ``gcc:13-bookworm`` and ``rust:1.78-slim-bookworm``.

    What ``exec`` costs is close to nothing here. The sample already executes
    arbitrary code by construction — that is the entire purpose of the sandbox —
    so denying execution from tmpfs does not remove a capability an attacker
    lacks, it only removes the ability to compile. Every property the other
    flags provide is untouched: no network, no capabilities, no privilege
    escalation, read-only rootfs, and above all the workspace stays ``:ro``, so
    the sample still cannot rewrite the artifact it is being judged against.
``--cap-drop=ALL`` + ``--security-opt=no-new-privileges:true``
    No Linux capabilities, and no regaining them via setuid binaries.
``--memory`` / ``--memory-swap=0`` / ``--cpus=1``
    Bounded blast radius for a runaway or deliberately hostile sample; disabling
    swap prevents trading memory pressure for unbounded disk use.

Treat every input as hostile: equivalence vectors and generated artifacts are
both attacker-influenced in the threat model this sandbox exists for.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import urllib.error
import urllib.request
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from .sandbox_paths import make_workspace_readable

LOGGER = logging.getLogger(__name__)

# --- Sibling-container workspace addressing --------------------------------
#
# The orchestrator runs `docker run` against the host daemon via a mounted
# socket, so the sandbox is a *sibling* container, not a child. The daemon
# resolves `--volume` source paths on the HOST, not inside the orchestrator --
# so passing a path from the orchestrator's own filesystem (a plain
# `tempfile.TemporaryDirectory()`) silently mounts an empty directory that the
# daemon helpfully creates. The compile step then fails with "no such file", and
# with RQCA_ENFORCEMENT_ENABLED that blocks the mission.
#
# The fix is a shared directory reachable from both sides: bind-mount a host
# directory into the orchestrator at SANDBOX_WORKSPACE_ROOT, create workspaces
# under it, and translate the path back to its host form when building the
# `--volume` argument. Both must be set for translation to happen; with either
# missing the path is passed through unchanged, which is correct for a local
# (non-containerised) orchestrator whose paths the daemon already shares.
_WORKSPACE_ROOT = os.getenv("SANDBOX_WORKSPACE_ROOT", "").strip()
_WORKSPACE_HOST_ROOT = os.getenv("SANDBOX_WORKSPACE_HOST_ROOT", "").strip()


def workspace_root() -> str | None:
    """Directory that sandbox workspaces must be created in.

    Returns ``None`` when unconfigured, which is exactly what
    ``tempfile.TemporaryDirectory(dir=...)`` wants in order to fall back to the
    system temp directory.
    """
    return _WORKSPACE_ROOT or None


def daemon_workspace_path(workspace_dir: str | Path) -> str:
    """Translate a path in this container to the path the Docker daemon sees.

    A no-op unless both roots are configured, or when ``workspace_dir`` lies
    outside the shared root -- in that case there is no correct translation, so
    the original path is returned rather than a fabricated one.
    """
    raw = str(workspace_dir)
    if not _WORKSPACE_ROOT or not _WORKSPACE_HOST_ROOT:
        return raw
    try:
        relative = PurePosixPath(raw.replace("\\", "/")).relative_to(
            PurePosixPath(_WORKSPACE_ROOT.replace("\\", "/"))
        )
    except ValueError:
        LOGGER.warning(
            "sandbox workspace %s is outside SANDBOX_WORKSPACE_ROOT; "
            "the daemon may not be able to resolve it",
            raw,
        )
        return raw
    host_root = _WORKSPACE_HOST_ROOT.replace("\\", "/").rstrip("/")
    return f"{host_root}/{relative.as_posix()}" if relative.parts else host_root


_ENV_KEY_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def daemon_deps_path(deps_dir: str | Path) -> str:
    """Translate a provisioned dependency cache path for the host Docker daemon."""
    raw = str(deps_dir)
    deps_root = os.getenv("SANDBOX_DEPS_ROOT", "").strip()
    deps_host_root = os.getenv("SANDBOX_DEPS_HOST_ROOT", "").strip()
    if not deps_root or not deps_host_root:
        return raw
    try:
        relative = PurePosixPath(raw.replace("\\", "/")).relative_to(
            PurePosixPath(deps_root.replace("\\", "/"))
        )
    except ValueError:
        return raw
    host_root = deps_host_root.replace("\\", "/").rstrip("/")
    return f"{host_root}/{relative.as_posix()}" if relative.parts else host_root

# Hard ceilings. A caller may request less, never more.
MAX_TIMEOUT_SECONDS = 60
MAX_MEMORY_MB = 512
MIN_MEMORY_MB = 64

# Grace added to the wall-clock wait so Docker itself can start and tear down
# before we treat the run as hung.
_PROCESS_GRACE_SECONDS = 5.0

# The single source of truth for sandbox hardening. Both RQCA and equivalence
# execution build their command line from this list.
SANDBOX_SECURITY_FLAGS: tuple[str, ...] = (
    "--user=65534:65534",
    "--pids-limit=256",
    "--ulimit=nofile=1024:2048",
    "--ulimit=nproc=512:512",
    "--network=none",
    "--memory-swap=0",
    "--cpus=1",
    "--read-only",
    # `exec` is load bearing for compiled languages -- see the module docstring.
    "--tmpfs=/tmp:size=64m,mode=1777,exec",
    "--security-opt=no-new-privileges:true",
    "--cap-drop=ALL",
)

#: Strict allowlist of OCI runtimes accepted by ``SANDBOX_RUNTIME``.
#: Empty string selects the Docker daemon's default runtime.
ALLOWED_SANDBOX_RUNTIMES: frozenset[str] = frozenset(
    {"", "runc", "runsc", "kata-runtime", "kata"}
)

_TRUTHY_ENV_VALUES: frozenset[str] = frozenset({"1", "true", "yes", "on"})
_FALSY_ENV_VALUES: frozenset[str] = frozenset({"0", "false", "no", "off"})
DEFAULT_SECCOMP_PROFILE_RELPATH = Path("deploy") / "sandbox-seccomp.json"

#: The one writable, executable location inside the sandbox. Compiled languages
#: must place build output here: ``/workspace`` is mounted read-only on purpose.
#:
#: nosec B108 -- this is not a host temp path. It names the tmpfs mounted inside
#: a throwaway, single-use container (see SANDBOX_SECURITY_FLAGS): no other
#: process shares that namespace, nothing persists past the run, and the
#: predictable-path/symlink attack B108 guards against has no attacker to
#: mount it. Making it unpredictable would also break the compile commands,
#: which must name the directory they build into.
SANDBOX_BUILD_DIR = "/tmp"  # nosec B108


@dataclass(frozen=True, slots=True)
class SandboxResult:
    """Outcome of one sandboxed execution.

    ``timed_out`` is distinct from a non-zero ``exit_code``: a timeout means the
    sample never produced a verdict, which callers must not report as a
    behavioural failure of the code under test.
    """

    exit_code: int
    stdout: str
    stderr: str
    timed_out: bool
    timeout_seconds: int
    memory_limit_mb: int
    base_image: str
    #: Set when the *harness* failed -- the image could not be obtained, or the
    #: remote runner could not be reached -- so the artifact never ran. Only
    #: code outside the container sets it (an artifact cannot spoof it by
    #: printing Docker's error text and exiting 125). Callers must report these
    #: as "not verified", never as a defect in the artifact.
    infrastructure_error: str | None = None
    duration_ms: float = 0.0
    #: True when *base_image* was already verified in the local image-tag
    #: cache (``_PRESENT_IMAGES``); every call still spawns an ephemeral
    #: ``docker run --rm`` container.
    warm_pool_hit: bool = False

    @property
    def succeeded(self) -> bool:
        return not self.timed_out and self.exit_code == 0 and not self.infrastructure_error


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


def configured_seccomp_profile() -> str | None:
    """Return the validated seccomp profile path when opted in via env vars.

    Honors ``SANDBOX_SECCOMP_ENABLED`` and ``SANDBOX_SECCOMP_PROFILE``:
    - Explicit falsy ``SANDBOX_SECCOMP_ENABLED`` disables custom seccomp.
    - Non-empty ``SANDBOX_SECCOMP_PROFILE`` validates and enables that file.
    - Truthy ``SANDBOX_SECCOMP_ENABLED`` without a custom path defaults to
      ``deploy/sandbox-seccomp.json``.
    """
    enabled_raw = os.getenv("SANDBOX_SECCOMP_ENABLED", "").strip().lower()
    if enabled_raw in _FALSY_ENV_VALUES:
        return None
    profile_raw = os.getenv("SANDBOX_SECCOMP_PROFILE", "").strip()
    if profile_raw:
        return validate_seccomp_profile(profile_raw)
    if enabled_raw in _TRUTHY_ENV_VALUES:
        return validate_seccomp_profile(default_seccomp_profile_path())
    return None


def build_sandbox_args(
    *,
    docker_bin: str,
    workspace_dir: str | Path,
    base_image: str,
    command: str,
    timeout_seconds: int,
    memory_mb: int,
    container_name: str | None = None,
    deps_dir: str | Path | None = None,
    env_vars: Mapping[str, str] | None = None,
    runtime: str | None = None,
    seccomp_profile: str | Path | None = None,
) -> list[str]:
    """Return the full ``docker run`` argv for a hardened sandbox execution.

    Exposed separately from :func:`run_in_sandbox` so tests can assert the
    security flags are present without needing a Docker daemon — a regression
    that silently dropped ``--network=none`` would otherwise only be caught by
    someone reading the diff.
    """
    safe_bin = validate_docker_bin(docker_bin)
    safe_runtime = (
        configured_sandbox_runtime()
        if runtime is None
        else validate_sandbox_runtime(runtime)
    )
    if seccomp_profile is None:
        safe_seccomp = configured_seccomp_profile()
    elif str(seccomp_profile).strip():
        safe_seccomp = validate_seccomp_profile(seccomp_profile)
    else:
        safe_seccomp = None
    args = [
        safe_bin,
        "run",
        "--rm",
        *SANDBOX_SECURITY_FLAGS,
    ]
    if safe_runtime:
        args.append(f"--runtime={safe_runtime}")
    if safe_seccomp:
        args.append(f"--security-opt=seccomp={safe_seccomp}")
    if container_name:
        args.append(f"--name={container_name}")
    args.extend(
        [
            f"--memory={clamp_memory_mb(memory_mb)}m",
            "--workdir=/workspace",
            # Translated, not raw: the daemon resolves this on the host. See
            # daemon_workspace_path.
            f"--volume={daemon_workspace_path(workspace_dir)}:/workspace:ro",
        ]
    )
    if deps_dir is not None and str(deps_dir).strip():
        # Provisioned dependencies are always read-only inside the offline sandbox.
        args.append(f"--volume={daemon_deps_path(deps_dir)}:/deps:ro")
    for env_key, env_val in (env_vars or {}).items():
        clean_key = str(env_key).strip()
        if _ENV_KEY_RE.fullmatch(clean_key):
            args.append(f"--env={clean_key}={env_val}")
    args.extend(
        [
            # Run the command under a plain shell regardless of what the image
            # declares. Without this, an image with its own ENTRYPOINT wraps our
            # command in it: ocaml/opam prefixes `opam exec --`, which tries to
            # write a log into a read-only home and dies before our command runs,
            # and sbtscala launches sbt. Normalising here means one language config
            # cannot behave differently from another because of an image's default.
            "--entrypoint=sh",
            str(base_image),
            "-c",
            command,
        ]
    )
    return args


def _make_workspace_readable(workspace_dir: str | Path) -> None:
    """Let the sandbox read the workspace despite ``--cap-drop=ALL``.

    ``tempfile.TemporaryDirectory`` creates 0700 directories owned by the
    orchestrator's service user. Normally the sandbox's root user would read
    them anyway via CAP_DAC_OVERRIDE -- but dropping *all* capabilities takes
    that away, so root becomes subject to the ordinary permission bits and the
    compiler reports ``main.c: Permission denied``, which reads like a bug in
    the generated code rather than a mount-permission problem.

    Widening these bits grants nothing: the mount is read-only, and the contents
    are the artifact we are deliberately handing to the sandbox to execute.
    Failures are logged rather than raised -- on some bind-mount backends chmod
    is a no-op, and the run should proceed and fail on its own merits.

    The chmod/rglob walk itself is delegated to sandbox_paths, which refuses any
    directory that does not resolve under an allowed root and skips entries that
    escape it via symlink. Without that containment a caller-supplied path could
    have this relax permissions anywhere the service user can write (CodeQL
    522/523).
    """
    make_workspace_readable(workspace_dir, workspace_root=_WORKSPACE_ROOT)


def sandbox_executor_url() -> str:
    """Remote executor base URL, or empty when this process runs docker locally.

    Read at call time so tests and compose env changes are honored after import.
    The runner must set ``SANDBOX_RUNNER_MODE=true`` so it cannot loop to itself.
    Only http(s) URLs are accepted.
    """
    runner_mode = os.getenv("SANDBOX_RUNNER_MODE", "").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }
    if runner_mode:
        return ""
    raw = os.getenv("SANDBOX_EXECUTOR_URL", "").strip().rstrip("/")
    if raw.startswith("https://") or raw.startswith("http://"):
        return raw
    return ""


def _sandbox_auth_header() -> str:
    key = os.getenv("INTERNAL_SERVICE_API_KEY", "").strip()
    return f"Bearer {key}" if key else ""


def result_from_payload(payload: dict[str, object], *, fallback_image: str, timeout: int, memory: int) -> SandboxResult:
    return SandboxResult(
        exit_code=int(payload.get("exit_code") or 0),
        stdout=str(payload.get("stdout") or ""),
        stderr=str(payload.get("stderr") or ""),
        timed_out=bool(payload.get("timed_out")),
        timeout_seconds=int(payload.get("timeout_seconds") or timeout),
        memory_limit_mb=int(payload.get("memory_limit_mb") or memory),
        base_image=str(payload.get("base_image") or fallback_image),
        infrastructure_error=(
            str(payload["infrastructure_error"]) if payload.get("infrastructure_error") else None
        ),
        duration_ms=float(payload.get("duration_ms") or 0.0),
        warm_pool_hit=bool(payload.get("warm_pool_hit")),
    )


async def run_in_sandbox_remote(
    *,
    executor_url: str,
    workspace_dir: str | Path,
    base_image: str,
    command: str,
    timeout_seconds: int = 30,
    memory_mb: int = 256,
    docker_bin: str = "docker",
    deps_dir: str | Path | None = None,
    env_vars: Mapping[str, str] | None = None,
    runtime: str | None = None,
) -> SandboxResult:
    """POST a sandbox job to the privileged runner. No local docker.sock."""
    timeout = clamp_timeout(timeout_seconds)
    memory = clamp_memory_mb(memory_mb)
    safe_runtime = (
        configured_sandbox_runtime()
        if runtime is None
        else validate_sandbox_runtime(runtime)
    )
    payload_dict: dict[str, object] = {
        "workspace_dir": str(workspace_dir),
        "base_image": str(base_image),
        "command": str(command),
        "timeout_seconds": timeout,
        "memory_mb": memory,
        "docker_bin": str(docker_bin or "docker"),
    }
    if deps_dir is not None and str(deps_dir).strip():
        payload_dict["deps_dir"] = str(deps_dir)
    if env_vars:
        payload_dict["env_vars"] = {str(k): str(v) for k, v in env_vars.items()}
    if safe_runtime:
        payload_dict["runtime"] = safe_runtime
    body = json.dumps(payload_dict).encode("utf-8")
    request = urllib.request.Request(
        f"{executor_url.rstrip('/')}/internal/sandbox/execute",
        data=body,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Authorization": _sandbox_auth_header(),
        },
    )
    http_timeout = float(timeout) + _PROCESS_GRACE_SECONDS + 5.0

    def _post() -> SandboxResult:
        try:
            with urllib.request.urlopen(request, timeout=http_timeout) as response:  # nosec B310
                payload = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            LOGGER.warning("sandbox executor HTTP %s: %s", exc.code, detail[:300])
            return SandboxResult(
                exit_code=-1,
                stdout="",
                stderr=f"sandbox executor HTTP {exc.code}: {detail[:300]}",
                infrastructure_error=f"sandbox executor HTTP {exc.code}",
                timed_out=False,
                timeout_seconds=timeout,
                memory_limit_mb=memory,
                base_image=str(base_image),
            )
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError) as exc:
            LOGGER.warning("sandbox executor unreachable: %s", exc)
            return SandboxResult(
                exit_code=-1,
                stdout="",
                stderr=f"sandbox executor unreachable: {exc}",
                infrastructure_error=f"sandbox executor unreachable: {type(exc).__name__}",
                timed_out=False,
                timeout_seconds=timeout,
                memory_limit_mb=memory,
                base_image=str(base_image),
            )
        if not isinstance(payload, dict):
            return SandboxResult(
                exit_code=-1,
                stdout="",
                stderr="sandbox executor returned a non-object payload",
                infrastructure_error="sandbox executor returned a non-object payload",
                timed_out=False,
                timeout_seconds=timeout,
                memory_limit_mb=memory,
                base_image=str(base_image),
            )
        return result_from_payload(
            payload,
            fallback_image=str(base_image),
            timeout=timeout,
            memory=memory,
        )

    return await asyncio.to_thread(_post)


#: Images confirmed present on this daemon. An image, once present, stays
#: present for the life of the process; re-checking every run is waste.
_PRESENT_IMAGES: set[str] = set()
_IMAGE_PULL_TIMEOUT_SECONDS = float(os.getenv("SANDBOX_IMAGE_PULL_TIMEOUT_SECONDS", "600"))


async def _docker_quiet(docker_bin: str, *args: str, timeout: float) -> tuple[int, str]:
    safe_bin = validate_docker_bin(docker_bin)
    safe_args: list[str] = []
    for arg in args:
        text = str(arg)
        if "\x00" in text or "\n" in text or "\r" in text:
            raise ValueError("Disallowed control character in container runtime argument")
        safe_args.append(text)
    proc = await asyncio.create_subprocess_exec(
        safe_bin,
        *safe_args,
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        _, stderr = await asyncio.wait_for(proc.communicate(), timeout=timeout)
    except TimeoutError:
        proc.kill()
        return -1, f"docker {args[0]} timed out after {int(timeout)}s"
    return int(proc.returncode or 0), stderr.decode("utf-8", errors="replace")


async def ensure_sandbox_image(docker_bin: str, image: str) -> str | None:
    """Make sure *image* is on the daemon before any artifact runs in it.

    Returns ``None`` when it is, or a short reason when it cannot be obtained.
    Doing this *before* ``docker run`` is what makes the distinction trustworthy:
    ``docker run`` reports a missing image as exit 125, which runtime QC used to
    record as a FAIL of the generated code -- a Docker Hub rate limit, or a
    factory image that was never built, blamed on the artifact.
    """
    if image in _PRESENT_IMAGES:
        return None
    try:
        code, _ = await _docker_quiet(docker_bin, "image", "inspect", image, timeout=30.0)
        if code == 0:
            _PRESENT_IMAGES.add(image)
            return None
        code, stderr = await _docker_quiet(
            docker_bin, "pull", "--quiet", image, timeout=_IMAGE_PULL_TIMEOUT_SECONDS
        )
    except (OSError, ValueError) as exc:
        return f"sandbox image check failed: {type(exc).__name__}"
    if code == 0:
        _PRESENT_IMAGES.add(image)
        return None
    detail = " ".join(stderr.split())[-240:]
    return f"sandbox image {image} is unavailable: {detail or f'docker pull exit {code}'}"


async def run_in_sandbox_local(
    *,
    docker_bin: str,
    workspace_dir: str | Path,
    base_image: str,
    command: str,
    timeout_seconds: int = 30,
    memory_mb: int = 256,
    deps_dir: str | Path | None = None,
    env_vars: Mapping[str, str] | None = None,
    runtime: str | None = None,
    seccomp_profile: str | Path | None = None,
) -> SandboxResult:
    """Execute *command* against *workspace_dir* with a local ``docker run``.

    Only the sandbox-runner (or a non-containerized orchestrator) should call
    this. Mission orchestrators in compose use :func:`run_in_sandbox_remote`.
    """
    timeout = clamp_timeout(timeout_seconds)
    memory = clamp_memory_mb(memory_mb)
    safe_runtime = (
        configured_sandbox_runtime()
        if runtime is None
        else validate_sandbox_runtime(runtime)
    )
    if seccomp_profile is None:
        safe_seccomp = configured_seccomp_profile()
    elif str(seccomp_profile).strip():
        safe_seccomp = validate_seccomp_profile(seccomp_profile)
    else:
        safe_seccomp = None
    t0 = asyncio.get_event_loop().time()
    was_cached = str(base_image) in _PRESENT_IMAGES
    image_problem = await ensure_sandbox_image(docker_bin, str(base_image))
    if image_problem:
        dt_ms = round((asyncio.get_event_loop().time() - t0) * 1000, 2)
        return SandboxResult(
            exit_code=-1,
            stdout="",
            stderr=image_problem,
            timed_out=False,
            timeout_seconds=timeout,
            memory_limit_mb=memory,
            base_image=str(base_image),
            infrastructure_error=image_problem,
            duration_ms=dt_ms,
            warm_pool_hit=False,
        )
    _make_workspace_readable(workspace_dir)
    container_name = f"sbx-{uuid.uuid4().hex[:12]}"
    args = build_sandbox_args(
        docker_bin=docker_bin,
        workspace_dir=workspace_dir,
        base_image=base_image,
        command=command,
        timeout_seconds=timeout,
        memory_mb=memory,
        container_name=container_name,
        deps_dir=deps_dir,
        env_vars=env_vars,
        runtime=safe_runtime,
        seccomp_profile=safe_seccomp or "",
    )

    proc = await asyncio.create_subprocess_exec(
        *args,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        stdout_bytes, stderr_bytes = await asyncio.wait_for(
            proc.communicate(), timeout=float(timeout) + _PROCESS_GRACE_SECONDS
        )
    except TimeoutError:
        proc.kill()
        # Reap the killed process so it does not linger as a zombie.
        try:
            await asyncio.wait_for(proc.communicate(), timeout=5.0)
        except Exception as exc:  # noqa: BLE001 - best effort cleanup only
            LOGGER.debug(
                "sandbox process reap failed after timeout (container=%s): %s",
                container_name,
                exc,
            )
        # Killing the local docker CLI client leaves the detached sibling container
        # running in Docker Desktop / daemon until killed explicitly by name.
        try:
            await _docker_quiet(docker_bin, "kill", container_name, timeout=5.0)
        except Exception as exc:  # noqa: BLE001 - container may already have exited
            LOGGER.debug(
                "sandbox container kill cleanup failed (container=%s): %s",
                container_name,
                exc,
            )
        try:
            await _docker_quiet(docker_bin, "rm", "-f", container_name, timeout=5.0)
        except Exception as exc:  # noqa: BLE001 - best effort cleanup only
            LOGGER.debug(
                "sandbox container rm cleanup failed (container=%s): %s",
                container_name,
                exc,
            )
        LOGGER.warning("sandbox execution timed out after %ss (container=%s)", timeout, container_name)
        return SandboxResult(
            exit_code=-1,
            stdout="",
            stderr=f"execution exceeded {timeout}s timeout",
            timed_out=True,
            timeout_seconds=timeout,
            memory_limit_mb=memory,
            base_image=str(base_image),
        )

    dt_ms = round((asyncio.get_event_loop().time() - t0) * 1000, 2)
    return SandboxResult(
        exit_code=int(proc.returncode or 0),
        stdout=stdout_bytes.decode("utf-8", errors="replace"),
        stderr=stderr_bytes.decode("utf-8", errors="replace"),
        timed_out=False,
        timeout_seconds=timeout,
        memory_limit_mb=memory,
        base_image=str(base_image),
        duration_ms=dt_ms,
        warm_pool_hit=was_cached,
    )


async def run_in_sandbox(
    *,
    docker_bin: str,
    workspace_dir: str | Path,
    base_image: str,
    command: str,
    timeout_seconds: int = 30,
    memory_mb: int = 256,
    deps_dir: str | Path | None = None,
    env_vars: Mapping[str, str] | None = None,
    runtime: str | None = None,
    seccomp_profile: str | Path | None = None,
) -> SandboxResult:
    """Execute *command* against *workspace_dir* inside the hardened sandbox.

    When ``SANDBOX_EXECUTOR_URL`` is set (and this process is not the runner),
    the job is POSTed to the privileged sandbox-runner. Otherwise this process
    runs ``docker`` locally.

    The workspace is mounted **read-only**; anything the command needs to write
    goes to the container's tmpfs and is discarded.

    A timeout kills the process and returns ``timed_out=True`` rather than
    raising, so a hostile or merely slow sample degrades to a recorded
    non-result instead of propagating an exception into the mission pipeline.
    """
    remote = sandbox_executor_url()
    if remote:
        return await run_in_sandbox_remote(
            executor_url=remote,
            workspace_dir=workspace_dir,
            base_image=base_image,
            command=command,
            timeout_seconds=timeout_seconds,
            memory_mb=memory_mb,
            docker_bin=docker_bin,
            deps_dir=deps_dir,
            env_vars=env_vars,
            runtime=runtime,
        )
    return await run_in_sandbox_local(
        docker_bin=docker_bin,
        workspace_dir=workspace_dir,
        base_image=base_image,
        command=command,
        timeout_seconds=timeout_seconds,
        memory_mb=memory_mb,
        deps_dir=deps_dir,
        env_vars=env_vars,
        runtime=runtime,
        seccomp_profile=seccomp_profile,
    )


async def run_compose_in_sandbox(
    *,
    docker_bin: str,
    compose_file: str | Path,
    runner_service: str,
    timeout_seconds: int = 30,
    memory_mb: int = 256,
) -> SandboxResult:
    """Execute a hardened local ``docker compose`` run when not running via remote runner.

    Refuses execution when ``SANDBOX_EXECUTOR_URL`` is configured so the
    orchestrator never invokes Docker directly in compose topologies.
    """
    timeout = clamp_timeout(timeout_seconds)
    memory = clamp_memory_mb(memory_mb)
    if sandbox_executor_url():
        return SandboxResult(
            exit_code=-1,
            stdout="",
            stderr="Multi-container runtime QC cannot bypass SANDBOX_EXECUTOR_URL.",
            timed_out=False,
            timeout_seconds=timeout,
            memory_limit_mb=memory,
            base_image="compose",
            infrastructure_error=(
                "Multi-container runtime QC requires local compose support and cannot "
                "run directly from an orchestrator configured with SANDBOX_EXECUTOR_URL."
            ),
        )
    safe_bin = validate_docker_bin(docker_bin)
    compose_path = await asyncio.to_thread(lambda: str(Path(compose_file).resolve()))
    docker_args = [
        safe_bin,
        "compose",
        "-f",
        compose_path,
        "up",
        "--abort-on-container-exit",
        f"--exit-code-from={runner_service}",
        "--timeout",
        str(timeout),
    ]
    t0 = asyncio.get_event_loop().time()
    try:
        proc = await asyncio.create_subprocess_exec(
            *docker_args,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            stdout_bytes, stderr_bytes = await asyncio.wait_for(
                proc.communicate(), timeout=float(timeout) + _PROCESS_GRACE_SECONDS
            )
        except TimeoutError:
            proc.kill()
            try:
                await asyncio.wait_for(proc.communicate(), timeout=5.0)
            except Exception as exc:  # noqa: BLE001 - best effort cleanup only
                LOGGER.debug(
                    "sandbox compose process reap failed after timeout (%s): %s",
                    compose_path,
                    exc,
                )
            return SandboxResult(
                exit_code=-1,
                stdout="",
                stderr=f"execution exceeded {timeout}s timeout",
                timed_out=True,
                timeout_seconds=timeout,
                memory_limit_mb=memory,
                base_image="compose",
            )
    finally:
        teardown = await asyncio.create_subprocess_exec(
            safe_bin,
            "compose",
            "-f",
            compose_path,
            "down",
            "--remove-orphans",
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
        try:
            await asyncio.wait_for(teardown.wait(), timeout=30.0)
        except Exception as exc:  # noqa: BLE001 - best effort cleanup only
            LOGGER.debug(
                "sandbox compose teardown wait failed (%s): %s",
                compose_path,
                exc,
            )
    dt_ms = round((asyncio.get_event_loop().time() - t0) * 1000, 2)
    return SandboxResult(
        exit_code=int(proc.returncode or 0),
        stdout=stdout_bytes.decode("utf-8", errors="replace"),
        stderr=stderr_bytes.decode("utf-8", errors="replace"),
        timed_out=False,
        timeout_seconds=timeout,
        memory_limit_mb=memory,
        base_image="compose",
        duration_ms=dt_ms,
    )


async def check_docker_available(docker_bin: str = "docker") -> bool:
    """Return whether a usable Docker daemon is reachable.

    Callers must degrade to a recorded ``DRY_RUN``/skipped result when this is
    false — never to "passed".
    """
    remote = sandbox_executor_url()
    if remote:
        request = urllib.request.Request(
            f"{remote}/internal/sandbox/health",
            method="GET",
            headers={"Authorization": _sandbox_auth_header()},
        )

        def _probe() -> bool:
            try:
                with urllib.request.urlopen(request, timeout=10.0) as response:  # nosec B310
                    return 200 <= int(response.status) < 300
            except (urllib.error.URLError, TimeoutError, OSError):
                return False

        return await asyncio.to_thread(_probe)
    try:
        safe_bin = validate_docker_bin(docker_bin)
        proc = await asyncio.create_subprocess_exec(
            safe_bin,
            "version",
            "--format",
            "{{.Server.Version}}",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        await asyncio.wait_for(proc.communicate(), timeout=10.0)
        return proc.returncode == 0
    except Exception:  # noqa: BLE001 - any failure means "not available"
        return False

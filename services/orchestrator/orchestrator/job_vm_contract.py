"""Typed sibling-VM job execution contract for Phase 04.1.

Mirrors ``contracts/runtime/v1/job-contract.schema.json`` with fail-closed
validation enforcing sibling-VM topology, least-privilege UID/GID, zero swap,
POSIX rlimit ceilings, bounded ``/tmp`` scratch, ``4 MiB`` per-pipe output
caps, ``AUD-16`` egress deny CIDRs for multi-service isolated vSwitches, and
optional ``GAP-26`` ``vsock_loopback`` live preview.
"""

from __future__ import annotations

import ipaddress
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal

JOB_CONTRACT_SCHEMA_VERSION = "1.0.0"
TOPOLOGY_SIBLING_VM: Literal["sibling_vm"] = "sibling_vm"

JOB_UID = 65534
JOB_GID = 65534
JOB_SWAP_MB = 0
MAX_PIDS = 256
NOFILE_SOFT = 1024
NOFILE_HARD = 2048
NPROC_LIMIT = 512
CORE_BYTES = 0
MAX_FSIZE_MB = 64
MAX_TMP_MB = 64
MIN_VCPUS = 1
MAX_VCPUS = 4
MIN_MEMORY_MB = 64
MAX_MEMORY_MB = 3072
MIN_TIMEOUT_SECONDS = 1
MAX_TIMEOUT_SECONDS = 60
MAX_JOB_OUTPUT_BYTES = 4 * 1024 * 1024
MAX_MULTI_SERVICES = 6
MAX_DNS_NAMES = 6
MIN_PREVIEW_PORT = 1024
MAX_PREVIEW_PORT = 65535
MIN_PREVIEW_TTL_SECONDS = 1
MAX_PREVIEW_TTL_SECONDS = 900

JobTopology = Literal["sibling_vm"]
JobMode = Literal["single_service", "multi_service"]
JobNetworkMode = Literal["zero_nics", "internal_isolated_vswitch"]
LivePreviewTransport = Literal["vsock_loopback"]

# AUD-16 mandatory egress deny list covering RFC 1918, ULA, loopback,
# link-local, cloud/Azure IMDS endpoints, and multicast ranges.
REQUIRED_DENY_CIDRS: tuple[str, ...] = (
    "10.0.0.0/8",
    "172.16.0.0/12",
    "192.168.0.0/16",
    "fc00::/7",
    "127.0.0.0/8",
    "::1/128",
    "169.254.0.0/16",
    "fe80::/10",
    "169.254.169.254/32",
    "fd00:ec2::254/128",
    "168.63.129.16/32",
    "224.0.0.0/4",
    "ff00::/8",
)

_OPAQUE_ID_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9._-]{0,62}[A-Za-z0-9])?$")
_SERVICE_NAME_RE = re.compile(r"^[a-z][a-z0-9-]{0,62}$")
_PACK_ID_RE = _OPAQUE_ID_RE
_SHA256_DIGEST_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
_ENV_KEY_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_DNS_LABEL_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")
_ALLOWED_INTERNAL_DNS_SUFFIXES: tuple[str, ...] = (".internal", ".local")
_MAX_RO_REF_UTF16_UNITS = 240
_MAX_DNS_NAME_LEN = 253
_ILLEGAL_WIN_PATH_CHARS: frozenset[str] = frozenset('<>"|?*')
_RESERVED_DOS_NAMES: frozenset[str] = frozenset(
    {
        "CON",
        "PRN",
        "AUX",
        "NUL",
        "CONIN$",
        "CONOUT$",
        "CLOCK$",
        *(f"COM{i}" for i in range(0, 10)),
        "COM\u00B9",
        "COM\u00B2",
        "COM\u00B3",
        *(f"LPT{i}" for i in range(0, 10)),
        "LPT\u00B9",
        "LPT\u00B2",
        "LPT\u00B3",
    }
)
_FORBIDDEN_SECRET_SEGMENTS: frozenset[str] = frozenset(
    {
        ".ssh",
        "id_rsa",
        "id_ed25519",
        "id_ecdsa",
        "id_dsa",
        "authorized_keys",
        "known_hosts",
        "credentials",
        ".aws",
        ".azure",
        ".kube",
        ".gnupg",
        ".env",
    }
)
_FORBIDDEN_SECRET_EXTENSIONS: tuple[str, ...] = (
    ".pem",
    ".key",
    ".pfx",
    ".p12",
    ".jks",
    ".keystore",
    ".kdbx",
)


class JobValidationError(ValueError):
    """Raised when a job VM descriptor fails any fail-closed contract invariant."""


@dataclass(frozen=True, slots=True)
class JobResourceBudget:
    """Hard resource, rlimit, and output boundaries enforced inside a Job VM."""

    vcpus: int = 1
    memory_mb: int = 512
    swap_mb: int = JOB_SWAP_MB
    pids_max: int = MAX_PIDS
    nofile_soft: int = NOFILE_SOFT
    nofile_hard: int = NOFILE_HARD
    nproc: int = NPROC_LIMIT
    core_bytes: int = CORE_BYTES
    fsize_mb: int = MAX_FSIZE_MB
    tmp_mb: int = MAX_TMP_MB
    tmp_exec: bool = True
    timeout_seconds: int = 30
    max_output_bytes: int = MAX_JOB_OUTPUT_BYTES

    def to_dict(self) -> dict[str, Any]:
        return {
            "vcpus": self.vcpus,
            "memory_mb": self.memory_mb,
            "swap_mb": self.swap_mb,
            "pids_max": self.pids_max,
            "nofile_soft": self.nofile_soft,
            "nofile_hard": self.nofile_hard,
            "nproc": self.nproc,
            "core_bytes": self.core_bytes,
            "fsize_mb": self.fsize_mb,
            "tmp_mb": self.tmp_mb,
            "tmp_exec": self.tmp_exec,
            "timeout_seconds": self.timeout_seconds,
            "max_output_bytes": self.max_output_bytes,
        }


@dataclass(frozen=True, slots=True)
class JobNetworkPolicy:
    """Network isolation policy matching AUD-16 single- and multi-service modes."""

    mode: JobNetworkMode = "zero_nics"
    default_gateway: bool = False
    nat_enabled: bool = False
    deny_cidrs: tuple[str, ...] = ()
    dns_names: tuple[str, ...] = ()
    subnet_cidr: str | None = None

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "mode": self.mode,
            "default_gateway": self.default_gateway,
            "nat_enabled": self.nat_enabled,
            "deny_cidrs": list(self.deny_cidrs),
            "dns_names": list(self.dns_names),
        }
        if self.subnet_cidr is not None:
            payload["subnet_cidr"] = self.subnet_cidr
        return payload


@dataclass(frozen=True, slots=True)
class JobServiceSpec:
    """Single isolated service entry inside a ``multi_service`` Job VM."""

    name: str
    pack_id: str
    toolchain_digest: str
    command: tuple[str, ...]
    memory_mb: int = 256
    subpath: str = ""
    deps_bundle_ref: str | None = None
    env_vars: tuple[tuple[str, str], ...] = ()

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "name": self.name,
            "pack_id": self.pack_id,
            "toolchain_digest": self.toolchain_digest,
            "command": list(self.command),
            "memory_mb": self.memory_mb,
            "subpath": self.subpath,
            "env_vars": dict(self.env_vars),
        }
        if self.deps_bundle_ref is not None:
            payload["deps_bundle_ref"] = self.deps_bundle_ref
        return payload


@dataclass(frozen=True, slots=True)
class LivePreviewSpec:
    """Optional loopback-only ``vsock_loopback`` preview lease (GAP-26)."""

    transport: LivePreviewTransport = "vsock_loopback"
    guest_port: int = 3000
    ttl_seconds: int = 300

    def to_dict(self) -> dict[str, Any]:
        return {
            "transport": self.transport,
            "guest_port": self.guest_port,
            "ttl_seconds": self.ttl_seconds,
        }


@dataclass(frozen=True, slots=True)
class JobDescriptor:
    """Immutable descriptor submitted to the sibling-VM supervisor."""

    job_id: str
    workspace_id: str
    installation_id: str
    pack_id: str
    toolchain_digest: str
    input_snapshot_ref: str
    command: tuple[str, ...]
    schema_version: str = JOB_CONTRACT_SCHEMA_VERSION
    topology: JobTopology = TOPOLOGY_SIBLING_VM
    mode: JobMode = "single_service"
    uid: int = JOB_UID
    gid: int = JOB_GID
    deps_bundle_ref: str | None = None
    resources: JobResourceBudget = field(default_factory=JobResourceBudget)
    network: JobNetworkPolicy = field(default_factory=JobNetworkPolicy)
    services: tuple[JobServiceSpec, ...] = ()
    live_preview: LivePreviewSpec | None = None

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "schema_version": self.schema_version,
            "job_id": self.job_id,
            "workspace_id": self.workspace_id,
            "installation_id": self.installation_id,
            "topology": self.topology,
            "mode": self.mode,
            "uid": self.uid,
            "gid": self.gid,
            "pack_id": self.pack_id,
            "toolchain_digest": self.toolchain_digest,
            "input_snapshot_ref": self.input_snapshot_ref,
            "command": list(self.command),
            "resources": self.resources.to_dict(),
            "network": self.network.to_dict(),
            "services": [svc.to_dict() for svc in self.services],
        }
        if self.deps_bundle_ref is not None:
            payload["deps_bundle_ref"] = self.deps_bundle_ref
        if self.live_preview is not None:
            payload["live_preview"] = self.live_preview.to_dict()
        return payload

    def to_schema_dict(self) -> dict[str, Any]:
        """Serialize strictly to ``contracts/runtime/v1/job-contract.schema.json`` v1.0.0."""
        validate_job_descriptor(self)
        resources = self.resources.to_dict()
        resources["uid"] = self.uid
        resources["gid"] = self.gid
        network = self.network.to_dict()
        network["allow_external_dns"] = False
        payload: dict[str, Any] = {
            "schema_version": self.schema_version,
            "job_id": self.job_id,
            "workspace_id": self.workspace_id,
            "installation_id": self.installation_id,
            "topology": self.topology,
            "mode": self.mode,
            "pack_id": self.pack_id,
            "toolchain_digest": self.toolchain_digest,
            "input_snapshot_path": self.input_snapshot_ref,
            "resources": resources,
            "network": network,
            "services": [
                {"name": svc.name, "memory_mb": svc.memory_mb}
                for svc in self.services
            ],
        }
        if self.deps_bundle_ref is not None:
            payload["deps_bundle_path"] = self.deps_bundle_ref
        if self.live_preview is not None:
            payload["live_preview"] = self.live_preview.to_dict()
        return payload


@dataclass(frozen=True, slots=True)
class JobResult:
    """Bounded result returned after a Job VM finishes and its disk is disposed."""

    job_id: str
    exit_code: int
    stdout: bytes
    stderr: bytes
    stdout_truncated: bool = False
    stderr_truncated: bool = False
    timed_out: bool = False
    canceled: bool = False
    duration_ms: float = 0.0
    disk_disposed: bool = True


def _require_int_range(value: Any, name: str, lo: int, hi: int) -> None:
    if isinstance(value, bool) or not isinstance(value, int):
        raise JobValidationError(f"{name} must be an integer, got {value!r}")
    if not (lo <= value <= hi):
        raise JobValidationError(f"{name} must be in [{lo}, {hi}], got {value}")


def _require_exact_int(value: Any, name: str, expected: int) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value != expected:
        raise JobValidationError(f"{name} must equal {expected}, got {value!r}")


def _validate_opaque_id(value: str, label: str) -> None:
    if not isinstance(value, str) or not _OPAQUE_ID_RE.fullmatch(value):
        raise JobValidationError(f"Invalid opaque {label}: {value!r}")


def _validate_pack_and_digest(pack_id: str, digest: str, label: str) -> None:
    if not isinstance(pack_id, str) or not _PACK_ID_RE.fullmatch(pack_id):
        raise JobValidationError(f"Invalid {label} pack_id: {pack_id!r}")
    if not isinstance(digest, str) or not _SHA256_DIGEST_RE.fullmatch(digest):
        raise JobValidationError(
            f"{label} toolchain_digest must be pinned sha256:<64 lowercase hex>, got {digest!r}"
        )


def _validate_ro_segment(segment: str, ref: str, label: str) -> None:
    if not segment or segment in {".", ".."}:
        raise JobValidationError(
            f"{label} contains empty, dot, or '..' traversal segment: {ref!r}"
        )
    if segment.endswith((".", " ")):
        raise JobValidationError(
            f"{label} forbids trailing dot or space in path segment: {ref!r}"
        )
    if any(ch in _ILLEGAL_WIN_PATH_CHARS for ch in segment):
        raise JobValidationError(
            f"{label} contains illegal Windows filename character: {ref!r}"
        )
    stem = segment.split(".", 1)[0].rstrip(" .").upper()
    if stem in _RESERVED_DOS_NAMES:
        raise JobValidationError(f"{label} contains reserved DOS device name: {ref!r}")
    lowered = segment.lower()
    if lowered in _FORBIDDEN_SECRET_SEGMENTS or lowered.endswith(_FORBIDDEN_SECRET_EXTENSIONS):
        raise JobValidationError(f"{label} references forbidden credential path: {ref!r}")


def _validate_ro_ref(ref: str, label: str, *, allow_empty: bool = False) -> None:
    if allow_empty and ref == "":
        return
    if not isinstance(ref, str) or not ref:
        raise JobValidationError(f"{label} must be a non-empty relative snapshot reference")
    if len(ref.encode("utf-16-le")) // 2 >= _MAX_RO_REF_UTF16_UNITS:
        raise JobValidationError(
            f"{label} length must be < {_MAX_RO_REF_UTF16_UNITS} UTF-16 code units"
        )
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in ref):
        raise JobValidationError(f"{label} contains control characters")
    if ref.startswith(("/", "\\", "//", "\\\\")):
        raise JobValidationError(f"{label} forbids absolute, UNC, or device paths: {ref!r}")
    if "\\" in ref or ":" in ref or "//" in ref:
        raise JobValidationError(f"{label} contains forbidden separator or ADS token: {ref!r}")
    for segment in ref.split("/"):
        _validate_ro_segment(segment, ref, label)


def _validate_command(command: tuple[str, ...], label: str) -> None:
    if not command or not all(isinstance(part, str) and "\x00" not in part for part in command):
        raise JobValidationError(f"{label} must be a non-empty argv tuple without NUL bytes")
    if not command[0].strip():
        raise JobValidationError(f"{label} executable must not be empty")


def _validate_resources(res: JobResourceBudget) -> None:
    _require_int_range(res.vcpus, "resources.vcpus", MIN_VCPUS, MAX_VCPUS)
    _require_int_range(res.memory_mb, "resources.memory_mb", MIN_MEMORY_MB, MAX_MEMORY_MB)
    _require_exact_int(res.swap_mb, "resources.swap_mb", JOB_SWAP_MB)
    _require_int_range(res.pids_max, "resources.pids_max", 1, MAX_PIDS)
    _require_exact_int(res.nofile_soft, "resources.nofile_soft", NOFILE_SOFT)
    _require_exact_int(res.nofile_hard, "resources.nofile_hard", NOFILE_HARD)
    _require_exact_int(res.nproc, "resources.nproc", NPROC_LIMIT)
    _require_exact_int(res.core_bytes, "resources.core_bytes", CORE_BYTES)
    _require_int_range(res.fsize_mb, "resources.fsize_mb", 1, MAX_FSIZE_MB)
    _require_int_range(res.tmp_mb, "resources.tmp_mb", 1, MAX_TMP_MB)
    if res.tmp_exec is not True:
        raise JobValidationError("resources.tmp_exec must be True for compiled toolchains")
    _require_int_range(
        res.timeout_seconds,
        "resources.timeout_seconds",
        MIN_TIMEOUT_SECONDS,
        MAX_TIMEOUT_SECONDS,
    )
    _require_int_range(
        res.max_output_bytes,
        "resources.max_output_bytes",
        1,
        MAX_JOB_OUTPUT_BYTES,
    )


def _normalize_network(entry: str) -> ipaddress.IPv4Network | ipaddress.IPv6Network:
    if not isinstance(entry, str) or not entry.strip():
        raise JobValidationError(f"Invalid deny_cidrs entry: {entry!r}")
    try:
        return ipaddress.ip_network(entry, strict=True)
    except ValueError as exc:
        raise JobValidationError(f"Invalid deny_cidrs entry: {entry!r}") from exc


def _validate_subnet_cidr(subnet_cidr: str | None) -> None:
    if not isinstance(subnet_cidr, str) or not subnet_cidr.strip() or "/" not in subnet_cidr:
        raise JobValidationError(
            f"multi_service jobs must declare a strict subnet_cidr, got {subnet_cidr!r}"
        )
    try:
        net = ipaddress.ip_network(subnet_cidr, strict=True)
    except ValueError as exc:
        raise JobValidationError(f"Invalid strict subnet_cidr: {subnet_cidr!r}") from exc
    if net.prefixlen <= 0:
        raise JobValidationError(f"subnet_cidr prefix must be > 0, got {subnet_cidr!r}")


def _is_valid_internal_dns_name(dns_name: str) -> bool:
    if not isinstance(dns_name, str) or not (1 <= len(dns_name) <= _MAX_DNS_NAME_LEN):
        return False
    if dns_name.startswith(("-", ".")) or dns_name.endswith(("-", ".")):
        return False
    if ".." in dns_name:
        return False
    # Reject bare IPv4 literals.
    if all(ch.isdigit() or ch == "." for ch in dns_name):
        return False
    labels = dns_name.split(".")
    if not all(_DNS_LABEL_RE.fullmatch(label) for label in labels):
        return False
    if len(labels) == 1:
        return True
    return dns_name.endswith(_ALLOWED_INTERNAL_DNS_SUFFIXES)


def _validate_deny_cidrs(deny_cidrs: tuple[str, ...]) -> None:
    parsed = [_normalize_network(entry) for entry in deny_cidrs]
    for required in REQUIRED_DENY_CIDRS:
        req_net = ipaddress.ip_network(required, strict=False)
        covered = any(
            net.version == req_net.version and req_net.subnet_of(net)  # type: ignore[arg-type]
            for net in parsed
        )
        if not covered:
            raise JobValidationError(f"network.deny_cidrs must cover required CIDR {required}")


def _validate_dns_names(dns_names: tuple[str, ...]) -> None:
    if len(dns_names) > MAX_DNS_NAMES:
        raise JobValidationError(f"network.dns_names exceeds limit {MAX_DNS_NAMES}")
    seen_dns: set[str] = set()
    for dns_name in dns_names:
        if not _is_valid_internal_dns_name(dns_name):
            raise JobValidationError(f"Invalid service dns_name: {dns_name!r}")
        if dns_name in seen_dns:
            raise JobValidationError(f"Duplicate service dns_name: {dns_name!r}")
        seen_dns.add(dns_name)


def _validate_network_policy(desc: JobDescriptor) -> None:
    net = desc.network
    if net.default_gateway is not False:
        raise JobValidationError("network.default_gateway must be False")
    if net.nat_enabled is not False:
        raise JobValidationError("network.nat_enabled must be False")
    if desc.mode == "single_service":
        if net.mode != "zero_nics":
            raise JobValidationError("single_service jobs must use network.mode == 'zero_nics'")
        if net.dns_names:
            raise JobValidationError("single_service jobs must not declare dns_names")
        if net.subnet_cidr is not None:
            raise JobValidationError("single_service jobs must not declare subnet_cidr")
        return
    if net.mode != "internal_isolated_vswitch":
        raise JobValidationError(
            "multi_service jobs must use network.mode == 'internal_isolated_vswitch'"
        )
    _validate_subnet_cidr(net.subnet_cidr)
    _validate_deny_cidrs(net.deny_cidrs)
    _validate_dns_names(net.dns_names)


def _validate_single_service_spec(svc: JobServiceSpec, seen_names: set[str]) -> None:
    if not isinstance(svc.name, str) or not _SERVICE_NAME_RE.fullmatch(svc.name):
        raise JobValidationError(f"Invalid service name: {svc.name!r}")
    if svc.name in seen_names:
        raise JobValidationError(f"Duplicate service name: {svc.name!r}")
    seen_names.add(svc.name)
    _validate_pack_and_digest(svc.pack_id, svc.toolchain_digest, f"service[{svc.name}]")
    _validate_command(svc.command, f"service[{svc.name}].command")
    _require_int_range(
        svc.memory_mb, f"service[{svc.name}].memory_mb", MIN_MEMORY_MB, MAX_MEMORY_MB
    )
    _validate_ro_ref(svc.subpath, f"service[{svc.name}].subpath", allow_empty=True)
    if svc.deps_bundle_ref is not None:
        _validate_ro_ref(svc.deps_bundle_ref, f"service[{svc.name}].deps_bundle_ref")
    for key, _val in svc.env_vars:
        if not _ENV_KEY_RE.fullmatch(key):
            raise JobValidationError(f"Invalid env var name {key!r} on service {svc.name!r}")


def _validate_services(desc: JobDescriptor) -> None:
    if desc.mode == "single_service":
        if len(desc.services) > 1:
            raise JobValidationError("single_service jobs may declare at most 1 service")
    elif not (1 <= len(desc.services) <= MAX_MULTI_SERVICES):
        raise JobValidationError(
            f"multi_service jobs must declare 1..{MAX_MULTI_SERVICES} services"
        )
    seen_names: set[str] = set()
    total_mem = 0
    for svc in desc.services:
        _validate_single_service_spec(svc, seen_names)
        total_mem += svc.memory_mb
    if total_mem > MAX_MEMORY_MB:
        raise JobValidationError(
            f"Combined multi_service memory {total_mem} MiB exceeds {MAX_MEMORY_MB} MiB ceiling"
        )
    if total_mem > desc.resources.memory_mb:
        raise JobValidationError(
            f"Combined service memory {total_mem} MiB exceeds VM memory_mb {desc.resources.memory_mb} MiB"
        )


def _validate_live_preview(desc: JobDescriptor) -> None:
    preview = desc.live_preview
    if preview is None:
        return
    if preview.transport != "vsock_loopback":
        raise JobValidationError("live_preview.transport must be 'vsock_loopback'")
    _require_int_range(preview.guest_port, "live_preview.guest_port", MIN_PREVIEW_PORT, MAX_PREVIEW_PORT)
    _require_int_range(
        preview.ttl_seconds,
        "live_preview.ttl_seconds",
        MIN_PREVIEW_TTL_SECONDS,
        MAX_PREVIEW_TTL_SECONDS,
    )
    if desc.network.mode != "zero_nics":
        raise JobValidationError("live_preview requires network.mode == 'zero_nics'")


def validate_job_descriptor(descriptor: JobDescriptor) -> None:
    """Fail-closed validation of every Phase 04.1 sibling-VM contract invariant."""
    if descriptor.schema_version != JOB_CONTRACT_SCHEMA_VERSION:
        raise JobValidationError(
            f"Unsupported schema_version: {descriptor.schema_version!r} "
            f"(expected {JOB_CONTRACT_SCHEMA_VERSION!r})"
        )
    if descriptor.topology != TOPOLOGY_SIBLING_VM:
        raise JobValidationError(
            f"Only '{TOPOLOGY_SIBLING_VM}' topology is permitted (got {descriptor.topology!r})"
        )
    if descriptor.mode not in {"single_service", "multi_service"}:
        raise JobValidationError(f"Unsupported job mode: {descriptor.mode!r}")
    _validate_opaque_id(descriptor.job_id, "job_id")
    _validate_opaque_id(descriptor.workspace_id, "workspace_id")
    _validate_opaque_id(descriptor.installation_id, "installation_id")
    _require_exact_int(descriptor.uid, "uid", JOB_UID)
    _require_exact_int(descriptor.gid, "gid", JOB_GID)
    _validate_pack_and_digest(descriptor.pack_id, descriptor.toolchain_digest, "job")
    _validate_ro_ref(descriptor.input_snapshot_ref, "input_snapshot_ref")
    if descriptor.deps_bundle_ref is not None:
        _validate_ro_ref(descriptor.deps_bundle_ref, "deps_bundle_ref")
    _validate_command(descriptor.command, "command")
    _validate_resources(descriptor.resources)
    _validate_services(descriptor)
    _validate_network_policy(descriptor)
    _validate_live_preview(descriptor)


def build_single_service_job(
    *,
    job_id: str,
    workspace_id: str,
    installation_id: str,
    pack_id: str,
    toolchain_digest: str,
    input_snapshot_ref: str,
    command: Sequence[str],
    deps_bundle_ref: str | None = None,
    resources: JobResourceBudget | None = None,
    live_preview: LivePreviewSpec | None = None,
) -> JobDescriptor:
    """Construct and validate a zero-NIC ``single_service`` sibling-VM job descriptor."""
    descriptor = JobDescriptor(
        job_id=job_id,
        workspace_id=workspace_id,
        installation_id=installation_id,
        mode="single_service",
        pack_id=pack_id,
        toolchain_digest=toolchain_digest,
        input_snapshot_ref=input_snapshot_ref,
        deps_bundle_ref=deps_bundle_ref,
        command=tuple(command),
        resources=resources or JobResourceBudget(),
        network=JobNetworkPolicy(mode="zero_nics", default_gateway=False, nat_enabled=False),
        live_preview=live_preview,
    )
    validate_job_descriptor(descriptor)
    return descriptor


def build_multi_service_job(
    *,
    job_id: str,
    workspace_id: str,
    installation_id: str,
    pack_id: str,
    toolchain_digest: str,
    input_snapshot_ref: str,
    command: Sequence[str],
    services: Sequence[JobServiceSpec],
    deps_bundle_ref: str | None = None,
    resources: JobResourceBudget | None = None,
    dns_names: Sequence[str] | None = None,
    extra_deny_cidrs: Sequence[str] = (),
    subnet_cidr: str | None = None,
) -> JobDescriptor:
    """Construct and validate an isolated-vSwitch ``multi_service`` sibling-VM descriptor."""
    combined_deny = tuple(dict.fromkeys((*REQUIRED_DENY_CIDRS, *extra_deny_cidrs)))
    resolved_dns = tuple(dns_names) if dns_names is not None else tuple(svc.name for svc in services)
    total_mem = sum(svc.memory_mb for svc in services)
    budget = resources or JobResourceBudget(memory_mb=min(MAX_MEMORY_MB, max(MIN_MEMORY_MB, total_mem)))
    descriptor = JobDescriptor(
        job_id=job_id,
        workspace_id=workspace_id,
        installation_id=installation_id,
        mode="multi_service",
        pack_id=pack_id,
        toolchain_digest=toolchain_digest,
        input_snapshot_ref=input_snapshot_ref,
        deps_bundle_ref=deps_bundle_ref,
        command=tuple(command),
        resources=budget,
        network=JobNetworkPolicy(
            mode="internal_isolated_vswitch",
            default_gateway=False,
            nat_enabled=False,
            deny_cidrs=combined_deny,
            dns_names=resolved_dns,
            subnet_cidr=subnet_cidr or "172.31.250.0/24",
        ),
        services=tuple(services),
        live_preview=None,
    )
    validate_job_descriptor(descriptor)
    return descriptor


def coerce_env_pairs(env_vars: Mapping[str, str] | None) -> tuple[tuple[str, str], ...]:
    """Convert an env mapping into a sorted immutable tuple for ``JobServiceSpec``."""
    if not env_vars:
        return ()
    return tuple(sorted((str(k), str(v)) for k, v in env_vars.items()))


__all__ = [
    "CORE_BYTES",
    "JOB_CONTRACT_SCHEMA_VERSION",
    "JOB_GID",
    "JOB_SWAP_MB",
    "JOB_UID",
    "JobDescriptor",
    "JobMode",
    "JobNetworkMode",
    "JobNetworkPolicy",
    "JobResourceBudget",
    "JobResult",
    "JobServiceSpec",
    "JobTopology",
    "JobValidationError",
    "LivePreviewSpec",
    "MAX_DNS_NAMES",
    "MAX_FSIZE_MB",
    "MAX_JOB_OUTPUT_BYTES",
    "MAX_MEMORY_MB",
    "MAX_MULTI_SERVICES",
    "MAX_PIDS",
    "MAX_TIMEOUT_SECONDS",
    "MAX_TMP_MB",
    "MIN_MEMORY_MB",
    "MIN_TIMEOUT_SECONDS",
    "MIN_VCPUS",
    "NOFILE_HARD",
    "NOFILE_SOFT",
    "NPROC_LIMIT",
    "REQUIRED_DENY_CIDRS",
    "TOPOLOGY_SIBLING_VM",
    "build_multi_service_job",
    "build_single_service_job",
    "coerce_env_pairs",
    "validate_job_descriptor",
]

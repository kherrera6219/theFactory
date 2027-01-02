//! Ephemeral sibling-VM job contract types and fail-closed validator (`04.1`,
//! `GAP-24`, `GAP-26`, `AUD-16`).
//!
//! Mirrors `contracts/runtime/v1/job-contract.schema.json`.

use std::collections::BTreeSet;

use serde::{Deserialize, Serialize};
use thiserror::Error;

use crate::protocol::is_valid_sha256_hex;

/// Canonical job contract schema version.
pub const JOB_CONTRACT_SCHEMA_VERSION: &str = "1.0.0";

/// Required unprivileged guest UID (parity with `SANDBOX_SECURITY_FLAGS`).
pub const JOB_REQUIRED_UID: u32 = 65_534;
/// Required unprivileged guest GID (parity with `SANDBOX_SECURITY_FLAGS`).
pub const JOB_REQUIRED_GID: u32 = 65_534;
/// Required swap limit in MiB (swap disabled).
pub const JOB_REQUIRED_SWAP_MB: u64 = 0;
/// Maximum permitted PIDs inside a job VM.
pub const JOB_MAX_PIDS: u32 = 256;
/// Required soft `RLIMIT_NOFILE`.
pub const JOB_REQUIRED_NOFILE_SOFT: u32 = 1_024;
/// Required hard `RLIMIT_NOFILE`.
pub const JOB_REQUIRED_NOFILE_HARD: u32 = 2_048;
/// Required `RLIMIT_NPROC`.
pub const JOB_REQUIRED_NPROC: u32 = 512;
/// Required `RLIMIT_CORE` in bytes (core dumps disabled).
pub const JOB_REQUIRED_CORE_BYTES: u64 = 0;
/// Maximum permitted `RLIMIT_FSIZE` in MiB.
pub const JOB_MAX_FSIZE_MB: u64 = 64;
/// Maximum permitted `/tmp` tmpfs size in MiB.
pub const JOB_MAX_TMP_MB: u64 = 64;
/// Maximum permitted vCPUs per job VM.
pub const JOB_MAX_VCPUS: u32 = 4;
/// Minimum permitted RAM per job VM in MiB.
pub const JOB_MIN_MEMORY_MB: u64 = 64;
/// Maximum permitted RAM per job VM (and sum of multi-service RAM) in MiB.
pub const JOB_MAX_MEMORY_MB: u64 = 3_072;
/// Maximum permitted wall-clock timeout in seconds.
pub const JOB_MAX_TIMEOUT_SECONDS: u32 = 60;
/// Maximum permitted output cap per pipe (4 MiB).
pub const JOB_MAX_OUTPUT_BYTES: u64 = 4 * 1024 * 1024;
/// Maximum number of services in a `multi_service` job VM.
pub const JOB_MAX_MULTI_SERVICES: usize = 6;
/// Maximum number of internal DNS entries in a `multi_service` job VM.
pub const JOB_MAX_DNS_NAMES: usize = 6;
/// Minimum guest port allowed for live preview.
pub const LIVE_PREVIEW_MIN_PORT: u16 = 1_024;
/// Maximum TTL (seconds) for a live-preview `vsock_loopback` tunnel.
pub const LIVE_PREVIEW_MAX_TTL_SECONDS: u32 = 900;

/// Canonical `AUD-16` deny-list entries required on `internal_isolated_vswitch` jobs.
/// Each tuple is `(label, accepted_representations)`.
const REQUIRED_DENY_GROUPS: &[(&str, &[&str])] = &[
    ("rfc1918_10", &["10.0.0.0/8"]),
    ("rfc1918_172", &["172.16.0.0/12"]),
    ("rfc1918_192", &["192.168.0.0/16"]),
    ("ipv6_ula", &["fc00::/7"]),
    ("ipv4_loopback", &["127.0.0.0/8"]),
    ("ipv6_loopback", &["::1", "::1/128"]),
    ("ipv4_link_local", &["169.254.0.0/16"]),
    ("ipv6_link_local", &["fe80::/10"]),
    ("imds_aws_gcp", &["169.254.169.254", "169.254.169.254/32"]),
    ("imds_aws_ipv6", &["fd00:ec2::254", "fd00:ec2::254/128"]),
    ("imds_azure", &["168.63.129.16", "168.63.129.16/32"]),
    ("ipv4_multicast", &["224.0.0.0/4"]),
    ("ipv6_multicast", &["ff00::/8"]),
];

/// Reserved Windows DOS device names rejected in snapshot/deps paths.
/// Includes `CONIN$`, `CONOUT$`, `CLOCK$`, `COM0`, `LPT0`, and Unicode
/// superscript digit aliases (`COM¹`–`COM³`, `LPT¹`–`LPT³`).
const RESERVED_DOS_NAMES: &[&str] = &[
    "CON",
    "PRN",
    "AUX",
    "NUL",
    "CONIN$",
    "CONOUT$",
    "CLOCK$",
    "COM0",
    "COM1",
    "COM2",
    "COM3",
    "COM4",
    "COM5",
    "COM6",
    "COM7",
    "COM8",
    "COM9",
    "COM\u{00B9}",
    "COM\u{00B2}",
    "COM\u{00B3}",
    "LPT0",
    "LPT1",
    "LPT2",
    "LPT3",
    "LPT4",
    "LPT5",
    "LPT6",
    "LPT7",
    "LPT8",
    "LPT9",
    "LPT\u{00B9}",
    "LPT\u{00B2}",
    "LPT\u{00B3}",
];

/// Path components or suffixes associated with host keys/credentials.
const FORBIDDEN_SECRET_SEGMENTS: &[&str] = &[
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
];

/// File extensions associated with private keys or keystores.
const FORBIDDEN_SECRET_EXTENSIONS: &[&str] =
    &[".pem", ".key", ".pfx", ".p12", ".jks", ".keystore", ".kdbx"];

/// Allowed internal DNS suffixes for `multi_service` jobs.
const ALLOWED_INTERNAL_DNS_SUFFIXES: &[&str] = &[".internal", ".local"];

/// Returns the canonical `AUD-16` deny-list entries for `multi_service` jobs.
#[must_use]
pub fn canonical_multi_service_deny_cidrs() -> Vec<String> {
    vec![
        "10.0.0.0/8".to_owned(),
        "172.16.0.0/12".to_owned(),
        "192.168.0.0/16".to_owned(),
        "fc00::/7".to_owned(),
        "127.0.0.0/8".to_owned(),
        "::1/128".to_owned(),
        "169.254.0.0/16".to_owned(),
        "fe80::/10".to_owned(),
        "169.254.169.254/32".to_owned(),
        "fd00:ec2::254/128".to_owned(),
        "168.63.129.16/32".to_owned(),
        "224.0.0.0/4".to_owned(),
        "ff00::/8".to_owned(),
    ]
}

/// Strictly sibling-VM topology (`GAP-24`: nested virtualization is forbidden).
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum JobTopology {
    SiblingVm,
}

/// Job execution mode.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum JobMode {
    SingleService,
    MultiService,
}

/// Job VM network isolation mode (`AUD-16`).
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum JobNetworkMode {
    ZeroNics,
    InternalIsolatedVswitch,
}

/// Transport allowed for `GAP-26` live preview tunnels.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum LivePreviewTransport {
    VsockLoopback,
}

/// VM Isolation Parity resource and privilege floors (`04.1`).
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct JobResourceBudget {
    pub uid: u32,
    pub gid: u32,
    pub swap_mb: u64,
    pub pids_max: u32,
    pub nofile_soft: u32,
    pub nofile_hard: u32,
    pub nproc: u32,
    pub core_bytes: u64,
    pub fsize_mb: u64,
    pub tmp_mb: u64,
    pub tmp_exec: bool,
    pub vcpus: u32,
    pub memory_mb: u64,
    pub timeout_seconds: u32,
    pub max_output_bytes: u64,
}

/// `AUD-16` deny-by-default job network policy.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct JobNetworkPolicy {
    pub mode: JobNetworkMode,
    pub default_gateway: bool,
    pub nat_enabled: bool,
    pub allow_external_dns: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub subnet_cidr: Option<String>,
    pub deny_cidrs: Vec<String>,
    pub dns_names: Vec<String>,
}

/// Individual service specification inside a job VM.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct JobServiceSpec {
    pub name: String,
    pub memory_mb: u64,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub port: Option<u16>,
}

/// Optional `GAP-26` live preview tunnel specification (`vsock_loopback` only).
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LivePreviewSpec {
    pub transport: LivePreviewTransport,
    pub guest_port: u16,
    pub ttl_seconds: u32,
}

/// Full ephemeral sibling-VM job descriptor.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct JobDescriptor {
    pub schema_version: String,
    pub job_id: String,
    pub workspace_id: String,
    pub installation_id: String,
    pub topology: JobTopology,
    pub mode: JobMode,
    pub pack_id: String,
    pub toolchain_digest: String,
    pub input_snapshot_path: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub deps_bundle_path: Option<String>,
    pub resources: JobResourceBudget,
    pub network: JobNetworkPolicy,
    pub services: Vec<JobServiceSpec>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub live_preview: Option<LivePreviewSpec>,
}

/// Structured outcome of a completed job VM execution.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct JobResult {
    pub schema_version: String,
    pub job_id: String,
    pub exit_code: i32,
    pub timed_out: bool,
    pub duration_ms: u64,
    pub stdout: String,
    pub stderr: String,
    pub stdout_truncated: bool,
    pub stderr_truncated: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub quarantine_sha256: Option<String>,
}

/// Validation errors returned when parsing or validating a [`JobDescriptor`].
#[derive(Debug, Error, PartialEq, Eq)]
pub enum JobValidationError {
    #[error("failed to parse job descriptor JSON: {0}")]
    ParseError(String),
    #[error(
        "unsupported job contract schema_version `{0}` (expected `{JOB_CONTRACT_SCHEMA_VERSION}`)"
    )]
    UnsupportedSchemaVersion(String),
    #[error("invalid identifier for `{field}`: `{value}`")]
    InvalidIdentifier { field: &'static str, value: String },
    #[error("invalid toolchain_digest `{0}` (expected `sha256:<64 lowercase hex>`)")]
    InvalidToolchainDigest(String),
    #[error("rejected `{field}` path `{path}`: {reason}")]
    InvalidMountPath {
        field: &'static str,
        path: String,
        reason: &'static str,
    },
    #[error("resource budget violation for `{field}`: {reason}")]
    ResourcePolicyViolation {
        field: &'static str,
        reason: &'static str,
    },
    #[error("network policy violation: {0}")]
    NetworkPolicyViolation(String),
    #[error("service policy violation: {0}")]
    ServicePolicyViolation(String),
    #[error("live_preview policy violation: {0}")]
    LivePreviewViolation(String),
}

/// Validates `OpaqueId` matching `^[A-Za-z0-9](?:[A-Za-z0-9._-]{0,62}[A-Za-z0-9])?$`.
fn is_valid_job_opaque_id(value: &str) -> bool {
    let bytes = value.as_bytes();
    if bytes.is_empty() || bytes.len() > 64 {
        return false;
    }
    let Some((&first, rest)) = bytes.split_first() else {
        return false;
    };
    if !first.is_ascii_alphanumeric() {
        return false;
    }
    let Some((&last, middle)) = rest.split_last() else {
        return true;
    };
    last.is_ascii_alphanumeric()
        && middle
            .iter()
            .all(|b| b.is_ascii_alphanumeric() || matches!(b, b'.' | b'_' | b'-'))
}

/// Validates `services[*].name` matching `^[a-z][a-z0-9-]{0,62}$`.
fn is_valid_service_name(name: &str) -> bool {
    let bytes = name.as_bytes();
    if bytes.is_empty() || bytes.len() > 63 {
        return false;
    }
    let Some((&first, rest)) = bytes.split_first() else {
        return false;
    };
    first.is_ascii_lowercase()
        && rest
            .iter()
            .all(|b| b.is_ascii_lowercase() || b.is_ascii_digit() || *b == b'-')
}

fn validate_opaque_id(field: &'static str, value: &str) -> Result<(), JobValidationError> {
    if !is_valid_job_opaque_id(value) {
        return Err(JobValidationError::InvalidIdentifier {
            field,
            value: value.to_owned(),
        });
    }
    Ok(())
}

fn is_reserved_dos_name(segment: &str) -> bool {
    let stem = segment
        .split('.')
        .next()
        .unwrap_or(segment)
        .trim_end_matches(' ');
    let upper = stem.to_ascii_uppercase();
    RESERVED_DOS_NAMES.contains(&upper.as_str())
}

fn validate_ro_snapshot_path(field: &'static str, raw: &str) -> Result<(), JobValidationError> {
    let reject = |reason: &'static str| JobValidationError::InvalidMountPath {
        field,
        path: raw.to_owned(),
        reason,
    };
    if raw.is_empty() {
        return Err(reject("path must not be empty"));
    }
    if raw.encode_utf16().count() >= 240 {
        return Err(reject("path length must be < 240 UTF-16 code units"));
    }
    if raw.chars().any(char::is_control) {
        return Err(reject("control characters are forbidden"));
    }
    if raw.starts_with(r"\\?\")
        || raw.starts_with(r"\\.\")
        || raw.starts_with(r"\\")
        || raw.starts_with("//")
    {
        return Err(reject("UNC or Windows device prefix is forbidden"));
    }
    if raw.starts_with('/') || raw.starts_with('\\') {
        return Err(reject("absolute path is forbidden"));
    }
    if raw.contains('\\') {
        return Err(reject("backslash path separator is forbidden"));
    }
    if raw.contains(':') {
        return Err(reject(
            "drive mount or NTFS alternate data stream is forbidden",
        ));
    }

    for segment in raw.split('/') {
        if segment.is_empty() || segment == "." || segment == ".." {
            return Err(reject("empty, dot, or parent-traversal segment forbidden"));
        }
        if segment.ends_with('.') || segment.ends_with(' ') {
            return Err(reject("trailing dot or space in path segment is forbidden"));
        }
        if segment
            .chars()
            .any(|c| matches!(c, '<' | '>' | '"' | '|' | '?' | '*'))
        {
            return Err(reject("illegal Windows filename character in path"));
        }
        if is_reserved_dos_name(segment) {
            return Err(reject("reserved DOS device name in path"));
        }
        let lower = segment.to_ascii_lowercase();
        if FORBIDDEN_SECRET_SEGMENTS.contains(&lower.as_str())
            || FORBIDDEN_SECRET_EXTENSIONS
                .iter()
                .any(|ext| lower.ends_with(ext))
        {
            return Err(reject("key or credential file pattern is forbidden"));
        }
    }
    Ok(())
}

fn validate_toolchain_digest(digest: &str) -> Result<(), JobValidationError> {
    let Some(hex) = digest.strip_prefix("sha256:") else {
        return Err(JobValidationError::InvalidToolchainDigest(
            digest.to_owned(),
        ));
    };
    if !is_valid_sha256_hex(hex) {
        return Err(JobValidationError::InvalidToolchainDigest(
            digest.to_owned(),
        ));
    }
    Ok(())
}

fn validate_resources(r: &JobResourceBudget) -> Result<(), JobValidationError> {
    let fail = |field: &'static str, reason: &'static str| {
        Err(JobValidationError::ResourcePolicyViolation { field, reason })
    };
    if r.uid != JOB_REQUIRED_UID {
        return fail("uid", "must equal 65534");
    }
    if r.gid != JOB_REQUIRED_GID {
        return fail("gid", "must equal 65534");
    }
    if r.swap_mb != JOB_REQUIRED_SWAP_MB {
        return fail("swap_mb", "must equal 0");
    }
    if r.pids_max == 0 || r.pids_max > JOB_MAX_PIDS {
        return fail("pids_max", "must be in 1..=256");
    }
    if r.nofile_soft != JOB_REQUIRED_NOFILE_SOFT {
        return fail("nofile_soft", "must equal 1024");
    }
    if r.nofile_hard != JOB_REQUIRED_NOFILE_HARD {
        return fail("nofile_hard", "must equal 2048");
    }
    if r.nproc != JOB_REQUIRED_NPROC {
        return fail("nproc", "must equal 512");
    }
    if r.core_bytes != JOB_REQUIRED_CORE_BYTES {
        return fail("core_bytes", "must equal 0");
    }
    if r.fsize_mb == 0 || r.fsize_mb > JOB_MAX_FSIZE_MB {
        return fail("fsize_mb", "must be in 1..=64");
    }
    if r.tmp_mb == 0 || r.tmp_mb > JOB_MAX_TMP_MB {
        return fail("tmp_mb", "must be in 1..=64");
    }
    if !r.tmp_exec {
        return fail("tmp_exec", "must be true for compiled language builds");
    }
    if r.vcpus == 0 || r.vcpus > JOB_MAX_VCPUS {
        return fail("vcpus", "must be in 1..=4");
    }
    if r.memory_mb < JOB_MIN_MEMORY_MB || r.memory_mb > JOB_MAX_MEMORY_MB {
        return fail("memory_mb", "must be in 64..=3072");
    }
    if r.timeout_seconds == 0 || r.timeout_seconds > JOB_MAX_TIMEOUT_SECONDS {
        return fail("timeout_seconds", "must be in 1..=60");
    }
    if r.max_output_bytes == 0 || r.max_output_bytes > JOB_MAX_OUTPUT_BYTES {
        return fail("max_output_bytes", "must be in 1..=4194304");
    }
    Ok(())
}

fn is_valid_dns_label(label: &str) -> bool {
    let bytes = label.as_bytes();
    if bytes.is_empty() || bytes.len() > 63 {
        return false;
    }
    let Some((&first, rest)) = bytes.split_first() else {
        return false;
    };
    if !(first.is_ascii_lowercase() || first.is_ascii_digit()) {
        return false;
    }
    let Some((&last, middle)) = rest.split_last() else {
        return true;
    };
    (last.is_ascii_lowercase() || last.is_ascii_digit())
        && middle
            .iter()
            .all(|b| b.is_ascii_lowercase() || b.is_ascii_digit() || *b == b'-')
}

fn is_valid_internal_dns_name(name: &str) -> bool {
    if name.is_empty() || name.len() > 253 {
        return false;
    }
    if name.starts_with('.') || name.ends_with('.') || name.contains("..") {
        return false;
    }
    // Reject bare IPv4 literals or all-numeric single-label names.
    if name.bytes().all(|b| b.is_ascii_digit() || b == b'.') {
        return false;
    }
    if !name.split('.').all(is_valid_dns_label) {
        return false;
    }
    if name.contains('.') {
        ALLOWED_INTERNAL_DNS_SUFFIXES
            .iter()
            .any(|suffix| name.ends_with(suffix))
    } else {
        true
    }
}

#[derive(Debug, Clone, Copy)]
enum ParsedNet {
    V4 { addr: u32, prefix: u8 },
    V6 { addr: u128, prefix: u8 },
}

impl ParsedNet {
    fn ipv4_mask(prefix: u8) -> u32 {
        if prefix == 0 {
            0
        } else {
            u32::MAX << (32 - prefix)
        }
    }

    fn ipv6_mask(prefix: u8) -> u128 {
        if prefix == 0 {
            0
        } else {
            u128::MAX << (128 - prefix)
        }
    }

    fn covers(self, target: Self) -> bool {
        match (self, target) {
            (
                Self::V4 {
                    addr: self_addr,
                    prefix: self_prefix,
                },
                Self::V4 {
                    addr: target_addr,
                    prefix: target_prefix,
                },
            ) => {
                if self_prefix > target_prefix {
                    return false;
                }
                let mask = Self::ipv4_mask(self_prefix);
                (target_addr & mask) == (self_addr & mask)
            }
            (
                Self::V6 {
                    addr: self_addr,
                    prefix: self_prefix,
                },
                Self::V6 {
                    addr: target_addr,
                    prefix: target_prefix,
                },
            ) => {
                if self_prefix > target_prefix {
                    return false;
                }
                let mask = Self::ipv6_mask(self_prefix);
                (target_addr & mask) == (self_addr & mask)
            }
            _ => false,
        }
    }
}

fn parse_cidr(raw: &str, allow_bare_ip: bool, allow_zero_prefix: bool) -> Option<ParsedNet> {
    let trimmed = raw.trim();
    if let Some((addr_str, prefix_str)) = trimmed.split_once('/') {
        if addr_str.is_empty() || prefix_str.is_empty() || prefix_str.contains('/') {
            return None;
        }
        // Reject leading '+' / non-digit chars in prefix.
        if !prefix_str.bytes().all(|b| b.is_ascii_digit()) {
            return None;
        }
        let prefix = prefix_str.parse::<u8>().ok()?;
        if !allow_zero_prefix && prefix == 0 {
            return None;
        }
        if let Ok(ip) = addr_str.parse::<std::net::Ipv4Addr>() {
            if prefix > 32 {
                return None;
            }
            let addr = u32::from(ip);
            let mask = ParsedNet::ipv4_mask(prefix);
            if (addr & !mask) != 0 {
                return None;
            }
            Some(ParsedNet::V4 { addr, prefix })
        } else if let Ok(ip) = addr_str.parse::<std::net::Ipv6Addr>() {
            if prefix > 128 {
                return None;
            }
            let addr = u128::from(ip);
            let mask = ParsedNet::ipv6_mask(prefix);
            if (addr & !mask) != 0 {
                return None;
            }
            Some(ParsedNet::V6 { addr, prefix })
        } else {
            None
        }
    } else if allow_bare_ip {
        if let Ok(ip) = trimmed.parse::<std::net::Ipv4Addr>() {
            Some(ParsedNet::V4 {
                addr: u32::from(ip),
                prefix: 32,
            })
        } else if let Ok(ip) = trimmed.parse::<std::net::Ipv6Addr>() {
            Some(ParsedNet::V6 {
                addr: u128::from(ip),
                prefix: 128,
            })
        } else {
            None
        }
    } else {
        None
    }
}

/// Validates `AUD-16` deny-by-default job network policy.
///
/// NOTE: For `multi_service` jobs, the job's own isolated internal vSwitch
/// `subnet_cidr` sits inside RFC 1918 (e.g. `10.200.1.0/24`), and `deny_cidrs`
/// enforces blocking of all RFC 1918/private/link-local/IMDS/loopback/multicast
/// ranges *outside* the job's own subnet per `AUD-16`.
fn validate_network(mode: JobMode, net: &JobNetworkPolicy) -> Result<(), JobValidationError> {
    if net.default_gateway {
        return Err(JobValidationError::NetworkPolicyViolation(
            "default_gateway must be false".to_owned(),
        ));
    }
    if net.nat_enabled {
        return Err(JobValidationError::NetworkPolicyViolation(
            "nat_enabled must be false".to_owned(),
        ));
    }
    if net.allow_external_dns {
        return Err(JobValidationError::NetworkPolicyViolation(
            "allow_external_dns must be false".to_owned(),
        ));
    }

    match mode {
        JobMode::SingleService => {
            if net.mode != JobNetworkMode::ZeroNics {
                return Err(JobValidationError::NetworkPolicyViolation(
                    "single_service jobs must use mode `zero_nics`".to_owned(),
                ));
            }
            if !net.dns_names.is_empty() {
                return Err(JobValidationError::NetworkPolicyViolation(
                    "single_service jobs must declare zero dns_names".to_owned(),
                ));
            }
            if net.subnet_cidr.is_some() {
                return Err(JobValidationError::NetworkPolicyViolation(
                    "zero_nics jobs must not declare subnet_cidr".to_owned(),
                ));
            }
        }
        JobMode::MultiService => {
            if net.mode != JobNetworkMode::InternalIsolatedVswitch {
                return Err(JobValidationError::NetworkPolicyViolation(
                    "multi_service jobs must use mode `internal_isolated_vswitch`".to_owned(),
                ));
            }
            let Some(subnet) = net.subnet_cidr.as_deref() else {
                return Err(JobValidationError::NetworkPolicyViolation(
                    "multi_service jobs must declare an isolated subnet_cidr".to_owned(),
                ));
            };
            if parse_cidr(subnet, false, false).is_none() {
                return Err(JobValidationError::NetworkPolicyViolation(format!(
                    "invalid strict subnet_cidr `{subnet}` (must have prefix > 0 and no host bits)"
                )));
            }
            if net.dns_names.len() > JOB_MAX_DNS_NAMES {
                return Err(JobValidationError::NetworkPolicyViolation(format!(
                    "dns_names length {} exceeds maximum {JOB_MAX_DNS_NAMES}",
                    net.dns_names.len()
                )));
            }
            let mut seen_dns = BTreeSet::new();
            for dns in &net.dns_names {
                if !is_valid_internal_dns_name(dns) {
                    return Err(JobValidationError::NetworkPolicyViolation(format!(
                        "external or invalid dns_name rejected: `{dns}`"
                    )));
                }
                if !seen_dns.insert(dns.as_str()) {
                    return Err(JobValidationError::NetworkPolicyViolation(format!(
                        "duplicate dns_name `{dns}`"
                    )));
                }
            }
            let mut parsed_denies = Vec::with_capacity(net.deny_cidrs.len());
            for entry in &net.deny_cidrs {
                let Some(parsed) = parse_cidr(entry, true, true) else {
                    return Err(JobValidationError::NetworkPolicyViolation(format!(
                        "invalid deny_cidrs entry `{entry}`"
                    )));
                };
                parsed_denies.push(parsed);
            }
            for (group, accepted) in REQUIRED_DENY_GROUPS {
                let Some(canonical) = accepted
                    .iter()
                    .find_map(|entry| parse_cidr(entry, true, true))
                else {
                    return Err(JobValidationError::NetworkPolicyViolation(format!(
                        "internal error: invalid canonical AUD-16 block `{group}`"
                    )));
                };
                if !parsed_denies.iter().any(|net| net.covers(canonical)) {
                    return Err(JobValidationError::NetworkPolicyViolation(format!(
                        "multi_service deny_cidrs missing required AUD-16 block `{group}`"
                    )));
                }
            }
        }
    }
    Ok(())
}

fn validate_services(
    mode: JobMode,
    services: &[JobServiceSpec],
    vm_memory_mb: u64,
) -> Result<(), JobValidationError> {
    match mode {
        JobMode::SingleService => {
            if services.len() > 1 {
                return Err(JobValidationError::ServicePolicyViolation(
                    "single_service jobs allow at most 1 service entry".to_owned(),
                ));
            }
        }
        JobMode::MultiService => {
            if services.is_empty() || services.len() > JOB_MAX_MULTI_SERVICES {
                return Err(JobValidationError::ServicePolicyViolation(format!(
                    "multi_service jobs require 1..={JOB_MAX_MULTI_SERVICES} services, got {}",
                    services.len()
                )));
            }
        }
    }

    let mut seen_names = BTreeSet::new();
    let mut seen_ports = BTreeSet::new();
    let mut total_memory_mb = 0u64;
    for svc in services {
        if !is_valid_service_name(&svc.name) {
            return Err(JobValidationError::InvalidIdentifier {
                field: "services.name",
                value: svc.name.clone(),
            });
        }
        if !seen_names.insert(svc.name.clone()) {
            return Err(JobValidationError::ServicePolicyViolation(format!(
                "duplicate service name `{}`",
                svc.name
            )));
        }
        if svc.memory_mb < JOB_MIN_MEMORY_MB || svc.memory_mb > JOB_MAX_MEMORY_MB {
            return Err(JobValidationError::ServicePolicyViolation(format!(
                "service `{}` memory_mb must be in {JOB_MIN_MEMORY_MB}..={JOB_MAX_MEMORY_MB}",
                svc.name
            )));
        }
        if let Some(port) = svc.port {
            if port == 0 {
                return Err(JobValidationError::ServicePolicyViolation(format!(
                    "service `{}` port must be in 1..=65535",
                    svc.name
                )));
            }
            if !seen_ports.insert(port) {
                return Err(JobValidationError::ServicePolicyViolation(format!(
                    "duplicate service port {port}"
                )));
            }
        }
        total_memory_mb = total_memory_mb
            .checked_add(svc.memory_mb)
            .ok_or_else(|| JobValidationError::ServicePolicyViolation("memory overflow".into()))?;
    }

    if total_memory_mb > JOB_MAX_MEMORY_MB {
        return Err(JobValidationError::ServicePolicyViolation(format!(
            "sum of service memory ({total_memory_mb} MiB) exceeds {JOB_MAX_MEMORY_MB} MiB ceiling"
        )));
    }
    if total_memory_mb > vm_memory_mb {
        return Err(JobValidationError::ServicePolicyViolation(format!(
            "sum of service memory ({total_memory_mb} MiB) exceeds VM memory_mb ({vm_memory_mb} MiB)"
        )));
    }
    Ok(())
}

fn validate_live_preview(
    preview: LivePreviewSpec,
    network_mode: JobNetworkMode,
) -> Result<(), JobValidationError> {
    if network_mode != JobNetworkMode::ZeroNics {
        return Err(JobValidationError::LivePreviewViolation(
            "live_preview requires network.mode == `zero_nics`".to_owned(),
        ));
    }
    if preview.transport != LivePreviewTransport::VsockLoopback {
        return Err(JobValidationError::LivePreviewViolation(
            "live_preview transport must be `vsock_loopback`".to_owned(),
        ));
    }
    if preview.guest_port < LIVE_PREVIEW_MIN_PORT {
        return Err(JobValidationError::LivePreviewViolation(format!(
            "guest_port {} must be in {LIVE_PREVIEW_MIN_PORT}..=65535",
            preview.guest_port
        )));
    }
    if preview.ttl_seconds == 0 || preview.ttl_seconds > LIVE_PREVIEW_MAX_TTL_SECONDS {
        return Err(JobValidationError::LivePreviewViolation(format!(
            "ttl_seconds {} must be in 1..={LIVE_PREVIEW_MAX_TTL_SECONDS}",
            preview.ttl_seconds
        )));
    }
    Ok(())
}

/// Parses a JSON string into a [`JobDescriptor`] (rejecting unknown fields).
///
/// # Errors
///
/// Returns [`JobValidationError::ParseError`] if deserialization fails.
pub fn parse_job_descriptor(raw: &str) -> Result<JobDescriptor, JobValidationError> {
    serde_json::from_str(raw).map_err(|err| JobValidationError::ParseError(err.to_string()))
}

/// Validates a [`JobDescriptor`] against all `04.1`, `GAP-24`, `GAP-26`, and
/// `AUD-16` fail-closed policies.
///
/// # Errors
///
/// Returns [`JobValidationError`] on the first policy violation.
pub fn validate_job_descriptor(descriptor: &JobDescriptor) -> Result<(), JobValidationError> {
    if descriptor.schema_version != JOB_CONTRACT_SCHEMA_VERSION {
        return Err(JobValidationError::UnsupportedSchemaVersion(
            descriptor.schema_version.clone(),
        ));
    }
    validate_opaque_id("job_id", &descriptor.job_id)?;
    validate_opaque_id("workspace_id", &descriptor.workspace_id)?;
    validate_opaque_id("installation_id", &descriptor.installation_id)?;
    validate_opaque_id("pack_id", &descriptor.pack_id)?;
    // Topology is enum-constrained to SiblingVm at serde level (GAP-24).
    let _ = descriptor.topology;
    validate_toolchain_digest(&descriptor.toolchain_digest)?;
    validate_ro_snapshot_path("input_snapshot_path", &descriptor.input_snapshot_path)?;
    if let Some(deps) = descriptor.deps_bundle_path.as_deref() {
        validate_ro_snapshot_path("deps_bundle_path", deps)?;
    }
    validate_resources(&descriptor.resources)?;
    validate_network(descriptor.mode, &descriptor.network)?;
    validate_services(
        descriptor.mode,
        &descriptor.services,
        descriptor.resources.memory_mb,
    )?;
    if let Some(preview) = descriptor.live_preview {
        validate_live_preview(preview, descriptor.network.mode)?;
    }
    Ok(())
}

#[cfg(test)]
#[allow(clippy::unwrap_used, clippy::expect_used, clippy::panic)]
mod tests {
    use super::*;

    fn valid_single_service() -> JobDescriptor {
        JobDescriptor {
            schema_version: JOB_CONTRACT_SCHEMA_VERSION.to_owned(),
            job_id: "job-alpha-01".to_owned(),
            workspace_id: "ws-demo-01".to_owned(),
            installation_id: "inst-alpha".to_owned(),
            topology: JobTopology::SiblingVm,
            mode: JobMode::SingleService,
            pack_id: "rust-1.101".to_owned(),
            toolchain_digest: format!("sha256:{}", "a".repeat(64)),
            input_snapshot_path: "snapshots/ws-demo-01/input.tar".to_owned(),
            deps_bundle_path: Some("deps/cargo-vendor.tar".to_owned()),
            resources: JobResourceBudget {
                uid: 65_534,
                gid: 65_534,
                swap_mb: 0,
                pids_max: 256,
                nofile_soft: 1_024,
                nofile_hard: 2_048,
                nproc: 512,
                core_bytes: 0,
                fsize_mb: 64,
                tmp_mb: 64,
                tmp_exec: true,
                vcpus: 2,
                memory_mb: 1_024,
                timeout_seconds: 60,
                max_output_bytes: JOB_MAX_OUTPUT_BYTES,
            },
            network: JobNetworkPolicy {
                mode: JobNetworkMode::ZeroNics,
                default_gateway: false,
                nat_enabled: false,
                allow_external_dns: false,
                subnet_cidr: None,
                deny_cidrs: Vec::new(),
                dns_names: Vec::new(),
            },
            services: vec![JobServiceSpec {
                name: "runner".to_owned(),
                memory_mb: 512,
                port: None,
            }],
            live_preview: Some(LivePreviewSpec {
                transport: LivePreviewTransport::VsockLoopback,
                guest_port: 3_000,
                ttl_seconds: 300,
            }),
        }
    }

    fn valid_multi_service() -> JobDescriptor {
        let mut d = valid_single_service();
        d.mode = JobMode::MultiService;
        d.resources.memory_mb = 2_048;
        d.network = JobNetworkPolicy {
            mode: JobNetworkMode::InternalIsolatedVswitch,
            default_gateway: false,
            nat_enabled: false,
            allow_external_dns: false,
            subnet_cidr: Some("10.200.1.0/24".to_owned()),
            deny_cidrs: canonical_multi_service_deny_cidrs(),
            dns_names: vec!["api.job.internal".to_owned(), "db.job.internal".to_owned()],
        };
        d.services = vec![
            JobServiceSpec {
                name: "api".to_owned(),
                memory_mb: 1_024,
                port: Some(8_080),
            },
            JobServiceSpec {
                name: "db".to_owned(),
                memory_mb: 1_024,
                port: Some(5_432),
            },
        ];
        d.live_preview = None;
        d
    }

    #[test]
    fn valid_single_and_multi_service_descriptors_pass() {
        assert!(validate_job_descriptor(&valid_single_service()).is_ok());
        assert!(validate_job_descriptor(&valid_multi_service()).is_ok());
    }

    #[test]
    fn rejects_nested_virt_topology_and_unknown_fields() {
        let mut val = serde_json::to_value(valid_single_service()).unwrap();
        val.as_object_mut()
            .unwrap()
            .insert("topology".to_owned(), serde_json::json!("nested_vm"));
        assert!(parse_job_descriptor(&val.to_string()).is_err());

        let mut extra = serde_json::to_value(valid_single_service()).unwrap();
        extra
            .as_object_mut()
            .unwrap()
            .insert("privileged".to_owned(), serde_json::json!(true));
        assert!(parse_job_descriptor(&extra.to_string()).is_err());
    }

    #[test]
    fn rejects_unpinned_toolchain_digest_and_bad_schema_version() {
        let mut d = valid_single_service();
        d.toolchain_digest = "rust:latest".to_owned();
        assert!(matches!(
            validate_job_descriptor(&d),
            Err(JobValidationError::InvalidToolchainDigest(_))
        ));

        d = valid_single_service();
        d.toolchain_digest = format!("sha256:{}", "A".repeat(64));
        assert!(matches!(
            validate_job_descriptor(&d),
            Err(JobValidationError::InvalidToolchainDigest(_))
        ));

        d = valid_single_service();
        d.schema_version = "2.0.0".to_owned();
        assert!(matches!(
            validate_job_descriptor(&d),
            Err(JobValidationError::UnsupportedSchemaVersion(_))
        ));
    }

    #[test]
    fn rejects_unsafe_mount_paths() {
        for bad in [
            "",
            r"C:\Users\alice\repo",
            "/etc/passwd",
            r"\\server\share\repo",
            r"\\?\C:\repo",
            "snapshots/../secrets",
            "snapshots/file.txt:stream",
            "snapshots/.ssh/id_rsa",
            "snapshots/cert.pem",
            "snapshots/.env",
            "snapshots/CON.txt",
            "snapshots/CONIN$",
            "snapshots/CONOUT$.txt",
            "snapshots/CLOCK$",
            "snapshots/COM0",
            "snapshots/LPT0.log",
            "snapshots/COM\u{00B9}",
            "snapshots/LPT\u{00B2}.txt",
            "snapshots/CON .txt",
            "snapshots/nul .dat",
            "snapshots/trailing.",
            "snapshots/trailing ",
            "snapshots/a\\b",
        ] {
            let mut d = valid_single_service();
            d.input_snapshot_path = bad.to_owned();
            assert!(
                matches!(
                    validate_job_descriptor(&d),
                    Err(JobValidationError::InvalidMountPath { .. })
                ),
                "expected rejection for `{bad}`"
            );
        }

        // Non-BMP UTF-16 length >= 240 must be rejected even when chars() < 240.
        let mut d_utf16 = valid_single_service();
        d_utf16.input_snapshot_path = "😀".repeat(239);
        assert!(d_utf16.input_snapshot_path.chars().count() < 240);
        assert!(d_utf16.input_snapshot_path.encode_utf16().count() >= 240);
        assert!(matches!(
            validate_job_descriptor(&d_utf16),
            Err(JobValidationError::InvalidMountPath { .. })
        ));

        // Double dots inside a filename (not a traversal segment) are allowed.
        let mut d_dots = valid_single_service();
        d_dots.input_snapshot_path = "snapshots/v1..v2.tar".to_owned();
        assert!(validate_job_descriptor(&d_dots).is_ok());
    }

    #[test]
    fn enforces_vm_isolation_parity_floors() {
        type Mutator = Box<dyn FnOnce(&mut JobResourceBudget)>;
        let cases: Vec<(&str, Mutator)> = vec![
            ("uid", Box::new(|r| r.uid = 0)),
            ("gid", Box::new(|r| r.gid = 1000)),
            ("swap_mb", Box::new(|r| r.swap_mb = 128)),
            ("pids_max_0", Box::new(|r| r.pids_max = 0)),
            ("pids_max_high", Box::new(|r| r.pids_max = 257)),
            ("nofile_soft", Box::new(|r| r.nofile_soft = 2048)),
            ("nofile_hard", Box::new(|r| r.nofile_hard = 4096)),
            ("nproc", Box::new(|r| r.nproc = 1024)),
            ("core_bytes", Box::new(|r| r.core_bytes = 1)),
            ("fsize_mb", Box::new(|r| r.fsize_mb = 65)),
            ("tmp_mb", Box::new(|r| r.tmp_mb = 65)),
            ("tmp_exec", Box::new(|r| r.tmp_exec = false)),
            ("vcpus", Box::new(|r| r.vcpus = 5)),
            ("memory_low", Box::new(|r| r.memory_mb = 32)),
            ("memory_high", Box::new(|r| r.memory_mb = 3_073)),
            ("timeout", Box::new(|r| r.timeout_seconds = 61)),
            (
                "output",
                Box::new(|r| r.max_output_bytes = JOB_MAX_OUTPUT_BYTES + 1),
            ),
        ];
        for (label, mutate) in cases {
            let mut d = valid_single_service();
            mutate(&mut d.resources);
            assert!(
                matches!(
                    validate_job_descriptor(&d),
                    Err(JobValidationError::ResourcePolicyViolation { .. })
                ),
                "expected rejection for `{label}`"
            );
        }
    }

    #[test]
    fn enforces_aud16_network_and_service_policies() {
        let mut s = valid_single_service();
        s.network.mode = JobNetworkMode::InternalIsolatedVswitch;
        assert!(matches!(
            validate_job_descriptor(&s),
            Err(JobValidationError::NetworkPolicyViolation(_))
        ));

        let mut s2 = valid_single_service();
        s2.network.dns_names = vec!["api".to_owned()];
        assert!(matches!(
            validate_job_descriptor(&s2),
            Err(JobValidationError::NetworkPolicyViolation(_))
        ));

        // Multi-service missing Azure IMDS deny entry fails (not covered by 169.254.0.0/16).
        let mut m = valid_multi_service();
        m.network
            .deny_cidrs
            .retain(|c| !c.starts_with("168.63.129.16"));
        assert!(matches!(
            validate_job_descriptor(&m),
            Err(JobValidationError::NetworkPolicyViolation(_))
        ));

        // Multi-service missing both link-local and AWS/GCP IMDS fails.
        let mut m_imds = valid_multi_service();
        m_imds
            .network
            .deny_cidrs
            .retain(|c| !c.starts_with("169.254.0.0") && !c.starts_with("169.254.169.254"));
        assert!(matches!(
            validate_job_descriptor(&m_imds),
            Err(JobValidationError::NetworkPolicyViolation(_))
        ));

        // Superset CIDR (10.0.0.0/7 covering 10.0.0.0/8) passes; garbage entry fails.
        let mut m_super = valid_multi_service();
        for c in &mut m_super.network.deny_cidrs {
            if c == "10.0.0.0/8" {
                *c = "10.0.0.0/7".to_owned();
            }
        }
        assert!(validate_job_descriptor(&m_super).is_ok());
        m_super.network.deny_cidrs.push("not-a-cidr".to_owned());
        assert!(matches!(
            validate_job_descriptor(&m_super),
            Err(JobValidationError::NetworkPolicyViolation(_))
        ));

        // Strict subnet_cidr rejects host bits and prefix 0.
        for bad_subnet in ["10.200.1.5/24", "0.0.0.0/0", "not-a-cidr"] {
            let mut m_sub = valid_multi_service();
            m_sub.network.subnet_cidr = Some(bad_subnet.to_owned());
            assert!(
                matches!(
                    validate_job_descriptor(&m_sub),
                    Err(JobValidationError::NetworkPolicyViolation(_))
                ),
                "expected rejection for subnet `{bad_subnet}`"
            );
        }

        // Invalid internal DNS names (double dot, label leading/trailing dash, external, IPv4).
        for bad_dns in [
            "evil.example.com",
            "a..internal",
            "a.-b.internal",
            "-a.internal",
            "a-.internal",
            "127.0.0.1",
        ] {
            let mut m2 = valid_multi_service();
            m2.network.dns_names = vec![bad_dns.to_owned()];
            assert!(
                matches!(
                    validate_job_descriptor(&m2),
                    Err(JobValidationError::NetworkPolicyViolation(_))
                ),
                "expected rejection for dns `{bad_dns}`"
            );
        }

        // Duplicate DNS names fail.
        let mut m_dup_dns = valid_multi_service();
        m_dup_dns.network.dns_names =
            vec!["api.job.internal".to_owned(), "api.job.internal".to_owned()];
        assert!(matches!(
            validate_job_descriptor(&m_dup_dns),
            Err(JobValidationError::NetworkPolicyViolation(_))
        ));

        // Multi-service with default gateway or NAT fails.
        let mut m3 = valid_multi_service();
        m3.network.default_gateway = true;
        assert!(validate_job_descriptor(&m3).is_err());

        let mut m4 = valid_multi_service();
        m4.network.nat_enabled = true;
        assert!(validate_job_descriptor(&m4).is_err());
    }

    #[test]
    fn enforces_job_service_and_identifier_policies() {
        // Duplicate service ports fail (M3), and memory_mb < 64 fails.
        let mut m_dup_port = valid_multi_service();
        if let Some(svc) = m_dup_port.services.get_mut(1) {
            svc.port = Some(8_080);
        }
        assert!(matches!(
            validate_job_descriptor(&m_dup_port),
            Err(JobValidationError::ServicePolicyViolation(_))
        ));

        let mut m_low_mem = valid_single_service();
        if let Some(svc) = m_low_mem.services.get_mut(0) {
            svc.memory_mb = 32;
        }
        assert!(matches!(
            validate_job_descriptor(&m_low_mem),
            Err(JobValidationError::ServicePolicyViolation(_))
        ));

        // OpaqueId rejects trailing `-`/`_`; services.name enforces lowercase kebab.
        let mut bad_id = valid_single_service();
        bad_id.job_id = "job-alpha-".to_owned();
        assert!(matches!(
            validate_job_descriptor(&bad_id),
            Err(JobValidationError::InvalidIdentifier {
                field: "job_id",
                ..
            })
        ));
        let mut bad_svc_name = valid_single_service();
        if let Some(svc) = bad_svc_name.services.get_mut(0) {
            svc.name = "Api_Svc".to_owned();
        }
        assert!(matches!(
            validate_job_descriptor(&bad_svc_name),
            Err(JobValidationError::InvalidIdentifier {
                field: "services.name",
                ..
            })
        ));

        // Multi-service with > 6 services fails.
        let mut m5 = valid_multi_service();
        m5.resources.memory_mb = 3_072;
        m5.services = (0..7)
            .map(|i| JobServiceSpec {
                name: format!("svc-{i}"),
                memory_mb: 128,
                port: None,
            })
            .collect();
        assert!(matches!(
            validate_job_descriptor(&m5),
            Err(JobValidationError::ServicePolicyViolation(_))
        ));

        // Multi-service with sum RAM > 3072 fails.
        let mut m6 = valid_multi_service();
        m6.resources.memory_mb = 3_072;
        m6.services = vec![
            JobServiceSpec {
                name: "a".to_owned(),
                memory_mb: 2_000,
                port: None,
            },
            JobServiceSpec {
                name: "b".to_owned(),
                memory_mb: 1_200,
                port: None,
            },
        ];
        assert!(matches!(
            validate_job_descriptor(&m6),
            Err(JobValidationError::ServicePolicyViolation(_))
        ));
    }

    #[test]
    fn enforces_gap26_live_preview_policy() {
        let mut m = valid_multi_service();
        m.live_preview = Some(LivePreviewSpec {
            transport: LivePreviewTransport::VsockLoopback,
            guest_port: 3_000,
            ttl_seconds: 60,
        });
        assert!(matches!(
            validate_job_descriptor(&m),
            Err(JobValidationError::LivePreviewViolation(_))
        ));

        let mut s = valid_single_service();
        s.live_preview = Some(LivePreviewSpec {
            transport: LivePreviewTransport::VsockLoopback,
            guest_port: 80,
            ttl_seconds: 60,
        });
        assert!(matches!(
            validate_job_descriptor(&s),
            Err(JobValidationError::LivePreviewViolation(_))
        ));

        s.live_preview = Some(LivePreviewSpec {
            transport: LivePreviewTransport::VsockLoopback,
            guest_port: 3_000,
            ttl_seconds: 901,
        });
        assert!(matches!(
            validate_job_descriptor(&s),
            Err(JobValidationError::LivePreviewViolation(_))
        ));
    }
}

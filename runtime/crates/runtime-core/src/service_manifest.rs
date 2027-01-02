//! Trusted VM service manifest parsing, policy validation, and topological
//! startup ordering (`03.1`, `GAP-20`, `GAP-23`, `AUD-18`).

use std::cmp::Reverse;
use std::collections::{BTreeMap, BTreeSet, BinaryHeap};

use serde::{Deserialize, Serialize};
use thiserror::Error;

use crate::protocol::{is_valid_sha256_hex, TopologyProfile};

/// Canonical in-VM PID 1 supervisor.
pub const PID1_SUPERVISOR_S6: &str = "s6-overlay";
/// Hard memory ceiling (MiB) for the `company-lite` Trusted VM profile.
pub const COMPANY_LITE_HARD_MAX_VM_MEMORY_MB: u64 = 6_144;
/// Reference host RAM (MiB) used to verify `company-lite` headroom.
pub const COMPANY_LITE_HOST_RAM_MB: u64 = 16_384;
/// Minimum host RAM headroom (MiB) that must remain free for `company-lite`.
pub const MIN_COMPANY_LITE_HOST_HEADROOM_MB: u64 = 2_048;
/// Forbidden container/WSL executables inside the Trusted VM (`03.1`, `AUD-18`).
pub const FORBIDDEN_EXECUTABLES: &[&str] = &[
    "docker",
    "docker.exe",
    "docker-compose",
    "docker-compose.exe",
    "wsl",
    "wsl.exe",
    "podman",
    "podman.exe",
];

/// Logical tier of a supervised Trusted VM service.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum ServiceTier {
    Data,
    Control,
    Api,
    Worker,
    Observability,
    Audit,
}

/// Disposition of a service excluded from the Trusted VM memory budget.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum ExcludedServiceDisposition {
    Retired,
    Host,
}

/// Health check probe mechanism.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum HealthCheckType {
    Tcp,
    Http,
    Exec,
}

/// Loopback health-check specification.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct HealthCheckSpec {
    #[serde(rename = "type")]
    pub kind: HealthCheckType,
    pub target: String,
    pub interval_ms: u64,
    pub timeout_ms: u64,
    pub retries: u32,
}

/// Hard cgroup v2 memory limits (`memory_swap_max_bytes` must be `0`).
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CgroupLimits {
    pub memory_max_mb: u64,
    pub memory_swap_max_bytes: u64,
}

/// Crash-restart budget and backoff policy.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RestartPolicy {
    pub max_restarts: u32,
    pub window_seconds: u64,
    pub backoff_ms: u64,
}

/// `AUD-18` hermetic double-build verification metadata.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct HermeticBuildMetadata {
    pub source_date_epoch: u64,
    pub normalized_uid_gid: String,
    pub fixed_fs_uuid: String,
    pub double_build_sha256_verified: bool,
    pub build_a_sha256: String,
    pub build_b_sha256: String,
}

/// Retired or host-side service accounted for at `0 MB` in the Trusted VM.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RetiredOrHostService {
    pub name: String,
    pub disposition: ExcludedServiceDisposition,
    pub memory_mb: u64,
    pub reason: String,
}

/// Single supervised service entry inside a [`ServiceManifest`].
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
#[allow(clippy::struct_excessive_bools)]
pub struct ServiceEntry {
    pub name: String,
    pub tier: ServiceTier,
    pub executable: String,
    pub args: Vec<String>,
    pub version: String,
    pub digest_sha256: String,
    pub user: String,
    pub group: String,
    pub working_dir: String,
    pub data_dir: String,
    pub depends_on: Vec<String>,
    pub health_check: HealthCheckSpec,
    pub cgroup: CgroupLimits,
    pub restart_policy: RestartPolicy,
    pub shutdown_phase: u8,
    pub shutdown_deadline_ms: u64,
    pub loopback_only: bool,
    pub enabled: bool,
    pub migration_owner: bool,
    pub scheduler_owner: bool,
    pub env_allowlist: Vec<String>,
}

/// Top-level Trusted VM service manifest.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ServiceManifest {
    pub profile: TopologyProfile,
    pub pid1_supervisor: String,
    pub kernel_and_pid1_overhead_mb: u64,
    pub headroom_buffer_mb: u64,
    pub vm_memory_cap_mb: u64,
    pub hard_max_vm_memory_mb: u64,
    pub hermetic_build: HermeticBuildMetadata,
    pub retired_or_host_services: Vec<RetiredOrHostService>,
    pub services: Vec<ServiceEntry>,
}

/// Concise validated summary suitable for CLI reporting.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct ManifestSummary {
    pub profile: TopologyProfile,
    pub resident_services: usize,
    pub enabled_services: usize,
    pub resident_memory_mb: u64,
    pub vm_memory_cap_mb: u64,
    pub hard_max_vm_memory_mb: u64,
    pub startup_order: Vec<String>,
    pub migration_owner: String,
    pub scheduler_owner: Option<String>,
    pub hermetic_verified: bool,
}

/// Errors produced when parsing or validating a [`ServiceManifest`].
#[derive(Debug, Error, PartialEq, Eq)]
pub enum ManifestError {
    #[error("failed to parse service manifest JSON: {0}")]
    Parse(String),
    #[error("invalid pid1_supervisor `{0}`; expected `s6-overlay`")]
    InvalidSupervisor(String),
    #[error("service manifest must define at least one service")]
    EmptyServices,
    #[error("duplicate service name `{0}`")]
    DuplicateService(String),
    #[error("forbidden executable `{executable}` configured for service `{service}`")]
    ForbiddenExecutable { service: String, executable: String },
    #[error("service `{0}` must set cgroup.memory_swap_max_bytes to 0")]
    SwapEnabled(String),
    #[error("service `{0}` must set cgroup.memory_max_mb > 0")]
    ZeroServiceMemory(String),
    #[error("service `{0}` must set loopback_only to true")]
    NonLoopbackService(String),
    #[error("service `{service}` has invalid shutdown_phase {phase}; expected 1..=5")]
    InvalidShutdownPhase { service: String, phase: u8 },
    #[error("service `{0}` must set shutdown_deadline_ms within 100..=12000")]
    InvalidShutdownDeadline(String),
    #[error("service `{0}` has invalid SHA-256 digest_sha256")]
    InvalidServiceDigest(String),
    #[error("service `{0}` has invalid name; expected ^[a-z][a-z0-9-]{{0,63}}$")]
    InvalidServiceName(String),
    #[error("service `{service}` has empty required field `{field}`")]
    EmptyRequiredField {
        service: String,
        field: &'static str,
    },
    #[error("service `{service}` has unsafe path in `{field}`: {value}")]
    UnsafePath {
        service: String,
        field: &'static str,
        value: String,
    },
    #[error("service `{service}` has duplicate dependency `{dependency}`")]
    DuplicateDependency { service: String, dependency: String },
    #[error("service `{service}` has duplicate env_allowlist entry `{entry}`")]
    DuplicateEnvAllowlistEntry { service: String, entry: String },
    #[error("service `{service}` has invalid health_check: {reason}")]
    InvalidHealthCheck { service: String, reason: String },
    #[error("service `{service}` has invalid restart_policy: {reason}")]
    InvalidRestartPolicy { service: String, reason: String },
    #[error("enabled service `{service}` depends on disabled service `{dependency}`")]
    EnabledDependsOnDisabled { service: String, dependency: String },
    #[error("retired_or_host_services entry has empty `{0}`")]
    InvalidExcludedService(&'static str),
    #[error("service `{service}` has invalid env_allowlist entry `{entry}`")]
    InvalidEnvAllowlistEntry { service: String, entry: String },
    #[error("service `{service}` depends on unknown service `{dependency}`")]
    UnknownDependency { service: String, dependency: String },
    #[error("service `{0}` depends on itself")]
    SelfDependency(String),
    #[error("dependency cycle detected involving: {0}")]
    DependencyCycle(String),
    #[error("expected exactly 1 migration_owner, found {0}")]
    InvalidMigrationOwnerCount(usize),
    #[error("expected at most 1 scheduler_owner, found {0}")]
    InvalidSchedulerOwnerCount(usize),
    #[error("retired or host service `{service}` must have memory_mb == 0, got {memory_mb}")]
    NonZeroExcludedServiceMemory { service: String, memory_mb: u64 },
    #[error("memory budget overflow while summing manifest allocations")]
    MemoryOverflow,
    #[error(
        "vm_memory_cap_mb ({cap_mb} MB) is below required sum ({required_mb} MB) of services + overhead + buffer"
    )]
    UnderBudgetedVmMemory { cap_mb: u64, required_mb: u64 },
    #[error("vm_memory_cap_mb ({cap_mb} MB) exceeds hard_max_vm_memory_mb ({hard_max_mb} MB)")]
    MemoryCapExceeded { cap_mb: u64, hard_max_mb: u64 },
    #[error(
        "company-lite hard_max_vm_memory_mb ({hard_max_mb} MB) exceeds canonical ceiling ({limit_mb} MB)"
    )]
    CompanyLiteHardMaxExceeded { hard_max_mb: u64, limit_mb: u64 },
    #[error(
        "company-lite leaves only {headroom_mb} MB on a 16 GB host; minimum required is {min_mb} MB"
    )]
    InsufficientHostHeadroom { headroom_mb: u64, min_mb: u64 },
    #[error("hermetic build metadata failed AUD-18 verification: {0}")]
    HermeticVerificationFailed(String),
}

/// Parses a JSON string into a [`ServiceManifest`], failing closed on unknown fields.
///
/// # Errors
///
/// Returns [`ManifestError::Parse`] on syntax or schema mismatch.
pub fn parse_manifest(json: &str) -> Result<ServiceManifest, ManifestError> {
    serde_json::from_str(json).map_err(|err| ManifestError::Parse(err.to_string()))
}

fn executable_basename_lower(executable: &str) -> String {
    let trimmed = executable.trim();
    let base = trimmed.rsplit(['/', '\\']).next().unwrap_or(trimmed);
    let without_ads = match base.split_once(':') {
        Some((prefix, _))
            if prefix.len() == 1
                && prefix
                    .as_bytes()
                    .first()
                    .is_some_and(u8::is_ascii_alphabetic) =>
        {
            let rest = base.get(2..).unwrap_or(base);
            rest.split(':').next().unwrap_or(rest)
        }
        Some((prefix, _)) => prefix,
        None => base,
    };
    without_ads.trim_end_matches('.').to_ascii_lowercase()
}

fn extract_first_exec_token(target: &str) -> &str {
    let trimmed = target.trim_start();
    if let Some(after_quote) = trimmed.strip_prefix('"') {
        after_quote.split('"').next().unwrap_or(after_quote)
    } else if let Some(after_quote) = trimmed.strip_prefix('\'') {
        after_quote.split('\'').next().unwrap_or(after_quote)
    } else {
        trimmed.split_whitespace().next().unwrap_or(trimmed)
    }
}

fn is_valid_service_name(name: &str) -> bool {
    let bytes = name.as_bytes();
    if bytes.is_empty() || bytes.len() > 64 {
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

fn is_valid_uid_gid(val: &str) -> bool {
    let Some((uid, gid)) = val.split_once(':') else {
        return false;
    };
    !uid.is_empty()
        && !gid.is_empty()
        && uid.bytes().all(|b| b.is_ascii_digit())
        && gid.bytes().all(|b| b.is_ascii_digit())
}

fn is_valid_fixed_uuid(val: &str) -> bool {
    let bytes = val.as_bytes();
    if bytes.len() != 36 {
        return false;
    }
    for (idx, &b) in bytes.iter().enumerate() {
        if matches!(idx, 8 | 13 | 18 | 23) {
            if b != b'-' {
                return false;
            }
        } else if !(b.is_ascii_digit() || (b'a'..=b'f').contains(&b)) {
            return false;
        }
    }
    true
}

fn has_unsafe_path(raw: &str) -> bool {
    raw.contains('\0') || raw.split(['/', '\\']).any(|seg| seg == "..")
}

fn is_loopback_target(kind: HealthCheckType, target: &str) -> bool {
    match kind {
        HealthCheckType::Tcp => {
            let port_str = target
                .strip_prefix("127.0.0.1:")
                .or_else(|| target.strip_prefix("[::1]:"));
            port_str.is_some_and(|p| p.parse::<u16>().is_ok_and(|port| port > 0))
        }
        HealthCheckType::Http => {
            let rest = target
                .strip_prefix("http://127.0.0.1:")
                .or_else(|| target.strip_prefix("https://127.0.0.1:"))
                .or_else(|| target.strip_prefix("http://[::1]:"))
                .or_else(|| target.strip_prefix("https://[::1]:"));
            let Some(after) = rest else {
                return false;
            };
            let port_part = after.split('/').next().unwrap_or("");
            port_part.parse::<u16>().is_ok_and(|port| port > 0)
        }
        HealthCheckType::Exec => !has_unsafe_path(target),
    }
}

fn is_valid_env_name(entry: &str) -> bool {
    let mut chars = entry.chars();
    let Some(first) = chars.next() else {
        return false;
    };
    if !(first.is_ascii_uppercase() || first == '_') {
        return false;
    }
    chars.all(|c| c.is_ascii_uppercase() || c.is_ascii_digit() || c == '_')
}

fn validate_hermetic_build(build: &HermeticBuildMetadata) -> Result<(), ManifestError> {
    if !build.double_build_sha256_verified {
        return Err(ManifestError::HermeticVerificationFailed(
            "double_build_sha256_verified is false".to_owned(),
        ));
    }
    if !is_valid_sha256_hex(&build.build_a_sha256) {
        return Err(ManifestError::HermeticVerificationFailed(
            "build_a_sha256 is not valid 64-char lowercase hex".to_owned(),
        ));
    }
    if !is_valid_sha256_hex(&build.build_b_sha256) {
        return Err(ManifestError::HermeticVerificationFailed(
            "build_b_sha256 is not valid 64-char lowercase hex".to_owned(),
        ));
    }
    if build.build_a_sha256 != build.build_b_sha256 {
        return Err(ManifestError::HermeticVerificationFailed(
            "build_a_sha256 and build_b_sha256 differ".to_owned(),
        ));
    }
    if !is_valid_uid_gid(&build.normalized_uid_gid) {
        return Err(ManifestError::HermeticVerificationFailed(
            "normalized_uid_gid must match ^[0-9]+:[0-9]+$".to_owned(),
        ));
    }
    if !is_valid_fixed_uuid(&build.fixed_fs_uuid) {
        return Err(ManifestError::HermeticVerificationFailed(
            "fixed_fs_uuid must match lowercase UUID regex".to_owned(),
        ));
    }
    Ok(())
}

/// Computes a deterministic topological startup order using Kahn's algorithm
/// with lexicographical tie-breaking, rejecting unknown references,
/// self-dependencies, duplicates, and cycles.
///
/// # Errors
///
/// Returns [`ManifestError`] on duplicate names, unknown dependencies,
/// self-dependencies, or dependency cycles.
pub fn startup_order(manifest: &ServiceManifest) -> Result<Vec<String>, ManifestError> {
    let mut known = BTreeSet::new();
    for svc in &manifest.services {
        if !known.insert(svc.name.as_str()) {
            return Err(ManifestError::DuplicateService(svc.name.clone()));
        }
    }

    let mut in_degree: BTreeMap<&str, usize> = BTreeMap::new();
    let mut dependents: BTreeMap<&str, Vec<&str>> = BTreeMap::new();
    for svc in &manifest.services {
        in_degree.entry(svc.name.as_str()).or_insert(0);
        dependents.entry(svc.name.as_str()).or_default();
    }

    for svc in &manifest.services {
        let mut seen_deps = BTreeSet::new();
        for dep in &svc.depends_on {
            if dep == &svc.name {
                return Err(ManifestError::SelfDependency(svc.name.clone()));
            }
            if !known.contains(dep.as_str()) {
                return Err(ManifestError::UnknownDependency {
                    service: svc.name.clone(),
                    dependency: dep.clone(),
                });
            }
            if seen_deps.insert(dep.as_str()) {
                if let Some(count) = in_degree.get_mut(svc.name.as_str()) {
                    *count += 1;
                }
                if let Some(list) = dependents.get_mut(dep.as_str()) {
                    list.push(svc.name.as_str());
                }
            }
        }
    }

    let mut ready: BinaryHeap<Reverse<&str>> = BinaryHeap::new();
    for (&name, &deg) in &in_degree {
        if deg == 0 {
            ready.push(Reverse(name));
        }
    }

    let mut order = Vec::with_capacity(manifest.services.len());
    while let Some(Reverse(current)) = ready.pop() {
        order.push(current.to_owned());
        if let Some(children) = dependents.get(current) {
            for &child in children {
                if let Some(deg) = in_degree.get_mut(child) {
                    *deg = deg.saturating_sub(1);
                    if *deg == 0 {
                        ready.push(Reverse(child));
                    }
                }
            }
        }
    }

    if order.len() != manifest.services.len() {
        let blocked: Vec<&str> = in_degree
            .iter()
            .filter_map(|(&name, &deg)| (deg > 0).then_some(name))
            .collect();
        return Err(ManifestError::DependencyCycle(blocked.join(", ")));
    }
    Ok(order)
}

fn validate_health_check(svc: &ServiceEntry) -> Result<(), ManifestError> {
    if svc.health_check.target.trim().is_empty() {
        return Err(ManifestError::InvalidHealthCheck {
            service: svc.name.clone(),
            reason: "target must be non-empty".to_owned(),
        });
    }
    if svc.health_check.interval_ms < 100 {
        return Err(ManifestError::InvalidHealthCheck {
            service: svc.name.clone(),
            reason: "interval_ms must be >= 100".to_owned(),
        });
    }
    if svc.health_check.timeout_ms < 50 {
        return Err(ManifestError::InvalidHealthCheck {
            service: svc.name.clone(),
            reason: "timeout_ms must be >= 50".to_owned(),
        });
    }
    if svc.health_check.retries < 1 {
        return Err(ManifestError::InvalidHealthCheck {
            service: svc.name.clone(),
            reason: "retries must be >= 1".to_owned(),
        });
    }
    if !is_loopback_target(svc.health_check.kind, &svc.health_check.target) {
        return Err(ManifestError::InvalidHealthCheck {
            service: svc.name.clone(),
            reason: format!("target `{}` must be loopback/safe", svc.health_check.target),
        });
    }
    if svc.health_check.kind == HealthCheckType::Exec {
        let token = extract_first_exec_token(&svc.health_check.target);
        let base = executable_basename_lower(token);
        if FORBIDDEN_EXECUTABLES.contains(&base.as_str()) {
            return Err(ManifestError::ForbiddenExecutable {
                service: svc.name.clone(),
                executable: token.to_owned(),
            });
        }
    }
    Ok(())
}

fn validate_service_lists(svc: &ServiceEntry) -> Result<(), ManifestError> {
    let mut seen_deps = BTreeSet::new();
    for dep in &svc.depends_on {
        if dep.trim().is_empty() {
            return Err(ManifestError::EmptyRequiredField {
                service: svc.name.clone(),
                field: "depends_on[]",
            });
        }
        if !seen_deps.insert(dep.as_str()) {
            return Err(ManifestError::DuplicateDependency {
                service: svc.name.clone(),
                dependency: dep.clone(),
            });
        }
    }
    let mut seen_env = BTreeSet::new();
    for env_key in &svc.env_allowlist {
        if !is_valid_env_name(env_key) {
            return Err(ManifestError::InvalidEnvAllowlistEntry {
                service: svc.name.clone(),
                entry: env_key.clone(),
            });
        }
        if !seen_env.insert(env_key.as_str()) {
            return Err(ManifestError::DuplicateEnvAllowlistEntry {
                service: svc.name.clone(),
                entry: env_key.clone(),
            });
        }
    }
    Ok(())
}

fn validate_service_entry(svc: &ServiceEntry) -> Result<(), ManifestError> {
    if !is_valid_service_name(&svc.name) {
        return Err(ManifestError::InvalidServiceName(svc.name.clone()));
    }
    for (field, val) in [
        ("executable", svc.executable.as_str()),
        ("version", svc.version.as_str()),
        ("user", svc.user.as_str()),
        ("group", svc.group.as_str()),
        ("working_dir", svc.working_dir.as_str()),
        ("data_dir", svc.data_dir.as_str()),
    ] {
        if val.trim().is_empty() {
            return Err(ManifestError::EmptyRequiredField {
                service: svc.name.clone(),
                field,
            });
        }
    }
    for (field, val) in [
        ("executable", svc.executable.as_str()),
        ("working_dir", svc.working_dir.as_str()),
        ("data_dir", svc.data_dir.as_str()),
    ] {
        if has_unsafe_path(val) {
            return Err(ManifestError::UnsafePath {
                service: svc.name.clone(),
                field,
                value: val.to_owned(),
            });
        }
    }
    let base = executable_basename_lower(&svc.executable);
    if FORBIDDEN_EXECUTABLES.contains(&base.as_str()) {
        return Err(ManifestError::ForbiddenExecutable {
            service: svc.name.clone(),
            executable: svc.executable.clone(),
        });
    }
    validate_health_check(svc)?;
    if svc.restart_policy.window_seconds < 1 {
        return Err(ManifestError::InvalidRestartPolicy {
            service: svc.name.clone(),
            reason: "window_seconds must be >= 1".to_owned(),
        });
    }
    if svc.restart_policy.backoff_ms < 100 {
        return Err(ManifestError::InvalidRestartPolicy {
            service: svc.name.clone(),
            reason: "backoff_ms must be >= 100".to_owned(),
        });
    }
    if svc.cgroup.memory_swap_max_bytes != 0 {
        return Err(ManifestError::SwapEnabled(svc.name.clone()));
    }
    if svc.cgroup.memory_max_mb == 0 {
        return Err(ManifestError::ZeroServiceMemory(svc.name.clone()));
    }
    if !svc.loopback_only {
        return Err(ManifestError::NonLoopbackService(svc.name.clone()));
    }
    if !(1..=5).contains(&svc.shutdown_phase) {
        return Err(ManifestError::InvalidShutdownPhase {
            service: svc.name.clone(),
            phase: svc.shutdown_phase,
        });
    }
    if !(100..=12_000).contains(&svc.shutdown_deadline_ms) {
        return Err(ManifestError::InvalidShutdownDeadline(svc.name.clone()));
    }
    if !is_valid_sha256_hex(&svc.digest_sha256) {
        return Err(ManifestError::InvalidServiceDigest(svc.name.clone()));
    }
    validate_service_lists(svc)
}

fn validate_enabled_dependencies(manifest: &ServiceManifest) -> Result<(), ManifestError> {
    let enabled_map: BTreeMap<&str, bool> = manifest
        .services
        .iter()
        .map(|s| (s.name.as_str(), s.enabled))
        .collect();
    for svc in &manifest.services {
        if !svc.enabled {
            continue;
        }
        for dep in &svc.depends_on {
            if enabled_map.get(dep.as_str()) == Some(&false) {
                return Err(ManifestError::EnabledDependsOnDisabled {
                    service: svc.name.clone(),
                    dependency: dep.clone(),
                });
            }
        }
    }
    Ok(())
}

fn validate_memory_budgets(
    manifest: &ServiceManifest,
    resident_memory_mb: u64,
) -> Result<(), ManifestError> {
    let required_mb = resident_memory_mb
        .checked_add(manifest.kernel_and_pid1_overhead_mb)
        .and_then(|v| v.checked_add(manifest.headroom_buffer_mb))
        .ok_or(ManifestError::MemoryOverflow)?;
    if manifest.vm_memory_cap_mb < required_mb {
        return Err(ManifestError::UnderBudgetedVmMemory {
            cap_mb: manifest.vm_memory_cap_mb,
            required_mb,
        });
    }
    if manifest.vm_memory_cap_mb > manifest.hard_max_vm_memory_mb {
        return Err(ManifestError::MemoryCapExceeded {
            cap_mb: manifest.vm_memory_cap_mb,
            hard_max_mb: manifest.hard_max_vm_memory_mb,
        });
    }
    if manifest.profile == TopologyProfile::CompanyLite {
        if manifest.hard_max_vm_memory_mb > COMPANY_LITE_HARD_MAX_VM_MEMORY_MB {
            return Err(ManifestError::CompanyLiteHardMaxExceeded {
                hard_max_mb: manifest.hard_max_vm_memory_mb,
                limit_mb: COMPANY_LITE_HARD_MAX_VM_MEMORY_MB,
            });
        }
        let host_headroom_mb = COMPANY_LITE_HOST_RAM_MB.saturating_sub(manifest.vm_memory_cap_mb);
        if host_headroom_mb < MIN_COMPANY_LITE_HOST_HEADROOM_MB {
            return Err(ManifestError::InsufficientHostHeadroom {
                headroom_mb: host_headroom_mb,
                min_mb: MIN_COMPANY_LITE_HOST_HEADROOM_MB,
            });
        }
    }
    Ok(())
}

/// Fully validates a [`ServiceManifest`] against all Phase 03 runtime, memory,
/// ownership, loopback, and hermetic-build invariants, returning a
/// [`ManifestSummary`] including the deterministic startup order.
///
/// # Errors
///
/// Returns the first [`ManifestError`] encountered.
pub fn validate_manifest(manifest: &ServiceManifest) -> Result<ManifestSummary, ManifestError> {
    if manifest.pid1_supervisor != PID1_SUPERVISOR_S6 {
        return Err(ManifestError::InvalidSupervisor(
            manifest.pid1_supervisor.clone(),
        ));
    }
    if manifest.services.is_empty() {
        return Err(ManifestError::EmptyServices);
    }

    for excluded in &manifest.retired_or_host_services {
        if excluded.name.trim().is_empty() {
            return Err(ManifestError::InvalidExcludedService("name"));
        }
        if excluded.reason.trim().is_empty() {
            return Err(ManifestError::InvalidExcludedService("reason"));
        }
        if excluded.memory_mb != 0 {
            return Err(ManifestError::NonZeroExcludedServiceMemory {
                service: excluded.name.clone(),
                memory_mb: excluded.memory_mb,
            });
        }
    }

    let mut resident_memory_mb: u64 = 0;
    let mut enabled_services: usize = 0;
    let mut migration_owners: Vec<&str> = Vec::new();
    let mut scheduler_owners: Vec<&str> = Vec::new();

    for svc in &manifest.services {
        validate_service_entry(svc)?;
        resident_memory_mb = resident_memory_mb
            .checked_add(svc.cgroup.memory_max_mb)
            .ok_or(ManifestError::MemoryOverflow)?;
        if svc.enabled {
            enabled_services += 1;
            if svc.migration_owner {
                migration_owners.push(svc.name.as_str());
            }
            if svc.scheduler_owner {
                scheduler_owners.push(svc.name.as_str());
            }
        }
    }

    if migration_owners.len() != 1 {
        return Err(ManifestError::InvalidMigrationOwnerCount(
            migration_owners.len(),
        ));
    }
    if scheduler_owners.len() > 1 {
        return Err(ManifestError::InvalidSchedulerOwnerCount(
            scheduler_owners.len(),
        ));
    }

    validate_memory_budgets(manifest, resident_memory_mb)?;
    validate_hermetic_build(&manifest.hermetic_build)?;
    let order = startup_order(manifest)?;
    validate_enabled_dependencies(manifest)?;

    let migration_owner = migration_owners.first().map_or_default(|s| (*s).to_owned());
    let scheduler_owner = scheduler_owners.first().map(|s| (*s).to_owned());

    Ok(ManifestSummary {
        profile: manifest.profile,
        resident_services: manifest.services.len(),
        enabled_services,
        resident_memory_mb,
        vm_memory_cap_mb: manifest.vm_memory_cap_mb,
        hard_max_vm_memory_mb: manifest.hard_max_vm_memory_mb,
        startup_order: order,
        migration_owner,
        scheduler_owner,
        hermetic_verified: true,
    })
}

#[cfg(test)]
#[allow(
    clippy::unwrap_used,
    clippy::expect_used,
    clippy::panic,
    clippy::indexing_slicing
)]
mod tests {
    use super::*;

    fn sample_service(name: &str, mem_mb: u64, phase: u8) -> ServiceEntry {
        ServiceEntry {
            name: name.to_owned(),
            tier: ServiceTier::Data,
            executable: format!("/opt/thefactory/bin/{name}"),
            args: vec![],
            version: "1.0.0".to_owned(),
            digest_sha256: "a".repeat(64),
            user: "thefactory".to_owned(),
            group: "thefactory".to_owned(),
            working_dir: "/opt/thefactory".to_owned(),
            data_dir: format!("/var/lib/thefactory/{name}"),
            depends_on: vec![],
            health_check: HealthCheckSpec {
                kind: HealthCheckType::Tcp,
                target: "127.0.0.1:5432".to_owned(),
                interval_ms: 2_000,
                timeout_ms: 500,
                retries: 3,
            },
            cgroup: CgroupLimits {
                memory_max_mb: mem_mb,
                memory_swap_max_bytes: 0,
            },
            restart_policy: RestartPolicy {
                max_restarts: 3,
                window_seconds: 300,
                backoff_ms: 1_000,
            },
            shutdown_phase: phase,
            shutdown_deadline_ms: 1_000,
            loopback_only: true,
            enabled: true,
            migration_owner: false,
            scheduler_owner: false,
            env_allowlist: vec!["FOO_BAR".to_owned()],
        }
    }

    fn sample_manifest() -> ServiceManifest {
        let mut db = sample_service("postgres", 1280, 5);
        db.migration_owner = false;
        let mut orch = sample_service("orchestrator", 768, 4);
        orch.tier = ServiceTier::Control;
        orch.depends_on = vec!["postgres".to_owned()];
        orch.migration_owner = true;
        orch.scheduler_owner = true;
        let mut gw = sample_service("api-gateway", 256, 1);
        gw.tier = ServiceTier::Api;
        gw.depends_on = vec!["orchestrator".to_owned()];
        ServiceManifest {
            profile: TopologyProfile::CompanyLite,
            pid1_supervisor: PID1_SUPERVISOR_S6.to_owned(),
            kernel_and_pid1_overhead_mb: 512,
            headroom_buffer_mb: 192,
            vm_memory_cap_mb: 3_008,
            hard_max_vm_memory_mb: 6_144,
            hermetic_build: HermeticBuildMetadata {
                source_date_epoch: 1_735_689_600,
                normalized_uid_gid: "0:0".to_owned(),
                fixed_fs_uuid: "00000000-0000-4000-8000-000000000001".to_owned(),
                double_build_sha256_verified: true,
                build_a_sha256: "b".repeat(64),
                build_b_sha256: "b".repeat(64),
            },
            retired_or_host_services: vec![RetiredOrHostService {
                name: "docker-proxy".to_owned(),
                disposition: ExcludedServiceDisposition::Retired,
                memory_mb: 0,
                reason: "retired".to_owned(),
            }],
            services: vec![gw, orch, db],
        }
    }

    #[test]
    fn validates_manifest_and_orders_dag_topologically() {
        let m = sample_manifest();
        let summary = validate_manifest(&m).unwrap();
        assert_eq!(
            summary.startup_order,
            vec!["postgres", "orchestrator", "api-gateway"]
        );
        assert_eq!(summary.migration_owner, "orchestrator");
        assert_eq!(summary.scheduler_owner.as_deref(), Some("orchestrator"));
        assert!(summary.hermetic_verified);
    }

    #[test]
    fn rejects_forbidden_docker_wsl_and_podman_executables() {
        for bad in [
            "/usr/bin/docker",
            "C:\\Windows\\System32\\wsl.exe",
            "/usr/bin/docker-compose",
            "/usr/bin/podman",
        ] {
            let mut m = sample_manifest();
            m.services[0].executable = bad.to_owned();
            assert!(matches!(
                validate_manifest(&m),
                Err(ManifestError::ForbiddenExecutable { .. })
            ));
        }
    }

    #[test]
    fn rejects_cycle_swap_non_loopback_and_bad_ownership() {
        let mut cyc = sample_manifest();
        cyc.services[2].depends_on = vec!["api-gateway".to_owned()];
        assert!(matches!(
            validate_manifest(&cyc),
            Err(ManifestError::DependencyCycle(_))
        ));

        let mut swap = sample_manifest();
        swap.services[0].cgroup.memory_swap_max_bytes = 1024;
        assert!(matches!(
            validate_manifest(&swap),
            Err(ManifestError::SwapEnabled(_))
        ));

        let mut net = sample_manifest();
        net.services[0].loopback_only = false;
        assert!(matches!(
            validate_manifest(&net),
            Err(ManifestError::NonLoopbackService(_))
        ));

        let mut two_mig = sample_manifest();
        two_mig.services[0].migration_owner = true;
        assert!(matches!(
            validate_manifest(&two_mig),
            Err(ManifestError::InvalidMigrationOwnerCount(2))
        ));

        let mut two_sched = sample_manifest();
        two_sched.services[0].scheduler_owner = true;
        assert!(matches!(
            validate_manifest(&two_sched),
            Err(ManifestError::InvalidSchedulerOwnerCount(2))
        ));
    }

    #[test]
    fn rejects_hermetic_hash_mismatch_and_memory_cap_overflow() {
        let mut mismatch = sample_manifest();
        mismatch.hermetic_build.build_b_sha256 = "c".repeat(64);
        assert!(matches!(
            validate_manifest(&mismatch),
            Err(ManifestError::HermeticVerificationFailed(_))
        ));

        let mut over = sample_manifest();
        over.vm_memory_cap_mb = 6_200;
        assert!(matches!(
            validate_manifest(&over),
            Err(ManifestError::MemoryCapExceeded { .. })
        ));
    }

    #[test]
    fn rejects_schema_parity_violations() {
        let mut bad_name = sample_manifest();
        bad_name.services[0].name = "Bad_Name".to_owned();
        assert!(matches!(
            validate_manifest(&bad_name),
            Err(ManifestError::InvalidServiceName(_))
        ));

        let mut trailing_dot_exe = sample_manifest();
        trailing_dot_exe.services[0].executable = r"C:\bin\docker.exe.".to_owned();
        assert!(matches!(
            validate_manifest(&trailing_dot_exe),
            Err(ManifestError::ForbiddenExecutable { .. })
        ));

        let mut empty_ver = sample_manifest();
        empty_ver.services[0].version = " ".to_owned();
        assert!(matches!(
            validate_manifest(&empty_ver),
            Err(ManifestError::EmptyRequiredField {
                field: "version",
                ..
            })
        ));

        let mut traversal = sample_manifest();
        traversal.services[0].data_dir = "/var/lib/../etc".to_owned();
        assert!(matches!(
            validate_manifest(&traversal),
            Err(ManifestError::UnsafePath {
                field: "data_dir",
                ..
            })
        ));

        let mut dup_dep = sample_manifest();
        dup_dep.services[0].depends_on = vec!["orchestrator".to_owned(), "orchestrator".to_owned()];
        assert!(matches!(
            validate_manifest(&dup_dep),
            Err(ManifestError::DuplicateDependency { .. })
        ));

        let mut dup_env = sample_manifest();
        dup_env.services[0].env_allowlist = vec!["FOO".to_owned(), "FOO".to_owned()];
        assert!(matches!(
            validate_manifest(&dup_env),
            Err(ManifestError::DuplicateEnvAllowlistEntry { .. })
        ));

        let mut bad_hc_target = sample_manifest();
        bad_hc_target.services[0].health_check.target = "0.0.0.0:5432".to_owned();
        assert!(matches!(
            validate_manifest(&bad_hc_target),
            Err(ManifestError::InvalidHealthCheck { .. })
        ));

        let mut bad_hc_interval = sample_manifest();
        bad_hc_interval.services[0].health_check.interval_ms = 50;
        assert!(matches!(
            validate_manifest(&bad_hc_interval),
            Err(ManifestError::InvalidHealthCheck { .. })
        ));

        let mut bad_restart = sample_manifest();
        bad_restart.services[0].restart_policy.backoff_ms = 50;
        assert!(matches!(
            validate_manifest(&bad_restart),
            Err(ManifestError::InvalidRestartPolicy { .. })
        ));

        let mut bad_deadline = sample_manifest();
        bad_deadline.services[0].shutdown_deadline_ms = 50;
        assert!(matches!(
            validate_manifest(&bad_deadline),
            Err(ManifestError::InvalidShutdownDeadline(_))
        ));
        bad_deadline.services[0].shutdown_deadline_ms = 12_500;
        assert!(matches!(
            validate_manifest(&bad_deadline),
            Err(ManifestError::InvalidShutdownDeadline(_))
        ));

        let mut bad_uid = sample_manifest();
        bad_uid.hermetic_build.normalized_uid_gid = "root:root".to_owned();
        assert!(matches!(
            validate_manifest(&bad_uid),
            Err(ManifestError::HermeticVerificationFailed(_))
        ));

        let mut bad_fs_uuid = sample_manifest();
        bad_fs_uuid.hermetic_build.fixed_fs_uuid = "NOT-A-UUID".to_owned();
        assert!(matches!(
            validate_manifest(&bad_fs_uuid),
            Err(ManifestError::HermeticVerificationFailed(_))
        ));

        // Disabled service depending rules: enabled -> disabled rejected;
        // disabled migration_owner is ignored.
        let mut disabled_dep = sample_manifest();
        disabled_dep.services[2].enabled = false; // postgres
        assert!(matches!(
            validate_manifest(&disabled_dep),
            Err(ManifestError::EnabledDependsOnDisabled { .. })
        ));

        let mut disabled_owner = sample_manifest();
        let mut extra = sample_service("jaeger", 128, 5);
        extra.enabled = false;
        extra.migration_owner = true;
        extra.scheduler_owner = true;
        disabled_owner.services.push(extra);
        disabled_owner.vm_memory_cap_mb += 128;
        assert!(validate_manifest(&disabled_owner).is_ok());
    }

    #[test]
    fn rejects_ads_and_forbidden_exec_health_checks() {
        let mut ads_exe = sample_manifest();
        ads_exe.services[0].executable = r"C:\bin\docker.exe:stream".to_owned();
        assert!(matches!(
            validate_manifest(&ads_exe),
            Err(ManifestError::ForbiddenExecutable { .. })
        ));

        for exec_hc in [
            "/usr/bin/docker ps",
            r#""C:\Windows\System32\wsl.exe" --list"#,
            "'/usr/bin/podman' info",
        ] {
            let mut forbidden_hc = sample_manifest();
            forbidden_hc.services[0].health_check.kind = HealthCheckType::Exec;
            forbidden_hc.services[0].health_check.target = exec_hc.to_owned();
            assert!(
                matches!(
                    validate_manifest(&forbidden_hc),
                    Err(ManifestError::ForbiddenExecutable { .. })
                ),
                "expected ForbiddenExecutable for health check `{exec_hc}`"
            );
        }
    }
}

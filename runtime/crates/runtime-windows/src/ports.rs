//! Live `127.0.0.1` TCP port probing, OS excluded port-range querying, and
//! atomic `runtime-endpoints.json` persistence (`GAP-18`).

use std::io::{self, Write};
use std::net::TcpListener;
use std::os::windows::process::CommandExt;
use std::path::{Path, PathBuf};
use std::process::Command;
use std::sync::atomic::{AtomicU64, Ordering};

const CREATE_NO_WINDOW: u32 = 0x0800_0000;
static TMP_FILE_COUNTER: AtomicU64 = AtomicU64::new(0);

use runtime_core::{
    allocate_endpoints, parse_excluded_port_ranges, validate_endpoints, EndpointError,
    ExcludedPortRange, RuntimeEndpoints, DEFAULT_API_GATEWAY_PORT, DEFAULT_EMBEDDED_UI_PORT,
    DEFAULT_LIVE_PREVIEW_BASE_PORT, DEFAULT_ORCHESTRATOR_PORT, DEFAULT_PROTOCOL_BUS_PORT,
};
use thiserror::Error;

/// Canonical filename for persisted loopback runtime endpoints.
pub const ENDPOINTS_FILENAME: &str = "runtime-endpoints.json";

/// Errors returned while reading or atomically writing `runtime-endpoints.json`.
#[derive(Debug, Error)]
pub enum PortsError {
    #[error("endpoint validation failed: {0}")]
    Endpoint(#[from] EndpointError),
    #[error("JSON error: {0}")]
    Json(#[from] serde_json::Error),
    #[error("I/O error on {path}: {source}")]
    Io { path: PathBuf, source: io::Error },
}

/// Checks whether `127.0.0.1:<port>` can be bound right now.
#[must_use]
pub fn is_local_port_available(port: u16) -> bool {
    TcpListener::bind(("127.0.0.1", port)).is_ok()
}

/// Runs `netsh int ipv4 show excludedportrange tcp` and parses excluded ranges.
///
/// Returns an empty list if `netsh` is unavailable or returns non-zero.
#[must_use]
pub fn query_excluded_port_ranges() -> Vec<ExcludedPortRange> {
    let Ok(output) = Command::new("netsh")
        .args(["int", "ipv4", "show", "excludedportrange", "tcp"])
        .creation_flags(CREATE_NO_WINDOW)
        .output()
    else {
        return Vec::new();
    };
    if !output.status.success() {
        return Vec::new();
    }
    let stdout = String::from_utf8_lossy(&output.stdout);
    parse_excluded_port_ranges(&stdout)
}

/// Returns any default runtime ports that are currently excluded or busy.
#[must_use]
pub fn probe_default_port_conflicts(excluded: &[ExcludedPortRange]) -> Vec<u16> {
    let mut conflicts = Vec::new();
    for port in [
        DEFAULT_API_GATEWAY_PORT,
        DEFAULT_ORCHESTRATOR_PORT,
        DEFAULT_PROTOCOL_BUS_PORT,
        DEFAULT_EMBEDDED_UI_PORT,
        DEFAULT_LIVE_PREVIEW_BASE_PORT,
    ] {
        let is_excluded = excluded.iter().any(|r| port >= r.start && port <= r.end);
        if is_excluded || !is_local_port_available(port) {
            conflicts.push(port);
        }
    }
    conflicts
}

/// Allocates all five loopback endpoints using live `netsh` exclusions and TCP bind probes.
///
/// # Errors
///
/// Returns [`EndpointError`] if no free port range is available.
pub fn allocate_live_endpoints() -> Result<RuntimeEndpoints, EndpointError> {
    let excluded = query_excluded_port_ranges();
    allocate_endpoints(&excluded, is_local_port_available)
}

/// Atomically writes `runtime-endpoints.json` into `dir` using a temp file,
/// `sync_all`, and rename.
///
/// # Errors
///
/// Returns [`PortsError`] if validation fails, writing fails, or rename fails.
pub fn write_endpoints_atomic(
    dir: &Path,
    endpoints: &RuntimeEndpoints,
) -> Result<PathBuf, PortsError> {
    validate_endpoints(endpoints)?;
    std::fs::create_dir_all(dir).map_err(|source| PortsError::Io {
        path: dir.to_path_buf(),
        source,
    })?;

    let target = dir.join(ENDPOINTS_FILENAME);
    let seq = TMP_FILE_COUNTER.fetch_add(1, Ordering::Relaxed);
    let tmp = dir.join(format!(
        "{ENDPOINTS_FILENAME}.tmp.{}.{seq}",
        std::process::id()
    ));
    let json = serde_json::to_vec_pretty(endpoints)?;

    let mut file = std::fs::File::create(&tmp).map_err(|source| PortsError::Io {
        path: tmp.clone(),
        source,
    })?;
    let write_res = file.write_all(&json).and_then(|()| file.sync_all());
    drop(file);
    if let Err(source) = write_res {
        let _ = std::fs::remove_file(&tmp);
        return Err(PortsError::Io { path: tmp, source });
    }

    if let Err(source) = std::fs::rename(&tmp, &target) {
        let _ = std::fs::remove_file(&tmp);
        return Err(PortsError::Io {
            path: target,
            source,
        });
    }
    Ok(target)
}

/// Reads and validates `runtime-endpoints.json` from `dir`.
///
/// # Errors
///
/// Returns [`PortsError`] on read, parse, or loopback-validation failure.
pub fn read_endpoints(dir: &Path) -> Result<RuntimeEndpoints, PortsError> {
    let target = dir.join(ENDPOINTS_FILENAME);
    let bytes = std::fs::read(&target).map_err(|source| PortsError::Io {
        path: target,
        source,
    })?;
    let endpoints: RuntimeEndpoints = serde_json::from_slice(&bytes)?;
    validate_endpoints(&endpoints)?;
    Ok(endpoints)
}

#[cfg(test)]
#[allow(clippy::unwrap_used, clippy::expect_used, clippy::panic)]
mod tests {
    use super::*;

    #[test]
    fn atomic_endpoints_roundtrip_and_non_loopback_rejected() {
        let dir = tempfile::tempdir().unwrap();
        let ep = allocate_live_endpoints().unwrap();
        let written = write_endpoints_atomic(dir.path(), &ep).unwrap();
        assert!(written.exists());
        assert_eq!(read_endpoints(dir.path()).unwrap(), ep);

        let mut bad = ep;
        bad.api_gateway_url = "http://0.0.0.0:8100".to_owned();
        assert!(matches!(
            write_endpoints_atomic(dir.path(), &bad),
            Err(PortsError::Endpoint(EndpointError::NonLoopbackUrl(_)))
        ));
    }
}

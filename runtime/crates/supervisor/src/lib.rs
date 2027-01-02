#![forbid(unsafe_code)]

//! Safe detached runtime supervisor library (`02.2`, `GAP-17`).
//!
//! Coordinates the OS-enforced exclusive lock, user-SID ACL'd named pipe,
//! versioned IPC dispatch, lifecycle state machine, and atomic
//! `runtime-endpoints.json` persistence with zero `unsafe` code.

use std::io::{ErrorKind, Read};
use std::path::{Path, PathBuf};

use runtime_core::{
    check_fence_allows_write, extract_tar_file_to_quarantine, is_valid_installation_id,
    parse_job_descriptor, parse_manifest, parse_request_bytes, plan_ordered_drain, read_frame,
    reconcile_orphan_jobs, redact_diagnostics, validate_job_descriptor, validate_manifest,
    write_frame, DrainPlan, ErrorCode, FenceOwner, JobDescriptor, JobLifecycleError,
    JobValidationError, ManifestError, ManifestSummary, MigrationStateError, MigrationStateRecord,
    OrphanReconciliationReport, ProtocolError, QuarantineError, QuarantineLimits,
    QuarantineReceipt, RuntimeResponse, RuntimeState, RuntimeStateMachine, ShutdownPlanError, Verb,
    WorkspaceFenceLock, MAX_MIGRATION_STATE_FILE_BYTES, PIPE_PREFIX,
};
use runtime_windows::{
    allocate_live_endpoints, collect_probe_snapshot, harden_dll_search_path,
    install_shutdown_handler, is_shutdown_requested, pipe_name_for_install,
    read_capped_utf8_strict, reset_shutdown_flag, unwrap_dek_file_dpapi, wrap_dek_file_dpapi,
    write_endpoints_atomic, DpapiError, ExclusiveInstallLock, LockError, PipeError, PipeServer,
    PipeSession,
};
use thiserror::Error;

/// Canonical lock filename stored inside `data_dir`.
pub const LOCK_FILENAME: &str = "runtime.lock";

/// Maximum permitted manifest JSON file size (4 MiB).
pub const MAX_MANIFEST_FILE_BYTES: u64 = 4 * 1024 * 1024;

/// Poll timeout used inside the accept loop so OS shutdown signals exit promptly.
const ACCEPT_POLL_TIMEOUT_MS: u32 = 250;

/// Errors emitted while starting or running the supervisor service.
#[derive(Debug, Error)]
pub enum SupervisorError {
    #[error("invalid installation_id: {0}")]
    InvalidInstallationId(String),
    #[error("invalid pipe_name (must start with {PIPE_PREFIX}): {0}")]
    InvalidPipeName(String),
    #[error("manifest file exceeds maximum size of {MAX_MANIFEST_FILE_BYTES} bytes")]
    ManifestFileTooLarge,
    #[error("lock error: {0}")]
    Lock(#[from] LockError),
    #[error("pipe error: {0}")]
    Pipe(#[from] PipeError),
    #[error("manifest error: {0}")]
    Manifest(#[from] ManifestError),
    #[error("shutdown plan error: {0}")]
    ShutdownPlan(#[from] ShutdownPlanError),
    #[error("job contract error: {0}")]
    JobContract(#[from] JobValidationError),
    #[error("quarantine extraction error: {0}")]
    Quarantine(#[from] QuarantineError),
    #[error("job lifecycle error: {0}")]
    JobLifecycle(#[from] JobLifecycleError),
    #[error("migration state error: {0}")]
    MigrationState(#[from] MigrationStateError),
    #[error("DPAPI error: {0}")]
    Dpapi(#[from] DpapiError),
    #[error("I/O error: {0}")]
    Io(#[from] std::io::Error),
}

fn read_capped_to_string(path: &Path, max_bytes: u64) -> Result<String, SupervisorError> {
    let file = std::fs::File::open(path)?;
    if file.metadata()?.len() > max_bytes {
        return Err(SupervisorError::ManifestFileTooLarge);
    }
    let mut buf = String::new();
    let mut limited = file.take(max_bytes.saturating_add(1));
    limited.read_to_string(&mut buf)?;
    if buf.len() as u64 > max_bytes {
        return Err(SupervisorError::ManifestFileTooLarge);
    }
    Ok(buf)
}

/// Parses and validates a Trusted VM service manifest JSON file.
///
/// # Errors
///
/// Returns [`SupervisorError`] if the file cannot be read, exceeds
/// [`MAX_MANIFEST_FILE_BYTES`], or fails validation.
pub fn validate_manifest_file(path: &Path) -> Result<ManifestSummary, SupervisorError> {
    let raw = read_capped_to_string(path, MAX_MANIFEST_FILE_BYTES)?;
    let manifest = parse_manifest(&raw)?;
    Ok(validate_manifest(&manifest)?)
}

/// Parses a Trusted VM service manifest JSON file and computes its ordered
/// 5-phase `<= 30_000 ms` drain plan.
///
/// # Errors
///
/// Returns [`SupervisorError`] if the file cannot be read, exceeds
/// [`MAX_MANIFEST_FILE_BYTES`], fails manifest validation, or exceeds shutdown budgets.
pub fn plan_drain_file(path: &Path) -> Result<DrainPlan, SupervisorError> {
    let raw = read_capped_to_string(path, MAX_MANIFEST_FILE_BYTES)?;
    let manifest = parse_manifest(&raw)?;
    Ok(plan_ordered_drain(&manifest)?)
}

/// Parses and validates an ephemeral sibling-VM job descriptor JSON file (`04.1`).
///
/// # Errors
///
/// Returns [`SupervisorError`] if the file cannot be read, exceeds
/// [`MAX_MANIFEST_FILE_BYTES`], or fails job contract validation.
pub fn validate_job_file(path: &Path) -> Result<JobDescriptor, SupervisorError> {
    let raw = read_capped_to_string(path, MAX_MANIFEST_FILE_BYTES)?;
    let descriptor = parse_job_descriptor(&raw)?;
    validate_job_descriptor(&descriptor)?;
    Ok(descriptor)
}

/// Safely extracts a POSIX/USTAR tar archive into a fresh empty non-symlink
/// quarantine directory (`04.4`, `AUD-04`, `GAP-25`).
///
/// # Errors
///
/// Returns [`SupervisorError`] if extraction violates any safety or size limit.
pub fn extract_quarantine_file(
    tar_path: &Path,
    dest_dir: &Path,
) -> Result<QuarantineReceipt, SupervisorError> {
    Ok(extract_tar_file_to_quarantine(
        tar_path,
        dest_dir,
        &QuarantineLimits::default(),
    )?)
}

/// Reconciles orphaned `job-*` staging directories, disks, and state files
/// inside `staging_root` (`04.3`, `04.4`).
///
/// # Errors
///
/// Returns [`SupervisorError`] on symlink escape, containment failure, or I/O error.
pub fn reconcile_orphans_dir(
    staging_root: &Path,
) -> Result<OrphanReconciliationReport, SupervisorError> {
    Ok(reconcile_orphan_jobs(staging_root)?)
}

/// Loads and validates a Phase 05 migration state checkpoint JSON file (`05.3`).
///
/// Rejects symlinks/reparse points, non-regular files, oversized files,
/// `crash_consistent` committed records (`AUD-21`), and invalid cutover
/// timestamps (`AUD-40`).
///
/// # Errors
///
/// Returns [`SupervisorError`] on any safety, parse, or invariant error.
pub fn validate_migration_state_file(path: &Path) -> Result<MigrationStateRecord, SupervisorError> {
    let raw = read_capped_utf8_strict(path, MAX_MIGRATION_STATE_FILE_BYTES)?;
    let record: MigrationStateRecord =
        serde_json::from_str(&raw).map_err(MigrationStateError::Json)?;
    record.validate()?;
    Ok(record)
}

/// Loads a workspace fencing lock JSON file and checks whether `caller_owner`
/// at `min_epoch` is permitted to write (`AUD-35`).
///
/// # Errors
///
/// Returns [`SupervisorError`] on any safety, parse, owner mismatch, or stale
/// epoch error.
pub fn check_workspace_fence_file(
    fence_path: &Path,
    caller_owner: FenceOwner,
    min_epoch: u64,
) -> Result<WorkspaceFenceLock, SupervisorError> {
    let raw = read_capped_utf8_strict(fence_path, MAX_MIGRATION_STATE_FILE_BYTES)?;
    let lock: WorkspaceFenceLock = serde_json::from_str(&raw).map_err(MigrationStateError::Json)?;
    check_fence_allows_write(&lock, caller_owner, min_epoch)?;
    Ok(lock)
}

/// Wraps a 32-byte (64-hex) DEK file using current-user Windows DPAPI (`AUD-08`).
///
/// Rejects symlinked/reparse input and output paths and zeroizes plaintext key
/// buffers in memory.
///
/// # Errors
///
/// Returns [`SupervisorError`] if the input key is invalid, symlinked, or DPAPI fails.
pub fn wrap_dek_dpapi_file(in_hex_path: &Path, out_path: &Path) -> Result<usize, SupervisorError> {
    Ok(wrap_dek_file_dpapi(in_hex_path, out_path)?)
}

/// Unwraps a current-user Windows DPAPI-protected 32-byte DEK file to lowercase
/// hex (`AUD-08`).
///
/// Rejects symlinked/reparse input and output paths and zeroizes plaintext key
/// buffers in memory.
///
/// # Errors
///
/// Returns [`SupervisorError`] if unwrapping fails, length != 32 bytes, or any
/// path is symlinked.
pub fn unwrap_dek_dpapi_file(
    in_path: &Path,
    out_hex_path: &Path,
) -> Result<usize, SupervisorError> {
    Ok(unwrap_dek_file_dpapi(in_path, out_hex_path)?)
}

/// Configuration for [`SupervisorService`].
#[derive(Debug, Clone)]
pub struct SupervisorConfig {
    pub installation_id: String,
    pub data_dir: PathBuf,
    pub pipe_name: String,
    pub expected_manifest_sha256: Option<String>,
}

impl SupervisorConfig {
    /// Builds a config using the canonical pipe name for `installation_id`.
    #[must_use]
    pub fn new(installation_id: impl Into<String>, data_dir: impl Into<PathBuf>) -> Self {
        let id = installation_id.into();
        let pipe_name = pipe_name_for_install(&id);
        Self {
            installation_id: id,
            data_dir: data_dir.into(),
            pipe_name,
            expected_manifest_sha256: None,
        }
    }
}

/// Runs a one-shot, read-only host probe and returns a schema-valid [`RuntimeResponse`].
#[must_use]
pub fn run_probe_oneshot(data_dir: &Path) -> RuntimeResponse {
    let snapshot = collect_probe_snapshot(data_dir);
    let mut resp = RuntimeResponse::ok(
        "probe-oneshot",
        "probe-local",
        0,
        RuntimeState::Stopped,
        redact_diagnostics(&["read-only host probe completed".to_owned()]),
    );
    resp.probe_snapshot = Some(snapshot);
    resp
}

/// Detached single-owner supervisor holding both the OS lock and ACL'd pipe.
pub struct SupervisorService {
    _lock: ExclusiveInstallLock,
    pipe: PipeServer,
    data_dir: PathBuf,
    state_machine: RuntimeStateMachine,
    whpx_available: bool,
}

impl SupervisorService {
    /// Acquires the exclusive OS lock, binds the user-SID ACL'd named pipe, and
    /// initializes the lifecycle state machine.
    ///
    /// # Errors
    ///
    /// Returns [`SupervisorError`] if `installation_id` is invalid, another
    /// instance holds the lock, or binding the named pipe fails.
    pub fn bind(config: SupervisorConfig) -> Result<Self, SupervisorError> {
        let _ = harden_dll_search_path();
        if !is_valid_installation_id(&config.installation_id) {
            return Err(SupervisorError::InvalidInstallationId(
                config.installation_id,
            ));
        }
        if !config
            .pipe_name
            .strip_prefix(PIPE_PREFIX)
            .is_some_and(is_valid_installation_id)
        {
            return Err(SupervisorError::InvalidPipeName(config.pipe_name));
        }
        let lock_path = config.data_dir.join(LOCK_FILENAME);
        let lock = ExclusiveInstallLock::acquire(&lock_path)?;
        let pipe = PipeServer::bind(&config.pipe_name)?;
        let mut state_machine = RuntimeStateMachine::new(config.installation_id);
        state_machine.set_expected_manifest_sha256(config.expected_manifest_sha256);
        let whpx_available = runtime_windows::probe_whpx_available();

        Ok(Self {
            _lock: lock,
            pipe,
            data_dir: config.data_dir,
            state_machine,
            whpx_available,
        })
    }

    /// Returns the bound named pipe path.
    #[must_use]
    pub fn pipe_name(&self) -> &str {
        self.pipe.pipe_name()
    }

    /// Returns the current lifecycle state.
    #[must_use]
    pub const fn state(&self) -> RuntimeState {
        self.state_machine.state()
    }

    /// Runs the detached IPC accept loop until an explicit `stop` (or `remove`)
    /// verb requests graceful shutdown.
    ///
    /// Client disconnects NEVER shut down the supervisor (`GAP-17`).
    ///
    /// # Errors
    ///
    /// Returns [`SupervisorError`] only on fatal listener errors.
    pub fn serve_until_stop(&mut self) -> Result<(), SupervisorError> {
        let _ = install_shutdown_handler();
        reset_shutdown_flag();
        loop {
            if is_shutdown_requested() {
                return Ok(());
            }
            let Some((mut session, _identity)) =
                self.pipe.accept_verified(Some(ACCEPT_POLL_TIMEOUT_MS))?
            else {
                continue;
            };
            if handle_session(
                &self.data_dir,
                &mut self.state_machine,
                self.whpx_available,
                &mut session,
            ) {
                return Ok(());
            }
        }
    }
}

fn apply_start_endpoints(
    data_dir: &Path,
    request_id: String,
    state_machine: &mut RuntimeStateMachine,
    prev_sm: RuntimeStateMachine,
    transition: &mut runtime_core::StateTransition,
) {
    match allocate_live_endpoints() {
        Ok(endpoints) => match write_endpoints_atomic(data_dir, &endpoints) {
            Ok(_) => {
                transition.response.endpoints = Some(endpoints);
            }
            Err(err) => {
                // Roll back state and fencing_epoch so Start remains atomic.
                *state_machine = prev_sm;
                transition.response = RuntimeResponse::error(
                    request_id,
                    state_machine.installation_id(),
                    state_machine.fencing_epoch(),
                    state_machine.state(),
                    ErrorCode::InternalError,
                    true,
                    redact_diagnostics(&[err.to_string()]),
                );
            }
        },
        Err(err) => {
            *state_machine = prev_sm;
            transition.response = RuntimeResponse::error(
                request_id,
                state_machine.installation_id(),
                state_machine.fencing_epoch(),
                state_machine.state(),
                ErrorCode::PortConflict,
                true,
                redact_diagnostics(&[err.to_string()]),
            );
        }
    }
}

/// Handles requests on one connected client session until the client
/// disconnects (returning `false`) or requests graceful shutdown (`true`).
fn handle_session(
    data_dir: &Path,
    state_machine: &mut RuntimeStateMachine,
    whpx_available: bool,
    session: &mut PipeSession<'_>,
) -> bool {
    loop {
        let raw = match read_frame(session) {
            Ok(bytes) => bytes,
            Err(ProtocolError::PayloadTooLarge { .. }) => {
                let resp = RuntimeResponse::error(
                    "oversized-frame",
                    state_machine.installation_id(),
                    state_machine.fencing_epoch(),
                    state_machine.state(),
                    ErrorCode::PayloadTooLarge,
                    false,
                    vec!["frame exceeded max_frame_bytes".to_owned()],
                );
                if let Ok(json) = serde_json::to_vec(&resp) {
                    let _ = write_frame(session, &json);
                }
                // Disconnect immediately so rejected body bytes cannot desync framing.
                return false;
            }
            Err(ProtocolError::Io(err)) => {
                // Shutdown signal interrupts bounded overlapped waits -> exit cleanly.
                if err.kind() == ErrorKind::Interrupted {
                    return true;
                }
                // Client disconnected, timed out, or broke pipe -> remain running (detached daemon).
                return false;
            }
            Err(err) => {
                let resp = RuntimeResponse::error(
                    "invalid-frame",
                    state_machine.installation_id(),
                    state_machine.fencing_epoch(),
                    state_machine.state(),
                    err.error_code(),
                    false,
                    redact_diagnostics(&[err.to_string()]),
                );
                if let Ok(json) = serde_json::to_vec(&resp) {
                    let _ = write_frame(session, &json);
                }
                continue;
            }
        };

        let req = match parse_request_bytes(&raw) {
            Ok(r) => r,
            Err(err) => {
                let resp = RuntimeResponse::error(
                    "invalid-request",
                    state_machine.installation_id(),
                    state_machine.fencing_epoch(),
                    state_machine.state(),
                    err.error_code(),
                    false,
                    redact_diagnostics(&[err.to_string()]),
                );
                if let Ok(json) = serde_json::to_vec(&resp) {
                    let _ = write_frame(session, &json);
                }
                continue;
            }
        };

        let prev_sm = state_machine.clone();
        let mut transition = state_machine.handle_request(&req, whpx_available);
        if req.verb == Verb::Probe && transition.response.error_code == ErrorCode::None {
            transition.response.probe_snapshot = Some(collect_probe_snapshot(data_dir));
        }
        if transition.should_write_endpoints {
            apply_start_endpoints(
                data_dir,
                req.request_id,
                state_machine,
                prev_sm,
                &mut transition,
            );
        }
        transition.response.diagnostics = redact_diagnostics(&transition.response.diagnostics);

        if let Ok(json) = serde_json::to_vec(&transition.response) {
            let _ = write_frame(session, &json);
        }
        if transition.should_shutdown {
            return true;
        }
    }
}

#![deny(unsafe_op_in_unsafe_fn)]

//! Windows-specific runtime primitives: user-SID ACL'd named pipes (`AUD-03`),
//! OS-enforced exclusive installation lock (v3 Bug #1), current-user DPAPI
//! (`AUD-33`), native WHPX probing and Windows path sanitization (v3 Bug #6/#7),
//! and loopback port probing / atomic endpoint persistence (`GAP-18`).

pub mod dpapi;
pub mod lock;
pub mod pipe;
pub mod ports;
pub mod shutdown_signal;
pub mod whpx_probe;

pub use dpapi::{
    protect_current_user, protect_current_user_with_entropy, unprotect_current_user,
    unprotect_current_user_with_entropy, unwrap_dek_file_dpapi, wrap_dek_file_dpapi, DpapiError,
    DEK_BYTE_LEN, DEK_HEX_LEN, DPAPI_APP_ENTROPY, MAX_DEK_HEX_FILE_BYTES, MAX_WRAPPED_DEK_BYTES,
};
pub use lock::{ExclusiveInstallLock, LockError};
pub use pipe::{
    build_pipe_sddl, current_user_sid_string, is_authorized_server_sid, pipe_name_for_install,
    ClientIdentity, PipeConnection, PipeError, PipeServer, PipeSession, SYSTEM_SID,
};
pub use ports::{
    allocate_live_endpoints, is_local_port_available, probe_default_port_conflicts,
    query_excluded_port_ranges, read_endpoints, write_endpoints_atomic, PortsError,
};
pub use shutdown_signal::{
    install_shutdown_handler, is_shutdown_requested, request_shutdown, reset_shutdown_flag,
};
pub use whpx_probe::{
    collect_probe_snapshot, format_windows_os_caption, harden_dll_search_path, probe_free_disk_gb,
    probe_free_ram_mb, probe_hcs_status, probe_is_admin, probe_os_caption, probe_whpx_available,
    validate_windows_path, PathValidationError,
};

/// Reads a regular UTF-8 file strictly capped at `limit` bytes, rejecting
/// ancestor junctions/symlinks, reparse points, non-disk handles, directories,
/// and hardlinks (`nNumberOfLinks > 1`) via a single checked Win32 handle.
///
/// # Errors
///
/// Returns [`runtime_core::MigrationStateError`] on any safety, size, UTF-8, or I/O failure.
pub fn read_capped_utf8_strict(
    path: &std::path::Path,
    limit: u64,
) -> Result<String, runtime_core::MigrationStateError> {
    let bytes = dpapi::read_capped_regular_bytes(path, limit).map_err(|err| match err {
        DpapiError::InputFileTooLarge { .. } | DpapiError::InputTooLarge => {
            runtime_core::MigrationStateError::FileTooLarge
        }
        DpapiError::SymlinkOrReparsePoint(p) => {
            runtime_core::MigrationStateError::SymlinkOrReparsePoint(p)
        }
        DpapiError::HardlinkRejected(p) => runtime_core::MigrationStateError::HardlinkRejected(p),
        DpapiError::NotRegularFile(p) => runtime_core::MigrationStateError::NotRegularFile(p),
        DpapiError::Io { source, .. } => runtime_core::MigrationStateError::Io(source),
        other => runtime_core::MigrationStateError::Io(std::io::Error::other(other.to_string())),
    })?;
    String::from_utf8(bytes.to_vec()).map_err(|err| {
        runtime_core::MigrationStateError::Io(std::io::Error::new(
            std::io::ErrorKind::InvalidData,
            err,
        ))
    })
}

/// Encodes a Rust string slice as a null-terminated UTF-16 vector for Win32 `*W` APIs.
pub(crate) fn to_wide_null(s: &str) -> Vec<u16> {
    s.encode_utf16().chain(std::iter::once(0)).collect()
}

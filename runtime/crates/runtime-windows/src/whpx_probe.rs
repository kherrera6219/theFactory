//! Native Rust WHPX capability probe and Windows path sanitizer (v3 Bug #6/#7 fix).

use std::path::{Path, PathBuf};
use std::ptr;

use runtime_core::ProbeSnapshot;
use thiserror::Error;
use windows_sys::Win32::Foundation::{CloseHandle, FreeLibrary, HANDLE};
use windows_sys::Win32::Security::{
    GetTokenInformation, TokenElevation, TOKEN_ELEVATION, TOKEN_QUERY,
};
use windows_sys::Win32::Storage::FileSystem::GetDiskFreeSpaceExW;
use windows_sys::Win32::System::LibraryLoader::{GetProcAddress, LoadLibraryW};
use windows_sys::Win32::System::Threading::{GetCurrentProcess, OpenProcessToken};

use crate::ports::{probe_default_port_conflicts, query_excluded_port_ranges};
use crate::to_wide_null;

/// `WHvCapabilityCodeHypervisorPresent` constant from `WinHvPlatform.h`.
const WHV_CAPABILITY_CODE_HYPERVISOR_PRESENT: i32 = 0;

type WHvGetCapabilityFn = unsafe extern "system" fn(
    capability_code: i32,
    capability_buffer: *mut u32,
    capability_buffer_size_in_bytes: u32,
    written_size_in_bytes: *mut u32,
) -> i32;

#[repr(C)]
struct MemoryStatusEx {
    dw_length: u32,
    dw_memory_load: u32,
    ull_total_phys: u64,
    ull_avail_phys: u64,
    ull_total_page_file: u64,
    ull_avail_page_file: u64,
    ull_total_virtual: u64,
    ull_avail_virtual: u64,
    ull_avail_extended_virtual: u64,
}

type GlobalMemoryStatusExFn = unsafe extern "system" fn(lp_buffer: *mut MemoryStatusEx) -> i32;

/// Authoritative native WHPX probe via `WinHvPlatform.dll!WHvGetCapability`.
///
/// Works reliably even when VBS/Hyper-V obscures legacy WMI properties.
#[must_use]
pub fn probe_whpx_available() -> bool {
    let dll = to_wide_null("WinHvPlatform.dll");
    // SAFETY: Loads the Windows system DLL `WinHvPlatform.dll` and frees it
    // unconditionally before returning.
    let module = unsafe { LoadLibraryW(dll.as_ptr()) };
    if module.is_null() {
        return false;
    }

    // SAFETY: `module` is valid and symbol name is null-terminated ASCII.
    let sym = unsafe { GetProcAddress(module, c"WHvGetCapability".as_ptr().cast()) };
    let available = if let Some(proc_addr) = sym {
        // SAFETY: `WHvGetCapability` in `WinHvPlatform.dll` has the exact C ABI
        // signature `(i32, *mut c_void, u32, *mut u32) -> HRESULT`.
        let whv_get_capability: WHvGetCapabilityFn = unsafe { std::mem::transmute(proc_addr) };
        let mut present: u32 = 0;
        let mut written: u32 = 0;
        // SAFETY: `present` and `written` are valid writable 4-byte stack slots.
        let hr = unsafe {
            whv_get_capability(
                WHV_CAPABILITY_CODE_HYPERVISOR_PRESENT,
                &raw mut present,
                u32::try_from(std::mem::size_of::<u32>()).unwrap_or(4),
                &raw mut written,
            )
        };
        hr == 0 && written == 4 && present != 0
    } else {
        false
    };

    // SAFETY: `module` was obtained from `LoadLibraryW` above.
    unsafe {
        FreeLibrary(module);
    }
    available
}

/// Checks whether Host Compute Service (`vmcompute.dll`) is present on the host.
#[must_use]
pub fn probe_hcs_status() -> String {
    let dll = to_wide_null("vmcompute.dll");
    // SAFETY: Loads system DLL `vmcompute.dll` purely to test availability and
    // frees the handle immediately.
    let module = unsafe { LoadLibraryW(dll.as_ptr()) };
    if module.is_null() {
        return "unavailable".to_owned();
    }
    // SAFETY: `module` was returned by `LoadLibraryW`.
    unsafe {
        FreeLibrary(module);
    }
    "available".to_owned()
}

/// Returns `true` if the current process token is elevated (Administrator).
#[must_use]
pub fn probe_is_admin() -> bool {
    let mut token: HANDLE = ptr::null_mut();
    // SAFETY: Queries current process token with read-only `TOKEN_QUERY`.
    let ok = unsafe { OpenProcessToken(GetCurrentProcess(), TOKEN_QUERY, &raw mut token) };
    if ok == 0 {
        return false;
    }
    let mut elevation = TOKEN_ELEVATION { TokenIsElevated: 0 };
    let mut ret_len = 0u32;
    let size = u32::try_from(std::mem::size_of::<TOKEN_ELEVATION>()).unwrap_or(4);
    // SAFETY: `elevation` is a properly sized writable buffer for `TokenElevation`.
    let info_ok = unsafe {
        GetTokenInformation(
            token,
            TokenElevation,
            (&raw mut elevation).cast(),
            size,
            &raw mut ret_len,
        )
    };
    // SAFETY: Closes token handle opened above.
    unsafe {
        CloseHandle(token);
    }
    info_ok != 0 && elevation.TokenIsElevated != 0
}

/// Returns available physical RAM in MiB using `kernel32.dll!GlobalMemoryStatusEx`.
#[must_use]
#[allow(clippy::cast_precision_loss)]
pub fn probe_free_ram_mb() -> f64 {
    let dll = to_wide_null("kernel32.dll");
    // SAFETY: Loads system library `kernel32.dll` and frees it before returning.
    let module = unsafe { LoadLibraryW(dll.as_ptr()) };
    if module.is_null() {
        return 0.0;
    }
    // SAFETY: `module` is valid and symbol name is null-terminated ASCII.
    let sym = unsafe { GetProcAddress(module, c"GlobalMemoryStatusEx".as_ptr().cast()) };
    let avail_mb = if let Some(proc_addr) = sym {
        // SAFETY: `GlobalMemoryStatusEx` in `kernel32.dll` matches the documented ABI.
        let func: GlobalMemoryStatusExFn = unsafe { std::mem::transmute(proc_addr) };
        let mut status = MemoryStatusEx {
            dw_length: u32::try_from(std::mem::size_of::<MemoryStatusEx>()).unwrap_or(64),
            dw_memory_load: 0,
            ull_total_phys: 0,
            ull_avail_phys: 0,
            ull_total_page_file: 0,
            ull_avail_page_file: 0,
            ull_total_virtual: 0,
            ull_avail_virtual: 0,
            ull_avail_extended_virtual: 0,
        };
        // SAFETY: `status` is initialized with its exact byte size in `dw_length`.
        if unsafe { func(&raw mut status) } != 0 {
            (status.ull_avail_phys as f64) / (1024.0 * 1024.0)
        } else {
            0.0
        }
    } else {
        0.0
    };
    // SAFETY: `module` was returned by `LoadLibraryW`.
    unsafe {
        FreeLibrary(module);
    }
    (avail_mb * 10.0).round() / 10.0
}

/// Returns free disk space (GiB) available to the current user at `path`.
#[must_use]
#[allow(clippy::cast_precision_loss)]
pub fn probe_free_disk_gb(path: &Path) -> f64 {
    let wide = to_wide_null(&path.to_string_lossy());
    let mut free_caller: u64 = 0;
    let mut total: u64 = 0;
    let mut total_free: u64 = 0;
    // SAFETY: `wide` is null-terminated and all output pointers reference valid stack u64s.
    let ok = unsafe {
        GetDiskFreeSpaceExW(
            wide.as_ptr(),
            &raw mut free_caller,
            &raw mut total,
            &raw mut total_free,
        )
    };
    if ok == 0 {
        return 0.0;
    }
    let gb = (free_caller as f64) / (1024.0 * 1024.0 * 1024.0);
    (gb * 100.0).round() / 100.0
}

/// Collects a full, read-only, secret-free [`ProbeSnapshot`] for this host.
#[must_use]
pub fn collect_probe_snapshot(data_dir: &Path) -> ProbeSnapshot {
    let whpx_available = probe_whpx_available();
    let hcs_status = probe_hcs_status();
    let recommended_backend = if whpx_available {
        "whpx".to_owned()
    } else if hcs_status == "available" {
        "hcs".to_owned()
    } else {
        "none".to_owned()
    };
    let excluded_port_ranges = query_excluded_port_ranges();
    let port_conflicts = probe_default_port_conflicts(&excluded_port_ranges);

    ProbeSnapshot {
        os_caption: format!("Microsoft Windows ({})", std::env::consts::OS),
        arch: std::env::consts::ARCH.to_owned(),
        is_admin: probe_is_admin(),
        whpx_available,
        hcs_status,
        hyperv_wmi_status: "skipped_native_whpx".to_owned(),
        recommended_backend,
        free_ram_mb: probe_free_ram_mb(),
        free_disk_gb: probe_free_disk_gb(data_dir),
        port_conflicts,
        excluded_port_ranges,
    }
}

/// Errors returned by [`validate_windows_path`].
#[derive(Debug, Error, PartialEq, Eq)]
pub enum PathValidationError {
    #[error("path is empty")]
    Empty,
    #[error("path contains null byte")]
    NullByte,
    #[error("POSIX path rejected on Windows host: {0}")]
    PosixPath(String),
    #[error("UNC path rejected: {0}")]
    UncPath(String),
    #[error("path traversal (`..`) rejected: {0}")]
    Traversal(String),
    #[error("path must start with a Windows drive prefix (e.g. C:\\): {0}")]
    NotDriveAbsolute(String),
}

/// Strictly validates a Windows host path, rejecting POSIX paths (`/var/...`,
/// `/sandbox-workspace/...`), UNC paths (`\\server\...`), and `..` traversal
/// (v3 Bug #6/#7 fix).
///
/// # Errors
///
/// Returns [`PathValidationError`] if the path violates Windows safety rules.
pub fn validate_windows_path(raw: &str) -> Result<PathBuf, PathValidationError> {
    if raw.is_empty() {
        return Err(PathValidationError::Empty);
    }
    if raw.contains('\0') {
        return Err(PathValidationError::NullByte);
    }
    if raw.starts_with("\\\\") || raw.starts_with("//") {
        return Err(PathValidationError::UncPath(raw.to_owned()));
    }
    if raw.starts_with('/') {
        return Err(PathValidationError::PosixPath(raw.to_owned()));
    }
    let bytes = raw.as_bytes();
    let has_drive = bytes.first().is_some_and(u8::is_ascii_alphabetic)
        && bytes.get(1) == Some(&b':')
        && bytes.get(2).is_some_and(|c| *c == b'\\' || *c == b'/');
    if !has_drive {
        return Err(PathValidationError::NotDriveAbsolute(raw.to_owned()));
    }
    for segment in raw.split(['\\', '/']) {
        if segment == ".." {
            return Err(PathValidationError::Traversal(raw.to_owned()));
        }
    }
    Ok(PathBuf::from(raw))
}

#[cfg(test)]
#[allow(clippy::unwrap_used, clippy::expect_used, clippy::panic)]
mod tests {
    use super::*;

    #[test]
    fn windows_path_sanitizer_blocks_posix_unc_and_traversal() {
        assert!(validate_windows_path(r"C:\Program Files\theFactory\state").is_ok());
        assert_eq!(
            validate_windows_path("/var/run/thefactory"),
            Err(PathValidationError::PosixPath(
                "/var/run/thefactory".to_owned()
            ))
        );
        assert_eq!(
            validate_windows_path("/sandbox-workspace/app"),
            Err(PathValidationError::PosixPath(
                "/sandbox-workspace/app".to_owned()
            ))
        );
        assert_eq!(
            validate_windows_path(r"\\server\share\file"),
            Err(PathValidationError::UncPath(
                r"\\server\share\file".to_owned()
            ))
        );
        assert_eq!(
            validate_windows_path(r"C:\data\..\secrets"),
            Err(PathValidationError::Traversal(
                r"C:\data\..\secrets".to_owned()
            ))
        );
    }

    #[test]
    fn probe_snapshot_returns_valid_host_data() {
        let snap = collect_probe_snapshot(Path::new(r"C:\"));
        assert_ne!(snap.arch, "");
        assert!(snap.free_disk_gb >= 0.0);
        assert!(snap.free_ram_mb >= 0.0);
    }
}

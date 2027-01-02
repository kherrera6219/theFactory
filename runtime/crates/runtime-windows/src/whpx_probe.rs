//! Native Rust WHPX capability probe and Windows path sanitizer (v3 Bug #6/#7 fix).

use std::os::windows::ffi::OsStrExt;
use std::path::{Path, PathBuf};
use std::ptr;

use runtime_core::ProbeSnapshot;
use thiserror::Error;
use windows_sys::Win32::Foundation::{CloseHandle, FreeLibrary, LocalFree, ERROR_SUCCESS, HANDLE};
use windows_sys::Win32::Security::{
    GetTokenInformation, TokenElevation, TOKEN_ELEVATION, TOKEN_QUERY,
};
use windows_sys::Win32::Storage::FileSystem::GetDiskFreeSpaceExW;
use windows_sys::Win32::System::LibraryLoader::{
    GetProcAddress, LoadLibraryExW, SetDefaultDllDirectories, LOAD_LIBRARY_SEARCH_SYSTEM32,
};
use windows_sys::Win32::System::Registry::{
    RegCloseKey, RegOpenKeyExW, RegQueryValueExW, HKEY, HKEY_LOCAL_MACHINE, KEY_READ, REG_SZ,
    REG_VALUE_TYPE,
};
use windows_sys::Win32::System::Threading::{GetCurrentProcess, OpenProcessToken};

use crate::ports::{probe_default_port_conflicts, query_excluded_port_ranges};
use crate::to_wide_null;

/// Restricts default DLL search directories to `System32`
/// (`LOAD_LIBRARY_SEARCH_SYSTEM32`) to mitigate DLL search-order hijacking.
///
/// # Errors
///
/// Returns an [`std::io::Error`] if `SetDefaultDllDirectories` fails.
pub fn harden_dll_search_path() -> std::io::Result<()> {
    // SAFETY: Documented constant flag, no pointers or preconditions.
    let ok = unsafe { SetDefaultDllDirectories(LOAD_LIBRARY_SEARCH_SYSTEM32) };
    if ok == 0 {
        return Err(std::io::Error::last_os_error());
    }
    Ok(())
}

/// `WHvCapabilityCodeHypervisorPresent` constant from `WinHvPlatform.h`.
const WHV_CAPABILITY_CODE_HYPERVISOR_PRESENT: i32 = 0;

/// Win32 `HCS_E_ACCESS_DENIED` / privileged HCS error returned when unprivileged.
const HCS_E_UNPRIVILEGED: i32 = 0x8037_011B_u32.cast_signed();
/// Standard Win32 `E_ACCESSDENIED`.
const E_ACCESSDENIED: i32 = 0x8007_0005_u32.cast_signed();
/// Timeout used when waiting for `HcsEnumerateComputeSystems` completion.
const HCS_ENUM_TIMEOUT_MS: u32 = 5_000;

type WHvGetCapabilityFn = unsafe extern "system" fn(
    capability_code: i32,
    capability_buffer: *mut u32,
    capability_buffer_size_in_bytes: u32,
    written_size_in_bytes: *mut u32,
) -> i32;

type HcsOperation = *mut std::ffi::c_void;
type HcsCreateOperationFn = unsafe extern "system" fn(
    context: *const std::ffi::c_void,
    callback: Option<unsafe extern "system" fn(HcsOperation, *mut std::ffi::c_void)>,
) -> HcsOperation;
type HcsEnumerateComputeSystemsFn =
    unsafe extern "system" fn(query: *const u16, operation: HcsOperation) -> i32;
type HcsWaitForOperationResultFn = unsafe extern "system" fn(
    operation: HcsOperation,
    timeout_ms: u32,
    result_document: *mut *mut u16,
) -> i32;
type HcsCloseOperationFn = unsafe extern "system" fn(operation: HcsOperation);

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
    // SAFETY: Loads the Windows system DLL `WinHvPlatform.dll` strictly from
    // System32 and frees it unconditionally before returning.
    let module =
        unsafe { LoadLibraryExW(dll.as_ptr(), ptr::null_mut(), LOAD_LIBRARY_SEARCH_SYSTEM32) };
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

/// Formats the Windows OS caption using Microsoft's documented build-number
/// quirk: builds `>= 22000` still store `"Windows 10 ..."` in the registry
/// `ProductName`, so we rewrite the leading prefix to `"Windows 11"` and
/// prepend `"Microsoft "` when absent.
#[must_use]
pub fn format_windows_os_caption(product_name: &str, build_number: Option<u32>) -> String {
    let trimmed = product_name.trim();
    let adjusted = if build_number.is_some_and(|b| b >= 22_000) {
        if let Some(rest) = trimmed.strip_prefix("Windows 10") {
            format!("Windows 11{rest}")
        } else {
            trimmed.to_owned()
        }
    } else {
        trimmed.to_owned()
    };
    if adjusted.starts_with("Microsoft ") {
        adjusted
    } else {
        format!("Microsoft {adjusted}")
    }
}

fn read_hklm_string(subkey: &str, value_name: &str) -> Option<String> {
    let wide_subkey = to_wide_null(subkey);
    let mut hkey: HKEY = ptr::null_mut();
    // SAFETY: Opens the read-only OS version key and closes it before returning.
    let status = unsafe {
        RegOpenKeyExW(
            HKEY_LOCAL_MACHINE,
            wide_subkey.as_ptr(),
            0,
            KEY_READ,
            &raw mut hkey,
        )
    };
    if status != ERROR_SUCCESS || hkey.is_null() {
        return None;
    }

    let wide_value = to_wide_null(value_name);
    let mut value_type: REG_VALUE_TYPE = 0;
    let mut size_bytes: u32 = 0;
    // SAFETY: First call queries required buffer size in bytes for the registry value.
    let size_status = unsafe {
        RegQueryValueExW(
            hkey,
            wide_value.as_ptr(),
            ptr::null(),
            &raw mut value_type,
            ptr::null_mut(),
            &raw mut size_bytes,
        )
    };
    if size_status != ERROR_SUCCESS || value_type != REG_SZ || size_bytes == 0 {
        // SAFETY: Closes key opened above.
        unsafe {
            RegCloseKey(hkey);
        }
        return None;
    }

    let mut buf = vec![0u16; (size_bytes as usize).div_ceil(2)];
    let mut actual_bytes = u32::try_from(buf.len().saturating_mul(2)).unwrap_or(size_bytes);
    // SAFETY: `buf` is properly aligned for UTF-16 and large enough for `actual_bytes`.
    let read_status = unsafe {
        RegQueryValueExW(
            hkey,
            wide_value.as_ptr(),
            ptr::null(),
            &raw mut value_type,
            buf.as_mut_ptr().cast(),
            &raw mut actual_bytes,
        )
    };
    // SAFETY: Closes key opened above.
    unsafe {
        RegCloseKey(hkey);
    }
    if read_status != ERROR_SUCCESS || value_type != REG_SZ {
        return None;
    }
    let units = (actual_bytes as usize / 2).min(buf.len());
    let slice = buf.get(..units).unwrap_or(&[]);
    let end = slice.iter().position(|&c| c == 0).unwrap_or(slice.len());
    let text = String::from_utf16_lossy(slice.get(..end).unwrap_or(&[]));
    (!text.trim().is_empty()).then_some(text)
}

/// Reads the authoritative Windows caption from
/// `HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion`.
#[must_use]
pub fn probe_os_caption() -> String {
    const CURRENT_VERSION_KEY: &str = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion";
    let Some(product_name) = read_hklm_string(CURRENT_VERSION_KEY, "ProductName") else {
        return format!("Microsoft Windows ({})", std::env::consts::OS);
    };
    let build_number = read_hklm_string(CURRENT_VERSION_KEY, "CurrentBuildNumber")
        .and_then(|s| s.trim().parse().ok());
    format_windows_os_caption(&product_name, build_number)
}

/// Classifies an HCS `HRESULT` returned from enumeration.
#[must_use]
const fn classify_hcs_hr(hr: i32) -> &'static str {
    if hr == 0 {
        "available"
    } else if hr == HCS_E_UNPRIVILEGED || hr == E_ACCESSDENIED {
        "access_denied"
    } else {
        "dll_present_unprivileged"
    }
}

/// Checks whether Host Compute Service (`computecore.dll`) is present and
/// actually enumerable on the host.
///
/// Reports:
/// - `"missing"` when `computecore.dll` cannot be loaded
/// - `"available"` only when `HcsEnumerateComputeSystems` succeeds (`S_OK`)
/// - `"access_denied"` when enumeration fails with `0x8037011B` or `E_ACCESSDENIED`
/// - `"dll_present_unprivileged"` when the DLL loads without confirmed enumeration
#[must_use]
pub fn probe_hcs_status() -> String {
    let dll = to_wide_null("computecore.dll");
    // SAFETY: Loads system DLL `computecore.dll` strictly from System32 and frees it before returning.
    let module =
        unsafe { LoadLibraryExW(dll.as_ptr(), ptr::null_mut(), LOAD_LIBRARY_SEARCH_SYSTEM32) };
    if module.is_null() {
        return "missing".to_owned();
    }

    // SAFETY: `module` is valid and all symbol names are null-terminated ASCII.
    let (create_sym, enum_sym, wait_sym, close_sym) = unsafe {
        (
            GetProcAddress(module, c"HcsCreateOperation".as_ptr().cast()),
            GetProcAddress(module, c"HcsEnumerateComputeSystems".as_ptr().cast()),
            GetProcAddress(module, c"HcsWaitForOperationResult".as_ptr().cast()),
            GetProcAddress(module, c"HcsCloseOperation".as_ptr().cast()),
        )
    };

    let status = if let (Some(c_fn), Some(e_fn), Some(w_fn), Some(cl_fn)) =
        (create_sym, enum_sym, wait_sym, close_sym)
    {
        // SAFETY: All four symbols match Microsoft's documented `ComputeCore.h` ABI.
        let hcs_create: HcsCreateOperationFn = unsafe { std::mem::transmute(c_fn) };
        // SAFETY: Matches `HcsEnumerateComputeSystems(PCWSTR, HCS_OPERATION) -> HRESULT`.
        let hcs_enum: HcsEnumerateComputeSystemsFn = unsafe { std::mem::transmute(e_fn) };
        // SAFETY: Matches `HcsWaitForOperationResult(HCS_OPERATION, DWORD, PWSTR*) -> HRESULT`.
        let hcs_wait: HcsWaitForOperationResultFn = unsafe { std::mem::transmute(w_fn) };
        // SAFETY: Matches `HcsCloseOperation(HCS_OPERATION)`.
        let hcs_close: HcsCloseOperationFn = unsafe { std::mem::transmute(cl_fn) };

        // SAFETY: Creating a synchronous-waited HCS operation handle with no callback.
        let op = unsafe { hcs_create(ptr::null(), None) };
        if op.is_null() {
            "dll_present_unprivileged"
        } else {
            // SAFETY: `op` is a valid non-null `HCS_OPERATION`; null query lists all systems.
            let enum_hr = unsafe { hcs_enum(ptr::null(), op) };
            let result = if enum_hr != 0 {
                classify_hcs_hr(enum_hr)
            } else {
                let mut result_doc: *mut u16 = ptr::null_mut();
                // SAFETY: `op` is valid and `result_doc` is a writable output pointer.
                let wait_hr = unsafe { hcs_wait(op, HCS_ENUM_TIMEOUT_MS, &raw mut result_doc) };
                if !result_doc.is_null() {
                    // SAFETY: `HcsWaitForOperationResult` allocates `result_doc` via `LocalAlloc`.
                    unsafe {
                        LocalFree(result_doc.cast());
                    }
                }
                classify_hcs_hr(wait_hr)
            };
            // SAFETY: Releases the `HCS_OPERATION` handle created above.
            unsafe {
                hcs_close(op);
            }
            result
        }
    } else {
        "dll_present_unprivileged"
    };

    // SAFETY: `module` was returned by `LoadLibraryW`.
    unsafe {
        FreeLibrary(module);
    }
    status.to_owned()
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
    // SAFETY: Loads system library `kernel32.dll` strictly from System32 and frees it before returning.
    let module =
        unsafe { LoadLibraryExW(dll.as_ptr(), ptr::null_mut(), LOAD_LIBRARY_SEARCH_SYSTEM32) };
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
    let wide: Vec<u16> = path
        .as_os_str()
        .encode_wide()
        .chain(std::iter::once(0))
        .collect();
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
        os_caption: probe_os_caption(),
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
    fn os_caption_applies_win11_build_quirk_and_microsoft_prefix() {
        assert_eq!(
            format_windows_os_caption("Windows 10 Home", Some(26100)),
            "Microsoft Windows 11 Home"
        );
        assert_eq!(
            format_windows_os_caption("Windows 10 Pro", Some(19045)),
            "Microsoft Windows 10 Pro"
        );
        assert_eq!(
            format_windows_os_caption("Microsoft Windows 11 Enterprise", Some(22631)),
            "Microsoft Windows 11 Enterprise"
        );
    }

    #[test]
    fn hcs_hr_classification_is_honest() {
        assert_eq!(classify_hcs_hr(0), "available");
        assert_eq!(classify_hcs_hr(HCS_E_UNPRIVILEGED), "access_denied");
        assert_eq!(classify_hcs_hr(E_ACCESSDENIED), "access_denied");
        assert_eq!(classify_hcs_hr(-1), "dll_present_unprivileged");
    }

    #[test]
    fn probe_snapshot_returns_valid_host_data() {
        let snap = collect_probe_snapshot(Path::new(r"C:\"));
        assert_ne!(snap.arch, "");
        assert!(snap.os_caption.starts_with("Microsoft "));
        assert!(snap.free_disk_gb >= 0.0);
        assert!(snap.free_ram_mb >= 0.0);
    }
}

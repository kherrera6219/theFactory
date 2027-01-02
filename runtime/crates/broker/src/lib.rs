#![deny(unsafe_op_in_unsafe_fn)]

//! Minimal privileged broker foundation (`02.4`, `AUD-03`).
//!
//! Exposes a strict fixed-verb allowlist, fail-closed template path validation,
//! and process startup hardening helpers (DLL search path restriction,
//! `SeImpersonatePrivilege` removal, and `SERVICE_SID_TYPE_RESTRICTED`).
//! Never impersonates client tokens.

use std::path::{Path, PathBuf};
use std::ptr;

use runtime_core::{
    is_valid_installation_id, parse_job_descriptor, validate_job_descriptor, JobDescriptor,
    JobValidationError,
};
use thiserror::Error;
use windows_sys::Win32::Foundation::{CloseHandle, GetLastError, HANDLE, LUID};
use windows_sys::Win32::Security::{
    AdjustTokenPrivileges, LookupPrivilegeValueW, LUID_AND_ATTRIBUTES, SE_PRIVILEGE_REMOVED,
    TOKEN_ADJUST_PRIVILEGES, TOKEN_PRIVILEGES, TOKEN_QUERY,
};
use windows_sys::Win32::System::LibraryLoader::{
    SetDefaultDllDirectories, LOAD_LIBRARY_SEARCH_SYSTEM32,
};
use windows_sys::Win32::System::Threading::{GetCurrentProcess, OpenProcessToken};

/// Win32 `SERVICE_SID_TYPE_RESTRICTED` constant (matches `winsvc.h`).
pub const SERVICE_SID_TYPE_RESTRICTED: u32 = 3;

/// Fixed allowlist of privileged broker verbs.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub enum BrokerVerb {
    VerifyHostVirt,
    EnsureOptionalFeatures,
    RegisterVmTemplate,
    RemoveVmTemplate,
}

impl BrokerVerb {
    /// Parses a verb string strictly against the fixed allowlist.
    ///
    /// # Errors
    ///
    /// Returns [`BrokerError::UnknownVerb`] for any value outside the allowlist.
    pub fn parse(raw: &str) -> Result<Self, BrokerError> {
        match raw {
            "VerifyHostVirt" => Ok(Self::VerifyHostVirt),
            "EnsureOptionalFeatures" => Ok(Self::EnsureOptionalFeatures),
            "RegisterVmTemplate" => Ok(Self::RegisterVmTemplate),
            "RemoveVmTemplate" => Ok(Self::RemoveVmTemplate),
            _ => Err(BrokerError::UnknownVerb(raw.to_owned())),
        }
    }
}

/// Errors returned by broker verb parsing, path validation, or startup hardening.
#[derive(Debug, Error, PartialEq, Eq)]
pub enum BrokerError {
    #[error("unknown broker verb rejected: {0}")]
    UnknownVerb(String),
    #[error("invalid installation_id rejected: {0}")]
    InvalidInstallationId(String),
    #[error("broker path rejected ({reason}): {path}")]
    InvalidPath { path: String, reason: &'static str },
    #[error("broker hardening `{op}` failed with Win32 error {win32_error}")]
    HardeningWin32 { op: &'static str, win32_error: u32 },
    #[error("job VM contract rejected: {0}")]
    InvalidJobContract(#[from] JobValidationError),
}

/// Validates a sibling-VM [`JobDescriptor`] before any broker-side provisioning.
///
/// # Errors
///
/// Returns [`BrokerError::InvalidJobContract`] if the descriptor violates
/// `04.1` isolation, `GAP-24`, `GAP-26`, or `AUD-16` policies.
pub fn validate_job_vm_descriptor(descriptor: &JobDescriptor) -> Result<(), BrokerError> {
    validate_job_descriptor(descriptor)?;
    Ok(())
}

/// Parses and validates a sibling-VM job descriptor JSON payload.
///
/// # Errors
///
/// Returns [`BrokerError::InvalidJobContract`] if deserialization or policy
/// validation fails.
pub fn validate_job_vm_json(raw: &str) -> Result<JobDescriptor, BrokerError> {
    let descriptor = parse_job_descriptor(raw)?;
    validate_job_descriptor(&descriptor)?;
    Ok(descriptor)
}

/// Returns the required service SID isolation type (`SERVICE_SID_TYPE_RESTRICTED`).
#[must_use]
pub const fn restricted_service_sid_type() -> u32 {
    SERVICE_SID_TYPE_RESTRICTED
}

fn reject_unsafe_template_candidate(candidate: &str) -> Result<(), BrokerError> {
    if candidate.is_empty() {
        return Err(BrokerError::InvalidPath {
            path: candidate.to_owned(),
            reason: "empty path",
        });
    }
    if candidate.contains('\0') || candidate.chars().any(char::is_control) {
        return Err(BrokerError::InvalidPath {
            path: candidate.to_owned(),
            reason: "control character or null byte rejected",
        });
    }
    if candidate.chars().any(|c| {
        matches!(
            c,
            ';' | '&' | '|' | '$' | '`' | '<' | '>' | '^' | '%' | '!' | '"'
        )
    }) {
        return Err(BrokerError::InvalidPath {
            path: candidate.to_owned(),
            reason: "shell metacharacter rejected",
        });
    }
    if candidate.starts_with("\\\\") || candidate.starts_with("//") {
        return Err(BrokerError::InvalidPath {
            path: candidate.to_owned(),
            reason: "UNC path rejected",
        });
    }
    if candidate.starts_with('/') {
        return Err(BrokerError::InvalidPath {
            path: candidate.to_owned(),
            reason: "POSIX path rejected",
        });
    }
    let bytes = candidate.as_bytes();
    let has_drive = bytes.first().is_some_and(u8::is_ascii_alphabetic)
        && bytes.get(1) == Some(&b':')
        && bytes.get(2).is_some_and(|c| *c == b'\\' || *c == b'/');
    if !has_drive {
        return Err(BrokerError::InvalidPath {
            path: candidate.to_owned(),
            reason: "drive-absolute Windows path required",
        });
    }
    if candidate.get(2..).is_some_and(|rest| rest.contains(':')) {
        return Err(BrokerError::InvalidPath {
            path: candidate.to_owned(),
            reason: "NTFS alternate data stream rejected",
        });
    }
    if candidate
        .split(['\\', '/'])
        .filter(|seg| !seg.is_empty())
        .any(|seg| seg == ".." || seg.ends_with('.') || seg.ends_with(' '))
    {
        return Err(BrokerError::InvalidPath {
            path: candidate.to_owned(),
            reason: "path traversal or trailing dot/space rejected",
        });
    }
    Ok(())
}

/// Validates that `candidate` is strictly located under
/// `<program_files>\theFactory\templates\<installation_id>\...` with no
/// traversal, UNC, POSIX paths, ADS, or shell metacharacters.
///
/// # Errors
///
/// Returns [`BrokerError`] if `installation_id` or `candidate` fails validation.
pub fn validate_template_path_with_root(
    program_files_root: &str,
    installation_id: &str,
    candidate: &str,
) -> Result<PathBuf, BrokerError> {
    if !is_valid_installation_id(installation_id) {
        return Err(BrokerError::InvalidInstallationId(
            installation_id.to_owned(),
        ));
    }
    reject_unsafe_template_candidate(candidate)?;

    let root = program_files_root.trim_end_matches(['\\', '/']);
    let expected_prefix = format!(r"{root}\theFactory\templates\{installation_id}\");
    let normalized_candidate = candidate.replace('/', "\\");
    if normalized_candidate.len() <= expected_prefix.len() {
        return Err(BrokerError::InvalidPath {
            path: candidate.to_owned(),
            reason: "path must reside inside installation template directory",
        });
    }
    let prefix_match = normalized_candidate
        .get(..expected_prefix.len())
        .is_some_and(|p| p.eq_ignore_ascii_case(&expected_prefix));
    if !prefix_match {
        return Err(BrokerError::InvalidPath {
            path: candidate.to_owned(),
            reason: "path escapes approved templates root",
        });
    }

    // Resolve symlinks/junctions when both paths exist on disk.
    if let (Ok(canon_root), Ok(canon_cand)) = (
        std::fs::canonicalize(&expected_prefix),
        std::fs::canonicalize(&normalized_candidate),
    ) {
        if !canon_cand.starts_with(&canon_root) {
            return Err(BrokerError::InvalidPath {
                path: candidate.to_owned(),
                reason: "canonical path escapes approved templates root",
            });
        }
    }

    Ok(Path::new(&normalized_candidate).to_path_buf())
}

/// Validates a template path against `%ProgramFiles%`.
///
/// # Errors
///
/// Returns [`BrokerError`] if `%ProgramFiles%` is unset or validation fails.
pub fn validate_template_path(
    installation_id: &str,
    candidate: &str,
) -> Result<PathBuf, BrokerError> {
    let program_files =
        std::env::var("ProgramFiles").unwrap_or_else(|_| r"C:\Program Files".to_owned());
    validate_template_path_with_root(&program_files, installation_id, candidate)
}

/// Restricts default DLL search order to `System32` (`LOAD_LIBRARY_SEARCH_SYSTEM32`).
///
/// # Errors
///
/// Returns [`BrokerError::HardeningWin32`] if `SetDefaultDllDirectories` fails.
pub fn harden_dll_search_path() -> Result<(), BrokerError> {
    // SAFETY: Passes the documented constant `LOAD_LIBRARY_SEARCH_SYSTEM32` with
    // no pointers or preconditions.
    let ok = unsafe { SetDefaultDllDirectories(LOAD_LIBRARY_SEARCH_SYSTEM32) };
    if ok == 0 {
        // SAFETY: Reads thread last-error immediately after failed Win32 call.
        let win32_error = unsafe { GetLastError() };
        return Err(BrokerError::HardeningWin32 {
            op: "SetDefaultDllDirectories",
            win32_error,
        });
    }
    Ok(())
}

/// Permanently removes `SeImpersonatePrivilege` from the current process token
/// using `AdjustTokenPrivileges`.
///
/// Succeeds cleanly if the process token does not hold the privilege.
///
/// # Errors
///
/// Returns [`BrokerError::HardeningWin32`] if token opening or privilege lookup fails.
pub fn strip_impersonate_privilege() -> Result<(), BrokerError> {
    let mut token: HANDLE = ptr::null_mut();
    // SAFETY: Opens current process token strictly to strip a privilege.
    let ok = unsafe {
        OpenProcessToken(
            GetCurrentProcess(),
            TOKEN_ADJUST_PRIVILEGES | TOKEN_QUERY,
            &raw mut token,
        )
    };
    if ok == 0 {
        // SAFETY: Reads thread last-error immediately after failed Win32 call.
        let win32_error = unsafe { GetLastError() };
        return Err(BrokerError::HardeningWin32 {
            op: "OpenProcessToken",
            win32_error,
        });
    }

    let priv_name: Vec<u16> = "SeImpersonatePrivilege\0".encode_utf16().collect();
    let mut luid = LUID {
        LowPart: 0,
        HighPart: 0,
    };
    // SAFETY: `priv_name` is null-terminated UTF-16 and `luid` is writable.
    let lookup_ok =
        unsafe { LookupPrivilegeValueW(ptr::null(), priv_name.as_ptr(), &raw mut luid) };
    if lookup_ok == 0 {
        // SAFETY: Reads last error and closes token handle opened above.
        let win32_error = unsafe { GetLastError() };
        unsafe {
            CloseHandle(token);
        }
        return Err(BrokerError::HardeningWin32 {
            op: "LookupPrivilegeValueW",
            win32_error,
        });
    }

    let tp = TOKEN_PRIVILEGES {
        PrivilegeCount: 1,
        Privileges: [LUID_AND_ATTRIBUTES {
            Luid: luid,
            Attributes: SE_PRIVILEGE_REMOVED,
        }],
    };
    // SAFETY: `tp` has `PrivilegeCount = 1` matching its inline array length.
    let adj_ok = unsafe {
        AdjustTokenPrivileges(token, 0, &raw const tp, 0, ptr::null_mut(), ptr::null_mut())
    };
    // SAFETY: Reads last error immediately after `AdjustTokenPrivileges`.
    let adj_err = unsafe { GetLastError() };
    // SAFETY: Closes token handle opened above.
    unsafe {
        CloseHandle(token);
    }
    if adj_ok == 0 {
        return Err(BrokerError::HardeningWin32 {
            op: "AdjustTokenPrivileges",
            win32_error: adj_err,
        });
    }
    Ok(())
}

#[cfg(test)]
#[allow(clippy::unwrap_used, clippy::expect_used, clippy::panic)]
mod tests {
    use super::*;

    #[test]
    fn allowlist_accepts_four_verbs_and_rejects_others() {
        for v in [
            "VerifyHostVirt",
            "EnsureOptionalFeatures",
            "RegisterVmTemplate",
            "RemoveVmTemplate",
        ] {
            assert!(BrokerVerb::parse(v).is_ok());
        }
        for bad in ["ExecShell", "RunPowerShell", "verifyhostvirt", ""] {
            assert!(matches!(
                BrokerVerb::parse(bad),
                Err(BrokerError::UnknownVerb(_))
            ));
        }
    }

    #[test]
    fn template_path_validator_blocks_injection_traversal_and_bad_install_id() {
        let root = r"C:\Program Files";
        let ok = validate_template_path_with_root(
            root,
            "inst-alpha",
            r"C:\Program Files\theFactory\templates\inst-alpha\debian.vhdx",
        );
        assert!(ok.is_ok());

        for bad_path in [
            r"C:\Program Files\theFactory\templates\inst-alpha\..\other\x.vhdx",
            r"\\evil\share\templates\inst-alpha\debian.vhdx",
            "/var/lib/thefactory/templates/inst-alpha/debian.vhdx",
            r"C:\Program Files\theFactory\templates\inst-alpha\a;whoami.vhdx",
            r"C:\Program Files\theFactory\templates\inst-alpha\a&calc.vhdx",
            r"C:\Program Files\theFactory\templates\inst-alpha\a|dir.vhdx",
            r"C:\Program Files\theFactory\templates\inst-alpha\$(id).vhdx",
            r"C:\Program Files\theFactory\templates\inst-alpha\`id`.vhdx",
            r"C:\Program Files\theFactory\templates\inst-alpha\a<b.vhdx",
            r"C:\Program Files\theFactory\templates\inst-alpha\a>b.vhdx",
            r"C:\Program Files\theFactory\templates\inst-alpha\a^b.vhdx",
            r"C:\Program Files\theFactory\templates\inst-alpha\%PATH%.vhdx",
            r"C:\Program Files\theFactory\templates\inst-alpha\a!b.vhdx",
            "C:\\Program Files\\theFactory\\templates\\inst-alpha\\a\"b.vhdx",
            "C:\\Program Files\\theFactory\\templates\\inst-alpha\\a\nb.vhdx",
            "C:\\Program Files\\theFactory\\templates\\inst-alpha\\a\tb.vhdx",
            r"C:\Program Files\theFactory\templates\inst-alpha\debian.vhdx:ads",
            r"C:\Program Files\theFactory\templates\inst-alpha\debian.vhdx.",
            r"C:\Program Files\theFactory\templates\inst-alpha\debian.vhdx ",
            r"C:\Windows\System32\cmd.exe",
            r"C:\Program Files\theFactory\templates\inst-beta\debian.vhdx",
        ] {
            assert!(
                validate_template_path_with_root(root, "inst-alpha", bad_path).is_err(),
                "expected rejection for `{bad_path}`"
            );
        }

        assert!(matches!(
            validate_template_path_with_root(
                root,
                "inst-alpha.",
                r"C:\Program Files\theFactory\templates\inst-alpha.\a.vhdx"
            ),
            Err(BrokerError::InvalidInstallationId(_))
        ));

        assert!(matches!(
            validate_template_path_with_root(
                root,
                "../evil",
                r"C:\Program Files\theFactory\templates\evil\a.vhdx"
            ),
            Err(BrokerError::InvalidInstallationId(_))
        ));
    }

    #[test]
    fn hardening_helpers_report_restricted_sid_and_dll_order() {
        assert_eq!(restricted_service_sid_type(), SERVICE_SID_TYPE_RESTRICTED);
        assert!(harden_dll_search_path().is_ok());
    }
}

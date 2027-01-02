//! OS-enforced exclusive installation lock (v3 Bug #1 fix).
//!
//! Holds an open Win32 file handle with `dwShareMode = 0` for the lifetime of
//! the owning supervisor process. When the process exits or crashes, Windows
//! automatically releases the handle, eliminating stale-PID lockouts.

use std::path::{Path, PathBuf};
use std::ptr;

use thiserror::Error;
use windows_sys::Win32::Foundation::{
    CloseHandle, GetLastError, ERROR_LOCK_VIOLATION, ERROR_SHARING_VIOLATION, GENERIC_READ,
    GENERIC_WRITE, HANDLE, INVALID_HANDLE_VALUE,
};
use windows_sys::Win32::Storage::FileSystem::{CreateFileW, FILE_ATTRIBUTE_NORMAL, OPEN_ALWAYS};

use crate::to_wide_null;

/// Errors returned when acquiring an [`ExclusiveInstallLock`].
#[derive(Debug, Error)]
pub enum LockError {
    #[error("ownership lock conflict on {path}: another runtime instance holds the lock")]
    OwnershipLockConflict { path: PathBuf },
    #[error("failed to acquire lock on {path}: Win32 error {win32_error}")]
    Win32 { path: PathBuf, win32_error: u32 },
    #[error("failed to create lock directory {path}: {source}")]
    CreateDir {
        path: PathBuf,
        source: std::io::Error,
    },
}

/// Process-lifetime exclusive OS lock backed by a `dwShareMode = 0` Win32 handle.
#[derive(Debug)]
pub struct ExclusiveInstallLock {
    handle: HANDLE,
    path: PathBuf,
}

// SAFETY: A Win32 file HANDLE owned exclusively by this struct can safely be
// moved across threads; no interior mutability or unsynchronized aliasing occurs.
unsafe impl Send for ExclusiveInstallLock {}

impl ExclusiveInstallLock {
    /// Acquires an exclusive lock at `path`, creating parent directories and the
    /// lock file if absent.
    ///
    /// # Errors
    ///
    /// Returns [`LockError::OwnershipLockConflict`] if another handle already
    /// holds the lock, or [`LockError::Win32`] / [`LockError::CreateDir`] otherwise.
    pub fn acquire(path: &Path) -> Result<Self, LockError> {
        if let Some(parent) = path.parent() {
            if !parent.as_os_str().is_empty() {
                std::fs::create_dir_all(parent).map_err(|source| LockError::CreateDir {
                    path: parent.to_path_buf(),
                    source,
                })?;
            }
        }
        let wide = to_wide_null(&path.to_string_lossy());
        // SAFETY: `wide` is null-terminated and lives for the duration of the
        // call. `lpSecurityAttributes` and `hTemplateFile` are valid null pointers.
        let handle = unsafe {
            CreateFileW(
                wide.as_ptr(),
                GENERIC_READ | GENERIC_WRITE,
                0, // dwShareMode = 0: strict OS-enforced exclusive lock
                ptr::null(),
                OPEN_ALWAYS,
                FILE_ATTRIBUTE_NORMAL,
                ptr::null_mut(),
            )
        };
        if handle == INVALID_HANDLE_VALUE {
            // SAFETY: Calling `GetLastError` immediately after a failed Win32 API
            // call reads this thread's last-error code.
            let err = unsafe { GetLastError() };
            if err == ERROR_SHARING_VIOLATION || err == ERROR_LOCK_VIOLATION {
                return Err(LockError::OwnershipLockConflict {
                    path: path.to_path_buf(),
                });
            }
            return Err(LockError::Win32 {
                path: path.to_path_buf(),
                win32_error: err,
            });
        }
        Ok(Self {
            handle,
            path: path.to_path_buf(),
        })
    }

    /// Returns the path of the held lock file.
    #[must_use]
    pub fn path(&self) -> &Path {
        &self.path
    }
}

impl Drop for ExclusiveInstallLock {
    fn drop(&mut self) {
        if self.handle != INVALID_HANDLE_VALUE && !self.handle.is_null() {
            // SAFETY: `self.handle` is a valid, uniquely owned Win32 handle
            // obtained from `CreateFileW` and closed exactly once on drop.
            unsafe {
                CloseHandle(self.handle);
            }
            self.handle = INVALID_HANDLE_VALUE;
        }
    }
}

#[cfg(test)]
#[allow(clippy::unwrap_used, clippy::expect_used, clippy::panic)]
mod tests {
    use super::*;

    #[test]
    fn double_acquire_conflicts_and_drop_releases() {
        let dir = tempfile::tempdir().unwrap();
        let lock_path = dir.path().join("runtime.lock");

        let first = ExclusiveInstallLock::acquire(&lock_path).unwrap();
        let err = ExclusiveInstallLock::acquire(&lock_path).unwrap_err();
        assert!(matches!(err, LockError::OwnershipLockConflict { .. }));

        drop(first);
        let second = ExclusiveInstallLock::acquire(&lock_path).unwrap();
        assert_eq!(second.path(), lock_path.as_path());
    }
}

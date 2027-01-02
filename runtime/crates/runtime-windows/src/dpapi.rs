//! Current-user Windows DPAPI protection (`AUD-33`).
//!
//! Always passes `CRYPTPROTECT_UI_FORBIDDEN` and NEVER passes
//! `CRYPTPROTECT_LOCAL_MACHINE`, binding ciphertext to the current Windows user
//! profile and application-specific entropy.

use std::ptr;

use thiserror::Error;
use windows_sys::Win32::Foundation::{GetLastError, LocalFree};
use windows_sys::Win32::Security::Cryptography::{
    CryptProtectData, CryptUnprotectData, CRYPTPROTECT_UI_FORBIDDEN, CRYPT_INTEGER_BLOB,
};
use zeroize::{Zeroize, Zeroizing};

/// Application-specific DPAPI entropy binding v4 runtime secrets.
pub const DPAPI_APP_ENTROPY: &[u8] = b"theFactory.v4.runtime.dpapi.v1";

/// Errors returned by DPAPI protect/unprotect operations.
#[derive(Debug, Error)]
pub enum DpapiError {
    #[error("DPAPI payload exceeds u32 length limit")]
    InputTooLarge,
    #[error("DPAPI returned an empty/null output buffer")]
    InvalidOutput,
    #[error("DPAPI {op} failed with Win32 error {win32_error}")]
    Win32 { op: &'static str, win32_error: u32 },
}

/// Protects `plaintext` with current-user DPAPI and [`DPAPI_APP_ENTROPY`].
///
/// # Errors
///
/// Returns [`DpapiError`] if encryption fails or input length overflows `u32`.
pub fn protect_current_user(plaintext: &[u8]) -> Result<Vec<u8>, DpapiError> {
    protect_current_user_with_entropy(plaintext, DPAPI_APP_ENTROPY)
}

/// Protects `plaintext` with current-user DPAPI and caller-supplied entropy.
///
/// Never uses `CRYPTPROTECT_LOCAL_MACHINE`.
///
/// # Errors
///
/// Returns [`DpapiError`] if encryption fails or input length overflows `u32`.
pub fn protect_current_user_with_entropy(
    plaintext: &[u8],
    entropy: &[u8],
) -> Result<Vec<u8>, DpapiError> {
    let data_len = u32::try_from(plaintext.len()).map_err(|_| DpapiError::InputTooLarge)?;
    let entropy_len = u32::try_from(entropy.len()).map_err(|_| DpapiError::InputTooLarge)?;

    let mut data_in = CRYPT_INTEGER_BLOB {
        cbData: data_len,
        pbData: plaintext.as_ptr().cast_mut(),
    };
    let mut entropy_blob = CRYPT_INTEGER_BLOB {
        cbData: entropy_len,
        pbData: entropy.as_ptr().cast_mut(),
    };
    let mut data_out = CRYPT_INTEGER_BLOB {
        cbData: 0,
        pbData: ptr::null_mut(),
    };

    // SAFETY: `data_in` and `entropy_blob` point to valid immutable buffers for
    // the duration of the call; DPAPI does not mutate input blobs. Flags
    // strictly use `CRYPTPROTECT_UI_FORBIDDEN` (current-user scope only).
    let ok = unsafe {
        CryptProtectData(
            &raw mut data_in,
            ptr::null(),
            &raw mut entropy_blob,
            ptr::null_mut(),
            ptr::null(),
            CRYPTPROTECT_UI_FORBIDDEN,
            &raw mut data_out,
        )
    };
    if ok == 0 {
        // SAFETY: Reads thread last-error immediately after failed Win32 call.
        let win32_error = unsafe { GetLastError() };
        return Err(DpapiError::Win32 {
            op: "CryptProtectData",
            win32_error,
        });
    }
    if data_out.pbData.is_null() {
        return Err(DpapiError::InvalidOutput);
    }

    let Ok(out_len) = usize::try_from(data_out.cbData) else {
        // SAFETY: Free DPAPI-allocated buffer before returning error.
        unsafe {
            LocalFree(data_out.pbData.cast());
        }
        return Err(DpapiError::InputTooLarge);
    };
    // SAFETY: `CryptProtectData` succeeded and returned a `LocalAlloc`-allocated
    // buffer of `data_out.cbData` readable bytes.
    let bytes = unsafe { std::slice::from_raw_parts(data_out.pbData, out_len) }.to_vec();
    // SAFETY: `data_out.pbData` was allocated by `CryptProtectData` and must be
    // released with `LocalFree`.
    unsafe {
        LocalFree(data_out.pbData.cast());
    }
    Ok(bytes)
}

/// Unprotects `ciphertext` using current-user DPAPI and [`DPAPI_APP_ENTROPY`].
///
/// # Errors
///
/// Returns [`DpapiError`] if decryption fails (wrong user, wrong entropy, or corruption).
pub fn unprotect_current_user(ciphertext: &[u8]) -> Result<Zeroizing<Vec<u8>>, DpapiError> {
    unprotect_current_user_with_entropy(ciphertext, DPAPI_APP_ENTROPY)
}

/// Unprotects `ciphertext` using current-user DPAPI and caller-supplied entropy.
///
/// Zeroizes the native Win32 plaintext buffer before freeing it and returns
/// plaintext wrapped in [`Zeroizing`].
///
/// # Errors
///
/// Returns [`DpapiError`] if decryption fails.
pub fn unprotect_current_user_with_entropy(
    ciphertext: &[u8],
    entropy: &[u8],
) -> Result<Zeroizing<Vec<u8>>, DpapiError> {
    let data_len = u32::try_from(ciphertext.len()).map_err(|_| DpapiError::InputTooLarge)?;
    let entropy_len = u32::try_from(entropy.len()).map_err(|_| DpapiError::InputTooLarge)?;

    let mut data_in = CRYPT_INTEGER_BLOB {
        cbData: data_len,
        pbData: ciphertext.as_ptr().cast_mut(),
    };
    let mut entropy_blob = CRYPT_INTEGER_BLOB {
        cbData: entropy_len,
        pbData: entropy.as_ptr().cast_mut(),
    };
    let mut data_out = CRYPT_INTEGER_BLOB {
        cbData: 0,
        pbData: ptr::null_mut(),
    };

    // SAFETY: `data_in` and `entropy_blob` point to valid immutable buffers for
    // the duration of the call; `CRYPTPROTECT_UI_FORBIDDEN` prevents UI prompts.
    let ok = unsafe {
        CryptUnprotectData(
            &raw mut data_in,
            ptr::null_mut(),
            &raw mut entropy_blob,
            ptr::null_mut(),
            ptr::null(),
            CRYPTPROTECT_UI_FORBIDDEN,
            &raw mut data_out,
        )
    };
    if ok == 0 {
        // SAFETY: Reads thread last-error immediately after failed Win32 call.
        let win32_error = unsafe { GetLastError() };
        return Err(DpapiError::Win32 {
            op: "CryptUnprotectData",
            win32_error,
        });
    }
    if data_out.pbData.is_null() {
        return Err(DpapiError::InvalidOutput);
    }

    let Ok(out_len) = usize::try_from(data_out.cbData) else {
        // SAFETY: Free DPAPI-allocated buffer before returning error.
        unsafe {
            LocalFree(data_out.pbData.cast());
        }
        return Err(DpapiError::InputTooLarge);
    };
    // SAFETY: `CryptUnprotectData` succeeded and returned a writable
    // `LocalAlloc`-allocated buffer of `data_out.cbData` bytes.
    let out_slice = unsafe { std::slice::from_raw_parts_mut(data_out.pbData, out_len) };
    let plaintext = Zeroizing::new(out_slice.to_vec());
    out_slice.zeroize();
    // SAFETY: `data_out.pbData` was allocated by `CryptUnprotectData` and must
    // be released with `LocalFree`.
    unsafe {
        LocalFree(data_out.pbData.cast());
    }
    Ok(plaintext)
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

    #[test]
    fn dpapi_roundtrip_and_wrong_entropy_fail_closed() {
        let secret = b"synthetic-test-token-value-12345";
        let blob = protect_current_user(secret).unwrap();
        assert_ne!(blob.as_slice(), secret.as_slice());

        let recovered = unprotect_current_user(&blob).unwrap();
        assert_eq!(recovered.as_slice(), secret.as_slice());

        let wrong_entropy = unprotect_current_user_with_entropy(&blob, b"wrong-entropy");
        assert!(wrong_entropy.is_err());

        let mut tampered = blob;
        if let Some(last) = tampered.last_mut() {
            *last ^= 0xFF;
        }
        assert!(unprotect_current_user(&tampered).is_err());
    }
}

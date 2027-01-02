//! Current-user Windows DPAPI protection (`AUD-33`).
//!
//! Always passes `CRYPTPROTECT_UI_FORBIDDEN` and NEVER passes
//! `CRYPTPROTECT_LOCAL_MACHINE`, binding ciphertext to the current Windows user
//! profile and application-specific entropy.

use std::fs::{self, OpenOptions};
use std::io::{Read, Write};
use std::path::{Path, PathBuf};
use std::ptr;
use std::sync::atomic::{AtomicU64, Ordering};

use thiserror::Error;
use windows_sys::Win32::Foundation::{GetLastError, LocalFree};
use windows_sys::Win32::Security::Cryptography::{
    CryptProtectData, CryptUnprotectData, CRYPTPROTECT_UI_FORBIDDEN, CRYPT_INTEGER_BLOB,
};
use zeroize::{Zeroize, Zeroizing};

static DPAPI_TMP_COUNTER: AtomicU64 = AtomicU64::new(0);

/// Application-specific DPAPI entropy binding v4 runtime secrets.
pub const DPAPI_APP_ENTROPY: &[u8] = b"theFactory.v4.runtime.dpapi.v1";

/// Required DEK length in raw bytes (256-bit key).
pub const DEK_BYTE_LEN: usize = 32;

/// Required DEK length in hex characters (64 hex chars = 32 bytes).
pub const DEK_HEX_LEN: usize = DEK_BYTE_LEN * 2;

/// Maximum permitted input hex file size for `--wrap-dek-dpapi`.
pub const MAX_DEK_HEX_FILE_BYTES: u64 = 256;

/// Maximum permitted wrapped DPAPI ciphertext size for `--unwrap-dek-dpapi`.
pub const MAX_WRAPPED_DEK_BYTES: u64 = 65_536;

/// Errors returned by DPAPI protect/unprotect and DEK file wrap/unwrap operations.
#[derive(Debug, Error)]
pub enum DpapiError {
    #[error("DPAPI payload exceeds u32 length limit")]
    InputTooLarge,
    #[error("DPAPI returned an empty/null output buffer")]
    InvalidOutput,
    #[error("DPAPI {op} failed with Win32 error {win32_error}")]
    Win32 { op: &'static str, win32_error: u32 },
    #[error("DEK input is not valid 64-character hexadecimal (32 bytes)")]
    InvalidDekHex,
    #[error("unwrapped DEK length mismatch: expected {DEK_BYTE_LEN} bytes, got {actual}")]
    InvalidDekLength { actual: usize },
    #[error("input file exceeds maximum size of {limit} bytes")]
    InputFileTooLarge { limit: u64 },
    #[error("symlink or reparse point rejected at `{0}`")]
    SymlinkOrReparsePoint(String),
    #[error("expected regular file at `{0}`")]
    NotRegularFile(String),
    #[error("I/O error on `{path}`: {source}")]
    Io {
        path: PathBuf,
        source: std::io::Error,
    },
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

fn is_reparse_point_or_symlink(meta: &fs::Metadata) -> bool {
    if meta.file_type().is_symlink() {
        return true;
    }
    #[cfg(windows)]
    {
        use std::os::windows::fs::MetadataExt;
        const FILE_ATTRIBUTE_REPARSE_POINT: u32 = 0x0400;
        if (meta.file_attributes() & FILE_ATTRIBUTE_REPARSE_POINT) != 0 {
            return true;
        }
    }
    false
}

fn reject_symlink_if_exists(path: &Path) -> Result<(), DpapiError> {
    match fs::symlink_metadata(path) {
        Ok(meta) => {
            if is_reparse_point_or_symlink(&meta) {
                return Err(DpapiError::SymlinkOrReparsePoint(
                    path.display().to_string(),
                ));
            }
            Ok(())
        }
        Err(err) if err.kind() == std::io::ErrorKind::NotFound => Ok(()),
        Err(source) => Err(DpapiError::Io {
            path: path.to_path_buf(),
            source,
        }),
    }
}

fn read_capped_regular_bytes(path: &Path, limit: u64) -> Result<Zeroizing<Vec<u8>>, DpapiError> {
    if let Some(parent) = path.parent() {
        if !parent.as_os_str().is_empty() {
            reject_symlink_if_exists(parent)?;
        }
    }
    let meta = fs::symlink_metadata(path).map_err(|source| DpapiError::Io {
        path: path.to_path_buf(),
        source,
    })?;
    if is_reparse_point_or_symlink(&meta) {
        return Err(DpapiError::SymlinkOrReparsePoint(
            path.display().to_string(),
        ));
    }
    if !meta.is_file() {
        return Err(DpapiError::NotRegularFile(path.display().to_string()));
    }
    if meta.len() > limit {
        return Err(DpapiError::InputFileTooLarge { limit });
    }

    let file = fs::File::open(path).map_err(|source| DpapiError::Io {
        path: path.to_path_buf(),
        source,
    })?;
    let opened_meta = file.metadata().map_err(|source| DpapiError::Io {
        path: path.to_path_buf(),
        source,
    })?;
    if !opened_meta.is_file() {
        return Err(DpapiError::NotRegularFile(path.display().to_string()));
    }
    if opened_meta.len() > limit {
        return Err(DpapiError::InputFileTooLarge { limit });
    }

    let mut buf = Zeroizing::new(Vec::new());
    let mut limited = file.take(limit.saturating_add(1));
    limited
        .read_to_end(&mut buf)
        .map_err(|source| DpapiError::Io {
            path: path.to_path_buf(),
            source,
        })?;
    if buf.len() as u64 > limit {
        return Err(DpapiError::InputFileTooLarge { limit });
    }
    Ok(buf)
}

fn write_bytes_atomic(out_path: &Path, bytes: &[u8]) -> Result<(), DpapiError> {
    let parent = out_path.parent().unwrap_or_else(|| Path::new("."));
    if !parent.as_os_str().is_empty() {
        reject_symlink_if_exists(parent)?;
        fs::create_dir_all(parent).map_err(|source| DpapiError::Io {
            path: parent.to_path_buf(),
            source,
        })?;
        reject_symlink_if_exists(parent)?;
    }

    match fs::symlink_metadata(out_path) {
        Ok(meta) => {
            if is_reparse_point_or_symlink(&meta) {
                return Err(DpapiError::SymlinkOrReparsePoint(
                    out_path.display().to_string(),
                ));
            }
            if !meta.is_file() {
                return Err(DpapiError::NotRegularFile(out_path.display().to_string()));
            }
        }
        Err(err) if err.kind() == std::io::ErrorKind::NotFound => {}
        Err(source) => {
            return Err(DpapiError::Io {
                path: out_path.to_path_buf(),
                source,
            });
        }
    }

    let file_name = out_path
        .file_name()
        .and_then(|n| n.to_str())
        .unwrap_or("dek.bin");
    let seq = DPAPI_TMP_COUNTER.fetch_add(1, Ordering::Relaxed);
    let tmp_path = parent.join(format!(".{file_name}.{}.{seq}.tmp", std::process::id()));

    let mut created = false;
    let write_res = (|| -> Result<(), std::io::Error> {
        let mut file = OpenOptions::new()
            .write(true)
            .create_new(true)
            .open(&tmp_path)?;
        created = true;
        file.write_all(bytes)?;
        file.flush()?;
        file.sync_all()?;
        drop(file);
        fs::rename(&tmp_path, out_path)?;
        Ok(())
    })();

    if let Err(source) = write_res {
        if created {
            let _ = fs::remove_file(&tmp_path);
        }
        return Err(DpapiError::Io {
            path: out_path.to_path_buf(),
            source,
        });
    }
    Ok(())
}

const fn hex_nibble(byte: u8) -> Option<u8> {
    match byte {
        b'0'..=b'9' => Some(byte - b'0'),
        b'a'..=b'f' => Some(byte - b'a' + 10),
        b'A'..=b'F' => Some(byte - b'A' + 10),
        _ => None,
    }
}

fn decode_dek_hex(raw_bytes: &[u8]) -> Result<Zeroizing<[u8; DEK_BYTE_LEN]>, DpapiError> {
    let start = raw_bytes
        .iter()
        .position(|b| !b.is_ascii_whitespace())
        .unwrap_or(raw_bytes.len());
    let end = raw_bytes
        .iter()
        .rposition(|b| !b.is_ascii_whitespace())
        .map_or(start, |i| i + 1);
    let trimmed = raw_bytes.get(start..end).unwrap_or(&[]);
    if trimmed.len() != DEK_HEX_LEN {
        return Err(DpapiError::InvalidDekHex);
    }

    let mut dek = Zeroizing::new([0u8; DEK_BYTE_LEN]);
    for i in 0..DEK_BYTE_LEN {
        let hi = trimmed
            .get(i * 2)
            .copied()
            .and_then(hex_nibble)
            .ok_or(DpapiError::InvalidDekHex)?;
        let lo = trimmed
            .get(i * 2 + 1)
            .copied()
            .and_then(hex_nibble)
            .ok_or(DpapiError::InvalidDekHex)?;
        let slot = dek.get_mut(i).ok_or(DpapiError::InvalidDekHex)?;
        *slot = (hi << 4) | lo;
    }
    Ok(dek)
}

fn encode_bytes_lower_hex(bytes: &[u8]) -> Zeroizing<String> {
    const HEX_LOWER: &[u8; 16] = b"0123456789abcdef";
    let mut out = Zeroizing::new(String::with_capacity(bytes.len() * 2));
    for &b in bytes {
        if let Some(&hi) = HEX_LOWER.get(usize::from(b >> 4)) {
            out.push(char::from(hi));
        }
        if let Some(&lo) = HEX_LOWER.get(usize::from(b & 0x0f)) {
            out.push(char::from(lo));
        }
    }
    out
}

/// Reads a 64-character hex (32-byte) DEK from `in_hex_path`, wraps it with
/// current-user Windows DPAPI (`AUD-08`), and atomically writes the ciphertext
/// to `out_path`.
///
/// Rejects symlinks/reparse points on both input and output paths (and their
/// immediate parent directories) and zeroizes all plaintext key buffers.
///
/// # Errors
///
/// Returns [`DpapiError`] on invalid key format, unsafe paths, size limits,
/// DPAPI failure, or I/O error.
pub fn wrap_dek_file_dpapi(in_hex_path: &Path, out_path: &Path) -> Result<usize, DpapiError> {
    let raw_hex = read_capped_regular_bytes(in_hex_path, MAX_DEK_HEX_FILE_BYTES)?;
    let dek = decode_dek_hex(&raw_hex)?;
    let ciphertext = protect_current_user(dek.as_slice())?;
    write_bytes_atomic(out_path, &ciphertext)?;
    Ok(ciphertext.len())
}

/// Reads a current-user Windows DPAPI ciphertext from `in_path`, unwraps it
/// (`AUD-08`), validates it is exactly 32 bytes, and atomically writes the
/// lowercase 64-hex DEK to `out_hex_path`.
///
/// Rejects symlinks/reparse points on both input and output paths (and their
/// immediate parent directories) and zeroizes all plaintext key buffers.
///
/// # Errors
///
/// Returns [`DpapiError`] on DPAPI failure, unexpected plaintext length, unsafe
/// paths, size limits, or I/O error.
pub fn unwrap_dek_file_dpapi(in_path: &Path, out_hex_path: &Path) -> Result<usize, DpapiError> {
    let ciphertext = read_capped_regular_bytes(in_path, MAX_WRAPPED_DEK_BYTES)?;
    let plaintext = unprotect_current_user(&ciphertext)?;
    if plaintext.len() != DEK_BYTE_LEN {
        return Err(DpapiError::InvalidDekLength {
            actual: plaintext.len(),
        });
    }
    let hex = encode_bytes_lower_hex(&plaintext);
    write_bytes_atomic(out_hex_path, hex.as_bytes())?;
    Ok(hex.len())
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

    fn synthetic_dek_hex(seed: u8) -> String {
        let mut bytes = [0u8; DEK_BYTE_LEN];
        for (i, slot) in bytes.iter_mut().enumerate() {
            let idx = u8::try_from(i).unwrap();
            *slot = idx.wrapping_mul(7).wrapping_add(seed);
        }
        encode_bytes_lower_hex(&bytes).as_str().to_owned()
    }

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

    #[test]
    fn wrap_and_unwrap_dek_file_roundtrip_and_rejects_bad_inputs() {
        let dir = tempfile::tempdir().unwrap();
        let in_hex = dir.path().join("dek.hex");
        let wrapped = dir.path().join("dek.dpapi");
        let unwrapped = dir.path().join("dek.out.hex");

        let expected = synthetic_dek_hex(13);
        fs::write(&in_hex, format!("{expected}\n")).unwrap();

        let wrapped_len = wrap_dek_file_dpapi(&in_hex, &wrapped).unwrap();
        assert!(wrapped_len > DEK_BYTE_LEN);
        let blob = fs::read(&wrapped).unwrap();
        assert_ne!(blob, expected.as_bytes());

        let unwrapped_len = unwrap_dek_file_dpapi(&wrapped, &unwrapped).unwrap();
        assert_eq!(unwrapped_len, DEK_HEX_LEN);
        assert_eq!(fs::read_to_string(&unwrapped).unwrap(), expected);

        // Wrong length rejected.
        let short_hex = dir.path().join("short.hex");
        fs::write(&short_hex, synthetic_dek_hex(5).get(..62).unwrap()).unwrap();
        assert!(matches!(
            wrap_dek_file_dpapi(&short_hex, &dir.path().join("short.dpapi")),
            Err(DpapiError::InvalidDekHex)
        ));

        // Non-hex rejected.
        let bad_hex = dir.path().join("bad.hex");
        fs::write(&bad_hex, "z".repeat(DEK_HEX_LEN)).unwrap();
        assert!(matches!(
            wrap_dek_file_dpapi(&bad_hex, &dir.path().join("bad.dpapi")),
            Err(DpapiError::InvalidDekHex)
        ));

        // Wrong plaintext length inside DPAPI blob rejected on unwrap.
        let short_blob = protect_current_user(b"too-short").unwrap();
        let short_blob_path = dir.path().join("short.blob");
        fs::write(&short_blob_path, short_blob).unwrap();
        assert!(matches!(
            unwrap_dek_file_dpapi(&short_blob_path, &dir.path().join("nope.hex")),
            Err(DpapiError::InvalidDekLength { actual: 9 })
        ));

        // Directory rejected as non-regular input and output.
        assert!(matches!(
            wrap_dek_file_dpapi(dir.path(), &wrapped),
            Err(DpapiError::NotRegularFile(_))
        ));
        assert!(matches!(
            wrap_dek_file_dpapi(&in_hex, dir.path()),
            Err(DpapiError::NotRegularFile(_))
        ));
    }

    #[cfg(windows)]
    #[test]
    fn wrap_and_unwrap_reject_ntfs_junction_paths() {
        let dir = tempfile::tempdir().unwrap();
        let real_dir = dir.path().join("real");
        let link_dir = dir.path().join("link");
        fs::create_dir_all(&real_dir).unwrap();

        let real_hex = real_dir.join("dek.hex");
        let real_blob = real_dir.join("dek.dpapi");
        fs::write(&real_hex, synthetic_dek_hex(29)).unwrap();

        let status = std::process::Command::new("cmd")
            .args([
                "/c",
                "mklink",
                "/J",
                link_dir.to_str().unwrap(),
                real_dir.to_str().unwrap(),
            ])
            .status()
            .unwrap();
        assert!(status.success(), "mklink /J failed");

        assert!(matches!(
            wrap_dek_file_dpapi(&link_dir.join("dek.hex"), &real_blob),
            Err(DpapiError::SymlinkOrReparsePoint(_))
        ));
        assert!(matches!(
            wrap_dek_file_dpapi(&real_hex, &link_dir.join("dek.dpapi")),
            Err(DpapiError::SymlinkOrReparsePoint(_))
        ));

        wrap_dek_file_dpapi(&real_hex, &real_blob).unwrap();
        assert!(matches!(
            unwrap_dek_file_dpapi(&link_dir.join("dek.dpapi"), &real_dir.join("out.hex")),
            Err(DpapiError::SymlinkOrReparsePoint(_))
        ));
        assert!(matches!(
            unwrap_dek_file_dpapi(&real_blob, &link_dir.join("out.hex")),
            Err(DpapiError::SymlinkOrReparsePoint(_))
        ));

        let _ = fs::remove_dir(&link_dir);
    }
}

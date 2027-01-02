//! Current-user Windows DPAPI protection (`AUD-33`).
//!
//! Always passes `CRYPTPROTECT_UI_FORBIDDEN` and NEVER passes
//! `CRYPTPROTECT_LOCAL_MACHINE`, binding ciphertext to the current Windows user
//! profile and application-specific entropy.

use std::fs::{self, File};
use std::io::{Read, Write};
use std::path::{Path, PathBuf};
use std::ptr;
use std::sync::atomic::{AtomicU64, Ordering};

use runtime_core::sha256_hex;
use thiserror::Error;
use windows_sys::Win32::Foundation::{
    GetLastError, LocalFree, GENERIC_WRITE, INVALID_HANDLE_VALUE,
};
use windows_sys::Win32::Security::Authorization::{
    ConvertStringSecurityDescriptorToSecurityDescriptorW, SDDL_REVISION_1,
};
use windows_sys::Win32::Security::Cryptography::{
    CryptProtectData, CryptUnprotectData, CRYPTPROTECT_UI_FORBIDDEN, CRYPT_INTEGER_BLOB,
};
use windows_sys::Win32::Security::SECURITY_ATTRIBUTES;
use windows_sys::Win32::Storage::FileSystem::{
    CreateFileW, GetFileInformationByHandle, GetFileType, BY_HANDLE_FILE_INFORMATION, CREATE_NEW,
    FILE_ATTRIBUTE_DIRECTORY, FILE_ATTRIBUTE_NORMAL, FILE_ATTRIBUTE_REPARSE_POINT,
    FILE_FLAG_BACKUP_SEMANTICS, FILE_FLAG_OPEN_REPARSE_POINT, FILE_TYPE_DISK,
};
use zeroize::{Zeroize, Zeroizing};

use crate::pipe::{current_user_sid_string, SYSTEM_SID};
use crate::to_wide_null;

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
    #[error("hardlink rejected at `{0}` (link count > 1)")]
    HardlinkRejected(String),
    #[error("input and output paths must differ: `{0}`")]
    SameInputAndOutputPath(String),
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

fn reject_symlink_chain_if_exists(dir: &Path) -> Result<(), DpapiError> {
    for ancestor in dir.ancestors() {
        if ancestor.as_os_str().is_empty() || ancestor.parent().is_none() {
            break;
        }
        reject_symlink_if_exists(ancestor)?;
    }
    Ok(())
}

fn open_regular_file_checked(path: &Path) -> Result<(File, u64), DpapiError> {
    use std::os::windows::fs::OpenOptionsExt;
    use std::os::windows::io::AsRawHandle;

    let file = fs::OpenOptions::new()
        .read(true)
        .custom_flags(FILE_FLAG_OPEN_REPARSE_POINT | FILE_FLAG_BACKUP_SEMANTICS)
        .open(path)
        .map_err(|source| DpapiError::Io {
            path: path.to_path_buf(),
            source,
        })?;

    let handle = file.as_raw_handle();
    // SAFETY: `handle` is a valid open Win32 file handle owned by `file`.
    let file_type = unsafe { GetFileType(handle) };
    if file_type != FILE_TYPE_DISK {
        return Err(DpapiError::NotRegularFile(path.display().to_string()));
    }

    // SAFETY: `BY_HANDLE_FILE_INFORMATION` is a plain-old-data Win32 struct.
    let mut info: BY_HANDLE_FILE_INFORMATION = unsafe { std::mem::zeroed() };
    // SAFETY: `handle` is valid and `info` is a writable output buffer.
    let ok = unsafe { GetFileInformationByHandle(handle, &raw mut info) };
    if ok == 0 {
        // SAFETY: Reads thread last-error immediately after failed Win32 call.
        let win32_error = unsafe { GetLastError() };
        return Err(DpapiError::Io {
            path: path.to_path_buf(),
            source: std::io::Error::from_raw_os_error(
                i32::try_from(win32_error).unwrap_or(i32::MAX),
            ),
        });
    }
    if (info.dwFileAttributes & FILE_ATTRIBUTE_REPARSE_POINT) != 0 {
        return Err(DpapiError::SymlinkOrReparsePoint(
            path.display().to_string(),
        ));
    }
    if (info.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY) != 0 {
        return Err(DpapiError::NotRegularFile(path.display().to_string()));
    }
    if info.nNumberOfLinks > 1 {
        return Err(DpapiError::HardlinkRejected(path.display().to_string()));
    }

    let len = (u64::from(info.nFileSizeHigh) << 32) | u64::from(info.nFileSizeLow);
    Ok((file, len))
}

fn read_capped_into_fixed_zeroizing<R: Read>(
    mut reader: R,
    limit: u64,
    path: &Path,
) -> Result<Zeroizing<Vec<u8>>, DpapiError> {
    let cap = usize::try_from(limit.saturating_add(1)).map_err(|_| DpapiError::InputTooLarge)?;
    let mut buf = Zeroizing::new(Vec::with_capacity(cap));
    let mut chunk = Zeroizing::new([0u8; 4096]);
    loop {
        let remaining = cap.saturating_sub(buf.len());
        if remaining == 0 {
            break;
        }
        let to_read = remaining.min(chunk.len());
        let slice = chunk.get_mut(..to_read).ok_or(DpapiError::InputTooLarge)?;
        let n = match reader.read(slice) {
            Ok(0) => break,
            Ok(n) => n,
            Err(err) if err.kind() == std::io::ErrorKind::Interrupted => continue,
            Err(source) => {
                return Err(DpapiError::Io {
                    path: path.to_path_buf(),
                    source,
                });
            }
        };
        let read_slice = chunk.get(..n).ok_or(DpapiError::InputTooLarge)?;
        buf.extend_from_slice(read_slice);
    }
    if buf.len() as u64 > limit {
        return Err(DpapiError::InputFileTooLarge { limit });
    }
    Ok(buf)
}

pub(crate) fn read_capped_regular_bytes(
    path: &Path,
    limit: u64,
) -> Result<Zeroizing<Vec<u8>>, DpapiError> {
    if let Some(parent) = path.parent() {
        if !parent.as_os_str().is_empty() {
            reject_symlink_chain_if_exists(parent)?;
        }
    }
    let (file, opened_len) = open_regular_file_checked(path)?;
    if let Some(parent) = path.parent() {
        if !parent.as_os_str().is_empty() {
            reject_symlink_chain_if_exists(parent)?;
        }
    }
    if opened_len > limit {
        return Err(DpapiError::InputFileTooLarge { limit });
    }

    read_capped_into_fixed_zeroizing(file, limit, path)
}

fn format_random_tmp_name(file_name: &str, seq: u64) -> String {
    use std::collections::hash_map::RandomState;
    use std::hash::{BuildHasher, Hasher};
    use std::time::{SystemTime, UNIX_EPOCH};

    let mut h1 = RandomState::new().build_hasher();
    h1.write_u64(seq);
    let mut h2 = RandomState::new().build_hasher();
    let nanos = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map_or(0u128, |d| d.as_nanos());
    h2.write_u128(nanos);
    let seed = format!(
        "{}:{}:{}:{:016x}:{:016x}",
        std::process::id(),
        seq,
        nanos,
        h1.finish(),
        h2.finish()
    );
    let digest = sha256_hex(seed.as_bytes());
    let suffix = digest.get(..32).unwrap_or(&digest);
    format!(".{file_name}.{suffix}.tmp")
}

struct SecurityDescriptorGuard(*mut std::ffi::c_void);

impl Drop for SecurityDescriptorGuard {
    fn drop(&mut self) {
        if !self.0.is_null() {
            // SAFETY: Allocated by `ConvertStringSecurityDescriptorToSecurityDescriptorW`.
            unsafe {
                LocalFree(self.0);
            }
        }
    }
}

fn build_protected_user_file_sddl(user_sid: &str) -> String {
    if user_sid == SYSTEM_SID {
        "D:P(A;;FA;;;SY)(A;;FA;;;BA)".to_owned()
    } else {
        format!("D:P(A;;FA;;;SY)(A;;FA;;;BA)(A;;FA;;;{user_sid})")
    }
}

fn create_protected_new_file(path: &Path) -> Result<File, std::io::Error> {
    use std::os::windows::ffi::OsStrExt;
    use std::os::windows::io::FromRawHandle;

    let user_sid =
        current_user_sid_string().map_err(|err| std::io::Error::other(err.to_string()))?;
    let sddl = build_protected_user_file_sddl(&user_sid);
    let sddl_w = to_wide_null(&sddl);
    let mut sd: *mut std::ffi::c_void = ptr::null_mut();
    // SAFETY: `sddl_w` is null-terminated UTF-16; `sd` receives a `LocalAlloc` descriptor.
    let ok = unsafe {
        ConvertStringSecurityDescriptorToSecurityDescriptorW(
            sddl_w.as_ptr(),
            SDDL_REVISION_1,
            &raw mut sd,
            ptr::null_mut(),
        )
    };
    if ok == 0 || sd.is_null() {
        // SAFETY: Reads thread last-error immediately after failed Win32 call.
        let win32_error = unsafe { GetLastError() };
        return Err(std::io::Error::from_raw_os_error(
            i32::try_from(win32_error).unwrap_or(i32::MAX),
        ));
    }
    let _sd_guard = SecurityDescriptorGuard(sd);
    let sa = SECURITY_ATTRIBUTES {
        nLength: u32::try_from(std::mem::size_of::<SECURITY_ATTRIBUTES>()).unwrap_or(0),
        lpSecurityDescriptor: sd,
        bInheritHandle: 0,
    };

    let path_w: Vec<u16> = path
        .as_os_str()
        .encode_wide()
        .chain(std::iter::once(0))
        .collect();
    // SAFETY: `path_w` is null-terminated UTF-16 and `sa` points to a valid
    // security descriptor kept alive by `_sd_guard` for the entire call.
    // `CREATE_NEW` fails if the file already exists; share mode `0` prevents
    // concurrent reads/writes; `D:P(...)` prevents inheriting broad ACLs.
    let handle = unsafe {
        CreateFileW(
            path_w.as_ptr(),
            GENERIC_WRITE,
            0,
            &raw const sa,
            CREATE_NEW,
            FILE_ATTRIBUTE_NORMAL | FILE_FLAG_OPEN_REPARSE_POINT,
            ptr::null_mut(),
        )
    };
    if handle == INVALID_HANDLE_VALUE {
        // SAFETY: Reads thread last-error immediately after failed Win32 call.
        let win32_error = unsafe { GetLastError() };
        return Err(std::io::Error::from_raw_os_error(
            i32::try_from(win32_error).unwrap_or(i32::MAX),
        ));
    }
    // SAFETY: `handle` is a newly created owned Win32 file handle.
    Ok(unsafe { File::from_raw_handle(handle) })
}

fn reject_same_input_and_output(in_path: &Path, out_path: &Path) -> Result<(), DpapiError> {
    if in_path == out_path {
        return Err(DpapiError::SameInputAndOutputPath(
            in_path.display().to_string(),
        ));
    }
    if let (Ok(in_canon), Ok(out_canon)) = (fs::canonicalize(in_path), fs::canonicalize(out_path)) {
        if in_canon == out_canon {
            return Err(DpapiError::SameInputAndOutputPath(
                in_path.display().to_string(),
            ));
        }
    }
    Ok(())
}

fn write_bytes_atomic(out_path: &Path, bytes: &[u8]) -> Result<(), DpapiError> {
    let parent = out_path.parent().unwrap_or_else(|| Path::new("."));
    if !parent.as_os_str().is_empty() {
        reject_symlink_chain_if_exists(parent)?;
        fs::create_dir_all(parent).map_err(|source| DpapiError::Io {
            path: parent.to_path_buf(),
            source,
        })?;
        reject_symlink_chain_if_exists(parent)?;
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
    let tmp_path = parent.join(format_random_tmp_name(file_name, seq));

    let mut created = false;
    let write_res = (|| -> Result<(), std::io::Error> {
        let mut file = create_protected_new_file(&tmp_path)?;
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
    reject_same_input_and_output(in_hex_path, out_path)?;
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
    reject_same_input_and_output(in_path, out_hex_path)?;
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

    #[test]
    fn read_capped_preallocates_single_buffer_without_reallocation() {
        let dummy = Path::new("dek.hex");
        let expected_cap = usize::try_from(MAX_DEK_HEX_FILE_BYTES + 1).unwrap();
        for len in [
            DEK_HEX_LEN,
            usize::try_from(MAX_DEK_HEX_FILE_BYTES).unwrap(),
        ] {
            let input = vec![b'a'; len];
            let buf =
                read_capped_into_fixed_zeroizing(input.as_slice(), MAX_DEK_HEX_FILE_BYTES, dummy)
                    .unwrap();
            assert_eq!(buf.len(), len);
            assert_eq!(buf.capacity(), expected_cap);
        }

        let too_large = vec![b'a'; expected_cap];
        assert!(matches!(
            read_capped_into_fixed_zeroizing(too_large.as_slice(), MAX_DEK_HEX_FILE_BYTES, dummy),
            Err(DpapiError::InputFileTooLarge {
                limit: MAX_DEK_HEX_FILE_BYTES
            })
        ));
    }

    #[test]
    fn wrap_and_unwrap_reject_same_input_and_output_and_hardlinks() {
        let dir = tempfile::tempdir().unwrap();
        let hex_path = dir.path().join("dek.hex");
        let expected = synthetic_dek_hex(31);
        fs::write(&hex_path, &expected).unwrap();

        assert!(matches!(
            wrap_dek_file_dpapi(&hex_path, &hex_path),
            Err(DpapiError::SameInputAndOutputPath(_))
        ));
        assert_eq!(fs::read_to_string(&hex_path).unwrap(), expected);

        let wrapped_path = dir.path().join("dek.dpapi");
        wrap_dek_file_dpapi(&hex_path, &wrapped_path).unwrap();
        let wrapped_before = fs::read(&wrapped_path).unwrap();
        assert!(matches!(
            unwrap_dek_file_dpapi(&wrapped_path, &wrapped_path),
            Err(DpapiError::SameInputAndOutputPath(_))
        ));
        assert_eq!(fs::read(&wrapped_path).unwrap(), wrapped_before);

        // Hardlink inputs must be rejected on both wrap and unwrap.
        let hex_hardlink = dir.path().join("dek-hard.hex");
        fs::hard_link(&hex_path, &hex_hardlink).unwrap();
        assert!(matches!(
            wrap_dek_file_dpapi(&hex_hardlink, &dir.path().join("hard.dpapi")),
            Err(DpapiError::HardlinkRejected(_))
        ));
        assert!(matches!(
            wrap_dek_file_dpapi(&hex_path, &dir.path().join("hard2.dpapi")),
            Err(DpapiError::HardlinkRejected(_))
        ));

        let blob_hardlink = dir.path().join("dek-hard.dpapi");
        fs::hard_link(&wrapped_path, &blob_hardlink).unwrap();
        assert!(matches!(
            unwrap_dek_file_dpapi(&blob_hardlink, &dir.path().join("hard-out.hex")),
            Err(DpapiError::HardlinkRejected(_))
        ));
    }

    #[test]
    fn random_tmp_names_are_unpredictable_and_distinct() {
        let a = format_random_tmp_name("dek.hex", 0);
        let b = format_random_tmp_name("dek.hex", 1);
        assert_ne!(a, b);
        assert!(a.starts_with(".dek.hex."));
        assert!(Path::new(&a)
            .extension()
            .is_some_and(|ext| ext.eq_ignore_ascii_case("tmp")));
        let pid_suffix = format!(".{}.0.tmp", std::process::id());
        assert!(!a.ends_with(&pid_suffix));
    }

    #[cfg(windows)]
    #[test]
    fn unwrap_writes_protected_current_user_dacl_ignoring_broad_parent_acl() {
        let dir = tempfile::tempdir().unwrap();
        let in_hex = dir.path().join("dek.hex");
        let wrapped = dir.path().join("dek.dpapi");
        let broad_dir = dir.path().join("broad");
        let unwrapped = broad_dir.join("dek.out.hex");

        fs::create_dir_all(&broad_dir).unwrap();
        // Grant inherited read access to BUILTIN\Users (S-1-5-32-545) on parent dir.
        let grant = std::process::Command::new("icacls")
            .args([
                broad_dir.to_str().unwrap(),
                "/grant",
                "*S-1-5-32-545:(OI)(CI)(R)",
            ])
            .output()
            .unwrap();
        assert!(
            grant.status.success(),
            "icacls failed: {}",
            String::from_utf8_lossy(&grant.stderr)
        );

        let expected = synthetic_dek_hex(41);
        fs::write(&in_hex, &expected).unwrap();
        wrap_dek_file_dpapi(&in_hex, &wrapped).unwrap();
        unwrap_dek_file_dpapi(&wrapped, &unwrapped).unwrap();

        let my_sid = current_user_sid_string().unwrap();
        let ps_script = format!(
            "$acl = Get-Acl -LiteralPath '{}'; \
             if (-not $acl.AreAccessRulesProtected) {{ exit 10 }}; \
             $sids = @($acl.Access | ForEach-Object {{ $_.IdentityReference.Translate([System.Security.Principal.SecurityIdentifier]).Value }}); \
             if ($sids -contains 'S-1-5-32-545') {{ exit 11 }}; \
             if ($sids -contains 'S-1-1-0') {{ exit 12 }}; \
             if ($sids -contains 'S-1-5-11') {{ exit 13 }}; \
             if ($sids -notcontains 'S-1-5-18') {{ exit 14 }}; \
             if ($sids -notcontains 'S-1-5-32-544') {{ exit 15 }}; \
             if ($sids -notcontains '{}') {{ exit 16 }};",
            unwrapped.display().to_string().replace('\'', "''"),
            my_sid
        );
        let check = std::process::Command::new("powershell")
            .env_remove("PSModulePath")
            .args(["-NoProfile", "-Command", &ps_script])
            .output()
            .unwrap();
        assert!(
            check.status.success(),
            "DACL check failed (code {:?}): {}",
            check.status.code(),
            String::from_utf8_lossy(&check.stderr)
        );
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

        // Nested junction ancestor (`link\sub\file`) must also be rejected.
        let nested_real = real_dir.join("sub");
        let nested_link = link_dir.join("sub");
        fs::create_dir_all(&nested_real).unwrap();
        let nested_hex = nested_real.join("dek.hex");
        let nested_blob = nested_real.join("dek.dpapi");
        fs::write(&nested_hex, synthetic_dek_hex(37)).unwrap();
        wrap_dek_file_dpapi(&nested_hex, &nested_blob).unwrap();

        assert!(matches!(
            wrap_dek_file_dpapi(&nested_link.join("dek.hex"), &real_blob),
            Err(DpapiError::SymlinkOrReparsePoint(_))
        ));
        assert!(matches!(
            wrap_dek_file_dpapi(&nested_hex, &nested_link.join("out.dpapi")),
            Err(DpapiError::SymlinkOrReparsePoint(_))
        ));
        assert!(matches!(
            unwrap_dek_file_dpapi(&nested_link.join("dek.dpapi"), &nested_real.join("out.hex")),
            Err(DpapiError::SymlinkOrReparsePoint(_))
        ));
        assert!(matches!(
            unwrap_dek_file_dpapi(&nested_blob, &nested_link.join("out.hex")),
            Err(DpapiError::SymlinkOrReparsePoint(_))
        ));

        // Non-existent nested child under junction must fail before create_dir_all.
        let uncreated_link = link_dir.join("should-not-exist");
        assert!(matches!(
            wrap_dek_file_dpapi(&real_hex, &uncreated_link.join("dek.dpapi")),
            Err(DpapiError::SymlinkOrReparsePoint(_))
        ));
        assert!(!real_dir.join("should-not-exist").exists());

        let _ = fs::remove_dir(&link_dir);
    }
}

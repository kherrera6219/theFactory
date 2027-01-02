//! Safe pure-Rust POSIX/USTAR tar quarantine extractor (`04.4`, `AUD-04`, `GAP-25`).
//!
//! Zero `unsafe`, zero extra crates. Accepts strictly regular files (`'0'` / `'\0'`)
//! and directories (`'5'`) extracted into a fresh empty non-symlink quarantine directory.

use std::collections::BTreeSet;
use std::fs::{self, OpenOptions};
use std::io::{Read, Write};
use std::path::{Path, PathBuf};

use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use thiserror::Error;

/// POSIX/USTAR tar block size in bytes.
pub const TAR_BLOCK_SIZE: usize = 512;
/// Default maximum compressed/raw archive size (64 MiB).
pub const DEFAULT_MAX_ARCHIVE_BYTES: u64 = 64 * 1024 * 1024;
/// Default maximum single extracted file size (16 MiB).
pub const DEFAULT_MAX_FILE_BYTES: u64 = 16 * 1024 * 1024;
/// Default maximum total expanded bytes (64 MiB).
pub const DEFAULT_MAX_TOTAL_BYTES: u64 = 64 * 1024 * 1024;
/// Default maximum number of archive entries (files + directories).
pub const DEFAULT_MAX_ENTRIES: usize = 1_024;
/// Default maximum directory nesting depth.
pub const DEFAULT_MAX_DEPTH: usize = 16;
/// Strict Windows-safe relative path length ceiling (must be `< 240`).
pub const MAX_QUARANTINE_PATH_LEN: usize = 239;

/// Reserved Windows DOS device names (rejected with or without extension).
/// Includes `CONIN$`, `CONOUT$`, `CLOCK$`, `COM0`, `LPT0`, and Unicode
/// superscript digit aliases (`COM¹`–`COM³`, `LPT¹`–`LPT³`).
const RESERVED_DOS_NAMES: &[&str] = &[
    "CON",
    "PRN",
    "AUX",
    "NUL",
    "CONIN$",
    "CONOUT$",
    "CLOCK$",
    "COM0",
    "COM1",
    "COM2",
    "COM3",
    "COM4",
    "COM5",
    "COM6",
    "COM7",
    "COM8",
    "COM9",
    "COM\u{00B9}",
    "COM\u{00B2}",
    "COM\u{00B3}",
    "LPT0",
    "LPT1",
    "LPT2",
    "LPT3",
    "LPT4",
    "LPT5",
    "LPT6",
    "LPT7",
    "LPT8",
    "LPT9",
    "LPT\u{00B9}",
    "LPT\u{00B2}",
    "LPT\u{00B3}",
];

/// Hard resource caps enforced while extracting a quarantine tar archive.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct QuarantineLimits {
    pub max_archive_bytes: u64,
    pub max_file_bytes: u64,
    pub max_total_bytes: u64,
    pub max_entries: usize,
    pub max_depth: usize,
    pub max_path_len: usize,
}

impl Default for QuarantineLimits {
    fn default() -> Self {
        Self {
            max_archive_bytes: DEFAULT_MAX_ARCHIVE_BYTES,
            max_file_bytes: DEFAULT_MAX_FILE_BYTES,
            max_total_bytes: DEFAULT_MAX_TOTAL_BYTES,
            max_entries: DEFAULT_MAX_ENTRIES,
            max_depth: DEFAULT_MAX_DEPTH,
            max_path_len: MAX_QUARANTINE_PATH_LEN,
        }
    }
}

/// Metadata recorded for one quarantined regular file.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct QuarantinedFile {
    pub path: String,
    pub size_bytes: u64,
    pub sha256: String,
}

/// Verified summary returned after clean quarantine extraction.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct QuarantineReceipt {
    pub file_count: usize,
    pub dir_count: usize,
    pub total_bytes: u64,
    pub manifest_sha256: String,
    pub files: Vec<QuarantinedFile>,
}

/// Fail-closed error returned on any unsafe or malformed tar archive or destination.
#[derive(Debug, Error)]
pub enum QuarantineError {
    #[error("destination directory rejected: {0}")]
    InvalidDestination(String),
    #[error("archive exceeds maximum size of {max} bytes")]
    ArchiveTooLarge { max: u64 },
    #[error("truncated or malformed tar archive: {0}")]
    MalformedArchive(String),
    #[error("invalid tar header checksum (expected {expected:#o}, computed {computed:#o})")]
    BadChecksum { expected: u64, computed: u64 },
    #[error("unsupported or dangerous tar entry type `{typeflag}` for `{path}`")]
    UnsupportedEntryType { path: String, typeflag: char },
    #[error("unsafe archive entry path `{path}`: {reason}")]
    UnsafePath { path: String, reason: &'static str },
    #[error("path collision or duplicate entry: `{0}`")]
    PathCollision(String),
    #[error("entry `{path}` exceeds per-file limit of {max} bytes ({size} bytes)")]
    FileTooLarge { path: String, size: u64, max: u64 },
    #[error("archive expanded size exceeds limit of {max} bytes")]
    TotalSizeExceeded { max: u64 },
    #[error("archive entry count exceeds limit of {max}")]
    TooManyEntries { max: usize },
    #[error("symlink detected during containment check at `{0}`")]
    SymlinkDetected(String),
    #[error("I/O error during quarantine extraction: {0}")]
    Io(#[from] std::io::Error),
}

enum ParsedEntryKind {
    RegularFile,
    Directory,
}

struct ParsedHeader {
    normalized_path: String,
    components: Vec<String>,
    kind: ParsedEntryKind,
    size: u64,
}

fn is_all_zero(block: &[u8]) -> bool {
    block.iter().all(|&b| b == 0)
}

fn read_c_string(field: &[u8]) -> Result<&str, QuarantineError> {
    let end = field.iter().position(|&b| b == 0).unwrap_or(field.len());
    let slice = field.get(..end).unwrap_or(&[]);
    std::str::from_utf8(slice)
        .map_err(|_| QuarantineError::MalformedArchive("non-UTF-8 tar header field".to_owned()))
}

fn parse_octal_field(field: &[u8], label: &str) -> Result<u64, QuarantineError> {
    let trimmed = field
        .iter()
        .take_while(|&&b| b != 0)
        .copied()
        .collect::<Vec<u8>>();
    let s = std::str::from_utf8(&trimmed)
        .map_err(|_| QuarantineError::MalformedArchive(format!("non-UTF-8 octal {label}")))?
        .trim();
    if s.is_empty() {
        return Err(QuarantineError::MalformedArchive(format!(
            "empty octal {label}"
        )));
    }
    if !s.bytes().all(|b| (b'0'..=b'7').contains(&b)) {
        return Err(QuarantineError::MalformedArchive(format!(
            "invalid octal digit in {label}: `{s}`"
        )));
    }
    u64::from_str_radix(s, 8)
        .map_err(|_| QuarantineError::MalformedArchive(format!("octal overflow in {label}: `{s}`")))
}

fn verify_checksum(header: &[u8]) -> Result<(), QuarantineError> {
    let chksum_field = header
        .get(148..156)
        .ok_or_else(|| QuarantineError::MalformedArchive("short header".to_owned()))?;
    let expected = parse_octal_field(chksum_field, "checksum")?;
    let mut computed = 0u64;
    for (idx, &byte) in header.iter().enumerate() {
        if (148..156).contains(&idx) {
            computed += u64::from(b' ');
        } else {
            computed += u64::from(byte);
        }
    }
    if computed != expected {
        return Err(QuarantineError::BadChecksum { expected, computed });
    }
    Ok(())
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

fn is_reserved_dos_name(segment: &str) -> bool {
    let stem = segment
        .split('.')
        .next()
        .unwrap_or(segment)
        .trim_end_matches(' ');
    let upper = stem.to_ascii_uppercase();
    RESERVED_DOS_NAMES.contains(&upper.as_str())
}

fn validate_and_split_path(
    raw: &str,
    is_dir: bool,
    limits: &QuarantineLimits,
) -> Result<(String, Vec<String>), QuarantineError> {
    let err = |reason: &'static str| QuarantineError::UnsafePath {
        path: raw.to_owned(),
        reason,
    };
    if raw.is_empty() {
        return Err(err("empty path"));
    }
    if raw.chars().any(char::is_control) {
        return Err(err("control character rejected"));
    }
    if raw.starts_with(r"\\?\")
        || raw.starts_with(r"\\.\")
        || raw.starts_with(r"\\")
        || raw.starts_with("//")
    {
        return Err(err("UNC or Windows device prefix rejected"));
    }
    if raw.starts_with('/') || raw.starts_with('\\') {
        return Err(err("absolute path rejected"));
    }
    if raw.contains('\\') {
        return Err(err("backslash path separator rejected"));
    }
    if raw.contains(':') {
        return Err(err("drive letter or NTFS alternate data stream rejected"));
    }

    let trimmed = if is_dir {
        raw.strip_suffix('/').unwrap_or(raw)
    } else {
        if raw.ends_with('/') {
            return Err(err("regular file path must not end with '/'"));
        }
        raw
    };
    if trimmed.is_empty() {
        return Err(err("empty path after stripping directory slash"));
    }

    let effective_max_len = limits.max_path_len.min(MAX_QUARANTINE_PATH_LEN);
    let utf16_len = trimmed.encode_utf16().count();
    if utf16_len > effective_max_len || utf16_len >= 240 {
        return Err(err("path length must be < 240 UTF-16 code units"));
    }

    let mut components = Vec::new();
    for segment in trimmed.split('/') {
        if segment.is_empty() {
            return Err(err("empty path segment rejected"));
        }
        if segment == "." || segment == ".." {
            return Err(err("dot or parent-traversal segment rejected"));
        }
        if segment.ends_with('.') || segment.ends_with(' ') {
            return Err(err("trailing dot or space rejected"));
        }
        if segment
            .chars()
            .any(|c| matches!(c, '<' | '>' | '"' | '|' | '?' | '*'))
        {
            return Err(err("illegal Windows filename character rejected"));
        }
        if is_reserved_dos_name(segment) {
            return Err(err("reserved DOS device name rejected"));
        }
        components.push(segment.to_owned());
    }

    if components.len() > limits.max_depth {
        return Err(err("path exceeds maximum directory depth"));
    }

    Ok((components.join("/"), components))
}

fn parse_header(header: &[u8], limits: &QuarantineLimits) -> Result<ParsedHeader, QuarantineError> {
    if header.len() != TAR_BLOCK_SIZE {
        return Err(QuarantineError::MalformedArchive(
            "header block is not 512 bytes".to_owned(),
        ));
    }
    verify_checksum(header)?;

    let name_bytes = header.get(0..100).unwrap_or(&[]);
    let size_bytes = header.get(124..136).unwrap_or(&[]);
    let typeflag = header.get(156).copied().unwrap_or(0);
    let linkname_bytes = header.get(157..257).unwrap_or(&[]);
    let magic_bytes = header.get(257..263).unwrap_or(&[]);
    let prefix_bytes = header.get(345..500).unwrap_or(&[]);

    let name = read_c_string(name_bytes)?;
    // Strictly require POSIX USTAR magic (`b"ustar\0"`); GNU tar (`b"ustar "`)
    // repurposes bytes 345..500 for atime/ctime/offset/sparse metadata.
    let prefix = if magic_bytes == b"ustar\0" {
        read_c_string(prefix_bytes)?
    } else {
        ""
    };
    let raw_path = if prefix.is_empty() {
        name.to_owned()
    } else {
        format!("{prefix}/{name}")
    };

    let kind = match typeflag {
        b'0' | b'\0' => ParsedEntryKind::RegularFile,
        b'5' => ParsedEntryKind::Directory,
        other => {
            let display = if other.is_ascii_graphic() {
                char::from(other)
            } else {
                '?'
            };
            return Err(QuarantineError::UnsupportedEntryType {
                path: raw_path,
                typeflag: display,
            });
        }
    };

    let linkname = read_c_string(linkname_bytes)?;
    if !linkname.is_empty() {
        return Err(QuarantineError::UnsupportedEntryType {
            path: raw_path,
            typeflag: if typeflag == 0 {
                '0'
            } else {
                char::from(typeflag)
            },
        });
    }

    let size = parse_octal_field(size_bytes, "size")?;
    let is_dir = matches!(kind, ParsedEntryKind::Directory);
    if is_dir && size != 0 {
        return Err(QuarantineError::MalformedArchive(format!(
            "directory entry `{raw_path}` has non-zero size {size}"
        )));
    }
    if size > limits.max_file_bytes {
        return Err(QuarantineError::FileTooLarge {
            path: raw_path,
            size,
            max: limits.max_file_bytes,
        });
    }

    let (normalized_path, components) = validate_and_split_path(&raw_path, is_dir, limits)?;
    Ok(ParsedHeader {
        normalized_path,
        components,
        kind,
        size,
    })
}

fn prepare_quarantine_dest(dest_dir: &Path) -> Result<(PathBuf, bool), QuarantineError> {
    if dest_dir.as_os_str().is_empty() {
        return Err(QuarantineError::InvalidDestination(
            "destination path is empty".to_owned(),
        ));
    }
    match fs::symlink_metadata(dest_dir) {
        Ok(meta) => {
            if is_reparse_point_or_symlink(&meta) {
                return Err(QuarantineError::InvalidDestination(format!(
                    "`{}` is a symlink or reparse point",
                    dest_dir.display()
                )));
            }
            if !meta.is_dir() {
                return Err(QuarantineError::InvalidDestination(format!(
                    "`{}` is not a directory",
                    dest_dir.display()
                )));
            }
            let mut entries = fs::read_dir(dest_dir)?;
            if entries.next().is_some() {
                return Err(QuarantineError::InvalidDestination(format!(
                    "`{}` is not empty",
                    dest_dir.display()
                )));
            }
            Ok((dest_dir.to_path_buf(), false))
        }
        Err(err) if err.kind() == std::io::ErrorKind::NotFound => {
            fs::create_dir(dest_dir).map_err(|create_err| {
                QuarantineError::InvalidDestination(format!(
                    "failed to create `{}`: {create_err}",
                    dest_dir.display()
                ))
            })?;
            let meta = fs::symlink_metadata(dest_dir)?;
            if is_reparse_point_or_symlink(&meta) || !meta.is_dir() {
                return Err(QuarantineError::InvalidDestination(format!(
                    "`{}` is not a real directory after creation",
                    dest_dir.display()
                )));
            }
            Ok((dest_dir.to_path_buf(), true))
        }
        Err(err) => Err(QuarantineError::Io(err)),
    }
}

fn verify_component_chain_no_symlink(
    root: &Path,
    components: &[String],
) -> Result<(), QuarantineError> {
    let mut current = root.to_path_buf();
    for comp in components {
        current.push(comp);
        match fs::symlink_metadata(&current) {
            Ok(meta) => {
                if is_reparse_point_or_symlink(&meta) {
                    return Err(QuarantineError::SymlinkDetected(
                        current.display().to_string(),
                    ));
                }
            }
            Err(err) if err.kind() == std::io::ErrorKind::NotFound => break,
            Err(err) => return Err(QuarantineError::Io(err)),
        }
    }
    Ok(())
}

fn ensure_safe_directory(
    root: &Path,
    components: &[String],
    created_dirs: &mut Vec<PathBuf>,
) -> Result<PathBuf, QuarantineError> {
    let mut current = root.to_path_buf();
    for comp in components {
        current.push(comp);
        match fs::symlink_metadata(&current) {
            Ok(meta) => {
                if is_reparse_point_or_symlink(&meta) {
                    return Err(QuarantineError::SymlinkDetected(
                        current.display().to_string(),
                    ));
                }
                if !meta.is_dir() {
                    return Err(QuarantineError::PathCollision(
                        current.display().to_string(),
                    ));
                }
            }
            Err(err) if err.kind() == std::io::ErrorKind::NotFound => {
                fs::create_dir(&current)?;
                let meta = fs::symlink_metadata(&current)?;
                if is_reparse_point_or_symlink(&meta) || !meta.is_dir() {
                    return Err(QuarantineError::SymlinkDetected(
                        current.display().to_string(),
                    ));
                }
                created_dirs.push(current.clone());
            }
            Err(err) => return Err(QuarantineError::Io(err)),
        }
    }
    Ok(current)
}

fn rollback_created(created_files: &[PathBuf], created_dirs: &[PathBuf]) {
    for file in created_files.iter().rev() {
        if let Ok(meta) = fs::symlink_metadata(file) {
            if !is_reparse_point_or_symlink(&meta) && meta.is_file() {
                let _ = fs::remove_file(file);
            }
        }
    }
    for dir in created_dirs.iter().rev() {
        if let Ok(meta) = fs::symlink_metadata(dir) {
            if !is_reparse_point_or_symlink(&meta) && meta.is_dir() {
                let _ = fs::remove_dir(dir);
            }
        }
    }
}

fn compute_manifest_sha256(files: &[QuarantinedFile]) -> String {
    let mut sorted: Vec<&QuarantinedFile> = files.iter().collect();
    sorted.sort_by(|a, b| a.path.cmp(&b.path));
    let mut hasher = Sha256::new();
    for entry in sorted {
        hasher.update(entry.path.as_bytes());
        hasher.update(b"\0");
        hasher.update(entry.size_bytes.to_le_bytes());
        hasher.update(b"\0");
        hasher.update(entry.sha256.as_bytes());
        hasher.update(b"\n");
    }
    let digest = hasher.finalize();
    let mut hex = String::with_capacity(64);
    for byte in digest {
        use std::fmt::Write as _;
        let _ = write!(hex, "{byte:02x}");
    }
    hex
}

fn register_ancestors_as_dirs(
    components: &[String],
    seen_files: &BTreeSet<String>,
    seen_dirs: &mut BTreeSet<String>,
) -> Result<(), QuarantineError> {
    if components.len() <= 1 {
        return Ok(());
    }
    let mut acc = String::new();
    for (idx, comp) in components.iter().take(components.len() - 1).enumerate() {
        if idx > 0 {
            acc.push('/');
        }
        acc.push_str(comp);
        let lower = acc.to_lowercase();
        if seen_files.contains(&lower) {
            return Err(QuarantineError::PathCollision(acc));
        }
        seen_dirs.insert(lower);
    }
    Ok(())
}

struct ExtractionState {
    seen_files: BTreeSet<String>,
    seen_dirs: BTreeSet<String>,
    created_files: Vec<PathBuf>,
    created_dirs: Vec<PathBuf>,
    files: Vec<QuarantinedFile>,
    dir_count: usize,
    total_bytes: u64,
    entry_count: usize,
}

impl ExtractionState {
    fn new() -> Self {
        Self {
            seen_files: BTreeSet::new(),
            seen_dirs: BTreeSet::new(),
            created_files: Vec::new(),
            created_dirs: Vec::new(),
            files: Vec::new(),
            dir_count: 0,
            total_bytes: 0,
            entry_count: 0,
        }
    }

    fn record_entry_limit(&mut self, limits: &QuarantineLimits) -> Result<(), QuarantineError> {
        self.entry_count =
            self.entry_count
                .checked_add(1)
                .ok_or(QuarantineError::TooManyEntries {
                    max: limits.max_entries,
                })?;
        if self.entry_count > limits.max_entries {
            return Err(QuarantineError::TooManyEntries {
                max: limits.max_entries,
            });
        }
        Ok(())
    }

    fn extract_file(
        &mut self,
        root: &Path,
        parsed: &ParsedHeader,
        data: &[u8],
        limits: &QuarantineLimits,
    ) -> Result<(), QuarantineError> {
        self.extract_file_with_writer(root, parsed, data, limits, |file, bytes| {
            file.write_all(bytes)?;
            file.flush()
        })
    }

    fn extract_file_with_writer(
        &mut self,
        root: &Path,
        parsed: &ParsedHeader,
        data: &[u8],
        limits: &QuarantineLimits,
        write_fn: impl FnOnce(&mut fs::File, &[u8]) -> std::io::Result<()>,
    ) -> Result<(), QuarantineError> {
        let lower = parsed.normalized_path.to_lowercase();
        if self.seen_files.contains(&lower) || self.seen_dirs.contains(&lower) {
            return Err(QuarantineError::PathCollision(
                parsed.normalized_path.clone(),
            ));
        }
        register_ancestors_as_dirs(&parsed.components, &self.seen_files, &mut self.seen_dirs)?;
        self.total_bytes = self.total_bytes.checked_add(parsed.size).ok_or(
            QuarantineError::TotalSizeExceeded {
                max: limits.max_total_bytes,
            },
        )?;
        if self.total_bytes > limits.max_total_bytes {
            return Err(QuarantineError::TotalSizeExceeded {
                max: limits.max_total_bytes,
            });
        }
        self.seen_files.insert(lower);

        let parent_components = parsed
            .components
            .get(..parsed.components.len().saturating_sub(1))
            .unwrap_or(&[]);
        let file_name = parsed
            .components
            .last()
            .ok_or_else(|| QuarantineError::UnsafePath {
                path: parsed.normalized_path.clone(),
                reason: "missing file name component",
            })?;
        let parent_dir = ensure_safe_directory(root, parent_components, &mut self.created_dirs)?;
        verify_component_chain_no_symlink(root, &parsed.components)?;
        let target = parent_dir.join(file_name);

        let mut file = OpenOptions::new()
            .write(true)
            .create_new(true)
            .open(&target)?;
        // Record created path immediately after exclusive open so write/flush
        // failures roll back cleanly without leaking partial files.
        self.created_files.push(target.clone());
        write_fn(&mut file, data)?;
        drop(file);

        let meta = fs::symlink_metadata(&target)?;
        if is_reparse_point_or_symlink(&meta) || !meta.is_file() {
            return Err(QuarantineError::SymlinkDetected(
                target.display().to_string(),
            ));
        }
        let sha256 = crate::protocol::sha256_hex(data);
        self.files.push(QuarantinedFile {
            path: parsed.normalized_path.clone(),
            size_bytes: parsed.size,
            sha256,
        });
        Ok(())
    }

    fn extract_dir(&mut self, root: &Path, parsed: &ParsedHeader) -> Result<(), QuarantineError> {
        let lower = parsed.normalized_path.to_lowercase();
        if self.seen_files.contains(&lower) || self.seen_dirs.contains(&lower) {
            return Err(QuarantineError::PathCollision(
                parsed.normalized_path.clone(),
            ));
        }
        register_ancestors_as_dirs(&parsed.components, &self.seen_files, &mut self.seen_dirs)?;
        self.seen_dirs.insert(lower);
        let _ = ensure_safe_directory(root, &parsed.components, &mut self.created_dirs)?;
        self.dir_count += 1;
        Ok(())
    }
}

fn extract_tar_bytes_inner(
    archive: &[u8],
    root: &Path,
    limits: &QuarantineLimits,
    state: &mut ExtractionState,
) -> Result<(), QuarantineError> {
    if archive.len() as u64 > limits.max_archive_bytes {
        return Err(QuarantineError::ArchiveTooLarge {
            max: limits.max_archive_bytes,
        });
    }
    if archive.is_empty() || !archive.len().is_multiple_of(TAR_BLOCK_SIZE) {
        return Err(QuarantineError::MalformedArchive(
            "archive size must be a non-zero multiple of 512 bytes".to_owned(),
        ));
    }

    let mut offset = 0usize;
    let mut zero_blocks = 0u8;
    while offset < archive.len() {
        let end_header = offset
            .checked_add(TAR_BLOCK_SIZE)
            .ok_or_else(|| QuarantineError::MalformedArchive("offset overflow".to_owned()))?;
        let header = archive
            .get(offset..end_header)
            .ok_or_else(|| QuarantineError::MalformedArchive("truncated header".to_owned()))?;
        offset = end_header;

        if is_all_zero(header) {
            zero_blocks = zero_blocks.saturating_add(1);
            if zero_blocks >= 2 {
                // Reject non-zero trailing payload smuggling after EOF markers.
                let trailing = archive.get(offset..).unwrap_or(&[]);
                if !is_all_zero(trailing) {
                    return Err(QuarantineError::MalformedArchive(
                        "non-zero trailing data after end-of-archive markers".to_owned(),
                    ));
                }
                return Ok(());
            }
            continue;
        }
        if zero_blocks > 0 {
            return Err(QuarantineError::MalformedArchive(
                "single zero block before non-zero entry".to_owned(),
            ));
        }

        let parsed = parse_header(header, limits)?;
        state.record_entry_limit(limits)?;

        let size_usize =
            usize::try_from(parsed.size).map_err(|_| QuarantineError::FileTooLarge {
                path: parsed.normalized_path.clone(),
                size: parsed.size,
                max: limits.max_file_bytes,
            })?;
        let padding = (TAR_BLOCK_SIZE - (size_usize % TAR_BLOCK_SIZE)) % TAR_BLOCK_SIZE;
        let data_end = offset
            .checked_add(size_usize)
            .ok_or_else(|| QuarantineError::MalformedArchive("data offset overflow".to_owned()))?;
        let padded_end = data_end.checked_add(padding).ok_or_else(|| {
            QuarantineError::MalformedArchive("padded offset overflow".to_owned())
        })?;
        let data = archive
            .get(offset..data_end)
            .ok_or_else(|| QuarantineError::MalformedArchive("truncated file data".to_owned()))?;
        if archive.get(data_end..padded_end).is_none() {
            return Err(QuarantineError::MalformedArchive(
                "truncated file padding block".to_owned(),
            ));
        }
        offset = padded_end;

        match parsed.kind {
            ParsedEntryKind::RegularFile => state.extract_file(root, &parsed, data, limits)?,
            ParsedEntryKind::Directory => state.extract_dir(root, &parsed)?,
        }
    }

    Err(QuarantineError::MalformedArchive(
        "missing double zero end-of-archive marker".to_owned(),
    ))
}

/// Safely extracts an in-memory POSIX/USTAR tar archive into a fresh empty
/// non-symlink quarantine directory.
///
/// # Errors
///
/// Returns [`QuarantineError`] on any malformed header, unsafe path, forbidden
/// entry type, collision, limit violation, or symlink check failure. Rolls back
/// created entries inside `dest_dir` on error.
pub fn extract_tar_to_quarantine(
    archive: &[u8],
    dest_dir: &Path,
    limits: &QuarantineLimits,
) -> Result<QuarantineReceipt, QuarantineError> {
    let (root, created_dest) = prepare_quarantine_dest(dest_dir)?;
    let mut state = ExtractionState::new();
    if let Err(err) = extract_tar_bytes_inner(archive, &root, limits, &mut state) {
        rollback_created(&state.created_files, &state.created_dirs);
        if created_dest {
            if let Ok(meta) = fs::symlink_metadata(&root) {
                if !is_reparse_point_or_symlink(&meta) && meta.is_dir() {
                    let _ = fs::remove_dir(&root);
                }
            }
        }
        return Err(err);
    }
    let manifest_sha256 = compute_manifest_sha256(&state.files);
    Ok(QuarantineReceipt {
        file_count: state.files.len(),
        dir_count: state.dir_count,
        total_bytes: state.total_bytes,
        manifest_sha256,
        files: state.files,
    })
}

/// Reads a tar archive file (capped at `limits.max_archive_bytes`) and extracts
/// it safely into `dest_dir`.
///
/// # Errors
///
/// Returns [`QuarantineError`] if reading fails, the archive exceeds
/// `limits.max_archive_bytes`, or extraction fails any safety check.
pub fn extract_tar_file_to_quarantine(
    tar_path: &Path,
    dest_dir: &Path,
    limits: &QuarantineLimits,
) -> Result<QuarantineReceipt, QuarantineError> {
    let meta = fs::symlink_metadata(tar_path)?;
    if is_reparse_point_or_symlink(&meta) {
        return Err(QuarantineError::SymlinkDetected(
            tar_path.display().to_string(),
        ));
    }
    if !meta.is_file() {
        return Err(QuarantineError::MalformedArchive(
            "input tar path is not a regular file".to_owned(),
        ));
    }
    if meta.len() > limits.max_archive_bytes {
        return Err(QuarantineError::ArchiveTooLarge {
            max: limits.max_archive_bytes,
        });
    }
    let file = fs::File::open(tar_path)?;
    let len = file.metadata()?.len();
    if len > limits.max_archive_bytes {
        return Err(QuarantineError::ArchiveTooLarge {
            max: limits.max_archive_bytes,
        });
    }
    let mut buf = Vec::new();
    let mut limited = file.take(limits.max_archive_bytes.saturating_add(1));
    limited.read_to_end(&mut buf)?;
    if buf.len() as u64 > limits.max_archive_bytes {
        return Err(QuarantineError::ArchiveTooLarge {
            max: limits.max_archive_bytes,
        });
    }
    extract_tar_to_quarantine(&buf, dest_dir, limits)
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

    fn write_octal(buf: &mut [u8], val: u64) {
        let width = buf.len() - 1;
        let formatted = format!("{val:0width$o}\0");
        buf.copy_from_slice(formatted.as_bytes());
    }

    fn build_header(
        name: &str,
        typeflag: u8,
        size: u64,
        linkname: &str,
        prefix: &str,
    ) -> [u8; 512] {
        let mut h = [0u8; TAR_BLOCK_SIZE];
        let name_bytes = name.as_bytes();
        h[..name_bytes.len()].copy_from_slice(name_bytes);
        write_octal(&mut h[100..108], 0o644);
        write_octal(&mut h[108..116], 65_534);
        write_octal(&mut h[116..124], 65_534);
        write_octal(&mut h[124..136], size);
        write_octal(&mut h[136..148], 0);
        h[148..156].fill(b' ');
        h[156] = typeflag;
        let link_bytes = linkname.as_bytes();
        h[157..157 + link_bytes.len()].copy_from_slice(link_bytes);
        h[257..263].copy_from_slice(b"ustar\0");
        h[263..265].copy_from_slice(b"00");
        if !prefix.is_empty() {
            let p_bytes = prefix.as_bytes();
            h[345..345 + p_bytes.len()].copy_from_slice(p_bytes);
        }
        let sum: u64 = h.iter().map(|&b| u64::from(b)).sum();
        let chksum_str = format!("{sum:06o}\0 ");
        h[148..156].copy_from_slice(chksum_str.as_bytes());
        h
    }

    fn build_tar(entries: &[(&str, u8, &[u8], &str)]) -> Vec<u8> {
        let mut out = Vec::new();
        for &(path, typeflag, data, linkname) in entries {
            let (name, prefix) = if path.len() > 100 {
                let split = path
                    .get(..155)
                    .and_then(|s| s.rfind('/'))
                    .unwrap_or_else(|| path.rfind('/').unwrap_or(100));
                (&path[split + 1..], &path[..split])
            } else {
                (path, "")
            };
            out.extend_from_slice(&build_header(
                name,
                typeflag,
                data.len() as u64,
                linkname,
                prefix,
            ));
            out.extend_from_slice(data);
            let pad = (TAR_BLOCK_SIZE - (data.len() % TAR_BLOCK_SIZE)) % TAR_BLOCK_SIZE;
            out.resize(out.len() + pad, 0);
        }
        out.resize(out.len() + 2 * TAR_BLOCK_SIZE, 0);
        out
    }

    fn fresh_dest() -> (std::path::PathBuf, u64) {
        static SEQ: std::sync::atomic::AtomicU64 = std::sync::atomic::AtomicU64::new(0);
        let id = SEQ.fetch_add(1, std::sync::atomic::Ordering::Relaxed);
        let dir =
            std::env::temp_dir().join(format!("thefactory-qtest-{}-{id}", std::process::id()));
        let _ = fs::remove_dir_all(&dir);
        fs::create_dir_all(&dir).unwrap();
        (dir, id)
    }

    #[test]
    fn extracts_valid_regular_files_and_dirs_with_receipt() {
        let (dest, _) = fresh_dest();
        let tar = build_tar(&[
            ("out/", b'5', b"", ""),
            ("out/hello.txt", b'0', b"hello quarantine", ""),
            ("out/legacy.bin", b'\0', b"\x01\x02\x03", ""),
        ]);
        let receipt = extract_tar_to_quarantine(&tar, &dest, &QuarantineLimits::default()).unwrap();
        assert_eq!(receipt.file_count, 2);
        assert_eq!(receipt.dir_count, 1);
        assert_eq!(receipt.total_bytes, 19);
        assert_eq!(receipt.manifest_sha256.len(), 64);
        assert_eq!(
            fs::read(dest.join("out/hello.txt")).unwrap(),
            b"hello quarantine"
        );
        let _ = fs::remove_dir_all(&dest);
    }

    #[test]
    fn rejects_non_empty_destination() {
        let (dest, _) = fresh_dest();
        fs::write(dest.join("existing.txt"), b"x").unwrap();
        let tar = build_tar(&[("a.txt", b'0', b"hi", "")]);
        let err = extract_tar_to_quarantine(&tar, &dest, &QuarantineLimits::default()).unwrap_err();
        assert!(matches!(err, QuarantineError::InvalidDestination(_)));
        let _ = fs::remove_dir_all(&dest);
    }

    #[test]
    fn rejects_all_dangerous_entry_types() {
        for typeflag in *b"123467LKxgSs" {
            let (dest, _) = fresh_dest();
            let tar = build_tar(&[("evil", typeflag, b"", "target")]);
            let err =
                extract_tar_to_quarantine(&tar, &dest, &QuarantineLimits::default()).unwrap_err();
            assert!(
                matches!(err, QuarantineError::UnsupportedEntryType { .. }),
                "expected UnsupportedEntryType for typeflag `{}`",
                char::from(typeflag)
            );
            assert!(fs::read_dir(&dest).unwrap().next().is_none());
            let _ = fs::remove_dir_all(&dest);
        }
    }

    #[test]
    fn rejects_traversal_ads_dos_names_trailing_dots_and_long_paths() {
        let long_path = format!("{}/{}", "a".repeat(150), "b".repeat(95));
        let bad_paths = vec![
            "/etc/passwd",
            "\\windows\\system32\\cmd.exe",
            "C:/evil.txt",
            "C:evil.txt",
            "a/../b.txt",
            "../escape.txt",
            "\\\\?\\C:\\evil.txt",
            "\\\\.\\pipe\\evil",
            "\\\\server\\share\\file",
            "file.txt:ads",
            "dir/CON",
            "dir/prn.txt",
            "dir/AUX.log",
            "dir/nul",
            "dir/COM1",
            "dir/com9.dat",
            "dir/LPT1",
            "dir/lpt9.bin",
            "dir/CONIN$",
            "dir/CONOUT$.txt",
            "dir/CLOCK$",
            "dir/COM0",
            "dir/LPT0.log",
            "dir/COM\u{00B9}",
            "dir/LPT\u{00B2}.txt",
            "dir/CON .txt",
            "dir/nul .dat",
            "trailing.",
            "trailing ",
            "bad\nname.txt",
            "bad\tname.txt",
            "dir/a*b.txt",
            "dir/a?b.txt",
            "dir/a|b.txt",
            "dir/",
            &long_path,
        ];
        for bad in bad_paths {
            let (dest, _) = fresh_dest();
            let tar = build_tar(&[(bad, b'0', b"payload", "")]);
            let err =
                extract_tar_to_quarantine(&tar, &dest, &QuarantineLimits::default()).unwrap_err();
            assert!(
                matches!(err, QuarantineError::UnsafePath { .. }),
                "expected UnsafePath for `{bad}`, got `{err:?}`"
            );
            let _ = fs::remove_dir_all(&dest);
        }
    }

    #[test]
    fn rejects_case_insensitive_collisions_duplicates_and_file_dir_conflicts() {
        type EntrySpec<'a> = (&'a str, u8, &'a [u8], &'a str);
        let cases: Vec<Vec<EntrySpec<'_>>> = vec![
            vec![
                ("Report.txt", b'0', b"a", ""),
                ("report.txt", b'0', b"b", ""),
            ],
            vec![("dup.txt", b'0', b"a", ""), ("dup.txt", b'0', b"b", "")],
            vec![("node", b'0', b"a", ""), ("node/child.txt", b'0', b"b", "")],
            vec![("node/", b'5', b"", ""), ("Node", b'0', b"b", "")],
        ];
        for entries in cases {
            let (dest, _) = fresh_dest();
            let tar = build_tar(&entries);
            let err =
                extract_tar_to_quarantine(&tar, &dest, &QuarantineLimits::default()).unwrap_err();
            assert!(matches!(err, QuarantineError::PathCollision(_)));
            // Rollback must leave destination empty.
            assert!(fs::read_dir(&dest).unwrap().next().is_none());
            let _ = fs::remove_dir_all(&dest);
        }
    }

    #[test]
    fn rejects_bad_checksum_truncated_archive_and_trailing_smuggling() {
        let (dest, _) = fresh_dest();
        let mut bad_cksum = build_tar(&[("a.txt", b'0', b"hi", "")]);
        bad_cksum[0] ^= 0xFF;
        assert!(matches!(
            extract_tar_to_quarantine(&bad_cksum, &dest, &QuarantineLimits::default()),
            Err(QuarantineError::BadChecksum { .. })
        ));

        let mut truncated = build_tar(&[("a.txt", b'0', b"hello", "")]);
        truncated.truncate(600);
        assert!(matches!(
            extract_tar_to_quarantine(&truncated, &dest, &QuarantineLimits::default()),
            Err(QuarantineError::MalformedArchive(_))
        ));

        let mut missing_eof = build_tar(&[("a.txt", b'0', b"hello", "")]);
        missing_eof.truncate(missing_eof.len() - TAR_BLOCK_SIZE);
        assert!(matches!(
            extract_tar_to_quarantine(&missing_eof, &dest, &QuarantineLimits::default()),
            Err(QuarantineError::MalformedArchive(_))
        ));

        let mut trailing = build_tar(&[("a.txt", b'0', b"hello", "")]);
        trailing.extend_from_slice(&[b'X'; TAR_BLOCK_SIZE]);
        assert!(matches!(
            extract_tar_to_quarantine(&trailing, &dest, &QuarantineLimits::default()),
            Err(QuarantineError::MalformedArchive(_))
        ));
        let _ = fs::remove_dir_all(&dest);
    }

    #[test]
    fn enforces_file_total_entry_and_depth_limits() {
        let (dest, _) = fresh_dest();
        let limits = QuarantineLimits {
            max_archive_bytes: 64 * 1024,
            max_file_bytes: 10,
            max_total_bytes: 15,
            max_entries: 2,
            max_depth: 2,
            max_path_len: 239,
        };

        let big_file = build_tar(&[("big.bin", b'0', &[0u8; 11], "")]);
        assert!(matches!(
            extract_tar_to_quarantine(&big_file, &dest, &limits),
            Err(QuarantineError::FileTooLarge { .. })
        ));

        let too_big_total = build_tar(&[
            ("a.bin", b'0', &[0u8; 8], ""),
            ("b.bin", b'0', &[0u8; 8], ""),
        ]);
        assert!(matches!(
            extract_tar_to_quarantine(&too_big_total, &dest, &limits),
            Err(QuarantineError::TotalSizeExceeded { .. })
        ));

        let too_many = build_tar(&[
            ("a.txt", b'0', b"1", ""),
            ("b.txt", b'0', b"2", ""),
            ("c.txt", b'0', b"3", ""),
        ]);
        assert!(matches!(
            extract_tar_to_quarantine(&too_many, &dest, &limits),
            Err(QuarantineError::TooManyEntries { .. })
        ));

        let too_deep = build_tar(&[("a/b/c.txt", b'0', b"1", "")]);
        assert!(matches!(
            extract_tar_to_quarantine(&too_deep, &dest, &limits),
            Err(QuarantineError::UnsafePath { .. })
        ));
        let _ = fs::remove_dir_all(&dest);
    }

    #[test]
    fn rejects_non_empty_linkname_and_dir_with_nonzero_size() {
        let (dest, _) = fresh_dest();
        let hidden_link = build_tar(&[("a.txt", b'0', b"ok", "/etc/passwd")]);
        assert!(matches!(
            extract_tar_to_quarantine(&hidden_link, &dest, &QuarantineLimits::default()),
            Err(QuarantineError::UnsupportedEntryType { .. })
        ));

        let mut bad_dir = Vec::new();
        bad_dir.extend_from_slice(&build_header("d/", b'5', 16, "", ""));
        bad_dir.resize(bad_dir.len() + 3 * TAR_BLOCK_SIZE, 0);
        assert!(matches!(
            extract_tar_to_quarantine(&bad_dir, &dest, &QuarantineLimits::default()),
            Err(QuarantineError::MalformedArchive(_))
        ));
        let _ = fs::remove_dir_all(&dest);
    }

    #[test]
    fn gnu_tar_magic_does_not_interpret_prefix_bytes() {
        let mut h = [0u8; TAR_BLOCK_SIZE];
        let name = b"hello.txt";
        h[..name.len()].copy_from_slice(name);
        write_octal(&mut h[100..108], 0o644);
        write_octal(&mut h[108..116], 65_534);
        write_octal(&mut h[116..124], 65_534);
        write_octal(&mut h[124..136], 0);
        write_octal(&mut h[136..148], 0);
        h[148..156].fill(b' ');
        h[156] = b'0';
        h[257..263].copy_from_slice(b"ustar ");
        h[263..265].copy_from_slice(b" \0");
        // GNU tar atime field at offset 345 must NOT be treated as a directory prefix.
        let atime = b"14723412345";
        h[345..345 + atime.len()].copy_from_slice(atime);
        let sum: u64 = h.iter().map(|&b| u64::from(b)).sum();
        let chksum_str = format!("{sum:06o}\0 ");
        h[148..156].copy_from_slice(chksum_str.as_bytes());

        let parsed = parse_header(&h, &QuarantineLimits::default()).unwrap();
        assert_eq!(parsed.normalized_path, "hello.txt");
    }

    #[test]
    fn rejects_utf16_path_length_over_239_code_units() {
        // 232 ASCII + 6 emoji = 238 Rust chars, 256 UTF-8 bytes, 244 UTF-16 code units.
        let path = format!("{}/{}b.txt", "a".repeat(226), "😀".repeat(6));
        assert!(path.chars().count() < 240);
        assert!(path.encode_utf16().count() >= 240);
        assert!(matches!(
            validate_and_split_path(&path, false, &QuarantineLimits::default()),
            Err(QuarantineError::UnsafePath { .. })
        ));
    }

    #[test]
    fn write_failure_rolls_back_partial_file_and_new_empty_dest_dir() {
        let (parent, _) = fresh_dest();
        let dest = parent.join("fresh-q");
        fs::create_dir(&dest).unwrap();
        let mut state = ExtractionState::new();
        let parsed = ParsedHeader {
            normalized_path: "sub/partial.txt".to_owned(),
            components: vec!["sub".to_owned(), "partial.txt".to_owned()],
            kind: ParsedEntryKind::RegularFile,
            size: 5,
        };
        let err = state
            .extract_file_with_writer(
                &dest,
                &parsed,
                b"hello",
                &QuarantineLimits::default(),
                |file, _data| {
                    file.write_all(b"pa")?;
                    Err(std::io::Error::other("simulated disk full"))
                },
            )
            .unwrap_err();
        assert!(matches!(err, QuarantineError::Io(_)));
        rollback_created(&state.created_files, &state.created_dirs);
        assert!(
            fs::read_dir(&dest).unwrap().next().is_none(),
            "partial file and created subdirs must be removed on write failure"
        );
        let _ = fs::remove_dir_all(&parent);

        // Failed extraction removes a newly created empty dest_dir.
        let (parent2, _) = fresh_dest();
        let non_existent = parent2.join("auto-created");
        let bad_tar = build_tar(&[("../evil.txt", b'0', b"x", "")]);
        assert!(
            extract_tar_to_quarantine(&bad_tar, &non_existent, &QuarantineLimits::default())
                .is_err()
        );
        assert!(
            !non_existent.exists(),
            "newly created empty dest_dir must be removed on extraction failure"
        );
        let _ = fs::remove_dir_all(&parent2);
    }

    #[test]
    fn rejects_non_regular_input_tar_path() {
        let (dir, _) = fresh_dest();
        let dest = dir.join("out");
        let err =
            extract_tar_file_to_quarantine(&dir, &dest, &QuarantineLimits::default()).unwrap_err();
        assert!(matches!(err, QuarantineError::MalformedArchive(_)));
        let _ = fs::remove_dir_all(&dir);
    }
}

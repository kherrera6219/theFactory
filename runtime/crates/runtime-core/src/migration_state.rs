//! Reversible v3-to-v4 migration state machine, atomic checkpoint persistence,
//! and exclusive v3/v4 workspace fencing locks (`05.3`, `AUD-21`, `AUD-35`,
//! `AUD-40`, `GAP-28`).
//!
//! Mirrors `contracts/runtime/v1/migration-state.schema.json`.

use std::fmt;
use std::fs::{self, OpenOptions};
use std::io::{Read, Write};
use std::path::Path;
use std::str::FromStr;
use std::sync::atomic::{AtomicU64, Ordering};

use serde::{Deserialize, Serialize};
use thiserror::Error;

use crate::protocol::{is_valid_sha256_hex, sha256_hex};

static TMP_FILE_COUNTER: AtomicU64 = AtomicU64::new(0);

/// Canonical migration state schema version.
pub const MIGRATION_STATE_SCHEMA_VERSION: &str = "1.0.0";

/// Maximum permitted serialized migration state or fence lock JSON file size (1 MiB).
pub const MAX_MIGRATION_STATE_FILE_BYTES: u64 = 1024 * 1024;

/// Canonical migration state checkpoint filename.
pub const MIGRATION_STATE_FILENAME: &str = "migration-state.json";

/// Canonical workspace fencing lock filename.
pub const WORKSPACE_FENCE_FILENAME: &str = "workspace-fence.lock.json";

/// Lifecycle phase of a reversible v3-to-v4 migration.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum MigrationPhase {
    Inventoried,
    Exported,
    Verified,
    Restoring,
    Reconciling,
    Committed,
    Aborted,
}

impl MigrationPhase {
    /// Returns whether transitioning from `self` to `next` is permitted.
    ///
    /// Valid forward edges:
    /// `Inventoried -> Exported -> Verified -> Restoring -> Reconciling -> Committed`.
    /// Any pre-commit phase may transition to `Aborted`.
    /// Neither `Committed` nor `Aborted` permits any outgoing transition.
    #[must_use]
    pub const fn can_transition_to(self, next: Self) -> bool {
        matches!(
            (self, next),
            (Self::Inventoried, Self::Exported | Self::Aborted)
                | (Self::Exported, Self::Verified | Self::Aborted)
                | (Self::Verified, Self::Restoring | Self::Aborted)
                | (Self::Restoring, Self::Reconciling | Self::Aborted)
                | (Self::Reconciling, Self::Committed | Self::Aborted)
        )
    }

    /// Returns whether this phase is terminal (`Committed` or `Aborted`).
    #[must_use]
    pub const fn is_terminal(self) -> bool {
        matches!(self, Self::Committed | Self::Aborted)
    }

    /// Returns the canonical `snake_case` wire representation.
    #[must_use]
    pub const fn as_str(self) -> &'static str {
        match self {
            Self::Inventoried => "inventoried",
            Self::Exported => "exported",
            Self::Verified => "verified",
            Self::Restoring => "restoring",
            Self::Reconciling => "reconciling",
            Self::Committed => "committed",
            Self::Aborted => "aborted",
        }
    }
}

/// Snapshot consistency guarantee (`AUD-21`, `GAP-28`).
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum ConsistencyLevel {
    ApplicationConsistent,
    CrashConsistent,
}

/// Runtime generation holding exclusive write ownership of a workspace (`AUD-35`).
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum FenceOwner {
    V3,
    V4,
}

impl FenceOwner {
    /// Returns the canonical wire representation (`"v3"` or `"v4"`).
    #[must_use]
    pub const fn as_str(self) -> &'static str {
        match self {
            Self::V3 => "v3",
            Self::V4 => "v4",
        }
    }
}

impl fmt::Display for FenceOwner {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(self.as_str())
    }
}

impl FromStr for FenceOwner {
    type Err = MigrationStateError;

    fn from_str(s: &str) -> Result<Self, Self::Err> {
        match s {
            "v3" => Ok(Self::V3),
            "v4" => Ok(Self::V4),
            other => Err(MigrationStateError::InvalidFenceOwner(other.to_owned())),
        }
    }
}

fn deserialize_non_null_option_string<'de, D>(deserializer: D) -> Result<Option<String>, D::Error>
where
    D: serde::Deserializer<'de>,
{
    String::deserialize(deserializer).map(Some)
}

fn deserialize_non_null_option_u64<'de, D>(deserializer: D) -> Result<Option<u64>, D::Error>
where
    D: serde::Deserializer<'de>,
{
    u64::deserialize(deserializer).map(Some)
}

/// Validates a strict opaque identifier matching
/// `^[A-Za-z0-9](?:[A-Za-z0-9._-]{0,62}[A-Za-z0-9])?$`.
#[must_use]
pub fn is_valid_opaque_id(id: &str) -> bool {
    let bytes = id.as_bytes();
    if bytes.is_empty() || bytes.len() > 64 {
        return false;
    }
    let Some((&first, rest)) = bytes.split_first() else {
        return false;
    };
    if !first.is_ascii_alphanumeric() {
        return false;
    }
    if let Some((&last, middle)) = rest.split_last() {
        if !last.is_ascii_alphanumeric() {
            return false;
        }
        return middle
            .iter()
            .all(|b| b.is_ascii_alphanumeric() || matches!(b, b'.' | b'_' | b'-'));
    }
    true
}

/// Persisted checkpoint record for a v3-to-v4 migration (`05.3`, `AUD-40`).
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MigrationStateRecord {
    pub schema_version: String,
    pub installation_id: String,
    pub phase: MigrationPhase,
    pub consistency: ConsistencyLevel,
    pub archive_manifest_sha256: String,
    pub cutover_epoch: u64,
    #[serde(
        default,
        skip_serializing_if = "Option::is_none",
        deserialize_with = "deserialize_non_null_option_string"
    )]
    pub cutover_committed_at: Option<String>,
    #[serde(
        default,
        skip_serializing_if = "Option::is_none",
        deserialize_with = "deserialize_non_null_option_u64"
    )]
    pub v3_terminal_seq: Option<u64>,
    #[serde(
        default,
        skip_serializing_if = "Option::is_none",
        deserialize_with = "deserialize_non_null_option_string"
    )]
    pub v3_terminal_hash: Option<String>,
    pub updated_at: String,
}

/// Exclusive v3/v4 workspace fencing lock record (`AUD-35`).
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct WorkspaceFenceLock {
    pub workspace_id: String,
    pub owner: FenceOwner,
    pub cutover_epoch: u64,
    pub acquired_at: String,
    pub archive_manifest_sha256: String,
}

/// Errors returned by migration state validation, transitions, fencing checks,
/// or atomic file persistence.
#[derive(Debug, Error)]
pub enum MigrationStateError {
    #[error("unsupported schema_version `{0}` (expected `{MIGRATION_STATE_SCHEMA_VERSION}`)")]
    InvalidSchemaVersion(String),
    #[error("invalid opaque identifier for `{field}`: `{value}`")]
    InvalidIdentifier { field: &'static str, value: String },
    #[error("invalid sha256 hex digest for `{field}`")]
    InvalidSha256 { field: &'static str },
    #[error("invalid RFC 3339 timestamp for `{field}`: `{value}`")]
    InvalidTimestamp { field: &'static str, value: String },
    #[error("invalid fence owner `{0}` (expected `v3` or `v4`)")]
    InvalidFenceOwner(String),
    #[error("invalid migration transition: {from:?} -> {to:?}")]
    InvalidTransition {
        from: MigrationPhase,
        to: MigrationPhase,
    },
    #[error("crash-consistent snapshot cannot be used for committed or live cutover (AUD-21)")]
    CrashConsistentCutoverForbidden,
    #[error("cutover_committed_at is required when phase is committed (AUD-40)")]
    MissingCutoverTimestamp,
    #[error("cutover_committed_at is forbidden before phase is committed (AUD-40)")]
    PrematureCutoverTimestamp,
    #[error("cutover_epoch must be >= 1 when phase is committed (AUD-35)")]
    InvalidCommittedEpoch,
    #[error("archive_manifest_sha256 idempotency lock mismatch")]
    ManifestLockMismatch,
    #[error("cutover_epoch overflowed u64")]
    EpochOverflow,
    #[error(
        "workspace fence denies write by `{caller_owner}` while owned by `{lock_owner}` (AUD-35)"
    )]
    FenceOwnerMismatch {
        lock_owner: FenceOwner,
        caller_owner: FenceOwner,
    },
    #[error("workspace fence epoch {lock_epoch} is stale; requires >= {min_epoch} (AUD-35)")]
    StaleCutoverEpoch { lock_epoch: u64, min_epoch: u64 },
    #[error("state file exceeds maximum size of {MAX_MIGRATION_STATE_FILE_BYTES} bytes")]
    FileTooLarge,
    #[error("symlink or reparse point rejected at `{0}`")]
    SymlinkOrReparsePoint(String),
    #[error("hardlink rejected at `{0}` (link count > 1)")]
    HardlinkRejected(String),
    #[error("expected regular file at `{0}`")]
    NotRegularFile(String),
    #[error("JSON serialization/deserialization failed: {0}")]
    Json(#[from] serde_json::Error),
    #[error("I/O error: {0}")]
    Io(#[from] std::io::Error),
}

fn parse_ascii_digits(bytes: &[u8]) -> Option<u32> {
    if bytes.is_empty() {
        return None;
    }
    let mut val: u32 = 0;
    for &b in bytes {
        if !b.is_ascii_digit() {
            return None;
        }
        val = val.checked_mul(10)?.checked_add(u32::from(b - b'0'))?;
    }
    Some(val)
}

const fn is_leap_year(year: u32) -> bool {
    (year.is_multiple_of(4) && !year.is_multiple_of(100)) || year.is_multiple_of(400)
}

const fn days_in_month(year: u32, month: u32) -> u32 {
    match month {
        1 | 3 | 5 | 7 | 8 | 10 | 12 => 31,
        4 | 6 | 9 | 11 => 30,
        2 if is_leap_year(year) => 29,
        2 => 28,
        _ => 0,
    }
}

/// Validates a strict RFC 3339 timestamp (`YYYY-MM-DDTHH:MM:SS(.frac)?(Z|[+-]HH:MM)`).
#[must_use]
pub fn is_valid_rfc3339_timestamp(value: &str) -> bool {
    let b = value.as_bytes();
    if b.len() < 20 || b.len() > 64 {
        return false;
    }
    if b.get(4) != Some(&b'-')
        || b.get(7) != Some(&b'-')
        || b.get(10) != Some(&b'T')
        || b.get(13) != Some(&b':')
        || b.get(16) != Some(&b':')
    {
        return false;
    }
    let Some(year) = b.get(0..4).and_then(parse_ascii_digits) else {
        return false;
    };
    let Some(month) = b.get(5..7).and_then(parse_ascii_digits) else {
        return false;
    };
    let Some(day) = b.get(8..10).and_then(parse_ascii_digits) else {
        return false;
    };
    let Some(hour) = b.get(11..13).and_then(parse_ascii_digits) else {
        return false;
    };
    let Some(minute) = b.get(14..16).and_then(parse_ascii_digits) else {
        return false;
    };
    let Some(second) = b.get(17..19).and_then(parse_ascii_digits) else {
        return false;
    };
    if year == 0 || !(1..=12).contains(&month) {
        return false;
    }
    let max_day = days_in_month(year, month);
    if day < 1 || day > max_day || hour > 23 || minute > 59 || second > 59 {
        return false;
    }

    let Some(mut rest) = b.get(19..) else {
        return false;
    };
    if let Some(after_dot) = rest.strip_prefix(b".") {
        let frac_len = after_dot.iter().take_while(|c| c.is_ascii_digit()).count();
        if frac_len == 0 {
            return false;
        }
        let Some(after_frac) = after_dot.get(frac_len..) else {
            return false;
        };
        rest = after_frac;
    }

    if rest == b"Z" {
        return true;
    }
    if rest.len() != 6 || rest.get(3) != Some(&b':') {
        return false;
    }
    let Some(&sign) = rest.first() else {
        return false;
    };
    if sign != b'+' && sign != b'-' {
        return false;
    }
    let Some(off_hour) = rest.get(1..3).and_then(parse_ascii_digits) else {
        return false;
    };
    let Some(off_min) = rest.get(4..6).and_then(parse_ascii_digits) else {
        return false;
    };
    off_hour <= 23 && off_min <= 59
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

fn reject_symlink_if_exists(path: &Path) -> Result<(), MigrationStateError> {
    match fs::symlink_metadata(path) {
        Ok(meta) => {
            if is_reparse_point_or_symlink(&meta) {
                return Err(MigrationStateError::SymlinkOrReparsePoint(
                    path.display().to_string(),
                ));
            }
            Ok(())
        }
        Err(err) if err.kind() == std::io::ErrorKind::NotFound => Ok(()),
        Err(err) => Err(MigrationStateError::Io(err)),
    }
}

fn reject_symlink_chain_if_exists(dir: &Path) -> Result<(), MigrationStateError> {
    for ancestor in dir.ancestors() {
        if ancestor.as_os_str().is_empty() || ancestor.parent().is_none() {
            break;
        }
        reject_symlink_if_exists(ancestor)?;
    }
    Ok(())
}

fn open_regular_file_no_follow(path: &Path) -> Result<fs::File, MigrationStateError> {
    let mut opts = OpenOptions::new();
    opts.read(true);
    #[cfg(windows)]
    {
        use std::os::windows::fs::OpenOptionsExt;
        const FILE_FLAG_OPEN_REPARSE_POINT: u32 = 0x0020_0000;
        const FILE_FLAG_BACKUP_SEMANTICS: u32 = 0x0200_0000;
        opts.custom_flags(FILE_FLAG_OPEN_REPARSE_POINT | FILE_FLAG_BACKUP_SEMANTICS);
    }
    #[cfg(unix)]
    {
        use std::os::unix::fs::OpenOptionsExt;
        #[cfg(all(target_os = "linux", target_arch = "x86_64"))]
        const O_NOFOLLOW: i32 = 0o0400000;
        #[cfg(all(target_os = "linux", target_arch = "aarch64"))]
        const O_NOFOLLOW: i32 = 0o0100000;
        #[cfg(any(
            target_os = "macos",
            target_os = "freebsd",
            target_os = "openbsd",
            target_os = "netbsd",
            target_os = "dragonfly"
        ))]
        const O_NOFOLLOW: i32 = 0x0100;
        opts.custom_flags(O_NOFOLLOW);
    }
    Ok(opts.open(path)?)
}

fn read_capped_regular_file(path: &Path) -> Result<String, MigrationStateError> {
    if let Some(parent) = path.parent() {
        if !parent.as_os_str().is_empty() {
            reject_symlink_chain_if_exists(parent)?;
        }
    }
    let file = open_regular_file_no_follow(path)?;
    if let Some(parent) = path.parent() {
        if !parent.as_os_str().is_empty() {
            reject_symlink_chain_if_exists(parent)?;
        }
    }
    let opened_meta = file.metadata()?;
    if is_reparse_point_or_symlink(&opened_meta) {
        return Err(MigrationStateError::SymlinkOrReparsePoint(
            path.display().to_string(),
        ));
    }
    if !opened_meta.is_file() {
        return Err(MigrationStateError::NotRegularFile(
            path.display().to_string(),
        ));
    }
    #[cfg(unix)]
    {
        use std::os::unix::fs::MetadataExt;
        if opened_meta.nlink() > 1 {
            return Err(MigrationStateError::HardlinkRejected(
                path.display().to_string(),
            ));
        }
    }
    if opened_meta.len() > MAX_MIGRATION_STATE_FILE_BYTES {
        return Err(MigrationStateError::FileTooLarge);
    }

    let mut raw_bytes = Vec::new();
    let mut limited = file.take(MAX_MIGRATION_STATE_FILE_BYTES.saturating_add(1));
    limited.read_to_end(&mut raw_bytes)?;
    if raw_bytes.len() as u64 > MAX_MIGRATION_STATE_FILE_BYTES {
        return Err(MigrationStateError::FileTooLarge);
    }
    String::from_utf8(raw_bytes).map_err(|err| {
        MigrationStateError::Io(std::io::Error::new(std::io::ErrorKind::InvalidData, err))
    })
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

fn write_json_atomic<T: Serialize>(
    value: &T,
    path: &Path,
    default_name: &str,
) -> Result<(), MigrationStateError> {
    let parent = path.parent().unwrap_or_else(|| Path::new("."));
    if !parent.as_os_str().is_empty() {
        reject_symlink_chain_if_exists(parent)?;
        fs::create_dir_all(parent)?;
        reject_symlink_chain_if_exists(parent)?;
    }

    match fs::symlink_metadata(path) {
        Ok(meta) => {
            if is_reparse_point_or_symlink(&meta) {
                return Err(MigrationStateError::SymlinkOrReparsePoint(
                    path.display().to_string(),
                ));
            }
            if !meta.is_file() {
                return Err(MigrationStateError::NotRegularFile(
                    path.display().to_string(),
                ));
            }
        }
        Err(err) if err.kind() == std::io::ErrorKind::NotFound => {}
        Err(err) => return Err(MigrationStateError::Io(err)),
    }

    let json = serde_json::to_vec_pretty(value)?;
    let file_name = path
        .file_name()
        .and_then(|n| n.to_str())
        .unwrap_or(default_name);
    let seq = TMP_FILE_COUNTER.fetch_add(1, Ordering::Relaxed);
    let tmp_path = parent.join(format_random_tmp_name(file_name, seq));

    let mut created = false;
    let write_result = (|| -> Result<(), std::io::Error> {
        let mut file = OpenOptions::new()
            .write(true)
            .create_new(true)
            .open(&tmp_path)?;
        created = true;
        file.write_all(&json)?;
        file.flush()?;
        file.sync_all()?;
        drop(file);
        fs::rename(&tmp_path, path)?;
        Ok(())
    })();

    if let Err(err) = write_result {
        if created {
            let _ = fs::remove_file(&tmp_path);
        }
        return Err(MigrationStateError::Io(err));
    }
    Ok(())
}

/// Validates all invariants on a [`MigrationStateRecord`].
///
/// # Errors
///
/// Returns [`MigrationStateError`] if any schema version, identifier, digest,
/// timestamp, consistency, or point-of-no-return invariant fails.
pub fn validate_migration_state(record: &MigrationStateRecord) -> Result<(), MigrationStateError> {
    if record.schema_version != MIGRATION_STATE_SCHEMA_VERSION {
        return Err(MigrationStateError::InvalidSchemaVersion(
            record.schema_version.clone(),
        ));
    }
    if !is_valid_opaque_id(&record.installation_id) {
        return Err(MigrationStateError::InvalidIdentifier {
            field: "installation_id",
            value: record.installation_id.clone(),
        });
    }
    if !is_valid_sha256_hex(&record.archive_manifest_sha256) {
        return Err(MigrationStateError::InvalidSha256 {
            field: "archive_manifest_sha256",
        });
    }
    if !is_valid_rfc3339_timestamp(&record.updated_at) {
        return Err(MigrationStateError::InvalidTimestamp {
            field: "updated_at",
            value: record.updated_at.clone(),
        });
    }
    if let Some(ref hash) = record.v3_terminal_hash {
        if !is_valid_sha256_hex(hash) {
            return Err(MigrationStateError::InvalidSha256 {
                field: "v3_terminal_hash",
            });
        }
    }

    if record.phase == MigrationPhase::Committed {
        if record.consistency != ConsistencyLevel::ApplicationConsistent {
            return Err(MigrationStateError::CrashConsistentCutoverForbidden);
        }
        let Some(ref committed_at) = record.cutover_committed_at else {
            return Err(MigrationStateError::MissingCutoverTimestamp);
        };
        if !is_valid_rfc3339_timestamp(committed_at) {
            return Err(MigrationStateError::InvalidTimestamp {
                field: "cutover_committed_at",
                value: committed_at.clone(),
            });
        }
        if record.cutover_epoch < 1 {
            return Err(MigrationStateError::InvalidCommittedEpoch);
        }
    } else if record.cutover_committed_at.is_some() {
        return Err(MigrationStateError::PrematureCutoverTimestamp);
    }

    Ok(())
}

/// Validates whether transitioning `record` to `next_phase` is permitted under
/// the state machine and consistency rules (`AUD-21`, `AUD-40`, `GAP-28`).
///
/// # Errors
///
/// Returns [`MigrationStateError`] if the record is invalid, the transition
/// edge is illegal, or a `crash_consistent` record attempts commit/live cutover.
pub fn validate_transition(
    record: &MigrationStateRecord,
    next_phase: MigrationPhase,
    live_cutover: bool,
) -> Result<(), MigrationStateError> {
    validate_migration_state(record)?;
    if !record.phase.can_transition_to(next_phase) {
        return Err(MigrationStateError::InvalidTransition {
            from: record.phase,
            to: next_phase,
        });
    }
    if (live_cutover || next_phase == MigrationPhase::Committed)
        && record.consistency == ConsistencyLevel::CrashConsistent
    {
        return Err(MigrationStateError::CrashConsistentCutoverForbidden);
    }
    Ok(())
}

/// Validates all invariants on a [`WorkspaceFenceLock`].
///
/// # Errors
///
/// Returns [`MigrationStateError`] if `workspace_id`, `acquired_at`, or
/// `archive_manifest_sha256` is invalid.
pub fn validate_workspace_fence(lock: &WorkspaceFenceLock) -> Result<(), MigrationStateError> {
    if !is_valid_opaque_id(&lock.workspace_id) {
        return Err(MigrationStateError::InvalidIdentifier {
            field: "workspace_id",
            value: lock.workspace_id.clone(),
        });
    }
    if !is_valid_rfc3339_timestamp(&lock.acquired_at) {
        return Err(MigrationStateError::InvalidTimestamp {
            field: "acquired_at",
            value: lock.acquired_at.clone(),
        });
    }
    if !is_valid_sha256_hex(&lock.archive_manifest_sha256) {
        return Err(MigrationStateError::InvalidSha256 {
            field: "archive_manifest_sha256",
        });
    }
    Ok(())
}

/// Checks whether a caller of generation `caller_owner` expecting at least
/// `min_epoch` is permitted to write under `lock` (`AUD-35`).
///
/// Rejects stale `v3` writes once ownership advances to `v4` or once
/// `cutover_epoch` advances past the caller's epoch.
///
/// # Errors
///
/// Returns [`MigrationStateError`] if the lock is invalid, owned by a different
/// generation, or has an epoch older than `min_epoch`.
pub fn check_fence_allows_write(
    lock: &WorkspaceFenceLock,
    caller_owner: FenceOwner,
    min_epoch: u64,
) -> Result<(), MigrationStateError> {
    validate_workspace_fence(lock)?;
    if lock.owner != caller_owner {
        return Err(MigrationStateError::FenceOwnerMismatch {
            lock_owner: lock.owner,
            caller_owner,
        });
    }
    if lock.cutover_epoch < min_epoch {
        return Err(MigrationStateError::StaleCutoverEpoch {
            lock_epoch: lock.cutover_epoch,
            min_epoch,
        });
    }
    Ok(())
}

impl MigrationStateRecord {
    /// Creates a new validated checkpoint starting in [`MigrationPhase::Inventoried`].
    ///
    /// # Errors
    ///
    /// Returns [`MigrationStateError`] if any identifier, digest, or timestamp is invalid.
    pub fn new(
        installation_id: impl Into<String>,
        consistency: ConsistencyLevel,
        archive_manifest_sha256: impl Into<String>,
        updated_at: impl Into<String>,
    ) -> Result<Self, MigrationStateError> {
        let record = Self {
            schema_version: MIGRATION_STATE_SCHEMA_VERSION.to_owned(),
            installation_id: installation_id.into(),
            phase: MigrationPhase::Inventoried,
            consistency,
            archive_manifest_sha256: archive_manifest_sha256.into(),
            cutover_epoch: 0,
            cutover_committed_at: None,
            v3_terminal_seq: None,
            v3_terminal_hash: None,
            updated_at: updated_at.into(),
        };
        record.validate()?;
        Ok(record)
    }

    /// Validates all record invariants.
    ///
    /// # Errors
    ///
    /// Returns [`MigrationStateError`] on any invariant violation.
    pub fn validate(&self) -> Result<(), MigrationStateError> {
        validate_migration_state(self)
    }

    /// Checks the `archive_manifest_sha256` idempotency lock against `expected_sha256`.
    ///
    /// # Errors
    ///
    /// Returns [`MigrationStateError::InvalidSha256`] or
    /// [`MigrationStateError::ManifestLockMismatch`].
    pub fn verify_manifest_lock(&self, expected_sha256: &str) -> Result<(), MigrationStateError> {
        if !is_valid_sha256_hex(expected_sha256) {
            return Err(MigrationStateError::InvalidSha256 {
                field: "archive_manifest_sha256",
            });
        }
        if self.archive_manifest_sha256 != expected_sha256 {
            return Err(MigrationStateError::ManifestLockMismatch);
        }
        Ok(())
    }

    /// Transitions this record to `next_phase` after validating all state
    /// machine, consistency, and timestamp invariants.
    ///
    /// Entering [`MigrationPhase::Committed`] monotonically advances
    /// `cutover_epoch` by 1 and stamps `cutover_committed_at` (`AUD-40`).
    ///
    /// # Errors
    ///
    /// Returns [`MigrationStateError`] if the transition is rejected; `self` is
    /// left unmodified on error.
    pub fn transition_to(
        &mut self,
        next_phase: MigrationPhase,
        live_cutover: bool,
        updated_at: impl Into<String>,
    ) -> Result<(), MigrationStateError> {
        validate_transition(self, next_phase, live_cutover)?;
        let ts = updated_at.into();
        if !is_valid_rfc3339_timestamp(&ts) {
            return Err(MigrationStateError::InvalidTimestamp {
                field: "updated_at",
                value: ts,
            });
        }
        if next_phase == MigrationPhase::Committed {
            let next_epoch = self
                .cutover_epoch
                .checked_add(1)
                .ok_or(MigrationStateError::EpochOverflow)?;
            self.cutover_epoch = next_epoch;
            self.cutover_committed_at = Some(ts.clone());
        }
        self.phase = next_phase;
        self.updated_at = ts;
        Ok(())
    }

    /// Atomically saves this checkpoint via unique temp file (`create_new(true)`),
    /// `sync_all`, and rename. Rejects symlink/reparse targets and parents.
    ///
    /// # Errors
    ///
    /// Returns [`MigrationStateError`] if validation, serialization, or I/O fails.
    pub fn save_atomic(&self, path: &Path) -> Result<(), MigrationStateError> {
        self.validate()?;
        write_json_atomic(self, path, MIGRATION_STATE_FILENAME)
    }

    /// Loads and validates a migration state JSON file with symlink/reparse,
    /// regular-file, and size-cap checks.
    ///
    /// # Errors
    ///
    /// Returns [`MigrationStateError`] on any safety, parse, or validation error.
    pub fn load(path: &Path) -> Result<Self, MigrationStateError> {
        let raw = read_capped_regular_file(path)?;
        let record: Self = serde_json::from_str(&raw)?;
        record.validate()?;
        Ok(record)
    }
}

impl WorkspaceFenceLock {
    /// Validates all lock invariants.
    ///
    /// # Errors
    ///
    /// Returns [`MigrationStateError`] on any invariant violation.
    pub fn validate(&self) -> Result<(), MigrationStateError> {
        validate_workspace_fence(self)
    }

    /// Atomically saves this fencing lock via unique temp file (`create_new(true)`),
    /// `sync_all`, and rename. Rejects symlink/reparse targets and parents.
    ///
    /// # Errors
    ///
    /// Returns [`MigrationStateError`] if validation, serialization, or I/O fails.
    pub fn save_atomic(&self, path: &Path) -> Result<(), MigrationStateError> {
        self.validate()?;
        write_json_atomic(self, path, WORKSPACE_FENCE_FILENAME)
    }

    /// Loads and validates a workspace fencing lock JSON file with
    /// symlink/reparse, regular-file, and size-cap checks.
    ///
    /// # Errors
    ///
    /// Returns [`MigrationStateError`] on any safety, parse, or validation error.
    pub fn load(path: &Path) -> Result<Self, MigrationStateError> {
        let raw = read_capped_regular_file(path)?;
        let lock: Self = serde_json::from_str(&raw)?;
        lock.validate()?;
        Ok(lock)
    }
}

#[cfg(test)]
#[allow(clippy::unwrap_used, clippy::expect_used, clippy::panic)]
mod tests {
    use super::*;

    const TS1: &str = "2027-01-02T08:00:00Z";
    const TS2: &str = "2027-01-02T08:01:00.250+00:00";

    fn good_hash(ch: char) -> String {
        std::iter::repeat_n(ch, 64).collect()
    }

    fn fresh_dir(label: &str) -> std::path::PathBuf {
        let dir = std::env::temp_dir().join(format!(
            "thefactory-migstate-{label}-{}",
            std::process::id()
        ));
        let _ = fs::remove_dir_all(&dir);
        fs::create_dir_all(&dir).unwrap();
        dir
    }

    #[test]
    fn forward_state_machine_and_committed_is_immutable() {
        let mut rec = MigrationStateRecord::new(
            "inst-mig-1",
            ConsistencyLevel::ApplicationConsistent,
            good_hash('a'),
            TS1,
        )
        .unwrap();
        assert_eq!(rec.phase, MigrationPhase::Inventoried);
        assert_eq!(rec.cutover_epoch, 0);
        assert!(rec.cutover_committed_at.is_none());

        // Skipping phases must fail without mutating state.
        assert!(matches!(
            rec.transition_to(MigrationPhase::Verified, false, TS2),
            Err(MigrationStateError::InvalidTransition { .. })
        ));
        assert_eq!(rec.phase, MigrationPhase::Inventoried);

        rec.transition_to(MigrationPhase::Exported, false, TS1)
            .unwrap();
        rec.transition_to(MigrationPhase::Verified, false, TS1)
            .unwrap();
        rec.transition_to(MigrationPhase::Restoring, false, TS1)
            .unwrap();
        rec.transition_to(MigrationPhase::Reconciling, false, TS1)
            .unwrap();
        rec.transition_to(MigrationPhase::Committed, true, TS2)
            .unwrap();

        assert_eq!(rec.phase, MigrationPhase::Committed);
        assert_eq!(rec.cutover_epoch, 1);
        assert_eq!(rec.cutover_committed_at.as_deref(), Some(TS2));
        assert!(rec.phase.is_terminal());

        for target in [
            MigrationPhase::Inventoried,
            MigrationPhase::Exported,
            MigrationPhase::Verified,
            MigrationPhase::Restoring,
            MigrationPhase::Reconciling,
            MigrationPhase::Committed,
            MigrationPhase::Aborted,
        ] {
            assert!(
                matches!(
                    rec.transition_to(target, false, TS2),
                    Err(MigrationStateError::InvalidTransition { .. })
                ),
                "expected transition out of Committed to {target:?} to fail"
            );
        }
    }

    #[test]
    fn every_pre_commit_phase_can_abort_and_aborted_is_terminal() {
        let pre_commit_paths: &[&[MigrationPhase]] = &[
            &[],
            &[MigrationPhase::Exported],
            &[MigrationPhase::Exported, MigrationPhase::Verified],
            &[
                MigrationPhase::Exported,
                MigrationPhase::Verified,
                MigrationPhase::Restoring,
            ],
            &[
                MigrationPhase::Exported,
                MigrationPhase::Verified,
                MigrationPhase::Restoring,
                MigrationPhase::Reconciling,
            ],
        ];
        for path in pre_commit_paths {
            let mut rec = MigrationStateRecord::new(
                "inst-abort",
                ConsistencyLevel::CrashConsistent,
                good_hash('b'),
                TS1,
            )
            .unwrap();
            for &step in *path {
                rec.transition_to(step, false, TS1).unwrap();
            }
            rec.transition_to(MigrationPhase::Aborted, false, TS2)
                .unwrap();
            assert_eq!(rec.phase, MigrationPhase::Aborted);
            assert!(rec.cutover_committed_at.is_none());
            assert!(rec.phase.is_terminal());
            assert!(rec
                .transition_to(MigrationPhase::Inventoried, false, TS2)
                .is_err());
        }
    }

    #[test]
    fn crash_consistent_rejected_for_live_cutover_and_commit() {
        let mut rec = MigrationStateRecord::new(
            "inst-cc",
            ConsistencyLevel::CrashConsistent,
            good_hash('c'),
            TS1,
        )
        .unwrap();

        assert!(matches!(
            rec.transition_to(MigrationPhase::Exported, true, TS2),
            Err(MigrationStateError::CrashConsistentCutoverForbidden)
        ));

        for step in [
            MigrationPhase::Exported,
            MigrationPhase::Verified,
            MigrationPhase::Restoring,
            MigrationPhase::Reconciling,
        ] {
            rec.transition_to(step, false, TS1).unwrap();
        }
        assert!(matches!(
            rec.transition_to(MigrationPhase::Committed, false, TS2),
            Err(MigrationStateError::CrashConsistentCutoverForbidden)
        ));
        assert_eq!(rec.phase, MigrationPhase::Reconciling);
        assert!(rec.cutover_committed_at.is_none());
    }

    #[test]
    fn validation_enforces_cutover_timestamp_schema_and_manifest_lock() {
        let mut rec = MigrationStateRecord::new(
            "inst-val",
            ConsistencyLevel::ApplicationConsistent,
            good_hash('d'),
            TS1,
        )
        .unwrap();
        rec.verify_manifest_lock(&good_hash('d')).unwrap();
        assert!(matches!(
            rec.verify_manifest_lock(&good_hash('e')),
            Err(MigrationStateError::ManifestLockMismatch)
        ));

        // Premature cutover_committed_at rejected.
        rec.cutover_committed_at = Some(TS2.to_owned());
        assert!(matches!(
            rec.validate(),
            Err(MigrationStateError::PrematureCutoverTimestamp)
        ));

        // Missing cutover_committed_at on Committed rejected.
        rec.phase = MigrationPhase::Committed;
        rec.cutover_committed_at = None;
        assert!(matches!(
            rec.validate(),
            Err(MigrationStateError::MissingCutoverTimestamp)
        ));

        // Invalid terminal hash rejected.
        rec.cutover_committed_at = Some(TS2.to_owned());
        rec.v3_terminal_hash = Some("NOTHEX".to_owned());
        assert!(matches!(
            rec.validate(),
            Err(MigrationStateError::InvalidSha256 {
                field: "v3_terminal_hash"
            })
        ));

        // Invalid timestamp rejected (matches Python datetime.fromisoformat).
        assert!(!is_valid_rfc3339_timestamp("2027-02-29T00:00:00Z"));
        assert!(is_valid_rfc3339_timestamp("2028-02-29T23:59:59Z"));
        assert!(!is_valid_rfc3339_timestamp("2028-02-29T23:59:60Z"));
        assert!(!is_valid_rfc3339_timestamp("2027-01-02T08:00:60Z"));
        assert!(!is_valid_rfc3339_timestamp("0000-02-29T00:00:00Z"));
        assert!(!is_valid_rfc3339_timestamp("0000-01-01T00:00:00Z"));
        assert!(!is_valid_rfc3339_timestamp("2027-02-30T00:00:00Z"));
        assert!(!is_valid_rfc3339_timestamp("2027-01-02t08:00:00Z"));
        assert!(!is_valid_rfc3339_timestamp("2027-01-02T08:00:00z"));
        assert!(!is_valid_rfc3339_timestamp("2027-01-02 08:00:00Z"));
        assert!(!is_valid_rfc3339_timestamp("2027-01-02T08:00:00+25:00"));
        assert!(!is_valid_rfc3339_timestamp("2027-01-02T08:00:00-00:60"));
        assert!(is_valid_rfc3339_timestamp(
            "2027-01-02T08:00:00.12345-07:30"
        ));

        // Committed phase with cutover_epoch == 0 rejected.
        rec.v3_terminal_hash = None;
        rec.cutover_epoch = 0;
        assert!(matches!(
            rec.validate(),
            Err(MigrationStateError::InvalidCommittedEpoch)
        ));
        rec.cutover_epoch = 1;
        rec.validate().unwrap();
    }

    #[test]
    fn opaque_id_rejects_trailing_separators_and_accepts_valid() {
        assert!(is_valid_opaque_id("a"));
        assert!(is_valid_opaque_id("inst-1"));
        assert!(is_valid_opaque_id("ws_2.prod"));
        assert!(is_valid_opaque_id(&"x".repeat(64)));
        assert!(!is_valid_opaque_id(""));
        assert!(!is_valid_opaque_id(&"x".repeat(65)));
        assert!(!is_valid_opaque_id("inst-"));
        assert!(!is_valid_opaque_id("ws_"));
        assert!(!is_valid_opaque_id("inst."));
        assert!(!is_valid_opaque_id("-inst"));

        let bad_rec = MigrationStateRecord::new(
            "inst-",
            ConsistencyLevel::ApplicationConsistent,
            good_hash('a'),
            TS1,
        );
        assert!(matches!(
            bad_rec,
            Err(MigrationStateError::InvalidIdentifier {
                field: "installation_id",
                ..
            })
        ));

        let bad_lock = WorkspaceFenceLock {
            workspace_id: "ws_".to_owned(),
            owner: FenceOwner::V3,
            cutover_epoch: 0,
            acquired_at: TS1.to_owned(),
            archive_manifest_sha256: good_hash('a'),
        };
        assert!(matches!(
            bad_lock.validate(),
            Err(MigrationStateError::InvalidIdentifier {
                field: "workspace_id",
                ..
            })
        ));
    }

    #[test]
    fn explicit_null_rejected_for_optional_fields() {
        let dir = fresh_dir("explicit-null");
        for field in [
            "cutover_committed_at",
            "v3_terminal_seq",
            "v3_terminal_hash",
        ] {
            let path = dir.join(format!("null-{field}.json"));
            let mut obj = serde_json::json!({
                "schema_version": "1.0.0",
                "installation_id": "inst-null",
                "phase": "inventoried",
                "consistency": "application_consistent",
                "archive_manifest_sha256": good_hash('a'),
                "cutover_epoch": 0,
                "updated_at": TS1
            });
            obj.as_object_mut()
                .unwrap()
                .insert(field.to_owned(), serde_json::Value::Null);
            fs::write(&path, obj.to_string()).unwrap();
            assert!(
                matches!(
                    MigrationStateRecord::load(&path),
                    Err(MigrationStateError::Json(_))
                ),
                "expected explicit null on `{field}` to be rejected"
            );
        }
        let _ = fs::remove_dir_all(&dir);
    }

    #[test]
    fn oversized_partial_utf8_returns_file_too_large() {
        let dir = fresh_dir("partial-utf8");
        let path = dir.join("partial-utf8.json");
        let mut bytes = vec![b' '; usize::try_from(MAX_MIGRATION_STATE_FILE_BYTES).unwrap()];
        bytes.push(0xC3); // Lead byte of incomplete UTF-8 sequence at MAX + 1.
        fs::write(&path, bytes).unwrap();
        assert!(matches!(
            MigrationStateRecord::load(&path),
            Err(MigrationStateError::FileTooLarge)
        ));
        let _ = fs::remove_dir_all(&dir);
    }

    #[test]
    fn random_tmp_names_are_unpredictable_and_distinct() {
        let a = format_random_tmp_name("migration-state.json", 0);
        let b = format_random_tmp_name("migration-state.json", 1);
        assert_ne!(a, b);
        assert!(a.starts_with(".migration-state.json."));
        assert!(Path::new(&a)
            .extension()
            .is_some_and(|ext| ext.eq_ignore_ascii_case("tmp")));
        let pid_suffix = format!(".{}.0.tmp", std::process::id());
        assert!(!a.ends_with(&pid_suffix));
    }

    #[test]
    fn save_atomic_and_load_roundtrip_and_reject_invalid_files() {
        let dir = fresh_dir("atomic");
        let path = dir.join(MIGRATION_STATE_FILENAME);
        let mut rec = MigrationStateRecord::new(
            "inst-save",
            ConsistencyLevel::ApplicationConsistent,
            good_hash('f'),
            TS1,
        )
        .unwrap();
        rec.v3_terminal_seq = Some(42);
        rec.v3_terminal_hash = Some(good_hash('1'));
        rec.save_atomic(&path).unwrap();

        let loaded = MigrationStateRecord::load(&path).unwrap();
        assert_eq!(loaded, rec);

        // Directory rejected as non-regular file.
        assert!(matches!(
            MigrationStateRecord::load(&dir),
            Err(MigrationStateError::NotRegularFile(_))
        ));

        // Oversized file rejected.
        let big_path = dir.join("big.json");
        let oversized = vec![b' '; usize::try_from(MAX_MIGRATION_STATE_FILE_BYTES + 1).unwrap()];
        fs::write(&big_path, oversized).unwrap();
        assert!(matches!(
            MigrationStateRecord::load(&big_path),
            Err(MigrationStateError::FileTooLarge)
        ));

        // Unknown field rejected.
        let unknown_path = dir.join("unknown.json");
        let unknown = serde_json::json!({
            "schema_version": "1.0.0",
            "installation_id": "inst-save",
            "phase": "inventoried",
            "consistency": "application_consistent",
            "archive_manifest_sha256": good_hash('f'),
            "cutover_epoch": 0,
            "updated_at": TS1,
            "rogue": true
        });
        fs::write(&unknown_path, unknown.to_string()).unwrap();
        assert!(matches!(
            MigrationStateRecord::load(&unknown_path),
            Err(MigrationStateError::Json(_))
        ));

        let _ = fs::remove_dir_all(&dir);
    }

    #[test]
    fn workspace_fence_lock_blocks_stale_v3_and_old_epochs() {
        let dir = fresh_dir("fence");
        let fence_path = dir.join(WORKSPACE_FENCE_FILENAME);

        let v3_lock = WorkspaceFenceLock {
            workspace_id: "ws-1".to_owned(),
            owner: FenceOwner::V3,
            cutover_epoch: 0,
            acquired_at: TS1.to_owned(),
            archive_manifest_sha256: good_hash('2'),
        };
        check_fence_allows_write(&v3_lock, FenceOwner::V3, 0).unwrap();
        assert!(matches!(
            check_fence_allows_write(&v3_lock, FenceOwner::V4, 0),
            Err(MigrationStateError::FenceOwnerMismatch { .. })
        ));
        assert!(matches!(
            check_fence_allows_write(&v3_lock, FenceOwner::V3, 1),
            Err(MigrationStateError::StaleCutoverEpoch {
                lock_epoch: 0,
                min_epoch: 1
            })
        ));

        let v4_lock = WorkspaceFenceLock {
            workspace_id: "ws-1".to_owned(),
            owner: FenceOwner::V4,
            cutover_epoch: 3,
            acquired_at: TS2.to_owned(),
            archive_manifest_sha256: good_hash('2'),
        };
        v4_lock.save_atomic(&fence_path).unwrap();
        let loaded = WorkspaceFenceLock::load(&fence_path).unwrap();
        assert_eq!(loaded, v4_lock);

        check_fence_allows_write(&loaded, FenceOwner::V4, 3).unwrap();
        assert!(matches!(
            check_fence_allows_write(&loaded, FenceOwner::V3, 0),
            Err(MigrationStateError::FenceOwnerMismatch {
                lock_owner: FenceOwner::V4,
                caller_owner: FenceOwner::V3
            })
        ));
        assert!(matches!(
            check_fence_allows_write(&loaded, FenceOwner::V4, 4),
            Err(MigrationStateError::StaleCutoverEpoch {
                lock_epoch: 3,
                min_epoch: 4
            })
        ));

        let _ = fs::remove_dir_all(&dir);
    }

    #[cfg(windows)]
    #[test]
    fn load_and_save_reject_ntfs_junction_parent() {
        let dir = fresh_dir("junction");
        let real_dir = dir.join("real");
        let link_dir = dir.join("link");
        fs::create_dir_all(&real_dir).unwrap();
        let rec = MigrationStateRecord::new(
            "inst-junc",
            ConsistencyLevel::ApplicationConsistent,
            good_hash('9'),
            TS1,
        )
        .unwrap();
        rec.save_atomic(&real_dir.join(MIGRATION_STATE_FILENAME))
            .unwrap();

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
            MigrationStateRecord::load(&link_dir.join(MIGRATION_STATE_FILENAME)),
            Err(MigrationStateError::SymlinkOrReparsePoint(_))
        ));
        assert!(matches!(
            rec.save_atomic(&link_dir.join("out.json")),
            Err(MigrationStateError::SymlinkOrReparsePoint(_))
        ));

        // Nested junction ancestor (`link\sub\file`) must also be rejected.
        let nested_real = real_dir.join("sub");
        let nested_link = link_dir.join("sub");
        fs::create_dir_all(&nested_real).unwrap();
        rec.save_atomic(&nested_real.join(MIGRATION_STATE_FILENAME))
            .unwrap();
        assert!(matches!(
            MigrationStateRecord::load(&nested_link.join(MIGRATION_STATE_FILENAME)),
            Err(MigrationStateError::SymlinkOrReparsePoint(_))
        ));
        assert!(matches!(
            rec.save_atomic(&nested_link.join("nested-out.json")),
            Err(MigrationStateError::SymlinkOrReparsePoint(_))
        ));
        // Non-existent nested child under junction must be rejected before create_dir_all.
        let uncreated_link = link_dir.join("should-not-exist");
        assert!(matches!(
            rec.save_atomic(&uncreated_link.join("state.json")),
            Err(MigrationStateError::SymlinkOrReparsePoint(_))
        ));
        assert!(!real_dir.join("should-not-exist").exists());

        let fence = WorkspaceFenceLock {
            workspace_id: "ws-junc".to_owned(),
            owner: FenceOwner::V4,
            cutover_epoch: 1,
            acquired_at: TS1.to_owned(),
            archive_manifest_sha256: good_hash('9'),
        };
        fence
            .save_atomic(&nested_real.join(WORKSPACE_FENCE_FILENAME))
            .unwrap();
        assert!(matches!(
            WorkspaceFenceLock::load(&nested_link.join(WORKSPACE_FENCE_FILENAME)),
            Err(MigrationStateError::SymlinkOrReparsePoint(_))
        ));
        assert!(matches!(
            fence.save_atomic(&nested_link.join("fence-out.json")),
            Err(MigrationStateError::SymlinkOrReparsePoint(_))
        ));

        let _ = fs::remove_dir(&link_dir);
        let _ = fs::remove_dir_all(&dir);
    }
}

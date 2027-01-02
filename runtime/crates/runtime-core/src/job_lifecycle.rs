//! Ephemeral job VM lifecycle registry, bounded 4 MiB output truncation, and
//! crash-safe orphan reconciliation (`04.3`, `04.4`).

use std::collections::BTreeMap;
use std::fs::{self, OpenOptions};
use std::io::{Read, Write};
use std::path::Path;
use std::sync::atomic::{AtomicU64, Ordering};

use serde::{Deserialize, Serialize};
use thiserror::Error;

use crate::protocol::is_valid_installation_id;

static REGISTRY_TMP_COUNTER: AtomicU64 = AtomicU64::new(0);

/// Hard per-pipe output cap (4 MiB), matching `sandbox_exec.py:98`.
pub const MAX_JOB_OUTPUT_BYTES: usize = 4 * 1024 * 1024;

/// Truncation marker appended *after* `limit` prefix bytes when job output
/// exceeds `limit`, matching `sandbox_exec.py:100`.
pub const JOB_OUTPUT_TRUNCATION_MARKER: &[u8] = b"\n[sandbox output truncated at 4 MiB]\n";

/// Maximum permitted serialized registry JSON size (4 MiB).
pub const MAX_REGISTRY_FILE_BYTES: u64 = 4 * 1024 * 1024;

/// Canonical registry filename inside a staging root.
pub const JOB_REGISTRY_FILENAME: &str = "job-vm-registry.json";

/// Allowed extensions for orphan job artifact files removed directly under
/// `staging_root`. Deliberately excludes bare `.json` so files like
/// `job-config.json` or `job-descriptor.json` are never deleted.
const ORPHAN_FILE_SUFFIXES: &[&str] = &[".state.json", ".vhdx", ".avhdx"];

/// Lifecycle state of one ephemeral job VM.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum JobVmState {
    Staged,
    Running,
    Collecting,
    Destroyed,
    Orphaned,
}

impl JobVmState {
    /// Returns whether transitioning from `self` to `next` is valid.
    #[must_use]
    pub const fn can_transition_to(self, next: Self) -> bool {
        matches!(
            (self, next),
            (
                Self::Staged,
                Self::Running | Self::Orphaned | Self::Destroyed
            ) | (Self::Running, Self::Collecting | Self::Orphaned)
                | (Self::Collecting, Self::Destroyed | Self::Orphaned)
                | (Self::Orphaned, Self::Destroyed)
        )
    }
}

/// Persisted state record for a single ephemeral job VM.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct JobVmRecord {
    pub job_id: String,
    pub workspace_id: String,
    pub installation_id: String,
    pub state: JobVmState,
    pub staging_dir: String,
    pub updated_unix_ms: u64,
}

/// Summary returned by [`reconcile_orphan_jobs`].
#[derive(Debug, Clone, Default, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OrphanReconciliationReport {
    pub removed_dirs: Vec<String>,
    pub removed_files: Vec<String>,
    pub transitioned_to_destroyed: Vec<String>,
    pub skipped_entries: Vec<String>,
}

/// Errors emitted by job VM lifecycle persistence or orphan reconciliation.
#[derive(Debug, Error)]
pub enum JobLifecycleError {
    #[error("invalid identifier for `{field}`: `{value}`")]
    InvalidIdentifier { field: &'static str, value: String },
    #[error("job `{0}` already exists in registry")]
    DuplicateJob(String),
    #[error("job `{0}` not found in registry")]
    JobNotFound(String),
    #[error("invalid state transition for job `{job_id}`: {from:?} -> {to:?}")]
    InvalidTransition {
        job_id: String,
        from: JobVmState,
        to: JobVmState,
    },
    #[error("registry file exceeds maximum size of {MAX_REGISTRY_FILE_BYTES} bytes")]
    RegistryTooLarge,
    #[error("registry serialization/deserialization failed: {0}")]
    Json(#[from] serde_json::Error),
    #[error("symlink escape blocked at `{0}`")]
    SymlinkEscape(String),
    #[error("containment check failed for `{0}`")]
    ContainmentViolation(String),
    #[error("I/O error: {0}")]
    Io(#[from] std::io::Error),
}

/// Truncates a single job stdout/stderr byte stream to a `limit`-byte prefix,
/// appending [`JOB_OUTPUT_TRUNCATION_MARKER`] when truncation occurs.
///
/// Matches `sandbox_exec.py` parity: truncated output has total length
/// `limit + JOB_OUTPUT_TRUNCATION_MARKER.len()`.
#[must_use]
pub fn truncate_job_stream(bytes: &[u8], limit: usize) -> (Vec<u8>, bool) {
    if bytes.len() <= limit {
        return (bytes.to_vec(), false);
    }
    let kept = bytes.get(..limit).unwrap_or(bytes);
    let mut out = Vec::with_capacity(kept.len() + JOB_OUTPUT_TRUNCATION_MARKER.len());
    out.extend_from_slice(kept);
    out.extend_from_slice(JOB_OUTPUT_TRUNCATION_MARKER);
    (out, true)
}

/// Serializable registry tracking ephemeral job VMs with validated transitions
/// and atomic JSON persistence.
#[derive(Debug, Clone, Default, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct JobVmRegistry {
    jobs: BTreeMap<String, JobVmRecord>,
}

impl JobVmRegistry {
    /// Creates an empty registry.
    #[must_use]
    pub fn new() -> Self {
        Self::default()
    }

    /// Registers a new job VM in the [`JobVmState::Staged`] state.
    ///
    /// # Errors
    ///
    /// Returns [`JobLifecycleError`] if any identifier is invalid or `job_id`
    /// already exists.
    pub fn register_staged(
        &mut self,
        job_id: impl Into<String>,
        workspace_id: impl Into<String>,
        installation_id: impl Into<String>,
        now_unix_ms: u64,
    ) -> Result<JobVmRecord, JobLifecycleError> {
        let job_id = job_id.into();
        let workspace_id = workspace_id.into();
        let installation_id = installation_id.into();

        if !is_valid_installation_id(&job_id) {
            return Err(JobLifecycleError::InvalidIdentifier {
                field: "job_id",
                value: job_id,
            });
        }
        if !is_valid_installation_id(&workspace_id) {
            return Err(JobLifecycleError::InvalidIdentifier {
                field: "workspace_id",
                value: workspace_id,
            });
        }
        if !is_valid_installation_id(&installation_id) {
            return Err(JobLifecycleError::InvalidIdentifier {
                field: "installation_id",
                value: installation_id,
            });
        }
        if self.jobs.contains_key(&job_id) {
            return Err(JobLifecycleError::DuplicateJob(job_id));
        }

        let record = JobVmRecord {
            staging_dir: format!("job-{job_id}"),
            job_id: job_id.clone(),
            workspace_id,
            installation_id,
            state: JobVmState::Staged,
            updated_unix_ms: now_unix_ms,
        };
        self.jobs.insert(job_id, record.clone());
        Ok(record)
    }

    /// Transitions an existing job VM to `next` after validating the state graph.
    ///
    /// # Errors
    ///
    /// Returns [`JobLifecycleError::JobNotFound`] or
    /// [`JobLifecycleError::InvalidTransition`].
    pub fn transition(
        &mut self,
        job_id: &str,
        next: JobVmState,
        now_unix_ms: u64,
    ) -> Result<JobVmRecord, JobLifecycleError> {
        let Some(record) = self.jobs.get_mut(job_id) else {
            return Err(JobLifecycleError::JobNotFound(job_id.to_owned()));
        };
        if !record.state.can_transition_to(next) {
            return Err(JobLifecycleError::InvalidTransition {
                job_id: job_id.to_owned(),
                from: record.state,
                to: next,
            });
        }
        record.state = next;
        record.updated_unix_ms = now_unix_ms;
        Ok(record.clone())
    }

    /// Looks up a job record by `job_id`.
    #[must_use]
    pub fn get(&self, job_id: &str) -> Option<&JobVmRecord> {
        self.jobs.get(job_id)
    }

    /// Returns the number of non-[`JobVmState::Destroyed`] jobs.
    #[must_use]
    pub fn active_count(&self) -> usize {
        self.jobs
            .values()
            .filter(|rec| rec.state != JobVmState::Destroyed)
            .count()
    }

    /// Iterates over all tracked records sorted by `job_id`.
    pub fn records(&self) -> impl Iterator<Item = &JobVmRecord> {
        self.jobs.values()
    }

    /// Persists the registry atomically via unique temp-file creation
    /// (`create_new(true)`), `sync_all`, and rename.
    ///
    /// # Errors
    ///
    /// Returns [`JobLifecycleError`] on serialization or filesystem errors.
    pub fn save_atomic(&self, path: &Path) -> Result<(), JobLifecycleError> {
        let parent = path.parent().unwrap_or_else(|| Path::new("."));
        if !parent.as_os_str().is_empty() {
            fs::create_dir_all(parent)?;
        }
        let json = serde_json::to_vec_pretty(self)?;
        let file_name = path
            .file_name()
            .and_then(|n| n.to_str())
            .unwrap_or(JOB_REGISTRY_FILENAME);
        let seq = REGISTRY_TMP_COUNTER.fetch_add(1, Ordering::Relaxed);
        let tmp_path = parent.join(format!(".{file_name}.{}.{seq}.tmp", std::process::id()));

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
            return Err(JobLifecycleError::Io(err));
        }
        Ok(())
    }

    /// Loads and validates a registry JSON file.
    ///
    /// # Errors
    ///
    /// Returns [`JobLifecycleError`] if the file is not a regular file, is a
    /// symlink/reparse point, is oversized, invalid JSON, or contains invalid
    /// identifiers or tampered `staging_dir`.
    pub fn load(path: &Path) -> Result<Self, JobLifecycleError> {
        let meta = fs::symlink_metadata(path)?;
        if is_reparse_point_or_symlink(&meta) {
            return Err(JobLifecycleError::SymlinkEscape(path.display().to_string()));
        }
        if !meta.is_file() {
            return Err(JobLifecycleError::ContainmentViolation(
                path.display().to_string(),
            ));
        }
        if meta.len() > MAX_REGISTRY_FILE_BYTES {
            return Err(JobLifecycleError::RegistryTooLarge);
        }
        let file = fs::File::open(path)?;
        let mut raw = String::new();
        let mut limited = file.take(MAX_REGISTRY_FILE_BYTES.saturating_add(1));
        limited.read_to_string(&mut raw)?;
        if raw.len() as u64 > MAX_REGISTRY_FILE_BYTES {
            return Err(JobLifecycleError::RegistryTooLarge);
        }
        let registry: Self = serde_json::from_str(&raw)?;
        for (key, rec) in &registry.jobs {
            if key != &rec.job_id || !is_valid_installation_id(&rec.job_id) {
                return Err(JobLifecycleError::InvalidIdentifier {
                    field: "job_id",
                    value: rec.job_id.clone(),
                });
            }
            if !is_valid_installation_id(&rec.workspace_id) {
                return Err(JobLifecycleError::InvalidIdentifier {
                    field: "workspace_id",
                    value: rec.workspace_id.clone(),
                });
            }
            if !is_valid_installation_id(&rec.installation_id) {
                return Err(JobLifecycleError::InvalidIdentifier {
                    field: "installation_id",
                    value: rec.installation_id.clone(),
                });
            }
            let expected_staging_dir = format!("job-{}", rec.job_id);
            if rec.staging_dir != expected_staging_dir {
                return Err(JobLifecycleError::ContainmentViolation(
                    rec.staging_dir.clone(),
                ));
            }
        }
        Ok(registry)
    }

    /// Loads an existing registry file or returns an empty registry if missing.
    ///
    /// # Errors
    ///
    /// Returns [`JobLifecycleError`] for any error other than `NotFound`.
    pub fn load_or_empty(path: &Path) -> Result<Self, JobLifecycleError> {
        match fs::symlink_metadata(path) {
            Ok(_) => Self::load(path),
            Err(err) if err.kind() == std::io::ErrorKind::NotFound => Ok(Self::new()),
            Err(err) => Err(JobLifecycleError::Io(err)),
        }
    }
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

fn is_valid_job_dir_name(name: &str) -> bool {
    let Some(id) = name.strip_prefix("job-") else {
        return false;
    };
    if ORPHAN_FILE_SUFFIXES
        .iter()
        .any(|suffix| id.ends_with(suffix))
        || std::path::Path::new(id)
            .extension()
            .is_some_and(|ext| ext.eq_ignore_ascii_case("json"))
    {
        return false;
    }
    is_valid_installation_id(id)
}

fn is_valid_job_artifact_file_name(name: &str) -> bool {
    let Some(rest) = name.strip_prefix("job-") else {
        return false;
    };
    for suffix in ORPHAN_FILE_SUFFIXES {
        if let Some(id) = rest.strip_suffix(suffix) {
            return is_valid_installation_id(id);
        }
    }
    false
}

fn verify_tree_no_symlinks(dir: &Path, canon_root: &Path) -> Result<(), JobLifecycleError> {
    let meta = fs::symlink_metadata(dir)?;
    if is_reparse_point_or_symlink(&meta) {
        return Err(JobLifecycleError::SymlinkEscape(dir.display().to_string()));
    }
    let canon_dir = fs::canonicalize(dir)?;
    if !canon_dir.starts_with(canon_root) {
        return Err(JobLifecycleError::ContainmentViolation(
            dir.display().to_string(),
        ));
    }
    for entry in fs::read_dir(dir)? {
        let entry = entry?;
        let path = entry.path();
        let entry_meta = fs::symlink_metadata(&path)?;
        if is_reparse_point_or_symlink(&entry_meta) {
            return Err(JobLifecycleError::SymlinkEscape(path.display().to_string()));
        }
        if entry_meta.is_dir() {
            verify_tree_no_symlinks(&path, canon_root)?;
        }
    }
    Ok(())
}

/// Crash-safe reconciliation of orphaned `job-*` staging directories, virtual
/// disks, and state files inside `staging_root`.
///
/// Pre-validates all entries and the registry (if present) for containment and
/// refuses to traverse or delete symlinks/reparse points BEFORE deleting any
/// file or directory. Updates `job-vm-registry.json` by transitioning all
/// non-destroyed jobs through `Orphaned` -> `Destroyed`.
///
/// # Errors
///
/// Returns [`JobLifecycleError`] if `staging_root` or any `job-*` entry is a
/// symlink, escapes containment, or fails filesystem cleanup.
pub fn reconcile_orphan_jobs(
    staging_root: &Path,
) -> Result<OrphanReconciliationReport, JobLifecycleError> {
    reconcile_orphan_jobs_with_registry_probe(staging_root, |path| fs::symlink_metadata(path))
}

fn reconcile_orphan_jobs_with_registry_probe(
    staging_root: &Path,
    probe_registry_metadata: impl FnOnce(&Path) -> std::io::Result<fs::Metadata>,
) -> Result<OrphanReconciliationReport, JobLifecycleError> {
    let mut report = OrphanReconciliationReport::default();
    let root_meta = match fs::symlink_metadata(staging_root) {
        Ok(m) => m,
        Err(err) if err.kind() == std::io::ErrorKind::NotFound => return Ok(report),
        Err(err) => return Err(JobLifecycleError::Io(err)),
    };
    if is_reparse_point_or_symlink(&root_meta) {
        return Err(JobLifecycleError::SymlinkEscape(
            staging_root.display().to_string(),
        ));
    }
    if !root_meta.is_dir() {
        return Err(JobLifecycleError::ContainmentViolation(
            staging_root.display().to_string(),
        ));
    }

    let canon_root = fs::canonicalize(staging_root)?;
    let mut entries = Vec::new();
    for entry in fs::read_dir(staging_root)? {
        entries.push(entry?);
    }
    entries.sort_by_key(std::fs::DirEntry::file_name);

    // Phase 1: validate ALL entries (and registry) BEFORE deleting anything.
    let mut dirs_to_remove: Vec<(String, std::path::PathBuf)> = Vec::new();
    let mut files_to_remove: Vec<(String, std::path::PathBuf)> = Vec::new();
    for entry in entries {
        let name_os = entry.file_name();
        let Some(name) = name_os.to_str() else {
            report
                .skipped_entries
                .push(name_os.to_string_lossy().into_owned());
            continue;
        };
        if name == JOB_REGISTRY_FILENAME {
            continue;
        }
        let path = entry.path();
        let meta = fs::symlink_metadata(&path)?;
        let is_link = is_reparse_point_or_symlink(&meta);

        if meta.is_dir() || (is_link && is_valid_job_dir_name(name)) {
            if !is_valid_job_dir_name(name) {
                report.skipped_entries.push(name.to_owned());
                continue;
            }
            if is_link {
                return Err(JobLifecycleError::SymlinkEscape(path.display().to_string()));
            }
            verify_tree_no_symlinks(&path, &canon_root)?;
            dirs_to_remove.push((name.to_owned(), path));
        } else if is_valid_job_artifact_file_name(name) {
            if is_link {
                return Err(JobLifecycleError::SymlinkEscape(path.display().to_string()));
            }
            let canon_file = fs::canonicalize(&path)?;
            if !canon_file.starts_with(&canon_root) {
                return Err(JobLifecycleError::ContainmentViolation(
                    path.display().to_string(),
                ));
            }
            if meta.is_file() {
                files_to_remove.push((name.to_owned(), path));
            } else {
                report.skipped_entries.push(name.to_owned());
            }
        } else {
            report.skipped_entries.push(name.to_owned());
        }
    }

    let registry_path = staging_root.join(JOB_REGISTRY_FILENAME);
    let loaded_registry = match probe_registry_metadata(&registry_path) {
        Ok(_) => Some(JobVmRegistry::load(&registry_path)?),
        Err(err) if err.kind() == std::io::ErrorKind::NotFound => None,
        Err(err) => return Err(JobLifecycleError::Io(err)),
    };

    // Phase 2: all validation passed; perform deletions and registry update.
    for (name, path) in dirs_to_remove {
        fs::remove_dir_all(&path)?;
        report.removed_dirs.push(name);
    }
    for (name, path) in files_to_remove {
        fs::remove_file(&path)?;
        report.removed_files.push(name);
    }

    if let Some(mut registry) = loaded_registry {
        let active_ids: Vec<(String, JobVmState)> = registry
            .records()
            .filter(|rec| rec.state != JobVmState::Destroyed)
            .map(|rec| (rec.job_id.clone(), rec.state))
            .collect();
        let now_ms = std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .map_or(0, |d| u64::try_from(d.as_millis()).unwrap_or(u64::MAX));
        for (job_id, state) in active_ids {
            if state != JobVmState::Orphaned {
                registry.transition(&job_id, JobVmState::Orphaned, now_ms)?;
            }
            registry.transition(&job_id, JobVmState::Destroyed, now_ms)?;
            report.transitioned_to_destroyed.push(job_id);
        }
        registry.save_atomic(&registry_path)?;
    }

    Ok(report)
}

#[cfg(test)]
#[allow(clippy::unwrap_used, clippy::expect_used, clippy::panic)]
mod tests {
    use super::*;

    fn fresh_dir(label: &str) -> std::path::PathBuf {
        let dir =
            std::env::temp_dir().join(format!("thefactory-life-{label}-{}", std::process::id()));
        let _ = fs::remove_dir_all(&dir);
        fs::create_dir_all(&dir).unwrap();
        dir
    }

    #[test]
    fn truncate_job_stream_matches_4mib_marker_contract() {
        let (small, truncated) = truncate_job_stream(b"hello", MAX_JOB_OUTPUT_BYTES);
        assert_eq!(small, b"hello");
        assert!(!truncated);

        let exact = vec![b'x'; MAX_JOB_OUTPUT_BYTES];
        let (same, truncated_exact) = truncate_job_stream(&exact, MAX_JOB_OUTPUT_BYTES);
        assert_eq!(same.len(), MAX_JOB_OUTPUT_BYTES);
        assert!(!truncated_exact);

        let over = vec![b'y'; MAX_JOB_OUTPUT_BYTES + 123];
        let (cut, truncated_over) = truncate_job_stream(&over, MAX_JOB_OUTPUT_BYTES);
        assert!(truncated_over);
        assert_eq!(
            cut.len(),
            MAX_JOB_OUTPUT_BYTES + JOB_OUTPUT_TRUNCATION_MARKER.len()
        );
        assert!(cut.ends_with(JOB_OUTPUT_TRUNCATION_MARKER));
    }

    #[test]
    fn registry_enforces_state_transitions_and_atomic_persistence() {
        let mut reg = JobVmRegistry::new();
        reg.register_staged("j1", "ws1", "inst1", 10).unwrap();
        assert_eq!(reg.active_count(), 1);
        assert!(reg.transition("j1", JobVmState::Collecting, 11).is_err());
        reg.transition("j1", JobVmState::Running, 20).unwrap();
        assert!(reg.transition("j1", JobVmState::Destroyed, 21).is_err());
        reg.transition("j1", JobVmState::Collecting, 30).unwrap();
        reg.transition("j1", JobVmState::Destroyed, 40).unwrap();
        assert_eq!(reg.active_count(), 0);
        assert!(reg.transition("j1", JobVmState::Running, 50).is_err());

        reg.register_staged("j2", "ws1", "inst1", 60).unwrap();
        reg.transition("j2", JobVmState::Orphaned, 70).unwrap();

        let dir = fresh_dir("reg");
        let path = dir.join(JOB_REGISTRY_FILENAME);
        reg.save_atomic(&path).unwrap();
        let loaded = JobVmRegistry::load(&path).unwrap();
        assert_eq!(loaded, reg);
        let _ = fs::remove_dir_all(&dir);
    }

    #[test]
    fn reconcile_orphan_jobs_cleans_job_artifacts_and_preserves_unrelated_files() {
        let dir = fresh_dir("reconcile");
        let job_dir = dir.join("job-alpha-1");
        fs::create_dir_all(job_dir.join("nested")).unwrap();
        fs::write(job_dir.join("nested/disk.vhdx"), b"orphan").unwrap();
        fs::write(dir.join("job-beta-2.vhdx"), b"disk").unwrap();
        fs::write(dir.join("job-gamma-3.state.json"), b"{}").unwrap();
        fs::write(dir.join("keep-me.txt"), b"important").unwrap();
        fs::create_dir_all(dir.join("other-dir")).unwrap();

        let mut reg = JobVmRegistry::new();
        reg.register_staged("alpha-1", "ws1", "inst1", 10).unwrap();
        reg.transition("alpha-1", JobVmState::Running, 20).unwrap();
        reg.save_atomic(&dir.join(JOB_REGISTRY_FILENAME)).unwrap();

        let report = reconcile_orphan_jobs(&dir).unwrap();
        assert_eq!(report.removed_dirs, vec!["job-alpha-1"]);
        assert!(report.removed_files.contains(&"job-beta-2.vhdx".to_owned()));
        assert!(report
            .removed_files
            .contains(&"job-gamma-3.state.json".to_owned()));
        assert_eq!(report.transitioned_to_destroyed, vec!["alpha-1"]);
        assert!(report.skipped_entries.contains(&"keep-me.txt".to_owned()));
        assert!(report.skipped_entries.contains(&"other-dir".to_owned()));
        assert!(dir.join("keep-me.txt").exists());
        assert!(dir.join("other-dir").exists());
        assert!(!job_dir.exists());

        let reloaded = JobVmRegistry::load(&dir.join(JOB_REGISTRY_FILENAME)).unwrap();
        assert_eq!(
            reloaded.get("alpha-1").unwrap().state,
            JobVmState::Destroyed
        );
        let _ = fs::remove_dir_all(&dir);
    }

    #[test]
    fn reconcile_preserves_job_config_json_and_non_matching_dirs_and_is_atomic_on_error() {
        let dir = fresh_dir("reconcile-atomic");
        fs::create_dir_all(dir.join("job-a")).unwrap();
        fs::create_dir_all(dir.join("job-foo.vhdx")).unwrap();
        fs::write(dir.join("job-config.json"), b"{}").unwrap();
        // Put invalid registry JSON so pre-validation fails BEFORE deleting `job-a`.
        fs::write(dir.join(JOB_REGISTRY_FILENAME), b"{bad json").unwrap();

        assert!(reconcile_orphan_jobs(&dir).is_err());
        assert!(
            dir.join("job-a").exists(),
            "atomic pre-validation must preserve job-a when registry validation fails"
        );
        assert!(dir.join("job-config.json").exists());
        assert!(dir.join("job-foo.vhdx").exists());

        // Fix registry and verify job-config.json and dir job-foo.vhdx are still preserved.
        fs::remove_file(dir.join(JOB_REGISTRY_FILENAME)).unwrap();
        let report = reconcile_orphan_jobs(&dir).unwrap();
        assert_eq!(report.removed_dirs, vec!["job-a"]);
        assert!(dir.join("job-config.json").exists());
        assert!(dir.join("job-foo.vhdx").exists());
        assert!(report
            .skipped_entries
            .contains(&"job-config.json".to_owned()));
        assert!(report.skipped_entries.contains(&"job-foo.vhdx".to_owned()));
        let _ = fs::remove_dir_all(&dir);
    }

    #[test]
    fn load_rejects_tampered_staging_dir_and_directory_path() {
        let dir = fresh_dir("load-validate");
        assert!(matches!(
            JobVmRegistry::load(&dir),
            Err(JobLifecycleError::ContainmentViolation(_))
        ));

        let tampered_path = dir.join(JOB_REGISTRY_FILENAME);
        let tampered = serde_json::json!({
            "jobs": {
                "j1": {
                    "job_id": "j1",
                    "workspace_id": "ws1",
                    "installation_id": "inst1",
                    "state": "staged",
                    "staging_dir": "../../etc",
                    "updated_unix_ms": 1
                }
            }
        });
        fs::write(&tampered_path, tampered.to_string()).unwrap();
        assert!(matches!(
            JobVmRegistry::load(&tampered_path),
            Err(JobLifecycleError::ContainmentViolation(_))
        ));
        let _ = fs::remove_dir_all(&dir);
    }

    #[test]
    fn concurrent_save_atomic_succeeds_without_temp_collision() {
        let dir = fresh_dir("concurrent-save");
        let path = dir.join(JOB_REGISTRY_FILENAME);
        let mut reg1 = JobVmRegistry::new();
        reg1.register_staged("j1", "ws1", "inst1", 10).unwrap();
        let mut reg2 = JobVmRegistry::new();
        reg2.register_staged("j2", "ws1", "inst1", 20).unwrap();

        let p1 = path.clone();
        let p2 = path.clone();
        let t1 = std::thread::spawn(move || {
            for _ in 0..10 {
                let _ = reg1.save_atomic(&p1);
            }
        });
        let t2 = std::thread::spawn(move || {
            for _ in 0..10 {
                let _ = reg2.save_atomic(&p2);
            }
        });
        t1.join().unwrap();
        t2.join().unwrap();
        assert!(JobVmRegistry::load(&path).is_ok());
        let _ = fs::remove_dir_all(&dir);
    }

    #[test]
    fn reconcile_aborts_before_deleting_on_non_not_found_registry_metadata_error() {
        let dir = fresh_dir("reconcile-meta-err");
        let job_dir = dir.join("job-a");
        let artifact = dir.join("job-beta.vhdx");
        let registry_path = dir.join(JOB_REGISTRY_FILENAME);
        fs::create_dir_all(&job_dir).unwrap();
        fs::write(&artifact, b"disk").unwrap();

        let mut reg = JobVmRegistry::new();
        reg.register_staged("a", "ws1", "inst1", 10).unwrap();
        reg.save_atomic(&registry_path).unwrap();

        let err = reconcile_orphan_jobs_with_registry_probe(&dir, |_| {
            Err(std::io::Error::from(std::io::ErrorKind::PermissionDenied))
        })
        .unwrap_err();
        assert!(
            matches!(err, JobLifecycleError::Io(ref io_err) if io_err.kind() == std::io::ErrorKind::PermissionDenied),
            "expected Io(PermissionDenied), got {err:?}"
        );
        assert!(
            job_dir.exists(),
            "Phase 1 metadata error must abort before deleting job-a"
        );
        assert!(
            artifact.exists(),
            "Phase 1 metadata error must abort before deleting job-beta.vhdx"
        );
        let reloaded = JobVmRegistry::load(&registry_path).unwrap();
        assert_eq!(reloaded.get("a").unwrap().state, JobVmState::Staged);

        fs::remove_file(&registry_path).unwrap();
        let report = reconcile_orphan_jobs_with_registry_probe(&dir, |_| {
            Err(std::io::Error::from(std::io::ErrorKind::NotFound))
        })
        .unwrap();
        assert_eq!(report.removed_dirs, vec!["job-a"]);
        assert_eq!(report.removed_files, vec!["job-beta.vhdx"]);
        assert_eq!(report.transitioned_to_destroyed, Vec::<String>::new());
        assert!(!registry_path.exists());
        let _ = fs::remove_dir_all(&dir);
    }
}

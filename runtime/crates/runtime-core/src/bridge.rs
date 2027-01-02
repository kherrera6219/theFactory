//! Typed host <-> Trusted VM bridge validators (`GAP-22`):
//! 1. Git bare-hub bundle sync (`factory/*` branch allowlist, SHA-256, safe path)
//! 2. VS Code / output snapshot export (approved staging root only)
//! 3. Host Ollama loopback proxy (`127.0.0.1:11434` only, path allowlist, no redirects)

use serde::{Deserialize, Serialize};
use thiserror::Error;

use crate::protocol::is_valid_sha256_hex;

/// Required branch namespace for Git bare-hub bundle synchronization.
pub const GIT_BRANCH_ALLOW_PREFIX: &str = "factory/";
/// Exact allowed origin for the host Ollama loopback proxy.
pub const OLLAMA_LOOPBACK_ORIGIN: &str = "http://127.0.0.1:11434";
/// Allowlisted HTTP paths on the host Ollama loopback proxy.
pub const OLLAMA_ALLOWED_PATHS: &[&str] =
    &["/api/chat", "/api/generate", "/api/tags", "/api/embeddings"];

/// Request to sync a signed Git bundle over the bare-hub bridge.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GitBundleSyncRequest {
    pub branch: String,
    pub bundle_rel_path: String,
    pub bundle_sha256: String,
}

/// Request to export a snapshot artifact into an approved host staging root.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SnapshotExportRequest {
    pub staging_root: String,
    pub export_path: String,
    pub artifact_sha256: Option<String>,
}

/// Security policy controlling the host Ollama loopback proxy.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OllamaProxyPolicy {
    pub local_only_llm_enforced: bool,
}

/// Request routed through the host Ollama loopback proxy.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OllamaProxyRequest {
    pub target_url: String,
    pub method: String,
    pub follow_redirects: bool,
}

/// Errors emitted by bridge policy validators.
#[derive(Debug, Error, PartialEq, Eq)]
pub enum BridgeError {
    #[error("branch `{0}` is not under required `factory/*` allowlist or is malformed")]
    InvalidBranch(String),
    #[error("invalid SHA-256 digest")]
    InvalidSha256,
    #[error("invalid or unsafe path `{0}`")]
    InvalidPath(String),
    #[error("export path `{path}` escapes approved staging root `{root}`")]
    OutsideStagingRoot { path: String, root: String },
    #[error("Ollama proxy target `{0}` is not strict loopback `http://127.0.0.1:11434`")]
    NonLoopbackOllamaTarget(String),
    #[error("Ollama proxy path `{0}` is not allowlisted")]
    DisallowedOllamaPath(String),
    #[error("Ollama proxy HTTP method `{0}` is not permitted")]
    DisallowedOllamaMethod(String),
    #[error("HTTP redirects are forbidden on the Ollama loopback proxy")]
    RedirectRejected,
}

fn has_traversal_or_control(raw: &str) -> bool {
    raw.is_empty()
        || raw.contains('\0')
        || raw.chars().any(char::is_control)
        || raw.split(['/', '\\']).any(|seg| seg == "..")
}

fn is_windows_drive_absolute(raw: &str) -> bool {
    let bytes = raw.as_bytes();
    bytes.first().is_some_and(u8::is_ascii_alphabetic)
        && bytes.get(1) == Some(&b':')
        && bytes.get(2).is_some_and(|b| *b == b'\\' || *b == b'/')
}

fn is_valid_factory_branch(branch: &str) -> bool {
    let Some(suffix) = branch.strip_prefix(GIT_BRANCH_ALLOW_PREFIX) else {
        return false;
    };
    if suffix.is_empty()
        || suffix.starts_with('/')
        || suffix.ends_with('/')
        || branch.contains("..")
        || branch.contains("//")
        || branch.contains("@{")
    {
        return false;
    }
    for seg in suffix.split('/') {
        if seg.is_empty()
            || seg.starts_with('.')
            || seg.ends_with('.')
            || std::path::Path::new(seg)
                .extension()
                .is_some_and(|ext| ext.eq_ignore_ascii_case("lock"))
        {
            return false;
        }
    }
    branch
        .chars()
        .all(|c| c.is_ascii_alphanumeric() || matches!(c, '/' | '-' | '_' | '.'))
}

fn has_unsafe_windows_segment(raw: &str) -> bool {
    raw.split(['/', '\\'])
        .filter(|seg| !seg.is_empty())
        .any(|seg| seg.ends_with('.') || seg.ends_with(' '))
}

/// Validates a Git bare-hub bundle synchronization request (`GAP-22`).
///
/// # Errors
///
/// Returns [`BridgeError`] if the branch is outside `factory/*`, the SHA-256
/// digest is invalid, or `bundle_rel_path` attempts traversal or absolute access.
pub fn validate_git_bundle_sync(req: &GitBundleSyncRequest) -> Result<(), BridgeError> {
    if !is_valid_factory_branch(&req.branch) {
        return Err(BridgeError::InvalidBranch(req.branch.clone()));
    }
    if !is_valid_sha256_hex(&req.bundle_sha256) {
        return Err(BridgeError::InvalidSha256);
    }
    let path = &req.bundle_rel_path;
    if has_traversal_or_control(path)
        || path.starts_with('/')
        || path.starts_with('\\')
        || path.starts_with("//")
        || is_windows_drive_absolute(path)
        || path.contains(':')
    {
        return Err(BridgeError::InvalidPath(path.clone()));
    }
    Ok(())
}

fn normalize_windows_sep_lower(raw: &str) -> String {
    raw.replace('/', "\\")
        .trim_end_matches('\\')
        .to_ascii_lowercase()
}

/// Validates a VS Code / output snapshot export path against an approved
/// Windows staging root (`GAP-22`).
///
/// # Errors
///
/// Returns [`BridgeError`] if either path contains POSIX/UNC/`..`/null bytes,
/// escapes `staging_root`, or carries an invalid optional SHA-256 digest.
pub fn validate_snapshot_export(req: &SnapshotExportRequest) -> Result<(), BridgeError> {
    if has_traversal_or_control(&req.staging_root)
        || req.staging_root.starts_with("\\\\")
        || req.staging_root.starts_with("//")
        || req.staging_root.starts_with('/')
        || !is_windows_drive_absolute(&req.staging_root)
    {
        return Err(BridgeError::InvalidPath(req.staging_root.clone()));
    }

    let export = &req.export_path;
    if has_traversal_or_control(export)
        || export.starts_with("\\\\")
        || export.starts_with("//")
        || export.starts_with('/')
        || has_unsafe_windows_segment(export)
    {
        return Err(BridgeError::InvalidPath(export.clone()));
    }

    if is_windows_drive_absolute(export) {
        if export.get(2..).is_some_and(|rest| rest.contains(':')) {
            return Err(BridgeError::InvalidPath(export.clone()));
        }
        let root_norm = normalize_windows_sep_lower(&req.staging_root);
        let export_norm = normalize_windows_sep_lower(export);
        let inside = export_norm == root_norm
            || export_norm
                .strip_prefix(&root_norm)
                .is_some_and(|rest| rest.starts_with('\\'));
        if !inside {
            return Err(BridgeError::OutsideStagingRoot {
                path: export.clone(),
                root: req.staging_root.clone(),
            });
        }
        if let (Ok(canon_root), Ok(canon_export)) = (
            std::fs::canonicalize(&req.staging_root),
            std::fs::canonicalize(export),
        ) {
            if !canon_export.starts_with(&canon_root) {
                return Err(BridgeError::OutsideStagingRoot {
                    path: export.clone(),
                    root: req.staging_root.clone(),
                });
            }
        }
    } else if export.contains(':') || export.starts_with('\\') {
        return Err(BridgeError::InvalidPath(export.clone()));
    }

    if let Some(digest) = &req.artifact_sha256 {
        if !is_valid_sha256_hex(digest) {
            return Err(BridgeError::InvalidSha256);
        }
    }
    Ok(())
}

/// Validates a host Ollama loopback proxy request against `127.0.0.1:11434`,
/// endpoint allowlist, HTTP method, and redirect prohibition (`GAP-22`).
///
/// # Errors
///
/// Returns [`BridgeError`] if the request targets a non-loopback origin, uses a
/// disallowed path or method, or enables redirects.
pub fn validate_ollama_proxy_request(
    req: &OllamaProxyRequest,
    policy: OllamaProxyPolicy,
) -> Result<(), BridgeError> {
    if policy.local_only_llm_enforced && req.follow_redirects {
        return Err(BridgeError::RedirectRejected);
    }
    if req.follow_redirects {
        return Err(BridgeError::RedirectRejected);
    }

    let Some(path) = req.target_url.strip_prefix(OLLAMA_LOOPBACK_ORIGIN) else {
        return Err(BridgeError::NonLoopbackOllamaTarget(req.target_url.clone()));
    };
    if !path.is_empty() && !path.starts_with('/') {
        return Err(BridgeError::NonLoopbackOllamaTarget(req.target_url.clone()));
    }
    if !OLLAMA_ALLOWED_PATHS.contains(&path) {
        return Err(BridgeError::DisallowedOllamaPath(path.to_owned()));
    }

    let method = req.method.to_ascii_uppercase();
    let method_ok = match path {
        "/api/tags" => method == "GET",
        "/api/chat" | "/api/generate" | "/api/embeddings" => method == "POST",
        _ => false,
    };
    if !method_ok {
        return Err(BridgeError::DisallowedOllamaMethod(req.method.clone()));
    }
    Ok(())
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
    fn git_bundle_sync_enforces_factory_branch_sha_and_relative_path() {
        let ok = GitBundleSyncRequest {
            branch: "factory/phase-03-run-1".to_owned(),
            bundle_rel_path: "bundles/run-1.bundle".to_owned(),
            bundle_sha256: "a".repeat(64),
        };
        assert!(validate_git_bundle_sync(&ok).is_ok());

        for bad_branch in [
            "main",
            "factory/",
            "factory/../main",
            "factory/a.lock",
            "factory/a.lock/foo",
            "factory/.hidden",
            "factory/foo.",
        ] {
            let mut r = ok.clone();
            r.branch = bad_branch.to_owned();
            assert!(matches!(
                validate_git_bundle_sync(&r),
                Err(BridgeError::InvalidBranch(_))
            ));
        }
        for bad_path in ["../evil.bundle", "/abs/path", "C:\\abs\\path", "a\0b"] {
            let mut r = ok.clone();
            r.bundle_rel_path = bad_path.to_owned();
            assert!(matches!(
                validate_git_bundle_sync(&r),
                Err(BridgeError::InvalidPath(_))
            ));
        }
        let mut bad_sha = ok;
        bad_sha.bundle_sha256 = "not-hex".to_owned();
        assert_eq!(
            validate_git_bundle_sync(&bad_sha),
            Err(BridgeError::InvalidSha256)
        );
    }

    #[test]
    fn snapshot_export_confines_paths_to_staging_root() {
        let ok_abs = SnapshotExportRequest {
            staging_root: r"C:\theFactory\staging".to_owned(),
            export_path: r"C:\theFactory\staging\job-1\out.tar".to_owned(),
            artifact_sha256: Some("b".repeat(64)),
        };
        assert!(validate_snapshot_export(&ok_abs).is_ok());

        let ok_rel = SnapshotExportRequest {
            staging_root: r"C:\theFactory\staging".to_owned(),
            export_path: r"job-1\out.tar".to_owned(),
            artifact_sha256: None,
        };
        assert!(validate_snapshot_export(&ok_rel).is_ok());

        let escape_prefix = SnapshotExportRequest {
            staging_root: r"C:\theFactory\staging".to_owned(),
            export_path: r"C:\theFactory\staging2\out.tar".to_owned(),
            artifact_sha256: None,
        };
        assert!(matches!(
            validate_snapshot_export(&escape_prefix),
            Err(BridgeError::OutsideStagingRoot { .. })
        ));

        for bad in [
            "/var/tmp/out.tar",
            r"\\server\share\out.tar",
            r"C:\theFactory\staging\..\secrets",
            r"C:\theFactory\staging\out.tar:ads",
            r"C:\theFactory\staging\out.tar.",
            r"C:\theFactory\staging\out.tar ",
        ] {
            let r = SnapshotExportRequest {
                staging_root: r"C:\theFactory\staging".to_owned(),
                export_path: bad.to_owned(),
                artifact_sha256: None,
            };
            assert!(matches!(
                validate_snapshot_export(&r),
                Err(BridgeError::InvalidPath(_))
            ));
        }
    }

    #[test]
    fn ollama_proxy_enforces_loopback_allowlist_and_blocks_redirects() {
        let policy = OllamaProxyPolicy {
            local_only_llm_enforced: true,
        };
        let ok = OllamaProxyRequest {
            target_url: "http://127.0.0.1:11434/api/chat".to_owned(),
            method: "POST".to_owned(),
            follow_redirects: false,
        };
        assert!(validate_ollama_proxy_request(&ok, policy).is_ok());

        let ok_tags = OllamaProxyRequest {
            target_url: "http://127.0.0.1:11434/api/tags".to_owned(),
            method: "GET".to_owned(),
            follow_redirects: false,
        };
        assert!(validate_ollama_proxy_request(&ok_tags, policy).is_ok());

        let redir = OllamaProxyRequest {
            follow_redirects: true,
            ..ok.clone()
        };
        assert_eq!(
            validate_ollama_proxy_request(&redir, policy),
            Err(BridgeError::RedirectRejected)
        );

        for non_loop in [
            "https://api.openai.com/api/chat",
            "http://localhost:11434/api/chat",
            "http://127.0.0.1:8080/api/chat",
            "http://127.0.0.1:11434.evil.com/api/chat",
        ] {
            let bad = OllamaProxyRequest {
                target_url: non_loop.to_owned(),
                ..ok.clone()
            };
            assert!(matches!(
                validate_ollama_proxy_request(&bad, policy),
                Err(BridgeError::NonLoopbackOllamaTarget(_))
            ));
        }

        let bad_path = OllamaProxyRequest {
            target_url: "http://127.0.0.1:11434/api/pull".to_owned(),
            ..ok
        };
        assert!(matches!(
            validate_ollama_proxy_request(&bad_path, policy),
            Err(BridgeError::DisallowedOllamaPath(_))
        ));
    }
}

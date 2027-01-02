//! Versioned IPC protocol DTOs, framing, and `SemVer` negotiation matching
//! `contracts/runtime/v1/runtime-ipc.schema.json`.

use std::io::{self, Read, Write};

use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use thiserror::Error;

/// Current supported major protocol version.
pub const PROTOCOL_MAJOR: u32 = 1;
/// Current supported minor protocol version.
pub const PROTOCOL_MINOR: u32 = 0;
/// Declared supported protocol version strings.
pub const SUPPORTED_VERSIONS: &[&str] = &["1.0"];
/// Maximum allowed IPC frame payload size in bytes (1 MiB).
pub const MAX_FRAME_BYTES: usize = 1_048_576;
/// Prefix for per-installation Windows named pipes.
pub const PIPE_PREFIX: &str = r"\\.\pipe\thefactory-runtime-";

/// Minimum permitted `deadline_ms` value from schema.
pub const MIN_DEADLINE_MS: u64 = 100;
/// Maximum permitted `deadline_ms` value from schema.
pub const MAX_DEADLINE_MS: u64 = 600_000;
/// Minimum permitted `drain_timeout_ms` value from schema.
pub const MIN_DRAIN_TIMEOUT_MS: u64 = 1_000;
/// Maximum permitted `drain_timeout_ms` value from schema.
pub const MAX_DRAIN_TIMEOUT_MS: u64 = 30_000;

/// Negotiated protocol version tuple.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ProtocolVersion {
    pub major: u32,
    pub minor: u32,
}

impl ProtocolVersion {
    /// Current contract protocol version (`1.0`).
    #[must_use]
    pub const fn current() -> Self {
        Self {
            major: PROTOCOL_MAJOR,
            minor: PROTOCOL_MINOR,
        }
    }
}

/// Supported runtime IPC verbs.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Verb {
    Probe,
    Install,
    Start,
    Status,
    Stop,
    Repair,
    Remove,
    Cancel,
}

/// Deployment topology profile managed by the local runtime.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
pub enum TopologyProfile {
    #[serde(rename = "company-lite")]
    CompanyLite,
    #[serde(rename = "full-6db")]
    Full6db,
}

/// Observed lifecycle state of the local runtime.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum RuntimeState {
    Uninstalled,
    Stopped,
    Probing,
    Starting,
    Running,
    Degraded,
    Stopping,
    Repairing,
    Error,
}

/// Outcome classification of a runtime IPC response frame.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum ResponseStatus {
    Ok,
    Progress,
    Error,
    RejectedVersion,
}

/// Stable machine-readable error codes returned by the runtime service.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum ErrorCode {
    None,
    UnsupportedProtocolVersion,
    InvalidRequest,
    PayloadTooLarge,
    UnauthorizedCaller,
    OwnershipLockConflict,
    StaleFencingEpoch,
    VirtualizationDisabled,
    PolicyDenied,
    InstallationMismatch,
    PortConflict,
    DiskExhausted,
    DigestMismatch,
    RetryBudgetExhausted,
    InternalError,
}

impl ErrorCode {
    /// Returns whether callers should treat this error as retryable.
    ///
    /// Non-retryable fail-fast conditions always return `false`.
    #[must_use]
    pub const fn is_retryable(self) -> bool {
        matches!(
            self,
            Self::OwnershipLockConflict
                | Self::PortConflict
                | Self::DiskExhausted
                | Self::InternalError
        )
    }
}

/// Scoped subsystem target for the `repair` verb.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum RepairTarget {
    Lock,
    Endpoints,
    Health,
    ServiceState,
}

/// Incremental progress update emitted while a long-running verb executes.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ProgressUpdate {
    pub step: String,
    pub fraction: f64,
    pub detail: String,
}

/// Host TCP port range reserved/excluded by the OS (e.g. Hyper-V/WinNAT).
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExcludedPortRange {
    pub start: u16,
    pub end: u16,
}

/// Loopback service endpoints exposed by a running local runtime.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RuntimeEndpoints {
    pub api_gateway_url: String,
    pub orchestrator_url: String,
    pub protocol_bus_url: String,
    pub embedded_ui_url: String,
    pub live_preview_ephemeral_base: String,
}

/// Host capability and port-availability probe snapshot.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ProbeSnapshot {
    pub os_caption: String,
    pub arch: String,
    pub is_admin: bool,
    pub whpx_available: bool,
    pub hcs_status: String,
    pub hyperv_wmi_status: String,
    pub recommended_backend: String,
    pub free_ram_mb: f64,
    pub free_disk_gb: f64,
    pub port_conflicts: Vec<u16>,
    pub excluded_port_ranges: Vec<ExcludedPortRange>,
}

/// Empty payload for the `probe` verb.
#[derive(Debug, Clone, Copy, Default, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ProbePayload {}

/// Empty payload for the `status` verb.
#[derive(Debug, Clone, Copy, Default, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct StatusPayload {}

/// Payload for the `install` verb.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct InstallPayload {
    pub manifest_sha256: String,
    pub topology_profile: TopologyProfile,
}

fn deserialize_non_null_option_string<'de, D>(deserializer: D) -> Result<Option<String>, D::Error>
where
    D: serde::Deserializer<'de>,
{
    String::deserialize(deserializer).map(Some)
}

/// Payload for the `start` verb.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct StartPayload {
    pub topology_profile: TopologyProfile,
    #[serde(
        default,
        skip_serializing_if = "Option::is_none",
        deserialize_with = "deserialize_non_null_option_string"
    )]
    pub manifest_sha256: Option<String>,
}

/// Payload for the `stop` verb.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct StopPayload {
    pub drain_timeout_ms: u64,
}

/// Payload for the `repair` verb.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RepairPayload {
    pub repair_target: RepairTarget,
    #[serde(
        default,
        skip_serializing_if = "Option::is_none",
        deserialize_with = "deserialize_non_null_option_string"
    )]
    pub manifest_sha256: Option<String>,
}

/// Payload for the `remove` verb.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RemovePayload {
    pub confirm_installation_id: String,
    pub delete_user_data: bool,
}

/// Payload for the `cancel` verb.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CancelPayload {
    pub target_request_id: String,
}

/// Typed request payload discriminated by [`Verb`].
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum RequestPayload {
    Probe(ProbePayload),
    Install(InstallPayload),
    Start(StartPayload),
    Status(StatusPayload),
    Stop(StopPayload),
    Repair(RepairPayload),
    Remove(RemovePayload),
    Cancel(CancelPayload),
}

/// Client-to-runtime request envelope.
///
/// `payload` is retained as raw JSON until [`negotiate_version`] succeeds so
/// unsupported major protocol versions can be rejected cleanly before payload
/// deserialization or any state mutation.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RuntimeRequest {
    pub protocol_major: u32,
    pub protocol_minor: u32,
    pub installation_id: String,
    pub request_id: String,
    pub deadline_ms: u64,
    pub fencing_epoch: u64,
    pub verb: Verb,
    pub payload: serde_json::Value,
}

impl RuntimeRequest {
    /// Constructs a request envelope from a typed [`RequestPayload`].
    ///
    /// # Errors
    ///
    /// Returns [`ProtocolError::InvalidRequest`] if payload serialization fails.
    pub fn with_payload(
        installation_id: impl Into<String>,
        request_id: impl Into<String>,
        deadline_ms: u64,
        fencing_epoch: u64,
        payload: &RequestPayload,
    ) -> Result<Self, ProtocolError> {
        let (verb, value) = match payload {
            RequestPayload::Probe(p) => (Verb::Probe, serde_json::to_value(p)),
            RequestPayload::Install(p) => (Verb::Install, serde_json::to_value(p)),
            RequestPayload::Start(p) => (Verb::Start, serde_json::to_value(p)),
            RequestPayload::Status(p) => (Verb::Status, serde_json::to_value(p)),
            RequestPayload::Stop(p) => (Verb::Stop, serde_json::to_value(p)),
            RequestPayload::Repair(p) => (Verb::Repair, serde_json::to_value(p)),
            RequestPayload::Remove(p) => (Verb::Remove, serde_json::to_value(p)),
            RequestPayload::Cancel(p) => (Verb::Cancel, serde_json::to_value(p)),
        };
        let payload_value = value.map_err(|err| ProtocolError::InvalidRequest(err.to_string()))?;
        Ok(Self {
            protocol_major: PROTOCOL_MAJOR,
            protocol_minor: PROTOCOL_MINOR,
            installation_id: installation_id.into(),
            request_id: request_id.into(),
            deadline_ms,
            fencing_epoch,
            verb,
            payload: payload_value,
        })
    }

    /// Validates common envelope fields and parses `payload` strictly according
    /// to `verb` (`#[serde(deny_unknown_fields)]`).
    ///
    /// # Errors
    ///
    /// Returns [`ProtocolError`] if any identifier, range, digest, or payload
    /// field violates the IPC schema.
    pub fn parse_and_validate_payload(&self) -> Result<RequestPayload, ProtocolError> {
        if !is_valid_installation_id(&self.installation_id) {
            return Err(ProtocolError::InvalidRequest(
                "installation_id violates schema pattern".to_owned(),
            ));
        }
        if !is_valid_request_id(&self.request_id) {
            return Err(ProtocolError::InvalidRequest(
                "request_id violates schema pattern".to_owned(),
            ));
        }
        if !(MIN_DEADLINE_MS..=MAX_DEADLINE_MS).contains(&self.deadline_ms) {
            return Err(ProtocolError::InvalidRequest(format!(
                "deadline_ms {} outside {MIN_DEADLINE_MS}..={MAX_DEADLINE_MS}",
                self.deadline_ms
            )));
        }

        match self.verb {
            Verb::Probe => {
                let p: ProbePayload = serde_json::from_value(self.payload.clone())
                    .map_err(|e| ProtocolError::InvalidRequest(format!("probe payload: {e}")))?;
                Ok(RequestPayload::Probe(p))
            }
            Verb::Status => {
                let p: StatusPayload = serde_json::from_value(self.payload.clone())
                    .map_err(|e| ProtocolError::InvalidRequest(format!("status payload: {e}")))?;
                Ok(RequestPayload::Status(p))
            }
            Verb::Install => {
                let p: InstallPayload = serde_json::from_value(self.payload.clone())
                    .map_err(|e| ProtocolError::InvalidRequest(format!("install payload: {e}")))?;
                if !is_valid_sha256_hex(&p.manifest_sha256) {
                    return Err(ProtocolError::InvalidRequest(
                        "install manifest_sha256 must be 64 lowercase hex characters".to_owned(),
                    ));
                }
                Ok(RequestPayload::Install(p))
            }
            Verb::Start => {
                let p: StartPayload = serde_json::from_value(self.payload.clone())
                    .map_err(|e| ProtocolError::InvalidRequest(format!("start payload: {e}")))?;
                if let Some(ref digest) = p.manifest_sha256 {
                    if !is_valid_sha256_hex(digest) {
                        return Err(ProtocolError::InvalidRequest(
                            "start manifest_sha256 must be 64 lowercase hex characters".to_owned(),
                        ));
                    }
                }
                Ok(RequestPayload::Start(p))
            }
            Verb::Stop => {
                let p: StopPayload = serde_json::from_value(self.payload.clone())
                    .map_err(|e| ProtocolError::InvalidRequest(format!("stop payload: {e}")))?;
                if !(MIN_DRAIN_TIMEOUT_MS..=MAX_DRAIN_TIMEOUT_MS).contains(&p.drain_timeout_ms) {
                    return Err(ProtocolError::InvalidRequest(format!(
                        "drain_timeout_ms {} outside {MIN_DRAIN_TIMEOUT_MS}..={MAX_DRAIN_TIMEOUT_MS}",
                        p.drain_timeout_ms
                    )));
                }
                Ok(RequestPayload::Stop(p))
            }
            Verb::Repair => {
                let p: RepairPayload = serde_json::from_value(self.payload.clone())
                    .map_err(|e| ProtocolError::InvalidRequest(format!("repair payload: {e}")))?;
                if let Some(ref digest) = p.manifest_sha256 {
                    if !is_valid_sha256_hex(digest) {
                        return Err(ProtocolError::InvalidRequest(
                            "repair manifest_sha256 must be 64 lowercase hex characters".to_owned(),
                        ));
                    }
                }
                Ok(RequestPayload::Repair(p))
            }
            Verb::Remove => {
                let p: RemovePayload = serde_json::from_value(self.payload.clone())
                    .map_err(|e| ProtocolError::InvalidRequest(format!("remove payload: {e}")))?;
                if !is_valid_installation_id(&p.confirm_installation_id) {
                    return Err(ProtocolError::InvalidRequest(
                        "confirm_installation_id violates schema pattern".to_owned(),
                    ));
                }
                Ok(RequestPayload::Remove(p))
            }
            Verb::Cancel => {
                let p: CancelPayload = serde_json::from_value(self.payload.clone())
                    .map_err(|e| ProtocolError::InvalidRequest(format!("cancel payload: {e}")))?;
                if !is_valid_request_id(&p.target_request_id) {
                    return Err(ProtocolError::InvalidRequest(
                        "target_request_id violates schema pattern".to_owned(),
                    ));
                }
                Ok(RequestPayload::Cancel(p))
            }
        }
    }
}

/// Runtime-to-client response envelope with redacted safe diagnostics.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RuntimeResponse {
    pub protocol_major: u32,
    pub protocol_minor: u32,
    pub request_id: String,
    pub installation_id: String,
    pub fencing_epoch: u64,
    pub status: ResponseStatus,
    pub state: RuntimeState,
    pub retryable: bool,
    pub error_code: ErrorCode,
    pub diagnostics: Vec<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub progress: Option<ProgressUpdate>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub endpoints: Option<RuntimeEndpoints>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub probe_snapshot: Option<ProbeSnapshot>,
}

impl RuntimeResponse {
    /// Builds a successful `ok` response.
    #[must_use]
    pub fn ok(
        request_id: impl Into<String>,
        installation_id: impl Into<String>,
        fencing_epoch: u64,
        state: RuntimeState,
        diagnostics: Vec<String>,
    ) -> Self {
        Self {
            protocol_major: PROTOCOL_MAJOR,
            protocol_minor: PROTOCOL_MINOR,
            request_id: request_id.into(),
            installation_id: installation_id.into(),
            fencing_epoch,
            status: ResponseStatus::Ok,
            state,
            retryable: false,
            error_code: ErrorCode::None,
            diagnostics,
            progress: None,
            endpoints: None,
            probe_snapshot: None,
        }
    }

    /// Builds an error response with the given `error_code` and `retryable` flag.
    #[must_use]
    pub fn error(
        request_id: impl Into<String>,
        installation_id: impl Into<String>,
        fencing_epoch: u64,
        state: RuntimeState,
        error_code: ErrorCode,
        retryable: bool,
        diagnostics: Vec<String>,
    ) -> Self {
        Self {
            protocol_major: PROTOCOL_MAJOR,
            protocol_minor: PROTOCOL_MINOR,
            request_id: request_id.into(),
            installation_id: installation_id.into(),
            fencing_epoch,
            status: ResponseStatus::Error,
            state,
            retryable,
            error_code,
            diagnostics,
            progress: None,
            endpoints: None,
            probe_snapshot: None,
        }
    }

    /// Builds a `rejected_version` response for unsupported protocol major versions.
    #[must_use]
    pub fn rejected_version(
        request_id: impl Into<String>,
        installation_id: impl Into<String>,
        fencing_epoch: u64,
        state: RuntimeState,
        requested_major: u32,
        requested_minor: u32,
    ) -> Self {
        Self {
            protocol_major: PROTOCOL_MAJOR,
            protocol_minor: PROTOCOL_MINOR,
            request_id: request_id.into(),
            installation_id: installation_id.into(),
            fencing_epoch,
            status: ResponseStatus::RejectedVersion,
            state,
            retryable: false,
            error_code: ErrorCode::UnsupportedProtocolVersion,
            diagnostics: vec![format!(
                "unsupported protocol version {requested_major}.{requested_minor}; supported: {PROTOCOL_MAJOR}.{PROTOCOL_MINOR}"
            )],
            progress: None,
            endpoints: None,
            probe_snapshot: None,
        }
    }
}

/// Errors produced by framing, parsing, and version negotiation.
#[derive(Debug, Error)]
pub enum ProtocolError {
    #[error("payload size {len} exceeds maximum frame size {MAX_FRAME_BYTES}")]
    PayloadTooLarge { len: usize },
    #[error("incomplete frame header or body")]
    IncompleteFrame,
    #[error("invalid request: {0}")]
    InvalidRequest(String),
    #[error("unsupported protocol version {major}.{minor}")]
    UnsupportedProtocolVersion { major: u32, minor: u32 },
    #[error("I/O error: {0}")]
    Io(#[from] io::Error),
}

impl ProtocolError {
    /// Maps this error to its contract [`ErrorCode`].
    #[must_use]
    pub const fn error_code(&self) -> ErrorCode {
        match self {
            Self::PayloadTooLarge { .. } => ErrorCode::PayloadTooLarge,
            Self::IncompleteFrame | Self::InvalidRequest(_) => ErrorCode::InvalidRequest,
            Self::UnsupportedProtocolVersion { .. } => ErrorCode::UnsupportedProtocolVersion,
            Self::Io(_) => ErrorCode::InternalError,
        }
    }
}

/// Negotiates a caller's protocol version against this server's supported major version.
///
/// Rejects unsupported major versions before any state mutation occurs.
///
/// # Errors
///
/// Returns [`ProtocolError::UnsupportedProtocolVersion`] if `major != PROTOCOL_MAJOR`.
pub const fn negotiate_version(major: u32, minor: u32) -> Result<ProtocolVersion, ProtocolError> {
    if major != PROTOCOL_MAJOR {
        return Err(ProtocolError::UnsupportedProtocolVersion { major, minor });
    }
    Ok(ProtocolVersion {
        major,
        minor: if minor > PROTOCOL_MINOR {
            PROTOCOL_MINOR
        } else {
            minor
        },
    })
}

/// Encodes a payload slice as a 4-byte big-endian length-prefixed frame.
///
/// # Errors
///
/// Returns [`ProtocolError::PayloadTooLarge`] if `payload.len() > MAX_FRAME_BYTES`.
pub fn encode_frame(payload: &[u8]) -> Result<Vec<u8>, ProtocolError> {
    if payload.len() > MAX_FRAME_BYTES {
        return Err(ProtocolError::PayloadTooLarge { len: payload.len() });
    }
    let len_u32 = u32::try_from(payload.len())
        .map_err(|_| ProtocolError::PayloadTooLarge { len: payload.len() })?;
    let mut frame = Vec::with_capacity(4 + payload.len());
    frame.extend_from_slice(&len_u32.to_be_bytes());
    frame.extend_from_slice(payload);
    Ok(frame)
}

/// Decodes a single 4-byte big-endian length-prefixed frame from a byte buffer.
///
/// Returns the payload slice and total bytes consumed (header + payload).
///
/// # Errors
///
/// Returns [`ProtocolError::IncompleteFrame`] if the buffer is too short or
/// [`ProtocolError::PayloadTooLarge`] if the declared length exceeds [`MAX_FRAME_BYTES`].
pub fn decode_frame(bytes: &[u8]) -> Result<(&[u8], usize), ProtocolError> {
    let header = bytes.get(..4).ok_or(ProtocolError::IncompleteFrame)?;
    let header_arr: [u8; 4] = header
        .try_into()
        .map_err(|_| ProtocolError::IncompleteFrame)?;
    let payload_len = usize::try_from(u32::from_be_bytes(header_arr))
        .map_err(|_| ProtocolError::PayloadTooLarge { len: usize::MAX })?;
    if payload_len == 0 {
        return Err(ProtocolError::InvalidRequest(
            "empty frame payload".to_owned(),
        ));
    }
    if payload_len > MAX_FRAME_BYTES {
        return Err(ProtocolError::PayloadTooLarge { len: payload_len });
    }
    let total = 4usize
        .checked_add(payload_len)
        .ok_or(ProtocolError::PayloadTooLarge { len: payload_len })?;
    let payload = bytes.get(4..total).ok_or(ProtocolError::IncompleteFrame)?;
    if total != bytes.len() {
        return Err(ProtocolError::InvalidRequest(
            "trailing bytes after frame".to_owned(),
        ));
    }
    Ok((payload, total))
}

/// Reads a single length-prefixed frame from `reader`.
///
/// Checks the declared length against [`MAX_FRAME_BYTES`] before allocating the buffer.
///
/// # Errors
///
/// Returns [`ProtocolError::PayloadTooLarge`] if oversized,
/// [`ProtocolError::InvalidRequest`] if zero-length, or [`ProtocolError::Io`] on I/O failure.
pub fn read_frame<R: Read>(reader: &mut R) -> Result<Vec<u8>, ProtocolError> {
    let mut header = [0u8; 4];
    reader.read_exact(&mut header)?;
    let payload_len = usize::try_from(u32::from_be_bytes(header))
        .map_err(|_| ProtocolError::PayloadTooLarge { len: usize::MAX })?;
    if payload_len == 0 {
        return Err(ProtocolError::InvalidRequest(
            "empty frame payload".to_owned(),
        ));
    }
    if payload_len > MAX_FRAME_BYTES {
        return Err(ProtocolError::PayloadTooLarge { len: payload_len });
    }
    let mut buf = vec![0u8; payload_len];
    reader.read_exact(&mut buf)?;
    Ok(buf)
}

/// Writes a single length-prefixed frame to `writer` and flushes it.
///
/// # Errors
///
/// Returns [`ProtocolError::PayloadTooLarge`] if oversized or [`ProtocolError::Io`] on I/O failure.
pub fn write_frame<W: Write>(writer: &mut W, payload: &[u8]) -> Result<(), ProtocolError> {
    let frame = encode_frame(payload)?;
    writer.write_all(&frame)?;
    writer.flush()?;
    Ok(())
}

/// Parses raw UTF-8 JSON request bytes into a [`RuntimeRequest`] envelope.
///
/// Rejects payloads larger than [`MAX_FRAME_BYTES`] before deserialization and
/// rejects unknown envelope fields via `#[serde(deny_unknown_fields)]`.
///
/// # Errors
///
/// Returns [`ProtocolError::PayloadTooLarge`] or [`ProtocolError::InvalidRequest`].
pub fn parse_request_bytes(raw: &[u8]) -> Result<RuntimeRequest, ProtocolError> {
    if raw.len() > MAX_FRAME_BYTES {
        return Err(ProtocolError::PayloadTooLarge { len: raw.len() });
    }
    serde_json::from_slice(raw).map_err(|e| ProtocolError::InvalidRequest(e.to_string()))
}

/// Validates `installation_id` against `^[a-zA-Z0-9][a-zA-Z0-9._-]{0,63}$`,
/// also rejecting trailing `.` (which aliases on Windows NTFS).
#[must_use]
pub fn is_valid_installation_id(id: &str) -> bool {
    is_valid_ident(id, 64) && !id.ends_with('.')
}

/// Validates `request_id` against `^[a-zA-Z0-9][a-zA-Z0-9._-]{0,127}$`.
#[must_use]
pub fn is_valid_request_id(id: &str) -> bool {
    is_valid_ident(id, 128)
}

fn is_valid_ident(id: &str, max_len: usize) -> bool {
    let bytes = id.as_bytes();
    if bytes.is_empty() || bytes.len() > max_len {
        return false;
    }
    let Some((&first, rest)) = bytes.split_first() else {
        return false;
    };
    first.is_ascii_alphanumeric()
        && rest
            .iter()
            .all(|b| b.is_ascii_alphanumeric() || matches!(b, b'.' | b'_' | b'-'))
}

/// Validates a lowercase 64-character SHA-256 hex digest (`^[a-f0-9]{64}$`).
#[must_use]
pub fn is_valid_sha256_hex(hex: &str) -> bool {
    hex.len() == 64
        && hex
            .bytes()
            .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
}

/// Computes the lowercase hex SHA-256 digest of `bytes`.
#[must_use]
pub fn sha256_hex(bytes: &[u8]) -> String {
    let digest = Sha256::digest(bytes);
    let mut out = String::with_capacity(64);
    for byte in digest {
        use std::fmt::Write as _;
        let _ = write!(out, "{byte:02x}");
    }
    out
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
    use proptest::prelude::*;

    #[test]
    fn frame_roundtrip_and_oversized_rejection() {
        let payload = br#"{"hello":"world"}"#;
        let frame = encode_frame(payload).unwrap();
        let (decoded, consumed) = decode_frame(&frame).unwrap();
        assert_eq!(decoded, payload);
        assert_eq!(consumed, frame.len());

        let huge = vec![b'a'; MAX_FRAME_BYTES + 1];
        assert!(matches!(
            encode_frame(&huge),
            Err(ProtocolError::PayloadTooLarge { .. })
        ));

        let mut bad_header = (u32::try_from(MAX_FRAME_BYTES + 1).unwrap())
            .to_be_bytes()
            .to_vec();
        bad_header.extend_from_slice(b"abc");
        assert!(matches!(
            decode_frame(&bad_header),
            Err(ProtocolError::PayloadTooLarge { .. })
        ));
    }

    #[test]
    fn negotiate_version_accepts_v1_rejects_v2() {
        assert_eq!(negotiate_version(1, 0).unwrap().major, 1);
        assert_eq!(negotiate_version(1, 5).unwrap().minor, 0);
        let err = negotiate_version(2, 0).unwrap_err();
        assert_eq!(err.error_code(), ErrorCode::UnsupportedProtocolVersion);
        assert!(!err.error_code().is_retryable());
    }

    #[test]
    fn unknown_fields_rejected_on_envelope_and_payloads() {
        let bad_env = serde_json::json!({
            "protocol_major": 1,
            "protocol_minor": 0,
            "installation_id": "inst-1",
            "request_id": "req-1",
            "deadline_ms": 5000,
            "fencing_epoch": 1,
            "verb": "probe",
            "payload": {},
            "extra_mutating_field": true
        });
        let raw = serde_json::to_vec(&bad_env).unwrap();
        assert!(matches!(
            parse_request_bytes(&raw),
            Err(ProtocolError::InvalidRequest(_))
        ));

        let bad_payload = serde_json::json!({
            "protocol_major": 1,
            "protocol_minor": 0,
            "installation_id": "inst-1",
            "request_id": "req-2",
            "deadline_ms": 5000,
            "fencing_epoch": 1,
            "verb": "stop",
            "payload": {
                "drain_timeout_ms": 2000,
                "force": true
            }
        });
        let req = parse_request_bytes(&serde_json::to_vec(&bad_payload).unwrap()).unwrap();
        assert!(matches!(
            req.parse_and_validate_payload(),
            Err(ProtocolError::InvalidRequest(_))
        ));
    }

    #[test]
    fn topology_profile_serde_matches_schema() {
        assert_eq!(
            serde_json::to_string(&TopologyProfile::CompanyLite).unwrap(),
            r#""company-lite""#
        );
        assert_eq!(
            serde_json::to_string(&TopologyProfile::Full6db).unwrap(),
            r#""full-6db""#
        );
    }

    #[test]
    fn all_15_error_codes_serialize_as_snake_case() {
        let expected = [
            (ErrorCode::None, "none"),
            (
                ErrorCode::UnsupportedProtocolVersion,
                "unsupported_protocol_version",
            ),
            (ErrorCode::InvalidRequest, "invalid_request"),
            (ErrorCode::PayloadTooLarge, "payload_too_large"),
            (ErrorCode::UnauthorizedCaller, "unauthorized_caller"),
            (ErrorCode::OwnershipLockConflict, "ownership_lock_conflict"),
            (ErrorCode::StaleFencingEpoch, "stale_fencing_epoch"),
            (ErrorCode::VirtualizationDisabled, "virtualization_disabled"),
            (ErrorCode::PolicyDenied, "policy_denied"),
            (ErrorCode::InstallationMismatch, "installation_mismatch"),
            (ErrorCode::PortConflict, "port_conflict"),
            (ErrorCode::DiskExhausted, "disk_exhausted"),
            (ErrorCode::DigestMismatch, "digest_mismatch"),
            (ErrorCode::RetryBudgetExhausted, "retry_budget_exhausted"),
            (ErrorCode::InternalError, "internal_error"),
        ];
        for (code, wire) in expected {
            assert_eq!(
                serde_json::to_string(&code).unwrap(),
                format!(r#""{wire}""#)
            );
        }
    }

    #[test]
    fn response_serialization_matches_schema_fields() {
        let resp =
            RuntimeResponse::rejected_version("req-1", "inst-1", 0, RuntimeState::Stopped, 2, 0);
        let value = serde_json::to_value(&resp).unwrap();
        assert_eq!(value["status"], "rejected_version");
        assert_eq!(value["error_code"], "unsupported_protocol_version");
        assert_eq!(value["retryable"], false);
        assert_eq!(value["protocol_major"], 1);
    }

    proptest! {
        #[test]
        fn arbitrary_bytes_never_panic_on_decode_or_parse(data in proptest::collection::vec(any::<u8>(), 0..4096)) {
            let _ = decode_frame(&data);
            let _ = parse_request_bytes(&data);
        }

        #[test]
        fn arbitrary_non_v1_major_rejected(major in 2u32..u32::MAX, minor in 0u32..1000u32) {
            let err = negotiate_version(major, minor).unwrap_err();
            prop_assert_eq!(err.error_code(), ErrorCode::UnsupportedProtocolVersion);
        }

        #[test]
        fn random_frame_payload_roundtrips(payload in proptest::collection::vec(any::<u8>(), 1..1024)) {
            let frame = encode_frame(&payload).unwrap();
            let (decoded, consumed) = decode_frame(&frame).unwrap();
            prop_assert_eq!(decoded, payload.as_slice());
            prop_assert_eq!(consumed, frame.len());
        }
    }

    #[test]
    fn rejects_zero_length_and_trailing_bytes_frames() {
        let zero = 0u32.to_be_bytes();
        assert!(matches!(
            decode_frame(&zero),
            Err(ProtocolError::InvalidRequest(_))
        ));
        let mut cursor = std::io::Cursor::new(zero);
        assert!(matches!(
            read_frame(&mut cursor),
            Err(ProtocolError::InvalidRequest(_))
        ));

        let mut trailing = encode_frame(b"hi").unwrap();
        trailing.push(0xFF);
        assert!(matches!(
            decode_frame(&trailing),
            Err(ProtocolError::InvalidRequest(_))
        ));
    }

    #[test]
    fn rejects_explicit_null_manifest_sha256_and_trailing_dot_install_id() {
        assert!(is_valid_installation_id("inst-1"));
        assert!(!is_valid_installation_id("inst-1."));

        let null_start = serde_json::json!({
            "protocol_major": 1,
            "protocol_minor": 0,
            "installation_id": "inst-1",
            "request_id": "req-null-start",
            "deadline_ms": 5000,
            "fencing_epoch": 1,
            "verb": "start",
            "payload": {
                "topology_profile": "company-lite",
                "manifest_sha256": null
            }
        });
        let req = parse_request_bytes(&serde_json::to_vec(&null_start).unwrap()).unwrap();
        assert!(matches!(
            req.parse_and_validate_payload(),
            Err(ProtocolError::InvalidRequest(_))
        ));

        let null_repair = serde_json::json!({
            "protocol_major": 1,
            "protocol_minor": 0,
            "installation_id": "inst-1",
            "request_id": "req-null-repair",
            "deadline_ms": 5000,
            "fencing_epoch": 1,
            "verb": "repair",
            "payload": {
                "repair_target": "lock",
                "manifest_sha256": null
            }
        });
        let req = parse_request_bytes(&serde_json::to_vec(&null_repair).unwrap()).unwrap();
        assert!(matches!(
            req.parse_and_validate_payload(),
            Err(ProtocolError::InvalidRequest(_))
        ));
    }
}

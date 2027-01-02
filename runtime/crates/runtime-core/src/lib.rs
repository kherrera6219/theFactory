#![forbid(unsafe_code)]

//! Core protocol, lifecycle state machine, redaction, endpoint allocation,
//! and shadow-mode probe comparison logic for the `theFactory` v4 local runtime.

pub mod endpoints;
pub mod probe_diff;
pub mod protocol;
pub mod redaction;
pub mod state_machine;

pub use endpoints::{
    allocate_endpoints, allocate_port, parse_excluded_port_ranges, validate_endpoints,
    validate_loopback_url, EndpointError, DEFAULT_API_GATEWAY_PORT, DEFAULT_EMBEDDED_UI_PORT,
    DEFAULT_LIVE_PREVIEW_BASE_PORT, DEFAULT_ORCHESTRATOR_PORT, DEFAULT_PROTOCOL_BUS_PORT,
};
pub use probe_diff::{compare_probes, ProbeDiff, ProbeDiffKind, TsProbeSummary};
pub use protocol::{
    decode_frame, encode_frame, is_valid_installation_id, is_valid_request_id, is_valid_sha256_hex,
    negotiate_version, parse_request_bytes, read_frame, sha256_hex, write_frame, CancelPayload,
    ErrorCode, ExcludedPortRange, InstallPayload, ProbePayload, ProbeSnapshot, ProgressUpdate,
    ProtocolError, ProtocolVersion, RemovePayload, RepairPayload, RepairTarget, RequestPayload,
    ResponseStatus, RuntimeEndpoints, RuntimeRequest, RuntimeResponse, RuntimeState, StartPayload,
    StatusPayload, StopPayload, TopologyProfile, Verb, MAX_DEADLINE_MS, MAX_DRAIN_TIMEOUT_MS,
    MAX_FRAME_BYTES, MIN_DEADLINE_MS, MIN_DRAIN_TIMEOUT_MS, PIPE_PREFIX, PROTOCOL_MAJOR,
    PROTOCOL_MINOR, SUPPORTED_VERSIONS,
};
pub use redaction::{new_secret_string, redact_diagnostics, redact_text};
pub use state_machine::{
    RuntimeStateMachine, StateTransition, MAX_RESTARTS_IN_WINDOW, RESTART_WINDOW_SECS,
};

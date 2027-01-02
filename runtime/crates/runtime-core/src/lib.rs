#![forbid(unsafe_code)]

//! Core protocol, lifecycle state machine, redaction, endpoint allocation,
//! and shadow-mode probe comparison logic for the `theFactory` v4 local runtime.

pub mod bridge;
pub mod endpoints;
pub mod job_contract;
pub mod job_lifecycle;
pub mod migration_state;
pub mod pki;
pub mod probe_diff;
pub mod protocol;
pub mod quarantine;
pub mod redaction;
pub mod service_manifest;
pub mod shutdown;
pub mod state_machine;

pub use bridge::{
    validate_git_bundle_sync, validate_ollama_proxy_request, validate_snapshot_export, BridgeError,
    GitBundleSyncRequest, OllamaProxyPolicy, OllamaProxyRequest, SnapshotExportRequest,
    GIT_BRANCH_ALLOW_PREFIX, OLLAMA_ALLOWED_PATHS, OLLAMA_LOOPBACK_ORIGIN,
};
pub use endpoints::{
    allocate_endpoints, allocate_port, parse_excluded_port_ranges, validate_endpoints,
    validate_loopback_url, EndpointError, DEFAULT_API_GATEWAY_PORT, DEFAULT_EMBEDDED_UI_PORT,
    DEFAULT_LIVE_PREVIEW_BASE_PORT, DEFAULT_ORCHESTRATOR_PORT, DEFAULT_PROTOCOL_BUS_PORT,
};
pub use job_contract::{
    canonical_multi_service_deny_cidrs, parse_job_descriptor, validate_job_descriptor,
    JobDescriptor, JobMode, JobNetworkMode, JobNetworkPolicy, JobResourceBudget, JobResult,
    JobServiceSpec, JobTopology, JobValidationError, LivePreviewSpec, LivePreviewTransport,
    JOB_CONTRACT_SCHEMA_VERSION, JOB_MAX_DNS_NAMES, JOB_MAX_FSIZE_MB, JOB_MAX_MEMORY_MB,
    JOB_MAX_MULTI_SERVICES, JOB_MAX_OUTPUT_BYTES, JOB_MAX_PIDS, JOB_MAX_TIMEOUT_SECONDS,
    JOB_MAX_TMP_MB, JOB_MAX_VCPUS, JOB_MIN_MEMORY_MB, JOB_REQUIRED_CORE_BYTES, JOB_REQUIRED_GID,
    JOB_REQUIRED_NOFILE_HARD, JOB_REQUIRED_NOFILE_SOFT, JOB_REQUIRED_NPROC, JOB_REQUIRED_SWAP_MB,
    JOB_REQUIRED_UID, LIVE_PREVIEW_MAX_TTL_SECONDS, LIVE_PREVIEW_MIN_PORT,
};
pub use job_lifecycle::{
    reconcile_orphan_jobs, truncate_job_stream, JobLifecycleError, JobVmRecord, JobVmRegistry,
    JobVmState, OrphanReconciliationReport, JOB_OUTPUT_TRUNCATION_MARKER, JOB_REGISTRY_FILENAME,
    MAX_JOB_OUTPUT_BYTES, MAX_REGISTRY_FILE_BYTES,
};
pub use migration_state::{
    check_fence_allows_write, is_valid_opaque_id, is_valid_rfc3339_timestamp,
    validate_migration_state, validate_transition, validate_workspace_fence, ConsistencyLevel,
    FenceOwner, MigrationPhase, MigrationStateError, MigrationStateRecord, WorkspaceFenceLock,
    MAX_MIGRATION_STATE_FILE_BYTES, MIGRATION_STATE_FILENAME, MIGRATION_STATE_SCHEMA_VERSION,
    WORKSPACE_FENCE_FILENAME,
};
pub use pki::{
    evaluate_pki_policy, CertPolicyInput, ExtendedKeyUsage, KeyAlgorithm, PkiEvaluation,
    PkiPolicyError, RotationState, MAX_LEAF_TTL_DAYS, MIN_LEAF_TTL_DAYS, REQUIRED_SERIAL_BYTES,
    ROTATION_OVERLAP_THRESHOLD_DAYS,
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
pub use quarantine::{
    extract_tar_file_to_quarantine, extract_tar_to_quarantine, QuarantineError, QuarantineLimits,
    QuarantineReceipt, QuarantinedFile, DEFAULT_MAX_ARCHIVE_BYTES, DEFAULT_MAX_DEPTH,
    DEFAULT_MAX_ENTRIES, DEFAULT_MAX_FILE_BYTES, DEFAULT_MAX_TOTAL_BYTES, MAX_QUARANTINE_PATH_LEN,
    TAR_BLOCK_SIZE,
};
pub use redaction::{new_secret_string, redact_diagnostics, redact_text};
pub use service_manifest::{
    parse_manifest, startup_order, validate_manifest, CgroupLimits, ExcludedServiceDisposition,
    HealthCheckSpec, HealthCheckType, HermeticBuildMetadata, ManifestError, ManifestSummary,
    RestartPolicy, RetiredOrHostService, ServiceEntry, ServiceManifest, ServiceTier,
    COMPANY_LITE_HARD_MAX_VM_MEMORY_MB, COMPANY_LITE_HOST_RAM_MB, FORBIDDEN_EXECUTABLES,
    MIN_COMPANY_LITE_HOST_HEADROOM_MB, PID1_SUPERVISOR_S6,
};
pub use shutdown::{
    plan_ordered_drain, DrainPhasePlan, DrainPlan, DrainServiceStep, PhaseSpec, ShutdownPlanError,
    CANONICAL_SHUTDOWN_PHASES, TOTAL_SHUTDOWN_BUDGET_MS,
};
pub use state_machine::{
    RuntimeStateMachine, StateTransition, MAX_RESTARTS_IN_WINDOW, RESTART_WINDOW_SECS,
};

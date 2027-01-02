//! Single-owner lifecycle state machine enforcing `installation_id` ownership,
//! monotonic `fencing_epoch`, SHA-256 manifest digest verification (v3 Bug #2),
//! non-retryable fail-fast errors, bounded crash-restart backoff (`GAP-17`),
//! and graceful `stop`/`cancel`.

use std::collections::VecDeque;

use crate::protocol::{
    is_valid_installation_id, is_valid_request_id, is_valid_sha256_hex, negotiate_version,
    ErrorCode, RequestPayload, RuntimeRequest, RuntimeResponse, RuntimeState, MAX_DRAIN_TIMEOUT_MS,
    MIN_DRAIN_TIMEOUT_MS,
};
use crate::redaction::redact_diagnostics;

/// Maximum permitted crash restarts within [`RESTART_WINDOW_SECS`].
pub const MAX_RESTARTS_IN_WINDOW: usize = 3;
/// Sliding window duration (seconds) for bounded crash-restart backoff.
pub const RESTART_WINDOW_SECS: u64 = 300;
/// Maximum retained cancelled request IDs (bounded ring buffer).
pub const MAX_CANCELLED_REQUEST_IDS: usize = 1_024;
/// Maximum single-step jump allowed for `fencing_epoch` (prevents `u64::MAX` lockout).
pub const MAX_FENCING_EPOCH_JUMP: u64 = 1_000_000;

/// Result of advancing [`RuntimeStateMachine`] for a request.
#[derive(Debug, Clone, PartialEq)]
pub struct StateTransition {
    pub response: RuntimeResponse,
    /// Set to `true` when the supervisor should persist updated endpoints.
    pub should_write_endpoints: bool,
    /// Set to `true` when an explicit `stop` requests graceful shutdown.
    pub should_shutdown: bool,
    /// Clamped graceful drain timeout when `should_shutdown` is `true`.
    pub drain_timeout_ms: Option<u64>,
}

/// Deterministic, single-owner lifecycle state machine for one installation.
#[derive(Debug, Clone)]
pub struct RuntimeStateMachine {
    installation_id: String,
    state: RuntimeState,
    fencing_epoch: u64,
    expected_manifest_sha256: Option<String>,
    restart_timestamps_secs: VecDeque<u64>,
    cancelled_request_ids: VecDeque<String>,
}

impl RuntimeStateMachine {
    /// Creates a new state machine bound to `installation_id`.
    #[must_use]
    pub fn new(installation_id: impl Into<String>) -> Self {
        Self {
            installation_id: installation_id.into(),
            state: RuntimeState::Stopped,
            fencing_epoch: 0,
            expected_manifest_sha256: None,
            restart_timestamps_secs: VecDeque::new(),
            cancelled_request_ids: VecDeque::new(),
        }
    }

    /// Returns the bound installation ID.
    #[must_use]
    pub fn installation_id(&self) -> &str {
        &self.installation_id
    }

    /// Returns the current observed runtime state.
    #[must_use]
    pub const fn state(&self) -> RuntimeState {
        self.state
    }

    /// Returns the latest accepted monotonic fencing epoch.
    #[must_use]
    pub const fn fencing_epoch(&self) -> u64 {
        self.fencing_epoch
    }

    /// Configures the expected SHA-256 digest of the runtime manifest/bundle.
    pub fn set_expected_manifest_sha256(&mut self, digest: Option<String>) {
        self.expected_manifest_sha256 = digest;
    }

    /// Records a runtime crash event at `now_secs` (monotonic seconds) and
    /// applies the bounded crash-restart policy (max 3 restarts in 300s).
    ///
    /// Returns `Ok(attempt_number)` while budget remains, or
    /// `Err(ErrorCode::RetryBudgetExhausted)` after transitioning to
    /// [`RuntimeState::Degraded`].
    ///
    /// # Errors
    ///
    /// Returns [`ErrorCode::RetryBudgetExhausted`] when more than
    /// [`MAX_RESTARTS_IN_WINDOW`] restarts occur within [`RESTART_WINDOW_SECS`].
    pub fn record_crash_and_should_restart(&mut self, now_secs: u64) -> Result<usize, ErrorCode> {
        while let Some(&oldest) = self.restart_timestamps_secs.front() {
            if now_secs.saturating_sub(oldest) >= RESTART_WINDOW_SECS {
                let _ = self.restart_timestamps_secs.pop_front();
            } else {
                break;
            }
        }
        if self.restart_timestamps_secs.len() >= MAX_RESTARTS_IN_WINDOW {
            self.state = RuntimeState::Degraded;
            return Err(ErrorCode::RetryBudgetExhausted);
        }
        self.restart_timestamps_secs.push_back(now_secs);
        self.state = RuntimeState::Starting;
        Ok(self.restart_timestamps_secs.len())
    }

    /// Returns `true` if `request_id` was previously targeted by `cancel`.
    #[must_use]
    pub fn is_cancelled(&self, request_id: &str) -> bool {
        self.cancelled_request_ids.iter().any(|id| id == request_id)
    }

    /// Handles an incoming [`RuntimeRequest`] with strict fail-closed ordering:
    /// 1. `SemVer` major version negotiation (before any state mutation).
    /// 2. `installation_id` regex + single-owner match.
    /// 3. Envelope + verb payload strict schema validation.
    /// 4. Monotonic `fencing_epoch` enforcement (for mutating verbs).
    /// 5. Verb-specific transition rules (including manifest SHA-256 check).
    #[must_use]
    pub fn handle_request(
        &mut self,
        req: &RuntimeRequest,
        whpx_available: bool,
    ) -> StateTransition {
        // 1. Negotiate protocol version BEFORE any mutation.
        if negotiate_version(req.protocol_major, req.protocol_minor).is_err() {
            let safe_req_id = if is_valid_request_id(&req.request_id) {
                req.request_id.clone()
            } else {
                "invalid-request-id".to_owned()
            };
            let safe_inst_id = if is_valid_installation_id(&req.installation_id) {
                req.installation_id.clone()
            } else {
                self.installation_id.clone()
            };
            return StateTransition {
                response: RuntimeResponse::rejected_version(
                    safe_req_id,
                    safe_inst_id,
                    self.fencing_epoch,
                    self.state,
                    req.protocol_major,
                    req.protocol_minor,
                ),
                should_write_endpoints: false,
                should_shutdown: false,
                drain_timeout_ms: None,
            };
        }

        // 2. Validate envelope & payload strictly.
        let payload = match req.parse_and_validate_payload() {
            Ok(p) => p,
            Err(err) => {
                let diag = redact_diagnostics(&[err.to_string()]);
                return self.error_transition(
                    safe_id_or(&req.request_id, "invalid-request-id", is_valid_request_id),
                    err.error_code(),
                    false,
                    diag,
                );
            }
        };

        // 3. Single-owner installation_id check.
        if req.installation_id != self.installation_id {
            return self.error_transition(
                req.request_id.clone(),
                ErrorCode::InstallationMismatch,
                false,
                vec!["request installation_id does not match owning runtime".to_owned()],
            );
        }

        // 4. Enforce monotonic fencing epochs (with saturation guard) on mutating verbs.
        // Read-only `probe` and `status` are exempt from stale-epoch rejection.
        let is_read_only = matches!(
            payload,
            RequestPayload::Probe(_) | RequestPayload::Status(_)
        );
        if !is_read_only {
            if req.fencing_epoch < self.fencing_epoch {
                return self.error_transition(
                    req.request_id.clone(),
                    ErrorCode::StaleFencingEpoch,
                    false,
                    vec![format!(
                        "stale fencing_epoch {}; current epoch is {}",
                        req.fencing_epoch, self.fencing_epoch
                    )],
                );
            }
            if req.fencing_epoch == u64::MAX
                || req.fencing_epoch.saturating_sub(self.fencing_epoch) > MAX_FENCING_EPOCH_JUMP
            {
                return self.error_transition(
                    req.request_id.clone(),
                    ErrorCode::PolicyDenied,
                    false,
                    vec![format!(
                        "fencing_epoch {} rejected (exceeds safe jump from {})",
                        req.fencing_epoch, self.fencing_epoch
                    )],
                );
            }
        }

        // 5. Execute verb-specific transition.
        self.dispatch_payload(&req.request_id, req.fencing_epoch, payload, whpx_available)
    }

    fn dispatch_payload(
        &mut self,
        request_id: &str,
        fencing_epoch: u64,
        payload: RequestPayload,
        whpx_available: bool,
    ) -> StateTransition {
        match payload {
            RequestPayload::Probe(_) => self.ok_transition(
                request_id,
                vec!["probe completed".to_owned()],
                false,
                false,
                None,
            ),
            RequestPayload::Status(_) => self.ok_transition(
                request_id,
                vec![format!("runtime state is {:?}", self.state)],
                false,
                false,
                None,
            ),
            RequestPayload::Install(p) => {
                self.handle_install(request_id, fencing_epoch, p.manifest_sha256, whpx_available)
            }
            RequestPayload::Start(p) => self.handle_start(
                request_id,
                fencing_epoch,
                p.manifest_sha256.as_deref(),
                whpx_available,
            ),
            RequestPayload::Stop(p) => self.handle_stop(request_id, fencing_epoch, p),
            RequestPayload::Repair(p) => self.handle_repair(request_id, fencing_epoch, &p),
            RequestPayload::Remove(p) => self.handle_remove(request_id, fencing_epoch, &p),
            RequestPayload::Cancel(p) => self.handle_cancel(request_id, fencing_epoch, &p),
        }
    }

    fn handle_stop(
        &mut self,
        request_id: &str,
        fencing_epoch: u64,
        p: crate::protocol::StopPayload,
    ) -> StateTransition {
        if self.state == RuntimeState::Uninstalled {
            return self.error_transition(
                request_id.to_owned(),
                ErrorCode::PolicyDenied,
                false,
                vec!["cannot stop an uninstalled runtime".to_owned()],
            );
        }
        let drain = p
            .drain_timeout_ms
            .clamp(MIN_DRAIN_TIMEOUT_MS, MAX_DRAIN_TIMEOUT_MS);
        self.fencing_epoch = fencing_epoch;
        self.state = RuntimeState::Stopped;
        self.ok_transition(
            request_id,
            vec![format!(
                "runtime stopping gracefully (drain_timeout_ms={drain})"
            )],
            false,
            true,
            Some(drain),
        )
    }

    fn handle_repair(
        &mut self,
        request_id: &str,
        fencing_epoch: u64,
        p: &crate::protocol::RepairPayload,
    ) -> StateTransition {
        if self.state == RuntimeState::Uninstalled {
            return self.error_transition(
                request_id.to_owned(),
                ErrorCode::PolicyDenied,
                false,
                vec!["cannot repair an uninstalled runtime".to_owned()],
            );
        }
        if let Some(ref supplied) = p.manifest_sha256 {
            if let Err(code) = self.verify_manifest_digest(Some(supplied)) {
                return self.error_transition(
                    request_id.to_owned(),
                    code,
                    false,
                    vec!["repair manifest SHA-256 digest mismatch".to_owned()],
                );
            }
        }
        let was_running = self.state == RuntimeState::Running;
        self.fencing_epoch = fencing_epoch;
        self.restart_timestamps_secs.clear();
        self.state = RuntimeState::Stopped;
        self.ok_transition(
            request_id,
            vec![format!("repair completed for {:?}", p.repair_target)],
            false,
            was_running,
            was_running.then_some(MIN_DRAIN_TIMEOUT_MS),
        )
    }

    fn handle_remove(
        &mut self,
        request_id: &str,
        fencing_epoch: u64,
        p: &crate::protocol::RemovePayload,
    ) -> StateTransition {
        if p.confirm_installation_id != self.installation_id {
            return self.error_transition(
                request_id.to_owned(),
                ErrorCode::InstallationMismatch,
                false,
                vec!["confirm_installation_id does not match owning runtime".to_owned()],
            );
        }
        self.fencing_epoch = fencing_epoch;
        self.state = RuntimeState::Uninstalled;
        self.expected_manifest_sha256 = None;
        self.ok_transition(
            request_id,
            vec!["runtime removed".to_owned()],
            false,
            true,
            Some(MIN_DRAIN_TIMEOUT_MS),
        )
    }

    fn handle_cancel(
        &mut self,
        request_id: &str,
        fencing_epoch: u64,
        p: &crate::protocol::CancelPayload,
    ) -> StateTransition {
        self.fencing_epoch = fencing_epoch;
        if !self.is_cancelled(&p.target_request_id) {
            if self.cancelled_request_ids.len() >= MAX_CANCELLED_REQUEST_IDS {
                let _ = self.cancelled_request_ids.pop_front();
            }
            self.cancelled_request_ids
                .push_back(p.target_request_id.clone());
        }
        self.ok_transition(
            request_id,
            vec![format!("cancelled request {}", p.target_request_id)],
            false,
            false,
            None,
        )
    }

    fn handle_install(
        &mut self,
        request_id: &str,
        fencing_epoch: u64,
        manifest_sha256: String,
        whpx_available: bool,
    ) -> StateTransition {
        if self.state == RuntimeState::Running {
            return self.error_transition(
                request_id.to_owned(),
                ErrorCode::PolicyDenied,
                false,
                vec!["cannot install while runtime is running; stop first".to_owned()],
            );
        }
        if !whpx_available {
            return self.error_transition(
                request_id.to_owned(),
                ErrorCode::VirtualizationDisabled,
                false,
                vec!["WHPX virtualization is unavailable on this host".to_owned()],
            );
        }
        if let Err(code) = self.verify_manifest_digest(Some(&manifest_sha256)) {
            return self.error_transition(
                request_id.to_owned(),
                code,
                false,
                vec!["manifest SHA-256 digest mismatch".to_owned()],
            );
        }
        self.fencing_epoch = fencing_epoch;
        self.expected_manifest_sha256 = Some(manifest_sha256);
        self.state = RuntimeState::Stopped;
        self.ok_transition(
            request_id,
            vec!["install verified and staged".to_owned()],
            false,
            false,
            None,
        )
    }

    fn handle_start(
        &mut self,
        request_id: &str,
        fencing_epoch: u64,
        manifest_sha256: Option<&str>,
        whpx_available: bool,
    ) -> StateTransition {
        if self.state == RuntimeState::Uninstalled {
            return self.error_transition(
                request_id.to_owned(),
                ErrorCode::PolicyDenied,
                false,
                vec!["cannot start an uninstalled runtime".to_owned()],
            );
        }
        if !whpx_available {
            return self.error_transition(
                request_id.to_owned(),
                ErrorCode::VirtualizationDisabled,
                false,
                vec!["WHPX virtualization is unavailable on this host".to_owned()],
            );
        }
        if let Err(code) = self.verify_manifest_digest(manifest_sha256) {
            return self.error_transition(
                request_id.to_owned(),
                code,
                false,
                vec!["manifest SHA-256 digest missing or mismatched".to_owned()],
            );
        }
        self.fencing_epoch = fencing_epoch;
        self.state = RuntimeState::Running;
        self.ok_transition(
            request_id,
            vec!["runtime started".to_owned()],
            true,
            false,
            None,
        )
    }

    fn ok_transition(
        &self,
        request_id: &str,
        diagnostics: Vec<String>,
        should_write_endpoints: bool,
        should_shutdown: bool,
        drain_timeout_ms: Option<u64>,
    ) -> StateTransition {
        StateTransition {
            response: RuntimeResponse::ok(
                request_id.to_owned(),
                self.installation_id.clone(),
                self.fencing_epoch,
                self.state,
                diagnostics,
            ),
            should_write_endpoints,
            should_shutdown,
            drain_timeout_ms,
        }
    }

    fn verify_manifest_digest(&self, supplied: Option<&str>) -> Result<(), ErrorCode> {
        let Some(ref expected) = self.expected_manifest_sha256 else {
            // Fail closed: reject start/install when no manifest digest is pinned.
            return Err(ErrorCode::DigestMismatch);
        };
        let Some(actual) = supplied else {
            return Err(ErrorCode::DigestMismatch);
        };
        if !is_valid_sha256_hex(actual) || !constant_time_eq(expected.as_bytes(), actual.as_bytes())
        {
            return Err(ErrorCode::DigestMismatch);
        }
        Ok(())
    }

    fn error_transition(
        &self,
        request_id: String,
        code: ErrorCode,
        retryable: bool,
        diagnostics: Vec<String>,
    ) -> StateTransition {
        StateTransition {
            response: RuntimeResponse::error(
                request_id,
                self.installation_id.clone(),
                self.fencing_epoch,
                self.state,
                code,
                retryable,
                diagnostics,
            ),
            should_write_endpoints: false,
            should_shutdown: false,
            drain_timeout_ms: None,
        }
    }
}

fn safe_id_or(candidate: &str, fallback: &str, validator: fn(&str) -> bool) -> String {
    if validator(candidate) {
        candidate.to_owned()
    } else {
        fallback.to_owned()
    }
}

fn constant_time_eq(a: &[u8], b: &[u8]) -> bool {
    if a.len() != b.len() {
        return false;
    }
    let mut diff = 0u8;
    for (&x, &y) in a.iter().zip(b.iter()) {
        diff |= x ^ y;
    }
    diff == 0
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
    use crate::protocol::{
        InstallPayload, ProbePayload, StartPayload, StopPayload, TopologyProfile,
    };
    use proptest::prelude::*;

    fn good_digest() -> String {
        "a".repeat(64)
    }

    fn bad_digest() -> String {
        "b".repeat(64)
    }

    #[test]
    fn rejects_wrong_installation_and_stale_epoch() {
        let mut sm = RuntimeStateMachine::new("inst-alpha");
        sm.set_expected_manifest_sha256(Some(good_digest()));

        let wrong_owner = RuntimeRequest::with_payload(
            "inst-beta",
            "req-1",
            5_000,
            1,
            &RequestPayload::Probe(ProbePayload {}),
        )
        .unwrap();
        let t = sm.handle_request(&wrong_owner, true);
        assert_eq!(t.response.error_code, ErrorCode::InstallationMismatch);
        assert!(!t.response.retryable);

        let epoch2 = RuntimeRequest::with_payload(
            "inst-alpha",
            "req-2",
            5_000,
            2,
            &RequestPayload::Start(StartPayload {
                topology_profile: TopologyProfile::CompanyLite,
                manifest_sha256: Some(good_digest()),
            }),
        )
        .unwrap();
        assert_eq!(
            sm.handle_request(&epoch2, true).response.error_code,
            ErrorCode::None
        );
        assert_eq!(sm.fencing_epoch(), 2);

        let stale = RuntimeRequest::with_payload(
            "inst-alpha",
            "req-3",
            5_000,
            1,
            &RequestPayload::Stop(StopPayload {
                drain_timeout_ms: 2_000,
            }),
        )
        .unwrap();
        let t = sm.handle_request(&stale, true);
        assert_eq!(t.response.error_code, ErrorCode::StaleFencingEpoch);
        assert!(!t.response.retryable);
        assert_eq!(sm.state(), RuntimeState::Running);
    }

    #[test]
    fn rejects_missing_or_mismatched_manifest_digest() {
        let mut sm = RuntimeStateMachine::new("inst-alpha");
        sm.set_expected_manifest_sha256(Some(good_digest()));

        let missing = RuntimeRequest::with_payload(
            "inst-alpha",
            "req-1",
            5_000,
            1,
            &RequestPayload::Start(StartPayload {
                topology_profile: TopologyProfile::CompanyLite,
                manifest_sha256: None,
            }),
        )
        .unwrap();
        let t1 = sm.handle_request(&missing, true);
        assert_eq!(t1.response.error_code, ErrorCode::DigestMismatch);
        assert!(!t1.response.retryable);

        let mismatched = RuntimeRequest::with_payload(
            "inst-alpha",
            "req-2",
            5_000,
            1,
            &RequestPayload::Install(InstallPayload {
                manifest_sha256: bad_digest(),
                topology_profile: TopologyProfile::Full6db,
            }),
        )
        .unwrap();
        let t2 = sm.handle_request(&mismatched, true);
        assert_eq!(t2.response.error_code, ErrorCode::DigestMismatch);
        assert!(!t2.response.retryable);
    }

    #[test]
    fn bounded_crash_restart_enters_degraded_after_three_in_window() {
        let mut sm = RuntimeStateMachine::new("inst-alpha");
        assert_eq!(sm.record_crash_and_should_restart(10), Ok(1));
        assert_eq!(sm.record_crash_and_should_restart(20), Ok(2));
        assert_eq!(sm.record_crash_and_should_restart(30), Ok(3));
        assert_eq!(
            sm.record_crash_and_should_restart(40),
            Err(ErrorCode::RetryBudgetExhausted)
        );
        assert_eq!(sm.state(), RuntimeState::Degraded);

        // Once the window rolls forward past 300s, restarts are allowed again.
        assert_eq!(sm.record_crash_and_should_restart(400), Ok(1));
    }

    #[test]
    fn fails_closed_when_expected_manifest_digest_is_unpinned() {
        let mut sm = RuntimeStateMachine::new("inst-alpha");
        let start = RuntimeRequest::with_payload(
            "inst-alpha",
            "req-1",
            5_000,
            1,
            &RequestPayload::Start(StartPayload {
                topology_profile: TopologyProfile::CompanyLite,
                manifest_sha256: Some(good_digest()),
            }),
        )
        .unwrap();
        let t = sm.handle_request(&start, true);
        assert_eq!(t.response.error_code, ErrorCode::DigestMismatch);
        assert_eq!(sm.state(), RuntimeState::Stopped);
        assert_eq!(sm.fencing_epoch(), 0);

        let install = RuntimeRequest::with_payload(
            "inst-alpha",
            "req-2",
            5_000,
            1,
            &RequestPayload::Install(InstallPayload {
                manifest_sha256: good_digest(),
                topology_profile: TopologyProfile::CompanyLite,
            }),
        )
        .unwrap();
        assert_eq!(
            sm.handle_request(&install, true).response.error_code,
            ErrorCode::DigestMismatch
        );
    }

    #[test]
    fn guards_epoch_saturation_and_exempts_read_only_verbs() {
        let mut sm = RuntimeStateMachine::new("inst-alpha");
        sm.set_expected_manifest_sha256(Some(good_digest()));

        let max_ep = RuntimeRequest::with_payload(
            "inst-alpha",
            "req-max",
            5_000,
            u64::MAX,
            &RequestPayload::Start(StartPayload {
                topology_profile: TopologyProfile::CompanyLite,
                manifest_sha256: Some(good_digest()),
            }),
        )
        .unwrap();
        assert_eq!(
            sm.handle_request(&max_ep, true).response.error_code,
            ErrorCode::PolicyDenied
        );
        assert_eq!(sm.fencing_epoch(), 0);

        let normal = RuntimeRequest::with_payload(
            "inst-alpha",
            "req-start",
            5_000,
            5,
            &RequestPayload::Start(StartPayload {
                topology_profile: TopologyProfile::CompanyLite,
                manifest_sha256: Some(good_digest()),
            }),
        )
        .unwrap();
        assert_eq!(
            sm.handle_request(&normal, true).response.error_code,
            ErrorCode::None
        );

        let stale_status = RuntimeRequest::with_payload(
            "inst-alpha",
            "req-status",
            5_000,
            0,
            &RequestPayload::Status(crate::protocol::StatusPayload {}),
        )
        .unwrap();
        assert_eq!(
            sm.handle_request(&stale_status, true).response.error_code,
            ErrorCode::None
        );

        let stale_probe = RuntimeRequest::with_payload(
            "inst-alpha",
            "req-probe",
            5_000,
            0,
            &RequestPayload::Probe(ProbePayload {}),
        )
        .unwrap();
        assert_eq!(
            sm.handle_request(&stale_probe, true).response.error_code,
            ErrorCode::None
        );
    }

    #[test]
    fn enforces_lifecycle_guards_and_caps_cancelled_ids() {
        let mut sm = RuntimeStateMachine::new("inst-alpha");
        sm.set_expected_manifest_sha256(Some(good_digest()));

        let start = RuntimeRequest::with_payload(
            "inst-alpha",
            "req-1",
            5_000,
            1,
            &RequestPayload::Start(StartPayload {
                topology_profile: TopologyProfile::CompanyLite,
                manifest_sha256: Some(good_digest()),
            }),
        )
        .unwrap();
        assert_eq!(
            sm.handle_request(&start, true).response.error_code,
            ErrorCode::None
        );

        // Install while Running is rejected.
        let install = RuntimeRequest::with_payload(
            "inst-alpha",
            "req-2",
            5_000,
            2,
            &RequestPayload::Install(InstallPayload {
                manifest_sha256: good_digest(),
                topology_profile: TopologyProfile::CompanyLite,
            }),
        )
        .unwrap();
        assert_eq!(
            sm.handle_request(&install, true).response.error_code,
            ErrorCode::PolicyDenied
        );
        assert_eq!(sm.state(), RuntimeState::Running);

        // Repair while Running flags should_shutdown.
        let repair = RuntimeRequest::with_payload(
            "inst-alpha",
            "req-3",
            5_000,
            2,
            &RequestPayload::Repair(crate::protocol::RepairPayload {
                repair_target: crate::protocol::RepairTarget::ServiceState,
                manifest_sha256: Some(good_digest()),
            }),
        )
        .unwrap();
        let rep_t = sm.handle_request(&repair, true);
        assert_eq!(rep_t.response.error_code, ErrorCode::None);
        assert!(rep_t.should_shutdown);
        assert_eq!(sm.state(), RuntimeState::Stopped);

        // Remove -> Start/Stop rejected from Uninstalled.
        let remove = RuntimeRequest::with_payload(
            "inst-alpha",
            "req-4",
            5_000,
            3,
            &RequestPayload::Remove(crate::protocol::RemovePayload {
                confirm_installation_id: "inst-alpha".to_owned(),
                delete_user_data: false,
            }),
        )
        .unwrap();
        assert_eq!(
            sm.handle_request(&remove, true).response.error_code,
            ErrorCode::None
        );
        assert_eq!(sm.state(), RuntimeState::Uninstalled);
        assert_eq!(
            sm.handle_request(&start, true).response.error_code,
            ErrorCode::StaleFencingEpoch
        );
        let start_new = RuntimeRequest::with_payload(
            "inst-alpha",
            "req-5",
            5_000,
            4,
            &RequestPayload::Start(StartPayload {
                topology_profile: TopologyProfile::CompanyLite,
                manifest_sha256: Some(good_digest()),
            }),
        )
        .unwrap();
        assert_eq!(
            sm.handle_request(&start_new, true).response.error_code,
            ErrorCode::PolicyDenied
        );
        let stop_new = RuntimeRequest::with_payload(
            "inst-alpha",
            "req-6",
            5_000,
            4,
            &RequestPayload::Stop(StopPayload {
                drain_timeout_ms: 2_000,
            }),
        )
        .unwrap();
        assert_eq!(
            sm.handle_request(&stop_new, true).response.error_code,
            ErrorCode::PolicyDenied
        );
    }

    #[test]
    fn rejects_repair_when_uninstalled() {
        let mut sm = RuntimeStateMachine::new("inst-alpha");
        sm.set_expected_manifest_sha256(Some(good_digest()));
        let remove = RuntimeRequest::with_payload(
            "inst-alpha",
            "req-1",
            5_000,
            1,
            &RequestPayload::Remove(crate::protocol::RemovePayload {
                confirm_installation_id: "inst-alpha".to_owned(),
                delete_user_data: false,
            }),
        )
        .unwrap();
        assert_eq!(
            sm.handle_request(&remove, true).response.error_code,
            ErrorCode::None
        );
        assert_eq!(sm.state(), RuntimeState::Uninstalled);

        let repair = RuntimeRequest::with_payload(
            "inst-alpha",
            "req-2",
            5_000,
            2,
            &RequestPayload::Repair(crate::protocol::RepairPayload {
                repair_target: crate::protocol::RepairTarget::ServiceState,
                manifest_sha256: Some(good_digest()),
            }),
        )
        .unwrap();
        assert_eq!(
            sm.handle_request(&repair, true).response.error_code,
            ErrorCode::PolicyDenied
        );
        assert_eq!(sm.state(), RuntimeState::Uninstalled);
    }

    #[test]
    fn cancelled_request_ids_ring_stays_bounded() {
        let mut sm = RuntimeStateMachine::new("inst-alpha");
        for i in 0..(MAX_CANCELLED_REQUEST_IDS + 20) {
            let c = RuntimeRequest::with_payload(
                "inst-alpha",
                format!("c-{i}"),
                5_000,
                5,
                &RequestPayload::Cancel(crate::protocol::CancelPayload {
                    target_request_id: format!("target-{i}"),
                }),
            )
            .unwrap();
            let _ = sm.handle_request(&c, true);
        }
        assert!(!sm.is_cancelled("target-0"));
        assert!(sm.is_cancelled(&format!("target-{}", MAX_CANCELLED_REQUEST_IDS + 19)));
    }

    #[test]
    fn virtualization_disabled_fails_fast_non_retryable() {
        let mut sm = RuntimeStateMachine::new("inst-alpha");
        sm.set_expected_manifest_sha256(Some(good_digest()));
        let req = RuntimeRequest::with_payload(
            "inst-alpha",
            "req-1",
            5_000,
            1,
            &RequestPayload::Start(StartPayload {
                topology_profile: TopologyProfile::CompanyLite,
                manifest_sha256: Some(good_digest()),
            }),
        )
        .unwrap();
        let t = sm.handle_request(&req, false);
        assert_eq!(t.response.error_code, ErrorCode::VirtualizationDisabled);
        assert!(!t.response.retryable);
    }

    proptest! {
        #[test]
        fn fencing_epoch_never_moves_backward(epochs in proptest::collection::vec(0u64..100, 1..40)) {
            let mut sm = RuntimeStateMachine::new("inst-prop");
            sm.set_expected_manifest_sha256(Some(good_digest()));
            let mut prev = 0u64;
            for (i, ep) in epochs.into_iter().enumerate() {
                let req = RuntimeRequest::with_payload(
                    "inst-prop",
                    format!("req-{i}"),
                    5_000,
                    ep,
                    &RequestPayload::Start(StartPayload {
                        topology_profile: TopologyProfile::CompanyLite,
                        manifest_sha256: Some(good_digest()),
                    }),
                ).unwrap();
                let t = sm.handle_request(&req, true);
                if ep < prev {
                    prop_assert_eq!(t.response.error_code, ErrorCode::StaleFencingEpoch);
                }
                prop_assert!(sm.fencing_epoch() >= prev);
                prev = sm.fencing_epoch();
            }
        }
    }
}

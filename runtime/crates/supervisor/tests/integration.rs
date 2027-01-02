#![forbid(unsafe_code)]
#![allow(
    clippy::unwrap_used,
    clippy::expect_used,
    clippy::panic,
    clippy::indexing_slicing
)]

use std::io::Write;
use std::sync::Mutex;
use std::time::{Duration, Instant};

use runtime_core::{
    encode_frame, read_frame, write_frame, ErrorCode, ProbePayload, RequestPayload, ResponseStatus,
    RuntimeRequest, RuntimeResponse, RuntimeState, RuntimeStateMachine, StartPayload,
    StatusPayload, StopPayload, TopologyProfile, MAX_FRAME_BYTES,
};
use runtime_windows::{pipe_name_for_install, read_endpoints, request_shutdown, PipeConnection};
use supervisor::{
    run_probe_oneshot, SupervisorConfig, SupervisorError, SupervisorService, LOCK_FILENAME,
};

static SERVE_TEST_LOCK: Mutex<()> = Mutex::new(());

fn send_req(client: &mut PipeConnection, req: &RuntimeRequest) -> RuntimeResponse {
    write_frame(client, &serde_json::to_vec(req).unwrap()).unwrap();
    let raw = read_frame(client).unwrap();
    serde_json::from_slice(&raw).unwrap()
}

fn good_digest() -> String {
    "a".repeat(64)
}

#[test]
fn stale_lock_file_on_disk_does_not_block_startup() {
    let dir = tempfile::tempdir().unwrap();
    let lock_path = dir.path().join(LOCK_FILENAME);
    // Simulate a leftover stale PID file from a crashed process (no open handle).
    std::fs::write(&lock_path, b"999999").unwrap();

    let id = format!("stale-{}", uuid::Uuid::new_v4());
    let cfg = SupervisorConfig::new(id, dir.path());
    let svc = SupervisorService::bind(cfg).unwrap();
    assert_eq!(svc.state(), RuntimeState::Stopped);
}

#[test]
fn double_launch_fails_with_ownership_lock_conflict() {
    let dir = tempfile::tempdir().unwrap();
    let id = format!("dup-{}", uuid::Uuid::new_v4());
    let cfg1 = SupervisorConfig::new(&id, dir.path());
    let cfg2 = SupervisorConfig::new(&id, dir.path());
    let _first = SupervisorService::bind(cfg1).unwrap();
    let err = SupervisorService::bind(cfg2).err().unwrap();
    assert!(matches!(
        err,
        SupervisorError::Lock(runtime_windows::LockError::OwnershipLockConflict { .. })
    ));
}

#[test]
fn crash_restart_backoff_transitions_to_degraded() {
    let mut sm = RuntimeStateMachine::new("inst-backoff");
    assert_eq!(sm.record_crash_and_should_restart(0), Ok(1));
    assert_eq!(sm.record_crash_and_should_restart(60), Ok(2));
    assert_eq!(sm.record_crash_and_should_restart(120), Ok(3));
    assert_eq!(
        sm.record_crash_and_should_restart(180),
        Err(ErrorCode::RetryBudgetExhausted)
    );
    assert_eq!(sm.state(), RuntimeState::Degraded);
}

fn verify_session_one_gates(
    pipe_name: &str,
    install_id: &str,
    data_dir: &std::path::Path,
    whpx_on_host: bool,
) {
    let mut client = PipeConnection::connect(pipe_name).unwrap();

    // Wrong installation ID
    let wrong_id = RuntimeRequest::with_payload(
        "wrong-install",
        "req-wrong",
        5_000,
        1,
        &RequestPayload::Probe(ProbePayload {}),
    )
    .unwrap();
    let r = send_req(&mut client, &wrong_id);
    assert_eq!(r.error_code, ErrorCode::InstallationMismatch);
    assert!(!r.retryable);

    // Unsupported protocol version 2.0
    let mut v2 = RuntimeRequest::with_payload(
        install_id,
        "req-v2",
        5_000,
        1,
        &RequestPayload::Probe(ProbePayload {}),
    )
    .unwrap();
    v2.protocol_major = 2;
    let r = send_req(&mut client, &v2);
    assert_eq!(r.status, ResponseStatus::RejectedVersion);
    assert_eq!(r.error_code, ErrorCode::UnsupportedProtocolVersion);

    // Unknown mutating field on request envelope
    let unknown_json = serde_json::json!({
        "protocol_major": 1,
        "protocol_minor": 0,
        "installation_id": install_id,
        "request_id": "req-unknown",
        "deadline_ms": 5000,
        "fencing_epoch": 1,
        "verb": "probe",
        "payload": {},
        "sneaky": true
    });
    write_frame(&mut client, &serde_json::to_vec(&unknown_json).unwrap()).unwrap();
    let r: RuntimeResponse = serde_json::from_slice(&read_frame(&mut client).unwrap()).unwrap();
    assert_eq!(r.error_code, ErrorCode::InvalidRequest);

    // Oversized (> 1 MiB) header followed by valid second frame body:
    // server must disconnect immediately so the second frame is never executed.
    let mut oversized_and_second = (u32::try_from(MAX_FRAME_BYTES + 1).unwrap())
        .to_be_bytes()
        .to_vec();
    let second_stop = RuntimeRequest::with_payload(
        install_id,
        "req-sneaky-stop",
        5_000,
        99,
        &RequestPayload::Stop(StopPayload {
            drain_timeout_ms: 2_000,
        }),
    )
    .unwrap();
    oversized_and_second
        .extend_from_slice(&encode_frame(&serde_json::to_vec(&second_stop).unwrap()).unwrap());
    client.write_all(&oversized_and_second).unwrap();
    client.flush().unwrap();
    let r: RuntimeResponse = serde_json::from_slice(&read_frame(&mut client).unwrap()).unwrap();
    assert_eq!(r.error_code, ErrorCode::PayloadTooLarge);
    // Session must be closed after PayloadTooLarge.
    let follow_up = read_frame(&mut client);
    assert!(
        follow_up.is_err(),
        "server must disconnect after PayloadTooLarge"
    );
    drop(client);

    // Reconnect and confirm the second frame was NOT executed (still Stopped, epoch 0).
    let mut client = PipeConnection::connect(pipe_name).unwrap();
    let status = RuntimeRequest::with_payload(
        install_id,
        "req-after-oversize",
        5_000,
        0,
        &RequestPayload::Status(StatusPayload {}),
    )
    .unwrap();
    let r_status = send_req(&mut client, &status);
    assert_eq!(r_status.status, ResponseStatus::Ok);
    assert_eq!(r_status.state, RuntimeState::Stopped);
    assert_eq!(r_status.fencing_epoch, 0);

    // Start (writes runtime-endpoints.json atomically when WHPX is available)
    let start = RuntimeRequest::with_payload(
        install_id,
        "req-start",
        5_000,
        5,
        &RequestPayload::Start(StartPayload {
            topology_profile: TopologyProfile::CompanyLite,
            manifest_sha256: Some(good_digest()),
        }),
    )
    .unwrap();
    let r = send_req(&mut client, &start);
    if whpx_on_host {
        assert_eq!(r.status, ResponseStatus::Ok);
        assert_eq!(r.state, RuntimeState::Running);
        let persisted = read_endpoints(data_dir).unwrap();
        assert_eq!(r.endpoints, Some(persisted));
    } else {
        assert_eq!(r.error_code, ErrorCode::VirtualizationDisabled);
    }
}

fn verify_session_two_reconnect(pipe_name: &str, install_id: &str, whpx_on_host: bool) {
    let mut client = PipeConnection::connect(pipe_name).unwrap();

    let status = RuntimeRequest::with_payload(
        install_id,
        "req-status",
        5_000,
        if whpx_on_host { 5 } else { 0 },
        &RequestPayload::Status(StatusPayload {}),
    )
    .unwrap();
    let r = send_req(&mut client, &status);
    assert_eq!(r.status, ResponseStatus::Ok);
    if whpx_on_host {
        assert_eq!(r.state, RuntimeState::Running);

        // Stale fencing epoch (4 < 5)
        let stale = RuntimeRequest::with_payload(
            install_id,
            "req-stale",
            5_000,
            4,
            &RequestPayload::Stop(StopPayload {
                drain_timeout_ms: 2_000,
            }),
        )
        .unwrap();
        let r_stale = send_req(&mut client, &stale);
        assert_eq!(r_stale.error_code, ErrorCode::StaleFencingEpoch);
        assert!(!r_stale.retryable);
    }

    // Graceful explicit stop
    let stop = RuntimeRequest::with_payload(
        install_id,
        "req-stop",
        5_000,
        6,
        &RequestPayload::Stop(StopPayload {
            drain_timeout_ms: 2_000,
        }),
    )
    .unwrap();
    let r_stop = send_req(&mut client, &stop);
    assert_eq!(r_stop.status, ResponseStatus::Ok);
    assert_eq!(r_stop.state, RuntimeState::Stopped);
}

#[test]
fn live_pipe_end_to_end_detach_reconnect_and_security_gates() {
    let _guard = SERVE_TEST_LOCK
        .lock()
        .unwrap_or_else(std::sync::PoisonError::into_inner);
    let dir = tempfile::tempdir().unwrap();
    let data_dir = dir.path().to_path_buf();
    let install_id = format!("e2e-{}", uuid::Uuid::new_v4().simple());
    let pipe_name = pipe_name_for_install(&install_id);

    let mut cfg = SupervisorConfig::new(&install_id, &data_dir);
    cfg.pipe_name = pipe_name.clone();
    cfg.expected_manifest_sha256 = Some(good_digest());

    let mut svc = SupervisorService::bind(cfg).unwrap();
    let whpx_on_host = runtime_windows::probe_whpx_available();

    let server_thread = std::thread::spawn(move || {
        svc.serve_until_stop().unwrap();
    });

    verify_session_one_gates(&pipe_name, &install_id, &data_dir, whpx_on_host);
    // Client 1 is now dropped (detached). Supervisor must stay alive!
    verify_session_two_reconnect(&pipe_name, &install_id, whpx_on_host);

    server_thread.join().unwrap();

    // Lock must be released after graceful stop!
    let mut cfg_reacquire = SupervisorConfig::new(&install_id, &data_dir);
    cfg_reacquire.pipe_name = pipe_name;
    let _reacquired = SupervisorService::bind(cfg_reacquire).unwrap();
}

#[test]
fn probe_oneshot_produces_valid_secret_free_json() {
    let dir = tempfile::tempdir().unwrap();
    let resp = run_probe_oneshot(dir.path());
    assert_eq!(resp.status, ResponseStatus::Ok);
    assert_eq!(resp.error_code, ErrorCode::None);
    assert!(resp.probe_snapshot.is_some());
    let json = serde_json::to_string(&resp).unwrap();
    assert!(!json.contains("sk-"));
    assert!(!json.contains("S-1-5-"));
}

#[test]
fn canonical_service_manifests_validate_and_plan_drain() {
    let root =
        std::path::PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../../contracts/runtime/v1");
    let company_lite = root.join("service-manifest.company-lite.json");
    let full_6db = root.join("service-manifest.full-6db.json");

    let cl_summary = supervisor::validate_manifest_file(&company_lite).unwrap();
    assert_eq!(cl_summary.profile, TopologyProfile::CompanyLite);
    assert_eq!(cl_summary.resident_services, 14);
    assert_eq!(cl_summary.enabled_services, 13);
    assert_eq!(cl_summary.resident_memory_mb, 5_184);
    assert_eq!(cl_summary.vm_memory_cap_mb, 5_888);
    assert_eq!(cl_summary.hard_max_vm_memory_mb, 6_144);
    assert_eq!(cl_summary.migration_owner, "orchestrator");
    assert_eq!(cl_summary.scheduler_owner.as_deref(), Some("orchestrator"));
    assert!(cl_summary.hermetic_verified);

    let full_summary = supervisor::validate_manifest_file(&full_6db).unwrap();
    assert_eq!(full_summary.profile, TopologyProfile::Full6db);
    assert_eq!(full_summary.resident_services, 17);
    assert!(full_summary.vm_memory_cap_mb <= full_summary.hard_max_vm_memory_mb);
    assert!(full_summary.hermetic_verified);

    let drain = supervisor::plan_drain_file(&company_lite).unwrap();
    assert_eq!(drain.total_budget_ms, 30_000);
    assert_eq!(drain.phases.len(), 5);
    assert_eq!(drain.phases[2].services.len(), 0);

    let full_drain = supervisor::plan_drain_file(&full_6db).unwrap();
    assert_eq!(full_drain.total_budget_ms, 30_000);
    assert_eq!(full_drain.phases.len(), 5);
}

#[test]
fn unpinned_supervisor_rejects_start_and_custom_pipe_requires_prefix() {
    let _guard = SERVE_TEST_LOCK
        .lock()
        .unwrap_or_else(std::sync::PoisonError::into_inner);
    let dir = tempfile::tempdir().unwrap();
    let install_id = format!("unpin-{}", uuid::Uuid::new_v4().simple());

    let mut bad_cfg = SupervisorConfig::new(&install_id, dir.path());
    bad_cfg.pipe_name = r"\\.\pipe\not-allowed".to_owned();
    assert!(matches!(
        SupervisorService::bind(bad_cfg).err().unwrap(),
        SupervisorError::InvalidPipeName(_)
    ));

    let pipe_name = pipe_name_for_install(&install_id);
    let mut cfg = SupervisorConfig::new(&install_id, dir.path());
    cfg.pipe_name = pipe_name.clone();
    // expected_manifest_sha256 intentionally left None -> must fail closed.
    let mut svc = SupervisorService::bind(cfg).unwrap();
    let server = std::thread::spawn(move || svc.serve_until_stop().unwrap());

    let mut client = PipeConnection::connect(&pipe_name).unwrap();
    let start = RuntimeRequest::with_payload(
        &install_id,
        "req-start",
        5_000,
        1,
        &RequestPayload::Start(StartPayload {
            topology_profile: TopologyProfile::CompanyLite,
            manifest_sha256: Some(good_digest()),
        }),
    )
    .unwrap();
    let r = send_req(&mut client, &start);
    assert_eq!(r.error_code, ErrorCode::DigestMismatch);
    assert_eq!(r.state, RuntimeState::Stopped);
    assert_eq!(r.fencing_epoch, 0);

    let stop = RuntimeRequest::with_payload(
        &install_id,
        "req-stop",
        5_000,
        1,
        &RequestPayload::Stop(StopPayload {
            drain_timeout_ms: 2_000,
        }),
    )
    .unwrap();
    let _ = send_req(&mut client, &stop);
    server.join().unwrap();
}

#[test]
fn start_endpoint_write_failure_rolls_back_state_and_epoch() {
    let _guard = SERVE_TEST_LOCK
        .lock()
        .unwrap_or_else(std::sync::PoisonError::into_inner);
    let dir = tempfile::tempdir().unwrap();
    let install_id = format!("rb-{}", uuid::Uuid::new_v4().simple());
    let pipe_name = pipe_name_for_install(&install_id);
    // Create a directory at runtime-endpoints.json so atomic rename fails.
    std::fs::create_dir_all(dir.path().join("runtime-endpoints.json")).unwrap();

    let mut cfg = SupervisorConfig::new(&install_id, dir.path());
    cfg.pipe_name = pipe_name.clone();
    cfg.expected_manifest_sha256 = Some(good_digest());
    let whpx_on_host = runtime_windows::probe_whpx_available();
    let mut svc = SupervisorService::bind(cfg).unwrap();
    let server = std::thread::spawn(move || svc.serve_until_stop().unwrap());

    let mut client = PipeConnection::connect(&pipe_name).unwrap();
    let start = RuntimeRequest::with_payload(
        &install_id,
        "req-start-fail",
        5_000,
        7,
        &RequestPayload::Start(StartPayload {
            topology_profile: TopologyProfile::CompanyLite,
            manifest_sha256: Some(good_digest()),
        }),
    )
    .unwrap();
    let r = send_req(&mut client, &start);
    if whpx_on_host {
        assert_eq!(r.error_code, ErrorCode::InternalError);
    } else {
        assert_eq!(r.error_code, ErrorCode::VirtualizationDisabled);
    }
    assert_eq!(r.state, RuntimeState::Stopped);
    assert_eq!(r.fencing_epoch, 0);

    let status = RuntimeRequest::with_payload(
        &install_id,
        "req-status",
        5_000,
        0,
        &RequestPayload::Status(StatusPayload {}),
    )
    .unwrap();
    let rs = send_req(&mut client, &status);
    assert_eq!(rs.state, RuntimeState::Stopped);
    assert_eq!(rs.fencing_epoch, 0);

    let stop = RuntimeRequest::with_payload(
        &install_id,
        "req-stop",
        5_000,
        1,
        &RequestPayload::Stop(StopPayload {
            drain_timeout_ms: 2_000,
        }),
    )
    .unwrap();
    let _ = send_req(&mut client, &stop);
    server.join().unwrap();
}

#[test]
fn idle_client_and_sequential_serve_runs_exit_cleanly_on_shutdown() {
    let _guard = SERVE_TEST_LOCK
        .lock()
        .unwrap_or_else(std::sync::PoisonError::into_inner);
    let dir = tempfile::tempdir().unwrap();
    let install_id = format!("seq-{}", uuid::Uuid::new_v4().simple());
    let pipe_name = pipe_name_for_install(&install_id);

    let mut cfg = SupervisorConfig::new(&install_id, dir.path());
    cfg.pipe_name = pipe_name.clone();
    let mut svc = SupervisorService::bind(cfg).unwrap();

    // Run 1: connect an idle client that sends nothing, then trigger shutdown signal.
    let pn = pipe_name.clone();
    let t1 = std::thread::spawn(move || {
        let _idle = PipeConnection::connect(&pn).unwrap();
        std::thread::sleep(Duration::from_millis(120));
        request_shutdown();
        std::thread::sleep(Duration::from_millis(300));
    });
    let start1 = Instant::now();
    svc.serve_until_stop().unwrap();
    assert!(
        start1.elapsed() < Duration::from_secs(3),
        "idle client must not block serve_until_stop shutdown"
    );
    t1.join().unwrap();

    // Run 2: sequential serve_until_stop must reset the sticky flag and stay alive until stopped.
    let id2 = install_id.clone();
    let pn2 = pipe_name;
    let t2 = std::thread::spawn(move || {
        std::thread::sleep(Duration::from_millis(120));
        let mut client = PipeConnection::connect(&pn2).unwrap();
        let stop = RuntimeRequest::with_payload(
            &id2,
            "req-stop-2",
            5_000,
            1,
            &RequestPayload::Stop(StopPayload {
                drain_timeout_ms: 2_000,
            }),
        )
        .unwrap();
        let r = send_req(&mut client, &stop);
        assert_eq!(r.status, ResponseStatus::Ok);
    });
    let start2 = Instant::now();
    svc.serve_until_stop().unwrap();
    assert!(start2.elapsed() >= Duration::from_millis(80));
    t2.join().unwrap();
}

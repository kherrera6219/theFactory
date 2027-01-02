#![forbid(unsafe_code)]
#![allow(
    clippy::unwrap_used,
    clippy::expect_used,
    clippy::panic,
    clippy::indexing_slicing
)]

use std::fmt::Write as _;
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

fn write_test_octal(buf: &mut [u8], val: u64) {
    let width = buf.len() - 1;
    let formatted = format!("{val:0width$o}\0");
    buf.copy_from_slice(formatted.as_bytes());
}

fn build_test_tar(entries: &[(&str, u8, &[u8], &str)]) -> Vec<u8> {
    let mut out = Vec::new();
    for &(name, typeflag, data, linkname) in entries {
        let mut h = [0u8; 512];
        h[..name.len()].copy_from_slice(name.as_bytes());
        write_test_octal(&mut h[100..108], 0o644);
        write_test_octal(&mut h[108..116], 65_534);
        write_test_octal(&mut h[116..124], 65_534);
        write_test_octal(&mut h[124..136], data.len() as u64);
        write_test_octal(&mut h[136..148], 0);
        h[148..156].fill(b' ');
        h[156] = typeflag;
        h[157..157 + linkname.len()].copy_from_slice(linkname.as_bytes());
        h[257..263].copy_from_slice(b"ustar\0");
        h[263..265].copy_from_slice(b"00");
        let sum: u64 = h.iter().map(|&b| u64::from(b)).sum();
        let chksum = format!("{sum:06o}\0 ");
        h[148..156].copy_from_slice(chksum.as_bytes());
        out.extend_from_slice(&h);
        out.extend_from_slice(data);
        let pad = (512 - (data.len() % 512)) % 512;
        out.resize(out.len() + pad, 0);
    }
    out.resize(out.len() + 1024, 0);
    out
}

#[test]
fn cli_validate_job_accepts_valid_and_rejects_nested_virt() {
    let exe = env!("CARGO_BIN_EXE_thefactory-supervisor");
    let dir = tempfile::tempdir().unwrap();

    let valid_job = serde_json::json!({
        "schema_version": "1.0.0",
        "job_id": "job-cli-01",
        "workspace_id": "ws-cli-01",
        "installation_id": "inst-cli-01",
        "topology": "sibling_vm",
        "mode": "single_service",
        "pack_id": "rust-1.101",
        "toolchain_digest": format!("sha256:{}", "b".repeat(64)),
        "input_snapshot_path": "snapshots/ws-cli-01/input.tar",
        "resources": {
            "uid": 65_534,
            "gid": 65_534,
            "swap_mb": 0,
            "pids_max": 256,
            "nofile_soft": 1_024,
            "nofile_hard": 2_048,
            "nproc": 512,
            "core_bytes": 0,
            "fsize_mb": 64,
            "tmp_mb": 64,
            "tmp_exec": true,
            "vcpus": 2,
            "memory_mb": 1_024,
            "timeout_seconds": 60,
            "max_output_bytes": 4_194_304
        },
        "network": {
            "mode": "zero_nics",
            "default_gateway": false,
            "nat_enabled": false,
            "allow_external_dns": false,
            "deny_cidrs": [],
            "dns_names": []
        },
        "services": [{ "name": "runner", "memory_mb": 512 }],
        "live_preview": {
            "transport": "vsock_loopback",
            "guest_port": 3_000,
            "ttl_seconds": 120
        }
    });
    let valid_job_path = dir.path().join("valid-job.json");
    std::fs::write(&valid_job_path, serde_json::to_vec(&valid_job).unwrap()).unwrap();
    let ok_job = std::process::Command::new(exe)
        .args(["--validate-job", valid_job_path.to_str().unwrap()])
        .output()
        .unwrap();
    assert!(
        ok_job.status.success(),
        "expected success: {}",
        String::from_utf8_lossy(&ok_job.stderr)
    );
    let parsed_job: runtime_core::JobDescriptor = serde_json::from_slice(&ok_job.stdout).unwrap();
    assert_eq!(parsed_job.job_id, "job-cli-01");

    let mut bad_job = valid_job;
    bad_job["topology"] = serde_json::json!("nested_vm");
    let bad_job_path = dir.path().join("bad-job.json");
    std::fs::write(&bad_job_path, serde_json::to_vec(&bad_job).unwrap()).unwrap();
    let fail_job = std::process::Command::new(exe)
        .args(["--validate-job", bad_job_path.to_str().unwrap()])
        .output()
        .unwrap();
    assert!(!fail_job.status.success());
}

#[test]
fn cli_extract_quarantine_accepts_clean_tar_and_rejects_symlink() {
    let exe = env!("CARGO_BIN_EXE_thefactory-supervisor");
    let dir = tempfile::tempdir().unwrap();

    let good_tar_path = dir.path().join("good.tar");
    let good_dest = dir.path().join("q-good");
    std::fs::write(
        &good_tar_path,
        build_test_tar(&[("out/", b'5', b"", ""), ("out/result.txt", b'0', b"ok", "")]),
    )
    .unwrap();
    let ok_tar = std::process::Command::new(exe)
        .args([
            "--extract-quarantine",
            good_tar_path.to_str().unwrap(),
            good_dest.to_str().unwrap(),
        ])
        .output()
        .unwrap();
    assert!(
        ok_tar.status.success(),
        "expected success: {}",
        String::from_utf8_lossy(&ok_tar.stderr)
    );
    let receipt: runtime_core::QuarantineReceipt = serde_json::from_slice(&ok_tar.stdout).unwrap();
    assert_eq!(receipt.file_count, 1);
    assert_eq!(
        std::fs::read(good_dest.join("out/result.txt")).unwrap(),
        b"ok"
    );

    let evil_tar_path = dir.path().join("evil.tar");
    let evil_dest = dir.path().join("q-evil");
    std::fs::write(
        &evil_tar_path,
        build_test_tar(&[("escape", b'2', b"", "/etc/passwd")]),
    )
    .unwrap();
    let fail_tar = std::process::Command::new(exe)
        .args([
            "--extract-quarantine",
            evil_tar_path.to_str().unwrap(),
            evil_dest.to_str().unwrap(),
        ])
        .output()
        .unwrap();
    assert!(!fail_tar.status.success());
}

#[test]
fn cli_reconcile_orphans_cleans_job_artifacts_only() {
    let exe = env!("CARGO_BIN_EXE_thefactory-supervisor");
    let dir = tempfile::tempdir().unwrap();

    let staging = dir.path().join("staging");
    std::fs::create_dir_all(staging.join("job-orphan-1")).unwrap();
    std::fs::write(staging.join("job-orphan-1/disk.vhdx"), b"leftover").unwrap();
    std::fs::write(staging.join("job-orphan-2.state.json"), b"{}").unwrap();
    std::fs::write(staging.join("keep.txt"), b"keep").unwrap();
    let mut reg = runtime_core::JobVmRegistry::new();
    reg.register_staged("orphan-1", "ws1", "inst1", 1).unwrap();
    reg.transition("orphan-1", runtime_core::JobVmState::Running, 2)
        .unwrap();
    reg.save_atomic(&staging.join(runtime_core::JOB_REGISTRY_FILENAME))
        .unwrap();

    let ok_reconcile = std::process::Command::new(exe)
        .args(["--reconcile-orphans", staging.to_str().unwrap()])
        .output()
        .unwrap();
    assert!(
        ok_reconcile.status.success(),
        "expected success: {}",
        String::from_utf8_lossy(&ok_reconcile.stderr)
    );
    let report: runtime_core::OrphanReconciliationReport =
        serde_json::from_slice(&ok_reconcile.stdout).unwrap();
    assert_eq!(report.removed_dirs, vec!["job-orphan-1"]);
    assert_eq!(report.removed_files, vec!["job-orphan-2.state.json"]);
    assert_eq!(report.transitioned_to_destroyed, vec!["orphan-1"]);
    assert!(staging.join("keep.txt").exists());
    assert!(!staging.join("job-orphan-1").exists());
}

#[test]
fn cli_validate_migration_state_enforces_consistency_and_cutover_timestamp() {
    let exe = env!("CARGO_BIN_EXE_thefactory-supervisor");
    let dir = tempfile::tempdir().unwrap();
    let sha = "c".repeat(64);

    let valid_committed = serde_json::json!({
        "schema_version": "1.0.0",
        "installation_id": "inst-mig-01",
        "phase": "committed",
        "consistency": "application_consistent",
        "archive_manifest_sha256": sha,
        "cutover_epoch": 1,
        "cutover_committed_at": "2027-01-02T08:05:00Z",
        "v3_terminal_seq": 100,
        "v3_terminal_hash": "d".repeat(64),
        "updated_at": "2027-01-02T08:05:00Z"
    });
    let valid_path = dir.path().join("valid-state.json");
    std::fs::write(&valid_path, serde_json::to_vec(&valid_committed).unwrap()).unwrap();
    let ok_out = std::process::Command::new(exe)
        .args(["--validate-migration-state", valid_path.to_str().unwrap()])
        .output()
        .unwrap();
    assert!(
        ok_out.status.success(),
        "expected success: {}",
        String::from_utf8_lossy(&ok_out.stderr)
    );
    let parsed: runtime_core::MigrationStateRecord =
        serde_json::from_slice(&ok_out.stdout).unwrap();
    assert_eq!(parsed.phase, runtime_core::MigrationPhase::Committed);
    assert_eq!(parsed.cutover_epoch, 1);

    // crash_consistent committed record must be rejected (AUD-21).
    let mut crash_committed = valid_committed.clone();
    crash_committed["consistency"] = serde_json::json!("crash_consistent");
    let crash_path = dir.path().join("crash-committed.json");
    std::fs::write(&crash_path, serde_json::to_vec(&crash_committed).unwrap()).unwrap();
    let fail_crash = std::process::Command::new(exe)
        .args(["--validate-migration-state", crash_path.to_str().unwrap()])
        .output()
        .unwrap();
    assert!(!fail_crash.status.success());

    // Pre-commit record with cutover_committed_at must be rejected (AUD-40).
    let mut premature = valid_committed;
    premature["phase"] = serde_json::json!("reconciling");
    let premature_path = dir.path().join("premature.json");
    std::fs::write(&premature_path, serde_json::to_vec(&premature).unwrap()).unwrap();
    let fail_premature = std::process::Command::new(exe)
        .args([
            "--validate-migration-state",
            premature_path.to_str().unwrap(),
        ])
        .output()
        .unwrap();
    assert!(!fail_premature.status.success());
}

#[test]
fn cli_check_workspace_fence_blocks_stale_v3_and_old_epoch() {
    let exe = env!("CARGO_BIN_EXE_thefactory-supervisor");
    let dir = tempfile::tempdir().unwrap();

    let lock = runtime_core::WorkspaceFenceLock {
        workspace_id: "ws-fence-01".to_owned(),
        owner: runtime_core::FenceOwner::V4,
        cutover_epoch: 2,
        acquired_at: "2027-01-02T08:05:00Z".to_owned(),
        archive_manifest_sha256: "e".repeat(64),
    };
    let fence_path = dir.path().join(runtime_core::WORKSPACE_FENCE_FILENAME);
    lock.save_atomic(&fence_path).unwrap();

    let ok_v4 = std::process::Command::new(exe)
        .args([
            "--check-workspace-fence",
            fence_path.to_str().unwrap(),
            "v4",
            "2",
        ])
        .output()
        .unwrap();
    assert!(
        ok_v4.status.success(),
        "expected success: {}",
        String::from_utf8_lossy(&ok_v4.stderr)
    );
    let summary: serde_json::Value = serde_json::from_slice(&ok_v4.stdout).unwrap();
    assert_eq!(summary["allowed"], serde_json::json!(true));

    // Stale v3 caller must be rejected once v4 owns the workspace.
    let fail_v3 = std::process::Command::new(exe)
        .args([
            "--check-workspace-fence",
            fence_path.to_str().unwrap(),
            "v3",
            "0",
        ])
        .output()
        .unwrap();
    assert!(!fail_v3.status.success());

    // Caller expecting epoch 3 against epoch 2 lock must be rejected.
    let fail_epoch = std::process::Command::new(exe)
        .args([
            "--check-workspace-fence",
            fence_path.to_str().unwrap(),
            "v4",
            "3",
        ])
        .output()
        .unwrap();
    assert!(!fail_epoch.status.success());
}

#[test]
fn cli_wrap_and_unwrap_dek_dpapi_roundtrip_and_reject_invalid() {
    let exe = env!("CARGO_BIN_EXE_thefactory-supervisor");
    let dir = tempfile::tempdir().unwrap();
    let mut dek_hex = String::with_capacity(64);
    for i in 0u8..32 {
        write!(&mut dek_hex, "{:02x}", i.wrapping_mul(11).wrapping_add(17)).unwrap();
    }

    let in_hex_path = dir.path().join("in.hex");
    let wrapped_path = dir.path().join("wrapped.dpapi");
    let out_hex_path = dir.path().join("out.hex");
    std::fs::write(&in_hex_path, &dek_hex).unwrap();

    let wrap_out = std::process::Command::new(exe)
        .args([
            "--wrap-dek-dpapi",
            in_hex_path.to_str().unwrap(),
            wrapped_path.to_str().unwrap(),
        ])
        .output()
        .unwrap();
    assert!(
        wrap_out.status.success(),
        "expected wrap success: {}",
        String::from_utf8_lossy(&wrap_out.stderr)
    );
    // Receipt stdout AND stderr must never echo secret hex.
    assert!(!String::from_utf8_lossy(&wrap_out.stdout).contains(&dek_hex));
    assert!(!String::from_utf8_lossy(&wrap_out.stderr).contains(&dek_hex));

    let unwrap_out = std::process::Command::new(exe)
        .args([
            "--unwrap-dek-dpapi",
            wrapped_path.to_str().unwrap(),
            out_hex_path.to_str().unwrap(),
        ])
        .output()
        .unwrap();
    assert!(
        unwrap_out.status.success(),
        "expected unwrap success: {}",
        String::from_utf8_lossy(&unwrap_out.stderr)
    );
    assert!(!String::from_utf8_lossy(&unwrap_out.stdout).contains(&dek_hex));
    assert!(!String::from_utf8_lossy(&unwrap_out.stderr).contains(&dek_hex));
    assert_eq!(std::fs::read_to_string(&out_hex_path).unwrap(), dek_hex);

    // Invalid hex, empty, whitespace-only, and UTF-8 BOM-prefixed inputs rejected with exit code 1.
    for (name, bytes) in [
        ("bad.hex", b"not-a-dek".to_vec()),
        ("empty.hex", Vec::new()),
        ("whitespace.hex", b"   \r\n\t  ".to_vec()),
        (
            "bom.hex",
            [b"\xEF\xBB\xBF".as_slice(), dek_hex.as_bytes()].concat(),
        ),
    ] {
        let bad_hex_path = dir.path().join(name);
        std::fs::write(&bad_hex_path, bytes).unwrap();
        let fail_wrap = std::process::Command::new(exe)
            .args([
                "--wrap-dek-dpapi",
                bad_hex_path.to_str().unwrap(),
                dir.path().join(format!("{name}.dpapi")).to_str().unwrap(),
            ])
            .output()
            .unwrap();
        assert_eq!(
            fail_wrap.status.code(),
            Some(1),
            "expected exit code 1 for {name}, got {:?}",
            fail_wrap.status.code()
        );
        assert!(!String::from_utf8_lossy(&fail_wrap.stdout).contains(&dek_hex));
        assert!(!String::from_utf8_lossy(&fail_wrap.stderr).contains(&dek_hex));
    }

    // Same input and output path rejected with exit code 1 without overwriting input.
    let same_fail = std::process::Command::new(exe)
        .args([
            "--wrap-dek-dpapi",
            in_hex_path.to_str().unwrap(),
            in_hex_path.to_str().unwrap(),
        ])
        .output()
        .unwrap();
    assert_eq!(same_fail.status.code(), Some(1));
    assert!(!String::from_utf8_lossy(&same_fail.stderr).contains(&dek_hex));
    assert_eq!(std::fs::read_to_string(&in_hex_path).unwrap(), dek_hex);

    // Tampered DPAPI blob rejected with exit code 1 and no secret leakage.
    let mut tampered = std::fs::read(&wrapped_path).unwrap();
    if let Some(last) = tampered.last_mut() {
        *last ^= 0xFF;
    }
    let tampered_path = dir.path().join("tampered.dpapi");
    std::fs::write(&tampered_path, tampered).unwrap();
    let fail_unwrap = std::process::Command::new(exe)
        .args([
            "--unwrap-dek-dpapi",
            tampered_path.to_str().unwrap(),
            dir.path().join("tampered.hex").to_str().unwrap(),
        ])
        .output()
        .unwrap();
    assert_eq!(fail_unwrap.status.code(), Some(1));
    assert!(!String::from_utf8_lossy(&fail_unwrap.stdout).contains(&dek_hex));
    assert!(!String::from_utf8_lossy(&fail_unwrap.stderr).contains(&dek_hex));
}

#[test]
fn cli_phase5_exit_codes_and_validation_rejections() {
    let exe = env!("CARGO_BIN_EXE_thefactory-supervisor");
    let dir = tempfile::tempdir().unwrap();

    // CLI argument errors must exit with code 2.
    for args in [
        vec!["--validate-migration-state"],
        vec!["--check-workspace-fence", "fence.json", "v4"],
        vec!["--check-workspace-fence", "fence.json", "v4", "-1"],
        vec!["--wrap-dek-dpapi", "only-one"],
        vec!["--unwrap-dek-dpapi", "only-one"],
    ] {
        let out = std::process::Command::new(exe).args(args).output().unwrap();
        assert_eq!(out.status.code(), Some(2));
    }

    // Invalid UTF-16 surrogate CLI arg on Windows must exit with code 2 (no panic/101).
    #[cfg(windows)]
    {
        use std::os::windows::ffi::OsStringExt;
        let bad_arg = std::ffi::OsString::from_wide(&[0xD800]);
        let out = std::process::Command::new(exe)
            .arg(bad_arg)
            .output()
            .unwrap();
        assert_eq!(
            out.status.code(),
            Some(2),
            "expected exit code 2 for unpaired surrogate, got {:?}: {}",
            out.status.code(),
            String::from_utf8_lossy(&out.stderr)
        );
    }

    // Explicit null, trailing dash, and committed epoch 0 must exit with code 1.
    for (name, json) in [
        (
            "explicit-null.json",
            serde_json::json!({
                "schema_version": "1.0.0",
                "installation_id": "inst-1",
                "phase": "inventoried",
                "consistency": "application_consistent",
                "archive_manifest_sha256": "a".repeat(64),
                "cutover_epoch": 0,
                "cutover_committed_at": null,
                "updated_at": "2027-01-02T08:00:00Z"
            }),
        ),
        (
            "trailing-dash.json",
            serde_json::json!({
                "schema_version": "1.0.0",
                "installation_id": "inst-",
                "phase": "inventoried",
                "consistency": "application_consistent",
                "archive_manifest_sha256": "a".repeat(64),
                "cutover_epoch": 0,
                "updated_at": "2027-01-02T08:00:00Z"
            }),
        ),
        (
            "committed-epoch-zero.json",
            serde_json::json!({
                "schema_version": "1.0.0",
                "installation_id": "inst-1",
                "phase": "committed",
                "consistency": "application_consistent",
                "archive_manifest_sha256": "a".repeat(64),
                "cutover_epoch": 0,
                "cutover_committed_at": "2027-01-02T08:01:00Z",
                "updated_at": "2027-01-02T08:01:00Z"
            }),
        ),
    ] {
        let path = dir.path().join(name);
        std::fs::write(&path, json.to_string()).unwrap();
        let out = std::process::Command::new(exe)
            .args(["--validate-migration-state", path.to_str().unwrap()])
            .output()
            .unwrap();
        assert_eq!(
            out.status.code(),
            Some(1),
            "expected exit code 1 for {name}, got {:?}",
            out.status.code()
        );
    }
}

#[test]
fn cli_phase5_rejects_hardlinks_and_nested_junctions() {
    let exe = env!("CARGO_BIN_EXE_thefactory-supervisor");
    let dir = tempfile::tempdir().unwrap();

    // Hardlink inputs must be rejected by --validate-migration-state and --check-workspace-fence.
    let valid_state = dir.path().join("valid-state.json");
    let valid_state_hardlink = dir.path().join("hard-state.json");
    std::fs::write(
        &valid_state,
        serde_json::json!({
            "schema_version": "1.0.0",
            "installation_id": "inst-1",
            "phase": "inventoried",
            "consistency": "application_consistent",
            "archive_manifest_sha256": "b".repeat(64),
            "cutover_epoch": 0,
            "updated_at": "2027-01-02T08:00:00Z"
        })
        .to_string(),
    )
    .unwrap();
    std::fs::hard_link(&valid_state, &valid_state_hardlink).unwrap();
    let hard_state_out = std::process::Command::new(exe)
        .args([
            "--validate-migration-state",
            valid_state_hardlink.to_str().unwrap(),
        ])
        .output()
        .unwrap();
    assert_eq!(hard_state_out.status.code(), Some(1));

    let valid_fence = dir.path().join("valid-fence.json");
    let valid_fence_hardlink = dir.path().join("hard-fence.json");
    std::fs::write(
        &valid_fence,
        serde_json::json!({
            "workspace_id": "ws-1",
            "owner": "v4",
            "cutover_epoch": 2,
            "acquired_at": "2027-01-02T08:05:00Z",
            "archive_manifest_sha256": "e".repeat(64)
        })
        .to_string(),
    )
    .unwrap();
    std::fs::hard_link(&valid_fence, &valid_fence_hardlink).unwrap();
    let hard_fence_out = std::process::Command::new(exe)
        .args([
            "--check-workspace-fence",
            valid_fence_hardlink.to_str().unwrap(),
            "v4",
            "2",
        ])
        .output()
        .unwrap();
    assert_eq!(hard_fence_out.status.code(), Some(1));

    // Nested NTFS junction path must be rejected with exit code 1.
    #[cfg(windows)]
    {
        let real_dir = dir.path().join("real");
        let nested_real = real_dir.join("sub");
        let link_dir = dir.path().join("junc");
        std::fs::create_dir_all(&nested_real).unwrap();
        std::fs::copy(&valid_state, nested_real.join("state.json")).unwrap();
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
        assert!(status.success());
        let junc_out = std::process::Command::new(exe)
            .args([
                "--validate-migration-state",
                link_dir.join("sub").join("state.json").to_str().unwrap(),
            ])
            .output()
            .unwrap();
        assert_eq!(junc_out.status.code(), Some(1));
        let _ = std::fs::remove_dir(&link_dir);
    }
}

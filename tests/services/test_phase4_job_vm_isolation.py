"""Unit tests for Phase 04.1–04.3 Python Job VM contract, runner bridge, and offline intake."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from orchestrator import dependency_intake_offline as intake
from orchestrator import job_vm_contract as contract
from orchestrator import job_vm_runner as runner

PINNED_DIGEST = "sha256:" + "a" * 64
ALT_DIGEST = "sha256:" + "b" * 64


def _single_job(**overrides: Any) -> contract.JobDescriptor:
    base = contract.build_single_service_job(
        job_id="job-001",
        workspace_id="ws-001",
        installation_id="inst-001",
        pack_id="python-3.12",
        toolchain_digest=PINNED_DIGEST,
        input_snapshot_ref="snapshots/ws-001/rev-1",
        command=("python3", "-m", "pytest", "-q"),
    )
    return replace(base, **overrides)


def test_single_service_job_contract_valid_and_serializable() -> None:
    desc = _single_job(
        deps_bundle_ref="deps/shared-python-abc",
        live_preview=contract.LivePreviewSpec(guest_port=8080, ttl_seconds=120),
    )
    contract.validate_job_descriptor(desc)
    payload = desc.to_dict()
    assert payload["topology"] == "sibling_vm"
    assert payload["uid"] == 65534
    assert payload["gid"] == 65534
    assert payload["network"]["mode"] == "zero_nics"
    assert payload["resources"]["swap_mb"] == 0
    assert payload["resources"]["nofile_soft"] == 1024
    assert payload["resources"]["nofile_hard"] == 2048
    assert payload["resources"]["nproc"] == 512
    assert payload["resources"]["core_bytes"] == 0
    assert payload["resources"]["fsize_mb"] == 64
    assert payload["resources"]["tmp_mb"] == 64
    assert payload["resources"]["tmp_exec"] is True
    assert payload["resources"]["max_output_bytes"] == 4_194_304
    assert payload["live_preview"]["transport"] == "vsock_loopback"


def test_multi_service_job_contract_enforces_aud16_deny_cidrs_and_caps() -> None:
    services = (
        contract.JobServiceSpec(
            name="api",
            pack_id="python-3.12",
            toolchain_digest=PINNED_DIGEST,
            command=("python3", "server.py"),
            memory_mb=512,
            env_vars=contract.coerce_env_pairs({"PORT": "8000"}),
        ),
        contract.JobServiceSpec(
            name="worker",
            pack_id="node-20",
            toolchain_digest=ALT_DIGEST,
            command=("node", "worker.js"),
            memory_mb=512,
        ),
    )
    desc = contract.build_multi_service_job(
        job_id="job-multi-1",
        workspace_id="ws-001",
        installation_id="inst-001",
        pack_id="python-3.12",
        toolchain_digest=PINNED_DIGEST,
        input_snapshot_ref="snapshots/ws-001/rev-2",
        command=("sh", "-c", "true"),
        services=services,
    )
    assert desc.network.mode == "internal_isolated_vswitch"
    for required in ("169.254.169.254/32", "fd00:ec2::254/128", "168.63.129.16/32"):
        assert required in desc.network.deny_cidrs

    missing_imds = replace(
        desc,
        network=replace(
            desc.network,
            deny_cidrs=tuple(c for c in desc.network.deny_cidrs if "168.63.129.16" not in c),
        ),
    )
    with pytest.raises(contract.JobValidationError, match="168.63.129.16"):
        contract.validate_job_descriptor(missing_imds)

    too_many = tuple(
        contract.JobServiceSpec(
            name=f"svc{i}",
            pack_id="python-3.12",
            toolchain_digest=PINNED_DIGEST,
            command=("true",),
            memory_mb=128,
        )
        for i in range(7)
    )
    with pytest.raises(contract.JobValidationError, match="1..6"):
        contract.build_multi_service_job(
            job_id="job-multi-7",
            workspace_id="ws-001",
            installation_id="inst-001",
            pack_id="python-3.12",
            toolchain_digest=PINNED_DIGEST,
            input_snapshot_ref="snapshots/ws-001/rev-2",
            command=("true",),
            services=too_many,
        )

    over_ram = tuple(
        contract.JobServiceSpec(
            name=f"big{i}",
            pack_id="python-3.12",
            toolchain_digest=PINNED_DIGEST,
            command=("true",),
            memory_mb=1024,
        )
        for i in range(4)
    )
    with pytest.raises(contract.JobValidationError, match="3072 MiB"):
        contract.build_multi_service_job(
            job_id="job-multi-ram",
            workspace_id="ws-001",
            installation_id="inst-001",
            pack_id="python-3.12",
            toolchain_digest=PINNED_DIGEST,
            input_snapshot_ref="snapshots/ws-001/rev-2",
            command=("true",),
            services=over_ram,
        )


@pytest.mark.parametrize(
    "mutator",
    [
        lambda d: replace(d, topology="nested_vm"),  # type: ignore[arg-type]
        lambda d: replace(d, uid=0),
        lambda d: replace(d, gid=0),
        lambda d: replace(d, toolchain_digest="python:latest"),
        lambda d: replace(d, input_snapshot_ref="../escape"),
        lambda d: replace(d, input_snapshot_ref="C:\\Users\\alice"),
        lambda d: replace(d, input_snapshot_ref="\\\\server\\share\\x"),
        lambda d: replace(d, input_snapshot_ref="snap/file.txt:ads"),
        lambda d: replace(d, input_snapshot_ref="/etc/passwd"),
        lambda d: replace(d, resources=replace(d.resources, swap_mb=1)),
        lambda d: replace(d, resources=replace(d.resources, pids_max=257)),
        lambda d: replace(d, resources=replace(d.resources, nofile_soft=2048)),
        lambda d: replace(d, resources=replace(d.resources, core_bytes=1)),
        lambda d: replace(d, resources=replace(d.resources, fsize_mb=65)),
        lambda d: replace(d, resources=replace(d.resources, tmp_mb=65)),
        lambda d: replace(d, resources=replace(d.resources, tmp_exec=False)),
        lambda d: replace(d, resources=replace(d.resources, vcpus=5)),
        lambda d: replace(d, resources=replace(d.resources, memory_mb=3073)),
        lambda d: replace(d, resources=replace(d.resources, timeout_seconds=61)),
        lambda d: replace(d, resources=replace(d.resources, max_output_bytes=4_194_305)),
        lambda d: replace(d, network=replace(d.network, mode="internal_isolated_vswitch")),
        lambda d: replace(d, network=replace(d.network, default_gateway=True)),
        lambda d: replace(d, network=replace(d.network, nat_enabled=True)),
    ],
)
def test_validate_job_descriptor_rejects_violations(mutator: Any) -> None:
    with pytest.raises(contract.JobValidationError):
        contract.validate_job_descriptor(mutator(_single_job()))


def test_truncate_output_stream_caps_at_4mib_with_marker() -> None:
    small, was_trunc = runner.truncate_output_stream(b"hello")
    assert small == b"hello"
    assert was_trunc is False

    oversized = b"X" * (contract.MAX_JOB_OUTPUT_BYTES + 1024)
    bounded, was_trunc = runner.truncate_output_stream(oversized)
    assert was_trunc is True
    assert len(bounded) == contract.MAX_JOB_OUTPUT_BYTES
    assert bounded.endswith(runner.TRUNCATION_MARKER)


def test_verify_runner_capabilities_never_falls_back_to_host(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv("THEFACTORY_SUPERVISOR_BIN", raising=False)
    monkeypatch.setattr(runner.shutil, "which", lambda _name: None)
    monkeypatch.setattr(runner, "_probe_whpx_present", lambda: False)
    monkeypatch.setattr(runner, "_locate_qemu", lambda: None)

    caps = runner.verify_runner_capabilities(guest_cache_dir=tmp_path)
    assert caps.ready is False
    assert caps.backend == "unavailable"
    assert "forbidden" in caps.reason.lower()

    fake_sup = tmp_path / "thefactory-supervisor.exe"
    fake_sup.write_bytes(b"stub")

    def _fake_run(argv: list[str], **_kwargs: Any) -> subprocess.CompletedProcess[str]:
        assert argv == [str(fake_sup), "--probe-json"]
        return subprocess.CompletedProcess(
            argv,
            0,
            stdout=json.dumps(
                {
                    "protocol_major": 1,
                    "protocol_minor": 0,
                    "request_id": "probe-oneshot",
                    "installation_id": "probe-local",
                    "fencing_epoch": 0,
                    "status": "ok",
                    "state": "stopped",
                    "retryable": False,
                    "error_code": "none",
                    "diagnostics": ["read-only host probe completed"],
                    "probe_snapshot": {"whpx_available": True},
                }
            ),
            stderr="",
        )

    monkeypatch.setattr(runner.subprocess, "run", _fake_run)
    caps_ok = runner.verify_runner_capabilities(
        supervisor_bin=fake_sup, guest_cache_dir=tmp_path
    )
    assert caps_ok.ready is True
    assert caps_ok.backend == "supervisor_vm"
    assert caps_ok.whpx_present is True

    # Real schema with whpx_available=False must be honored (not overridden by host probe).
    monkeypatch.setattr(runner, "_probe_whpx_present", lambda: True)
    monkeypatch.setattr(
        runner.subprocess,
        "run",
        lambda argv, **_k: subprocess.CompletedProcess(
            argv,
            0,
            stdout=json.dumps(
                {
                    "status": "ok",
                    "error_code": "none",
                    "probe_snapshot": {"whpx_available": False},
                }
            ),
            stderr="",
        ),
    )
    caps_no_whpx = runner.verify_runner_capabilities(
        supervisor_bin=fake_sup, guest_cache_dir=tmp_path
    )
    assert caps_no_whpx.supervisor_available is True
    assert caps_no_whpx.whpx_present is False

    # Non-none error_code fails closed even if status is "ok".
    monkeypatch.setattr(
        runner.subprocess,
        "run",
        lambda argv, **_k: subprocess.CompletedProcess(
            argv,
            0,
            stdout=json.dumps(
                {
                    "status": "ok",
                    "error_code": "probe_failed",
                    "probe_snapshot": {"whpx_available": True},
                }
            ),
            stderr="",
        ),
    )
    caps_err_code = runner.verify_runner_capabilities(
        supervisor_bin=fake_sup, guest_cache_dir=tmp_path
    )
    assert caps_err_code.supervisor_available is False
    assert caps_err_code.backend == "unavailable"


def test_verify_runner_capabilities_live_supervisor_binary(tmp_path: Path) -> None:
    sup_bin = (
        Path(__file__).resolve().parents[2]
        / "runtime"
        / "target"
        / "debug"
        / ("thefactory-supervisor.exe" if sys.platform == "win32" else "thefactory-supervisor")
    )
    if not sup_bin.is_file():
        pytest.skip(f"supervisor binary not built: {sup_bin}")

    caps = runner.verify_runner_capabilities(supervisor_bin=sup_bin, guest_cache_dir=tmp_path)
    assert caps.supervisor_available is True
    assert caps.ready is True
    assert caps.backend == "supervisor_vm"
    assert isinstance(caps.raw_probe, dict)
    assert caps.raw_probe.get("status") == "ok"
    assert caps.raw_probe.get("error_code") == "none"
    snapshot = caps.raw_probe.get("probe_snapshot")
    assert isinstance(snapshot, dict)
    assert caps.whpx_present is (snapshot.get("whpx_available") is True)


def test_supervisor_bridge_helpers_validate_and_fail_closed(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    sup = tmp_path / "thefactory-supervisor.exe"
    sup.write_bytes(b"stub")
    tar_file = tmp_path / "out.tar"
    tar_file.write_bytes(b"tar")
    staging = tmp_path / "staging"
    staging.mkdir()
    calls: list[list[str]] = []

    def _fake_run(argv: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        assert kwargs.get("shell") is False
        assert kwargs.get("timeout", 0) > 0
        calls.append(list(argv))
        return subprocess.CompletedProcess(argv, 0, stdout='{"ok": true}', stderr="")

    monkeypatch.setattr(runner.subprocess, "run", _fake_run)
    assert runner.validate_job_via_supervisor(_single_job(), supervisor_bin=sup) == {"ok": True}
    assert runner.extract_quarantine_via_supervisor(
        tar_file, tmp_path / "q", supervisor_bin=sup
    ) == {"ok": True}
    assert runner.reconcile_orphans_via_supervisor(staging, supervisor_bin=sup) == {"ok": True}
    assert calls[0][1] == "--validate-job"
    assert calls[1][1] == "--extract-quarantine"
    assert calls[2][1] == "--reconcile-orphans"

    def _fail_run(argv: list[str], **_kwargs: Any) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(argv, 2, stdout="", stderr="rejected")

    monkeypatch.setattr(runner.subprocess, "run", _fail_run)
    with pytest.raises(runner.JobVmExecutionError, match="exit code 2"):
        runner.reconcile_orphans_via_supervisor(staging, supervisor_bin=sup)


@pytest.mark.parametrize(
    "bad_url",
    [
        "http://pypi.org/simple/pytest/",
        "https://evil.example.com/pkg.whl",
        "https://127.0.0.1/pkg.whl",
        "https://169.254.169.254/latest/meta-data/",
        "https://10.0.0.5/pkg.whl",
        "https://[fd00:ec2::254]/meta",
        "https://user:pass@pypi.org/simple/pkg/",
        "https://pypi.org:8443/simple/pkg/",
        "https://pypi.org/simple/pkg/?token=abc",
        "https://pypi.org/simple/../admin",
    ],
)
def test_offline_intake_rejects_unapproved_urls(bad_url: str) -> None:
    with pytest.raises(intake.IntakePolicyError):
        intake.validate_source_url(bad_url)


def test_offline_intake_stage_verify_and_tamper_detection(tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "requirements.txt").write_text("demo==1.0.0\n", encoding="utf-8")
    src = tmp_path / "src"
    src.mkdir()
    cache = tmp_path / "cache"
    cache.mkdir()

    payload = b"wheel-bytes-1.0.0"
    wheel_name = "demo-1.0.0-py3-none-any.whl"
    (src / wheel_name).write_bytes(payload)
    digest = f"sha256:{hashlib.sha256(payload).hexdigest()}"

    spec = intake.OfflineArtifactSpec(
        name="demo",
        version="1.0.0",
        ecosystem="pypi",
        source_url="https://files.pythonhosted.org/packages/demo-1.0.0-py3-none-any.whl",
        sha256_digest=digest,
        size_bytes=len(payload),
        filename=wheel_name,
    )

    with pytest.raises(intake.IntakePolicyError, match="forbidden"):
        intake.stage_offline_dependencies(
            ws_dir=ws,
            manifests=["requirements.txt"],
            source_dir=src,
            dep_cache_root=cache,
            artifacts=(spec,),
            inferred_lang="python",
            allow_scripts=True,
        )

    staged = intake.stage_offline_dependencies(
        ws_dir=ws,
        manifests=["requirements.txt"],
        source_dir=src,
        dep_cache_root=cache,
        artifacts=(spec,),
        inferred_lang="python",
    )
    assert staged.no_scripts is True
    assert staged.staging_dir.parent == cache
    assert staged.staging_dir.name.startswith("shared-python-")
    verified = intake.verify_staged_intake(staged.staging_dir)
    assert verified.manifest_sha256 == staged.manifest_sha256

    # Digest mismatch fails closed.
    bad_spec = replace(spec, sha256_digest=ALT_DIGEST)
    with pytest.raises(intake.IntakePolicyError, match="digest mismatch"):
        intake.stage_offline_dependencies(
            ws_dir=ws,
            manifests=["requirements.txt"],
            source_dir=src,
            dep_cache_root=cache,
            artifacts=(bad_spec,),
            inferred_lang="python",
        )

    # Unexpected file in staged bundle fails verification.
    (staged.staging_dir / "postinstall.sh").write_text("#!/bin/sh\n", encoding="utf-8")
    with pytest.raises(intake.IntakePolicyError, match="Unexpected"):
        intake.verify_staged_intake(staged.staging_dir)


def test_to_schema_dict_matches_canonical_job_contract_schema() -> None:
    schema_path = (
        Path(__file__).resolve().parents[2]
        / "contracts"
        / "runtime"
        / "v1"
        / "job-contract.schema.json"
    )
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    jsonschema = pytest.importorskip("jsonschema")
    validator = jsonschema.Draft202012Validator(schema)

    single = _single_job(
        deps_bundle_ref="deps/shared-python-abc",
        live_preview=contract.LivePreviewSpec(guest_port=8080, ttl_seconds=120),
    )
    validator.validate(single.to_schema_dict())

    multi = contract.build_multi_service_job(
        job_id="job-multi-schema",
        workspace_id="ws-001",
        installation_id="inst-001",
        pack_id="python-3.12",
        toolchain_digest=PINNED_DIGEST,
        input_snapshot_ref="snapshots/ws-001/rev-2",
        command=("true",),
        services=(
            contract.JobServiceSpec(
                name="api",
                pack_id="python-3.12",
                toolchain_digest=PINNED_DIGEST,
                command=("python3", "app.py"),
                memory_mb=256,
            ),
            contract.JobServiceSpec(
                name="worker",
                pack_id="node-20",
                toolchain_digest=ALT_DIGEST,
                command=("node", "w.js"),
                memory_mb=256,
            ),
        ),
    )
    validator.validate(multi.to_schema_dict())


def test_job_contract_parity_hardening_rules() -> None:
    # OpaqueId max 64, must start & end alphanumeric.
    for bad_id in ("a" * 65, "job-", "-job"):
        with pytest.raises(contract.JobValidationError):
            contract.validate_job_descriptor(_single_job(job_id=bad_id))
    contract.validate_job_descriptor(_single_job(job_id="a"))
    contract.validate_job_descriptor(_single_job(job_id="a" * 64))

    # single_service must validate services[0] (do not early-return).
    bad_single_svc = contract.JobServiceSpec(
        name="BAD_NAME",
        pack_id="python-3.12",
        toolchain_digest=PINNED_DIGEST,
        command=("true",),
        memory_mb=128,
    )
    with pytest.raises(contract.JobValidationError, match="Invalid service name"):
        contract.validate_job_descriptor(_single_job(services=(bad_single_svc,)))

    # single_service must forbid subnet_cidr.
    with pytest.raises(contract.JobValidationError, match="subnet_cidr"):
        contract.validate_job_descriptor(
            _single_job(
                network=contract.JobNetworkPolicy(
                    mode="zero_nics", subnet_cidr="172.31.250.0/24"
                )
            )
        )

    # _validate_ro_ref parity rules.
    for bad_ref in (
        "a" * 240,
        "snap//double",
        "snap/trailing./file",
        "snap/trailing /file",
        "snap/CON .txt",
        "snap/CONIN$",
        "snap/COM0",
        "snap/.aws/config",
        "snap/id_ecdsa",
        "snap/server.pem",
        "snap/bad<char>",
    ):
        with pytest.raises(contract.JobValidationError):
            contract.validate_job_descriptor(_single_job(input_snapshot_ref=bad_ref))

    # multi_service DNS rules, duplicate rejection, strict subnet_cidr, sum <= vm memory_mb.
    svcs = (
        contract.JobServiceSpec(
            name="api",
            pack_id="python-3.12",
            toolchain_digest=PINNED_DIGEST,
            command=("true",),
            memory_mb=512,
        ),
        contract.JobServiceSpec(
            name="db",
            pack_id="python-3.12",
            toolchain_digest=PINNED_DIGEST,
            command=("true",),
            memory_mb=512,
        ),
    )
    good_multi = contract.build_multi_service_job(
        job_id="job-m-dns",
        workspace_id="ws-001",
        installation_id="inst-001",
        pack_id="python-3.12",
        toolchain_digest=PINNED_DIGEST,
        input_snapshot_ref="snapshots/ws-001/rev-2",
        command=("true",),
        services=svcs,
        dns_names=("api.job.internal", "db.local"),
    )
    contract.validate_job_descriptor(good_multi)

    for bad_dns in (
        ("api", "api"),
        ("evil.com",),
        ("10.0.0.1",),
        ("bad..internal",),
        ("-api.internal",),
    ):
        with pytest.raises(contract.JobValidationError):
            contract.validate_job_descriptor(
                replace(good_multi, network=replace(good_multi.network, dns_names=bad_dns))
            )

    # Non-strict subnet_cidr and missing subnet_cidr fail closed (and to_schema_dict fails closed).
    for bad_subnet in (None, "172.31.250.1/24", "0.0.0.0/0"):
        bad_desc = replace(
            good_multi, network=replace(good_multi.network, subnet_cidr=bad_subnet)
        )
        with pytest.raises(contract.JobValidationError):
            contract.validate_job_descriptor(bad_desc)
        with pytest.raises(contract.JobValidationError):
            bad_desc.to_schema_dict()

    # Non-string deny_cidrs entries (bool/int) rejected.
    with pytest.raises(contract.JobValidationError):
        contract.validate_job_descriptor(
            replace(
                good_multi,
                network=replace(good_multi.network, deny_cidrs=(True,)),  # type: ignore[arg-type]
            )
        )

    # Combined service memory must not exceed VM resources.memory_mb.
    with pytest.raises(contract.JobValidationError, match="VM memory_mb"):
        contract.validate_job_descriptor(
            replace(
                good_multi,
                resources=replace(good_multi.resources, memory_mb=512),
            )
        )


def test_job_vm_runner_hardening_checks(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    sup = tmp_path / "thefactory-supervisor.exe"
    sup.write_bytes(b"stub")

    for bad_timeout in (True, float("nan"), float("inf"), 0.0, -1.0):
        with pytest.raises(runner.JobVmExecutionError, match="timeout"):
            runner._run_supervisor_json([str(sup)], timeout_s=bad_timeout, action="probe")

    # Empty stdout fails closed.
    monkeypatch.setattr(
        runner.subprocess,
        "run",
        lambda argv, **_k: subprocess.CompletedProcess(argv, 0, stdout="", stderr=""),
    )
    with pytest.raises(runner.JobVmExecutionError, match="empty stdout"):
        runner._run_supervisor_json([str(sup)], timeout_s=5.0, action="probe")

    # Probe returning error status and non-bool whpx_available fails closed.
    monkeypatch.setattr(
        runner.subprocess,
        "run",
        lambda argv, **_k: subprocess.CompletedProcess(
            argv,
            0,
            stdout=json.dumps(
                {
                    "status": "error",
                    "error_code": "probe_failed",
                    "probe_snapshot": {"whpx_available": "yes"},
                }
            ),
            stderr="",
        ),
    )
    caps = runner.verify_runner_capabilities(supervisor_bin=sup, guest_cache_dir=tmp_path)
    assert caps.supervisor_available is False
    assert caps.whpx_present is False

    # Empty guest asset files must not report ready.
    for asset_name in runner._GUEST_ASSET_FILES:
        (tmp_path / asset_name).write_bytes(b"")
    assert runner._check_guest_assets(tmp_path) is False


def test_offline_intake_hardening_checks(tmp_path: Path) -> None:
    import os

    for bad_url in (
        "https://pypi.org:notaport/simple/pkg/",
        "https://pypi.org./simple/pkg/",
        "https://pypi.org/simple/%2e%2e/admin",
        "https://pypi.org/simple/pkg%2fsub",
        "https://pypi.org/simple/pkg%5csub",
    ):
        with pytest.raises(intake.IntakePolicyError):
            intake.validate_source_url(bad_url)

    for bad_name in ("pkg.whl.", "CON .txt", "COM0.whl", "CONIN$.whl"):
        with pytest.raises(intake.IntakePolicyError):
            intake._validate_safe_filename(bad_name)

    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "requirements.txt").write_text("demo==1.0.0\n", encoding="utf-8")
    src = tmp_path / "src"
    src.mkdir()
    cache = tmp_path / "cache"
    cache.mkdir()
    payload = b"wheel-bytes-1.0.0"
    wheel = "demo-1.0.0-py3-none-any.whl"
    src_file = src / wheel
    src_file.write_bytes(payload)
    spec = intake.OfflineArtifactSpec(
        name="demo",
        version="1.0.0",
        ecosystem="pypi",
        source_url="https://files.pythonhosted.org/packages/demo-1.0.0-py3-none-any.whl",
        sha256_digest=f"sha256:{hashlib.sha256(payload).hexdigest()}",
        size_bytes=len(payload),
        filename=wheel,
    )

    # First stage succeeds; re-staging over read-only dest also succeeds.
    staged = intake.stage_offline_dependencies(
        ws_dir=ws,
        manifests=["requirements.txt"],
        source_dir=src,
        dep_cache_root=cache,
        artifacts=(spec,),
        inferred_lang="python",
    )
    restaged = intake.stage_offline_dependencies(
        ws_dir=ws,
        manifests=["requirements.txt"],
        source_dir=src,
        dep_cache_root=cache,
        artifacts=(spec,),
        inferred_lang="python",
    )
    assert restaged.manifest_sha256 == staged.manifest_sha256

    # Digest mismatch leaves no .tmp files behind.
    with pytest.raises(intake.IntakePolicyError, match="digest mismatch"):
        intake.stage_offline_dependencies(
            ws_dir=ws,
            manifests=["requirements.txt"],
            source_dir=src,
            dep_cache_root=cache,
            artifacts=(replace(spec, sha256_digest=ALT_DIGEST),),
            inferred_lang="python",
        )
    assert not list(staged.staging_dir.glob("*.tmp"))

    # Hardlinked source file is rejected.
    hardlink = tmp_path / "linked.whl"
    os.link(src_file, hardlink)
    try:
        with pytest.raises(intake.IntakePolicyError, match="hardlink"):
            intake._verify_contained_regular_file(src, wheel, "source")
    finally:
        os.chmod(hardlink, 0o600)
        hardlink.unlink()

    # Manifest artifact bool size_bytes rejected.
    with pytest.raises(intake.IntakePolicyError, match="integer"):
        intake._parse_manifest_artifact(
            {
                "name": "demo",
                "version": "1.0.0",
                "ecosystem": "pypi",
                "source_url": spec.source_url,
                "sha256_digest": spec.sha256_digest,
                "size_bytes": True,
                "filename": wheel,
            }
        )


def test_job_contract_pack_id_dos_superscript_and_strict_deny_cidr_parity() -> None:
    # _PACK_ID_RE matches OpaqueId: allows uppercase, forbids trailing ._-.
    contract.validate_job_descriptor(_single_job(pack_id="Python-3.12"))
    contract.validate_job_descriptor(_single_job(pack_id="A"))
    contract.validate_job_descriptor(_single_job(pack_id="A" * 64))
    for bad_pack in ("python.", "python_", "python-", "-python", ".python", "A" * 65):
        with pytest.raises(contract.JobValidationError, match="pack_id"):
            contract.validate_job_descriptor(_single_job(pack_id=bad_pack))

    bad_svc = contract.JobServiceSpec(
        name="api",
        pack_id="node-20-",
        toolchain_digest=PINNED_DIGEST,
        command=("true",),
        memory_mb=128,
    )
    with pytest.raises(contract.JobValidationError, match="pack_id"):
        contract.validate_job_descriptor(_single_job(services=(bad_svc,)))

    # Superscript DOS reserved names rejected in both job_vm_contract and dependency_intake_offline.
    for dos_name in ("COM\u00B9", "COM\u00B2", "COM\u00B3", "LPT\u00B9", "LPT\u00B2", "LPT\u00B3"):
        with pytest.raises(contract.JobValidationError, match="DOS"):
            contract.validate_job_descriptor(_single_job(input_snapshot_ref=f"snap/{dos_name}"))
        with pytest.raises(contract.JobValidationError, match="DOS"):
            contract.validate_job_descriptor(
                _single_job(input_snapshot_ref=f"snap/{dos_name.lower()}.txt")
            )
        assert dos_name.lower() in intake._RESERVED_DOS_NAMES
        with pytest.raises(intake.IntakePolicyError):
            intake._validate_safe_filename(f"{dos_name}.whl")
        with pytest.raises(intake.IntakePolicyError):
            intake._validate_safe_filename(f"{dos_name.lower()}.whl")

    # Non-strict host bits in deny_cidrs must be rejected.
    multi = contract.build_multi_service_job(
        job_id="job-cidr-strict",
        workspace_id="ws-001",
        installation_id="inst-001",
        pack_id="python-3.12",
        toolchain_digest=PINNED_DIGEST,
        input_snapshot_ref="snapshots/ws-001/rev-1",
        command=("true",),
        services=(
            contract.JobServiceSpec(
                name="api",
                pack_id="python-3.12",
                toolchain_digest=PINNED_DIGEST,
                command=("true",),
                memory_mb=256,
            ),
        ),
    )
    for bad_cidr in ("10.0.0.5/8", "172.16.0.1/12", "fe80::1/10"):
        bad_deny = (bad_cidr, *(c for c in multi.network.deny_cidrs if c not in {"10.0.0.0/8"}))
        with pytest.raises(contract.JobValidationError, match="deny_cidrs"):
            contract.validate_job_descriptor(
                replace(multi, network=replace(multi.network, deny_cidrs=bad_deny))
            )


def test_verify_staged_intake_uses_nofollow_fd_and_bounds_reads(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "requirements.txt").write_text("demo==1.0.0\n", encoding="utf-8")
    src = tmp_path / "src"
    src.mkdir()
    cache = tmp_path / "cache"
    cache.mkdir()
    payload = b"wheel-bytes-1.0.0"
    wheel = "demo-1.0.0-py3-none-any.whl"
    (src / wheel).write_bytes(payload)
    spec = intake.OfflineArtifactSpec(
        name="demo",
        version="1.0.0",
        ecosystem="pypi",
        source_url="https://files.pythonhosted.org/packages/demo-1.0.0-py3-none-any.whl",
        sha256_digest=f"sha256:{hashlib.sha256(payload).hexdigest()}",
        size_bytes=len(payload),
        filename=wheel,
    )
    staged = intake.stage_offline_dependencies(
        ws_dir=ws,
        manifests=["requirements.txt"],
        source_dir=src,
        dep_cache_root=cache,
        artifacts=(spec,),
        inferred_lang="python",
    )

    opened_names: list[str] = []
    real_open = intake._open_regular_nofollow

    def _spy_open(path: Path, label: str) -> int:
        opened_names.append(path.name)
        return real_open(path, label)

    monkeypatch.setattr(intake, "_open_regular_nofollow", _spy_open)
    intake.verify_staged_intake(staged.staging_dir)
    assert intake.INTAKE_MANIFEST_FILENAME in opened_names
    assert wheel in opened_names

    # Direct _compute_file_sha256 rejects hardlinked file and oversized file.
    artifact_path = staged.staging_dir / wheel
    hardlink = tmp_path / "hardlink.whl"
    os.link(artifact_path, hardlink)
    try:
        with pytest.raises(intake.IntakePolicyError, match="hardlink"):
            intake._compute_file_sha256(
                artifact_path,
                expected_size=len(payload),
                max_artifact_bytes=len(payload),
            )
    finally:
        os.chmod(hardlink, 0o600)
        hardlink.unlink()

    with pytest.raises(intake.IntakePolicyError, match="exceeds cap|size mismatch"):
        intake._compute_file_sha256(
            artifact_path,
            expected_size=len(payload) - 1,
            max_artifact_bytes=len(payload) - 1,
        )

    # Swapping staged artifact for larger bytes fails closed on verify_staged_intake.
    os.chmod(artifact_path, 0o600)
    artifact_path.write_bytes(payload + b"-extra")
    with pytest.raises(intake.IntakePolicyError, match="size mismatch|exceed"):
        intake.verify_staged_intake(staged.staging_dir)


@pytest.mark.skipif(sys.platform != "win32", reason="Windows NTFS junction test")
def test_offline_intake_rejects_windows_junctions(tmp_path: Path) -> None:
    target = tmp_path / "target"
    target.mkdir()
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "requirements.txt").write_text("demo==1.0.0\n", encoding="utf-8")
    payload = b"wheel-bytes-1.0.0"
    wheel = "demo-1.0.0-py3-none-any.whl"
    (target / wheel).write_bytes(payload)
    spec = intake.OfflineArtifactSpec(
        name="demo",
        version="1.0.0",
        ecosystem="pypi",
        source_url="https://files.pythonhosted.org/packages/demo-1.0.0-py3-none-any.whl",
        sha256_digest=f"sha256:{hashlib.sha256(payload).hexdigest()}",
        size_bytes=len(payload),
        filename=wheel,
    )

    junction = tmp_path / "junction_dir"
    created = subprocess.run(
        ["cmd", "/c", "mklink", "/J", str(junction), str(target)],
        shell=False,
        capture_output=True,
        text=True,
        check=False,
    )
    if created.returncode != 0:
        pytest.skip(f"Unable to create NTFS junction: {created.stderr or created.stdout}")

    cache = tmp_path / "cache"
    cache.mkdir()
    staging_parent = tmp_path / "cache_staging_junc"
    staging_parent.mkdir()
    try:
        with pytest.raises(intake.IntakePolicyError, match="reparse point|symlink"):
            intake._ensure_not_symlink_dir(junction, "source_dir")
        with pytest.raises(intake.IntakePolicyError, match="reparse point|symlink"):
            intake._verify_contained_regular_file(junction, wheel, "source")
        with pytest.raises(intake.IntakePolicyError, match="reparse point|symlink"):
            intake.stage_offline_dependencies(
                ws_dir=ws,
                manifests=["requirements.txt"],
                source_dir=junction,
                dep_cache_root=cache,
                artifacts=(spec,),
                inferred_lang="python",
            )
        with pytest.raises(intake.IntakePolicyError, match="reparse point|symlink"):
            intake.stage_offline_dependencies(
                ws_dir=ws,
                manifests=["requirements.txt"],
                source_dir=target,
                dep_cache_root=junction,
                artifacts=(spec,),
                inferred_lang="python",
            )
        with pytest.raises(intake.IntakePolicyError, match="reparse point|symlink"):
            intake.verify_staged_intake(junction)

        # Also test a junction sitting directly at the resolved staging_dir path.
        resolved = intake.resolve_shared_manifest_cache_dir(
            ws,
            manifests=["requirements.txt"],
            inferred_lang="python",
            data_classification="TIER_1_INTERNAL",
            dep_cache_root=staging_parent,
            declared_dependencies=(),
        )
        assert resolved is not None
        staging_junc, _bundle_sha = resolved
        mk_staging = subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(staging_junc), str(target)],
            shell=False,
            capture_output=True,
            text=True,
            check=False,
        )
        if mk_staging.returncode == 0:
            try:
                with pytest.raises(intake.IntakePolicyError, match="reparse point|symlink"):
                    intake.stage_offline_dependencies(
                        ws_dir=ws,
                        manifests=["requirements.txt"],
                        source_dir=target,
                        dep_cache_root=staging_parent,
                        artifacts=(spec,),
                        inferred_lang="python",
                    )
            finally:
                os.rmdir(staging_junc)
    finally:
        if junction.exists() or os.path.lexists(junction):
            os.rmdir(junction)

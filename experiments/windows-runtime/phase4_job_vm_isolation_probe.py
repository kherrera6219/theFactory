"""Live WHPX sibling-VM isolation probe for Phase 04.4.

Reuses the locally staged Debian 12 Bookworm glibc kernel/initramfs/squashfs
assets under ``experiments/windows-runtime/.cache/guest/`` and
``qemu-system-x86_64.exe`` (``-accel whpx``, ``-nic none``) with a disposable
``qcow2`` overlay per run so the base squashfs image is never mutated.

Verifies live inside fresh disposable WHPX guests:
1. Read-only rootfs blocks writes.
2. Writable + executable ``/tmp`` writes and runs a script cleanly.
3. Zero host drives or provider env secrets visible.
4. Outbound network egress fails (no NIC, loopback only).
5. POSIX ``rlimit`` enforcement (``nofile``, ``nproc``, ``core=0``, ``fsize<=64 MiB``).
6. ``4 MiB`` output cap truncation marker verified host-side.
7. Disposable qcow2 overlay and job disks destroyed (0 leftovers) and simulated
   orphan staging directory reaped cleanly in ``finally``.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

import linux_guest_slice as lgs  # noqa: E402

DEFAULT_OUTPUT_PATH = (
    _SCRIPT_DIR / "results" / "phase4_job_vm_isolation_2027-01-01.json"
)
DEFAULT_QEMU_IMG = Path(r"C:\Program Files\qemu\qemu-img.exe")
MAX_OUTPUT_BYTES = lgs.MAX_SANDBOX_OUTPUT_BYTES
TRUNCATION_MARKER = lgs.TRUNCATION_MARKER

PROVIDER_SECRET_ENV_NAMES: tuple[str, ...] = (
    "OPENAI_API_KEY",
    "ANTHROPIC_API_KEY",
    "AZURE_OPENAI_API_KEY",
    "AWS_SECRET_ACCESS_KEY",
    "GOOGLE_API_KEY",
)

_ISOLATION_GUEST_SCRIPT = r"""
import errno, json, os, platform, resource, socket, subprocess

def check_ro_root():
    mounts = []
    with open('/proc/mounts', 'r', encoding='utf-8') as f:
        mounts = f.read().splitlines()
    root_ro = any(
        m.split()[1] == '/' and 'ro' in m.split()[3].split(',')
        for m in mounts if len(m.split()) >= 4
    )
    write_blocked = False
    err_name = None
    try:
        with open('/_tf_p4_ro_probe', 'w', encoding='utf-8') as f:
            f.write('should-fail')
    except OSError as exc:
        write_blocked = True
        err_name = errno.errorcode.get(exc.errno, str(exc.errno))
    return {'root_ro': root_ro, 'write_blocked': write_blocked, 'errno': err_name}

def check_tmp_exec():
    tmp_cap = 64 * 1024 * 1024
    script_path = '/tmp/_tf_p4_exec_probe.sh'
    with open(script_path, 'w', encoding='utf-8') as f:
        f.write('#!/bin/sh\necho TMP_EXEC_OK\n')
    os.chmod(script_path, 0o755)
    proc = subprocess.run([script_path], capture_output=True, text=True, timeout=10, check=False)
    st = os.statvfs('/tmp')
    tmp_bytes = st.f_blocks * st.f_frsize
    tmp_within_cap = tmp_bytes <= tmp_cap
    return {
        'writable': True,
        'exec_rc': proc.returncode,
        'exec_stdout': proc.stdout.strip(),
        'tmp_bytes': tmp_bytes,
        'tmp_cap_bytes': tmp_cap,
        'tmp_size_within_cap': tmp_within_cap,
        'passed': proc.returncode == 0 and proc.stdout.strip() == 'TMP_EXEC_OK' and tmp_within_cap,
    }

def check_no_host_leaks():
    secret_names = (
        'OPENAI_API_KEY',
        'ANTHROPIC_API_KEY',
        'AZURE_OPENAI_API_KEY',
        'AWS_SECRET_ACCESS_KEY',
        'GOOGLE_API_KEY',
    )
    leaked_env = sorted(name for name in secret_names if name in os.environ)
    host_paths = ['/mnt/c', '/mnt/d', '/host', '/Users', 'C:\\Users']
    visible_paths = sorted(p for p in host_paths if os.path.exists(p))
    return {
        'leaked_env': leaked_env,
        'visible_host_paths': visible_paths,
        'passed': not leaked_env and not visible_paths,
    }

def check_egress_blocked():
    ifaces = sorted(os.listdir('/sys/class/net')) if os.path.isdir('/sys/class/net') else []
    targets = [('1.1.1.1', 443), ('169.254.169.254', 80)]
    results = {}
    all_failed = True
    for host, port in targets:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(2.0)
        try:
            sock.connect((host, port))
            results[f'{host}:{port}'] = 'UNEXPECTED_CONNECT'
            all_failed = False
        except OSError as exc:
            results[f'{host}:{port}'] = errno.errorcode.get(exc.errno, str(exc.errno))
        finally:
            sock.close()
    return {
        'net_ifaces': ifaces,
        'connect_attempts': results,
        'passed': ifaces == ['lo'] and all_failed,
    }

def check_rlimits():
    fsize_limit = 64 * 1024 * 1024
    resource.setrlimit(resource.RLIMIT_NOFILE, (1024, 2048))
    resource.setrlimit(resource.RLIMIT_NPROC, (512, 512))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    resource.setrlimit(resource.RLIMIT_FSIZE, (fsize_limit, fsize_limit))

    nofile = list(resource.getrlimit(resource.RLIMIT_NOFILE))
    nproc = list(resource.getrlimit(resource.RLIMIT_NPROC))
    core = list(resource.getrlimit(resource.RLIMIT_CORE))
    fsize = list(resource.getrlimit(resource.RLIMIT_FSIZE))

    fsize_blocked = False
    probe_path = '/tmp/_tf_p4_fsize_test'
    try:
        with open(probe_path, 'wb') as f:
            f.seek(fsize_limit + 4096)
            f.write(b'X')
            f.flush()
    except OSError as exc:
        fsize_blocked = exc.errno in (errno.EFBIG, errno.ENOSPC)
    finally:
        if os.path.exists(probe_path):
            os.unlink(probe_path)

    values_ok = (
        nofile == [1024, 2048]
        and nproc == [512, 512]
        and core == [0, 0]
        and fsize == [fsize_limit, fsize_limit]
    )
    return {
        'mode': 'guest_self_setrlimit',
        'launcher_enforced_rlimits': False,
        'nofile': nofile,
        'nproc': nproc,
        'core': core,
        'fsize': fsize,
        'fsize_exceed_blocked': fsize_blocked,
        'passed': values_ok and fsize_blocked,
    }

report = {
    'kernel': platform.release(),
    'libc': list(platform.libc_ver()),
    'ro_root': check_ro_root(),
    'tmp_exec': check_tmp_exec(),
    'no_host_leaks': check_no_host_leaks(),
    'egress_blocked': check_egress_blocked(),
    'rlimits': check_rlimits(),
}
print('__TF_P4_ISOLATION__=' + json.dumps(report, sort_keys=True), flush=True)
"""

_OUTPUT_CAP_BYTES = MAX_OUTPUT_BYTES + 65536
_OUTPUT_CAP_DISK_BYTES = 5 * 1024 * 1024

_OUTPUT_CAP_GUEST_SCRIPT = f"""
import os
target = { _OUTPUT_CAP_BYTES }
chunk = b'A' * 65536
written = 0
with open('/dev/vdc', 'wb') as out:
    while written < target:
        take = min(len(chunk), target - written)
        out.write(chunk[:take])
        written += take
    out.flush()
    os.fsync(out.fileno())
print(f'__TF_P4_CAP_WRITTEN__={{written}}', flush=True)
"""


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _resolve_qemu_img(qemu_bin: Path) -> Path | None:
    sibling = qemu_bin.parent / "qemu-img.exe"
    if sibling.is_file():
        return sibling
    on_path = shutil.which("qemu-img")
    if on_path:
        return Path(on_path)
    if DEFAULT_QEMU_IMG.is_file():
        return DEFAULT_QEMU_IMG
    return None


def _create_qcow2_overlay(qemu_img: Path, base_raw: Path, overlay_path: Path) -> None:
    proc = subprocess.run(
        [
            str(qemu_img),
            "create",
            "-q",
            "-f",
            "qcow2",
            "-b",
            str(base_raw),
            "-F",
            "raw",
            str(overlay_path),
        ],
        shell=False,
        capture_output=True,
        text=True,
        timeout=15.0,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"qemu-img overlay create failed: {proc.stderr.strip()}")


def _escape_qemu_drive_path(path: Path) -> str:
    return str(path).replace(",", ",,")


def _build_overlay_qemu_args(
    qemu_bin: Path,
    *,
    kernel_path: Path,
    initramfs_path: Path,
    overlay_path: Path,
    overlay_format: str,
    job_disk_path: Path,
    capture_disk_path: Path | None = None,
    memory_mb: int = 512,
) -> list[str]:
    cmd = [
        str(qemu_bin),
        "-accel",
        "whpx",
        "-machine",
        "q35",
        "-cpu",
        "max",
        "-m",
        str(memory_mb),
        "-smp",
        "1",
        "-nographic",
        "-no-reboot",
        "-nic",
        "none",
        "-kernel",
        str(kernel_path),
        "-initrd",
        str(initramfs_path),
        "-append",
        "console=ttyS0 panic=-1 quiet",
        "-drive",
        f"file={_escape_qemu_drive_path(overlay_path)},if=virtio,format={overlay_format},readonly=on",
        "-drive",
        f"file={_escape_qemu_drive_path(job_disk_path)},if=virtio,format=raw,readonly=on",
    ]
    if capture_disk_path is not None:
        cmd.extend(["-drive", f"file={_escape_qemu_drive_path(capture_disk_path)},if=virtio,format=raw"])
    cmd.extend(["-serial", "stdio", "-monitor", "none"])
    return cmd


def _kill_and_reap_process(proc: subprocess.Popen[bytes]) -> None:
    proc.kill()
    try:
        proc.wait(timeout=5.0)
    except subprocess.TimeoutExpired:
        pass


def _close_pipes(proc: subprocess.Popen[bytes]) -> None:
    for pipe in (proc.stdout, proc.stderr):
        if pipe is not None:
            try:
                pipe.close()
            except OSError:
                pass


def _capture_process_output(
    cmd: list[str],
    *,
    timeout_s: float,
    max_capture_bytes: int,
) -> tuple[int, bool, bytes, int]:
    chunks: list[bytes] = []
    collected = 0
    total_seen = 0
    lock = threading.Lock()
    timed_out = False
    proc = subprocess.Popen(
        cmd,
        shell=False,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )

    def _drain(stream: Any) -> None:
        nonlocal collected, total_seen
        if stream is None:
            return
        read_fn = getattr(stream, "read1", stream.read)
        while True:
            data = read_fn(65536)
            if not data:
                break
            with lock:
                total_seen += len(data)
                if collected < max_capture_bytes:
                    take = data[: max_capture_bytes - collected]
                    chunks.append(take)
                    collected += len(take)

    out_t = threading.Thread(target=_drain, args=(proc.stdout,), daemon=True)
    err_t = threading.Thread(target=_drain, args=(proc.stderr,), daemon=True)
    out_t.start()
    err_t.start()
    try:
        proc.wait(timeout=timeout_s)
    except subprocess.TimeoutExpired:
        timed_out = True
        _kill_and_reap_process(proc)
    except BaseException:
        _kill_and_reap_process(proc)
        raise
    finally:
        out_t.join(timeout=2.0)
        err_t.join(timeout=2.0)
        _close_pipes(proc)
    return proc.returncode, timed_out, b"".join(chunks), total_seen


def _parse_cap_written(console_bytes: bytes) -> int:
    for line in console_bytes.decode("utf-8", errors="replace").splitlines():
        if line.strip().startswith("__TF_P4_CAP_WRITTEN__="):
            return int(line.strip().split("=", 1)[1])
    return 0


def _prepare_guest_disks(
    qemu_img: Path | None,
    *,
    rootfs_path: Path,
    scratch_root: Path,
    tracker: lgs.DisposableDiskTracker,
    job_id: str,
    script_source: str,
    attach_capture_disk: bool,
) -> tuple[Path, Path | None, Path | None, Path, str]:
    job_disk = scratch_root / f"job-{job_id}.raw"
    lgs._pack_job_disk(script_source, job_disk)
    tracker.register(job_disk)

    capture_disk: Path | None = None
    if attach_capture_disk:
        capture_disk = scratch_root / f"job-{job_id}-stream.raw"
        capture_disk.write_bytes(b"\x00" * _OUTPUT_CAP_DISK_BYTES)
        tracker.register(capture_disk)

    if qemu_img is not None:
        overlay_disk: Path = scratch_root / f"job-{job_id}-overlay.qcow2"
        _create_qcow2_overlay(qemu_img, rootfs_path, overlay_disk)
        tracker.register(overlay_disk)
        return job_disk, overlay_disk, capture_disk, overlay_disk, "qcow2"
    return job_disk, None, capture_disk, rootfs_path, "raw"


def _run_guest_with_overlay(
    qemu_bin: Path,
    qemu_img: Path | None,
    *,
    guest_dir: Path,
    scratch_root: Path,
    tracker: lgs.DisposableDiskTracker,
    job_id: str,
    script_source: str,
    attach_capture_disk: bool = False,
    timeout_s: float = 45.0,
    max_capture_bytes: int = MAX_OUTPUT_BYTES + 131072,
) -> dict[str, Any]:
    job_disk, overlay_disk, capture_disk, disk_arg, disk_fmt = _prepare_guest_disks(
        qemu_img,
        rootfs_path=guest_dir / "debian12-bookworm-slim.squashfs",
        scratch_root=scratch_root,
        tracker=tracker,
        job_id=job_id,
        script_source=script_source,
        attach_capture_disk=attach_capture_disk,
    )
    cmd = _build_overlay_qemu_args(
        qemu_bin,
        kernel_path=guest_dir / "vmlinuz-debian12-bookworm",
        initramfs_path=guest_dir / "initramfs-debian12-bookworm.img",
        overlay_path=disk_arg,
        overlay_format=disk_fmt,
        job_disk_path=job_disk,
        capture_disk_path=capture_disk,
    )

    t0 = time.perf_counter()
    timed_out = False
    returncode = -1
    total_seen = 0
    console_bytes = b""
    stream_bytes = b""
    try:
        returncode, timed_out, console_bytes, total_seen = _capture_process_output(
            cmd, timeout_s=timeout_s, max_capture_bytes=max_capture_bytes
        )
        if capture_disk is not None and capture_disk.is_file():
            stream_bytes = capture_disk.read_bytes()
    finally:
        outcome = "cancel" if timed_out else ("pass" if returncode == 0 else "fail")
        job_disp = tracker.dispose(job_disk, outcome=outcome)
        overlay_disp = tracker.dispose(overlay_disk, outcome=outcome) if overlay_disk else None
        cap_disp = tracker.dispose(capture_disk, outcome=outcome) if capture_disk else None

    duration_ms = round((time.perf_counter() - t0) * 1000.0, 3)
    if attach_capture_disk:
        total_seen = _parse_cap_written(console_bytes)
        raw_bytes = stream_bytes[:total_seen]
    else:
        raw_bytes = console_bytes
    bounded, truncated = lgs.truncate_pipe_output(raw_bytes, max_bytes=MAX_OUTPUT_BYTES)

    return {
        "job_id": job_id,
        "qcow2_overlay_used": overlay_disk is not None,
        "duration_ms": duration_ms,
        "qemu_returncode": returncode,
        "timed_out": timed_out,
        "raw_bytes_seen": total_seen,
        "bounded_bytes": bounded,
        "truncated": truncated,
        "job_disk_disposed": bool(job_disp["deleted"]),
        "overlay_disposed": bool(overlay_disp["deleted"]) if overlay_disp else None,
        "capture_disk_disposed": bool(cap_disp["deleted"]) if cap_disp else None,
    }


def _reap_simulated_orphan(staging_root: Path) -> dict[str, Any]:
    orphan_dir = staging_root / "job-orphan-sim"
    orphan_dir.mkdir(parents=True, exist_ok=True)
    orphan_file = orphan_dir / "overlay.qcow2"
    orphan_file.write_bytes(b"orphan-placeholder")
    reaped: list[str] = []
    for entry in list(staging_root.iterdir()):
        if entry.name.startswith("job-") and entry.is_dir() and not entry.is_symlink():
            shutil.rmtree(entry)
            reaped.append(entry.name)
    remaining = sorted(p.name for p in staging_root.iterdir())
    return {
        "reaped_dirs": reaped,
        "remaining_entries": remaining,
        "passed": "job-orphan-sim" in reaped and not remaining,
    }


def run_phase4_isolation_probe(cache_dir: Path = lgs.DEFAULT_CACHE_DIR) -> dict[str, Any]:
    """Execute all 7 live WHPX sibling-VM isolation assertions."""
    assets = lgs.detect_local_tier2_assets(cache_dir)
    if not assets["all_ready"]:
        raise RuntimeError(f"Guest assets or QEMU not ready: {assets['missing']}")
    qemu_bin, qemu_source = lgs.resolve_qemu_binary(cache_dir)
    assert qemu_bin is not None
    qemu_img = _resolve_qemu_img(qemu_bin)
    guest_dir = cache_dir / "guest"
    rootfs_path = guest_dir / "debian12-bookworm-slim.squashfs"
    base_sha_before = _sha256_file(rootfs_path)

    with tempfile.TemporaryDirectory(prefix="tf-p4-whpx-") as tmpdir:
        scratch_root = Path(tmpdir)
        tracker = lgs.DisposableDiskTracker(scratch_root)
        try:
            iso_run = _run_guest_with_overlay(
                qemu_bin,
                qemu_img,
                guest_dir=guest_dir,
                scratch_root=scratch_root,
                tracker=tracker,
                job_id="iso-checks",
                script_source=_ISOLATION_GUEST_SCRIPT,
                timeout_s=45.0,
            )
            cap_run = _run_guest_with_overlay(
                qemu_bin,
                qemu_img,
                guest_dir=guest_dir,
                scratch_root=scratch_root,
                tracker=tracker,
                job_id="output-cap",
                script_source=_OUTPUT_CAP_GUEST_SCRIPT,
                attach_capture_disk=True,
                timeout_s=45.0,
            )
        finally:
            leftover_files = sorted(p.name for p in scratch_root.iterdir())

        orphan_check = _reap_simulated_orphan(scratch_root)

    iso_text = iso_run["bounded_bytes"].decode("utf-8", errors="replace")
    guest_report: dict[str, Any] = {}
    for line in iso_text.splitlines():
        if line.strip().startswith("__TF_P4_ISOLATION__="):
            guest_report = json.loads(line.strip().split("=", 1)[1])
    guest_exit = lgs._parse_guest_exit_code(iso_text)

    cap_bytes = cap_run["bounded_bytes"]
    marker_present = cap_bytes.endswith(TRUNCATION_MARKER)
    output_cap_check = {
        "capture_mode": "guest_virtio_disk_capture_4mib_truncation",
        "live_pipe_streaming_verified": False,
        "raw_bytes_seen": cap_run["raw_bytes_seen"],
        "bounded_length": len(cap_bytes),
        "max_output_bytes": MAX_OUTPUT_BYTES,
        "truncated": cap_run["truncated"],
        "marker_present": marker_present,
        "duration_ms": cap_run["duration_ms"],
        "passed": (
            cap_run["truncated"] is True
            and len(cap_bytes) == MAX_OUTPUT_BYTES
            and marker_present
            and not cap_run["timed_out"]
        ),
    }

    base_sha_after = _sha256_file(rootfs_path)
    base_immutable = base_sha_before == base_sha_after
    qcow2_used = bool(iso_run["qcow2_overlay_used"] and cap_run["qcow2_overlay_used"])
    disposal_ok = (
        tracker.active_count == 0
        and not leftover_files
        and base_immutable
        and iso_run["job_disk_disposed"]
        and cap_run["job_disk_disposed"]
        and (iso_run["overlay_disposed"] is not False)
        and (cap_run["overlay_disposed"] is not False)
        and (cap_run["capture_disk_disposed"] is not False)
    )

    checks = {
        "ro_root_blocks_writes": bool(
            guest_report.get("ro_root", {}).get("root_ro")
            and guest_report.get("ro_root", {}).get("write_blocked")
        ),
        "tmp_writable_and_exec": bool(guest_report.get("tmp_exec", {}).get("passed")),
        "zero_host_drives_or_secrets": bool(guest_report.get("no_host_leaks", {}).get("passed")),
        "outbound_egress_blocked": bool(guest_report.get("egress_blocked", {}).get("passed")),
        "guest_self_rlimits_verified": bool(guest_report.get("rlimits", {}).get("passed")),
        "launcher_enforced_rlimits_verified": False,
        "output_cap_disk_capture_4mib_truncated": bool(output_cap_check["passed"]),
        "qcow2_overlay_used": qcow2_used,
        "overlay_disposed_and_orphan_reaped": bool(disposal_ok and orphan_check["passed"]),
    }
    required_checks = {
        k: v for k, v in checks.items() if k != "launcher_enforced_rlimits_verified"
    }
    overall_pass = guest_exit == 0 and qcow2_used and all(required_checks.values())

    return {
        "schema_version": "1.0.0",
        "phase": "04.4",
        "status": "PASS" if overall_pass else "FAIL",
        "execution_mode": "qemu_whpx_debian12_bookworm_glibc",
        "qemu_source": qemu_source,
        "qcow2_overlay_used": qcow2_used,
        "docker_used_at_runtime": False,
        "host_python_substituted_for_guest": False,
        "base_image_sha256_before": base_sha_before,
        "base_image_sha256_after": base_sha_after,
        "base_image_unmodified": base_immutable,
        "guest_exit_code": guest_exit,
        "isolation_run_ms": iso_run["duration_ms"],
        "checks": checks,
        "guest_report": guest_report,
        "output_cap_check": output_cap_check,
        "disposal": {
            "active_remaining": tracker.active_count,
            "leftover_files": leftover_files,
            "total_disposed": len(tracker.history),
            "all_deleted": disposal_ok,
            "orphan_reconcile": orphan_check,
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT_PATH)
    args = parser.parse_args()

    result = run_phase4_isolation_probe()
    rendered = json.dumps(result, indent=2) + "\n"
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(rendered, encoding="utf-8")
    print(rendered)
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())

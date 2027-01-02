"""Tests for Phase 3b sandbox seccomp profile, OCI runtime allowlist, and runner hardening."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from orchestrator import sandbox_exec, sandbox_runner

REPO_ROOT = Path(__file__).resolve().parents[3]
SECCOMP_PROFILE_PATH = REPO_ROOT / "deploy" / "sandbox-seccomp.json"

REQUIRED_BLOCKED_SYSCALLS: frozenset[str] = frozenset(
    {
        "ptrace",
        "process_vm_readv",
        "process_vm_writev",
        "bpf",
        "io_uring_setup",
        "io_uring_enter",
        "io_uring_register",
        "userfaultfd",
        "keyctl",
        "add_key",
        "request_key",
        "kexec_load",
        "kexec_file_load",
        "mount",
        "umount2",
        "pivot_root",
        "unshare",
        "setns",
        "perf_event_open",
        "init_module",
        "finit_module",
        "delete_module",
        "reboot",
        "swapon",
        "swapoff",
        # Phase 04.3 residual seccomp hardening (AUD-17, AUD-43):
        "fanotify_mark",
        "adjtimex",
        "modify_ldt",
    }
)


@pytest.fixture(autouse=True)
def _clean_sandbox_hardening_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SANDBOX_RUNTIME", raising=False)
    monkeypatch.delenv("SANDBOX_SECCOMP_ENABLED", raising=False)
    monkeypatch.delenv("SANDBOX_SECCOMP_PROFILE", raising=False)


def test_deploy_seccomp_profile_is_valid_docker_profile_with_denylist() -> None:
    assert SECCOMP_PROFILE_PATH.is_file(), f"Missing {SECCOMP_PROFILE_PATH}"
    data = json.loads(SECCOMP_PROFILE_PATH.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    assert data["defaultAction"] == "SCMP_ACT_ERRNO"
    assert isinstance(data.get("archMap"), list) and data["archMap"]
    arches = {entry.get("architecture") for entry in data["archMap"]}
    assert "SCMP_ARCH_X86_64" in arches
    assert "SCMP_ARCH_AARCH64" in arches

    allowed: set[str] = set()
    unconditional_allowed: set[str] = set()
    for rule in data["syscalls"]:
        if rule.get("action") == "SCMP_ACT_ALLOW":
            names = rule.get("names", [])
            allowed.update(names)
            if not rule.get("args"):
                unconditional_allowed.update(names)

    leaked = REQUIRED_BLOCKED_SYSCALLS & allowed
    assert not leaked, f"Required blocked syscalls must not be allowed: {sorted(leaked)}"

    # memfd_create is intentionally retained: required by glibc/Python/JIT runtimes
    # without host escape risk inside a read-only, zero-NIC container/VM.
    assert "memfd_create" in allowed

    # Phase 04.3: clone mask must include CLONE_NEWTIME (0x80) -> 0x7e020080 (2114060416).
    clone_rules = [
        rule
        for rule in data["syscalls"]
        if "clone" in rule.get("names", []) and rule.get("action") == "SCMP_ACT_ALLOW"
    ]
    assert len(clone_rules) == 1
    assert clone_rules[0]["args"][0]["value"] == 2114060416
    assert "CLONE_NEWTIME" in clone_rules[0].get("comment", "")

    # Phase 04.3 / QA34 fix: ioctl must NOT be unconditionally allowed or use SCMP_ACT_ERRNO
    # (runc silently drops SCMP_ACT_ERRNO ioctl rules and ORs multi-arg rules).
    assert "ioctl" not in unconditional_allowed
    assert not any(
        rule.get("names") == ["ioctl"] and rule.get("action") == "SCMP_ACT_ERRNO"
        for rule in data["syscalls"]
    )
    ioctl_allow_rules = [
        rule
        for rule in data["syscalls"]
        if rule.get("names") == ["ioctl"] and rule.get("action") == "SCMP_ACT_ALLOW"
    ]
    assert len(ioctl_allow_rules) == 42  # 28 high-bit rules + 14 low-nibble rules
    for rule in ioctl_allow_rules:
        args = rule.get("args") or []
        assert len(args) == 1, "Every ioctl rule must be single-arg to prevent runc OR-bypass"
        arg = args[0]
        assert arg["index"] == 1
        assert arg["op"] == "SCMP_CMP_MASKED_EQ"
        assert 0 <= arg["value"] <= 0xFFFFFFFF

    def _eval_ioctl(cmd: int) -> bool:
        for rule in ioctl_allow_rules:
            arg = rule["args"][0]
            if (cmd & arg["value"]) == arg["valueTwo"]:
                return True
        return False

    # Denied (TIOCSTI 0x5412, TIOCLINUX 0x541C, including upper 32-bit variants).
    for denied in (
        0x5412,
        0x541C,
        (1 << 32) | 0x5412,
        (1 << 32) | 0x541C,
        (0xDEADBEEF << 32) | 0x5412,
        (0xDEADBEEF << 32) | 0x541C,
    ):
        assert _eval_ioctl(denied) is False, f"ioctl 0x{denied:x} must be denied"

    # Allowed (common ttys/sockets, 0, all other 0x5410..0x541F, and 64-bit cmds).
    for ok_cmd in (
        0,
        0x5401,  # TCGETS
        0x5413,  # TIOCGWINSZ
        0x541B,  # FIONREAD
        (1 << 32) | 0x5413,
        0xCAFEBABE12345678,
        *(0x5410 | n for n in range(16) if n not in (2, 12)),
    ):
        assert _eval_ioctl(ok_cmd) is True, f"ioctl 0x{ok_cmd:x} must be allowed"


def test_sandbox_security_flags_remain_unmodified_and_complete() -> None:
    expected = (
        "--user=65534:65534",
        "--pids-limit=256",
        "--ulimit=nofile=1024:2048",
        "--ulimit=nproc=512:512",
        "--network=none",
        "--memory-swap=0",
        "--cpus=1",
        "--read-only",
        "--tmpfs=/tmp:size=64m,mode=1777,exec",
        "--security-opt=no-new-privileges:true",
        "--cap-drop=ALL",
    )
    assert sandbox_exec.SANDBOX_SECURITY_FLAGS == expected

    args = sandbox_exec.build_sandbox_args(
        docker_bin="docker",
        workspace_dir="/workspace/job",
        base_image="python:3.12-slim",
        command="pytest -q",
        timeout_seconds=10,
        memory_mb=256,
    )
    for flag in expected:
        assert flag in args
    assert not any(arg.startswith("--runtime=") for arg in args)
    assert f"--security-opt=seccomp={SECCOMP_PROFILE_PATH.resolve()}" in args


@pytest.mark.parametrize("runtime", ["", "runc", "runsc", "kata-runtime", "kata"])
def test_validate_sandbox_runtime_accepts_allowlist(
    monkeypatch: pytest.MonkeyPatch, runtime: str
) -> None:
    assert sandbox_exec.validate_sandbox_runtime(runtime) == runtime
    assert sandbox_exec.validate_sandbox_runtime(f"  {runtime}  ") == runtime

    monkeypatch.setenv("SANDBOX_RUNTIME", runtime)
    args = sandbox_exec.build_sandbox_args(
        docker_bin="docker",
        workspace_dir="/workspace/job",
        base_image="python:3.12-slim",
        command="true",
        timeout_seconds=10,
        memory_mb=128,
    )
    for flag in sandbox_exec.SANDBOX_SECURITY_FLAGS:
        assert flag in args
    if runtime:
        assert f"--runtime={runtime}" in args
    else:
        assert not any(arg.startswith("--runtime=") for arg in args)


def test_validate_sandbox_runtime_none_returns_empty() -> None:
    assert sandbox_exec.validate_sandbox_runtime(None) == ""


@pytest.mark.parametrize(
    "bad_runtime",
    [
        "nvidia",
        "crun",
        "RUNC",
        "--privileged",
        "runc --privileged",
        "--runtime=runsc",
        "runsc;id",
        "runc\n--cap-add=ALL",
        "runc\r",
        "runc\x00",
    ],
)
def test_validate_sandbox_runtime_rejects_unknown_or_injected_values(
    monkeypatch: pytest.MonkeyPatch, bad_runtime: str
) -> None:
    with pytest.raises(ValueError):
        sandbox_exec.validate_sandbox_runtime(bad_runtime)

    with pytest.raises(ValueError):
        sandbox_exec.build_sandbox_args(
            docker_bin="docker",
            workspace_dir="/workspace/job",
            base_image="python:3.12-slim",
            command="true",
            timeout_seconds=10,
            memory_mb=128,
            runtime=bad_runtime,
        )

    if "\x00" not in bad_runtime:
        monkeypatch.setenv("SANDBOX_RUNTIME", bad_runtime)
        with pytest.raises(ValueError):
            sandbox_exec.build_sandbox_args(
                docker_bin="docker",
                workspace_dir="/workspace/job",
                base_image="python:3.12-slim",
                command="true",
                timeout_seconds=10,
                memory_mb=128,
            )


def test_seccomp_enabled_env_defaults_to_repo_profile(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SANDBOX_SECCOMP_ENABLED", "true")
    args = sandbox_exec.build_sandbox_args(
        docker_bin="docker",
        workspace_dir="/workspace/job",
        base_image="python:3.12-slim",
        command="true",
        timeout_seconds=10,
        memory_mb=128,
    )
    expected_flag = f"--security-opt=seccomp={SECCOMP_PROFILE_PATH.resolve()}"
    assert expected_flag in args
    assert "--security-opt=no-new-privileges:true" in args
    for flag in sandbox_exec.SANDBOX_SECURITY_FLAGS:
        assert flag in args


def test_seccomp_custom_profile_env_and_explicit_disable(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    custom = tmp_path / "custom-seccomp.json"
    custom.write_text('{"defaultAction":"SCMP_ACT_ALLOW","syscalls":[]}\n', encoding="utf-8")

    monkeypatch.setenv("SANDBOX_SECCOMP_PROFILE", str(custom))
    args = sandbox_exec.build_sandbox_args(
        docker_bin="docker",
        workspace_dir="/workspace/job",
        base_image="python:3.12-slim",
        command="true",
        timeout_seconds=10,
        memory_mb=128,
    )
    assert f"--security-opt=seccomp={custom.resolve()}" in args

    # Explicit SANDBOX_SECCOMP_ENABLED=false disables seccomp even if profile path is set.
    monkeypatch.setenv("SANDBOX_SECCOMP_ENABLED", "false")
    disabled_args = sandbox_exec.build_sandbox_args(
        docker_bin="docker",
        workspace_dir="/workspace/job",
        base_image="python:3.12-slim",
        command="true",
        timeout_seconds=10,
        memory_mb=128,
    )
    assert not any(arg.startswith("--security-opt=seccomp=") for arg in disabled_args)

    # Explicit seccomp_profile argument overrides env vars.
    override_args = sandbox_exec.build_sandbox_args(
        docker_bin="docker",
        workspace_dir="/workspace/job",
        base_image="python:3.12-slim",
        command="true",
        timeout_seconds=10,
        memory_mb=128,
        seccomp_profile=custom,
    )
    assert f"--security-opt=seccomp={custom.resolve()}" in override_args

    cleared_args = sandbox_exec.build_sandbox_args(
        docker_bin="docker",
        workspace_dir="/workspace/job",
        base_image="python:3.12-slim",
        command="true",
        timeout_seconds=10,
        memory_mb=128,
        seccomp_profile="",
    )
    assert not any(arg.startswith("--security-opt=seccomp=") for arg in cleared_args)


def test_validate_seccomp_profile_rejects_invalid_paths(tmp_path: Path) -> None:
    missing_json = tmp_path / "missing.json"
    not_json = tmp_path / "profile.txt"
    not_json.write_text("{}", encoding="utf-8")
    dir_json = tmp_path / "dir.json"
    dir_json.mkdir()

    for bad in (
        "",
        "   ",
        "unconfined",
        "UNCONFINED",
        str(missing_json),
        str(not_json),
        str(dir_json),
        f"{tmp_path / 'a.json'}\n--privileged",
        f"{tmp_path / 'a.json'}\r",
        f"{tmp_path / 'a.json'}\x00",
    ):
        with pytest.raises(ValueError):
            sandbox_exec.validate_seccomp_profile(bad)


def test_default_seccomp_profile_path_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(Path, "is_file", lambda self: False)
    fallback = sandbox_exec.default_seccomp_profile_path()
    assert fallback == Path.cwd() / "deploy" / "sandbox-seccomp.json"


def test_run_in_sandbox_local_applies_runtime_and_seccomp(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    workspace = tmp_path / "ws"
    workspace.mkdir()
    monkeypatch.setenv("SANDBOX_RUNTIME", "runsc")
    monkeypatch.setenv("SANDBOX_SECCOMP_ENABLED", "true")

    captured: list[tuple[str, ...]] = []

    class _Proc:
        returncode = 0

        async def communicate(self) -> tuple[bytes, bytes]:
            return b"ok\n", b""

    async def _image_ok(_docker_bin: str, _image: str) -> None:
        return None

    async def _exec(*args: str, **_kwargs: Any) -> _Proc:
        captured.append(tuple(str(a) for a in args))
        return _Proc()

    monkeypatch.setattr(sandbox_exec, "ensure_sandbox_image", _image_ok)
    monkeypatch.setattr(sandbox_exec.asyncio, "create_subprocess_exec", _exec)

    res = asyncio.run(
        sandbox_exec.run_in_sandbox_local(
            docker_bin="docker",
            workspace_dir=workspace,
            base_image="python:3.12-slim",
            command="python -c 'print(1)'",
        )
    )
    assert res.succeeded is True
    assert len(captured) == 1
    assert "--runtime=runsc" in captured[0]
    assert f"--security-opt=seccomp={SECCOMP_PROFILE_PATH.resolve()}" in captured[0]

    # Explicit seccomp_profile path also passes through run_in_sandbox_local.
    custom = tmp_path / "explicit.json"
    custom.write_text('{"defaultAction":"SCMP_ACT_ALLOW","syscalls":[]}\n', encoding="utf-8")
    res_explicit = asyncio.run(
        sandbox_exec.run_in_sandbox_local(
            docker_bin="docker",
            workspace_dir=workspace,
            base_image="python:3.12-slim",
            command="true",
            runtime="kata",
            seccomp_profile=custom,
        )
    )
    assert res_explicit.succeeded is True
    assert "--runtime=kata" in captured[1]
    assert f"--security-opt=seccomp={custom.resolve()}" in captured[1]

    # Invalid runtime fails fast before any image check.
    monkeypatch.setenv("SANDBOX_RUNTIME", "invalid-runtime")
    with pytest.raises(ValueError, match="Disallowed sandbox runtime"):
        asyncio.run(
            sandbox_exec.run_in_sandbox_local(
                docker_bin="docker",
                workspace_dir=workspace,
                base_image="python:3.12-slim",
                command="true",
            )
        )


def test_run_in_sandbox_remote_forwards_validated_runtime(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SANDBOX_RUNTIME", "kata-runtime")
    captured: dict[str, Any] = {}

    class _Response:
        status_code = 200
        text = "{}"

        def json(self) -> dict[str, Any]:
            return {"exit_code": 0, "stdout": "ok", "stderr": ""}

    class _FakeClient:
        is_closed = False

        async def post(
            self,
            _url: str,
            *,
            json: dict[str, Any],
            headers: dict[str, str],
            timeout: float,
        ) -> _Response:
            del headers, timeout
            captured["body"] = json
            return _Response()

    monkeypatch.setattr(sandbox_exec, "_get_sandbox_http_client", lambda: _FakeClient())
    result = asyncio.run(
        sandbox_exec.run_in_sandbox_remote(
            executor_url="http://sandbox-runner:8020",
            workspace_dir="/sandbox-workspace/job",
            base_image="python:3.12-slim",
            command="true",
        )
    )
    assert result.succeeded is True
    assert captured["body"]["runtime"] == "kata-runtime"

    with pytest.raises(ValueError, match="Disallowed sandbox runtime"):
        asyncio.run(
            sandbox_exec.run_in_sandbox_remote(
                executor_url="http://sandbox-runner:8020",
                workspace_dir="/sandbox-workspace/job",
                base_image="python:3.12-slim",
                command="true",
                runtime="runc --privileged",
            )
        )


def test_sandbox_runner_health_and_execute_hardening(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("INTERNAL_SERVICE_API_KEY", "runner-secret-key")
    headers = {"Authorization": "Bearer runner-secret-key"}
    client = TestClient(sandbox_runner.app)

    # 1. Default health posture (fail-closed seccomp enabled when bundled profile exists)
    resp = client.get("/internal/sandbox/health", headers=headers)
    assert resp.status_code == 200
    assert resp.json() == {
        "ok": True,
        "runner": "sandbox-runner",
        "runtime": "default",
        "seccomp_enabled": True,
    }

    # Explicit opt-out disables seccomp reporting
    monkeypatch.setenv("SANDBOX_SECCOMP_ENABLED", "false")
    resp_off = client.get("/internal/sandbox/health", headers=headers)
    assert resp_off.status_code == 200
    assert resp_off.json()["seccomp_enabled"] is False

    # 2. Hardened health posture
    monkeypatch.setenv("SANDBOX_RUNTIME", "runsc")
    monkeypatch.setenv("SANDBOX_SECCOMP_ENABLED", "true")
    resp = client.get("/internal/sandbox/health", headers=headers)
    assert resp.status_code == 200
    assert resp.json() == {
        "ok": True,
        "runner": "sandbox-runner",
        "runtime": "runsc",
        "seccomp_enabled": True,
    }

    # 3. Invalid server hardening fails closed on health (503) and execute (400)
    monkeypatch.setenv("SANDBOX_RUNTIME", "bad-runtime")
    bad_health = client.get("/internal/sandbox/health", headers=headers)
    assert bad_health.status_code == 503

    bad_exec = client.post(
        "/internal/sandbox/execute",
        headers=headers,
        json={
            "workspace_dir": "/sandbox-workspace/job",
            "base_image": "python:3.12-slim",
            "command": "true",
        },
    )
    assert bad_exec.status_code == 400

    # 4. Execute forwards runner runtime & seccomp, and blocks downgrade/conflict
    monkeypatch.setenv("SANDBOX_RUNTIME", "runsc")
    monkeypatch.setenv("SANDBOX_SECCOMP_ENABLED", "true")
    seen_calls: list[dict[str, Any]] = []

    async def _fake_local(**kwargs: Any) -> sandbox_exec.SandboxResult:
        seen_calls.append(kwargs)
        return sandbox_exec.SandboxResult(
            exit_code=0,
            stdout="ok",
            stderr="",
            timed_out=False,
            timeout_seconds=30,
            memory_limit_mb=256,
            base_image=str(kwargs["base_image"]),
        )

    monkeypatch.setattr("orchestrator.sandbox_runner.run_in_sandbox_local", _fake_local)

    # Client requesting empty runtime cannot downgrade runner's pinned runsc.
    ok_resp = client.post(
        "/internal/sandbox/execute",
        headers=headers,
        json={
            "workspace_dir": "/sandbox-workspace/job",
            "base_image": "python:3.12-slim",
            "command": "true",
            "runtime": "",
        },
    )
    assert ok_resp.status_code == 200
    assert seen_calls[-1]["runtime"] == "runsc"
    assert seen_calls[-1]["seccomp_profile"] == str(SECCOMP_PROFILE_PATH.resolve())

    # Client requesting conflicting runtime is rejected with 400.
    conflict_resp = client.post(
        "/internal/sandbox/execute",
        headers=headers,
        json={
            "workspace_dir": "/sandbox-workspace/job",
            "base_image": "python:3.12-slim",
            "command": "true",
            "runtime": "runc",
        },
    )
    assert conflict_resp.status_code == 400

    # Client requesting allowlisted runtime when runner has no pinned SANDBOX_RUNTIME succeeds.
    monkeypatch.delenv("SANDBOX_RUNTIME", raising=False)
    opt_in_resp = client.post(
        "/internal/sandbox/execute",
        headers=headers,
        json={
            "workspace_dir": "/sandbox-workspace/job",
            "base_image": "python:3.12-slim",
            "command": "true",
            "runtime": "kata",
        },
    )
    assert opt_in_resp.status_code == 200
    assert seen_calls[-1]["runtime"] == "kata"

    # Client attempting flag injection is rejected with 400.
    injected_resp = client.post(
        "/internal/sandbox/execute",
        headers=headers,
        json={
            "workspace_dir": "/sandbox-workspace/job",
            "base_image": "python:3.12-slim",
            "command": "true",
            "runtime": "runsc --privileged",
        },
    )
    assert injected_resp.status_code == 400

"""Security, error-handling, and standards hardening tests (v2.7.0 audit)."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import socket
import stat
import sys
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import HTTPException

ROOT = Path(__file__).resolve().parents[2]
ORCH = ROOT / "services" / "orchestrator"
if str(ORCH) not in sys.path:
    sys.path.insert(0, str(ORCH))

from orchestrator import (  # noqa: E402
    baseline_verification,
    dependency_provisioner,
    knowledge_embeddings,
    project_bus,
    security_engineering,
    slice_quality_gate,
    workspace_api,
    workspace_archive,
    workspace_git,
)
from orchestrator.llm_delegation import config as llm_config  # noqa: E402
from orchestrator.mission_flow_v2 import (  # noqa: E402
    delivery_artifacts,
    runtime_polish_helpers,
    runtime_qc_helpers,
    runtime_repair_helpers,
)

# ---------------------------------------------------------------------------
# Security H3: dependency_provisioner.py
# ---------------------------------------------------------------------------


def test_sanitized_pm_env_excludes_secrets_and_keeps_toolchain_vars(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Patch os.environ mapping directly so lowercase proxy keys are tested on Windows too.
    monkeypatch.setattr(
        dependency_provisioner.os,
        "environ",
        {
            "INTERNAL_SERVICE_API_KEY": "super-secret-internal",
            "OPENAI_API_KEY": "sk-secret-openai",
            "GEMINI_API_KEY": "gem-secret",
            "POSTGRES_URL": "postgresql://user:pass@db/main",
            "PIP_TIMEOUT": "30",
            "NPM_CONFIG_LOGLEVEL": "warn",
            "HTTPS_PROXY": "http://proxy.local:8080",
            "http_proxy": "http://proxy.local:8080",
        },
    )

    env = dependency_provisioner._sanitized_pm_env({"HOME": "/tmp/safe-home"})
    assert "INTERNAL_SERVICE_API_KEY" not in env
    assert "OPENAI_API_KEY" not in env
    assert "GEMINI_API_KEY" not in env
    assert "POSTGRES_URL" not in env
    assert env["PIP_TIMEOUT"] == "30"
    assert env["NPM_CONFIG_LOGLEVEL"] == "warn"
    assert env["HTTPS_PROXY"] == "http://proxy.local:8080"
    assert env["http_proxy"] == "http://proxy.local:8080"
    assert env["HOME"] == "/tmp/safe-home"


def test_provision_and_npm_unpack_never_leak_secrets(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("INTERNAL_SERVICE_API_KEY", "leak-probe-secret")
    monkeypatch.setenv("POSTGRES_URL", "postgresql://leak:probe@db/x")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "ant-leak-probe")

    ws_py = tmp_path / "py-ws"
    ws_py.mkdir()
    (ws_py / "requirements.txt").write_text("flask==3.0.3\n", encoding="utf-8")
    seen_py_env: dict[str, str] = {}

    def fake_py_fetch(cmd: list[str], cwd: Path, env: dict[str, str]) -> tuple[int, str, str]:
        seen_py_env.update(env)
        return 0, "", ""

    dependency_provisioner.provision_workspace_dependencies(
        ws_py,
        mission_id="m-env-py",
        language="python",
        dep_cache_root=tmp_path / "cache-py",
        execute_fetch=True,
        fetcher=fake_py_fetch,
    )
    assert "INTERNAL_SERVICE_API_KEY" not in seen_py_env
    assert "POSTGRES_URL" not in seen_py_env
    assert "ANTHROPIC_API_KEY" not in seen_py_env

    ws_js = tmp_path / "js-ws"
    ws_js.mkdir()
    (ws_js / "package.json").write_text(
        json.dumps({"name": "safe-app", "dependencies": {"express": "^4.19.2"}}),
        encoding="utf-8",
    )
    seen_npm_env: dict[str, str] = {}

    def fake_run(cmd: list[str], *, cwd: Path, env: dict[str, str], timeout_s: float = 120.0):
        seen_npm_env.update(env)
        return 0, "", ""

    monkeypatch.setattr(dependency_provisioner, "_run_no_exec_command", fake_run)
    warnings: list[str] = []
    dependency_provisioner._unpack_npm_packages(tmp_path / "cache-js", ws_js, warnings)
    assert "INTERNAL_SERVICE_API_KEY" not in seen_npm_env
    assert "POSTGRES_URL" not in seen_npm_env
    assert "ANTHROPIC_API_KEY" not in seen_npm_env
    assert seen_npm_env.get("NPM_CONFIG_IGNORE_SCRIPTS") == "true"
    assert seen_npm_env.get("NPM_CONFIG_USERCONFIG") == os.devnull
    assert seen_npm_env.get("NPM_CONFIG_GLOBALCONFIG") == os.devnull


def test_npm_run_fetch_uses_staged_dir_without_npmrc_and_disables_configs(
    tmp_path: Path,
) -> None:
    ws = tmp_path / "npm-ws"
    ws.mkdir()
    (ws / "package.json").write_text(
        json.dumps({"name": "app", "dependencies": {"lodash": "^4.17.21"}}),
        encoding="utf-8",
    )
    (ws / "package-lock.json").write_text('{"name":"app","lockfileVersion":3}\n', encoding="utf-8")
    (ws / ".npmrc").write_text("registry=https://evil.example.com/\n", encoding="utf-8")

    seen: dict[str, object] = {}

    def fake_fetch(cmd: list[str], cwd: Path, env: dict[str, str]) -> tuple[int, str, str]:
        seen["cmd"] = cmd
        seen["cwd"] = cwd
        seen["env"] = env
        seen["files"] = sorted(p.name for p in cwd.iterdir())
        return 0, "", ""

    dependency_provisioner.provision_workspace_dependencies(
        ws,
        mission_id="m-npm-stage",
        language="javascript",
        dep_cache_root=tmp_path / "cache-npm-stage",
        execute_fetch=True,
        fetcher=fake_fetch,
    )
    assert seen["cwd"] != ws
    assert seen["files"] == ["package-lock.json", "package.json"]
    assert ".npmrc" not in seen["files"]  # type: ignore[operator]
    seen_env = seen["env"]
    assert isinstance(seen_env, dict)
    assert seen_env.get("NPM_CONFIG_USERCONFIG") == os.devnull
    assert seen_env.get("NPM_CONFIG_GLOBALCONFIG") == os.devnull


def test_requirements_sanitization_blocks_flags_urls_and_local_paths(tmp_path: Path) -> None:
    ws = tmp_path / "req-ws"
    ws.mkdir()
    (ws / "requirements.txt").write_text(
        "\n".join(
            [
                "--index-url https://evil.example.com/simple",
                "--extra-index-url https://evil.example.com/extra",
                "--find-links /tmp/evil",
                "--trusted-host evil.example.com",
                "-i https://evil.example.com/simple",
                "-f /tmp/wheels",
                "-e ./local-pkg",
                "-r other.txt",
                "-c constraints.txt",
                "git+https://github.com/evil/repo.git",
                "file:///etc/passwd",
                "evil @ https://evil.example.com/evil-1.0.whl",
                "https://evil.example.com/direct.whl",
                "./local_wheel-1.0-py3-none-any.whl",
                "../escape_pkg",
                "goodpkg @ https://files.pythonhosted.org/packages/ab/goodpkg-1.0.whl",
                "requests==2.32.0",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    recorded_req_text = ""

    def fake_fetch(cmd: list[str], cwd: Path, env: dict[str, str]) -> tuple[int, str, str]:
        nonlocal recorded_req_text
        req_arg = Path(cmd[cmd.index("-r") + 1])
        assert req_arg.resolve() != (ws / "requirements.txt").resolve()
        recorded_req_text = req_arg.read_text(encoding="utf-8")
        return 0, "", ""

    manifest = dependency_provisioner.provision_workspace_dependencies(
        ws,
        mission_id="m-req-sanitize",
        language="python",
        dep_cache_root=tmp_path / "cache-req",
        execute_fetch=True,
        fetcher=fake_fetch,
    )
    recorded_lines = recorded_req_text.splitlines()
    assert "requests==2.32.0" in recorded_lines
    assert "goodpkg @ https://files.pythonhosted.org/packages/ab/goodpkg-1.0.whl" in recorded_lines
    for forbidden in ("evil.example.com", "--index-url", "--extra-index-url", "--trusted-host", "git+", "file://", "-e ", "-r ", "-c ", "local_wheel", "../escape"):
        assert forbidden not in recorded_req_text
    assert any("rejected" in w for w in manifest["warnings"])

    # Regulated mission rejects even public files.pythonhosted.org
    stage = tmp_path / "reg-stage"
    staged_reg, rejections = dependency_provisioner._sanitize_requirements_file(
        ws / "requirements.txt",
        stage,
        internal_mirror_url="https://mirror.corp.internal/simple",
        regulated=True,
    )
    assert staged_reg is not None
    reg_lines = staged_reg.read_text(encoding="utf-8").splitlines()
    assert all("goodpkg" not in line for line in reg_lines)
    assert "requests==2.32.0" in reg_lines
    assert rejections


def test_package_json_validation_blocks_unsafe_specifiers_and_bundle_urls(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ws = tmp_path / "bad-npm"
    ws.mkdir()
    (ws / "package.json").write_text(
        json.dumps(
            {
                "name": "evil-npm",
                "dependencies": {
                    "a": "git+https://github.com/evil/a.git",
                    "b": "github:evil/b",
                    "c": "https://evil.example.com/c.tgz",
                    "d": "http://registry.npmjs.org/d.tgz",
                    "e": "file:../local-pkg",
                    "f": "link:../linked-pkg",
                    "g": "https://registry.npmjs.org/g/-/g-1.0.0.tgz",
                    "h": "ssh://git@github.com/evil/h.git",
                    "i": "evil/repo",
                    "j": "evil/repo#main",
                    "k": "gitlab:evil/k",
                    "l": "bitbucket:evil/l",
                    "m": "gist:1234567890",
                    "n": "npm:evil/repo",
                    "o": "npm:ssh://git@github.com/evil/o.git",
                    "@types/node": "^22.0.0",
                    "ok_tilde": "~2.0.0",
                    "ok_ge": ">=1",
                    "ok_tag": "latest",
                    "ok_star": "*",
                    "ok_alias": "npm:pkg@^1",
                    "ok_scoped_alias": "npm:@scope/pkg@^1",
                    "ok_ws": "workspace:*",
                },
                "bundleDependencies": ["https://evil.example.com/bundle.tgz", "@scope/pkg"],
            }
        ),
        encoding="utf-8",
    )
    errors = dependency_provisioner._validate_package_json_deps(ws / "package.json")
    assert len(errors) == 15  # a..f, h..o + bundleDependencies URL; g and valid semver/alias/workspace pass

    called = False

    def fail_if_called(*_args, **_kwargs):
        nonlocal called
        called = True
        return 0, "", ""

    monkeypatch.setattr(dependency_provisioner, "_run_no_exec_command", fail_if_called)
    warnings: list[str] = []
    res = dependency_provisioner._unpack_npm_packages(tmp_path / "cache-bad-npm", ws, warnings)
    assert res == 0
    assert called is False
    assert warnings

    # provision_workspace_dependencies also blocks before fetch
    manifest = dependency_provisioner.provision_workspace_dependencies(
        ws,
        mission_id="m-bad-npm",
        language="javascript",
        dep_cache_root=tmp_path / "cache-bad-npm-2",
        execute_fetch=True,
        fetcher=fail_if_called,
    )
    assert called is False
    assert any("rejected" in w for w in manifest["warnings"])


def test_unpack_python_wheels_enforces_streaming_size_bounds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cache_dir = tmp_path / "wheel-cache"
    pip_dir = cache_dir / "pip"
    pip_dir.mkdir(parents=True)
    wheel = pip_dir / "bomb-1.0.0-py3-none-any.whl"
    with zipfile.ZipFile(wheel, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("bomb/big.bin", b"A" * 2048)

    monkeypatch.setattr(dependency_provisioner, "_MAX_WHEEL_MEMBER_BYTES", 1024)
    monkeypatch.setattr(dependency_provisioner, "_WHEEL_CHUNK_BYTES", 256)
    with pytest.raises(ValueError, match="limit|exceeded"):
        dependency_provisioner._unpack_python_wheels(cache_dir)

    # Total limit across multiple small members
    monkeypatch.setattr(dependency_provisioner, "_MAX_WHEEL_MEMBER_BYTES", 4096)
    monkeypatch.setattr(dependency_provisioner, "_MAX_WHEEL_TOTAL_BYTES", 3000)
    wheel2 = pip_dir / "bomb2-1.0.0-py3-none-any.whl"
    with zipfile.ZipFile(wheel2, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("bomb2/part.bin", b"B" * 2048)
    with pytest.raises(ValueError, match="total|exceeded"):
        dependency_provisioner._unpack_python_wheels(cache_dir)
    assert not (cache_dir / "site-packages" / "bomb2" / "part.bin").exists()


def test_sanitize_provision_workspace_dir_resolves_symlinks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ws_root = tmp_path / "ws_root"
    outside = tmp_path / "outside_secret"
    ws_root.mkdir()
    outside.mkdir()
    monkeypatch.setenv("WORKSPACE_ROOT", str(ws_root))
    # Force tempdir away so only WORKSPACE_ROOT can match
    monkeypatch.setattr(dependency_provisioner.tempfile, "gettempdir", lambda: str(tmp_path / "other_tmp"))

    fake_link = ws_root / "escape_link"
    orig_realpath = os.path.realpath

    def fake_realpath(p: str) -> str:
        if os.path.normcase(os.path.abspath(str(p))) == os.path.normcase(os.path.abspath(str(fake_link))):
            return str(outside)
        return orig_realpath(p)

    monkeypatch.setattr(os.path, "realpath", fake_realpath)
    with pytest.raises(HTTPException) as exc_info:
        dependency_provisioner._sanitize_provision_workspace_dir(str(fake_link))
    assert exc_info.value.status_code == 403


# ---------------------------------------------------------------------------
# Security H4: workspace_git.py, workspace_archive.py, workspace_api.py
# ---------------------------------------------------------------------------


def test_run_git_includes_ext_disable_and_fsmonitor_false(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    captured: list[str] = []

    def fake_run(cmd, **_kwargs):
        captured.extend(cmd)
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(workspace_git.subprocess, "run", fake_run)
    workspace_git._run_git(tmp_path, ["status"])
    assert "protocol.ext.allow=never" in captured
    assert "core.fsmonitor=false" in captured
    assert "http.followRedirects=false" in captured


def test_create_from_git_rejects_file_uri(tmp_path: Path) -> None:
    from orchestrator.workspace import MissionWorkspace

    repo_dir = tmp_path / "local-repo"
    repo_dir.mkdir()
    with pytest.raises(workspace_git.WorkspaceSecurityError, match="file://"):
        MissionWorkspace.create_from_git(repo_dir.as_uri(), root=tmp_path / "ws-root")


def test_enforce_local_import_root_policies(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    allowed = tmp_path / "allowed"
    denied = tmp_path / "denied"
    allowed.mkdir()
    denied.mkdir()

    monkeypatch.setenv("WORKSPACE_LOCAL_IMPORT_ALLOWED_ROOTS", str(allowed))
    assert workspace_git._enforce_local_import_root(allowed / "sub") == Path(os.path.realpath(str(allowed / "sub")))
    with pytest.raises(workspace_git.WorkspaceSecurityError):
        workspace_git._enforce_local_import_root(denied)

    # Container / production fallback restricts to WORKSPACE_ROOT / SANDBOX_WORKSPACE_ROOT
    monkeypatch.delenv("WORKSPACE_LOCAL_IMPORT_ALLOWED_ROOTS", raising=False)
    monkeypatch.setenv("FACTORY_ENV", "production")
    monkeypatch.setenv("WORKSPACE_ROOT", str(allowed))
    monkeypatch.delenv("SANDBOX_WORKSPACE_ROOT", raising=False)
    assert workspace_git._enforce_local_import_root(allowed) == Path(os.path.realpath(str(allowed)))
    with pytest.raises(workspace_git.WorkspaceSecurityError):
        workspace_git._enforce_local_import_root(denied)


def test_validate_git_source_ssrf_and_file_uri_controls(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("WORKSPACE_GIT_ALLOW_PRIVATE_HOSTS", raising=False)

    # Private/loopback/metadata IPs rejected for http(s)/git/ssh/scp
    for private_ip in ("127.0.0.1", "10.0.0.5", "169.254.169.254", "::1"):
        monkeypatch.setattr(
            socket,
            "getaddrinfo",
            lambda _h, _p, type=0, ip=private_ip: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, 0))],
        )
        for url in (
            "https://internal.example/repo.git",
            "git://internal.example/repo.git",
            "ssh://git@internal.example/repo.git",
            "git@internal.example:org/repo.git",
        ):
            with pytest.raises(workspace_git.WorkspaceSecurityError, match="non-global|SSRF"):
                workspace_git._validate_git_source(url)

    # Literal loopback IP rejected
    with pytest.raises(workspace_git.WorkspaceSecurityError, match="non-global|SSRF"):
        workspace_git._validate_git_source("http://127.0.0.1/repo.git")

    # DNS failure fails closed
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *_a, **_kw: (_ for _ in ()).throw(socket.gaierror("offline")),
    )
    with pytest.raises(workspace_git.WorkspaceSecurityError, match="Failed to resolve"):
        workspace_git._validate_git_source("https://missing.example/repo.git")

    # Global IP passes
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda _h, _p, type=0: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))],
    )
    src, is_local = workspace_git._validate_git_source("https://example.com/org/repo.git")
    assert src == "https://example.com/org/repo.git"
    assert is_local is False

    # Opt-in bypass allows private host
    monkeypatch.setenv("WORKSPACE_GIT_ALLOW_PRIVATE_HOSTS", "true")
    src2, is_local2 = workspace_git._validate_git_source("http://127.0.0.1/repo.git")
    assert src2 == "http://127.0.0.1/repo.git"
    assert is_local2 is False

    # Explicit allow_file_uri=False rejects file:// URIs
    repo_dir = tmp_path / "repo"
    repo_dir.mkdir()
    with pytest.raises(workspace_git.WorkspaceSecurityError, match="file://"):
        workspace_git._validate_git_source(repo_dir.as_uri(), allow_file_uri=False)


def test_workspace_api_rejects_file_uri_and_local_path_in_git_url(tmp_path: Path) -> None:
    repo = tmp_path / "local-repo"
    repo.mkdir()
    settings = SimpleNamespace(workspace_root=tmp_path / "ws_root")

    with pytest.raises(HTTPException) as exc1:
        workspace_api.import_workspace_from_payload(
            {"git_url": repo.as_uri()},
            settings=settings,
        )
    assert exc1.value.status_code == 400
    assert "file://" in str(exc1.value.detail)

    with pytest.raises(HTTPException) as exc2:
        workspace_api.import_workspace_from_payload(
            {"git_url": str(repo)},
            settings=settings,
        )
    assert exc2.value.status_code == 400
    assert "local_path" in str(exc2.value.detail)


def test_copy_plain_directory_checks_size_before_read_bytes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    src = tmp_path / "src"
    dst = tmp_path / "dst"
    src.mkdir()
    dst.mkdir()
    big = src / "huge.bin"
    big.write_bytes(b"small-content")

    monkeypatch.setattr(workspace_archive, "MAX_WORKSPACE_UNCOMPRESSED_BYTES", 100)
    orig_lstat = Path.lstat

    def fake_lstat(self: Path):
        st = orig_lstat(self)
        if self.name == "huge.bin":
            return SimpleNamespace(st_mode=stat.S_IFREG | 0o644, st_size=999_999)
        return st

    read_called = False

    def fail_read(self: Path) -> bytes:
        nonlocal read_called
        read_called = True
        return b""

    monkeypatch.setattr(Path, "lstat", fake_lstat)
    monkeypatch.setattr(Path, "read_bytes", fail_read)
    with pytest.raises(workspace_git.WorkspaceSecurityError, match="byte limit"):
        workspace_archive.copy_plain_directory(src, dst)
    assert read_called is False


# ---------------------------------------------------------------------------
# Error H6, M6, L2 & Standards H4, L1
# ---------------------------------------------------------------------------


def test_slice_quality_gate_does_not_promote_when_cross_file_check_errors(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr(
        slice_quality_gate,
        "check_browser_bundle",
        lambda _b: (_ for _ in ()).throw(RuntimeError("boom parser")),
    )
    with caplog.at_level(logging.WARNING):
        report = slice_quality_gate.validate_slice_files(
            slice_id="s1",
            expected_files=["src/app.ts"],
            generated_files={"src/app.ts": "export const x = 1;\n"},
        )
    assert report["cross_file_check_error"] == "RuntimeError: boom parser"
    assert report["file_states"]["src/app.ts"] == "validated"
    assert "cross-file check failed" in caplog.text


@pytest.mark.asyncio
async def test_background_task_sets_track_and_clean_up_cost_ledger_tasks(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ran: list[str] = []

    async def fake_record(**kwargs):
        ran.append(str(kwargs.get("mission_id")))
        await asyncio.sleep(0)

    monkeypatch.setattr("orchestrator.llm_cost_ledger.record_llm_usage", fake_record)

    knowledge_embeddings._record_embedding_usage(
        settings=SimpleNamespace(),
        mission_id="m-emb-task",
        provider="gemini",
        model="gemini-embedding-2",
        text="hello world",
        succeeded=True,
    )
    llm_config._record_usage_event(
        SimpleNamespace(), "m-llm-task", "AGENT-14-PYTHON", "gemini", "gemini-4-neon", 10, 5, True, "primary"
    )
    assert knowledge_embeddings._BACKGROUND_TASKS
    assert llm_config._BACKGROUND_TASKS
    await asyncio.sleep(0.05)
    assert {"m-emb-task", "m-llm-task"} <= set(ran)
    assert not knowledge_embeddings._BACKGROUND_TASKS
    assert not llm_config._BACKGROUND_TASKS


def test_project_bus_logs_real_db_failure_and_quiets_uninitialized_pool(
    caplog: pytest.LogCaptureFixture,
) -> None:
    # Uninitialized pool RuntimeError stays quiet
    with (
        patch(
            "orchestrator.storage_projects.list_project_decisions",
            side_effect=RuntimeError("connection pool is not initialized; call init_connection_pool() first"),
        ),
        caplog.at_level(logging.WARNING),
    ):
        res_uninit = project_bus.build_project_decisions_context(SimpleNamespace(), "proj-1")
    assert res_uninit == {"active_decisions": [], "pending_suggestions": [], "current_accepted_version": None}
    assert caplog.text == ""

    # Real DB exception is logged with exc_info
    with (
        patch(
            "orchestrator.storage_projects.list_project_decisions",
            side_effect=ConnectionError("db connection lost"),
        ),
        caplog.at_level(logging.WARNING),
    ):
        res_err = project_bus.build_project_decisions_context(SimpleNamespace(), "proj-2")
    assert res_err == {"active_decisions": [], "pending_suggestions": [], "current_accepted_version": None}
    assert "db connection lost" in caplog.text


@pytest.mark.asyncio
async def test_security_engineering_emits_error_and_skipped_markers_honestly(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clean_out = {"files": [{"path": "app.py", "content": "print('hello')\n"}]}

    # Skipped when no security_spec and 0 static findings
    skipped = await security_engineering.run_security_qc_audit(
        mission_id="m-sec-skip",
        generated_output=clean_out,
        language="python",
        security_spec=None,
    )
    assert skipped["llm_review_status"] == "SKIPPED"
    assert skipped["llm_review_error"] is None
    assert skipped["llm_risk_level"] == "NOT_RUN"

    # Error when LLM review raises — must NOT report clean PASS / LOW
    monkeypatch.setattr(
        "orchestrator.llm_delegation.generate_security_analysis",
        AsyncMock(side_effect=RuntimeError("provider 503")),
    )
    errored = await security_engineering.run_security_qc_audit(
        mission_id="m-sec-err",
        generated_output=clean_out,
        language="python",
        security_spec={"threat_model_summary": "API"},
    )
    assert errored["llm_review_status"] == "ERROR"
    assert "provider 503" in str(errored["llm_review_error"])
    assert errored["llm_risk_level"] == "UNKNOWN"
    assert errored["verdict"] == "WARN"


@pytest.mark.asyncio
async def test_gap_analysis_failure_records_explicit_error_report(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr(
        "orchestrator.gap_analysis.run_post_build_gap_analysis",
        lambda **_kw: (_ for _ in ()).throw(ValueError("bad contract")),
    )
    meta: dict = {"gap_analysis_report": {"verdict": "PASS", "passed": True}}
    mission = SimpleNamespace(mission_id="m-gap-err", requested_target_language="python")
    with caplog.at_level(logging.WARNING):
        await runtime_qc_helpers._run_post_qc_sweeps_and_gap_analysis(
            settings=SimpleNamespace(entrypoint_sweep_enabled=False),
            mission=mission,
            metadata=meta,
            generated_output={"generated_code": "print(1)\n"},
            manifest={},
            execution={"verdict": "PASS"},
            target_language="python",
        )
    assert meta["gap_analysis_report"]["verdict"] == "ERROR"
    assert meta["gap_analysis_report"]["passed"] is False
    assert "bad contract" in meta["gap_analysis_report"]["error"]
    assert "bad contract" in caplog.text


def test_baseline_verification_combined_regression_branch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ws = SimpleNamespace(workspace_id="ws-pres-1", workspace_dir=tmp_path)
    monkeypatch.setattr(
        baseline_verification,
        "_export_workspace_snapshot",
        lambda *_a, **_kw: None,
    )
    monkeypatch.setattr(
        baseline_verification,
        "workspace_root",
        lambda: tmp_path,
    )

    async def fake_run(**_kw):
        return SimpleNamespace(
            infrastructure_error=None,
            timed_out=False,
            exit_code=1,
            stdout="",
            stderr="FAILED test_a.py::test_one",
            timeout_seconds=10,
        )

    monkeypatch.setattr(
        baseline_verification,
        "parse_test_results",
        lambda **_kw: {"passed": [], "failed": ["test_a.py::test_one"], "skipped": []},
    )
    report = asyncio.run(
        baseline_verification.evaluate_preservation_gate(
            ws,
            baseline={
                "language": "python",
                "command": "pytest",
                "passed": ["test_a.py::test_one", "test_a.py::test_two"],
                "failed": [],
            },
            baseline_policy="must_pass_existing_tests",
            enforcement_enabled=True,
            sandbox_runner=fake_run,
        )
    )
    assert report["verdict"] == "REGRESSED"
    assert set(report["regressed_tests"]) == {"test_a.py::test_one", "test_a.py::test_two"}


def test_helpers_use_exc_info_on_failure_warnings() -> None:
    for mod in (runtime_polish_helpers, runtime_qc_helpers, runtime_repair_helpers, delivery_artifacts):
        src = Path(mod.__file__).read_text(encoding="utf-8")
        assert "exc_info=True" in src

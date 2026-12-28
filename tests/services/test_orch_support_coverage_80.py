"""Behavioral unit tests for orchestrator support, QC, docs, deploy, and workspace tools."""

from __future__ import annotations

import asyncio
import base64
import importlib
import io
import json
import sys
import tarfile
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
_ORCH_PATH = str(ROOT / "services" / "orchestrator")
if _ORCH_PATH not in sys.path:
    sys.path.insert(0, _ORCH_PATH)

visual_qc = importlib.import_module("orchestrator.visual_qc")
entrypoint_sweep = importlib.import_module("orchestrator.entrypoint_sweep")
deploy_exporter = importlib.import_module("orchestrator.deploy_exporter")
doc_pack = importlib.import_module("orchestrator.documentation_pack")
object_store = importlib.import_module("orchestrator.object_store")
tools_workspace = importlib.import_module("orchestrator.tools_workspace")
tools_types = importlib.import_module("orchestrator.tools_types")
security_eng = importlib.import_module("orchestrator.security_engineering")
standards_res = importlib.import_module("orchestrator.standards_research")
Settings = importlib.import_module("orchestrator.settings").Settings


def _settings(**overrides: Any) -> Settings:
    base = Settings(
        redis_url="redis://redis:6379/0",
        postgres_url="postgresql://postgres:postgres@postgres:5432/ulr",
        intake_stream="missions.intake",
        state_stream="missions.state",
        max_stream_len=1000,
        consumer_group="orchestrator",
        consumer_name="orchestrator-test",
        auto_transition_enabled=True,
        transition_step_seconds=1.0,
        intake_topic="intake.feature_contract.created",
        default_priority="NORMAL",
        producer_name="orchestrator",
        event_schema_path=ROOT / "schemas" / "event.envelope.schema.json",
        topics_path=ROOT / "protocol" / "topics.yaml",
        admin_api_key="admin-key",
        internal_service_api_key="worker-key",
        readonly_api_key="viewer-key",
        extra_api_keys="",
        qdrant_url="http://qdrant:6333",
        qdrant_api_key="",
        qdrant_enabled=False,
        qdrant_collection="mission_knowledge",
        qdrant_vector_size=8,
        qdrant_timeout_seconds=1.0,
        neo4j_url="http://neo4j:7474",
        neo4j_enabled=False,
        neo4j_username="neo4j",
        neo4j_password="pass",
        neo4j_database="neo4j",
        neo4j_timeout_seconds=1.0,
        object_storage_enabled=True,
        object_storage_endpoint="http://minio:9000",
        object_storage_access_key="minioadmin",
        object_storage_secret_key="minioadmin123",
        object_storage_bucket="mission-audit-artifacts",
        object_storage_prefix="missions",
        object_storage_region="us-east-1",
        object_storage_timeout_seconds=5.0,
        object_storage_retention_days=90,
        object_storage_legal_hold_on_fail=True,
        object_storage_force_path_style=True,
        object_storage_require_tls=False,
    )
    return Settings(**{**base.__dict__, **overrides})


# ---------------------------------------------------------------------------
# orchestrator.visual_qc
# ---------------------------------------------------------------------------


def test_visual_qc_static_audit_parsing_and_saving(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert visual_qc._find_browser_page_in_output(None) is None
    assert visual_qc._find_browser_page_in_output({"files": [{"path": "sub/page.html"}, {"path": "index.html"}]}) == "index.html"
    assert visual_qc._find_browser_page_in_output({"generated_code": "## FILE app.html\n<html/>"}) == "app.html"
    assert visual_qc._find_browser_page_in_output({"filename": "solo.html", "generated_code": "<html/>"}) == "solo.html"

    audit = visual_qc.static_visual_audio_audit(
        {
            "generated_code": (
                "## FILE index.html\n"
                "<meta name='viewport'/><canvas></canvas>"
                "<button id='mute-btn'>Mute</button><button>Start</button>"
                "<script>const c = new AudioContext(); c.createOscillator(); c.resume(); "
                "c.createDynamicsCompressor(); localStorage.setItem('mute','1'); "
                "const u='https://cdn.example.com/sfx.mp3';</script>"
                "<style>div{background:linear-gradient(#000,#fff);box-shadow:0 2px 4px #000;transition:all 1s;}</style>"
            )
        },
        needs_audio_design=True,
    )
    assert audit["has_canvas"] is True and audit["has_gradients"] is True and audit["has_cta"] is True
    assert audit["audio"]["contexts"] == 1 and audit["audio"]["hasCompressor"] is True
    assert audit["audio"]["muteControlDetected"] is True and len(audit["audio"]["externalAudioUrls"]) == 1

    # parse_visual_qc_result with screenshot framing
    b64 = base64.b64encode(b"fakejpegdata").decode("ascii")
    stdout = (
        f"noise\nVISUAL_QC_SCREENSHOT hero image/jpeg {b64}\n"
        f"{visual_qc.VISUAL_QC_RESULT_PREFIX}{json.dumps({'page': 'index.html', 'verdict': 'PASS'})}\n"
    )
    parsed = visual_qc.parse_visual_qc_result(stdout)
    assert parsed["page"] == "index.html" and parsed["screenshots"][0]["label"] == "hero"
    assert visual_qc.parse_visual_qc_result("no marker") == {}

    # _stage_bundle_to_dir ignores traversal
    visual_qc._stage_bundle_to_dir(tmp_path / "stage", {"index.html": "<html/>", "../escape.txt": "bad"})
    assert (tmp_path / "stage" / "index.html").exists()
    assert not (tmp_path / "escape.txt").exists()

    # _save_screenshots mirrors to object storage when enabled
    mirrored: list[str] = []
    monkeypatch.setattr(object_store, "put_object", lambda _s, key, _b, **kw: mirrored.append(key) or {"key": key})
    saved, inline, refs = visual_qc._save_screenshots(
        [
            {"label": "hero", "mime_type": "image/png", "base64": b64},
            {"label": "txt", "mime_type": "text/plain", "base64": b64},
            "bad",
            {"label": "fourth-truncated", "mime_type": "image/png", "base64": b64},
        ],
        output_dir=tmp_path,
        mission_id="m-vis-1",
        settings=_settings(object_storage_enabled=True),
    )
    assert len(saved) == 1 and len(inline) == 1 and len(refs) == 1 and mirrored
    assert visual_qc._save_screenshots(
        [{"label": "badb64", "mime_type": "image/jpeg", "base64": "!!!"}],
        output_dir=tmp_path,
        mission_id="m-vis-2",
    )[0] == []


def test_visual_qc_capture_eval_and_llm_vision(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    b64 = base64.b64encode(b"imgbytes").decode("ascii")
    out = {"filename": "index.html", "generated_code": "## FILE index.html\n<canvas></canvas>"}

    monkeypatch.setattr(visual_qc, "workspace_root", lambda: tmp_path)

    async def _run() -> None:
        # Non-web returns static_audit
        non_web = await visual_qc.capture_visual_audio_telemetry(
            mission_id="m1", generated_output={"files": [{"path": "a.py", "content": "x=1"}]}, language="python", settings=_settings()
        )
        assert non_web["capture_mode"] == "static_audit"

        # Live chromium capture path
        fake_res = SimpleNamespace(
            infrastructure_error=None,
            succeeded=True,
            stdout=(
                f"VISUAL_QC_SCREENSHOT frame0 image/jpeg {b64}\n"
                f"{visual_qc.VISUAL_QC_RESULT_PREFIX}"
                + json.dumps(
                    {
                        "page": "index.html",
                        "overflowPx": 60,
                        "clippedButtons": ["Play"],
                        "lowContrastControls": ["input#a"],
                        "canvasCount": 1,
                        "canvasNonBlank": True,
                        "distinctColors": 4,
                        "clickedLabels": ["Start"],
                        "journeyChanged": False,
                        "consoleErrors": ["err1"],
                        "pageErrors": ["ReferenceError: x"],
                        "deadClicks": ["Start"],
                        "audio": {"contexts": 0, "muteControlDetected": False},
                    }
                )
            ),
        )
        monkeypatch.setattr(visual_qc, "run_in_sandbox", lambda **kw: asyncio.sleep(0, result=fake_res))
        live = await visual_qc.capture_visual_audio_telemetry(
            mission_id="m1", generated_output=out, language="javascript", settings=_settings()
        )
        assert live["capture_mode"] == "chromium_live"

        # Eval deterministic with live defects + audio missing
        det = visual_qc._deterministic_evaluation(
            telemetry=live,
            visual_brief={"modern_redesign_requested": True},
            audio_brief={"mood": "synth"},
        )
        assert det["verdict"] == "FAIL" and det["audio_verdict"] == "MISSING" and det["needs_visual_repair"] is True

        # Static eval + audio warn (no mute, external url)
        assert visual_qc._grade_visual_score(90) == "modern_studio"
        assert visual_qc._grade_visual_score(75) == "polished"
        assert visual_qc._grade_visual_score(55) == "basic"
        assert visual_qc._grade_visual_score(20) == "poor"
        st_eval = visual_qc._deterministic_evaluation(
            telemetry={"capture_mode": "static_audit", "static_audit": {"has_canvas": True, "audio": {"contexts": 1, "externalAudioUrls": ["https://a/b.mp3"]}}, "audio": {"contexts": 1}},
            visual_brief={},
            audio_brief={"mood": "calm"},
        )
        assert st_eval["audio_verdict"] == "WARN"

        # LLM vision review success path
        from orchestrator import llm_delegation
        from orchestrator.llm_delegation import providers as llm_providers

        monkeypatch.setattr(llm_delegation, "_agent_recommendation", lambda _aid: {"provider": "gemini", "model": "gemini-4-carbon"})

        async def _fake_vision(**kw: Any) -> tuple[dict[str, Any], str, str, str]:
            return (
                {
                    "visual_score": 88,
                    "ux_journey_score": 86,
                    "modernity_grade": "modern_studio",
                    "layout_defects": [],
                    "journey_findings": [],
                    "visual_upgrade_actions": ["Keep glow"],
                    "needs_visual_repair": False,
                },
                "gemini",
                "gemini-4-carbon",
                "default",
            )

        monkeypatch.setattr(llm_providers, "_call_with_agent_system", _fake_vision)
        report = await visual_qc.review_visual_and_audio_quality(
            mission_id="m1",
            telemetry=live,
            visual_brief={"modern_redesign_requested": True, "user_stories": [1], "user_journeys": [1]},
            audio_brief={"mood": "synth"},
            output_dir=tmp_path,
            settings=_settings(),
        )
        assert report["source"] == "llm_vision" and report["visual_score"] == 88

        # Chromium exception -> jsdom_fallback when browser_smoke_audio present
        async def _boom(**kw: Any) -> Any:
            raise RuntimeError("docker unavailable")

        monkeypatch.setattr(visual_qc, "run_in_sandbox", _boom)
        fb = await visual_qc.run_visual_audio_qc(
            mission_id="m2",
            generated_output=out,
            language="javascript",
            settings=_settings(),
            browser_smoke_audio={"contexts": 1, "muteControlDetected": True},
        )
        assert fb["capture_mode"] == "jsdom_fallback" and fb["source"] == "deterministic"

    asyncio.run(_run())


# ---------------------------------------------------------------------------
# orchestrator.entrypoint_sweep
# ---------------------------------------------------------------------------


def test_entrypoint_sweep_detection_and_execution(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert entrypoint_sweep._extract_files_map(None) == {}
    assert "main.py" in entrypoint_sweep._extract_files_map({"files": [{"path": "main.py", "content": "print(1)"}]})
    assert "cli.py" in entrypoint_sweep._extract_files_map({"generated_code": "## FILE cli.py\nprint(2)\n"})

    assert entrypoint_sweep.detect_non_ui_entrypoint({}, "python") is None
    assert entrypoint_sweep.detect_non_ui_entrypoint({"index.html": "<html/>", "main.py": ""}, "python") is None
    assert entrypoint_sweep.detect_non_ui_entrypoint({"main.py": ""}, "python")[0] == "main.py"  # type: ignore[index]
    assert entrypoint_sweep.detect_non_ui_entrypoint({"src/index.js": ""}, "javascript")[0] == "src/index.js"  # type: ignore[index]
    assert entrypoint_sweep.detect_non_ui_entrypoint({"cmd/app/main.go": ""}, "go")[0] == "cmd/app/main.go"  # type: ignore[index]
    assert entrypoint_sweep.detect_non_ui_entrypoint({"src/main.rs": ""}, "rust")[0] == "src/main.rs"  # type: ignore[index]
    assert entrypoint_sweep.detect_non_ui_entrypoint({"Main.java": ""}, "java") is None

    for lang in ("python", "javascript", "go", "rust"):
        assert entrypoint_sweep._resolve_sandbox_image(lang, _settings()) != ""
    assert entrypoint_sweep._resolve_sandbox_image("cobol", _settings()) == ""

    entrypoint_sweep._stage_files(tmp_path / "es", {"main.py": "ok", "../bad": "no"})
    assert (tmp_path / "es" / "main.py").exists() and not (tmp_path / "bad").exists()

    tracebacks = entrypoint_sweep._extract_tracebacks("Traceback (most recent call last)\nSyntaxError: bad", "main.go:1:2: err")
    assert len(tracebacks) == 3

    monkeypatch.setattr(entrypoint_sweep, "workspace_root", lambda: tmp_path)

    async def _run() -> None:
        r_empty = await entrypoint_sweep.run_non_ui_entrypoint_sweep(mission_id="m", generated_output={}, language="python", settings=_settings())
        assert r_empty["reason"] == "no_files"
        r_web = await entrypoint_sweep.run_non_ui_entrypoint_sweep(mission_id="m", generated_output={"files": [{"path": "index.html", "content": ""}]}, language="javascript", settings=_settings())
        assert r_web["reason"] == "browser_app_present"
        r_no_entry = await entrypoint_sweep.run_non_ui_entrypoint_sweep(mission_id="m", generated_output={"files": [{"path": "lib.py", "content": "x=1"}]}, language="python", settings=_settings())
        assert r_no_entry["reason"] == "no_non_ui_entrypoint_detected"

        # Infra error
        monkeypatch.setattr(
            entrypoint_sweep,
            "run_in_sandbox",
            lambda **kw: asyncio.sleep(0, result=SimpleNamespace(infrastructure_error="no docker", succeeded=False, timed_out=False, exit_code=-1, duration_ms=0.0, stdout="", stderr="")),
        )
        r_infra = await entrypoint_sweep.run_non_ui_entrypoint_sweep(mission_id="m", generated_output={"files": [{"path": "main.py", "content": "print(1)"}]}, language="python", settings=_settings())
        assert r_infra["reason"] == "sandbox_unavailable"

        # Pass
        monkeypatch.setattr(
            entrypoint_sweep,
            "run_in_sandbox",
            lambda **kw: asyncio.sleep(0, result=SimpleNamespace(infrastructure_error=None, succeeded=True, timed_out=False, exit_code=0, duration_ms=12.5, stdout="ok", stderr="")),
        )
        r_pass = await entrypoint_sweep.run_non_ui_entrypoint_sweep(mission_id="m", generated_output={"files": [{"path": "main.py", "content": "print(1)"}]}, language="python", settings=_settings())
        assert r_pass["verdict"] == "PASS" and r_pass["reason"] == "ok"

        # Fail with traceback + timeout
        monkeypatch.setattr(
            entrypoint_sweep,
            "run_in_sandbox",
            lambda **kw: asyncio.sleep(0, result=SimpleNamespace(infrastructure_error=None, succeeded=False, timed_out=True, exit_code=124, duration_ms=15000.0, stdout="", stderr="NameError: x")),
        )
        r_fail = await entrypoint_sweep.run_non_ui_entrypoint_sweep(mission_id="m", generated_output={"files": [{"path": "main.py", "content": "print(x)"}]}, language="python", settings=_settings())
        assert r_fail["verdict"] == "FAIL" and r_fail["reason"] == "timed_out" and r_fail["tracebacks"]

    asyncio.run(_run())


# ---------------------------------------------------------------------------
# orchestrator.deploy_exporter
# ---------------------------------------------------------------------------


def test_deploy_exporter_all_generators_and_manifests(monkeypatch: pytest.MonkeyPatch) -> None:
    helm_bytes = deploy_exporter.generate_helm_chart_archive("m-1", {"title": "My App"})
    with tarfile.open(fileobj=io.BytesIO(helm_bytes), mode="r:gz") as tar:
        names = tar.getnames()
    assert "my-app/Chart.yaml" in names and "my-app/templates/deployment.yaml" in names

    wf = deploy_exporter.generate_github_actions_workflow("m-1", {"title": "My App"})
    assert "Deploy my-app" in wf

    patch = deploy_exporter.generate_unified_patch_bundle(
        "m-1",
        "## FILE a.py\nold\n## FILE same.py\nx\n",
        {"code": "## FILE a.py\nnew\n## FILE same.py\nx\n## FILE b.py\nadded\n"},
    )
    assert "a/a.py" in patch and "/dev/null" in patch and "same.py" not in patch

    # SBOM with provisioned metadata + signed & unsigned paths
    sbom_signed = deploy_exporter.generate_cyclonedx_sbom(
        "m-1",
        generated_output={"language": "python", "filename": "app.py", "code": "print(1)", "dependencies": ["requests==2.32.0", "click"]},
        provisioning_manifest={"packages": [{"name": "click", "version": "8.1.7", "ecosystem": "pypi", "sha256": "abc"}]},
    )
    assert sbom_signed["bomFormat"] == "CycloneDX" and len(sbom_signed["components"]) == 2
    assert any(c["name"] == "click" and c.get("hashes") for c in sbom_signed["components"])

    # Force unsigned fallback branch
    from shared_runtime import crypto_keystore

    monkeypatch.setattr(crypto_keystore, "load_or_create_signing_key", lambda _p: (_ for _ in ()).throw(RuntimeError("no key")))
    sbom_unsigned = deploy_exporter.generate_cyclonedx_sbom("m-2", {"language": "javascript", "dependencies": ["zod@3.23.0"]})
    assert sbom_unsigned["signature"] is None

    # Release manifest + verification + rollback rehearsal
    m1 = deploy_exporter.build_release_package_manifest(version="1.0.0", artifact_bytes=b"bin-v1", signing_secret="s3cr3t", rollback_plan={"rehearsed": True})
    m2 = deploy_exporter.build_release_package_manifest(version="2.0.0", artifact_bytes=b"bin-v2", signing_secret="s3cr3t")
    assert deploy_exporter.verify_release_package_manifest(m1, artifact_bytes=b"bin-v1", signing_secret="s3cr3t")["verified"] is True
    assert deploy_exporter.verify_release_package_manifest(m1, artifact_bytes=b"tampered", signing_secret="s3cr3t")["digest_ok"] is False
    assert deploy_exporter.verify_release_package_manifest(m1, artifact_bytes=b"bin-v1", signing_secret="")["signature_ok"] is False
    reh = deploy_exporter.rehearse_install_upgrade_rollback(v1_manifest=m1, v2_manifest=m2, workflow_verifier=lambda _m: {"passed": True})
    assert reh["rollback_allowed"] is True and reh["unapproved_remote_publish_blocked"] is True

    # Deploy scaffold across Python / Node Vite / Node start / Node plain / Go / Rust / other
    py_scaf = deploy_exporter.generate_deploy_scaffold(mission_id="m", language="python", generated_output={"filename": "app.py"})
    assert "FROM python:3.12.8-slim-bookworm" in py_scaf["files"]["Dockerfile"]
    assert "USER 10001:10001" in py_scaf["files"]["Dockerfile"]
    vite_scaf = deploy_exporter.generate_deploy_scaffold(
        mission_id="m",
        language="typescript",
        generated_output={
            "files": [
                {"path": "package.json", "content": json.dumps({"scripts": {"build": "vite build", "preview": "vite preview"}, "devDependencies": {"vite": "6.0.0"}})},
                {"path": "Dockerfile", "content": "FROM custom"},
            ]
        },
    )
    assert "Dockerfile" in vite_scaf["skipped_existing_paths"]
    node_start = deploy_exporter._build_node_dockerfile("# l\n", "index.js", {"package.json": json.dumps({"scripts": {"build": "tsc", "start": "node dist/index.js"}})})
    assert "EXPOSE 8080" in node_start
    node_build = deploy_exporter._build_node_dockerfile("# l\n", "index.js", {"package.json": json.dumps({"scripts": {"build": "tsc"}})})
    assert 'CMD ["npm", "run", "build"]' in node_build
    node_unflat = deploy_exporter._build_node_dockerfile("# l\n", "src_main.js", {"src/main.js": ""})
    assert 'src/main.js' in node_unflat
    assert "golang:1.23.4-alpine3.20" in deploy_exporter._build_dockerfile(language="go", entrypoint="main.go", hw_profile=None)
    assert "rust:1.82.0-slim-bookworm" in deploy_exporter._build_dockerfile(language="rust", entrypoint="main.rs", hw_profile=None)
    assert "alpine:3.20.3" in deploy_exporter._build_dockerfile(language="fortran", entrypoint="a.f90", hw_profile=None)


# ---------------------------------------------------------------------------
# orchestrator.documentation_pack
# ---------------------------------------------------------------------------


def test_documentation_pack_tiers_and_existing_preservation() -> None:
    assert doc_pack._extract_bundle_files(None) == {}
    assert "README.md" in doc_pack._extract_bundle_files({"filename": "README.md", "generated_code": "hi"})
    assert "a.py" in doc_pack._extract_bundle_files({"generated_code": "## FILE a.py\nx=1\n"})

    meta = {
        "feature_contract": {"title": "Payments API", "summary": "REST billing API", "functional_requirements": ["Create invoice"], "target_versions": {"python": "3.12"}},
        "visual_design_brief": {"user_journeys": [{"id": "UJ-1", "name": "Checkout", "steps": [{"action": "Pay"}]}]},
        "security_architecture_spec": {"threat_model_summary": "STRIDE"},
        "security_qc_report": {"verdict": "WARN", "high_critical_count": 0, "findings": [{"severity": "MEDIUM", "rule": "R1", "file": "api.py", "message": "check"}]},
        "standards_dossier": {"standards": [{"id": "PCI-DSS-4", "name": "PCI", "reference_url": "https://pci", "controls": ["No PAN"]}]},
        "compliance_assessment": {"compliance_status": "PASS", "passed": True, "regulatory_notes": ["Keep logs"]},
    }
    gen_out = {
        "language": "python",
        "usage_example": "python api.py",
        "files": [{"path": "api.py", "content": ""}, {"path": "README.md", "content": "# Existing README"}],
    }
    ent = doc_pack.generate_documentation_pack(mission_id="m-ent", metadata=meta, generated_output=gen_out, build_tier="enterprise_grade")
    assert "README.md" in ent["skipped_existing_paths"]
    assert {"docs/ARCHITECTURE.md", "docs/API.md", "docs/SECURITY.md", "docs/STANDARDS_COMPLIANCE.md", "docs/RUNBOOK.md"} <= set(ent["generated_paths"])

    mvp = doc_pack.generate_documentation_pack(mission_id="m-mvp", metadata={}, generated_output={"files": []}, build_tier="prototype_mvp")
    assert mvp["generated_paths"] == ["README.md"] and "(No source files listed)" in mvp["files"]["README.md"]

    ug = doc_pack.generate_documentation_pack(mission_id="m-ug", metadata={"feature_contract": {"title": "Notes"}}, generated_output={"files": [{"path": "notes.py", "content": ""}]}, build_tier="full_v1")
    assert "docs/USER_GUIDE.md" in ug["generated_paths"]


# ---------------------------------------------------------------------------
# orchestrator.object_store
# ---------------------------------------------------------------------------


def test_object_store_missing_branches(monkeypatch: pytest.MonkeyPatch) -> None:
    object_store._BUCKET_CACHE.clear()
    object_store._OBJECT_LOCK_STATE.clear()

    disabled = _settings(object_storage_enabled=False)
    assert object_store.object_lock_ready(disabled) is None
    assert object_store.object_storage_ready(disabled) is False
    object_store.ensure_bucket(disabled)
    assert object_store.get_object(disabled, "k") is None
    with pytest.raises(RuntimeError, match="disabled"):
        object_store._s3_client(disabled)
    with pytest.raises(RuntimeError, match="credentials"):
        object_store._s3_client(_settings(object_storage_access_key=""))
    with pytest.raises(RuntimeError, match="TLS"):
        object_store._s3_client(_settings(object_storage_require_tls=True, object_storage_endpoint="http://minio:9000"))

    class _FakeBody:
        def __init__(self, data: bytes) -> None:
            self._data = data

        def read(self) -> bytes:
            return self._data

    class NoSuchKey(Exception):
        def __init__(self) -> None:
            super().__init__("not found")
            self.response = {"Error": {"Code": "NoSuchKey"}}

    class ClientError(Exception):
        def __init__(self, code: str) -> None:
            super().__init__(code)
            self.response = {"Error": {"Code": code}}

    class _S3:
        def __init__(self) -> None:
            self.objects: dict[str, bytes] = {}
            self.created: list[dict[str, Any]] = []
            self.fail_lock_put = False

        def head_bucket(self, *, Bucket: str) -> None:
            raise RuntimeError("missing")

        def create_bucket(self, **kwargs: Any) -> None:
            self.created.append(kwargs)
            if kwargs.get("ObjectLockEnabledForBucket"):
                raise RuntimeError("lock unsupported")

        def get_object_lock_configuration(self, *, Bucket: str) -> dict[str, Any]:
            raise RuntimeError("network hiccup")

        def put_object(self, **kwargs: Any) -> dict[str, Any]:
            if self.fail_lock_put and "ObjectLockMode" in kwargs:
                raise RuntimeError("ObjectLock unsupported")
            self.objects[kwargs["Key"]] = kwargs["Body"]
            return {"ETag": '"etag-1"'}

        def get_object(self, *, Bucket: str, Key: str) -> dict[str, Any]:
            if Key == "missing":
                raise NoSuchKey()
            if Key == "denied":
                raise ClientError("AccessDenied")
            return {"Body": _FakeBody(self.objects[Key])}

        def generate_presigned_url(self, _op: str, *, Params: dict[str, str], ExpiresIn: int) -> str:
            return f"http://minio:9000/{Params['Bucket']}/{Params['Key']}?exp={ExpiresIn}"

        def list_objects_v2(self, *, Bucket: str, Prefix: str, MaxKeys: int) -> dict[str, Any]:
            return {
                "Contents": [
                    "skip",
                    {"Key": f"{Prefix}ignore.txt", "Size": 1, "ETag": '"x"', "LastModified": "2026-01-01"},
                    {"Key": f"{Prefix}a1.json", "Size": 10, "ETag": '"e1"', "LastModified": datetime(2026, 1, 2, tzinfo=UTC)},
                ]
            }

    s3 = _S3()
    s = _settings(object_storage_region="eu-west-1", object_storage_prefix="")
    monkeypatch.setattr(object_store, "_s3_client", lambda _cfg: s3)

    assert object_store.object_storage_ready(s) is True
    assert s3.created[-1]["CreateBucketConfiguration"]["LocationConstraint"] == "eu-west-1"
    assert object_store.object_lock_ready(s) is None

    res = object_store.put_object(s, "k1", b"hello", content_type="text/plain", metadata={"a": "b"})
    assert res["etag"] == "etag-1"
    assert object_store.get_object(s, "k1") == b"hello"
    assert object_store.get_object(s, "missing") is None
    with pytest.raises(ClientError):
        object_store.get_object(s, "denied")
    assert object_store._is_not_found(RuntimeError("plain")) is False

    url = object_store.get_presigned_url(s, "k1", expires_in_seconds=5)
    assert "exp=60" in url
    listed = object_store.list_audit_artifacts(s, "m-1", limit=10)
    assert len(listed) == 1 and listed[0]["key"].endswith("a1.json")

    # put_audit_report: legal-hold ok, legal-hold refusal, retention-only fallback
    ok_audit = object_store.put_audit_report(s, "m-1", "a-ok", "PASS", {"verdict": "PASS"}, "2026-01-01T00:00:00Z")
    assert ok_audit["etag"] == "etag-1" and ok_audit["legal_hold"] is False
    fail_audit = object_store.put_audit_report(s, "m-1", "a-fail", "FAIL", {"verdict": "FAIL"}, "2026-01-01T00:00:00")
    assert fail_audit["legal_hold"] is True
    s3.fail_lock_put = True
    fallback_audit = object_store.put_audit_report(s, "m-1", "a-pass-fb", "PASS", {"verdict": "PASS"}, "2026-01-01T00:00:00Z")
    assert fallback_audit["etag"] == "etag-1"
    with pytest.raises(object_store.LegalHoldUnavailableError):
        object_store.put_audit_report(s, "m-1", "a-fail-fb", "FAIL", {"verdict": "FAIL"}, "2026-01-01T00:00:00Z")

    # _bucket_has_object_lock error-code and plain-message branches
    class _LockErr(Exception):
        def __init__(self, code: str) -> None:
            super().__init__(code)
            self.response = {"Error": {"Code": code}}

    class _FakeLockClient:
        def __init__(self, exc: Exception | None = None, enabled: str = "Enabled") -> None:
            self._exc = exc
            self._enabled = enabled

        def get_object_lock_configuration(self, *, Bucket: str) -> dict[str, Any]:
            if self._exc is not None:
                raise self._exc
            return {"ObjectLockConfiguration": {"ObjectLockEnabled": self._enabled}}

    assert object_store._bucket_has_object_lock(_FakeLockClient(), "b") is True
    assert object_store._bucket_has_object_lock(_FakeLockClient(_LockErr("NoSuchObjectLockConfiguration")), "b") is False
    assert object_store._bucket_has_object_lock(_FakeLockClient(_LockErr("AccessDenied")), "b") is None
    assert object_store._bucket_has_object_lock(_FakeLockClient(RuntimeError("NotImplemented")), "b") is False
    assert object_store._record_object_lock_state(_FakeLockClient(_LockErr("NoSuchObjectLockConfiguration")), s) is False


# ---------------------------------------------------------------------------
# orchestrator.tools_workspace
# ---------------------------------------------------------------------------


class _FakeWorkspace:
    def __init__(self, tmp_path: Path) -> None:
        self.workspace_dir = tmp_path
        self.files = {"src/app.py": "def greet(name):\n    return f'hi {name}'\n", "docs/note.md": "hello note\n", "src/bad.py": "def (:\n"}

    def list_files(self, subdirectory: str = "/") -> list[dict[str, str]]:
        return [{"path": p} for p in sorted(self.files)]

    def read_file(self, rel_path: str, revision: str | None = None) -> str:
        if rel_path == "unreadable.py":
            raise OSError("denied")
        if rel_path not in self.files:
            raise FileNotFoundError(rel_path)
        return self.files[rel_path]

    def write_files(self, file_map: dict[str, str | bytes], message: str = "") -> str:
        for k, v in file_map.items():
            if k == "reject.py":
                raise OSError("read-only")
            self.files[k] = v.decode("utf-8") if isinstance(v, bytes) else v
        return "abc123"

    def modified_files(self, _base: str) -> list[str]:
        return sorted(self.files)

    def diff(self, _base: str) -> str:
        return "diff --git a/src/app.py b/src/app.py"


def test_tools_workspace_handlers(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ws = _FakeWorkspace(tmp_path)
    ctx_none = tools_types.ToolExecutionContext(role="specialist", agent_id="A", mission_id="m1", workspace=None, settings=_settings())
    ctx = tools_types.ToolExecutionContext(role="specialist", agent_id="A", mission_id="m1", workspace=ws, target_language="python", slice_files=["src/app.py"], settings=_settings())

    assert tools_workspace._resolve_sandbox_runtime(ws, "python", _settings())[1] == "python -m pytest -q"
    assert tools_workspace._resolve_sandbox_runtime(None, "unknownlang", _settings())[1] == "true"

    from orchestrator import agent_tools as agent_tools_mod

    monkeypatch.setattr(
        agent_tools_mod,
        "run_in_sandbox",
        lambda **kw: asyncio.sleep(0, result=SimpleNamespace(exit_code=0, succeeded=True, timed_out=False, infrastructure_error=None, base_image="img", stdout="ok", stderr="")),
    )

    async def _run() -> None:
        # No workspace errors
        assert (await tools_workspace._tool_workspace_list({}, ctx_none)).is_error is True
        assert (await tools_workspace._tool_workspace_read({"path": "a"}, ctx_none)).is_error is True
        assert (await tools_workspace._tool_workspace_search({"query": "x"}, ctx_none)).is_error is True
        assert (await tools_workspace._tool_workspace_symbols({}, ctx_none)).is_error is True
        assert (await tools_workspace._tool_workspace_propose_change({"path": "a"}, ctx_none)).is_error is True
        assert (await tools_workspace._tool_sandbox_run_tests({}, ctx_none)).is_error is True
        assert (await tools_workspace._tool_sandbox_run({"command": "ls"}, ctx_none)).is_error is True

        lst = await tools_workspace._tool_workspace_list({"_call_id": "1"}, ctx)
        assert lst.output_data["total"] == 3

        rd = await tools_workspace._tool_workspace_read({"path": "docs/note.md", "start_line": 1, "end_line": 5}, ctx)
        assert "hello note" in rd.output_text
        assert (await tools_workspace._tool_workspace_read({"path": "missing.py"}, ctx)).is_error is True

        assert (await tools_workspace._tool_workspace_search({"query": ""}, ctx)).is_error is True
        assert (await tools_workspace._tool_workspace_search({"query": "[", "is_regex": True}, ctx)).is_error is True
        srch = await tools_workspace._tool_workspace_search({"query": "note", "path_glob": "docs/*"}, ctx)
        assert len(srch.output_data["matches"]) == 1

        syms = await tools_workspace._tool_workspace_symbols({}, ctx)
        assert any(s["name"] == "greet" for s in syms.output_data["symbols"])
        assert (await tools_workspace._tool_workspace_symbols({"path": "unreadable.py"}, ctx)).output_data["symbols"] == []

        assert (await tools_workspace._tool_workspace_propose_change({}, ctx)).is_error is True
        assert (await tools_workspace._tool_workspace_propose_change({"path": "outside.py", "content": "x"}, ctx)).is_error is True
        ok_chg = await tools_workspace._tool_workspace_propose_change({"changes": [{"path": "src/app.py", "content": "def greet(): return 1\n"}]}, ctx)
        assert ok_chg.is_mutating is True and ok_chg.output_data["head_commit"] == "abc123"
        assert tools_workspace._collect_proposed_changes({"files": {"src/app.py": "x"}}) == {"src/app.py": "x"}

        ctx_free = tools_types.ToolExecutionContext(role="specialist", agent_id="A", mission_id="m1", workspace=ws, target_language="python", settings=_settings())
        assert (await tools_workspace._tool_workspace_propose_change({"path": "reject.py", "content": "x"}, ctx_free)).is_error is True

        t_res = await tools_workspace._tool_sandbox_run_tests({}, ctx)
        assert t_res.is_sandbox is True and t_res.output_data["succeeded"] is True
        assert (await tools_workspace._tool_sandbox_run({}, ctx)).is_error is True
        r_res = await tools_workspace._tool_sandbox_run({"command": "echo hi"}, ctx)
        assert r_res.is_sandbox is True and r_res.output_data["stdout"] == "ok"

    asyncio.run(_run())


# ---------------------------------------------------------------------------
# orchestrator.security_engineering
# ---------------------------------------------------------------------------


def test_security_engineering_spec_static_scan_and_qc(monkeypatch: pytest.MonkeyPatch) -> None:
    assert security_eng.detect_security_scope(prompt="auth login", target_language="python", build_tier="prototype_mvp", mission_type="ANALYZE_ONLY")["needs_security_spec"] is False
    scope = security_eng.detect_security_scope(
        prompt="Build login API with encryption",
        target_language="python",
        build_tier="full_v1",
        feature_contract={"summary": "JWT auth"},
        standards_dossier={"domains": ["auth_identity"]},
    )
    assert scope["needs_security_spec"] is True and scope["needs_crypto_controls"] is True

    # Static scan detects violations & exempts test files except private keys
    scan = security_eng.static_security_crypto_audit(
        {
            "generated_code": (
                "## FILE src/app.py\n"
                "import subprocess, hashlib\n"
                "verify=False\n"
                "MODE_ECB\n"
                "password = hashlib.md5(p).hexdigest()\n"
                "token = Math.random()\n"
                'sql = f"SELECT * FROM users WHERE id={uid}"\n'
                "subprocess.run(cmd, shell=True)\n"
                "el.innerHTML = x\n"
                "eval(expr)\n"
                "## FILE tests/test_crypto.py\n"
                "-----BEGIN RSA PRIVATE KEY-----\n"
                "eval(expr)\n"
            )
        }
    )
    rules = {f["rule"] for f in scan["findings"]}
    assert {"TLS-VERIFY-DISABLED", "CRYPTO-ECB-MODE", "CRYPTO-WEAK-PASSWORD-HASH", "CRYPTO-INSECURE-RANDOM", "INJ-SQL-CONCAT", "INJ-SHELL-EXEC", "XSS-UNSAFE-HTML", "CODE-EVAL", "CRYPTO-PRIVATE-KEY"} <= rules
    assert not any(f["rule"] == "CODE-EVAL" and "test_crypto.py" in f["file"] for f in scan["findings"])

    assert security_eng.format_security_spec_for_prompt(None) == ""
    from orchestrator import llm_delegation
    from orchestrator.llm_delegation import providers as llm_providers

    monkeypatch.setattr(llm_delegation, "_agent_recommendation", lambda _a: {"provider": "gemini", "model": "gemini-4-carbon"})

    async def _run() -> None:
        async def _fake_spec(**kw: Any) -> tuple[dict[str, Any], str, str, str]:
            return ({"threat_model_summary": "STRIDE OK", "cryptography_and_hashing": "AES-GCM"}, "gemini", "gemini-4-carbon", "d")

        monkeypatch.setattr(llm_providers, "_call_with_agent_system", _fake_spec)
        spec = await security_eng.generate_security_architecture_spec(
            mission_id="m1", prompt="auth", target_language="python", settings=_settings()
        )
        assert spec["source"] == "llm" and "STRIDE OK" in security_eng.format_security_spec_for_prompt(spec)

        async def _fail_spec(**kw: Any) -> Any:
            raise RuntimeError("llm down")

        monkeypatch.setattr(llm_providers, "_call_with_agent_system", _fail_spec)
        fb = await security_eng.generate_security_architecture_spec(mission_id="m1", prompt="auth", target_language="python")
        assert fb["source"] == "fallback"

        # QC audit: static only, llm ok, llm error, llm exception
        clean = {"files": [{"path": "app.py", "content": "x = 1"}]}
        r_skip = await security_eng.run_security_qc_audit(mission_id="m1", generated_output=clean, language="python")
        assert r_skip["verdict"] == "PASS" and r_skip["llm_risk_level"] == "NOT_RUN"

        async def _llm_unsafe(**kw: Any) -> dict[str, Any]:
            return {"source": "llm", "risk_level": "HIGH", "deployment_safe": False, "threats": [{"severity": "HIGH", "description": "Auth bypass", "mitigation": "Check role"}]}

        monkeypatch.setattr(llm_delegation, "generate_security_analysis", _llm_unsafe)
        r_fail = await security_eng.run_security_qc_audit(mission_id="m1", generated_output=clean, language="python", security_spec=spec)
        assert r_fail["verdict"] == "FAIL" and r_fail["needs_security_repair"] is True

        async def _llm_boom(**kw: Any) -> Any:
            raise RuntimeError("timeout")

        monkeypatch.setattr(llm_delegation, "generate_security_analysis", _llm_boom)
        r_warn = await security_eng.run_security_qc_audit(mission_id="m1", generated_output=clean, language="python", security_spec=spec)
        assert r_warn["verdict"] == "WARN" and r_warn["llm_review_status"] == "ERROR"

    asyncio.run(_run())


# ---------------------------------------------------------------------------
# orchestrator.standards_research
# ---------------------------------------------------------------------------


def test_standards_research_scope_fetch_and_dossier(monkeypatch: pytest.MonkeyPatch) -> None:
    assert standards_res.detect_standards_scope(prompt="api", target_language="python", build_tier="full_v1", mission_type="ANALYZE_ONLY")["needs_standards_research"] is False
    sc_ent = standards_res.detect_standards_scope(
        prompt="healthcare patient billing api",
        target_language="python",
        build_tier="enterprise_grade",
        feature_contract={"title": "Portal", "functional_requirements": ["OAuth login"]},
    )
    assert sc_ent["needs_standards_research"] is True and sc_ent["has_regulated_domain"] is True
    assert "enterprise_ops" in sc_ent["domains"] and "healthcare" in sc_ent["domains"]
    sc_web = standards_res.detect_standards_scope(prompt="simple toy", target_language="typescript", build_tier="prototype_mvp")
    assert sc_web["domains"] == ["web_ui"]
    sc_cli = standards_res.detect_standards_scope(prompt="simple toy", target_language="rust", build_tier="prototype_mvp")
    assert sc_cli["domains"] == ["cli_library"]
    assert standards_res._catalog_for_domains(["cli_library"], "prototype_mvp")[0]["id"] == "BASELINE-CLEAN-CODE"
    assert standards_res.format_standards_dossier_for_prompt(None) == ""

    from orchestrator import agent_tools, llm_delegation
    from orchestrator.llm_delegation import providers as llm_providers

    monkeypatch.setattr(llm_delegation, "_agent_recommendation", lambda _a: {"provider": "gemini", "model": "gemini-4-hydrogen"})
    monkeypatch.setattr(
        agent_tools,
        "_tool_research_fetch",
        lambda _args, _ctx: asyncio.sleep(0, result=SimpleNamespace(is_error=False, output_text="OWASP summary")),
    )

    async def _run() -> None:
        refs = await standards_res._fetch_optional_web_references(
            [{"id": "S1", "reference_url": "https://owasp.org"}, {"id": "S2", "reference_url": "http://insecure.local"}]
        )
        assert len(refs) == 1 and "untrusted_external_content" in refs[0]["excerpt"]

        async def _fake_llm(**kw: Any) -> tuple[dict[str, Any], str, str, str]:
            return (
                {"summary": "Tailored", "standards": [{"id": "OPENAPI-3.1", "name": "OpenAPI", "domain": "rest_api", "controls": ["Validate"], "reference_url": "https://spec"}], "mandatory_controls": ["Validate"]},
                "gemini",
                "gemini-4-hydrogen",
                "d",
            )

        monkeypatch.setattr(llm_providers, "_call_with_agent_system", _fake_llm)
        dossier = await standards_res.generate_standards_dossier(
            mission_id="m1",
            prompt="Build REST API",
            target_language="python",
            settings=_settings(research_mode="standard"),
        )
        assert dossier["source"] == "llm" and dossier["fetched_references"]
        formatted = standards_res.format_standards_dossier_for_prompt(dossier)
        assert "OPENAPI-3.1" in formatted and "Mandatory Controls" in formatted

        async def _fail_llm(**kw: Any) -> Any:
            raise RuntimeError("offline")

        monkeypatch.setattr(llm_providers, "_call_with_agent_system", _fail_llm)
        fb = await standards_res.generate_standards_dossier(mission_id="m2", prompt="Build REST API", target_language="python")
        assert fb["source"] == "catalog"

    asyncio.run(_run())

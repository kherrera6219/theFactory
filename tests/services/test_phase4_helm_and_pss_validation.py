"""Phase 4 tests for Helm ExternalSecrets, Argo Rollouts canary, and PSS validator."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest
import yaml

from scripts import validate_helm_chart as validator

ROOT = Path(__file__).resolve().parents[2]
HELM_DIR = ROOT / "deploy" / "helm" / "thefactory"
# v3.0.0: every runtime secret consumed by the chart is sourced from the vault.
EXPECTED_SECRET_KEYS = {
    "POSTGRES_URL",
    "REDIS_URL",
    "INTERNAL_SERVICE_API_KEY",
    "ORCHESTRATOR_ADMIN_API_KEY",
    "OBJECT_STORAGE_ACCESS_KEY",
    "OBJECT_STORAGE_SECRET_KEY",
    "QDRANT_API_KEY",
    "MILVUS_TOKEN",
    "AGENT_SERVICE_API_KEYS",
    "ANTHROPIC_API_KEY",
    "APPROVAL_HMAC_SECRET",
    "GEMINI_API_KEY",
    "MCP_API_KEY",
    "MISSION_CONTROL_ADMIN_KEY",
    "MISSION_CONTROL_SESSION_SECRET",
    "NEO4J_PASSWORD",
    "OIDC_AUDIENCE",
    "OIDC_ISSUER_URL",
    "OPENAI_API_KEY",
    "RATE_LIMIT_HMAC_KEY",
}


def _compliant_workload(kind: str = "Deployment", name: str = "thefactory-api-gateway") -> dict[str, Any]:
    return {
        "apiVersion": "argoproj.io/v1alpha1" if kind == "Rollout" else "apps/v1",
        "kind": kind,
        "metadata": {"name": name},
        "spec": {
            "template": {
                "spec": {
                    "securityContext": {
                        "runAsNonRoot": True,
                        "seccompProfile": {"type": "RuntimeDefault"},
                    },
                    "containers": [
                        {
                            "name": "api-gateway",
                            "image": "ghcr.io/kherrera6219/thefactory-api-gateway:v2.8.0",
                            "securityContext": {
                                "allowPrivilegeEscalation": False,
                                "readOnlyRootFilesystem": True,
                                "runAsNonRoot": True,
                                "capabilities": {"drop": ["ALL"]},
                            },
                            "resources": {
                                "requests": {"cpu": "250m", "memory": "384Mi"},
                                "limits": {"cpu": "750m", "memory": "768Mi"},
                            },
                            "livenessProbe": {"httpGet": {"path": "/health", "port": "http"}},
                            "readinessProbe": {"httpGet": {"path": "/readyz", "port": "http"}},
                        }
                    ],
                }
            }
        },
    }


def _proc(returncode: int = 0, stdout: str = "", stderr: str = "") -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(args=["helm"], returncode=returncode, stdout=stdout, stderr=stderr)


def test_values_yaml_external_secrets_and_progressive_delivery_defaults() -> None:
    values = yaml.safe_load((HELM_DIR / "values.yaml").read_text(encoding="utf-8"))

    es = values["externalSecrets"]
    assert es["enabled"] is False
    assert es["refreshInterval"] == "1h"
    assert es["secretStoreRef"] == {"name": "vault-backend", "kind": "ClusterSecretStore"}
    keys = {entry["secretKey"] for entry in es["remoteKeys"]}
    assert keys == EXPECTED_SECRET_KEYS
    for entry in es["remoteKeys"]:
        assert entry["remoteRef"]["key"].startswith("secret/data/")
        assert entry["remoteRef"]["property"] == entry["secretKey"]

    canary = values["progressiveDelivery"]["canary"]
    assert canary["enabled"] is False
    assert canary["maxSurge"] == "25%"
    assert canary["maxUnavailable"] == 0
    assert canary["prometheusAddress"] == "http://prometheus:9090"
    assert len(canary["steps"]) == 6
    assert canary["steps"][0] == {"setWeight": 10}
    assert canary["steps"][2] == {"setWeight": 25}
    assert canary["steps"][4] == {"setWeight": 50}


def test_externalsecret_and_canary_rollout_templates_structure_and_guards() -> None:
    es_tpl = (HELM_DIR / "templates" / "externalsecret.yaml").read_text(encoding="utf-8")
    assert "{{- if .Values.externalSecrets.enabled }}" in es_tpl
    assert "apiVersion: external-secrets.io/v1beta1" in es_tpl
    assert "kind: ExternalSecret" in es_tpl
    assert ".Values.existingSecretName" in es_tpl
    assert ".Values.externalSecrets.refreshInterval" in es_tpl
    assert ".Values.externalSecrets.secretStoreRef" in es_tpl
    assert ".Values.externalSecrets.remoteKeys" in es_tpl
    assert es_tpl.rstrip().endswith("{{- end }}")

    canary_tpl = (HELM_DIR / "templates" / "canary-rollout.yaml").read_text(encoding="utf-8")
    assert "{{- if .Values.progressiveDelivery.canary.enabled }}" in canary_tpl
    assert "apiVersion: argoproj.io/v1alpha1" in canary_tpl
    assert "kind: AnalysisTemplate" in canary_tpl
    assert "api_gateway_http_requests_total" in canary_tpl
    assert 'status_code=~"5.."' in canary_tpl
    assert "result[0] < 0.01" in canary_tpl
    assert "api_gateway_http_request_duration_seconds_bucket" in canary_tpl
    assert "result[0] < 2.0" in canary_tpl
    assert "kind: Rollout" in canary_tpl
    assert "runAsNonRoot: true" in canary_tpl
    assert "type: RuntimeDefault" in canary_tpl
    assert "allowPrivilegeEscalation: false" in canary_tpl
    assert "readOnlyRootFilesystem: true" in canary_tpl
    assert "- ALL" in canary_tpl
    assert "livenessProbe:" in canary_tpl
    assert "readinessProbe:" in canary_tpl
    assert ".Values.mtls.enabled" in canary_tpl
    assert canary_tpl.rstrip().endswith("{{- end }}")


def test_audit_rendered_manifests_passes_on_compliant_deployment_and_rollout() -> None:
    docs = [
        {"apiVersion": "v1", "kind": "Service", "metadata": {"name": "svc"}},
        _compliant_workload("Deployment", "api-gateway"),
        _compliant_workload("Rollout", "api-gateway-rollout"),
    ]
    count, findings = validator.audit_rendered_manifests(yaml.safe_dump_all(docs))
    assert count == 2
    assert findings == []


def test_audit_workload_manifest_catches_pss_and_sre_violations() -> None:
    doc = _compliant_workload("Deployment", "bad-app")
    pod_spec = doc["spec"]["template"]["spec"]
    del pod_spec["securityContext"]["runAsNonRoot"]
    del pod_spec["securityContext"]["seccompProfile"]
    container = pod_spec["containers"][0]
    container["securityContext"]["allowPrivilegeEscalation"] = True
    container["securityContext"]["readOnlyRootFilesystem"] = False
    container["securityContext"]["capabilities"]["drop"] = ["NET_RAW"]
    del container["resources"]["limits"]["memory"]
    del container["resources"]["requests"]["cpu"]
    del container["livenessProbe"]
    del container["readinessProbe"]

    findings = validator.audit_workload_manifest(doc)
    joined = "\n".join(findings)
    assert "podSecurityContext.runAsNonRoot must be True" in joined
    assert "podSecurityContext.seccompProfile.type must be RuntimeDefault" in joined
    assert "securityContext.allowPrivilegeEscalation must be False" in joined
    assert "securityContext.readOnlyRootFilesystem must be True" in joined
    assert "capabilities.drop must include 'ALL'" in joined
    assert "resources.limits.memory is required" in joined
    assert "resources.requests.cpu is required" in joined
    assert "livenessProbe is required" in joined
    assert "readinessProbe is required" in joined


def test_audit_workload_manifest_handles_empty_containers() -> None:
    doc = _compliant_workload("StatefulSet", "empty-sts")
    doc["spec"]["template"]["spec"]["containers"] = []
    findings = validator.audit_workload_manifest(doc)
    assert any("containers must be non-empty" in item for item in findings)


def test_validate_metadata_values_and_static_templates_errors(tmp_path: Path) -> None:
    assert validator.validate_chart_metadata(HELM_DIR) == []
    assert validator.validate_values_file(HELM_DIR) == []
    assert validator.validate_static_templates(HELM_DIR) == []

    assert validator.validate_chart_metadata(tmp_path) == ["missing required file: Chart.yaml"]
    (tmp_path / "Chart.yaml").write_text("name: broken\n", encoding="utf-8")
    meta_findings = validator.validate_chart_metadata(tmp_path)
    assert any("apiVersion" in item for item in meta_findings)

    (tmp_path / "values.yaml").write_text("podSecurityContext: {}\n", encoding="utf-8")
    val_findings = validator.validate_values_file(tmp_path)
    assert any("runAsNonRoot" in item for item in val_findings)
    assert any("externalSecrets" in item for item in val_findings)
    assert any("progressiveDelivery" in item for item in val_findings)


def test_helm_cli_success_matrix_lint_and_template(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    calls: list[list[str]] = []
    default_yaml = yaml.safe_dump_all([_compliant_workload("Deployment", "api-gateway")])
    canary_yaml = yaml.safe_dump_all(
        [
            _compliant_workload("Deployment", "api-gateway"),
            _compliant_workload("Rollout", "api-gateway-rollout"),
        ]
    )

    def fake_run(cmd: list[str], **_kwargs: Any) -> subprocess.CompletedProcess[str]:
        calls.append(cmd)
        if cmd[1] == "lint":
            return _proc(0, "1 chart(s) linted, 0 chart(s) failed\n")
        if "progressiveDelivery.canary.enabled=true" in cmd:
            return _proc(0, canary_yaml)
        return _proc(0, default_yaml)

    monkeypatch.setattr(validator.shutil, "which", lambda _name: "/usr/bin/helm")
    monkeypatch.setattr(validator.subprocess, "run", fake_run)

    rc = validator.main(["--chart-dir", str(HELM_DIR), "--json"])
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is True
    assert payload["mode"] == "helm"
    assert payload["helm_available"] is True
    assert payload["workloads_audited"] == 3
    assert payload["findings"] == []
    assert len(calls) == 3
    assert calls[0][:2] == ["/usr/bin/helm", "lint"]
    assert "progressiveDelivery.canary.enabled=true" in calls[2]
    assert "externalSecrets.enabled=true" in calls[2]


def test_helm_cli_lint_and_template_failures(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(validator.shutil, "which", lambda _name: "/usr/bin/helm")
    monkeypatch.setattr(
        validator.subprocess, "run", lambda _cmd, **_kw: _proc(1, "", "Error: template parse error")
    )
    lint_fail = validator.validate_chart(HELM_DIR)
    assert lint_fail["ok"] is False
    assert any("helm lint failed" in item for item in lint_fail["findings"])

    def template_fail(cmd: list[str], **_kw: Any) -> subprocess.CompletedProcess[str]:
        return _proc(0, "ok") if cmd[1] == "lint" else _proc(1, "", "Error: render failed")

    monkeypatch.setattr(validator.subprocess, "run", template_fail)
    tpl_fail = validator.validate_chart(HELM_DIR)
    assert tpl_fail["ok"] is False
    assert any("helm template (default) failed" in item for item in tpl_fail["findings"])
    assert any("helm template (canary+externalSecrets) failed" in item for item in tpl_fail["findings"])


def test_helm_missing_require_helm_and_static_fallback(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(validator.shutil, "which", lambda _name: None)

    rc_required = validator.main(["--chart-dir", str(HELM_DIR), "--require-helm"])
    assert rc_required == 1
    captured_req = capsys.readouterr()
    assert "--require-helm" in captured_req.err
    assert "FAIL:" in captured_req.out

    rc_fallback = validator.main(["--chart-dir", str(HELM_DIR)])
    assert rc_fallback == 0
    captured_fb = capsys.readouterr()
    assert "WARNING:" in captured_fb.err
    assert "PASS: mode=static" in captured_fb.out

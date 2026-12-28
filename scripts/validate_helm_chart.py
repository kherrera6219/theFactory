#!/usr/bin/env python3
"""Validate theFactory Helm chart against Kubernetes PSS restricted and SRE rules."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import yaml

WORKLOAD_KINDS = frozenset({"Deployment", "Rollout", "StatefulSet", "DaemonSet", "CronJob"})
REQUIRED_CHART_KEYS = ("apiVersion", "name", "version", "type")
REQUIRED_TEMPLATES = (
    "_helpers.tpl",
    "api-gateway.yaml",
    "orchestrator.yaml",
    "workers.yaml",
    "mission-control.yaml",
    "sandbox-runner.yaml",
    "dependency-provisioner.yaml",
    "protocol-bus-mcp.yaml",
    "audit-retention-cronjob.yaml",
    "externalsecret.yaml",
    "canary-rollout.yaml",
)
CANARY_AND_ES_SETS = (
    "--set",
    "progressiveDelivery.canary.enabled=true",
    "--set",
    "externalSecrets.enabled=true",
)
_BOOL_CONTAINER_CHECKS = (
    ("allowPrivilegeEscalation", False),
    ("readOnlyRootFilesystem", True),
    ("runAsNonRoot", True),
)


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _load_yaml_file(path: Path) -> tuple[dict[str, Any] | None, str | None]:
    if not path.is_file():
        return None, f"missing required file: {path.name}"
    loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(loaded, dict) or not loaded:
        return None, f"{path.name} must contain a non-empty YAML mapping"
    return loaded, None


def _audit_container_security(prefix: str, ctx: dict[str, Any]) -> list[str]:
    findings = [
        f"{prefix}: securityContext.{key} must be {expected}"
        for key, expected in _BOOL_CONTAINER_CHECKS
        if ctx.get(key) is not expected
    ]
    drops = _as_dict(ctx.get("capabilities")).get("drop")
    if not isinstance(drops, list) or "ALL" not in drops:
        findings.append(f"{prefix}: securityContext.capabilities.drop must include 'ALL'")
    return findings


def _audit_container_resources(prefix: str, resources: dict[str, Any]) -> list[str]:
    findings: list[str] = []
    for section in ("requests", "limits"):
        block = _as_dict(resources.get(section))
        for key in ("cpu", "memory"):
            if not block.get(key):
                findings.append(f"{prefix}: resources.{section}.{key} is required")
    return findings


def _audit_container(
    workload_id: str,
    container: dict[str, Any],
    *,
    require_probes: bool = True,
) -> list[str]:
    prefix = f"{workload_id}/container:{container.get('name', '<unnamed>')}"
    findings = _audit_container_security(prefix, _as_dict(container.get("securityContext")))
    findings.extend(_audit_container_resources(prefix, _as_dict(container.get("resources"))))
    if require_probes:
        for probe in ("livenessProbe", "readinessProbe"):
            if not _as_dict(container.get(probe)):
                findings.append(f"{prefix}: {probe} is required")
    return findings


def _extract_pod_spec(kind: str, doc: dict[str, Any]) -> dict[str, Any]:
    spec = _as_dict(doc.get("spec"))
    if kind == "CronJob":
        job_spec = _as_dict(_as_dict(spec.get("jobTemplate")).get("spec"))
        return _as_dict(_as_dict(job_spec.get("template")).get("spec"))
    return _as_dict(_as_dict(spec.get("template")).get("spec"))


def audit_workload_manifest(doc: dict[str, Any]) -> list[str]:
    """Audit a single Kubernetes workload document for PSS restricted + SRE hygiene."""
    kind = str(doc.get("kind") or "")
    if kind not in WORKLOAD_KINDS:
        return []
    name = str(_as_dict(doc.get("metadata")).get("name") or "<unnamed>")
    workload_id = f"{kind}/{name}"
    pod_spec = _extract_pod_spec(kind, doc)
    pod_ctx = _as_dict(pod_spec.get("securityContext"))
    findings: list[str] = []
    if pod_ctx.get("runAsNonRoot") is not True:
        findings.append(f"{workload_id}: podSecurityContext.runAsNonRoot must be True")
    if _as_dict(pod_ctx.get("seccompProfile")).get("type") != "RuntimeDefault":
        findings.append(f"{workload_id}: podSecurityContext.seccompProfile.type must be RuntimeDefault")
    for vol in pod_spec.get("volumes") or []:
        vol_dict = _as_dict(vol)
        if "emptyDir" in vol_dict and not _as_dict(vol_dict.get("emptyDir")).get("sizeLimit"):
            findings.append(
                f"{workload_id}: emptyDir volume '{vol_dict.get('name', '<unnamed>')}' must set sizeLimit"
            )
    containers = pod_spec.get("containers")
    if not isinstance(containers, list) or not containers:
        findings.append(f"{workload_id}: spec.template.spec.containers must be non-empty")
        return findings
    require_probes = kind != "CronJob"
    for container in containers:
        findings.extend(
            _audit_container(workload_id, _as_dict(container), require_probes=require_probes)
        )
    return findings


def audit_rendered_manifests(raw_yaml: str) -> tuple[int, list[str]]:
    """Parse rendered YAML documents and audit all workload kinds."""
    count = 0
    findings: list[str] = []
    for doc in yaml.safe_load_all(raw_yaml):
        if isinstance(doc, dict) and doc.get("kind") in WORKLOAD_KINDS:
            count += 1
            findings.extend(audit_workload_manifest(doc))
    return count, findings


def validate_chart_metadata(chart_dir: Path) -> list[str]:
    chart, err = _load_yaml_file(chart_dir / "Chart.yaml")
    if err or chart is None:
        return [err or "Chart.yaml could not be loaded"]
    return [f"Chart.yaml: missing required field '{key}'" for key in REQUIRED_CHART_KEYS if not chart.get(key)]


def validate_values_file(chart_dir: Path) -> list[str]:
    values, err = _load_yaml_file(chart_dir / "values.yaml")
    if err or values is None:
        return [err or "values.yaml could not be loaded"]
    findings: list[str] = []
    pod_ctx = _as_dict(values.get("podSecurityContext"))
    if pod_ctx.get("runAsNonRoot") is not True:
        findings.append("values.yaml: podSecurityContext.runAsNonRoot must be True")
    if _as_dict(pod_ctx.get("seccompProfile")).get("type") != "RuntimeDefault":
        findings.append("values.yaml: podSecurityContext.seccompProfile.type must be RuntimeDefault")
    findings.extend(_audit_container_security("values.yaml", _as_dict(values.get("containerSecurityContext"))))
    es = _as_dict(values.get("externalSecrets"))
    if not isinstance(es.get("enabled"), bool) or not isinstance(es.get("remoteKeys"), list):
        findings.append("values.yaml: externalSecrets.enabled (bool) and remoteKeys (list) are required")
    canary = _as_dict(_as_dict(values.get("progressiveDelivery")).get("canary"))
    if not isinstance(canary.get("enabled"), bool) or not isinstance(canary.get("steps"), list):
        findings.append("values.yaml: progressiveDelivery.canary.enabled (bool) and steps (list) are required")
    return findings


def validate_static_templates(chart_dir: Path) -> list[str]:
    tpl_dir = chart_dir / "templates"
    findings = [f"templates/{name}: missing file" for name in REQUIRED_TEMPLATES if not (tpl_dir / name).is_file()]
    checks = (
        ("externalsecret.yaml", ("externalSecrets.enabled", "ExternalSecret")),
        ("canary-rollout.yaml", ("progressiveDelivery.canary.enabled", "AnalysisTemplate", "Rollout")),
        ("api-gateway.yaml", ("not .Values.progressiveDelivery.canary.enabled", "sizeLimit")),
        ("orchestrator.yaml", ("MISSION_CONSUMER_NAME", "ORCHESTRATOR_INSTANCE_ID", "/app/output", "/sandbox-workspace", "/data/knowledge-packs")),
        ("audit-retention-cronjob.yaml", ("batch/v1", "CronJob", "prune_audit_tables")),
    )
    for name, tokens in checks:
        path = tpl_dir / name
        if path.is_file():
            text = path.read_text(encoding="utf-8")
            findings.extend(f"templates/{name}: missing '{tok}'" for tok in tokens if tok not in text)
    for tpl_path in sorted(tpl_dir.glob("*.yaml")):
        text = tpl_path.read_text(encoding="utf-8")
        if "emptyDir: {}" in text:
            findings.append(f"templates/{tpl_path.name}: unbounded 'emptyDir: {{}}' must set sizeLimit")
    return findings


def _run_cmd(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, capture_output=True, text=True, check=False, timeout=60)


def _run_helm_validation(chart_dir: Path, helm_bin: str) -> tuple[int, list[str]]:
    findings: list[str] = []
    lint = _run_cmd([helm_bin, "lint", str(chart_dir)])
    if lint.returncode != 0:
        findings.append(f"helm lint failed: {(lint.stderr or lint.stdout).strip()}")
        return 0, findings
    scenarios = (
        ("default", [helm_bin, "template", "thefactory", str(chart_dir)]),
        ("canary+externalSecrets", [helm_bin, "template", "thefactory", str(chart_dir), *CANARY_AND_ES_SETS]),
    )
    total_workloads = 0
    for label, cmd in scenarios:
        rendered = _run_cmd(cmd)
        if rendered.returncode != 0:
            findings.append(f"helm template ({label}) failed: {(rendered.stderr or rendered.stdout).strip()}")
            continue
        count, audit_issues = audit_rendered_manifests(rendered.stdout)
        total_workloads += count
        findings.extend(f"[{label}] {issue}" for issue in audit_issues)
    return total_workloads, findings


def validate_chart(chart_dir: Path, *, require_helm: bool = False) -> dict[str, Any]:
    """Run Helm lint/render PSS audit or static YAML fallback checks."""
    findings = validate_chart_metadata(chart_dir)
    findings.extend(validate_values_file(chart_dir))
    warnings: list[str] = []
    helm_bin = shutil.which("helm")
    workloads_audited = 0
    mode = "static"
    if helm_bin:
        mode = "helm"
        workloads_audited, helm_findings = _run_helm_validation(chart_dir, helm_bin)
        findings.extend(helm_findings)
    elif require_helm:
        findings.append("helm CLI not found on PATH and --require-helm was specified")
    else:
        warnings.append("helm CLI not found on PATH; running static YAML/template checks only")
        findings.extend(validate_static_templates(chart_dir))
    return {
        "chart_dir": str(chart_dir),
        "helm_available": bool(helm_bin),
        "mode": mode,
        "workloads_audited": workloads_audited,
        "warnings": warnings,
        "findings": findings,
        "ok": not findings,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Validate theFactory Helm chart & PSS restricted posture.")
    parser.add_argument("--chart-dir", default="deploy/helm/thefactory", help="Path to Helm chart directory.")
    parser.add_argument("--require-helm", action="store_true", help="Fail if helm CLI is unavailable.")
    parser.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON report.")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    result = validate_chart(Path(args.chart_dir), require_helm=args.require_helm)
    if args.as_json:
        print(json.dumps(result, indent=2))
    else:
        for warn in result["warnings"]:
            print(f"WARNING: {warn}", file=sys.stderr)
        for item in result["findings"]:
            print(f"ERROR: {item}", file=sys.stderr)
        status = "PASS" if result["ok"] else "FAIL"
        print(f"{status}: mode={result['mode']} workloads_audited={result['workloads_audited']} findings={len(result['findings'])}")
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

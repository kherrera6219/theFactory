"""Phase 4 invariants for Grafana dashboards and Google SRE SLO alerts."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
GRAFANA_DIR = ROOT / "deploy" / "monitoring" / "grafana" / "provisioning"
DATASOURCES_YML = GRAFANA_DIR / "datasources" / "datasources.yml"
DASHBOARDS_JSON_DIR = GRAFANA_DIR / "dashboards" / "json"
ALERTS_YML = ROOT / "deploy" / "monitoring" / "prometheus" / "rules" / "thefactory-alerts.yml"

VALID_SEVERITIES = {"critical", "high", "warning"}
NEW_SLO_ALERTS = {
    "ApiGatewayErrorBudgetBurnMultiWindowFast": "critical",
    "ApiGatewayErrorBudgetBurnMultiWindowSlow": "high",
    "ApiGatewayLatencyP95SloBreach": "high",
    "OrchestratorLatencyP95SloBreach": "high",
    "AuthFailureSpikeHigh": "warning",
}
_MATCHING_PAIRS = {")": "(", "]": "[", "}": "{"}


def _prometheus_datasource_uid() -> str:
    data = yaml.safe_load(DATASOURCES_YML.read_text(encoding="utf-8"))
    for entry in data.get("datasources") or []:
        if entry.get("type") == "prometheus":
            return str(entry["uid"])
    raise AssertionError("No prometheus datasource configured in datasources.yml")


def _strip_quoted_strings(expr: str) -> str:
    out: list[str] = []
    quote: str | None = None
    escaped = False
    for ch in expr:
        if escaped:
            escaped = False
            continue
        if quote is not None:
            if ch == "\\":
                escaped = True
            elif ch == quote:
                quote = None
            continue
        if ch in ('"', "'", "`"):
            quote = ch
        else:
            out.append(ch)
    assert quote is None, f"Unclosed quote in PromQL expression: {expr}"
    return "".join(out)


def _assert_balanced_promql(expr: str, context: str) -> None:
    stripped = _strip_quoted_strings(expr)
    stack: list[str] = []
    for ch in stripped:
        if ch in "([{":
            stack.append(ch)
        elif ch in _MATCHING_PAIRS:
            assert stack and stack[-1] == _MATCHING_PAIRS[ch], (
                f"Unbalanced delimiter '{ch}' in {context}: {expr}"
            )
            stack.pop()
    assert not stack, f"Unclosed delimiters {stack} in {context}: {expr}"


def _allowed_ds_uids(dashboard: dict[str, Any], default_uid: str) -> set[str]:
    allowed = {default_uid}
    for var in (dashboard.get("templating") or {}).get("list") or []:
        current = var.get("current") or {}
        if var.get("type") == "datasource" and var.get("query") == "prometheus":
            if current.get("value") == default_uid and var.get("name"):
                allowed.add(f"${{{var['name']}}}")
    return allowed


def _load_dashboards() -> list[tuple[Path, dict[str, Any]]]:
    paths = sorted(DASHBOARDS_JSON_DIR.glob("*.json"))
    assert paths, f"No dashboard JSON files found in {DASHBOARDS_JSON_DIR}"
    return [(path, json.loads(path.read_text(encoding="utf-8"))) for path in paths]


def test_all_grafana_dashboards_are_valid_and_consistent() -> None:
    default_uid = _prometheus_datasource_uid()
    dashboards = _load_dashboards()
    seen_uids: set[str] = set()

    for path, dashboard in dashboards:
        uid = dashboard.get("uid")
        if uid is not None:
            assert isinstance(uid, str) and uid.strip(), f"{path.name}: empty uid"
            assert uid not in seen_uids, f"Duplicate dashboard uid '{uid}' in {path.name}"
            seen_uids.add(uid)

        allowed_uids = _allowed_ds_uids(dashboard, default_uid)
        panels = dashboard.get("panels") or []
        assert panels, f"{path.name}: dashboard has no panels"

        seen_panel_ids: set[int] = set()
        for panel in panels:
            _validate_dashboard_panel(path.name, panel, seen_panel_ids, allowed_uids)

    assert {"thefactory-sre-golden-signals", "thefactory-llm-data-plane"} <= seen_uids


def _validate_dashboard_panel(
    filename: str,
    panel: dict[str, Any],
    seen_panel_ids: set[int],
    allowed_uids: set[str],
) -> None:
    panel_id = panel.get("id")
    assert isinstance(panel_id, int) and panel_id > 0, f"{filename}: invalid panel id {panel_id}"
    assert panel_id not in seen_panel_ids, f"{filename}: duplicate panel id {panel_id}"
    seen_panel_ids.add(panel_id)

    ds = panel.get("datasource") or {}
    assert ds.get("type") == "prometheus", f"{filename} panel {panel_id}: wrong datasource type"
    assert ds.get("uid") in allowed_uids, (
        f"{filename} panel {panel_id}: datasource uid '{ds.get('uid')}' not in {allowed_uids}"
    )

    targets = panel.get("targets") or []
    assert targets, f"{filename} panel {panel_id}: missing targets"
    for target in targets:
        expr = str(target.get("expr") or "").strip()
        assert expr, f"{filename} panel {panel_id}: empty target expr"
        _assert_balanced_promql(expr, f"{filename} panel {panel_id}")


def test_phase4_dashboards_cover_required_metrics() -> None:
    sre_raw = (DASHBOARDS_JSON_DIR / "sre-golden-signals.json").read_text(encoding="utf-8")
    for metric in (
        "api_gateway_http_requests_total",
        "api_gateway_http_request_duration_seconds_bucket",
        "orchestrator_http_requests_total",
        "orchestrator_http_request_duration_seconds_bucket",
        "factory_auth_failures_total",
        "api_gateway_rate_limiter_fallback_total",
        "api_gateway_live_stream_connections_total",
    ):
        assert metric in sre_raw, f"sre-golden-signals.json missing metric {metric}"

    data_plane_raw = (DASHBOARDS_JSON_DIR / "llm-and-data-plane.json").read_text(encoding="utf-8")
    for metric in (
        "factory_missions_active",
        "factory_mission_outcomes_total",
        "pod_worker_task_latency_seconds_bucket",
        "audit_worker_task_latency_seconds_bucket",
        "pod_worker_tasks_failed_total",
        "audit_worker_tasks_failed_total",
        "protocol_bus_mcp_dlq_writes_total",
        "orchestrator_optional_adapter_ready",
        "orchestrator_optional_adapter_mirror_write_latency_seconds_bucket",
    ):
        assert metric in data_plane_raw, f"llm-and-data-plane.json missing metric {metric}"


def test_prometheus_alerts_are_valid_and_include_phase4_slo_rules() -> None:
    data = yaml.safe_load(ALERTS_YML.read_text(encoding="utf-8"))
    alerts: dict[str, dict[str, Any]] = {}
    slo_burn_alerts: set[str] = set()

    for group in data.get("groups") or []:
        group_name = group.get("name")
        for rule in group.get("rules") or []:
            name = rule.get("alert")
            if not name:
                continue
            assert name not in alerts, f"Duplicate alert name: {name}"
            alerts[name] = rule
            if group_name == "thefactory-slo-burn":
                slo_burn_alerts.add(name)

            severity = (rule.get("labels") or {}).get("severity")
            assert severity in VALID_SEVERITIES, f"{name}: invalid severity '{severity}'"
            expr = str(rule.get("expr") or "").strip()
            assert expr, f"{name}: empty expr"
            _assert_balanced_promql(expr, f"alert {name}")

    for name, expected_severity in NEW_SLO_ALERTS.items():
        assert name in alerts, f"Missing Phase 4 SLO alert: {name}"
        assert name in slo_burn_alerts, f"{name} must live in group thefactory-slo-burn"
        rule = alerts[name]
        assert rule["labels"]["severity"] == expected_severity
        annotations = rule.get("annotations") or {}
        assert str(annotations.get("summary") or "").strip(), f"{name}: missing summary"
        assert str(annotations.get("description") or "").strip(), f"{name}: missing description"
        assert annotations.get("runbook") == "docs/OPERATIONS_RUNBOOK.md", (
            f"{name}: missing expected runbook annotation"
        )

    assert "14.4" in alerts["ApiGatewayErrorBudgetBurnMultiWindowFast"]["annotations"]["description"]
    assert "[5m]" in alerts["ApiGatewayErrorBudgetBurnMultiWindowFast"]["expr"]
    assert "[1h]" in alerts["ApiGatewayErrorBudgetBurnMultiWindowFast"]["expr"]
    assert "[30m]" in alerts["ApiGatewayErrorBudgetBurnMultiWindowSlow"]["expr"]
    assert "[6h]" in alerts["ApiGatewayErrorBudgetBurnMultiWindowSlow"]["expr"]
    assert "api_gateway_http_request_duration_seconds_bucket" in alerts["ApiGatewayLatencyP95SloBreach"]["expr"]
    assert "orchestrator_http_request_duration_seconds_bucket" in alerts["OrchestratorLatencyP95SloBreach"]["expr"]
    assert "factory_auth_failures_total" in alerts["AuthFailureSpikeHigh"]["expr"]

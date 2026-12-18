"""Phase 6 verification: paired port equivalence (F09) and multi-component integration (F15)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "services" / "orchestrator"))

from orchestrator import (  # noqa: E402
    equivalence_execution,
    equivalence_verifier,
    project_bus,
    project_integration,
)


def test_paired_port_equivalence_matches_totals_and_saves_minimal_failing_example() -> None:
    """F09: paired Python-to-Go CLI comparison keeps reference private & saves minimal fail."""
    fixtures = [
        {"id": "small-err", "events": []},
        {"id": "totals-large", "events": [{"cat": "a", "val": 10.125}, {"cat": "a", "val": 2.375}]},
    ]

    def ref_runner(fix: dict[str, object]) -> dict[str, object]:
        events = fix.get("events") or []
        if not events:
            return {"exit_code": 1, "output": None, "error": "empty input", "side_effects": []}
        total = round(sum(float(e["val"]) for e in events), 2)  # type: ignore[index]
        return {"exit_code": 0, "output": {"total": total, "ts": "2026-01-01"}, "error": "", "side_effects": []}

    def good_go_runner(fix: dict[str, object]) -> dict[str, object]:
        events = fix.get("events") or []
        if not events:
            return {"exit_code": 1, "output": None, "error": "no events given", "side_effects": []}
        total = round(sum(float(e["val"]) for e in events), 2)  # type: ignore[index]
        return {"exit_code": 0, "output": {"ts": "2026-12-17", "total": total}, "error": "", "side_effects": []}

    ok_res = equivalence_execution.run_paired_port_equivalence(
        reference_runner=ref_runner,
        candidate_runner=good_go_runner,
        fixtures=fixtures,
        normalization_rules={"ignore_fields": ["ts"], "ignore_key_order": True},
        reference_source_hidden=True,
    )
    assert ok_res["passed"] is True
    assert ok_res["reference_source_exposed"] is False
    assert ok_res["minimal_failing_example"] is None

    # Refusing non-hidden reference source
    with pytest.raises(ValueError):
        equivalence_execution.run_paired_port_equivalence(
            reference_runner=ref_runner,
            candidate_runner=good_go_runner,
            fixtures=fixtures,
            reference_source_hidden=False,
        )

    # Candidate returning wrong exit code on empty input captures smallest failing fixture
    def bad_go_runner(fix: dict[str, object]) -> dict[str, object]:
        events = fix.get("events") or []
        if not events:
            return {"exit_code": 0, "output": {}, "error": "", "side_effects": []}
        return good_go_runner(fix)

    fail_res = equivalence_execution.run_paired_port_equivalence(
        reference_runner=ref_runner,
        candidate_runner=bad_go_runner,
        fixtures=fixtures,
        normalization_rules={"ignore_fields": ["ts"]},
    )
    assert fail_res["passed"] is False
    assert fail_res["minimal_failing_example"]["fixture_id"] == "small-err"

    attached = equivalence_verifier.attach_paired_port_equivalence({"passed": True}, fail_res)
    assert attached["passed"] is False
    assert attached["status"] == "failed"


def test_component_dag_planning_integration_schema_mismatch_and_invalidation(tmp_path: Path) -> None:
    """F15: rejects cycles & contract drift, catches UI/API mismatch, keeps unrelated verified work."""
    # 1. Cycle rejection
    with pytest.raises(project_bus.ComponentCycleError):
        project_bus.validate_component_dag(
            [
                {"component_id": "api", "output_revision": "v1", "depends_on": ["ui"]},
                {"component_id": "ui", "output_revision": "v1", "depends_on": ["api"]},
            ]
        )

    # 2. Unresolved upstream contract revision rejection
    with pytest.raises(project_bus.UnresolvedContractChangeError):
        project_bus.validate_component_dag(
            [
                {"component_id": "api", "output_revision": "v2", "depends_on": []},
                {
                    "component_id": "ui",
                    "output_revision": "v1",
                    "depends_on": [{"component_id": "api", "expected_output_revision": "v1"}],
                },
            ]
        )

    # 3. Valid DAG + bounded child reservations
    components = [
        {
            "component_id": "auth",
            "output_revision": "rev-a1",
            "depends_on": [],
            "estimated_usd": 0.2,
            "unit_passed": True,
            "files": {"auth/service.py": "OK = True\n"},
        },
        {
            "component_id": "api",
            "output_revision": "rev-b1",
            "depends_on": [{"component_id": "auth", "expected_output_revision": "rev-a1"}],
            "estimated_usd": 0.4,
            "unit_passed": True,
            "files": {"api/orders.py": "def get_order(): return {'order_total': 10}\n"},
        },
        {
            "component_id": "ui",
            "output_revision": "rev-c1",
            "depends_on": [{"component_id": "api", "expected_output_revision": "rev-b1"}],
            "estimated_usd": 0.3,
            "unit_passed": True,
            "files": {"ui/orders.ts": "export const field = 'orderTotal';\n"},
        },
        {
            "component_id": "docs",
            "output_revision": "rev-d1",
            "depends_on": [],
            "estimated_usd": 0.1,
            "unit_passed": True,
            "files": {"README.md": "# Independent component\n"},
        },
    ]
    plan = project_bus.build_integrated_component_plan(components, budget_cap_usd=1.2)
    assert plan["total_reserved_usd"] <= 1.2
    order_ids = [c["component_id"] for c in plan["ordered_components"]]
    assert order_ids.index("auth") < order_ids.index("api") < order_ids.index("ui")

    # 4. Mismatched TS field (`orderTotal`) vs Python field (`order_total`) MUST FAIL integration
    # even though ALL individual unit suites passed (no partial project promotion!).
    bad_integration = project_integration.run_project_integration(
        project_id="proj-orders",
        components=components,
        api_endpoints=[{"method": "GET", "path": "/orders/1", "response_fields": {"order_total": "number"}}],
        ui_consumers=[{"component_id": "ui", "method": "GET", "path": "/orders/1", "expected_response_fields": {"orderTotal": "number"}}],
        workspace_root=tmp_path,
    )
    assert bad_integration["all_component_units_passed"] is True
    assert bad_integration["integration_passed"] is False
    assert bad_integration["project_accepted_ready"] is False

    # 5. Repair `api` -> invalidates `api` and its dependent `ui`, while `auth` and `docs` stay passed!
    prior_results = {cid: {"status": "passed", "passed": True} for cid in ("auth", "api", "ui", "docs")}
    after_inval = project_integration.invalidate_dependent_components(components, "api", prior_results)
    assert after_inval["auth"]["status"] == "passed"
    assert after_inval["docs"]["status"] == "passed"
    assert after_inval["api"]["status"] == "invalidated"
    assert after_inval["ui"]["status"] == "invalidated"

    # Re-run integration with aligned contract -> passes!
    good_integration = project_integration.run_project_integration(
        project_id="proj-orders",
        components=components,
        api_endpoints=[{"method": "GET", "path": "/orders/1", "response_fields": {"orderTotal": "number"}}],
        ui_consumers=[{"component_id": "ui", "method": "GET", "path": "/orders/1", "expected_response_fields": {"orderTotal": "number"}}],
        migration_check=lambda root: {"passed": (root / "api" / "orders.py").is_file(), "checked_records": 5},
        e2e_check=lambda root: {"passed": (root / "ui" / "orders.ts").is_file(), "scenarios": 2},
        workspace_root=tmp_path,
    )
    assert good_integration["integration_passed"] is True
    assert good_integration["project_accepted_ready"] is True

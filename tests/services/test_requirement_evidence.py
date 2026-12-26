"""Only executed, revision-specific assertions can satisfy an acceptance criterion."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from orchestrator import equivalence_execution
from orchestrator.contract_oracle import validate_vectors
from orchestrator.expanded_roles import (
    compute_artifact_digest,
    run_independent_requirement_validation,
    run_postbuild_verification_roles,
)
from orchestrator.mission_flow_v2.build_sliced_codegen import _assemble_final_sliced_output
from orchestrator.mission_flow_v2.delivery_artifacts import _run_contract_equivalence
from orchestrator.mission_flow_v2.phases_delivery import _refresh_validation_after_recheck

CRITERION = "Sort invoices by amount in ascending order"
OUTPUT = {"filename": "sort.py", "generated_code": "def sort_invoices_by_amount(invoices):\n    return sorted(invoices)"}
DIGEST = compute_artifact_digest(OUTPUT)
QC = {"artifact_digest": DIGEST, "verdict": "PASS", "passed": True, "verified_scope_detail": "tests"}


def _report(*outcomes):
    return {
        "mission_id": "review",
        "verification_basis": "contract_oracle",
        "status": "failed" if "failed" in outcomes else "passed",
        "artifact_digest": DIGEST,
        "equivalence_vectors_total": len(outcomes),
        "vector_results": [
            {"vector_id": f"cv-{n}", "criterion": CRITERION, "outcome": outcome}
            for n, outcome in enumerate(outcomes, start=1)
        ],
    }


def _validate(behavioural, qc=QC, output=OUTPUT):
    return run_independent_requirement_validation(
        mission_id="review",
        generated_output=output,
        feature_contract={"acceptance_criteria": [CRITERION]},
        runtime_qc_report=qc,
        behavioural_report=behavioural,
    )


@pytest.mark.parametrize("body", ["sorted(invoices)", "sorted(invoices, reverse=True)", "[]"])
def test_general_pass_cannot_verify_sort_order(body):
    output = {**OUTPUT, "generated_code": f"def sort_invoices_by_amount(invoices): return {body}"}
    result = _validate({}, {**QC, "artifact_digest": compute_artifact_digest(output)}, output)
    assert result["matrix"][0]["keyword_coverage"] >= 0.45
    assert result["verified_count"] == 0
    assert result["unverified_mandatory"] == [CRITERION]


@pytest.mark.parametrize("change", [
    {"artifact_digest": "other"}, {"mission_id": "other"}, {"verification_basis": "refined_ir"},
    {"equivalence_vectors_total": 2}, {"vector_results": [None]}, {"vector_results": [{}]},
    {"vector_results": [{"criterion": CRITERION.lower(), "outcome": "passed", "vector_id": "cv-1"}]},
])
def test_wrong_or_incomplete_evidence_never_verifies(change):
    assert _validate({**_report("passed"), **change})["verified_count"] == 0


@pytest.mark.parametrize("change", [
    {"artifact_digest": "stale"}, {"verdict": "DRY_RUN"}, {"dry_run": True}, {"skipped": True},
    {"external_deps_stubbed": True}, {"verified_scope_detail": "syntax_only"},
    {"verified_scope_detail": "started_only"}, {"passed": False},
    {"fallback_used": True}, {"source": "advisory"}, {"verified_scope_detail": "static_check"},
    {"qc_assessment": {"qc_verdict": "FAIL"}}, {"qc_assessment": {"qc_verdict": "ADVISORY"}},
])
def test_stale_or_advisory_runtime_result_never_verifies(change):
    assert _validate(_report("passed"), {**QC, **change})["verified_count"] == 0


def test_every_vector_must_pass_and_unrelated_requirements_remain_open():
    assert _validate(_report("passed", "skipped"))["verdict"] == "WARN"
    assert _validate(_report("passed", "failed"))["verdict"] == "FAIL"
    full_text = "A" * 300 + "Z"
    result = run_independent_requirement_validation(
        mission_id="review", generated_output=OUTPUT,
        feature_contract={"acceptance_criteria": [CRITERION], "functional_requirements": [CRITERION, full_text]},
        mission_contract={"functional_requirements": ["Preserve invoice numbers"]},
        runtime_qc_report=QC, behavioural_report=_report("passed", "passed"),
    )
    assert result["verified_count"] == 1
    assert result["unverified_mandatory"] == [full_text, "Preserve invoice numbers"]
    assert result["matrix"][0]["evidence_sources"] == ["assertion:cv-1", "assertion:cv-2"]
    assert result["matrix"][1]["requirement"] == full_text


@pytest.mark.asyncio
async def test_contract_runner_evidence_reaches_postbuild_and_refreshes_after_repair(monkeypatch):
    vectors, rejected = validate_vectors(
        [{"kind": "call", "function": "sort_invoices_by_amount", "args": [[5, 1]],
          "expected": [1, 5], "criterion_index": 0}],
        interface={"supports_call_vectors": True,
                   "callable_functions": [{"name": "sort_invoices_by_amount", "params": ["invoices"]}]},
        criteria=[CRITERION],
    )
    assert not rejected
    metadata = {
        "feature_contract": {"acceptance_criteria": [CRITERION]},
        "runtime_qc_report": QC, "generated_output": OUTPUT,
        "contract_equivalence_vectors": {"vectors": vectors, "criteria_total": 1, "source": "llm"},
    }
    monkeypatch.setattr(equivalence_execution, "check_docker_available", AsyncMock(return_value=True))
    sandbox = AsyncMock(return_value=SimpleNamespace(
        stdout='__EQV__{"status":"ok","result":[1,5]}', stderr="", timed_out=False,
        exit_code=0, infrastructure_error=None,
    ))
    monkeypatch.setattr(equivalence_execution, "run_in_sandbox", sandbox)
    mission = SimpleNamespace(mission_id="review", requested_target_language="python")
    report = await _run_contract_equivalence(mission, metadata, SimpleNamespace())
    sandbox.assert_awaited_once()
    assert report["artifact_digest"] == DIGEST
    metadata["equivalence_report"] = {"behavioural": report}
    key = "AGENT-60-VALIDATOR"
    post = run_postbuild_verification_roles(
        mission_id="review", role_plan={"selected_roles": [key]}, generated_output=OUTPUT, metadata=metadata
    )
    assert post[key]["verdict"] == "PASS"
    assert post[key]["matrix"][0]["evidence_sources"] == ["assertion:cv-1"]
    metadata.update(postbuild_specialty_reports=post, requirement_validation_report=post[key])
    metadata["generated_output"] = {**OUTPUT, "generated_code": "def sort_invoices_by_amount(x): return []"}
    assert not _refresh_validation_after_recheck("review", metadata, SimpleNamespace())
    assert post[key]["stale_evidence_invalidated"]
    assert post[key]["verified_count"] == 0
    assert metadata["requirement_validation_report"] == post[key]


@pytest.mark.asyncio
async def test_path_only_sliced_outputs_track_contents_and_inline_edits():
    async def assemble(body):
        state = SimpleNamespace(
            last_slice_output={}, target_lang="python", specialist_agent_id="AGENT-14-PYTHON",
            all_slice_files={"main.py": "import util", "util.py": body},
        )
        return await _assemble_final_sliced_output(state, bound_ws=None, greenfield=True, slice_outcome={})

    before = await assemble("answer = 42")
    after = await assemble("answer = 0")
    assert before["files"] == after["files"]
    assert compute_artifact_digest(before) != compute_artifact_digest(after)
    after["files"][0]["content"] = "import util"
    original = compute_artifact_digest(after)
    after["files"][0]["content"] = "pass"
    assert compute_artifact_digest(after) != original
    assert compute_artifact_digest(after) == compute_artifact_digest({**after, "files": after["files"][::-1]})

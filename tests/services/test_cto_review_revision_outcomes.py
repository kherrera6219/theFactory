"""CTO review revisions: LLM context, rejected revisions, deletions, no-ops, and equivalence."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from orchestrator import cto_review_repair as review
from orchestrator import llm_cost_ledger, storage, storage_epics, workspace_binding_api
from orchestrator import mission_flow_v2 as mf2
from orchestrator.auth import AuthContext
from orchestrator.llm_delegation import config as llm_config
from orchestrator.mission_attention import is_completion_blocked
from orchestrator.models import MissionRecord, MissionState, MissionType
from orchestrator.routes import missions_review
from orchestrator.routes._deps import MUTATION_AUTH
from orchestrator.workspace import MissionWorkspace

MID = "m-outcome"
BASE = "def add(a, b):\n    return a + b\n"
EDITED = "def add(a, b):\n    return a + b + 1\n"
COMMENT = {"file_path": "src/calc.py", "instruction": "Drop the off-by-one."}
REVERT_CALC = {"file_path": "src/calc.py", "hunk_id": "hunk-1"}


class Harness:
    def __init__(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        self.monkeypatch = monkeypatch
        self.settings = SimpleNamespace(
            workspace_root=str(tmp_path / "ws"),
            delivery_dir=str(tmp_path / "out"),
            rqca_agent_enabled=True,
        )
        self.ws = MissionWorkspace.create_from_files(
            {"src/calc.py": BASE, "pkg/__init__.py": ""}, display_name=MID, settings=self.settings
        )
        self.ws.branch(MID)
        self.ws.write_files({"src/calc.py": EDITED, "src/extra.py": "EXTRA = 1\n"}, "edit")
        self.artifact = {
            "artifact_id": "a1",
            "artifact_type": "generated_code",
            "digest_sha256": "1111222233334444",
        }
        self.mission = MissionRecord(
            mission_id=MID,
            prompt="adder",
            requested_target_language="python",
            mission_type=MissionType.build_new,
            state=MissionState.complete,
            created_at=datetime.now(UTC),
            metadata={
                "workspace": {
                    "workspace_id": self.ws.workspace_id,
                    "base_commit": self.ws.base_commit,
                    "branch": self.ws.branch_name,
                },
                "generated_output": {
                    "language": "python",
                    "filename": "src/calc.py",
                    "generated_code": EDITED,
                },
            },
        )
        self.saved: list[dict[str, Any]] = []
        self.batches: list[dict[str, Any]] = []
        self.model = AsyncMock(return_value={"generated_code": BASE})
        monkeypatch.setattr(storage, "fetch_mission", lambda *_a: self.mission)
        monkeypatch.setattr(storage, "list_build_artifacts", lambda *_a: [self.artifact])
        monkeypatch.setattr(storage, "update_mission_metadata", self._save)
        monkeypatch.setattr(
            storage_epics, "insert_mission_review_batch", lambda _s, **kw: self.batches.append(kw)
        )
        monkeypatch.setattr(
            review.build_artifact_support, "mission_requires_build_artifact", lambda _m: False
        )
        monkeypatch.setattr(mf2, "generate_code_from_contract", self.model)
        self.qc("PASS")

    def _save(self, _settings: Any, _mid: str, metadata: dict[str, Any]) -> MissionRecord:
        self.saved.append(metadata)
        self.mission.metadata = metadata
        return self.mission

    def qc(self, verdict: str) -> None:
        self.monkeypatch.setattr(
            review, "run_runtime_qc", AsyncMock(return_value={"verdict": verdict})
        )

    async def apply(self, **kwargs: Any) -> dict[str, Any]:
        return await review.apply_cto_review_batch(
            app=kwargs.pop("app", None),
            settings=self.settings,
            mission_id=MID,
            base_revision_fingerprint=review.compute_mission_revision_fingerprint(
                MID, self.artifact
            ),
            **kwargs,
        )

    def run(self, **kwargs: Any) -> dict[str, Any]:
        return asyncio.run(self.apply(**kwargs))

    def paths(self) -> set[str]:
        return {entry["path"] for entry in self.ws.list_files()}


@pytest.fixture
def harness(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Harness]:
    monkeypatch.setenv("WORKSPACE_ROOT", str(tmp_path / "ws"))
    monkeypatch.setenv("SANDBOX_WORKSPACE_ROOT", str(tmp_path / "ws"))
    yield Harness(tmp_path, monkeypatch)
    llm_config.clear_mission_terminal(MID)
    llm_cost_ledger.clear_mission_spend_policy(MID)


# H3 -------------------------------------------------------------------------


def test_model_call_runs_with_mission_context_and_closes_it_again(harness: Harness) -> None:
    harness.mission.metadata.update({"spend_cap_usd": 5, "data_classification": "TIER_3_REGULATED"})
    llm_config.mark_mission_terminal(MID)
    seen: dict[str, Any] = {}

    async def model(**_kw: Any) -> dict[str, Any]:
        seen.update(
            mission=llm_config.current_mission_id.get(),
            settings=llm_config.current_settings.get(),
            vault=llm_config.current_vault_secrets.get(),
            tier=llm_config.current_data_classification.get(),
            capped=llm_cost_ledger.has_mission_spend_policy(MID),
            aborted=llm_config.is_mission_terminal(MID),
        )
        return {"generated_code": BASE}

    harness.model.side_effect = model
    harness.run(comments=[COMMENT], vault={"gemini_api_key": "k-test", "openai_api_key": ""})
    assert seen == {
        "mission": MID,
        "settings": harness.settings,
        "vault": {"gemini_api_key": "k-test"},
        "tier": "TIER_3_REGULATED",
        "capped": True,
        "aborted": False,
    }
    assert llm_config.is_mission_terminal(MID)
    assert not llm_cost_ledger.has_mission_spend_policy(MID)
    assert "k-test" not in str(harness.saved) + str(harness.batches)


def test_route_forwards_the_vault_and_never_echoes_it(monkeypatch: pytest.MonkeyPatch) -> None:
    import orchestrator.main as orch_main

    monkeypatch.setattr(orch_main, "_ensure_db_ready", AsyncMock())
    monkeypatch.setattr(
        orch_main, "_fetch_existing_mission", AsyncMock(return_value=SimpleNamespace(metadata={}))
    )
    apply = AsyncMock(side_effect=review.ReviewNotAppliedError("nothing was changed"))
    monkeypatch.setattr(missions_review, "apply_cto_review_batch", apply)
    app = orch_main.app
    monkeypatch.setitem(
        app.dependency_overrides,
        MUTATION_AUTH,
        lambda: AuthContext(api_key="k", roles={"mutate"}, operator_id="op"),
    )
    monkeypatch.setattr(app.state, "settings", SimpleNamespace(), raising=False)
    client = TestClient(app)
    body = {
        "base_revision_fingerprint": "fp-1234",
        "comments": [COMMENT],
        "vault": {"gemini_api_key": "zz-secret-zz"},
    }
    ok = client.post(f"/missions/{MID}/apply-review-comments", json=body)
    assert (ok.status_code, "nothing was changed" in ok.text) == (409, True)
    assert apply.await_args is not None
    assert apply.await_args.kwargs["vault"] == {"gemini_api_key": "zz-secret-zz"}

    del body["base_revision_fingerprint"]
    invalid = client.post(f"/missions/{MID}/apply-review-comments", json=body)
    assert invalid.status_code == 422
    assert "zz-secret-zz" not in ok.text + invalid.text


# H4 -------------------------------------------------------------------------


@pytest.mark.parametrize("verdict", ["PASS", "FAIL"])
def test_review_keeps_a_parked_mission_blocked(harness: Harness, verdict: str) -> None:
    harness.mission.state = MissionState.verified
    harness.mission.metadata["last_chain_event_type"] = "MISSION_COMPLETION_BLOCKED"
    harness.qc(verdict)
    result = harness.run(comments=[COMMENT])
    metadata = result["mission"].metadata
    assert result["report"]["qc_verdict"] == verdict
    assert is_completion_blocked(MissionState.verified, metadata)
    assert metadata["chain_trace"][-1]["event_type"] == "MISSION_CTO_REVIEW_APPLIED"


# H5 -------------------------------------------------------------------------


def _fail_qc(h: Harness) -> None:
    h.qc("FAIL")


def _regress(h: Harness) -> None:
    h.monkeypatch.setattr(
        review, "_evaluate_workspace_preservation", AsyncMock(return_value={"verdict": "REGRESSED"})
    )


def _block_security(h: Harness) -> None:
    h.monkeypatch.setattr(
        review, "build_security_compliance_report", lambda **_kw: {"blocking": True}
    )


@pytest.mark.parametrize("break_it", [_fail_qc, _regress, _block_security])
def test_failed_revision_never_replaces_delivered_code(
    harness: Harness, break_it: Callable[[Harness], None]
) -> None:
    break_it(harness)
    head = harness.ws.current_head()
    with pytest.raises(review.ReviewNotAppliedError, match="delivered code is unchanged"):
        harness.run(comments=[COMMENT])
    assert harness.ws.current_head() == head
    assert harness.ws.read_file("src/calc.py") == EDITED
    assert harness.saved == []
    assert [b["status"] for b in harness.batches] == ["failed"]


# H6 -------------------------------------------------------------------------


def test_reverting_an_added_file_deletes_it_and_keeps_empty_files(harness: Harness) -> None:
    delivered = Path(harness.settings.delivery_dir) / MID / "src" / "extra.py"
    delivered.parent.mkdir(parents=True)
    delivered.write_text("EXTRA = 1\n", encoding="utf-8")
    harness.monkeypatch.setattr(
        review.build_artifact_support, "mission_requires_build_artifact", lambda _m: True
    )
    harness.monkeypatch.setattr(
        review, "_ensure_verified_build_artifact", AsyncMock(return_value=harness.mission)
    )
    result = harness.run(hunk_reverts=[{"file_path": "src/extra.py", "hunk_id": "hunk-1"}])
    assert harness.paths() == {"src/calc.py", "pkg/__init__.py"}
    bundle = {f["path"] for f in result["mission"].metadata["generated_output"]["files"]}
    assert "src/extra.py" not in bundle
    assert harness.ws.read_file("src/calc.py") == EDITED
    assert not delivered.exists()


def test_reverting_to_an_empty_baseline_empties_the_file(harness: Harness) -> None:
    harness.ws.write_files({"pkg/__init__.py": "X = 1\n"}, "fill")
    harness.run(hunk_reverts=[{"file_path": "pkg/__init__.py", "hunk_id": "hunk-1"}])
    assert "pkg/__init__.py" in harness.paths()
    assert harness.ws.read_file("pkg/__init__.py") == ""


# H7 -------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("reply", "reason"),
    [
        ({"generated_code": "", "source": "fallback"}, "returned no revision"),
        ({"generated_code": EDITED}, "made no change"),
    ],
)
def test_review_without_a_change_is_not_reported_as_applied(
    harness: Harness, reply: dict[str, Any], reason: str
) -> None:
    harness.model.return_value = reply
    with pytest.raises(review.ReviewNotAppliedError, match=reason):
        harness.run(comments=[COMMENT])
    # A revert in the same batch must not be applied without the requested fix.
    with pytest.raises(review.ReviewNotAppliedError):
        harness.run(
            comments=[COMMENT], hunk_reverts=[{"file_path": "src/extra.py", "hunk_id": "hunk-1"}]
        )
    assert harness.saved == []
    assert harness.ws.read_file("src/calc.py") == EDITED


def test_unknown_hunk_is_rejected(harness: Harness) -> None:
    with pytest.raises(review.ReviewNotAppliedError, match="could be reverted"):
        harness.run(hunk_reverts=[{"file_path": "src/calc.py", "hunk_id": "hunk-99"}])


# H8 -------------------------------------------------------------------------


def test_second_review_is_refused_while_one_is_running(harness: Harness) -> None:
    async def scenario() -> None:
        started, finish = asyncio.Event(), asyncio.Event()

        async def slow(**_kw: Any) -> dict[str, Any]:
            started.set()
            await finish.wait()
            return {"generated_code": BASE}

        harness.model.side_effect = slow
        first = asyncio.create_task(harness.apply(comments=[COMMENT]))
        await started.wait()
        with pytest.raises(review.RevisionConflictError, match="already running"):
            await harness.apply(comments=[COMMENT])
        finish.set()
        await first

    asyncio.run(scenario())
    assert harness.model.await_count == 1


# H2 -------------------------------------------------------------------------


def test_equivalence_is_rechecked_for_the_revised_code(harness: Harness) -> None:
    harness.mission.metadata["equivalence_report"] = {"status": "passed", "stale": True}
    harness.run(hunk_reverts=[REVERT_CALC])
    report = harness.saved[-1]["equivalence_report"]
    assert "stale" not in report
    assert report["mission_id"] == MID
    assert report["checks"]


@pytest.mark.parametrize(
    ("report", "detail"), [(None, "missing"), ({"blocking": True}, "Equivalence")]
)
def test_push_gate_needs_current_equivalence(report: Any, detail: str) -> None:
    mission: Any = SimpleNamespace(mission_id=MID, state=MissionState.complete)
    metadata: dict[str, Any] = {
        "generated_output": {"generated_code": BASE},
        "security_compliance_report": {"blocking": False},
        "equivalence_report": {"blocking": False},
    }
    workspace_binding_api._assert_mission_verified_for_push(mission, metadata)
    metadata["equivalence_report"] = report
    with pytest.raises(HTTPException) as exc:
        workspace_binding_api._assert_mission_verified_for_push(mission, metadata)
    assert exc.value.status_code == 409
    assert detail in str(exc.value.detail)

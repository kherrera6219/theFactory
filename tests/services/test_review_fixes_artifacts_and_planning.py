"""Regression tests for artifact text loading and project playbooks in planning."""

from __future__ import annotations

import hashlib
from types import SimpleNamespace
from typing import Any

import pytest
from orchestrator import (
    artifact_content,
    knowledge_pack_planning,
    llm_delegation,
    local_artifact_store,
    object_store,
    storage,
)
from orchestrator.artifact_content import ArtifactContentUnavailable
from orchestrator.routes import missions_actions

TEXT = "print('hi')\n"
SHA = hashlib.sha256(TEXT.encode()).hexdigest()
STORED = {"artifact_id": "a", "artifact_type": "generated_code", "storage_ref": "k"}


def test_text_is_read_from_wherever_the_record_says(monkeypatch: pytest.MonkeyPatch) -> None:
    load = artifact_content.load_build_artifact_text
    monkeypatch.setattr(object_store, "get_object", lambda *_a: TEXT.encode())
    monkeypatch.setattr(
        local_artifact_store, "get_local_object", lambda *_a, **_k: (TEXT.encode(), {})
    )
    assert load(None, {"artifact_text": "inline"}) == "inline"
    assert load(None, {**STORED, "storage_backend": "s3", "digest_sha256": SHA}) == TEXT
    assert load(None, {**STORED, "storage_backend": "local_fs"}) == TEXT


def test_missing_or_damaged_text_is_an_error_not_an_empty_file(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def broken(*_a: Any, **_k: Any) -> Any:
        raise OSError("down")

    load = artifact_content.load_build_artifact_text
    with pytest.raises(ArtifactContentUnavailable, match="no stored text"):
        load(None, dict(STORED))
    monkeypatch.setattr(object_store, "get_object", lambda *_a: b"tampered")
    with pytest.raises(ArtifactContentUnavailable, match="integrity"):
        load(None, {**STORED, "storage_backend": "s3", "digest_sha256": SHA})
    monkeypatch.setattr(object_store, "get_object", broken)
    monkeypatch.setattr(local_artifact_store, "get_local_object", broken)
    for backend in ("s3", "local_fs"):
        with pytest.raises(ArtifactContentUnavailable, match="could not be read"):
            load(None, {**STORED, "storage_backend": backend})


def test_listing_fills_in_the_primary_artifact_only(monkeypatch: pytest.MonkeyPatch) -> None:
    report = {"artifact_id": "r", "artifact_type": "report"}
    monkeypatch.setattr(storage, "list_build_artifacts", lambda *_a: [report, STORED])
    monkeypatch.setattr(storage, "get_build_artifact", lambda *_a: {**STORED, "artifact_text": TEXT})
    records = artifact_content.list_artifacts_with_primary_text(None, "m", 5)
    assert records[1]["artifact_text"] == TEXT and "artifact_text" not in records[0]
    monkeypatch.setattr(storage, "get_build_artifact", lambda *_a: None)
    assert artifact_content.list_artifacts_with_primary_text(None, "m", 5) == [report, STORED]
    assert artifact_content.select_primary_artifact([]) is None


@pytest.mark.asyncio
async def test_diff_uses_the_stored_code_when_the_mission_record_has_none(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    records = [{**STORED, "artifact_text": TEXT, "file_path": "app.py"}]
    monkeypatch.setattr(missions_actions, "list_artifacts_with_primary_text", lambda *_a: records)
    find = missions_actions._generated_output_with_code
    found = await find(None, "m", {"generated_output": {"language": "python"}})
    assert found == {"language": "python", "code": TEXT, "filename": "app.py"}
    kept = {"generated_code": "x"}
    assert await find(None, "m", {"generated_output": kept}) == kept


@pytest.mark.asyncio
async def test_planning_looks_up_the_projects_own_playbooks(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[tuple[Any, Any]] = []

    def assemble(**kwargs: Any) -> dict[str, Any]:
        seen.append((kwargs.get("project_id"), kwargs.get("tenant_id")))
        raise LookupError("stop before any model call")

    monkeypatch.setattr(knowledge_pack_planning, "assemble_planning_knowledge_context", assemble)
    context = {"prompt": "p", "project_id": "proj", "tenant_id": "t1"}
    calls = (
        lambda: llm_delegation.generate_pm_feature_contract(
            prompt="p", mission_type="BUILD_NEW", depth_mode="standard", output_mode="code",
            requested_target_language="python", project_id="proj", tenant_id="t1",
        ),
        lambda: llm_delegation.generate_ceo_delegation(
            mission_context=context, requested_target_language="python"
        ),
    )
    for call in calls:
        with pytest.raises(LookupError):
            await call()
    assert seen == [("proj", "t1")] * 2


def test_project_playbooks_are_found_for_the_right_owner(monkeypatch: pytest.MonkeyPatch) -> None:
    asked: list[tuple[str, str]] = []

    def query(_svc: Any, *, scope: str, owner: str, **_k: Any) -> Any:
        asked.append((scope, owner))
        return SimpleNamespace(hits=[])

    monkeypatch.setattr(knowledge_pack_planning, "_query_planning_packs", query)
    monkeypatch.setattr(
        knowledge_pack_planning, "_resolve_planning_snapshot", lambda *_a, **_k: (None, {})
    )
    monkeypatch.setattr(knowledge_pack_planning, "_usable_hits", lambda _r: [])
    knowledge_pack_planning.assemble_planning_knowledge_context(
        query="q", provider="gemini", model="gemini-4-neon", project_id="proj", tenant_id="t1",
        service=object(),  # type: ignore[arg-type]
    )
    assert [scope for scope, _ in asked] == ["organization", "project"]
    assert "proj" in asked[1][1]

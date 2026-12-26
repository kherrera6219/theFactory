"""Phase 4 verification: returning projects (F05 decisions, F06 change-order diff, F10 version restore)."""

from __future__ import annotations

import contextlib
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "services" / "orchestrator"))

from orchestrator import (  # noqa: E402
    migrations,
    project_bus,
    sliced_execution,
    sow_store,
    storage_projects,
    workspace,
)


class _InMemoryProjectsDB:
    """Minimal in-memory store backing project_decisions and project_accepted_versions SQL."""

    def __init__(self) -> None:
        self.projects: set[str] = set()
        self.decisions: dict[str, dict[str, object]] = {}
        self.versions: dict[str, dict[str, object]] = {}

    @contextlib.contextmanager
    def connection(self):
        db = self

        class _Cursor:
            def __init__(self) -> None:
                self._rows: list[tuple[object, ...]] = []
                self.rowcount = 0

            def execute(self, sql: str, params: tuple[object, ...] | None = None) -> None:
                q = " ".join(sql.split())
                p = params or ()
                self._rows = []
                self.rowcount = 0

                if q.startswith("INSERT INTO projects"):
                    db.projects.add(str(p[0]))
                elif "SELECT decision_id FROM project_decisions WHERE project_id = %s AND decision_key = %s" in q:
                    pid, key = str(p[0]), str(p[1])
                    matches = [
                        (d["decision_id"],)
                        for d in db.decisions.values()
                        if d["project_id"] == pid
                        and d["decision_key"] == key
                        and d["status"] in {"approved", "pinned"}
                    ]
                    self._rows = matches[:1]
                elif "UPDATE project_decisions SET status = 'superseded'" in q:
                    pid, key, skip_id = str(p[0]), str(p[1]), str(p[2])
                    for d in db.decisions.values():
                        if (
                            d["project_id"] == pid
                            and d["decision_key"] == key
                            and d["status"] in {"approved", "pinned"}
                            and d["decision_id"] != skip_id
                        ):
                            d["status"] = "superseded"
                            d["updated_at"] = datetime.now(UTC)
                            self.rowcount += 1
                elif q.startswith("INSERT INTO project_decisions"):
                    pid_val = str(p[1])
                    if pid_val not in db.projects:
                        raise RuntimeError(f"project_decisions_project_id_fkey: missing {pid_val}")
                    now = datetime.now(UTC)
                    did = str(p[0])
                    rec = {
                        "decision_id": did,
                        "project_id": str(p[1]),
                        "decision_key": str(p[2]),
                        "title": str(p[3]),
                        "value": str(p[4]),
                        "rationale": p[5],
                        "source": str(p[6]),
                        "owner": str(p[7]),
                        "effective_revision": p[8],
                        "status": str(p[9]),
                        "supersedes_decision_id": p[10],
                        "metadata": json.loads(str(p[11])),
                        "created_at": now,
                        "updated_at": now,
                    }
                    db.decisions[did] = rec
                    self._rows = [self._decision_tuple(rec)]
                elif "FROM project_decisions WHERE project_id = %s AND status = ANY(%s)" in q:
                    pid = str(p[0])
                    allowed = set(p[1])  # type: ignore[arg-type]
                    limit = int(p[2])
                    matched = [
                        d
                        for d in db.decisions.values()
                        if d["project_id"] == pid and d["status"] in allowed
                    ]
                    matched.sort(key=lambda d: (d["status"] == "pinned", d["updated_at"]), reverse=True)
                    self._rows = [self._decision_tuple(d) for d in matched[:limit]]
                elif "FROM project_decisions WHERE project_id = %s AND decision_id = %s" in q:
                    pid, did = str(p[0]), str(p[1])
                    d = db.decisions.get(did)
                    if d and d["project_id"] == pid:
                        self._rows = [self._decision_tuple(d)]
                elif q.startswith("UPDATE project_decisions SET status = %s"):
                    status, title, value, rationale, eff_rev, owner, pid, did = p
                    d = db.decisions.get(str(did))
                    if d and d["project_id"] == str(pid):
                        d["status"] = str(status)
                        if title is not None:
                            d["title"] = str(title)
                        if value is not None:
                            d["value"] = str(value)
                        if rationale is not None:
                            d["rationale"] = rationale
                        if eff_rev is not None:
                            d["effective_revision"] = eff_rev
                        if owner is not None:
                            d["owner"] = str(owner)
                        d["updated_at"] = datetime.now(UTC)
                        self._rows = [self._decision_tuple(d)]
                elif "UPDATE project_accepted_versions SET is_current = FALSE" in q:
                    pid = str(p[0])
                    for v in db.versions.values():
                        if v["project_id"] == pid and v["is_current"]:
                            v["is_current"] = False
                elif q.startswith("INSERT INTO project_accepted_versions"):
                    pid_val = str(p[1])
                    if pid_val not in db.projects:
                        raise RuntimeError(f"project_accepted_versions_project_id_fkey: missing {pid_val}")
                    vid = str(p[0])
                    rec = {
                        "version_id": vid,
                        "project_id": str(p[1]),
                        "mission_id": str(p[2]),
                        "workspace_id": p[3],
                        "git_commit": p[4],
                        "bundle_digest": p[5],
                        "sow_digest": p[6],
                        "is_current": bool(p[7]),
                        "code_plan": json.loads(str(p[8])),
                        "data_plan": json.loads(str(p[9])),
                        "external_effects": json.loads(str(p[10])),
                        "metadata": json.loads(str(p[11])),
                        "accepted_by": str(p[12]),
                        "accepted_at": datetime.now(UTC),
                    }
                    db.versions[vid] = rec
                    self._rows = [self._version_tuple(rec)]
                elif "FROM project_accepted_versions WHERE project_id = %s AND version_id = %s" in q:
                    pid, vid = str(p[0]), str(p[1])
                    v = db.versions.get(vid)
                    if v and v["project_id"] == pid:
                        self._rows = [self._version_tuple(v)]
                elif "FROM project_accepted_versions WHERE project_id = %s AND is_current = TRUE" in q:
                    pid = str(p[0])
                    self._rows = [
                        (v["version_id"],)
                        for v in db.versions.values()
                        if v["project_id"] == pid and v["is_current"]
                    ]
                elif "FROM project_accepted_versions WHERE project_id = %s" in q:
                    pid, limit = str(p[0]), int(p[1])
                    matched = [v for v in db.versions.values() if v["project_id"] == pid]
                    matched.sort(key=lambda v: (bool(v["is_current"]), v["accepted_at"]), reverse=True)
                    self._rows = [self._version_tuple(v) for v in matched[:limit]]

            def fetchone(self):
                return self._rows[0] if self._rows else None

            def fetchall(self):
                return list(self._rows)

            def _decision_tuple(self, d: dict[str, object]) -> tuple[object, ...]:
                return (
                    d["decision_id"],
                    d["project_id"],
                    d["decision_key"],
                    d["title"],
                    d["value"],
                    d["rationale"],
                    d["source"],
                    d["owner"],
                    d["effective_revision"],
                    d["status"],
                    d["supersedes_decision_id"],
                    d["metadata"],
                    d["created_at"],
                    d["updated_at"],
                )

            def _version_tuple(self, v: dict[str, object]) -> tuple[object, ...]:
                return (
                    v["version_id"],
                    v["project_id"],
                    v["mission_id"],
                    v["workspace_id"],
                    v["git_commit"],
                    v["bundle_digest"],
                    v["sow_digest"],
                    v["is_current"],
                    v["code_plan"],
                    v["data_plan"],
                    v["external_effects"],
                    v["metadata"],
                    v["accepted_by"],
                    v["accepted_at"],
                )

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

        class _Conn:
            def cursor(self):
                return _Cursor()

            @contextlib.contextmanager
            def transaction(self):
                yield

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

        yield _Conn()


def test_v012_migration_discovers_cleanly() -> None:
    scripts = migrations._load_migrations(migrations._migration_dir())
    names = [s.name for s in scripts]
    assert "V012_project_decisions_and_versions.sql" in names
    versions = [s.version for s in scripts]
    assert "012" in versions
    assert "015" in versions
    assert versions == sorted(versions)


def test_phase4_exit_flow_decisions_isolation_conflicts_forget_and_versions(
    tmp_path: Path, monkeypatch
) -> None:
    """Covers F05, F06, F10 end-to-end exit criteria with real Git workspaces."""
    db = _InMemoryProjectsDB()
    monkeypatch.setattr(storage_projects, "get_connection", db.connection)
    settings = SimpleNamespace(workspace_root=str(tmp_path))

    # 1. Project A creates workspace v1, pins Java 8, and accepts feature 1 (v1 current).
    ws_a = workspace.MissionWorkspace.create_from_files(
        {"src/Main.java": "public class Main { public static int v() { return 1; } }\n"},
        workspace_id="ws-proj-a",
        root=tmp_path,
        settings=settings,
    )
    commit_v1 = ws_a.write_files(
        {"src/Main.java": "public class Main { public static int v() { return 10; } }\n"},
        message="feature 1 accepted",
    )
    snap_v1 = sliced_execution.build_accepted_version_snapshot(
        project_id="project-a",
        mission_id="mission-a1",
        ws=ws_a,
        git_commit=commit_v1,
        promote_current=True,
        review_passed=True,
    )
    ver_v1 = storage_projects.record_accepted_version(
        settings,
        project_id="project-a",
        mission_id="mission-a1",
        workspace_id=ws_a.workspace_id,
        git_commit=commit_v1,
        promote_current=snap_v1["promote_current"],
        code_plan=snap_v1["code_plan"],
        data_plan=snap_v1["data_plan"],
        external_effects=snap_v1["external_effects"],
    )
    assert ver_v1["is_current"] is True

    pinned_java = storage_projects.upsert_project_decision(
        settings,
        project_id="project-a",
        decision_key="java",
        title="Target JDK",
        value="8",
        source="owner",
        owner="operator",
        effective_revision=commit_v1,
        status="pinned",
        supersede_active=True,
    )
    storage_projects.upsert_project_decision(
        settings,
        project_id="project-a",
        decision_key="cache_hint",
        title="Suggested Cache",
        value="in_memory",
        source="pm_suggestion",
        owner="AGENT-01-PM",
        status="suggested",
    )

    # 2. Simulate restart: reload Project A authoritative decisions vs Project B isolation.
    ctx_a = project_bus.build_project_decisions_context(settings, "project-a")
    assert [d["decision_key"] for d in ctx_a["active_decisions"]] == ["java"]
    assert [d["decision_key"] for d in ctx_a["pending_suggestions"]] == ["cache_hint"]
    assert ctx_a["current_accepted_version"]["version_id"] == ver_v1["version_id"]

    ctx_b = project_bus.build_project_decisions_context(settings, "project-b")
    assert ctx_b["active_decisions"] == []
    assert ctx_b["pending_suggestions"] == []
    assert ctx_b["current_accepted_version"] is None

    # 3. Feature 2 change order: detect Java 17 conflict, stale base refusal, uncertainty marker.
    base_contract = {
        "title": "Orders API v1",
        "deliverables": ["src/Main.java"],
        "acceptance_criteria": ["Preserve order endpoint", "Emit JSON totals"],
        "cost_estimate": {"pricing_known": True, "likely_usd": 0.4},
    }
    proposed_contract = {
        "title": "Orders API v2 + Java 17",
        "deliverables": ["src/Main.java", "src/Export.java"],
        "acceptance_criteria": ["Preserve order endpoint", "Add CSV export"],
        "target_versions": {"java": "17"},
        "cost_estimate": {"pricing_known": True, "likely_usd": 0.75},
    }
    with pytest.raises(sow_store.StaleBaseError):
        sow_store.compute_change_order_diff(
            base_contract,
            proposed_contract,
            base_digest="outdated-digest",
        )

    diff = sow_store.compute_change_order_diff(
        base_contract,
        proposed_contract,
        base_digest=sow_store.sow_digest(base_contract),
        static_analysis_complete=False,
        impacted_files=["src/Main.java", "src/Export.java"],
        impacted_screens=["/orders"],
        active_decisions=ctx_a["active_decisions"],
    )
    assert diff["added_criteria"] == ["Add CSV export"]
    assert diff["removed_criteria"] == ["Emit JSON totals"]
    assert diff["retained_criteria"] == ["Preserve order endpoint"]
    assert diff["spend_delta_usd"] == pytest.approx(0.35)
    assert diff["impact_certainty"] == "uncertain"
    assert diff["decision_conflicts"] and diff["decision_conflicts"][0]["pinned_value"] == "8"

    # 4. Forgetting a decision removes it from future PM suggestions and active decisions.
    storage_projects.update_project_decision_status(
        settings,
        "project-a",
        str(pinned_java["decision_id"]),
        status="forgotten",
    )
    ctx_after_forget = project_bus.build_project_decisions_context(settings, "project-a")
    assert ctx_after_forget["active_decisions"] == []
    assert "java" not in {d["decision_key"] for d in ctx_after_forget["pending_suggestions"]}

    # 5. Feature 2 advances ws_a with an untested SQL migration; restore v1 to a new workspace.
    commit_v2 = ws_a.write_files(
        {
            "src/Main.java": "public class Main { public static int v() { return 20; } }\n",
            "migrations/002_add_col.sql": "ALTER TABLE orders ADD COLUMN note TEXT;\n",
        },
        message="feature 2 + schema",
    )
    restored_ws = workspace.MissionWorkspace.restore_version_to_new_workspace(
        ws_a,
        target_commit=commit_v1,
        new_workspace_id="ws-proj-a-restore-v1",
        root=tmp_path,
        settings=settings,
    )
    assert (restored_ws.workspace_dir / "src" / "Main.java").read_text(encoding="utf-8").strip().endswith(
        "return 10; } }"
    )
    assert not (restored_ws.workspace_dir / "migrations" / "002_add_col.sql").exists()
    assert ws_a.current_head() == commit_v2  # original workspace untouched
    assert project_bus.build_project_decisions_context(settings, "project-a")["current_accepted_version"][
        "version_id"
    ] == ver_v1["version_id"]

    # 6. Untested schema migration must never appear reversible.
    untested_plan = workspace.build_version_restore_plan(
        version_record=ver_v1,
        migration_files=["migrations/002_add_col.sql"],
        tested_recovery_migrations=[],
        external_effects=["webhook-registered"],
    )
    assert untested_plan["code_plan"]["reversible"] is True
    assert untested_plan["data_plan"]["reversible"] is False
    assert "not reversible" in untested_plan["data_plan"]["reason"].lower()
    assert untested_plan["external_effects_plan"]["reversible"] is False

    tested_plan = workspace.build_version_restore_plan(
        version_record=ver_v1,
        migration_files=["migrations/002_add_col.sql"],
        tested_recovery_migrations=["migrations/002_add_col.sql"],
    )
    assert tested_plan["data_plan"]["reversible"] is True

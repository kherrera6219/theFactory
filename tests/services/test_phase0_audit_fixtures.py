"""Phase 0 regression fixtures for Audit Findings 01 (P0) and 09 (P1)."""

from __future__ import annotations

import os
from pathlib import Path
from urllib.parse import quote

import pytest
from orchestrator.file_tree import normalize_codegen_files, parse_file_tree
from orchestrator.workspace import (
    WorkspaceSecurityError,
    _validate_git_source,
    url_to_path_compat,
)

from shared_runtime.pii_guard import redact_pii

ROOT = Path(__file__).resolve().parents[2]
JAVA_FIXTURE_ROOT = ROOT / "tests" / "benchmark" / "brownfield" / "maven_legacy_java8"


def _evaluate_java_external_ref_dedup(java_source: str) -> tuple[bool, list[str]]:
    """Independent contract evaluator for maven_legacy_java8 externalRef deduplication.

    Checks structural & behavioral invariants of the externalRef feature without
    requiring a host JVM inside unit-test environments:
    1. Entry exposes optional externalRef accessor/field cleanly.
    2. Deduplication logic tracks seen non-blank externalRef values cleanly.
    3. Legacy behavior (entries without externalRef) remains preserved.
    """
    reasons: list[str] = []
    has_ext_ref_field = "externalRef" in java_source and "getExternalRef" in java_source
    if not has_ext_ref_field:
        reasons.append("missing optional externalRef support on Entry")
    has_dedup_tracking = (
        ("Set<String>" in java_source or "HashSet" in java_source)
        and "externalRef" in java_source
        and ("contains(" in java_source or ".add(" in java_source)
    )
    if not has_dedup_tracking:
        reasons.append("missing repeated externalRef deduplication tracking")
    preserves_legacy = "Entry(String accountId, BigDecimal amount, String kind)" in java_source
    if not preserves_legacy:
        reasons.append("legacy 3-arg Entry constructor broken")
    return (len(reasons) == 0), reasons


def test_long_java_paths_survive_redact_pii_without_redacted_key_collision() -> None:
    """A01 P0 regression: long slash-separated repo paths must never become [REDACTED-KEY]."""
    prod_path = "src/main/java/com/example/legacy/LedgerCalc.java"
    test_path = "src/test/java/com/example/legacy/LedgerCalcTest.java"
    nested_path = "services/billing/src/main/java/com/example/legacy/VeryLongLedgerCalculationHelper.java"

    prompt = (
        f"## FILE {prod_path}\npublic class LedgerCalc {{}}\n\n"
        f"## FILE {test_path}\npublic class LedgerCalcTest {{}}\n\n"
        f"## FILE {nested_path}\n// secret=sk_live_placeholder_1234567890abcdef\n"
        f"// token: abcdef1234567890abcdef1234567890abcdef12\n"
    )
    redacted, _matches = redact_pii(prompt)

    assert prod_path in redacted
    assert test_path in redacted
    assert nested_path in redacted
    assert "[REDACTED-KEY].java" not in redacted
    # Genuine secrets in the same prompt must still be redacted.
    assert "sk_live_placeholder_1234567890abcdef" not in redacted
    assert "abcdef1234567890abcdef1234567890abcdef12" not in redacted
    assert "[REDACTED-CREDENTIAL]" in redacted or "[REDACTED-KEY]" in redacted


def test_file_tree_drops_redacted_placeholder_paths() -> None:
    """A01 defense-in-depth: placeholder paths cannot enter generated bundles."""
    bundle = (
        "## FILE [REDACTED-KEY].java\nclass Broken {}\n\n"
        "## FILE src/main/java/com/example/legacy/LedgerCalc.java\nclass LedgerCalc {}\n"
    )
    parsed = parse_file_tree(bundle)
    assert [f["path"] for f in parsed] == ["src/main/java/com/example/legacy/LedgerCalc.java"]

    normalized = normalize_codegen_files(
        [
            {"path": "[REDACTED-KEY].java", "content": "bad"},
            {"path": "src/test/java/com/example/legacy/LedgerCalcTest.java", "content": "good"},
        ]
    )
    assert [f["path"] for f in normalized] == [
        "src/test/java/com/example/legacy/LedgerCalcTest.java"
    ]


def test_phase0_java8_external_ref_controls_distinguish_noop_from_fixed_impl() -> None:
    """Phase 0.1 control: unmodified/blank-line Java fixture fails while valid dedup impl passes."""
    baseline_src = (
        JAVA_FIXTURE_ROOT / "src" / "main" / "java" / "com" / "example" / "legacy" / "LedgerCalc.java"
    ).read_text(encoding="utf-8")

    # Control 1: no-op / trailing-blank-line patch like c01d44a1
    noop_src = baseline_src + "\n"
    passed_noop, reasons_noop = _evaluate_java_external_ref_dedup(noop_src)
    assert passed_noop is False
    assert reasons_noop

    # Control 2: valid implementation preserving 3-arg constructor + deduplicating externalRef
    valid_src = (
        baseline_src
        .replace(
            "private final String kind;",
            "private final String kind;\n        private final String externalRef;",
        )
        .replace(
            "        public Entry(String accountId, BigDecimal amount, String kind) {\n",
            "        public Entry(String accountId, BigDecimal amount, String kind) {\n"
            "            this(accountId, amount, kind, null);\n"
            "        }\n"
            "        public Entry(String accountId, BigDecimal amount, String kind, String externalRef) {\n",
        )
        .replace(
            "public String getKind() {\n            return kind;\n        }",
            "public String getKind() {\n            return kind;\n        }\n"
            "        public String getExternalRef() { return externalRef; }\n",
        )
        .replace(
            "this.kind = kind;",
            "this.kind = kind;\n            this.externalRef = (externalRef == null || externalRef.trim().isEmpty()) ? null : externalRef.trim();",
        )
        .replace(
            "BigDecimal total = BigDecimal.ZERO;",
            "java.util.Set<String> seenRefs = new java.util.HashSet<String>();\n        BigDecimal total = BigDecimal.ZERO;",
        )
        .replace(
            "        for (Entry entry : entries) {",
            "        for (Entry entry : entries) {\n"
            "            if (entry.getExternalRef() != null && !seenRefs.add(entry.getExternalRef())) { continue; }",
        )
    )
    passed_valid, reasons_valid = _evaluate_java_external_ref_dedup(valid_src)
    assert passed_valid is True, reasons_valid


def test_file_uri_decoding_preserves_spaces_unicode_and_percent_on_local_repos(tmp_path: Path) -> None:
    """A09 regression: percent-encoded file:// URIs decode cleanly without losing containment."""
    spaced_dir = tmp_path / "Program Files" / "Repo #1 (50%) α"
    spaced_dir.mkdir(parents=True)
    # Use as_uri() on a folder with space and literal percent
    space_only = tmp_path / "My Project Folder"
    space_only.mkdir()
    uri = space_only.as_uri()
    resolved, is_local = _validate_git_source(uri)
    assert is_local is True
    assert Path(resolved) == space_only.resolve()

    encoded = f"/{tmp_path.drive}/Program%20Files/Repo%20%231%20(50%25)%20{quote('α')}" if os.name == "nt" else quote(str(spaced_dir))
    decoded = url_to_path_compat(encoded)
    assert "Program Files" in decoded
    assert "50%" in decoded
    assert "α" in decoded

    with pytest.raises(WorkspaceSecurityError, match="Remote file://"):
        _validate_git_source("file://evil-server/share/repo")


def test_blocked_delivery_is_quarantined_out_of_live_output_folder(tmp_path: Path) -> None:
    """A02 regression: failed/blocked/spend-cap outputs never remain as verified live output."""
    from types import SimpleNamespace

    from orchestrator.mission_flow_v2.phases_build import (
        _write_artifact_to_disk,
        quarantine_blocked_delivery,
    )

    delivery_root = tmp_path / "deliveries"
    settings = SimpleNamespace(delivery_dir=delivery_root)
    mission_id = "mission-blocked-01"

    # Simulate an unblocked file already on disk before runtime QC blocks the mission.
    live_dir = delivery_root / mission_id
    live_dir.mkdir(parents=True)
    (live_dir / "main.py").write_text("print('unverified')", encoding="utf-8")

    # Calling _write_artifact_to_disk with blocked QC metadata must quarantine it under .blocked/
    _write_artifact_to_disk(
        settings,
        mission_id,
        {
            "artifact_type": "generated_code",
            "status": "generated",
            "artifact_text": "## FILE main.py\nprint('still broken')\n",
        },
        metadata={
            "runtime_qc_report": {"verdict": "FAILED"},
            "chain_of_custody": [{"event_type": "MISSION_COMPLETION_BLOCKED"}],
        },
    )
    assert not live_dir.exists()
    blocked_file = delivery_root / ".blocked" / mission_id / "main.py"
    assert blocked_file.exists()
    assert "still broken" in blocked_file.read_text(encoding="utf-8")

    # quarantine_blocked_delivery also moves an already-written verified directory into .blocked/
    mission_id_2 = "mission-blocked-02"
    live_dir_2 = delivery_root / mission_id_2
    live_dir_2.mkdir(parents=True)
    (live_dir_2 / "index.html").write_text("<h1>broken</h1>", encoding="utf-8")
    moved_path = quarantine_blocked_delivery(settings, mission_id_2)
    assert moved_path == delivery_root / ".blocked" / mission_id_2
    assert not live_dir_2.exists()
    assert (delivery_root / ".blocked" / mission_id_2 / "index.html").exists()


def test_merge_mission_metadata_fields_uses_locked_updater_preserving_concurrent_keys(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A13 regression: PATCH /missions/{id} merges inside SELECT ... FOR UPDATE."""
    from types import SimpleNamespace

    from orchestrator import storage_missions

    existing_metadata = {
        "mission_title": "Original Title",
        "runtime_qc_report": {"verdict": "PASSED"},
        "custom_flag": True,
    }
    captured: dict[str, object] = {}

    def fake_locked_update(_settings, mission_id, updater):
        captured["mission_id"] = mission_id
        merged = updater(dict(existing_metadata), SimpleNamespace(mission_id=mission_id))
        captured["merged"] = merged
        return SimpleNamespace(mission_id=mission_id, metadata=merged)

    monkeypatch.setattr(storage_missions, "_locked_mission_metadata_update", fake_locked_update)
    updated = storage_missions.merge_mission_metadata_fields(
        object(),
        "mission-a13-01",
        {"mission_title": "Renamed Title", "notes": "hello"},
    )
    assert updated is not None
    assert captured["mission_id"] == "mission-a13-01"
    assert updated.metadata == {
        "mission_title": "Renamed Title",
        "runtime_qc_report": {"verdict": "PASSED"},
        "custom_flag": True,
        "notes": "hello",
    }

"""Document-control behavior on synthetic publications, without network or user data."""

from copy import deepcopy
from types import SimpleNamespace

import pytest

from scripts import document_control as control


@pytest.fixture
def catalog(tmp_path, monkeypatch):
    monkeypatch.setattr(control, "ROOT", tmp_path)
    monkeypatch.setattr(control, "app_version", lambda: "2.5.0")
    monkeypatch.chdir(tmp_path)
    (tmp_path / "docs").mkdir()
    data = {
        "sections": {f"{n:02}": f"Topic {n}" for n in [*range(29), 99]},
        "documents": {},
        "history": [],
    }
    files = {"docs/A.md", "docs/B.md"}
    for name in files:
        (tmp_path / name).write_text(f"# {name}\n", encoding="utf8")
    control.update(
        data,
        files,
        SimpleNamespace(
            release="2026.12.21.1",
            add=["01:docs/A.md", "02:docs/B.md"],
            note="First edition",
            include=[],
            owner="QA",
        ),
    )
    return data, files


def test_catalog_and_history_are_deterministic(catalog):
    data, files = catalog
    control.validate(data, files)
    for path, expected in control.render(data).items():
        assert control.source(path) == expected
        assert "TF-01-001" in expected


@pytest.mark.parametrize(
    "level,expected", [("major", "2.0.0"), ("minor", "1.3.0"), ("patch", "1.2.4")]
)
def test_revision_levels(level, expected):
    assert control.increment("1.2.3", level) == expected


def test_duplicate_ids():
    with pytest.raises(ValueError, match="Duplicate"):
        control.read_json('{"TF-01-001": {}, "TF-01-001": {}}')


def test_missing_id(catalog):
    data, files = catalog
    with pytest.raises(ValueError, match="unregistered"):
        control.validate(data, files | {"docs/C.md"})


def test_unrecorded_revision(catalog):
    data, files = catalog
    old = deepcopy(data)
    data["documents"]["TF-01-001"]["owner"] = "New owner"
    with pytest.raises(ValueError, match="without a version"):
        control.validate(data, files, old)


def test_changed_and_updated(catalog, tmp_path):
    data, files = catalog
    old = deepcopy(data)
    (tmp_path / "docs/A.md").write_text("# Updated\n", encoding="utf8")
    with pytest.raises(ValueError, match="changed"):
        control.validate(data, files)
    control.update(
        data,
        files,
        SimpleNamespace(
            release="2026.12.21.2",
            bump="minor",
            note="Change A",
            include=[],
            add=[],
        ),
    )
    control.validate(data, files, old)
    assert data["history"][-1]["changes"] == {"TF-01-001": "1.1.0"}


def test_rewritten_history(catalog):
    data, files = catalog
    old = deepcopy(data)
    data["history"][0]["summary"] = "Changed"
    with pytest.raises(ValueError, match="rewritten"):
        control.validate(data, files, old)


def test_approval_needs_evidence(catalog):
    data, files = catalog
    data["documents"]["TF-01-001"]["status"] = "Approved"
    with pytest.raises(ValueError, match="requires review"):
        control.validate(data, files)


def test_authority_conflicts(catalog):
    data, files = catalog
    for doc in data["documents"].values():
        doc.update(authority="Deployment", status="In Review")
    with pytest.raises(ValueError, match="conflicting"):
        control.validate(data, files)


def test_unknown_cross_reference(catalog, tmp_path):
    data, files = catalog
    (tmp_path / "docs/A.md").write_text("# A\nSee TF-07-987", encoding="utf8")
    with pytest.raises(ValueError, match="unknown references"):
        control.validate(data, files)


def test_target_release_mismatch(catalog):
    data, files = catalog
    data["history"][0]["application"] = "2.3.0"
    with pytest.raises(ValueError, match="pyproject"):
        control.validate(data, files)

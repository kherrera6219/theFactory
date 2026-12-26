"""Unit tests for scripts/check_coverage_thresholds.py."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import check_coverage_thresholds as checker  # noqa: E402


def _write_report(
    path: Path,
    *,
    classes: list[tuple[str, float, list[int]]],
    lines_valid: int = 100,
    lines_covered: int = 90,
    branches_valid: int = 100,
    branches_covered: int = 85,
) -> None:
    nodes: list[str] = []
    for filename, rate, hits in classes:
        line_nodes = "".join(
            f'<line number="{idx}" hits="{hit}"/>' for idx, hit in enumerate(hits, start=1)
        )
        nodes.append(
            f'<class name="{filename}" filename="{filename}" line-rate="{rate}" '
            f'branch-rate="1" complexity="0"><lines>{line_nodes}</lines></class>'
        )
    path.write_text(
        '<?xml version="1.0" ?>\n'
        f'<coverage lines-valid="{lines_valid}" lines-covered="{lines_covered}" '
        f'branches-valid="{branches_valid}" branches-covered="{branches_covered}">'
        f'<packages><package name=".">{"".join(nodes)}</package></packages></coverage>\n',
        encoding="utf-8",
    )


def test_class_belongs_to_package_prefix_stripping_and_exclusions() -> None:
    service_dirs = {"orchestrator", "api-gateway"}
    assert checker._class_belongs_to_package(
        "services/orchestrator/orchestrator/main.py", "services/orchestrator", service_dirs
    )
    assert checker._class_belongs_to_package(
        "orchestrator/orchestrator/main.py", "services/orchestrator", service_dirs
    )
    assert not checker._class_belongs_to_package(
        "orchestrator/tests/test_main.py", "services/orchestrator", service_dirs
    )
    assert not checker._class_belongs_to_package(
        "tests/test_main.py", "services/orchestrator", service_dirs
    )
    assert not checker._class_belongs_to_package(
        "api-gateway/api_gateway/main.py", "services/orchestrator", service_dirs
    )

    assert checker._class_belongs_to_package(
        "shared_runtime/agent_auth.py", "shared_runtime", service_dirs
    )
    assert checker._class_belongs_to_package(
        "agent_auth.py", "shared_runtime", service_dirs
    )
    assert checker._class_belongs_to_package(
        "thefactory_common/utils.py", "shared_runtime", service_dirs
    )
    assert not checker._class_belongs_to_package(
        "orchestrator/orchestrator/main.py", "shared_runtime", service_dirs
    )
    assert not checker._class_belongs_to_package(
        "services/orchestrator/orchestrator/main.py", "shared_runtime", service_dirs
    )
    assert not checker._class_belongs_to_package(
        "tests/test_shared.py", "shared_runtime", service_dirs
    )

    assert checker._class_belongs_to_package(
        "custom_pkg/mod.py", "custom_pkg", service_dirs
    )
    assert not checker._class_belongs_to_package(
        "custom_pkg_other/mod.py", "custom_pkg", service_dirs
    )


def test_package_threshold_aggregates_and_excludes_tests(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    report = tmp_path / "coverage.xml"
    _write_report(
        report,
        classes=[
            ("orchestrator/orchestrator/a.py", 0.75, [1, 1, 1, 0]),
            ("orchestrator/orchestrator/b.py", 1.0, [1, 1, 1, 1]),
            # Test file with 0% coverage must be excluded from package aggregation.
            ("orchestrator/tests/test_a.py", 0.0, [0, 0, 0, 0, 0, 0]),
            ("api-gateway/api_gateway/main.py", 0.9, [1, 1, 1, 1, 1, 1, 1, 1, 1, 0]),
            ("agent_auth.py", 1.0, [1, 1, 1]),
            ("thefactory_common/logging.py", 0.5, [1, 0]),
        ],
    )
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "check_coverage_thresholds.py",
            "--coverage-file",
            str(report),
            "--line-threshold",
            "85",
            "--branch-threshold",
            "80",
            "--global-threshold",
            "85",
            "--package-threshold",
            "services/orchestrator=85",
            "--package-threshold",
            "services/api-gateway=90",
            "--package-threshold",
            "shared_runtime=80",
            "--module-threshold",
            "services/orchestrator/orchestrator/b.py=100",
        ],
    )
    assert checker.main() == 0
    out = capsys.readouterr().out
    assert "Package coverage: services/orchestrator => 87.50% (threshold 85.00%)" in out
    assert "Package coverage: services/api-gateway => 90.00% (threshold 90.00%)" in out
    assert "Package coverage: shared_runtime => 80.00% (threshold 80.00%)" in out
    assert (
        "Module coverage: services/orchestrator/orchestrator/b.py => 100.00% (threshold 100.00%)"
        in out
    )


def test_package_threshold_below_floor_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    report = tmp_path / "coverage.xml"
    _write_report(
        report,
        classes=[
            ("orchestrator/orchestrator/a.py", 0.5, [1, 0, 1, 0]),
            ("agent_auth.py", 1.0, [1, 1]),
        ],
    )
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "check_coverage_thresholds.py",
            "--coverage-file",
            str(report),
            "--package-threshold",
            "services/orchestrator=80",
            "--package-threshold",
            "shared_runtime=80",
        ],
    )
    assert checker.main() == 1
    out = capsys.readouterr().out
    assert "package coverage 50.00% is below threshold 80.00% for services/orchestrator" in out


def test_package_threshold_missing_package_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    report = tmp_path / "coverage.xml"
    _write_report(
        report,
        classes=[
            ("orchestrator/orchestrator/a.py", 1.0, [1, 1]),
        ],
    )
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "check_coverage_thresholds.py",
            "--coverage-file",
            str(report),
            "--package-threshold",
            "services/orchestrator=80",
            "--package-threshold",
            "services/dashboard=80",
        ],
    )
    assert checker.main() == 1
    out = capsys.readouterr().out
    assert "package not found in coverage report: services/dashboard" in out


def test_module_threshold_matches_stripped_prefix_and_reports_below_floor(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    report = tmp_path / "coverage.xml"
    _write_report(
        report,
        classes=[
            ("orchestrator/orchestrator/mod.py", 0.75, [1, 1, 1, 0]),
            ("redis_stream_consumer.py", 1.0, [1, 1]),
        ],
    )
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "check_coverage_thresholds.py",
            "--coverage-file",
            str(report),
            "--module-threshold",
            "services/orchestrator/orchestrator/mod.py=80",
            "--module-threshold",
            "shared_runtime/redis_stream_consumer.py=80",
        ],
    )
    assert checker.main() == 1
    out = capsys.readouterr().out
    assert "Module coverage: shared_runtime/redis_stream_consumer.py => 100.00% (threshold 80.00%)" in out
    assert (
        "module coverage 75.00% is below threshold 80.00% "
        "for services/orchestrator/orchestrator/mod.py" in out
    )


@pytest.mark.parametrize("bad_value", ["services/orchestrator", "=80", "services/orchestrator=abc"])
def test_parse_package_thresholds_rejects_malformed(bad_value: str) -> None:
    with pytest.raises(ValueError):
        checker._parse_package_thresholds([bad_value])


@pytest.mark.parametrize("bad_value", ["services/orchestrator/a.py", "=90", "a.py=nope"])
def test_parse_module_thresholds_rejects_malformed(bad_value: str) -> None:
    with pytest.raises(ValueError):
        checker._parse_module_thresholds([bad_value])

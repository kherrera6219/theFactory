import shutil
import subprocess
import uuid
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def _powershell_executable() -> str:
    for candidate in ("pwsh", "powershell"):
        found = shutil.which(candidate)
        if found:
            return found
    pytest.skip("PowerShell executable not available in test environment.")


def _run_powershell(script_path: str, *args: str) -> subprocess.CompletedProcess[str]:
    executable = _powershell_executable()
    command = [
        executable,
        "-NoProfile",
        "-ExecutionPolicy",
        "Bypass",
        "-File",
        script_path,
        *args,
    ]
    return subprocess.run(command, cwd=ROOT, capture_output=True, text=True, check=False)


def _cleanup_backup_artifacts(backup_path: Path, backups_dir: Path) -> None:
    for candidate in (
        backup_path,
        Path(f"{backup_path}.json"),
        Path(f"{backup_path}.sha256"),
    ):
        candidate.unlink(missing_ok=True)
    # Do not remove the shared (gitignored) backups/ directory: under
    # `pytest -n auto` the other script test may be mid-run in it, and
    # dr_drill.ps1 then fails "Get-ChildItem ... because it does not exist".


def test_backup_script_dry_run_creates_sql_artifact() -> None:
    timestamp = f"20990101_{uuid.uuid4().hex[:8]}"
    backups_dir = ROOT / "backups"
    backups_dir.mkdir(parents=True, exist_ok=True)
    backup_path = backups_dir / f"ulr_{timestamp}.sql"
    _cleanup_backup_artifacts(backup_path, backups_dir)

    try:
        result = _run_powershell("scripts/backup_postgres.ps1", "-DryRun", "-Timestamp", timestamp)

        assert result.returncode == 0, f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        assert backup_path.exists()
        content = backup_path.read_text(encoding="utf-8")
        assert "dry-run backup artifact" in content
        assert "INSERT INTO missions" in content
    finally:
        _cleanup_backup_artifacts(backup_path, backups_dir)


def test_dr_drill_dry_run_executes_without_runtime_dependencies() -> None:
    timestamp = f"20990101_{uuid.uuid4().hex[:8]}"
    backups_dir = ROOT / "backups"
    backups_dir.mkdir(parents=True, exist_ok=True)
    backup_path = backups_dir / f"ulr_{timestamp}.sql"
    reports_dir = ROOT / "reports"
    reports_existed = reports_dir.exists()
    _cleanup_backup_artifacts(backup_path, backups_dir)

    try:
        result = _run_powershell("scripts/dr_drill.ps1", "-DryRun", "-Timestamp", timestamp)
        combined_output = f"{result.stdout}\n{result.stderr}"

        assert result.returncode == 0, combined_output
        assert "Dry-run mode enabled. Skipping readiness HTTP checks." in combined_output
        assert "Dry-run mode enabled. Skipping postgres mission-count query." in combined_output
        assert "DR drill complete." in combined_output
        assert backup_path.exists()
    finally:
        _cleanup_backup_artifacts(backup_path, backups_dir)
        (reports_dir / "dr-drill-latest.json").unlink(missing_ok=True)
        if not reports_existed and reports_dir.exists():
            try:
                reports_dir.rmdir()
            except OSError:
                pass

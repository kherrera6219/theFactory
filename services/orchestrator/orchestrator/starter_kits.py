"""Versioned, sanitized, empty-workspace-validated starter kits (Phase 7 · F18)."""

from __future__ import annotations

import copy
import re
from pathlib import Path
from typing import Any

from shared_runtime.pii_guard import redact_pii

from .workspace import MissionWorkspace

_SECRET_PATTERN = re.compile(
    r"(?i)(?:api[_-]?key|secret|token|password)\s*[:=]\s*['\"]?[A-Za-z0-9._-]{8,}['\"]?"
)

STARTER_KITS: list[dict[str, Any]] = [
    {
        "kit_id": "kit-dispatch-form",
        "version": "1.0.0",
        "title": "Dispatch Form & Jobs Board Starter",
        "category": "Web Dispatch",
        "kind": "ui",
        "listed": True,
        "summary": "Accessible browser dispatch form + list with retry-safe submission and tests.",
        "design_tokens": {"accent": "#2563eb", "radius": "8px"},
        "packaging_defaults": {"target": "windows_installer", "remote_publish_opt_in": False},
        "files": {
            "package.json": '{\n  "name": "dispatch-kit",\n  "version": "1.0.0",\n  "scripts": {"test": "vitest run"}\n}\n',
            "src/dispatch.ts": "export function nextClientRequestId(n: number): string { return `req-${n}`; }\n",
            "tests/dispatch.test.ts": "import { nextClientRequestId } from '../src/dispatch';\nif (nextClientRequestId(1) !== 'req-1') throw new Error('fail');\n",
        },
    },
    {
        "kit_id": "kit-reporting-cli",
        "version": "1.0.0",
        "title": "Structured Reporting CLI Starter",
        "category": "CLI & Data",
        "kind": "cli",
        "listed": True,
        "summary": "Deterministic JSON/CSV reporting CLI starter with fixture tests and packaging defaults.",
        "design_tokens": {},
        "packaging_defaults": {"target": "container", "remote_publish_opt_in": False},
        "files": {
            "src/report.py": "def summarize(rows: list[int]) -> dict[str, int]:\n    return {'count': len(rows), 'total': sum(rows)}\n",
            "tests/test_report.py": "from src.report import summarize\n\ndef test_summarize():\n    assert summarize([2, 3]) == {'count': 2, 'total': 5}\n",
        },
    },
]


def strip_project_specific_data(kit: dict[str, Any]) -> dict[str, Any]:
    """Remove project IDs, client names, credentials, and secret strings from a kit copy."""
    cleaned = copy.deepcopy(kit)
    for forbidden in ("project_id", "client_name", "credentials", "api_key", "secrets", "tenant_id"):
        cleaned.pop(forbidden, None)

    sanitized_files: dict[str, str] = {}
    for rel_path, body in (cleaned.get("files") or {}).items():
        text = redact_pii(str(body or ""))[0]
        text = _SECRET_PATTERN.sub("[STRIPPED_SECRET]", text)
        sanitized_files[str(rel_path)] = text
    cleaned["files"] = sanitized_files
    return cleaned


def validate_starter_kit_from_empty_workspace(
    kit: dict[str, Any],
    *,
    root: Path | None = None,
) -> dict[str, Any]:
    """Validate a kit by materializing it in a brand-new empty workspace."""
    issues: list[str] = []
    if not kit.get("listed", True):
        issues.append("kit is unlisted")
    if not str(kit.get("version") or "").strip():
        issues.append("missing version")
    stripped = strip_project_specific_data(kit)
    files = stripped.get("files") or {}
    if not files:
        issues.append("kit has no starter files")
    if not any("test" in path.lower() for path in files):
        issues.append("kit lacks starter tests")
    if not isinstance(stripped.get("packaging_defaults"), dict) or not stripped["packaging_defaults"]:
        issues.append("kit lacks packaging_defaults")

    ws: MissionWorkspace | None = None
    if not issues:
        ws = MissionWorkspace.create_from_files(
            files,
            workspace_id=f"kit-val-{stripped['kit_id']}".replace(".", "-")[:64],
            root=root,
            display_name=str(stripped.get("title") or stripped.get("kit_id")),
        )
        for rel_path in files:
            if not (ws.workspace_dir / rel_path).is_file():
                issues.append(f"materialized workspace missing {rel_path}")

    return {
        "valid": len(issues) == 0,
        "kit_id": stripped.get("kit_id"),
        "version": stripped.get("version"),
        "issues": issues,
        "validated_workspace_id": ws.workspace_id if ws else None,
    }


def list_validated_starter_kits(*, root: Path | None = None) -> list[dict[str, Any]]:
    """Return only sanitized starter kits that pass empty-workspace validation."""
    out: list[dict[str, Any]] = []
    for kit in STARTER_KITS:
        if not kit.get("listed", True):
            continue
        check = validate_starter_kit_from_empty_workspace(kit, root=root)
        if check["valid"]:
            out.append({**strip_project_specific_data(kit), "validation": check})
    return out


def instantiate_project_from_kit(
    kit: dict[str, Any],
    *,
    project_id: str,
    workspace_id: str,
    root: Path | None = None,
) -> MissionWorkspace:
    """Create an isolated MissionWorkspace for *project_id* from a sanitized starter kit."""
    stripped = strip_project_specific_data(kit)
    ws = MissionWorkspace.create_from_files(
        stripped.get("files") or {},
        workspace_id=workspace_id,
        root=root,
        display_name=f"{project_id}:{stripped.get('kit_id')}",
    )
    ws.metadata["project_id"] = project_id
    ws.metadata["starter_kit_id"] = stripped.get("kit_id")
    ws.metadata["starter_kit_version"] = stripped.get("version")
    MissionWorkspace._write_meta_file(ws.workspace_dir, ws.metadata)
    return ws


__all__ = [
    "STARTER_KITS",
    "instantiate_project_from_kit",
    "list_validated_starter_kits",
    "strip_project_specific_data",
    "validate_starter_kit_from_empty_workspace",
]

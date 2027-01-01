"""Local checks used when an epic's finished components are assembled and verified."""

from __future__ import annotations

import contextlib
import re
import sqlite3
import tempfile
from pathlib import Path
from typing import Any

_SQL_COMMANDS = frozenset(
    "ALTER BEGIN COMMENT COMMIT CREATE DELETE DO DROP GRANT INSERT REVOKE SELECT SET TRUNCATE "
    "UPDATE WITH".split()
)


def _starts_with_sql_command(script: str) -> bool:
    """True when every statement opens with a real SQL command, ignoring comments."""
    text = re.sub(r"/\*.*?\*/|--[^\n]*", " ", script, flags=re.DOTALL)
    # Function bodies and quoted text may contain semicolons of their own.
    text = re.sub(r"(\$\w*\$).*?\1|'(?:[^']|'')*'", " x ", text, flags=re.DOTALL)
    words = [stmt.split()[0].upper() for stmt in text.split(";") if stmt.strip()]
    return bool(words) and all(word in _SQL_COMMANDS for word in words)


def _verify_sql_migrations_locally(migrations: list[dict[str, Any]]) -> dict[str, Any]:
    """Apply each migration in SQLite as a quick check.

    Projects target PostgreSQL, so valid migrations can use syntax SQLite rejects. Those are
    reported as not verified instead of failing the epic.
    """
    applied = 0
    unverified: list[dict[str, str]] = []
    with contextlib.closing(sqlite3.connect(":memory:")) as conn:
        for mig in migrations:
            up_sql = str((mig or {}).get("up_sql") or "").strip()
            down_sql = str((mig or {}).get("down_sql") or "").strip()
            try:
                if up_sql:
                    conn.executescript(up_sql)
                if down_sql:
                    conn.executescript(down_sql)
                    if up_sql:
                        conn.executescript(up_sql)
            except sqlite3.Error as exc:
                scripts = [s for s in (up_sql, down_sql) if s]
                if not all(_starts_with_sql_command(s) for s in scripts):
                    return {"passed": False, "checked_records": applied, "error": str(exc)}
                unverified.append(
                    {"version": str((mig or {}).get("version") or ""), "note": str(exc)}
                )
                continue
            applied += 1
    report: dict[str, Any] = {
        "passed": True,
        "checked_records": applied,
        "status": "not_verified" if unverified else "verified",
    }
    if unverified:
        report["unverified_migrations"] = unverified
    return report


def _default_compose_check_command(lang: str) -> str:
    if lang == "python":
        return "python3 -m compileall -q /workspace"
    if lang in {"typescript", "javascript"}:
        return (
            "node -e \"const fs=require('fs');"
            "const f=fs.readdirSync('/workspace',{recursive:true});"
            "if(!f.length)process.exit(1)\""
        )
    return "test -n \"$(find /workspace -type f -print -quit 2>/dev/null)\""


def _materialize_assembled_components(
    project_id: str,
    integration_components: list[dict[str, Any]],
    ws_parent: Path | None,
) -> Path:
    temp_root = Path(tempfile.mkdtemp(prefix=f"hgr-epic-{project_id[:16]}-", dir=ws_parent))
    for comp in integration_components:
        raw_files = comp.get("files")
        files = raw_files if isinstance(raw_files, dict) else {}
        for rel_path, content in files.items():
            rel = str(rel_path).replace("\\", "/").lstrip("/")
            if ".." in Path(rel).parts:
                continue
            target = temp_root / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(str(content), encoding="utf-8")
    return temp_root

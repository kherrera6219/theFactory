"""Check release documentation against local source without importing application services."""

from __future__ import annotations

import ast
import json
import re
import sys
import tomllib
from collections import Counter
from collections.abc import Iterable
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ORCHESTRATOR = Path("services/orchestrator/orchestrator")
DRAFTS = Path("docs/engineering-drafts")


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8-sig")


def _assignment(path: Path, name: str) -> ast.expr:
    for node in ast.parse(_text(path), filename=str(path)).body:
        if isinstance(node, (ast.AnnAssign, ast.Assign)):
            targets = [node.target] if isinstance(node, ast.AnnAssign) else node.targets
            if node.value and any(isinstance(t, ast.Name) and t.id == name for t in targets):
                return node.value
    raise ValueError(f"{path}: missing assignment {name}")


def _compare(label: str, expected: Iterable[str], actual: Iterable[str]) -> list[str]:
    expected, actual = Counter(expected), Counter(actual)
    errors = []
    for reason, diff in (("missing", expected - actual), ("extra or repeated", actual - expected)):
        if diff:
            errors.append(f"{label}: {reason} {', '.join(sorted(diff)[:8])} ({sum(diff.values())})")
    return errors


def _registry(root: Path) -> list[str]:
    registry = _assignment(root / ORCHESTRATOR / "agent_registry.py", "AGENT_REGISTRY")
    ids = [
        ast.literal_eval(kw.value)
        for role in registry.elts
        for kw in role.keywords
        if kw.arg == "agent_id"
    ]
    if not ids or len(set(ids)) != len(registry.elts):
        raise ValueError("AGENT_REGISTRY requires one unique literal agent_id per role")
    roles = _text(root / DRAFTS / "ROLES.md")
    index = re.findall(r"^\|\s*\[(AGENT-[\w-]+)\]\(", roles, re.M)
    errors = _compare("ROLES.md index", ids, index)
    version = tomllib.loads(_text(root / "pyproject.toml"))["project"]["version"]
    desktop = json.loads(_text(root / "apps/mission-control/package.json"))["version"]
    if desktop != version:
        errors.append(f"Mission Control version {desktop} differs from pyproject.toml {version}")
    readme = _text(root / "README.md")
    for badge, expected in (("release", f"v{version}"), ("agents", str(len(ids)))):
        values = re.findall(rf"/badge/{badge}-([^%/\s)]+?)(?=-|%20)", readme)
        errors.extend(_compare(f"README.md {badge} badge", [expected], values))
    return errors


def _protocols(root: Path) -> list[str]:
    bus = root / "services/protocol-bus-mcp/protocol_bus/mcp_server.py"
    allowed = ast.literal_eval(_assignment(bus, "ALLOWED_PROTOCOLS"))
    doc = _text(root / "docs/PROTOCOL_ENVELOPES.md")
    lanes = re.findall(r"^\|\s*\*\*([A-Za-z]+)(?:\s+\([^)]*\))?\*\*\s*\|", doc, re.M)
    return _compare("PROTOCOL_ENVELOPES.md lanes", allowed, (name.lower() for name in lanes))


def _lifecycle(root: Path) -> list[str]:
    transitions = root / ORCHESTRATOR / "mission_flow_v2/transitions.py"
    models = ast.parse(_text(root / ORCHESTRATOR / "models.py"))
    states = {
        field.targets[0].id: ast.literal_eval(field.value)
        for cls in models.body
        if isinstance(cls, ast.ClassDef) and cls.name == "MissionState"
        for field in cls.body
        if isinstance(field, ast.Assign) and isinstance(field.targets[0], ast.Name)
    }
    events = _assignment(transitions, "V2_EVENT_TO_PHASE")
    event_states = {
        ast.literal_eval(k): v.attr for k, v in zip(events.keys, events.values, strict=True)
    }
    previous = event_states["MISSION_QUEUED"]
    expected = [(states[previous], "MISSION_QUEUED")]
    for row in _assignment(transitions, "V2_TRANSITIONS").elts:
        start, end, event = row.elts
        if start.attr != previous:
            raise ValueError(f"V2_TRANSITIONS: disconnected transition after {previous}")
        expected.append((states[end.attr], ast.literal_eval(event)))
        previous = end.attr
    doc = _text(root / "docs/MISSION_FLOW_V2.md")
    rows = re.findall(r"^\|\s*(\d+)\s*\|\s*`(\w+)`\s*\|\s*`(MISSION_\w+)`\s*\|", doc, re.M)
    wanted = [(str(i), state, event) for i, (state, event) in enumerate(expected, 1)]
    if rows != wanted:
        return [f"MISSION_FLOW_V2.md: expected ordered (step, state, event) rows {wanted}"]
    return []


def _environment(root: Path) -> list[str]:
    doc = _text(root / DRAFTS / "ENVIRONMENT.md")
    rows = re.findall(r"^\|\s*`([A-Z]\w*)`\s*\|\s*([^|]+)\|", doc, re.M)
    errors = []
    for marker, path, pattern in (
        ("E", ".env.example", r"^[ \t]*([A-Z]\w*)="),
        ("C", "deploy/docker-compose.yaml", r"\$\{([A-Z]\w*)"),
    ):
        source = set(re.findall(pattern, _text(root / path), re.M))
        marked = [name for name, flags in rows if marker in flags.split()]
        errors.extend(_compare(f"ENVIRONMENT.md {marker} vs {path}", source, marked))
    return errors


def _playbooks(root: Path) -> list[str]:
    catalog = _text(root / "docs/knowledge/README.md")
    entries: list[str] = []
    identifiers: set[str] = set()
    packs = []
    errors = []
    for path in sorted((root / "knowledge/packs").glob("*/manifest.json")):
        data = json.loads(_text(path))
        pack = path.parent.name
        packs.append(f"{pack} {len(data['entries'])} {data['status']}")
        for entry in data["entries"]:
            file = entry["file"]
            if entry["id"] in identifiers:
                errors.append(f"{pack}: duplicate playbook ID {entry['id']}")
            identifiers.add(entry["id"])
            if Path(file).name != file or not (path.parent / file).is_file():
                errors.append(f"{pack}: missing or invalid playbook {file}")
            entries.append(f"{entry['id']} {pack}/{file}")
    if not packs or not entries:
        raise ValueError("No playbooks found in knowledge/packs/*/manifest.json")
    listed_packs = re.findall(
        r"\(\.\./\.\./knowledge/packs/([^/]+)/manifest\.json\)\s*\|\s*(\d+)\s*\|\s*(\w+)\s*\|",
        catalog,
    )
    listed_files = re.findall(
        r"^\|\s*(P[\d-]+)\s*\|\s*\[.*?\]\(\.\./\.\./knowledge/packs/([^)]+)\)", catalog, re.M
    )
    errors.extend(_compare("knowledge/README.md packs", packs, (" ".join(x) for x in listed_packs)))
    errors.extend(
        _compare("knowledge/README.md files", entries, (" ".join(x) for x in listed_files))
    )
    counts = re.findall(r"(\d+) playbooks across (\d+) (?:draft )?packs", catalog)
    if counts != [(str(len(entries)), str(len(packs)))]:
        errors.append(
            f"knowledge/README.md: expected {len(entries)} playbooks across {len(packs)} packs"
        )
    return errors


def validate(root: Path = ROOT) -> list[str]:
    errors = []
    for check in (_registry, _protocols, _lifecycle, _environment, _playbooks):
        try:
            errors.extend(check(root))
        except (OSError, SyntaxError, KeyError, AttributeError, TypeError, ValueError) as exc:
            errors.append(f"{check.__name__}: cannot read source facts: {exc}")
    return errors


if __name__ == "__main__":
    failures = validate()
    if failures:
        print("\n".join(failures), file=sys.stderr)
        sys.exit(1)
    print(
        "Documentation facts match release, roles, protocols, transitions, environment and packs."
    )

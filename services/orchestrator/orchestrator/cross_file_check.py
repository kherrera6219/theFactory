"""Static cross-file consistency check for generated browser-app bundles.

Sliced codegen writes a multi-file app across several model replies, and the
seams are where it breaks: Dungeon Chomp's ``game.js`` called
``hero.gainXP()`` while ``entities.js`` defined ``gainXp()``, and its page
loaded scripts by paths that had to exist (2026-11-30). The browser smoke check
only catches the seams it happens to exercise; this check reads every file.

It reports only high-precision findings, because a finding fails runtime QC
and sends the bundle to repair:

* a page's local ``<script src>`` that names no file in the bundle;
* a method call whose name matches no definition but differs only in letter
  case from one that exists (``gainXP`` vs ``gainXp``);
* ``getElementById('x')`` / ``querySelector('#x')`` for an id that appears
  nowhere else in the bundle (skipped when the bundle builds ids dynamically).
"""

from __future__ import annotations

import posixpath
import re
from typing import Any

from .file_tree import parse_file_tree

_SCRIPT_SRC_RE = re.compile(r"<script\b[^>]*\bsrc\s*=\s*[\"']([^\"']+)[\"']", re.IGNORECASE)
_CALL_RE = re.compile(r"\.\s*([A-Za-z_$][\w$]*)\s*\(")
_DEFINITION_RES = (
    # class / object-literal method:  name(args) {   async name(...) {   get name() {
    re.compile(r"^\s*(?:static\s+|async\s+|get\s+|set\s+)*([A-Za-z_$][\w$]*)\s*\([^)]*\)\s*\{", re.M),
    re.compile(r"\bfunction\s*\*?\s*([A-Za-z_$][\w$]*)\s*\("),
    # name: function / name: (..) => / name = function / name = (..) =>
    re.compile(r"([A-Za-z_$][\w$]*)\s*[:=]\s*(?:async\s*)?(?:function\b|\([^)]*\)\s*=>|[A-Za-z_$][\w$]*\s*=>)"),
    # this.name = / obj.name = (any assigned property may be called later)
    re.compile(r"\.\s*([A-Za-z_$][\w$]*)\s*=(?!=)"),
)
_ID_LOOKUP_RE = re.compile(
    r"getElementById\(\s*[\"']([\w-]+)[\"']\s*\)|querySelector(?:All)?\(\s*[\"']#([\w-]+)[\"']\s*\)"
)
_DYNAMIC_ID_RE = re.compile(r"\bid\s*=\s*[\"'`][^\"'`]*\$\{|\.id\s*=\s*[^\"'`\s;]")
_JS_SUFFIXES = (".js", ".mjs", ".cjs", ".ts")
_PAGE_SUFFIXES = (".html", ".htm")


def _line_of(text: str, index: int) -> int:
    return text.count("\n", 0, index) + 1


def check_browser_bundle(bundle: str) -> list[dict[str, Any]]:
    """Return consistency findings for a ``## FILE`` bundle that ships a page."""
    files = {item["path"]: item["content"] for item in parse_file_tree(bundle)}
    pages = {p: c for p, c in files.items() if p.lower().endswith(_PAGE_SUFFIXES)}
    scripts = {p: c for p, c in files.items() if p.lower().endswith(_JS_SUFFIXES)}
    if not pages:
        return []
    findings: list[dict[str, Any]] = []

    for page, html in pages.items():
        base = posixpath.dirname(page)
        for match in _SCRIPT_SRC_RE.finditer(html):
            src = match.group(1).split("?")[0].split("#")[0]
            if re.match(r"^(?:[a-z]+:)?//", src, re.IGNORECASE) or src.startswith("data:"):
                continue
            resolved = posixpath.normpath(posixpath.join(base, src.lstrip("/")))
            if resolved not in files:
                findings.append({
                    "kind": "missing_script",
                    "file": page,
                    "line": _line_of(html, match.start()),
                    "message": f"{page} loads <script src=\"{src}\"> but the bundle has no {resolved}",
                })

    defined: dict[str, str] = {}
    for path, source in scripts.items():
        for pattern in _DEFINITION_RES:
            for match in pattern.finditer(source):
                defined.setdefault(match.group(1), path)
    by_lower: dict[str, list[str]] = {}
    for name in defined:
        by_lower.setdefault(name.lower(), []).append(name)
    reported: set[tuple[str, str]] = set()
    for path, source in scripts.items():
        for match in _CALL_RE.finditer(source):
            name = match.group(1)
            if name in defined:
                continue
            variants = [v for v in by_lower.get(name.lower(), []) if v != name]
            if not variants or (path, name) in reported:
                continue
            reported.add((path, name))
            target = variants[0]
            findings.append({
                "kind": "case_mismatched_call",
                "file": path,
                "line": _line_of(source, match.start()),
                "message": (
                    f"{path} calls .{name}() but no {name} is defined; "
                    f"{defined[target]} defines {target}() (letter case differs)"
                ),
            })

    everything = "\n".join(files.values())
    if not _DYNAMIC_ID_RE.search(everything):
        reported_ids: set[str] = set()
        for path, source in scripts.items():
            for match in _ID_LOOKUP_RE.finditer(source):
                element_id = match.group(1) or match.group(2)
                if element_id in reported_ids:
                    continue
                lookups = len(re.findall(
                    rf"(?:getElementById\(\s*[\"']|querySelector(?:All)?\(\s*[\"']#){re.escape(element_id)}[\"']",
                    everything,
                ))
                mentions = len(re.findall(rf"(?<![\w-]){re.escape(element_id)}(?![\w-])", everything))
                if mentions > lookups:
                    continue
                reported_ids.add(element_id)
                findings.append({
                    "kind": "missing_element_id",
                    "file": path,
                    "line": _line_of(source, match.start()),
                    "message": (
                        f"{path} looks up element #{element_id}, which no page or script defines"
                    ),
                })
    return findings

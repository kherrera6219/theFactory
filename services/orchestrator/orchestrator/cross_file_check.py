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

from .file_tree import parse_file_tree, scan_bundle_truncation

_SCRIPT_SRC_RE = re.compile(r"<script\b[^>]*\bsrc\s*=\s*[\"']([^\"']+)[\"']", re.IGNORECASE)
_LINK_TAG_RE = re.compile(r"<link\b[^>]*>", re.IGNORECASE)
_REL_STYLESHEET_RE = re.compile(r"\brel\s*=\s*[\"'][^\"']*\bstylesheet\b[^\"']*[\"']", re.IGNORECASE)
_HREF_ATTR_RE = re.compile(r"\bhref\s*=\s*[\"']([^\"']+)[\"']", re.IGNORECASE)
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
_JS_SUFFIXES = (".js", ".mjs", ".cjs", ".ts", ".tsx")
_PAGE_SUFFIXES = (".html", ".htm")

_COMMENT_LINE_RE = re.compile(r"//[^\n]*")
_COMMENT_BLOCK_RE = re.compile(r"/\*[\s\S]*?\*/")
_STRING_LITERAL_RE = re.compile(r"(['\"`])(?:\\.|(?!\1)[^\\\n])*\1")
_IMPORT_FROM_RE = re.compile(
    r"^\s*import\s+(?P<clause>[\s\S]*?)\s+from\s+[\"'](?P<spec>[^\"']+)[\"']",
    re.M,
)
_EXPORT_DIRECT_RE = re.compile(
    r"^\s*export\s+(?:declare\s+)?(?:async\s+)?"
    r"(?:function\s*\*?|const|let|var|(?:abstract\s+)?class|interface|type|enum)\s+"
    r"([A-Za-z_$][\w$]*)",
    re.M,
)
_EXPORT_LIST_RE = re.compile(
    r"^\s*export\s+(?:type\s+)?\{(?P<names>[^}]+)\}(?:\s*from\s*[\"'](?P<spec>[^\"']+)[\"'])?",
    re.M,
)
_EXPORT_STAR_RE = re.compile(
    r"^\s*export\s+\*\s+(?:as\s+(?P<alias>[A-Za-z_$][\w$]*)\s+)?from\s+[\"'](?P<spec>[^\"']+)[\"']",
    re.M,
)
_EXPORT_DEFAULT_RE = re.compile(r"^\s*export\s+default\b", re.M)
_CLASS_DECL_RE = re.compile(
    r"^\s*(?:export\s+)?(?:declare\s+)?(?:abstract\s+)?class\s+([A-Za-z_$][\w$]*)"
    r"(?:\s+extends\s+([A-Za-z_$][\w$]*))?[^{]*\{",
    re.M,
)
_CLASS_METHOD_RE = re.compile(
    r"^(?:public|private|protected|static|async|readonly|override|get|set|\s)*"
    r"([A-Za-z_$][\w$]*)\s*(?:<[^>]*>)?\s*\([^)]*\)",
    re.M,
)
_CLASS_FIELD_FN_RE = re.compile(
    r"^(?:public|private|protected|static|readonly|\s)*"
    r"([A-Za-z_$][\w$]*)\s*(?::[^=\n;]+)?=\s*(?:async\s*)?(?:function\b|\(|[A-Za-z_$][\w$]*\s*=>)",
    re.M,
)
_NEW_BINDING_RE = re.compile(
    r"(?:export\s+)?(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*(?::\s*[A-Za-z_$][\w$]*)?\s*=\s*new\s+([A-Za-z_$][\w$]*)\s*\("
)
_TYPED_BINDING_RE = re.compile(
    r"(?:private|public|protected|readonly|\bconst|\blet|\bvar)\s+([A-Za-z_$][\w$]*)\s*:\s*([A-Za-z_$][\w$]*)(?:\s*[;=|])"
)
_MODULE_RESOLVE_EXTS = ("", ".ts", ".tsx", ".js", ".mjs", ".cjs")


def _strip_comments_preserve_lines(source: str) -> str:
    """Replace block/line comments with spaces/newlines so line numbers stay intact."""
    def _mask(match: re.Match[str]) -> str:
        return "".join("\n" if ch == "\n" else " " for ch in match.group(0))

    without_blocks = _COMMENT_BLOCK_RE.sub(_mask, source)
    return _COMMENT_LINE_RE.sub(_mask, without_blocks)


def _extract_brace_body(source: str, open_brace_idx: int) -> str:
    depth = 0
    in_str: str | None = None
    escaped = False
    i = open_brace_idx
    n = len(source)
    while i < n:
        ch = source[i]
        if in_str:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == in_str:
                in_str = None
        else:
            if ch in ("'", '"', "`"):
                in_str = ch
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    return source[open_brace_idx + 1 : i]
        i += 1
    return source[open_brace_idx + 1 :]


def _resolve_local_module(
    importer_path: str, spec: str, file_paths: set[str]
) -> str | None:
    """Resolve a relative ESM/TS import specifier to a bundle path, or None."""
    clean_spec = spec.split("?", 1)[0].split("#", 1)[0].strip()
    if not (clean_spec.startswith("./") or clean_spec.startswith("../")):
        return None
    base_dir = posixpath.dirname(importer_path)
    joined = posixpath.normpath(posixpath.join(base_dir, clean_spec))
    if joined in file_paths:
        return joined
    candidates = [joined + ext for ext in _MODULE_RESOLVE_EXTS if ext]
    if joined.endswith((".js", ".mjs", ".cjs")):
        stem = joined.rsplit(".", 1)[0]
        candidates.extend([stem + ".ts", stem + ".tsx"])
    candidates.extend(
        [
            posixpath.join(joined, "index.ts"),
            posixpath.join(joined, "index.tsx"),
            posixpath.join(joined, "index.js"),
            posixpath.join(joined, "index.mjs"),
        ]
    )
    for candidate in candidates:
        if candidate in file_paths:
            return candidate
    return None


def _parse_import_clause(clause: str) -> tuple[str | None, list[str]]:
    """Return ``(default_local_name, [imported_export_names])`` for an import clause."""
    cleaned = re.sub(r"^\s*type\s+", "", clause.strip())
    if cleaned.startswith("*"):
        return None, []
    default_name: str | None = None
    named: list[str] = []
    if "{" in cleaned:
        before, rest = cleaned.split("{", 1)
        head = before.rstrip(" ,").strip()
        if head and re.match(r"^[A-Za-z_$][\w$]*$", head):
            default_name = head
        inner = rest.rsplit("}", 1)[0]
        for raw_item in inner.split(","):
            item = re.sub(r"^\s*type\s+", "", raw_item.strip())
            if not item:
                continue
            orig = re.split(r"\s+as\s+", item, maxsplit=1)[0].strip()
            if orig and re.match(r"^[A-Za-z_$][\w$]*$", orig):
                named.append(orig)
    else:
        head = cleaned.strip()
        if head and re.match(r"^[A-Za-z_$][\w$]*$", head):
            default_name = head
    return default_name, named


def _parse_classes_in_source(cleaned_source: str) -> dict[str, dict[str, Any]]:
    classes: dict[str, dict[str, Any]] = {}
    for match in _CLASS_DECL_RE.finditer(cleaned_source):
        cls_name = match.group(1)
        extends_name = match.group(2)
        brace_idx = match.end() - 1
        body = _extract_brace_body(cleaned_source, brace_idx)
        # Keep only top-level indentation inside class body to avoid nested closures.
        members: set[str] = set()
        for m in _CLASS_METHOD_RE.finditer(body):
            name = m.group(1)
            if name not in {"constructor", "if", "for", "while", "switch", "catch", "return"}:
                members.add(name)
        for m in _CLASS_FIELD_FN_RE.finditer(body):
            members.add(m.group(1))
        classes[cls_name] = {
            "extends": extends_name,
            "members": sorted(members),
        }
    return classes


def _collect_exports(
    cleaned: str, path: str, all_paths: set[str]
) -> tuple[set[str], list[str], bool]:
    exports: set[str] = set()
    reexport_stars: list[str] = []
    has_external_star = False
    for m in _EXPORT_DIRECT_RE.finditer(cleaned):
        exports.add(m.group(1))
    if _EXPORT_DEFAULT_RE.search(cleaned):
        exports.add("default")
    exports.update(_collect_export_list_names(cleaned))
    for m in _EXPORT_STAR_RE.finditer(cleaned):
        alias, spec = m.group("alias"), m.group("spec")
        if alias:
            exports.add(alias)
        elif spec.startswith(("./", "../")):
            if resolved := _resolve_local_module(path, spec, all_paths):
                reexport_stars.append(resolved)
        else:
            has_external_star = True
    return exports, reexport_stars, has_external_star


def _collect_export_list_names(cleaned: str) -> set[str]:
    exports: set[str] = set()
    for m in _EXPORT_LIST_RE.finditer(cleaned):
        spec = m.group("spec")
        for raw_item in (m.group("names") or "").split(","):
            item = re.sub(r"^\s*type\s+", "", raw_item.strip())
            if not item:
                continue
            exported = re.split(r"\s+as\s+", item, maxsplit=1)[1].strip() if " as " in item else item
            if exported and (not spec or spec.startswith(("./", "../"))):
                exports.add(exported)
    return exports


def _collect_bindings(cleaned: str) -> dict[str, str]:
    new_bindings = {m.group(1): m.group(2) for m in _NEW_BINDING_RE.finditer(cleaned)}
    for m in _TYPED_BINDING_RE.finditer(cleaned):
        var_name, cls_name = m.group(1), m.group(2)
        if var_name not in new_bindings and cls_name[0].isupper():
            new_bindings[var_name] = cls_name
    return new_bindings


def _collect_relative_imports(
    cleaned: str, raw_source: str, path: str, all_paths: set[str]
) -> list[dict[str, Any]]:
    relative_imports: list[dict[str, Any]] = []
    for m in _IMPORT_FROM_RE.finditer(cleaned):
        spec = m.group("spec").strip()
        if not spec.startswith(("./", "../")):
            continue
        default_sym, named_syms = _parse_import_clause(m.group("clause"))
        relative_imports.append({
            "spec": spec,
            "resolved": _resolve_local_module(path, spec, all_paths),
            "line": _line_of(raw_source, m.start()),
            "default_import": default_sym,
            "named_imports": named_syms,
        })
    return relative_imports


def build_bundle_symbol_index(bundle: str) -> dict[str, dict[str, Any]]:
    """Parse JS/TS files in a ``## FILE`` bundle into an export/import/class symbol index."""
    files = {item["path"]: item["content"] for item in parse_file_tree(bundle)}
    scripts = {p: c for p, c in files.items() if p.lower().endswith(_JS_SUFFIXES)}
    all_paths = set(files.keys())
    index: dict[str, dict[str, Any]] = {}
    for path, raw_source in scripts.items():
        cleaned = _strip_comments_preserve_lines(raw_source)
        exports, reexport_stars, has_external_star = _collect_exports(cleaned, path, all_paths)
        index[path] = {
            "exports": sorted(exports),
            "reexport_stars": reexport_stars,
            "has_external_star": has_external_star,
            "classes": _parse_classes_in_source(cleaned),
            "bindings": _collect_bindings(cleaned),
            "relative_imports": _collect_relative_imports(cleaned, raw_source, path, all_paths),
        }
    changed = True
    while changed:
        changed = False
        for info in index.values():
            merged = set(info["exports"])
            for target in info["reexport_stars"]:
                if target in index:
                    merged.update(index[target]["exports"])
            if len(merged) != len(info["exports"]):
                info["exports"] = sorted(merged)
                changed = True
    return index


def _line_of(text: str, index: int) -> int:
    return text.count("\n", 0, index) + 1


def _check_html_asset_refs(
    pages: dict[str, str], files: dict[str, str]
) -> list[dict[str, Any]]:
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
                    "kind": "missing_script", "file": page, "line": _line_of(html, match.start()),
                    "message": f'{page} loads <script src="{src}"> but the bundle has no {resolved}',
                })
        findings.extend(_check_html_stylesheet_refs(page, base, html, files))
    return findings


def _check_html_stylesheet_refs(
    page: str, base: str, html: str, files: dict[str, str]
) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    for link_match in _LINK_TAG_RE.finditer(html):
        tag = link_match.group(0)
        if not _REL_STYLESHEET_RE.search(tag):
            continue
        href_match = _HREF_ATTR_RE.search(tag)
        if not href_match:
            continue
        href = href_match.group(1).split("?")[0].split("#")[0].strip()
        if not href or re.match(r"^(?:[a-z]+:)?//", href, re.IGNORECASE) or href.startswith("data:"):
            continue
        resolved = posixpath.normpath(posixpath.join(base, href.lstrip("/")))
        if resolved not in files:
            findings.append({
                "kind": "missing_stylesheet_href", "file": page, "line": _line_of(html, link_match.start()),
                "message": f'{page} loads stylesheet <link href="{href}"> but the bundle has no {resolved}',
            })
    return findings


def _check_case_mismatched_calls(scripts: dict[str, str]) -> list[dict[str, Any]]:
    defined: dict[str, str] = {}
    for path, source in scripts.items():
        for pattern in _DEFINITION_RES:
            for match in pattern.finditer(source):
                defined.setdefault(match.group(1), path)
    by_lower: dict[str, list[str]] = {}
    for name in defined:
        by_lower.setdefault(name.lower(), []).append(name)
    reported: set[tuple[str, str]] = set()
    findings: list[dict[str, Any]] = []
    for path, source in scripts.items():
        for match in _CALL_RE.finditer(source):
            name = match.group(1)
            if name in defined or (path, name) in reported:
                continue
            variants = [v for v in by_lower.get(name.lower(), []) if v != name]
            if not variants:
                continue
            reported.add((path, name))
            target = variants[0]
            findings.append({
                "kind": "case_mismatched_call", "file": path, "line": _line_of(source, match.start()),
                "message": f"{path} calls .{name}() but no {name} is defined; {defined[target]} defines {target}() (letter case differs)",
            })
    return findings


def _check_single_module_imports(
    path: str,
    mod_info: dict[str, Any],
    symbol_index: dict[str, dict[str, Any]],
    exported_singletons: dict[tuple[str, str], tuple[str, str]],
) -> tuple[list[dict[str, Any]], dict[str, tuple[str, str]]]:
    findings: list[dict[str, Any]] = []
    local_var_classes: dict[str, tuple[str, str]] = {
        var_name: (path, cls_name)
        for var_name, cls_name in mod_info["bindings"].items()
        if cls_name in mod_info["classes"]
    }
    for imp in mod_info["relative_imports"]:
        resolved, line, spec = imp["resolved"], int(imp["line"]), imp["spec"]
        if resolved is None:
            findings.append({
                "kind": "missing_import_module", "file": path, "line": line,
                "message": f"{path} imports '{spec}', which does not resolve to any file in the bundle",
            })
            continue
        target_info = symbol_index.get(resolved)
        if not target_info or target_info.get("has_external_star"):
            continue
        target_exports = set(target_info["exports"])
        if (default_imp := imp.get("default_import")) and "default" not in target_exports:
            findings.append({
                "kind": "missing_default_export", "file": path, "line": line,
                "message": f"{path} imports default '{default_imp}' from {resolved}, which has no default export",
            })
        for sym in imp.get("named_imports") or []:
            if sym in target_exports:
                if (resolved, sym) in exported_singletons:
                    local_var_classes[sym] = exported_singletons[(resolved, sym)]
                continue
            available = ", ".join(sorted(target_exports)[:12]) or "none"
            findings.append({
                "kind": "missing_named_export", "file": path, "line": line,
                "message": f"{path} imports '{sym}' from {resolved}, but {resolved} does not export '{sym}' (exports: {available})",
            })
    return findings, local_var_classes


def _check_class_method_calls(
    path: str,
    source: str,
    local_var_classes: dict[str, tuple[str, str]],
    symbol_index: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    if not local_var_classes:
        return []
    cleaned = _strip_comments_preserve_lines(source)
    seen_misses: set[tuple[str, str]] = set()
    findings: list[dict[str, Any]] = []
    for ident, (owner_file, cls_name) in local_var_classes.items():
        cls_info = symbol_index.get(owner_file, {}).get("classes", {}).get(cls_name)
        if not cls_info or cls_info.get("extends"):
            continue
        members = set(cls_info["members"])
        call_pat = re.compile(rf"(?<![.\w$]){re.escape(ident)}\.\s*([A-Za-z_$][\w$]*)\s*\(")
        for match in call_pat.finditer(cleaned):
            method = match.group(1)
            if method in members or (ident, method) in seen_misses:
                continue
            seen_misses.add((ident, method))
            available = ", ".join(sorted(members)[:12]) or "none"
            findings.append({
                "kind": "missing_class_method", "file": path, "line": _line_of(source, match.start()),
                "message": f"{path} calls {ident}.{method}(), which is not defined on {cls_name} in {owner_file} (defined methods: {available})",
            })
    return findings


def _check_missing_element_ids(
    scripts: dict[str, str], files: dict[str, str]
) -> list[dict[str, Any]]:
    everything = "\n".join(files.values())
    if _DYNAMIC_ID_RE.search(everything):
        return []
    reported_ids: set[str] = set()
    findings: list[dict[str, Any]] = []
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
                "kind": "missing_element_id", "file": path, "line": _line_of(source, match.start()),
                "message": f"{path} looks up element #{element_id}, which no page or script defines",
            })
    return findings


def check_browser_bundle(bundle: str) -> list[dict[str, Any]]:
    """Return consistency findings for a ``## FILE`` bundle that ships a page."""
    files = {item["path"]: item["content"] for item in parse_file_tree(bundle)}
    pages = {p: c for p, c in files.items() if p.lower().endswith(_PAGE_SUFFIXES)}
    scripts = {p: c for p, c in files.items() if p.lower().endswith(_JS_SUFFIXES)}
    if not pages:
        return []
    findings: list[dict[str, Any]] = [
        {
            "kind": "truncated_file", "file": trunc["file"], "line": 1,
            "message": f"{trunc['file']} appears truncated or structurally broken ({', '.join(trunc['issues'])})",
        }
        for trunc in scan_bundle_truncation(bundle)
    ]
    findings.extend(_check_html_asset_refs(pages, files))
    findings.extend(_check_case_mismatched_calls(scripts))
    symbol_index = build_bundle_symbol_index(bundle)
    exported_singletons = {
        (mod_path, var_name): (mod_path, cls_name)
        for mod_path, mod_info in symbol_index.items()
        for var_name, cls_name in mod_info["bindings"].items()
        if var_name in mod_info["exports"] and cls_name in mod_info["classes"]
    }
    for path, mod_info in symbol_index.items():
        imp_findings, local_var_classes = _check_single_module_imports(
            path, mod_info, symbol_index, exported_singletons
        )
        findings.extend(imp_findings)
        findings.extend(_check_class_method_calls(path, scripts[path], local_var_classes, symbol_index))
    findings.extend(_check_missing_element_ids(scripts, files))
    return findings

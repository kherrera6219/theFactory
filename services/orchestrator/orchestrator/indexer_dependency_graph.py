"""Symbol/import/call graph construction, test discovery, and dependency annotation."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from defusedxml import ElementTree as ET

from .dependency_provisioner import normalize_package_name
from .indexer_ast_extractors import (
    _SOURCE_CODE_LANGUAGES,
    MAX_STORED_FILE_BYTES,
    _infer_file_language,
)
from .workspace import MissionWorkspace


def _normalize_posix_rel_path(cand: str) -> str:
    norm_parts: list[str] = []
    for part in cand.split("/"):
        if part in {"", "."}:
            continue
        if part == ".." and norm_parts:
            norm_parts.pop()
        elif part != "..":
            norm_parts.append(part)
    return "/".join(norm_parts)


def _resolve_dot_relative(
    src_dir: Path, clean: str, all_paths: set[str]
) -> str | None:
    stripped = re.sub(r"\.(?:js|mjs|cjs)$", "", clean)
    bases = [clean] if stripped == clean else [clean, stripped]
    for base in bases:
        for ext in ("", ".js", ".cjs", ".mjs", ".ts", ".tsx", ".mts", ".jsx", ".py", ".h", ".c", "/index.ts", "/index.tsx", "/index.js"):
            resolved = _normalize_posix_rel_path((src_dir / f"{base}{ext}").as_posix())
            if resolved in all_paths:
                return resolved
    return None


def _resolve_dotted_module(clean: str, all_paths: set[str]) -> str | None:
    rust_norm = re.sub(r"^(?:crate|self|super)::", "", clean).replace("::", "/")
    dotted = rust_norm.replace(".", "/")
    for ext in (".py", ".java", ".cs", ".php", ".h", ".rs", ".kt", ".scala", ".go", "/mod.rs"):
        for candidate in (f"{dotted}{ext}", f"src/{dotted}{ext}"):
            if candidate in all_paths:
                return candidate
        tail = Path(f"{dotted}{ext}").name
        matches = [p for p in all_paths if p == f"{dotted}{ext}" or p.endswith(f"/{tail}")]
        if len(matches) == 1:
            return matches[0]
    return None


def _resolve_relative_import(
    source_path: str, imp: str, all_paths: set[str]
) -> str | None:
    clean = str(imp or "").strip().strip("'\"")
    if not clean:
        return None
    if clean in all_paths:
        return clean
    if clean.startswith("."):
        dot_match = _resolve_dot_relative(Path(source_path).parent, clean, all_paths)
        if dot_match is not None:
            return dot_match
    dotted_match = _resolve_dotted_module(clean, all_paths)
    if dotted_match is not None:
        return dotted_match
    header_matches = [p for p in all_paths if p == clean or p.endswith(f"/{clean}")]
    return sorted(header_matches)[0] if header_matches else None


def build_symbol_graph(file_records: list[dict[str, Any]]) -> dict[str, Any]:
    """Construct cross-file symbol table, import edges, call edges, and hotspot rankings."""
    all_paths = {str(item["path"]) for item in file_records}
    symbol_index: dict[str, list[dict[str, Any]]] = {}
    symbols: list[dict[str, Any]] = []
    import_edges: list[dict[str, Any]] = []
    call_edges: list[dict[str, Any]] = []
    importers_by_path: dict[str, set[str]] = {p: set() for p in all_paths}
    imports_by_path: dict[str, list[str]] = {}
    callers_by_path: dict[str, set[str]] = {p: set() for p in all_paths}
    projection_methods: dict[str, str] = {}

    for rec in file_records:
        path = str(rec["path"])
        projection_methods[path] = str(rec.get("projection_method") or "sliding_window")
        for sym in rec.get("symbols") or []:
            symbols.append(sym)
            short_name = re.split(r"(?:\.|::)", str(sym["name"]))[-1]
            symbol_index.setdefault(short_name, []).append(sym)

    for rec in file_records:
        src = str(rec["path"])
        resolved_targets: list[str] = []
        for imp in rec.get("imports") or []:
            target_path = _resolve_relative_import(src, str(imp), all_paths)
            import_edges.append(
                {
                    "source": src,
                    "import_spec": str(imp),
                    "target": target_path or str(imp),
                    "internal": bool(target_path),
                }
            )
            if target_path and target_path != src:
                importers_by_path.setdefault(target_path, set()).add(src)
                resolved_targets.append(target_path)
        imports_by_path[src] = sorted(set(resolved_targets))

        for callee in rec.get("calls") or []:
            matches = symbol_index.get(str(callee), [])
            for target_sym in matches:
                target_path = str(target_sym["path"])
                if target_path != src:
                    callers_by_path.setdefault(target_path, set()).add(src)
                call_edges.append(
                    {
                        "caller_path": src,
                        "callee_symbol": target_sym["name"],
                        "callee_path": target_path,
                    }
                )

    fan_in_scores: list[dict[str, Any]] = []
    for rec in file_records:
        path = str(rec["path"])
        fan_in = len(importers_by_path.get(path, set()) | callers_by_path.get(path, set()))
        fn_count = len(rec.get("symbols") or [])
        chunk_chars = sum(int(c.get("char_count") or 0) for c in (rec.get("chunks") or []))
        fan_in_scores.append(
            {
                "path": path,
                "language": rec.get("language"),
                "fan_in": fan_in,
                "symbol_count": fn_count,
                "char_count": chunk_chars,
                "score": fan_in * 10 + fn_count * 2 + round(chunk_chars / 2000.0, 2),
            }
        )
    hotspots = sorted(fan_in_scores, key=lambda item: item["score"], reverse=True)[:10]

    return {
        "symbols": symbols,
        "import_edges": import_edges,
        "call_edges": call_edges,
        "imports_by_path": imports_by_path,
        "importers_by_path": {k: sorted(v) for k, v in importers_by_path.items() if v},
        "callers_by_path": {k: sorted(v) for k, v in callers_by_path.items() if v},
        "projection_methods": projection_methods,
        "hotspots": hotspots,
    }


def _read_text_map(ws: MissionWorkspace) -> dict[str, str]:
    contents: dict[str, str] = {}
    for entry in ws.list_files():
        rel = str(entry["path"])
        if int(entry.get("size_bytes") or 0) > MAX_STORED_FILE_BYTES:
            continue
        try:
            text = ws.read_file(rel)
        except OSError:
            continue
        if "\x00" in text:
            continue
        contents[rel] = text
    return contents


def _parse_csproj_metadata(rel_path: str, text: str) -> dict[str, Any]:
    frameworks: list[str] = []
    is_test = False
    target_framework = ""
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        root = None
    if root is not None:
        for elem in root.iter():
            tag = elem.tag.split("}")[-1].lower()
            if tag == "targetframework" and elem.text:
                target_framework = elem.text.strip()
            elif tag == "packagereference":
                inc = str(elem.attrib.get("Include") or "").lower()
                if any(
                    tok in inc
                    for tok in ("xunit", "nunit", "mstest", "microsoft.net.test.sdk")
                ):
                    is_test = True
                    frameworks.append(inc)
    low = text.lower()
    if any(tok in low for tok in ("xunit", "nunit", "mstest", "microsoft.net.test.sdk")):
        is_test = True
    return {
        "path": rel_path,
        "target_framework": target_framework,
        "is_test": is_test,
        "test_packages": sorted(set(frameworks)),
    }


def _load_json_dict(text: str) -> dict[str, Any]:
    try:
        obj = json.loads(text)
    except json.JSONDecodeError:
        return {}
    return obj if isinstance(obj, dict) else {}


def _detect_dotnet_tests(
    non_meta_paths: list[str],
    text_map: dict[str, str],
    frameworks: list[str],
    language_versions: dict[str, str],
    entrypoints: list[str],
    test_files: list[str],
    test_frameworks: list[str],
    suites: list[dict[str, str]],
) -> None:
    csproj_paths = [p for p in non_meta_paths if p.lower().endswith(".csproj")]
    if not csproj_paths:
        return
    cs_tests = [
        p
        for p in non_meta_paths
        if p.lower().endswith(".cs")
        and ("test" in p.lower() or "[fact]" in text_map[p].lower())
    ]
    frameworks.append("dotnet-console")
    for cp in csproj_paths:
        info = _parse_csproj_metadata(cp, text_map[cp])
        if info["target_framework"]:
            language_versions["csharp"] = info["target_framework"]
        if info["is_test"] or cs_tests:
            tfw = "xunit" if "xunit" in text_map[cp].lower() else "dotnet-test"
            test_frameworks.append(tfw)
            suites.append(
                {"language": "csharp", "framework": tfw, "command": f"dotnet test {cp} --nologo"}
            )
    test_files.extend(cs_tests)
    entrypoints.extend(
        p for p in non_meta_paths if p.lower().endswith(".cs") and p not in cs_tests
    )


def _detect_c_make_tests(
    non_meta_paths: list[str],
    text_map: dict[str, str],
    frameworks: list[str],
    language_versions: dict[str, str],
    entrypoints: list[str],
    test_files: list[str],
    test_frameworks: list[str],
    suites: list[dict[str, str]],
) -> None:
    makefiles = [
        p for p in non_meta_paths if Path(p).name.lower() in {"makefile", "gnumakefile"}
    ]
    if not makefiles or not any(Path(p).suffix in {".c", ".h", ".cpp"} for p in non_meta_paths):
        return
    c_tests = [
        p
        for p in non_meta_paths
        if Path(p).suffix in {".c", ".cpp", ".cc"}
        and (Path(p).name.startswith("test_") or "/tests/" in f"/{p.lower()}")
    ]
    mk_text = text_map[makefiles[0]]
    if re.search(r"-std=(c99|gnu99)", mk_text):
        frameworks.append("c99-make")
        language_versions["c"] = "c99"
    else:
        frameworks.append("make-c")
    if re.search(r"^test\s*:", mk_text, re.MULTILINE):
        test_frameworks.append("makefile-test")
        suites.append({"language": "c", "framework": "make-test", "command": "make test"})
    test_files.extend(c_tests)
    entrypoints.extend(p for p in non_meta_paths if p.endswith(".c") and p not in c_tests)


def _node_test_framework(test_script: str) -> str:
    if "vitest" in test_script:
        return "vitest"
    if "jest" in test_script:
        return "jest"
    return "node-test"


def _detect_node_tests(
    non_meta_paths: list[str],
    text_map: dict[str, str],
    frameworks: list[str],
    language_versions: dict[str, str],
    entrypoints: list[str],
    test_files: list[str],
    test_frameworks: list[str],
    suites: list[dict[str, str]],
) -> None:
    pkg_paths = [p for p in non_meta_paths if Path(p).name == "package.json"]
    if not pkg_paths:
        return
    js_tests = [
        p
        for p in non_meta_paths
        if Path(p).suffix in {".js", ".cjs", ".mjs", ".ts", ".tsx"}
        and (
            ".test." in p.lower()
            or ".spec." in p.lower()
            or p.lower().startswith(("test/", "tests/"))
        )
    ]
    for pkg_p in pkg_paths:
        pkg_obj = _load_json_dict(text_map[pkg_p])
        if not pkg_obj:
            continue
        raw_deps = pkg_obj.get("dependencies")
        raw_dev_deps = pkg_obj.get("devDependencies")
        deps = {
            **(raw_deps if isinstance(raw_deps, dict) else {}),
            **(raw_dev_deps if isinstance(raw_dev_deps, dict) else {}),
        }
        raw_scripts = pkg_obj.get("scripts")
        scripts: dict[str, Any] = raw_scripts if isinstance(raw_scripts, dict) else {}
        main_entry = str(pkg_obj.get("main") or "").strip()
        if main_entry and main_entry in non_meta_paths:
            entrypoints.append(main_entry)
        if "express" in {str(k).lower() for k in deps}:
            is_esm = str(pkg_obj.get("type") or "").lower() == "module"
            frameworks.append("express-esm" if is_esm else "express-commonjs")
            ver = str(deps.get("express") or "").strip()
            if ver:
                language_versions["express"] = ver
        test_script = str(scripts.get("test") or "").strip()
        if test_script and "no test specified" not in test_script.lower():
            pkg_dir = Path(pkg_p).parent.as_posix()
            cmd = test_script if pkg_dir in {"", "."} else f"cd {pkg_dir} && {test_script}"
            tfw = _node_test_framework(test_script)
            test_frameworks.append(tfw)
            suites.append({"language": "javascript", "framework": tfw, "command": cmd})
        elif js_tests:
            test_frameworks.append("node-test")
            suites.append(
                {"language": "javascript", "framework": "node-test", "command": f"node {js_tests[0]}"}
            )
        test_files.extend(js_tests)


def _detect_java_maven_tests(
    non_meta_paths: list[str],
    text_map: dict[str, str],
    frameworks: list[str],
    language_versions: dict[str, str],
    entrypoints: list[str],
    test_files: list[str],
    test_frameworks: list[str],
    suites: list[dict[str, str]],
) -> None:
    pom_paths = [p for p in non_meta_paths if Path(p).name == "pom.xml"]
    if not pom_paths:
        return
    java_tests = [
        p
        for p in non_meta_paths
        if p.endswith(".java")
        and ("src/test/" in p or p.endswith(("Test.java", "Tests.java")))
    ]
    for pom_p in pom_paths:
        pom_text = text_map[pom_p]
        is_java8 = "1.8" in pom_text or ">8<" in pom_text
        frameworks.append("maven-java8" if is_java8 else "maven")
        if is_java8:
            language_versions["java"] = "1.8"
        if "junit" in pom_text.lower() or java_tests:
            test_frameworks.append("junit")
        pom_dir = Path(pom_p).parent.as_posix()
        cmd = "mvn -q test" if pom_dir in {"", "."} else f"cd {pom_dir} && mvn -q test"
        suites.append({"language": "java", "framework": "junit", "command": cmd})
        test_files.extend(java_tests)
        entrypoints.extend(
            p for p in non_meta_paths if p.endswith(".java") and "src/main/" in p
        )


def _detect_php_composer_tests(
    non_meta_paths: list[str],
    text_map: dict[str, str],
    frameworks: list[str],
    language_versions: dict[str, str],
    entrypoints: list[str],
    test_files: list[str],
    test_frameworks: list[str],
    suites: list[dict[str, str]],
) -> None:
    composer_paths = [p for p in non_meta_paths if Path(p).name == "composer.json"]
    if not composer_paths:
        return
    php_tests = [
        p
        for p in non_meta_paths
        if p.endswith(".php")
        and (p.lower().startswith("tests/") or p.endswith("Test.php"))
    ]
    for comp_p in composer_paths:
        comp_obj = _load_json_dict(text_map[comp_p])
        raw_req = comp_obj.get("require")
        req: dict[str, Any] = raw_req if isinstance(raw_req, dict) else {}
        raw_req_dev = comp_obj.get("require-dev")
        req_dev: dict[str, Any] = raw_req_dev if isinstance(raw_req_dev, dict) else {}
        php_ver = str(req.get("php") or "")
        frameworks.append("composer-php7" if "7" in php_ver else "composer")
        if php_ver:
            language_versions["php"] = php_ver
        all_req_keys = {str(k).lower() for k in {**req, **req_dev}}
        if "phpunit/phpunit" in all_req_keys or php_tests:
            test_frameworks.append("phpunit")
            test_dir = "tests" if any(p.startswith("tests/") for p in php_tests) else ""
            suites.append(
                {
                    "language": "php",
                    "framework": "phpunit",
                    "command": f"vendor/bin/phpunit {test_dir}".strip(),
                }
            )
        test_files.extend(php_tests)
        entrypoints.extend(
            p for p in non_meta_paths if p.endswith(".php") and p not in php_tests
        )


def _detect_python_tests(
    non_meta_paths: list[str],
    text_map: dict[str, str],
    frameworks: list[str],
    entrypoints: list[str],
    test_files: list[str],
    test_frameworks: list[str],
    suites: list[dict[str, str]],
) -> None:
    py_files = [p for p in non_meta_paths if Path(p).suffix == ".py"]
    if not py_files:
        return
    py_tests = [
        p
        for p in py_files
        if Path(p).name.startswith("test_")
        or Path(p).name.endswith("_test.py")
        or p.startswith("tests/")
    ]
    py_src = [p for p in py_files if p not in py_tests]
    combined_py = "\n".join(text_map[p] for p in py_files)
    for pattern, fw in (
        (r"(?:from\s+flask\s+import|import\s+flask\b)", "flask"),
        (r"(?:from\s+fastapi\s+import|import\s+fastapi\b)", "fastapi"),
        (r"(?:from\s+django|import\s+django\b)", "django"),
        (r"\bargparse\b", "python-argparse"),
    ):
        if re.search(pattern, combined_py):
            frameworks.append(fw)
            break
    entrypoints.extend(cand for cand in ("app.py", "main.py", "cli.py", "server.py") if cand in py_src)
    if not entrypoints and py_src:
        entrypoints.append(py_src[0])
    if py_tests:
        test_frameworks.append("pytest")
        cmd = (
            f"python -m pytest -q {py_tests[0]}"
            if len(py_tests) == 1 and "/" not in py_tests[0]
            else "python -m pytest -q"
        )
        suites.append({"language": "python", "framework": "pytest", "command": cmd})
        test_files.extend(py_tests)


def _detect_go_tests(
    non_meta_paths: list[str],
    frameworks: list[str],
    entrypoints: list[str],
    test_files: list[str],
    test_frameworks: list[str],
    suites: list[dict[str, str]],
) -> None:
    go_mods = [p for p in non_meta_paths if Path(p).name == "go.mod"]
    go_tests = [p for p in non_meta_paths if p.endswith("_test.go")]
    if not go_mods and not go_tests:
        return
    if not go_mods:
        frameworks.append("go-stdlib")
    mod_dirs = sorted({Path(gm).parent.as_posix() for gm in go_mods}) or ["."]
    for gdir in mod_dirs:
        dir_has_tests = any(
            (t.startswith(f"{gdir}/") if gdir != "." else "/" not in t) for t in go_tests
        )
        if dir_has_tests or go_mods:
            test_frameworks.append("go-test")
            cmd = "go test ./..." if gdir in {"", "."} else f"cd {gdir} && go test ./..."
            suites.append({"language": "go", "framework": "go-test", "command": cmd})
    test_files.extend(go_tests)
    entrypoints.extend(
        p
        for p in non_meta_paths
        if p.endswith(".go") and not p.endswith("_test.go") and p not in entrypoints
    )


def _choose_primary_language(
    non_meta_paths: list[str], language_counts: dict[str, int]
) -> str:
    if not language_counts:
        return "unknown"
    root_lang_counts: dict[str, int] = {}
    for rel in non_meta_paths:
        lang = _infer_file_language(rel)
        if lang in _SOURCE_CODE_LANGUAGES and Path(rel).suffix:
            weight = 3 if "/" not in rel else (1 if rel.startswith("reference_") else 2)
            root_lang_counts[lang] = root_lang_counts.get(lang, 0) + weight
    return sorted(root_lang_counts.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]


def discover_workspace_tests(
    ws: MissionWorkspace,
    files_by_path: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Detect frameworks, entrypoints, test files, and test commands from repo contents."""
    text_map = files_by_path if files_by_path is not None else _read_text_map(ws)
    non_meta_paths = [
        p
        for p in sorted(text_map)
        if Path(p).name.lower() not in {"benchmark.yaml", "license", "license.txt"}
    ]
    language_counts: dict[str, int] = {}
    for rel in non_meta_paths:
        lang = _infer_file_language(rel)
        if lang in _SOURCE_CODE_LANGUAGES and Path(rel).suffix:
            language_counts[lang] = language_counts.get(lang, 0) + 1

    frameworks: list[str] = []
    language_versions: dict[str, str] = {}
    entrypoints: list[str] = []
    test_files: list[str] = []
    test_frameworks: list[str] = []
    suites: list[dict[str, str]] = []

    _detect_dotnet_tests(non_meta_paths, text_map, frameworks, language_versions, entrypoints, test_files, test_frameworks, suites)
    _detect_c_make_tests(non_meta_paths, text_map, frameworks, language_versions, entrypoints, test_files, test_frameworks, suites)
    _detect_node_tests(non_meta_paths, text_map, frameworks, language_versions, entrypoints, test_files, test_frameworks, suites)
    _detect_java_maven_tests(non_meta_paths, text_map, frameworks, language_versions, entrypoints, test_files, test_frameworks, suites)
    _detect_php_composer_tests(non_meta_paths, text_map, frameworks, language_versions, entrypoints, test_files, test_frameworks, suites)
    _detect_python_tests(non_meta_paths, text_map, frameworks, entrypoints, test_files, test_frameworks, suites)
    _detect_go_tests(non_meta_paths, frameworks, entrypoints, test_files, test_frameworks, suites)

    ordered_commands = list(
        dict.fromkeys(suite["command"].strip() for suite in suites if suite["command"].strip())
    )
    unique_frameworks = list(dict.fromkeys(frameworks))
    return {
        "primary_language": _choose_primary_language(non_meta_paths, language_counts),
        "detected_languages": sorted(language_counts),
        "language_versions": language_versions,
        "frameworks": unique_frameworks,
        "source_framework": unique_frameworks[0] if unique_frameworks else None,
        "entrypoints": list(dict.fromkeys(entrypoints))[:12],
        "has_tests": bool(test_files or suites),
        "test_files": sorted(set(test_files)),
        "test_frameworks": list(dict.fromkeys(test_frameworks)),
        "test_framework": test_frameworks[0] if test_frameworks else None,
        "test_command": " && ".join(ordered_commands) if ordered_commands else None,
        "suites": suites,
    }


def _annotate_dependencies(
    deps: list[dict[str, Any]],
    *,
    language_versions: dict[str, str],
) -> list[dict[str, Any]]:
    """Annotate parsed dependencies with lightweight EOL / legacy flags."""
    annotated: list[dict[str, Any]] = []
    is_php7 = "php" in language_versions and language_versions["php"].startswith(("^7", "7"))
    for dep in deps:
        name = normalize_package_name(str(dep.get("name") or ""))
        ver = str(dep.get("version") or "latest")
        flags: list[str] = []
        if (name == "php" or is_php7) and name in {"php", "phpunit", "phpunit/phpunit"}:
            flags.append("legacy_php7_eol")
        if name == "flask" and ver.startswith(("0.", "1.")):
            flags.append("legacy_eol")
        if name == "log4j" or "log4j-core" in name:
            flags.append("check_cve_2021_44228")
        if name == "express" and ver.startswith(("^3", "3.")):
            flags.append("legacy_eol")
        annotated.append({**dep, "risk_flags": flags})
    return annotated

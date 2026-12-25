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


def _resolve_relative_import(
    source_path: str, imp: str, all_paths: set[str]
) -> str | None:
    clean = str(imp or "").strip().strip("'\"")
    if not clean:
        return None
    if clean in all_paths:
        return clean
    src_dir = Path(source_path).parent
    if clean.startswith("."):
        for ext in ("", ".js", ".cjs", ".mjs", ".ts", ".py", ".h", ".c"):
            cand = (src_dir / f"{clean}{ext}").as_posix()
            # normalize ../ segments
            norm_parts: list[str] = []
            for part in cand.split("/"):
                if part in {"", "."}:
                    continue
                if part == ".." and norm_parts:
                    norm_parts.pop()
                elif part != "..":
                    norm_parts.append(part)
            resolved = "/".join(norm_parts)
            if resolved in all_paths:
                return resolved
    dotted = clean.replace(".", "/")
    for ext in (".py", ".java", ".cs", ".php", ".h"):
        candidate = f"{dotted}{ext}"
        if candidate in all_paths:
            return candidate
        tail = Path(candidate).name
        matches = [p for p in all_paths if p == candidate or p.endswith(f"/{tail}")]
        if len(matches) == 1:
            return matches[0]
    header_matches = [p for p in all_paths if p == clean or p.endswith(f"/{clean}")]
    if header_matches:
        return sorted(header_matches)[0]
    return None


def build_symbol_graph(file_records: list[dict[str, Any]]) -> dict[str, Any]:
    """Construct cross-file symbol table, import edges, call edges, and hotspot rankings."""
    all_paths = {str(item["path"]) for item in file_records}
    symbol_index: dict[str, list[dict[str, Any]]] = {}
    symbols: list[dict[str, Any]] = []
    import_edges: list[dict[str, str]] = []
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
            short_name = str(sym["name"]).split(".")[-1]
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


def discover_workspace_tests(
    ws: MissionWorkspace,
    files_by_path: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Detect frameworks, entrypoints, test files, and test commands from repo contents."""
    text_map = files_by_path if files_by_path is not None else _read_text_map(ws)
    all_paths = sorted(text_map)
    non_meta_paths = [
        p
        for p in all_paths
        if Path(p).name.lower() not in {"benchmark.yaml", "license", "license.txt"}
    ]

    language_counts: dict[str, int] = {}
    for rel in non_meta_paths:
        lang = _infer_file_language(rel)
        if lang in _SOURCE_CODE_LANGUAGES and Path(rel).suffix:
            language_counts[lang] = language_counts.get(lang, 0) + 1
    detected_languages = sorted(language_counts)

    frameworks: list[str] = []
    language_versions: dict[str, str] = {}
    entrypoints: list[str] = []
    test_files: list[str] = []
    test_frameworks: list[str] = []
    suites: list[dict[str, str]] = []

    # 1. C# / .NET
    csproj_paths = [p for p in non_meta_paths if p.lower().endswith(".csproj")]
    cs_tests = [
        p
        for p in non_meta_paths
        if p.lower().endswith(".cs")
        and ("test" in p.lower() or "[fact]" in text_map[p].lower())
    ]
    if csproj_paths:
        frameworks.append("dotnet-console")
        for cp in csproj_paths:
            info = _parse_csproj_metadata(cp, text_map[cp])
            if info["target_framework"]:
                language_versions["csharp"] = info["target_framework"]
            if info["is_test"] or cs_tests:
                tfw = "xunit" if "xunit" in text_map[cp].lower() else "dotnet-test"
                test_frameworks.append(tfw)
                cmd = f"dotnet test {cp} --nologo"
                suites.append({"language": "csharp", "framework": tfw, "command": cmd})
        test_files.extend(cs_tests)
        entrypoints.extend(
            p for p in non_meta_paths if p.lower().endswith(".cs") and p not in cs_tests
        )

    # 2. C / Makefile / CMake
    makefiles = [
        p for p in non_meta_paths if Path(p).name.lower() in {"makefile", "gnumakefile"}
    ]
    c_tests = [
        p
        for p in non_meta_paths
        if Path(p).suffix in {".c", ".cpp", ".cc"}
        and (Path(p).name.startswith("test_") or "/tests/" in f"/{p.lower()}")
    ]
    if makefiles and any(Path(p).suffix in {".c", ".h", ".cpp"} for p in non_meta_paths):
        mk_text = text_map[makefiles[0]]
        if re.search(r"-std=(c99|gnu99)", mk_text):
            frameworks.append("c99-make")
            language_versions["c"] = "c99"
        else:
            frameworks.append("make-c")
        if re.search(r"^test\s*:", mk_text, re.MULTILINE):
            test_frameworks.append("makefile-test")
            suites.append(
                {"language": "c", "framework": "make-test", "command": "make test"}
            )
        test_files.extend(c_tests)
        entrypoints.extend(
            p for p in non_meta_paths if p.endswith(".c") and p not in c_tests
        )

    # 3. Node / JavaScript / TypeScript
    pkg_paths = [p for p in non_meta_paths if Path(p).name == "package.json"]
    js_tests = [
        p
        for p in non_meta_paths
        if Path(p).suffix in {".js", ".cjs", ".mjs", ".ts", ".tsx"}
        and (
            ".test." in p.lower()
            or ".spec." in p.lower()
            or p.lower().startswith("test/")
            or p.lower().startswith("tests/")
        )
    ]
    for pkg_p in pkg_paths:
        try:
            pkg_obj = json.loads(text_map[pkg_p])
        except json.JSONDecodeError:
            pkg_obj = {}
        if not isinstance(pkg_obj, dict):
            continue
        raw_deps = pkg_obj.get("dependencies")
        raw_dev_deps = pkg_obj.get("devDependencies")
        deps = {
            **(raw_deps if isinstance(raw_deps, dict) else {}),
            **(raw_dev_deps if isinstance(raw_dev_deps, dict) else {}),
        }
        scripts = pkg_obj.get("scripts") if isinstance(pkg_obj.get("scripts"), dict) else {}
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
            if "vitest" in test_script:
                tfw = "vitest"
            elif "jest" in test_script:
                tfw = "jest"
            else:
                tfw = "node-test"
            test_frameworks.append(tfw)
            suites.append({"language": "javascript", "framework": tfw, "command": cmd})
        elif js_tests:
            test_frameworks.append("node-test")
            suites.append(
                {
                    "language": "javascript",
                    "framework": "node-test",
                    "command": f"node {js_tests[0]}",
                }
            )
        test_files.extend(js_tests)

    # 4. Java / Maven / Gradle
    pom_paths = [p for p in non_meta_paths if Path(p).name == "pom.xml"]
    java_tests = [
        p
        for p in non_meta_paths
        if p.endswith(".java")
        and ("src/test/" in p or p.endswith("Test.java") or p.endswith("Tests.java"))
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

    # 5. PHP / Composer
    composer_paths = [p for p in non_meta_paths if Path(p).name == "composer.json"]
    php_tests = [
        p
        for p in non_meta_paths
        if p.endswith(".php")
        and (p.lower().startswith("tests/") or p.endswith("Test.php"))
    ]
    for comp_p in composer_paths:
        try:
            comp_obj = json.loads(text_map[comp_p])
        except json.JSONDecodeError:
            comp_obj = {}
        req = comp_obj.get("require") if isinstance(comp_obj.get("require"), dict) else {}
        raw_req_dev = comp_obj.get("require-dev")
        req_dev = raw_req_dev if isinstance(raw_req_dev, dict) else {}
        php_ver = str(req.get("php") or "")
        if "7" in php_ver:
            frameworks.append("composer-php7")
            language_versions["php"] = php_ver
        else:
            frameworks.append("composer")
            if php_ver:
                language_versions["php"] = php_ver
        all_req_keys = {str(k).lower() for k in {**req, **req_dev}}
        has_phpunit = "phpunit/phpunit" in all_req_keys or bool(php_tests)
        if has_phpunit:
            test_frameworks.append("phpunit")
            test_dir = "tests" if any(p.startswith("tests/") for p in php_tests) else ""
            cmd = f"vendor/bin/phpunit {test_dir}".strip()
            suites.append({"language": "php", "framework": "phpunit", "command": cmd})
        test_files.extend(php_tests)
        entrypoints.extend(
            p for p in non_meta_paths if p.endswith(".php") and p not in php_tests
        )

    # 6. Python
    py_files = [p for p in non_meta_paths if Path(p).suffix == ".py"]
    py_tests = [
        p
        for p in py_files
        if Path(p).name.startswith("test_")
        or Path(p).name.endswith("_test.py")
        or p.startswith("tests/")
    ]
    py_src = [p for p in py_files if p not in py_tests]
    if py_files:
        combined_py = "\n".join(text_map[p] for p in py_files)
        if re.search(r"(?:from\s+flask\s+import|import\s+flask\b)", combined_py):
            frameworks.append("flask")
        elif re.search(r"(?:from\s+fastapi\s+import|import\s+fastapi\b)", combined_py):
            frameworks.append("fastapi")
        elif re.search(r"(?:from\s+django|import\s+django\b)", combined_py):
            frameworks.append("django")
        elif re.search(r"\bargparse\b", combined_py):
            frameworks.append("python-argparse")
        for cand in ("app.py", "main.py", "cli.py", "server.py"):
            if cand in py_src:
                entrypoints.append(cand)
        if not entrypoints and py_src:
            entrypoints.append(py_src[0])
        if py_tests:
            test_frameworks.append("pytest")
            if len(py_tests) == 1 and "/" not in py_tests[0]:
                cmd = f"python -m pytest -q {py_tests[0]}"
            else:
                cmd = "python -m pytest -q"
            suites.append({"language": "python", "framework": "pytest", "command": cmd})
            test_files.extend(py_tests)

    # 7. Go modules (including nested reference_go/ in PORT benchmarks)
    go_mods = [p for p in non_meta_paths if Path(p).name == "go.mod"]
    go_tests = [p for p in non_meta_paths if p.endswith("_test.go")]
    if go_mods or go_tests:
        if not go_mods:
            frameworks.append("go-stdlib")
        mod_dirs = sorted({Path(gm).parent.as_posix() for gm in go_mods}) or ["."]
        for gdir in mod_dirs:
            dir_has_tests = any(
                (t.startswith(f"{gdir}/") if gdir != "." else "/" not in t)
                for t in go_tests
            )
            if dir_has_tests or go_mods:
                test_frameworks.append("go-test")
                cmd = "go test ./..." if gdir in {"", "."} else f"cd {gdir} && go test ./..."
                suites.append({"language": "go", "framework": "go-test", "command": cmd})
        test_files.extend(go_tests)
        for p in non_meta_paths:
            if p.endswith(".go") and not p.endswith("_test.go") and p not in entrypoints:
                entrypoints.append(p)

    # Choose primary language: prefer root/majority source language (Python > reference_go/).
    primary_language = "unknown"
    if language_counts:
        root_lang_counts: dict[str, int] = {}
        for rel in non_meta_paths:
            lang = _infer_file_language(rel)
            if lang in _SOURCE_CODE_LANGUAGES and Path(rel).suffix:
                weight = 3 if "/" not in rel else (1 if rel.startswith("reference_") else 2)
                root_lang_counts[lang] = root_lang_counts.get(lang, 0) + weight
        primary_language = sorted(
            root_lang_counts.items(),
            key=lambda kv: (-kv[1], kv[0]),
        )[0][0]

    ordered_commands: list[str] = []
    for suite in suites:
        cmd = suite["command"].strip()
        if cmd and cmd not in ordered_commands:
            ordered_commands.append(cmd)
    test_command = " && ".join(ordered_commands) if ordered_commands else None

    unique_frameworks = list(dict.fromkeys(frameworks))
    return {
        "primary_language": primary_language,
        "detected_languages": detected_languages,
        "language_versions": language_versions,
        "frameworks": unique_frameworks,
        "source_framework": unique_frameworks[0] if unique_frameworks else None,
        "entrypoints": list(dict.fromkeys(entrypoints))[:12],
        "has_tests": bool(test_files or suites),
        "test_files": sorted(set(test_files)),
        "test_frameworks": list(dict.fromkeys(test_frameworks)),
        "test_framework": test_frameworks[0] if test_frameworks else None,
        "test_command": test_command,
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

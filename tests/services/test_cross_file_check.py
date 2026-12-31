"""Cross-file consistency check for generated browser-app bundles."""

from __future__ import annotations

import asyncio
import importlib
from types import SimpleNamespace

from orchestrator.cross_file_check import check_browser_bundle

rqca_agent = importlib.import_module("orchestrator.rqca_agent")

PAGE = (
    "## FILE index.html\n"
    "<div id=\"hud-score\"></div><canvas id=\"game\"></canvas>\n"
    "<script src=\"js/entities.js\"></script>\n"
    "<script src=\"js/game.js\"></script>\n"
)
ENTITIES = (
    "## FILE js/entities.js\n"
    "class Hero {\n"
    "  gainXp(amount) { this.xp += amount; }\n"
    "  update(dt) {}\n"
    "}\n"
    "window.Hero = Hero;\n"
)


def _kinds(bundle: str) -> list[str]:
    return [f["kind"] for f in check_browser_bundle(bundle)]


def test_consistent_bundle_has_no_findings() -> None:
    game = (
        "## FILE js/game.js\n"
        "const hero = new Hero();\n"
        "hero.gainXp(5);\nhero.update(1);\n"
        "document.getElementById('hud-score').textContent = '0';\n"
        "document.querySelector('#game').getContext('2d');\n"
        "console.log(Math.max(1, 2)); [1].map((x) => x).forEach(() => {});\n"
    )
    assert check_browser_bundle(PAGE + ENTITIES + game) == []


def test_case_mismatched_call_names_both_files_and_the_line() -> None:
    """Dungeon Chomp: game.js called hero.gainXP(), entities.js defined gainXp()."""
    game = "## FILE js/game.js\nconst hero = new Hero();\n\nhero.gainXP(5);\n"
    findings = check_browser_bundle(PAGE + ENTITIES + game)
    assert len(findings) == 1
    finding = findings[0]
    assert finding["kind"] == "case_mismatched_call"
    assert finding["file"] == "js/game.js" and finding["line"] == 3
    assert "gainXP" in finding["message"] and "js/entities.js defines gainXp()" in finding["message"]


def test_missing_local_script_is_reported_and_remote_ones_ignored() -> None:
    page = (
        "## FILE index.html\n"
        "<script src=\"https://cdn.example/lib.js\"></script>\n"
        "<script src=\"js/config.js?v=2\"></script>\n"
        "<script src=\"js/entities.js\"></script>\n"
    )
    findings = check_browser_bundle(page + ENTITIES)
    assert [f["kind"] for f in findings] == ["missing_script"]
    assert "js/config.js" in findings[0]["message"]


def test_missing_element_id_is_reported() -> None:
    game = "## FILE js/game.js\ndocument.getElementById('hud-lives').textContent = '3';\n"
    findings = check_browser_bundle(PAGE + ENTITIES + game)
    assert [f["kind"] for f in findings] == ["missing_element_id"]
    assert "#hud-lives" in findings[0]["message"]


def test_ids_created_in_script_or_built_dynamically_are_not_reported() -> None:
    created = (
        "## FILE js/game.js\n"
        "const el = document.createElement('div'); el.setAttribute('id', 'toast');\n"
        "document.getElementById('toast');\n"
    )
    assert _kinds(PAGE + ENTITIES + created) == []
    dynamic = (
        "## FILE js/game.js\n"
        "list.innerHTML = names.map((n) => `<b id=\"stat-${n}\"></b>`).join('');\n"
        "document.getElementById('stat-gold');\n"
    )
    assert _kinds(PAGE + ENTITIES + dynamic) == []


def test_bundle_without_a_page_is_not_checked() -> None:
    assert check_browser_bundle(ENTITIES + "## FILE js/game.js\nhero.gainXP(1);\n") == []


def test_runtime_qc_fails_on_findings_before_anything_executes(monkeypatch) -> None:
    async def _must_not_run(**_kwargs):
        raise AssertionError("nothing should execute when the static check fails")

    monkeypatch.setattr(rqca_agent, "_maybe_browser_smoke", _must_not_run)
    monkeypatch.setattr(rqca_agent, "_run_runtime_qc_core", _must_not_run)
    game = "## FILE js/game.js\nconst hero = new Hero();\nhero.gainXP(5);\n"
    report = asyncio.run(
        rqca_agent.run_runtime_qc(
            mission_id="mission-xfile",
            generated_output={"filename": "js_game.js", "generated_code": PAGE + ENTITIES + game},
            testdata_manifest={},
            integration_tests=None,
            language="javascript",
            settings=SimpleNamespace(),
        )
    )
    assert report["verdict"] == "FAIL" and report["passed"] is False
    assert report["verified_scope"] == "cross-file-consistency"
    assert "js/game.js:2: js/game.js calls .gainXP()" in report["stderr_preview"]
    assert report["cross_file_findings"][0]["kind"] == "case_mismatched_call"


def test_braces_inside_strings_do_not_end_a_body() -> None:
    from orchestrator import cross_file_check

    source = "{ a = '}'; b = \"\\\"}\"; { c } } tail"
    assert cross_file_check._extract_brace_body(source, 0) == source[1 : source.rindex("}")]


def test_import_clause_default_and_named_parts() -> None:
    from orchestrator import cross_file_check

    parse = cross_file_check._parse_import_clause
    assert parse("Main, { one, type Two }")[0] == "Main"
    assert parse("{ one }")[0] is None
    assert parse("not-a-name, { one }")[0] is None


def test_export_lists_from_packages_are_not_local_exports() -> None:
    from orchestrator import cross_file_check

    collect = cross_file_check._collect_export_list_names
    assert collect("export { a, b as c };") == {"a", "c"}
    assert collect("export { d } from './local';") == {"d"}
    assert collect("export { e } from 'package';") == set()

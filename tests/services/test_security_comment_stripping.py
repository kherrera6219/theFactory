"""The static security audit skips comments without ever hiding code that runs."""

from __future__ import annotations

import pytest
from orchestrator.security_engineering import _strip_code_comments, static_security_crypto_audit


def _rules(path: str, content: str) -> set[str]:
    report = static_security_crypto_audit(
        {"files": [{"path": path, "content": content}]}, language="typescript"
    )
    return {finding["rule"] for finding in report["findings"]}


@pytest.mark.parametrize(
    ("path", "content"),
    [
        pytest.param("a.tsx", "<p>Don't</p>\nconst u='http://x'; eval(z)\n", id="jsx-apostrophe"),
        pytest.param("a.tsx", "<p>Don't</p>; const u='http://x'; eval(z)\n", id="jsx-same-line"),
        pytest.param("a.js", "const r=/['\"]/;\nconst u='http://x'; eval(z)\n", id="regex-quote"),
        pytest.param("a.js", "s.replace(/\\//g, ''); eval(z)\n", id="regex-escaped-slash"),
        pytest.param("a.tsx", "<a>http://x</a>; eval(z)\n", id="url-in-jsx-text"),
        pytest.param("a.tsx", "<p>a // b</p>; eval(z)\n", id="slashes-in-jsx-text"),
        pytest.param("a.js", "const g='src/ /*'; eval(z); const h='*/'\n", id="glob-in-string"),
        pytest.param("a.js", "const t=`\n// ${eval(z)}\n`;\n", id="template-expression"),
        pytest.param("a.js", "const t=`\n// x`; eval(z)\n", id="template-end"),
        pytest.param("a.js", "/* never closed\neval(z)\n", id="unclosed-block"),
        pytest.param("a.js", "/* note */ eval(z)\n", id="code-after-block"),
        pytest.param("a.py", "s = '#'; eval(z)\n", id="python-hash-in-string"),
        pytest.param("a.py", 's = """\n# x """; eval(z)\n', id="python-docstring-end"),
        pytest.param("a.html", "// eval(z)\n", id="unknown-file-type"),
    ],
)
def test_code_that_runs_is_never_hidden(path: str, content: str) -> None:
    assert "CODE-EVAL" in _rules(path, content)


@pytest.mark.parametrize(
    ("path", "content"),
    [
        pytest.param("a.ts", "// don't use eval(x)\n", id="line"),
        pytest.param("a.ts", "run(); // not eval(x)\n", id="trailing"),
        pytest.param("a.ts", "/**\n * Avoids `eval(x)`.\n */\nrun();\n", id="jsdoc"),
        pytest.param("a.tsx", "<p>Don't</p>\n{/* no eval(x) */}\n", id="jsx-comment"),
        pytest.param("a.ts", "const t=`a`;\n// no eval(x)\n", id="after-template"),
        pytest.param("a.py", "run()  # don't eval(x)\n", id="python"),
    ],
)
def test_comments_do_not_raise_findings(path: str, content: str) -> None:
    assert _rules(path, content) == set()


def test_blanking_keeps_length_and_line_numbers() -> None:
    source = "/* a\r\n b */ x\n// c\ny\n"
    stripped = _strip_code_comments(source, "a.ts")
    assert len(stripped) == len(source)
    assert stripped.count("\n") == source.count("\n")
    assert stripped.split() == ["x", "y"]

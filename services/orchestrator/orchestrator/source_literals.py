"""Skip JSX elements and Rust literals while checking that a source file is complete.

``file_tree`` counts brackets and quotes to spot files that were cut off. An apostrophe in
JSX text (``<p>Don't</p>``) or a Rust lifetime (``&'a str``) is not an open string, so both
need to be stepped over as a unit.
"""

from __future__ import annotations

import re
from collections.abc import Callable

_JSX_TAG_NAME_RE = re.compile(r"[A-Za-z_$][\w$.:-]*")
_RUST_CHAR_RE = re.compile(r"'(?:\\(?:u\{[0-9A-Fa-f_]+\}|x[0-9A-Fa-f]{2}|.)|[^\\'\n])'")
_RUST_RAW_STRING_RE = re.compile(r'(#*)"')
RUST_RAW_PREFIXES = frozenset({"r", "br", "cr"})

SkipExpression = Callable[[str, int], tuple[int, bool]]


def skip_rust_quote(text: str, start: int) -> int:
    """Step over a character literal, or over just the ``'`` that opens a lifetime."""
    match = _RUST_CHAR_RE.match(text, start)
    return match.end() if match else start + 1


def skip_rust_raw_string(text: str, start: int) -> tuple[int, bool] | None:
    """Step over ``#"..."#`` after an ``r`` prefix; ``None`` when no raw string starts here."""
    match = _RUST_RAW_STRING_RE.match(text, start)
    if match is None:
        return None
    end = text.find('"' + match.group(1), match.end())
    return (len(text), False) if end == -1 else (end + 1 + len(match.group(1)), True)


def _skip_jsx_tag(text: str, i: int, skip_expression: SkipExpression) -> tuple[int, bool, bool]:
    """Step over a tag's attributes; return ``(next, closed, self_closing)``."""
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == ">":
            return i + 1, True, text[i - 1] == "/"
        if ch in "\"'":
            end = text.find(ch, i + 1)
            if end == -1:
                return n, False, False
            i = end + 1
        elif ch == "{":
            i, closed = skip_expression(text, i + 1)
            if not closed:
                return n, False, False
        else:
            i += 1
    return n, False, False


def _is_jsx_start(text: str, start: int) -> str | None:
    """Return the closing tag to expect, ``""`` for a self-closing-only tag, or ``None``."""
    if text.startswith("<>", start):
        return "</>"
    match = _JSX_TAG_NAME_RE.match(text, start + 1)
    if match is None:
        return None
    return f"</{match.group(0)}"


def skip_jsx_element(
    text: str, start: int, skip_expression: SkipExpression
) -> tuple[int, bool] | None:
    """Step over the JSX element at ``start``.

    Returns ``None`` when this is not JSX after all (a TypeScript generic, for example), so
    the caller carries on with ordinary bracket counting.
    """
    closing = _is_jsx_start(text, start)
    if closing is None:
        return None
    if closing == "</>":
        i, self_closing = start + 2, False
    else:
        i, closed, self_closing = _skip_jsx_tag(text, start + len(closing) - 1, skip_expression)
        if not closed:
            return None
    if self_closing:
        return i, True
    if closing not in text[i:]:
        return None
    return _skip_jsx_children(text, i, skip_expression)


def _skip_jsx_children(text: str, i: int, skip_expression: SkipExpression) -> tuple[int, bool]:
    n = len(text)
    depth = 1
    while i < n:
        ch = text[i]
        if ch == "{":
            i, closed = skip_expression(text, i + 1)
            if not closed:
                return n, False
        elif text.startswith("</", i):
            end = text.find(">", i)
            if end == -1:
                return n, False
            i = end + 1
            depth -= 1
            if depth == 0:
                return i, True
        elif text.startswith("<>", i):
            i += 2
            depth += 1
        elif ch == "<" and _JSX_TAG_NAME_RE.match(text, i + 1):
            i, closed, self_closing = _skip_jsx_tag(text, i + 1, skip_expression)
            if not closed:
                return n, False
            depth += 0 if self_closing else 1
        else:
            i += 1
    return n, False

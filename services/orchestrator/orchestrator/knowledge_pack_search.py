"""Document chunking and deterministic weighted lexical ranking for Knowledge Lake packs."""

from __future__ import annotations

import re
from collections import Counter
from typing import Any

from .knowledge_pack_catalog import PARSER_VERSION, TOKENIZER_VERSION, _sha256_text
from .knowledge_pack_importer import _tokenize, resolve_agent_id

DEFAULT_CHUNK_TARGET_CHARS = 4_000
DEFAULT_CHUNK_MAX_CHARS = 5_500
_HEADING_SPLIT_RE = re.compile(r"(?m)^(#{1,6}\s+.+)$")


def _make_chunk(seq: int, section: str, start: int, end: int, text: str) -> dict[str, Any]:
    part = text[start:end]
    return {
        "seq": seq,
        "section_path": section,
        "char_start": start,
        "char_end": end,
        "chunk_text": part,
        "text_digest": _sha256_text(part),
        "parser_version": PARSER_VERSION,
        "tokenizer_version": TOKENIZER_VERSION,
    }


def _split_by_h2_headings(text: str) -> list[dict[str, Any]] | None:
    h2_points: list[tuple[int, str]] = []
    in_fence = False
    pos = 0
    for line in text.splitlines(keepends=True):
        stripped = line.lstrip()
        if stripped.startswith("```") or stripped.startswith("~~~"):
            in_fence = not in_fence
        elif not in_fence and re.match(r"^##\s+\S", stripped):
            h2_points.append((pos, stripped.lstrip("#").strip()))
        pos += len(line)
    if len(h2_points) < 2:
        return None
    merged: list[tuple[int, int, str]] = []
    cur_start = 0
    first_match = _HEADING_SPLIT_RE.match(text)
    cur_section = first_match.group(1).lstrip("#").strip() if first_match else "root"
    for pt_pos, pt_section in h2_points:
        if pt_pos > cur_start and (pt_pos - cur_start) >= 150:
            merged.append((cur_start, pt_pos, cur_section))
            cur_start = pt_pos
            cur_section = pt_section
        elif pt_pos == cur_start:
            cur_section = pt_section
    if not merged:
        return None
    out_chunks = [
        _make_chunk(seq_i, sec_i, s_i, e_i, text)
        for seq_i, (s_i, e_i, sec_i) in enumerate(merged)
    ]
    if cur_start < len(text):
        out_chunks.append(_make_chunk(len(out_chunks), cur_section, cur_start, len(text), text))
    return out_chunks


def _collect_safe_split_points(text: str) -> list[tuple[int, str]]:
    split_points: list[tuple[int, str]] = []
    in_fence = False
    pos = 0
    current_section = "root"
    for line in text.splitlines(keepends=True):
        stripped = line.lstrip()
        if stripped.startswith("```") or stripped.startswith("~~~"):
            in_fence = not in_fence
        elif not in_fence:
            if stripped.startswith("#") and re.match(r"^#{1,6}\s+", stripped):
                current_section = stripped.lstrip("#").strip()
                if pos > 0:
                    split_points.append((pos, current_section))
            elif stripped == "" and pos > 0:
                split_points.append((pos, current_section))
        pos += len(line)
    return split_points


def _pick_chunk_end(
    split_points: list[tuple[int, str]],
    idx: int,
    start: int,
    n: int,
    target_chars: int,
    max_chars: int,
    active_section: str,
) -> tuple[int, str, int]:
    while idx < len(split_points) and split_points[idx][0] <= start:
        idx += 1
    best_end, best_section = -1, active_section
    fallback_end, fallback_section = -1, active_section
    scan = idx
    while scan < len(split_points):
        cand_pos, cand_section = split_points[scan]
        length = cand_pos - start
        if length > max_chars:
            break
        fallback_end, fallback_section = cand_pos, cand_section
        if length >= target_chars:
            best_end, best_section = cand_pos, cand_section
            break
        scan += 1
    if best_end > start:
        return best_end, best_section, idx
    if fallback_end > start:
        return fallback_end, fallback_section, idx
    return min(n, start + max_chars), active_section, idx


def chunk_document_text(
    text: str,
    *,
    target_chars: int = DEFAULT_CHUNK_TARGET_CHARS,
    max_chars: int = DEFAULT_CHUNK_MAX_CHARS,
    split_on_headings: bool = True,
) -> list[dict[str, Any]]:
    """Split *text* into contiguous chunks with complete ``[0, len(text))`` coverage."""
    n = len(text)
    if n == 0:
        return []
    if split_on_headings and 600 <= n <= target_chars:
        h2_chunks = _split_by_h2_headings(text)
        if h2_chunks is not None:
            return h2_chunks
    if n <= target_chars:
        title_match = _HEADING_SPLIT_RE.search(text)
        section = title_match.group(1).lstrip("#").strip() if title_match else "root"
        return [_make_chunk(0, section, 0, n, text)]

    split_points = _collect_safe_split_points(text)
    first_heading = _HEADING_SPLIT_RE.match(text)
    active_section = first_heading.group(1).lstrip("#").strip() if first_heading else "root"
    chunks: list[dict[str, Any]] = []
    start = idx = seq = 0
    while start < n:
        if n - start <= max_chars:
            chunks.append(_make_chunk(seq, active_section, start, n, text))
            break
        end, next_section, idx = _pick_chunk_end(
            split_points, idx, start, n, target_chars, max_chars, active_section
        )
        chunks.append(_make_chunk(seq, active_section, start, end, text))
        start, active_section = end, next_section
        seq += 1
    return chunks


def _score_document(
    doc: dict[str, Any],
    q_unique: list[str],
    q_phrase: str,
    resolved_agent: str | None,
    norm_lang: str,
) -> float:
    doc_lang = str(doc.get("language") or "general").strip().lower() or "general"
    # KL-12: language-neutral ('general') guidance stays eligible on any language mission.
    if norm_lang != "general" and doc_lang not in {"general", norm_lang}:
        return 0.0
    title_tokens = Counter(_tokenize(str(doc.get("title") or "")))
    deliverable_tokens = Counter(_tokenize(str(doc.get("deliverable") or "")))
    library_tokens = Counter(_tokenize(f"{doc.get('library') or ''} {doc.get('source') or ''}"))
    summary_tokens = Counter(_tokenize(str(doc.get("summary") or "")))
    body_tokens = Counter(_tokenize(str(doc.get("full_text") or "")))

    score = 0.0
    for tok in q_unique:
        score += 4.0 if title_tokens[tok] else 0.0
        score += 3.0 if deliverable_tokens[tok] else 0.0
        score += 2.5 if library_tokens[tok] else 0.0
        score += 2.5 if summary_tokens[tok] else 0.0
        if body_tokens[tok]:
            score += 1.0 + min(body_tokens[tok] - 1, 3) * 0.25

    if len(q_unique) >= 2 and q_phrase:
        title_norm = " ".join(_tokenize(str(doc.get("title") or "")))
        summary_norm = " ".join(_tokenize(str(doc.get("summary") or "")))
        if q_phrase in title_norm:
            score += 3.0
        elif q_phrase in summary_norm:
            score += 2.0

    # Metadata can reorder matching documents, never create a match.
    if score <= 0:
        return 0.0
    if resolved_agent and resolved_agent in (doc.get("agents") or []):
        score += 1.5
    if norm_lang != "general" and doc_lang == norm_lang:
        score += 0.5
    return round(score, 4)


def _rank_documents(
    docs: list[dict[str, Any]],
    *,
    query: str,
    language: str = "general",
    agent_id: str | None = None,
    top_k: int = 5,
) -> list[dict[str, Any]]:
    """Deterministic weighted lexical ranking preserving language-neutral guidance."""
    q_tokens = _tokenize(query)
    if not q_tokens:
        return []
    q_unique = list(dict.fromkeys(q_tokens))
    q_phrase = " ".join(q_unique)
    resolved_agent = resolve_agent_id(agent_id) if agent_id else None
    norm_lang = str(language or "general").strip().lower() or "general"

    scored: list[tuple[float, str, dict[str, Any]]] = []
    for doc in docs:
        score = _score_document(doc, q_unique, q_phrase, resolved_agent, norm_lang)
        if score > 0:
            scored.append((score, str(doc.get("logical_doc_id") or ""), doc))

    scored.sort(key=lambda item: (-item[0], item[1]))
    return [
        {
            "id": logical_id,
            "doc_version_id": doc["doc_version_id"],
            "pack_key": doc["pack_key"],
            "revision_id": doc.get("revision_id"),
            "score": score,
            "language": doc.get("language", "general"),
            "title": doc.get("title", ""),
            "summary": doc.get("summary", ""),
            "deliverable": doc.get("deliverable", ""),
            "source": doc.get("source", ""),
            "url": doc.get("url", ""),
            "agents": doc.get("agents", []),
            "full_text": doc.get("full_text", ""),
            "normalized_sha256": doc.get("normalized_sha256", ""),
        }
        for score, logical_id, doc in scored[: max(1, int(top_k))]
    ]

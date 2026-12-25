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


def chunk_document_text(
    text: str,
    *,
    target_chars: int = DEFAULT_CHUNK_TARGET_CHARS,
    max_chars: int = DEFAULT_CHUNK_MAX_CHARS,
    split_on_headings: bool = True,
) -> list[dict[str, Any]]:
    """Split *text* into contiguous chunks with complete ``[0, len(text))`` coverage.

    Markdown playbooks with multiple ``## `` sections outside code fences split cleanly
    on section boundaries when ``len(text) >= 600`` (merging tiny sections), while
    shorter documents stay whole in a single chunk and exact source offsets hold.
    """
    n = len(text)
    if n == 0:
        return []

    if split_on_headings and n >= 600 and n <= target_chars:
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
        if len(h2_points) >= 2:
            merged: list[tuple[int, str, int, str]] = []
            cur_start = 0
            cur_section = "root"
            first_match = _HEADING_SPLIT_RE.match(text)
            if first_match:
                cur_section = first_match.group(1).lstrip("#").strip()
            for pt_pos, pt_section in h2_points:
                if pt_pos > cur_start and (pt_pos - cur_start) >= 150:
                    merged.append((cur_start, pt_section, pt_pos, cur_section))
                    cur_start = pt_pos
                    cur_section = pt_section
                elif pt_pos == cur_start:
                    cur_section = pt_section
            if merged:
                out_chunks: list[dict[str, Any]] = []
                for seq_i, (s_i, _nxt, e_i, sec_i) in enumerate(merged):
                    part = text[s_i:e_i]
                    out_chunks.append(
                        {
                            "seq": seq_i,
                            "section_path": sec_i,
                            "char_start": s_i,
                            "char_end": e_i,
                            "chunk_text": part,
                            "text_digest": _sha256_text(part),
                            "parser_version": PARSER_VERSION,
                            "tokenizer_version": TOKENIZER_VERSION,
                        }
                    )
                if cur_start < n:
                    tail = text[cur_start:n]
                    out_chunks.append(
                        {
                            "seq": len(out_chunks),
                            "section_path": cur_section,
                            "char_start": cur_start,
                            "char_end": n,
                            "chunk_text": tail,
                            "text_digest": _sha256_text(tail),
                            "parser_version": PARSER_VERSION,
                            "tokenizer_version": TOKENIZER_VERSION,
                        }
                    )
                return out_chunks

    if n <= target_chars:
        title_match = _HEADING_SPLIT_RE.search(text)
        section = title_match.group(1).lstrip("#").strip() if title_match else "root"
        return [
            {
                "seq": 0,
                "section_path": section,
                "char_start": 0,
                "char_end": n,
                "chunk_text": text,
                "text_digest": _sha256_text(text),
                "parser_version": PARSER_VERSION,
                "tokenizer_version": TOKENIZER_VERSION,
            }
        ]

    # Collect safe split offsets at headings / blank lines outside code fences.
    split_points: list[tuple[int, str]] = []
    in_fence = False
    pos = 0
    current_section = "root"
    lines = text.splitlines(keepends=True)
    for line in lines:
        stripped = line.lstrip()
        if stripped.startswith("```") or stripped.startswith("~~~"):
            in_fence = not in_fence
        elif not in_fence:
            if stripped.startswith("#") and re.match(r"^#{1,6}\s+", stripped):
                current_section = stripped.lstrip("#").strip()
                if pos > 0:
                    split_points.append((pos, current_section))
            elif stripped == "":
                if pos > 0:
                    split_points.append((pos, current_section))
        pos += len(line)

    chunks: list[dict[str, Any]] = []
    start = 0
    active_section = "root"
    # Track first heading as initial section if present at offset 0.
    first_heading = _HEADING_SPLIT_RE.match(text)
    if first_heading:
        active_section = first_heading.group(1).lstrip("#").strip()

    idx = 0
    seq = 0
    while start < n:
        if n - start <= max_chars:
            slice_text = text[start:n]
            chunks.append(
                {
                    "seq": seq,
                    "section_path": active_section,
                    "char_start": start,
                    "char_end": n,
                    "chunk_text": slice_text,
                    "text_digest": _sha256_text(slice_text),
                    "parser_version": PARSER_VERSION,
                    "tokenizer_version": TOKENIZER_VERSION,
                }
            )
            break

        best_end = -1
        best_section = active_section
        fallback_end = -1
        fallback_section = active_section
        while idx < len(split_points) and split_points[idx][0] <= start:
            idx += 1
        scan = idx
        while scan < len(split_points):
            cand_pos, cand_section = split_points[scan]
            length = cand_pos - start
            if length > max_chars:
                break
            fallback_end = cand_pos
            fallback_section = cand_section
            if length >= target_chars:
                best_end = cand_pos
                best_section = cand_section
                break
            scan += 1

        if best_end > start:
            end = best_end
            next_section = best_section
        elif fallback_end > start:
            end = fallback_end
            next_section = fallback_section
        else:
            # Forced safe cut only if no heading/paragraph break fits inside max_chars.
            end = min(n, start + max_chars)
            next_section = active_section

        slice_text = text[start:end]
        chunks.append(
            {
                "seq": seq,
                "section_path": active_section,
                "char_start": start,
                "char_end": end,
                "chunk_text": slice_text,
                "text_digest": _sha256_text(slice_text),
                "parser_version": PARSER_VERSION,
                "tokenizer_version": TOKENIZER_VERSION,
            }
        )
        start = end
        active_section = next_section
        seq += 1

    return chunks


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
        doc_lang = str(doc.get("language") or "general").strip().lower() or "general"
        # KL-12: language-neutral ('general') guidance stays eligible on any language mission.
        if norm_lang != "general" and doc_lang not in {"general", norm_lang}:
            continue
        title_tokens = Counter(_tokenize(str(doc.get("title") or "")))
        deliverable_tokens = Counter(_tokenize(str(doc.get("deliverable") or "")))
        library_tokens = Counter(_tokenize(f"{doc.get('library') or ''} {doc.get('source') or ''}"))
        summary_tokens = Counter(_tokenize(str(doc.get("summary") or "")))
        body_tokens = Counter(_tokenize(str(doc.get("full_text") or "")))

        score = 0.0
        for tok in q_unique:
            if title_tokens[tok]:
                score += 4.0
            if deliverable_tokens[tok]:
                score += 3.0
            if library_tokens[tok]:
                score += 2.5
            if summary_tokens[tok]:
                score += 2.5
            if body_tokens[tok]:
                score += 1.0 + min(body_tokens[tok] - 1, 3) * 0.25

        if len(q_unique) >= 2:
            title_norm = " ".join(_tokenize(str(doc.get("title") or "")))
            summary_norm = " ".join(_tokenize(str(doc.get("summary") or "")))
            if q_phrase and q_phrase in title_norm:
                score += 3.0
            elif q_phrase and q_phrase in summary_norm:
                score += 2.0

        # Metadata can reorder matching documents, never create a match.
        if score <= 0:
            continue
        agents = doc.get("agents") or []
        if resolved_agent and resolved_agent in agents:
            score += 1.5
        if norm_lang != "general" and doc_lang == norm_lang:
            score += 0.5

        scored.append((round(score, 4), str(doc.get("logical_doc_id") or ""), doc))

    scored.sort(key=lambda item: (-item[0], item[1]))
    results: list[dict[str, Any]] = []
    for score, logical_id, doc in scored[: max(1, int(top_k))]:
        results.append(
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
        )
    return results

"""Offline deterministic Knowledge Lake pack reader and previewer.

Implements Build Step 1 of ``knowledge/INGESTION_DESIGN.md``:
- Zero database writes.
- Zero outbound HTTP/network requests.
- Zero embedding or LLM calls.
- Strict path, symlink, UTF-8, size, manifest, and agent-ID validation.
- Non-authoritative treatment of document text (cannot grant approvals or permissions).
- Deterministic SHA-256 digests over raw bytes, normalized UTF-8 text, and candidate packs.
- Offline lexical retrieval preview for acceptance ranking verification.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
from collections import Counter
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any

from .agent_registry import AGENT_REGISTRY

MAX_PACK_FILE_BYTES = 512 * 1024
MAX_PACK_FILES = 200
REQUIRED_ENTRY_FIELDS: tuple[str, ...] = (
    "id",
    "file",
    "library",
    "agents",
    "url",
    "source",
    "summary",
    "deliverable",
)
_AGENT_NUM_RE = re.compile(r"^AGENT-(\d+)-")
_TOKEN_RE = re.compile(r"[a-z0-9]+")
_HEADING_RE = re.compile(r"^\s*#\s+(.+?)\s*$", re.MULTILINE)
_STOP_WORDS: frozenset[str] = frozenset(
    {
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "before",
        "by",
        "for",
        "from",
        "how",
        "in",
        "is",
        "it",
        "of",
        "on",
        "or",
        "that",
        "the",
        "to",
        "with",
    }
)


def build_agent_number_map() -> dict[str, str]:
    """Map two-digit (and unpadded) agent numbers to canonical registry IDs."""
    mapping: dict[str, str] = {}
    for agent in AGENT_REGISTRY:
        match = _AGENT_NUM_RE.match(agent.agent_id)
        if not match:
            continue
        raw_num = match.group(1)
        mapping[raw_num] = agent.agent_id
        mapping[raw_num.zfill(2)] = agent.agent_id
        mapping[str(int(raw_num))] = agent.agent_id
    return mapping


_AGENT_BY_NUM = build_agent_number_map()
_AGENT_IDS = {agent.agent_id for agent in AGENT_REGISTRY}


def resolve_agent_id(raw_value: Any) -> str | None:
    """Resolve a manifest agent number (e.g. ``'01'``) or full ID via ``AGENT_REGISTRY``."""
    text = str(raw_value or "").strip()
    if not text:
        return None
    if text in _AGENT_IDS:
        return text
    if text.isdigit():
        return _AGENT_BY_NUM.get(text) or _AGENT_BY_NUM.get(text.zfill(2))
    return None


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _normalize_utf8_text(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _extract_title(text: str, fallback: str) -> str:
    match = _HEADING_RE.search(text)
    if match:
        return match.group(1).strip()
    return fallback


def _is_unsafe_relative_path(raw_path: str) -> str | None:
    """Return a rejection reason if *raw_path* escapes the pack directory, else None."""
    if not raw_path or "\x00" in raw_path:
        return "empty_or_null_path"
    if raw_path.startswith(("/", "\\")):
        return "absolute_path"
    win = PureWindowsPath(raw_path)
    if win.is_absolute() or win.drive:
        return "absolute_path"
    posix = PurePosixPath(raw_path.replace("\\", "/"))
    if posix.is_absolute():
        return "absolute_path"
    parts = posix.parts
    if not parts or any(part in {"", ".", ".."} for part in parts):
        return "path_traversal"
    return None


def _stem_token(tok: str) -> str:
    if len(tok) > 4 and tok.endswith("ies"):
        return tok[:-3] + "y"
    if len(tok) > 5 and tok.endswith("ing"):
        return tok[:-3]
    if len(tok) > 4 and tok.endswith("ed"):
        return tok[:-2]
    if len(tok) > 4 and tok.endswith("es"):
        return tok[:-2]
    if len(tok) > 3 and tok.endswith("s") and not tok.endswith("ss"):
        return tok[:-1]
    return tok


def _tokenize(text: str) -> list[str]:
    tokens: list[str] = []
    for raw in _TOKEN_RE.findall(str(text or "").lower()):
        if raw in _STOP_WORDS:
            continue
        tokens.append(_stem_token(raw))
    return tokens


def _compute_candidate_digest(
    *,
    pack_id: str,
    version: str,
    editorial: dict[str, Any],
    documents: list[dict[str, Any]],
) -> str:
    canonical = {
        "pack_id": pack_id,
        "version": version,
        "editorial": editorial,
        "entries": [
            {
                "id": doc["id"],
                "file": doc["file"],
                "library": doc["library"],
                "agents": doc["agents"],
                "url": doc["url"],
                "source": doc["source"],
                "summary": doc["summary"],
                "deliverable": doc["deliverable"],
                "raw_sha256": doc["raw_sha256"],
                "normalized_sha256": doc["normalized_sha256"],
            }
            for doc in sorted(documents, key=lambda item: str(item["id"]))
        ],
    }
    encoded = json.dumps(canonical, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode(
        "utf-8"
    )
    return _sha256_bytes(encoded)


def _compute_diff(
    documents: list[dict[str, Any]],
    active_documents: dict[str, dict[str, Any]] | None,
) -> dict[str, list[str]]:
    if not active_documents:
        return {
            "added": sorted(str(doc["id"]) for doc in documents),
            "changed": [],
            "unchanged": [],
            "removed": [],
        }
    added: list[str] = []
    changed: list[str] = []
    unchanged: list[str] = []
    seen_ids: set[str] = set()
    for doc in sorted(documents, key=lambda item: str(item["id"])):
        doc_id = str(doc["id"])
        seen_ids.add(doc_id)
        prev = active_documents.get(doc_id)
        if not prev:
            added.append(doc_id)
            continue
        same_content = (
            prev.get("normalized_sha256") == doc["normalized_sha256"]
            and prev.get("raw_sha256") == doc["raw_sha256"]
        )
        same_meta = (
            prev.get("agents") == doc["agents"]
            and prev.get("summary") == doc["summary"]
            and prev.get("url") == doc["url"]
            and prev.get("source") == doc["source"]
            and prev.get("library") == doc["library"]
            and prev.get("deliverable") == doc["deliverable"]
        )
        if same_content and same_meta:
            unchanged.append(doc_id)
        else:
            changed.append(doc_id)
    removed = sorted(doc_id for doc_id in active_documents if doc_id not in seen_ids)
    return {
        "added": added,
        "changed": changed,
        "unchanged": unchanged,
        "removed": removed,
    }


def _make_error(code: str, message: str, *, path: str | None = None, entry_id: str | None = None) -> dict[str, str]:
    err: dict[str, str] = {"code": code, "message": message}
    if path is not None:
        err["path"] = path
    if entry_id is not None:
        err["entry_id"] = entry_id
    return err


def _invalid_pack_report(
    pack_id: str,
    base_generation: int,
    errors: list[dict[str, str]],
) -> dict[str, Any]:
    return {
        "pack_id": pack_id,
        "version": "",
        "release_status": "invalid",
        "approved": False,
        "candidate_digest": "",
        "base_generation": int(base_generation),
        "eligible_count": 0,
        "total_raw_bytes": 0,
        "documents": [],
        "excluded_unlisted_files": [],
        "validation_errors": errors,
        "diff": {"added": [], "changed": [], "unchanged": [], "removed": []},
        "outbound_calls": 0,
        "db_writes": 0,
        "estimated_embedding_cost_usd": 0.0,
        "valid": False,
    }


def _load_pack_manifest(
    manifest_path: Path,
    max_file_bytes: int,
    errors: list[dict[str, str]],
) -> dict[str, Any]:
    try:
        manifest_raw = manifest_path.read_bytes()
        if len(manifest_raw) > max_file_bytes:
            raise ValueError("manifest exceeds size limit")
        manifest = json.loads(manifest_raw.decode("utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        errors.append(
            _make_error(
                "manifest_invalid",
                f"Failed to parse manifest.json ({type(exc).__name__})",
                path="manifest.json",
            )
        )
        return {}
    if not isinstance(manifest, dict):
        errors.append(_make_error("manifest_invalid", "manifest.json must be a JSON object", path="manifest.json"))
        return {}
    return manifest


def _validate_entry_fields(
    entry: dict[str, Any],
    idx: int,
    entry_id: str,
    raw_file: str,
    errors: list[dict[str, str]],
) -> None:
    for field in REQUIRED_ENTRY_FIELDS:
        val = entry.get(field)
        if field == "agents":
            if not isinstance(val, list) or not val:
                errors.append(
                    _make_error(
                        "missing_field",
                        f"Entry missing non-empty '{field}' list",
                        path=raw_file or None,
                        entry_id=entry_id or f"index:{idx}",
                    )
                )
        elif not str(val or "").strip():
            errors.append(
                _make_error(
                    "missing_field",
                    f"Entry missing required field '{field}'",
                    path=raw_file or None,
                    entry_id=entry_id or f"index:{idx}",
                )
            )


def _resolve_entry_agents(
    raw_agents: list[Any],
    norm_posix: str,
    entry_id: str,
    errors: list[dict[str, str]],
) -> list[str]:
    resolved_agents: list[str] = []
    for agent_ref in raw_agents:
        canonical = resolve_agent_id(agent_ref)
        if not canonical:
            errors.append(
                _make_error(
                    "unknown_agent_id",
                    f"Unknown agent ID '{agent_ref}'",
                    path=norm_posix,
                    entry_id=entry_id or None,
                )
            )
        elif canonical not in resolved_agents:
            resolved_agents.append(canonical)
    return resolved_agents


def _read_and_decode_entry_file(
    pack_path: Path,
    pack_root: Path,
    norm_posix: str,
    entry_id: str,
    max_file_bytes: int,
    errors: list[dict[str, str]],
) -> tuple[bytes, str] | None:
    del pack_path
    root_real = os.path.realpath(str(pack_root))
    norm_cand = os.path.normpath(os.path.join(root_real, norm_posix))
    if not norm_cand.startswith(root_real + os.sep):
        errors.append(_make_error("path_traversal", "Resolved path escapes pack directory", path=norm_posix, entry_id=entry_id or None))
        return None
    candidate_file = Path(norm_cand)
    if candidate_file.is_symlink():
        errors.append(_make_error("symlink_rejected", "Listed file cannot be a symlink", path=norm_posix, entry_id=entry_id or None))
        return None
    try:
        resolved_cand = os.path.realpath(norm_cand)
        if not resolved_cand.startswith(root_real + os.sep):
            errors.append(_make_error("path_traversal", "Resolved path escapes pack directory", path=norm_posix, entry_id=entry_id or None))
            return None
    except (OSError, ValueError):
        errors.append(_make_error("path_traversal", "Unable to safely resolve path", path=norm_posix, entry_id=entry_id or None))
        return None
    safe_file = Path(resolved_cand)
    if not safe_file.exists() or not safe_file.is_file():
        errors.append(_make_error("file_missing", "Listed file does not exist", path=norm_posix, entry_id=entry_id or None))
        return None
    try:
        raw_bytes = safe_file.read_bytes()
    except OSError:
        errors.append(_make_error("file_unreadable", "Unable to read listed file", path=norm_posix, entry_id=entry_id or None))
        return None
    if len(raw_bytes) > max_file_bytes:
        errors.append(_make_error("file_too_large", f"File size {len(raw_bytes)} exceeds limit {max_file_bytes}", path=norm_posix, entry_id=entry_id or None))
        return None
    try:
        return raw_bytes, _normalize_utf8_text(raw_bytes.decode("utf-8"))
    except UnicodeDecodeError:
        errors.append(_make_error("invalid_utf8", "File is not valid UTF-8", path=norm_posix, entry_id=entry_id or None))
        return None


def _process_manifest_entry(
    idx: int,
    entry: Any,
    pack_path: Path,
    pack_root: Path,
    max_file_bytes: int,
    listed_norm_paths: set[str],
    seen_ids: set[str],
    errors: list[dict[str, str]],
) -> dict[str, Any] | None:
    if not isinstance(entry, dict):
        errors.append(_make_error("entry_invalid", f"Entry #{idx} must be a JSON object"))
        return None
    entry_id = str(entry.get("id") or "").strip()
    raw_file = str(entry.get("file") or "").strip()
    _validate_entry_fields(entry, idx, entry_id, raw_file, errors)
    if entry_id:
        if entry_id in seen_ids:
            errors.append(_make_error("duplicate_id", f"Duplicate entry id '{entry_id}'", path=raw_file or None, entry_id=entry_id))
        seen_ids.add(entry_id)
    unsafe_reason = _is_unsafe_relative_path(raw_file)
    if unsafe_reason:
        errors.append(_make_error(unsafe_reason, f"Unsafe relative path rejected ({unsafe_reason})", path=raw_file, entry_id=entry_id or None))
        return None
    norm_posix = PurePosixPath(raw_file.replace("\\", "/")).as_posix()
    norm_key = norm_posix.casefold()
    if norm_key in listed_norm_paths:
        errors.append(_make_error("duplicate_path", f"Duplicate normalized file path '{norm_posix}'", path=norm_posix, entry_id=entry_id or None))
        return None
    listed_norm_paths.add(norm_key)
    raw_agents_val = entry.get("agents")
    raw_agents: list[Any] = raw_agents_val if isinstance(raw_agents_val, list) else []
    resolved_agents = _resolve_entry_agents(raw_agents, norm_posix, entry_id, errors)
    loaded = _read_and_decode_entry_file(pack_path, pack_root, norm_posix, entry_id, max_file_bytes, errors)
    if loaded is None:
        return None
    raw_bytes, norm_text = loaded
    return {
        "id": entry_id,
        "file": norm_posix,
        "library": str(entry.get("library") or "").strip(),
        "agents": resolved_agents,
        "agent_numbers": [str(a).strip() for a in raw_agents],
        "url": str(entry.get("url") or "").strip(),
        "source": str(entry.get("source") or "").strip(),
        "summary": str(entry.get("summary") or "").strip(),
        "deliverable": str(entry.get("deliverable") or "").strip(),
        "title": _extract_title(norm_text, entry_id),
        "raw_bytes": len(raw_bytes),
        "raw_sha256": _sha256_bytes(raw_bytes),
        "normalized_sha256": _sha256_bytes(norm_text.encode("utf-8")),
        "text": norm_text,
    }


def _find_excluded_unlisted(pack_path: Path, listed_norm_paths: set[str]) -> list[str]:
    excluded: list[str] = []
    for child in sorted(pack_path.rglob("*"), key=lambda p: p.relative_to(pack_path).as_posix()):
        if not child.is_file() or child.is_symlink():
            continue
        rel = child.relative_to(pack_path).as_posix()
        if rel.casefold() != "manifest.json" and rel.casefold() not in listed_norm_paths:
            excluded.append(rel)
    return sorted(excluded)


def _check_review_due_freshness(pack_id: str, editorial: dict[str, str]) -> tuple[bool, list[str]]:
    """Warn when a pack's ``editorial.review_due`` date is in the past."""
    from datetime import UTC, date, datetime

    raw_due = str(editorial.get("review_due") or "").strip()
    if not raw_due:
        return False, []
    try:
        due_date = date.fromisoformat(raw_due[:10])
    except ValueError:
        return False, [f"Invalid review_due date format: {raw_due!r}"]
    today = datetime.now(UTC).date()
    if due_date < today:
        warning = (
            f"Knowledge pack '{pack_id}' review_due ({due_date.isoformat()}) "
            f"is past due (today={today.isoformat()})"
        )
        logging.getLogger(__name__).warning("%s", warning)
        return True, [warning]
    return False, []


def _safe_manifest_path(pack_root: Path, errors: list[dict[str, str]]) -> Path | None:
    root_real = os.path.realpath(str(pack_root))
    manifest_norm = os.path.normpath(os.path.join(root_real, "manifest.json"))
    if not manifest_norm.startswith(root_real + os.sep):
        errors.append(
            _make_error("path_traversal", "Manifest path escapes pack directory", path="manifest.json")
        )
        return None
    manifest_path = Path(manifest_norm)
    if manifest_path.is_symlink():
        errors.append(
            _make_error("symlink_rejected", "Manifest cannot be a symlink", path="manifest.json")
        )
    if not manifest_path.is_file():
        errors.append(
            _make_error("manifest_missing", "manifest.json is missing", path="manifest.json")
        )
        return None
    return manifest_path


def preview_pack(
    pack_dir: str | Path,
    *,
    active_documents: dict[str, dict[str, Any]] | None = None,
    base_generation: int = 0,
    max_file_bytes: int = MAX_PACK_FILE_BYTES,
    max_files: int = MAX_PACK_FILES,
) -> dict[str, Any]:
    """Validate and preview a local Knowledge Lake pack with zero side effects."""
    pack_path = Path(pack_dir)
    pack_id = pack_path.name
    errors: list[dict[str, str]] = []
    if pack_path.is_symlink():
        errors.append(_make_error("symlink_rejected", "Pack root cannot be a symlink", path=pack_id))
    if not pack_path.exists() or not pack_path.is_dir():
        errors.append(_make_error("pack_not_found", "Pack directory does not exist", path=pack_id))
        return _invalid_pack_report(pack_id, base_generation, errors)

    pack_root = Path(os.path.realpath(str(pack_path)))
    manifest_path = _safe_manifest_path(pack_root, errors)
    if manifest_path is None:
        return _invalid_pack_report(pack_id, base_generation, errors)

    manifest = _load_pack_manifest(manifest_path, max_file_bytes, errors)
    version = str(manifest.get("version") or "").strip()
    if not version:
        errors.append(_make_error("missing_version", "manifest.json must declare version", path="manifest.json"))
    release_status = str(manifest.get("status") or "draft_for_review").strip() or "draft_for_review"

    raw_entries = manifest.get("entries")
    if not isinstance(raw_entries, list) or not raw_entries:
        errors.append(_make_error("entries_invalid", "manifest.json must contain a non-empty entries list", path="manifest.json"))
        raw_entries = []
    elif len(raw_entries) > max_files:
        errors.append(_make_error("too_many_files", f"manifest.json lists {len(raw_entries)} entries (limit {max_files})", path="manifest.json"))

    listed_norm_paths: set[str] = set()
    seen_ids: set[str] = set()
    documents: list[dict[str, Any]] = []
    for idx, entry in enumerate(raw_entries):
        doc = _process_manifest_entry(idx, entry, pack_path, pack_root, max_file_bytes, listed_norm_paths, seen_ids, errors)
        if doc is not None:
            documents.append(doc)

    total_raw_bytes = sum(int(d["raw_bytes"]) for d in documents)
    excluded_unlisted = _find_excluded_unlisted(pack_path, listed_norm_paths)
    editorial = {
        "curator": str(manifest.get("curator") or "").strip(),
        "reviewed": str(manifest.get("reviewed") or "").strip(),
        "review_due": str(manifest.get("review_due") or "").strip(),
        "declared_status": release_status,
    }
    review_overdue, freshness_warnings = _check_review_due_freshness(pack_id, editorial)
    valid = not errors
    candidate_digest = (
        _compute_candidate_digest(pack_id=pack_id, version=version, editorial=editorial, documents=documents)
        if valid
        else ""
    )
    return {
        "pack_id": pack_id,
        "version": version,
        "release_status": release_status,
        "approved": False,
        "editorial": editorial,
        "review_overdue": review_overdue,
        "freshness_warnings": freshness_warnings,
        "candidate_digest": candidate_digest,
        "base_generation": int(base_generation),
        "eligible_count": len(documents),
        "total_raw_bytes": total_raw_bytes,
        "documents": documents,
        "excluded_unlisted_files": excluded_unlisted,
        "validation_errors": errors,
        "diff": _compute_diff(documents, active_documents),
        "outbound_calls": 0,
        "db_writes": 0,
        "estimated_embedding_cost_usd": 0.0,
        "valid": valid,
    }


def strip_document_bodies(report: dict[str, Any]) -> dict[str, Any]:
    """Return a copy of a preview report without raw document bodies (safe for JSON/CLI)."""
    slim_docs = [
        {k: v for k, v in doc.items() if k != "text"}
        for doc in (report.get("documents") or [])
        if isinstance(doc, dict)
    ]
    return {**report, "documents": slim_docs}


def _score_preview_doc(
    doc: dict[str, Any],
    q_unique: list[str],
    q_phrase: str,
    resolved_agent: str | None,
) -> float:
    title_tokens = Counter(_tokenize(str(doc.get("title") or "")))
    deliverable_tokens = Counter(_tokenize(str(doc.get("deliverable") or "")))
    library_tokens = Counter(
        _tokenize(f"{doc.get('library') or ''} {doc.get('source') or ''}")
    )
    summary_tokens = Counter(_tokenize(str(doc.get("summary") or "")))
    body_tokens = Counter(_tokenize(str(doc.get("text") or "")))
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
    if score <= 0:
        return 0.0
    if resolved_agent and resolved_agent in (doc.get("agents") or []):
        score += 1.5
    return round(score, 4)


def preview_lexical_query(
    report: dict[str, Any],
    query: str,
    *,
    agent_id: str | None = None,
    top_k: int = 5,
) -> list[dict[str, Any]]:
    """Rank pack documents offline using deterministic weighted lexical scoring."""
    q_tokens = _tokenize(query)
    if not q_tokens:
        return []
    q_unique = list(dict.fromkeys(q_tokens))
    q_phrase = " ".join(q_unique)
    resolved_agent = resolve_agent_id(agent_id) if agent_id else None

    scored: list[tuple[float, str, dict[str, Any]]] = []
    for doc in report.get("documents") or []:
        if not isinstance(doc, dict):
            continue
        score = _score_preview_doc(doc, q_unique, q_phrase, resolved_agent)
        if score > 0:
            scored.append((score, str(doc.get("id") or ""), doc))

    scored.sort(key=lambda item: (-item[0], item[1]))
    return [
        {
            "id": doc_id,
            "score": score,
            "title": doc.get("title", ""),
            "summary": doc.get("summary", ""),
            "deliverable": doc.get("deliverable", ""),
            "agents": doc.get("agents", []),
            "source": doc.get("source", ""),
            "url": doc.get("url", ""),
        }
        for score, doc_id, doc in scored[: max(1, int(top_k))]
    ]


def evaluate_acceptance_queries(
    report: dict[str, Any],
    acceptance_path: str | Path,
) -> dict[str, Any]:
    """Run ranking queries from ``knowledge/ingestion-acceptance.json`` offline."""
    data = json.loads(Path(acceptance_path).read_text(encoding="utf-8"))
    raw_queries = data.get("queries") if isinstance(data, dict) else []
    queries: list[Any] = raw_queries if isinstance(raw_queries, list) else []
    results: list[dict[str, Any]] = []
    passed_count = 0
    for item in queries:
        if not isinstance(item, dict):
            continue
        expected_id = str(item.get("expected_id") or "").strip()
        top_k = int(item.get("top_k") or 3)
        agent = str(item.get("agent") or "").strip() or None
        query = str(item.get("query") or "")
        hits = preview_lexical_query(report, query, agent_id=agent, top_k=top_k)
        hit_ids = [h["id"] for h in hits]
        ok = expected_id in hit_ids
        if ok:
            passed_count += 1
        results.append(
            {
                "query": query,
                "agent": agent,
                "expected_id": expected_id,
                "top_k": top_k,
                "rank": (hit_ids.index(expected_id) + 1) if ok else None,
                "returned_ids": hit_ids,
                "passed": ok,
            }
        )
    total = len(results)
    return {
        "total": total,
        "passed": passed_count,
        "failed": total - passed_count,
        "all_passed": total > 0 and passed_count == total,
        "results": results,
    }

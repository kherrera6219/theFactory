"""CEO + PM multi-mission Sprint planner, wave file-disjointness grouping, and SOW quoting.

Honors `AGENTS.md` Decision D1: every decomposed Sprint ticket is a single-specialist
mission (`requested_target_language`) — cross-ticket orchestration lives above missions.
"""

from __future__ import annotations

import re
import uuid
from typing import Any

from . import storage_projects, storage_sprints
from .mission_flow import SPECIALIST_BY_LANGUAGE
from .project_bus import (
    ComponentCycleError,
    UnresolvedContractChangeError,
    build_integrated_component_plan,
    build_project_decisions_context,
    check_decision_conflicts,
    validate_component_dag,
)
from .project_identity import normalize_project_id
from .settings import Settings
from .sow_store import attach_cost_estimate

_MAX_SPRINT_TICKETS = 12
_BULLET_SPLIT_RE = re.compile(r"^\s*(?:[-*•]|\d+[.)])\s+(.+)$")
_TICKET_ID_UNSAFE_RE = re.compile(r"[^A-Za-z0-9_-]+")
_FILE_HINT_RE = re.compile(r"\b([A-Za-z0-9_./-]+\.[A-Za-z0-9]{1,8})\b")

_LANG_KEYWORDS: tuple[tuple[str, str], ...] = (
    ("typescript", "typescript"),
    (".tsx", "typescript"),
    (".ts", "typescript"),
    ("javascript", "javascript"),
    ("python", "python"),
    (".py", "python"),
    ("rust", "rust"),
    (".rs", "rust"),
    ("golang", "go"),
    (".go", "go"),
    ("java", "java"),
    ("csharp", "csharp"),
    ("c#", "csharp"),
    ("kotlin", "kotlin"),
    ("scala", "scala"),
    ("ruby", "ruby"),
    ("php", "php"),
    ("zig", "zig"),
    ("haskell", "haskell"),
    ("ocaml", "ocaml"),
    ("julia", "julia"),
)


_LANGUAGE_ALIASES = {
    "js": "javascript",
    "ts": "typescript",
    "py": "python",
    "golang": "go",
    "c#": "csharp",
    "c++": "cpp",
}


def _resolve_ticket_language(explicit: str, text: str, default_language: str) -> str:
    """Use the operator's explicit language exactly; infer one only when none was given."""
    chosen = str(explicit or "").strip().lower()
    if not chosen:
        return _infer_ticket_language(text, default_language)
    chosen = _LANGUAGE_ALIASES.get(chosen, chosen)
    if chosen not in SPECIALIST_BY_LANGUAGE:
        raise ValueError(f"Unsupported target language for a sprint ticket: {explicit!r}")
    return chosen


def _infer_ticket_language(text: str, fallback: str) -> str:
    low = str(text or "").lower()
    for token, lang in _LANG_KEYWORDS:
        # Match whole words only: "java" must not match "javascript", nor ".go" "x.gone".
        if re.search(rf"(?<![a-z0-9]){re.escape(token)}(?![a-z0-9])", low):
            return lang
    return str(fallback or "python").strip().lower() or "python"


def _extract_predicted_files(raw_files: Any, text: str) -> list[str]:
    out: list[str] = []
    if isinstance(raw_files, list):
        for item in raw_files:
            clean = str(item or "").strip().replace("\\", "/").lstrip("/")
            if clean and ".." not in clean.split("/") and clean not in out:
                out.append(clean)
    if not out:
        for match in _FILE_HINT_RE.finditer(str(text or "")):
            cand = match.group(1).strip().lstrip("/")
            if "/" in cand or cand.endswith((".py", ".ts", ".tsx", ".js", ".go", ".rs", ".java")):
                if ".." not in cand.split("/") and cand not in out:
                    out.append(cand)
    return out[:20]


def _parse_epic_lines_to_raw_tickets(epic_prompt: str, default_language: str) -> list[dict[str, Any]]:
    bullets: list[str] = []
    for line in str(epic_prompt or "").splitlines():
        m = _BULLET_SPLIT_RE.match(line)
        if m and len(m.group(1).strip()) >= 4:
            bullets.append(m.group(1).strip())
    if not bullets:
        parts = [
            seg.strip()
            for seg in re.split(r";|\n{2,}", str(epic_prompt or "").strip())
            if len(seg.strip()) >= 6
        ]
        bullets = parts[:_MAX_SPRINT_TICKETS] or [str(epic_prompt or "Deliver sprint objective").strip()]

    tickets: list[dict[str, Any]] = []
    for idx, item in enumerate(bullets[:_MAX_SPRINT_TICKETS], start=1):
        title = item.split(":", 1)[0].strip()[:120] if ":" in item else item[:120]
        tickets.append(
            {
                "sprint_item_id": f"ticket-{idx}",
                "title": title or f"Sprint Ticket {idx}",
                "objective": item,
                "requested_target_language": _infer_ticket_language(item, default_language),
                "mission_type": "BUILD_NEW",
                "predicted_files": _extract_predicted_files(None, item),
                "depends_on": [],
                "acceptance_criteria": [f"Verify: {title or item[:120]}"],
            }
        )
    return tickets


def decompose_epic_into_tickets(
    *,
    epic_prompt: str,
    default_language: str = "python",
    raw_tickets: list[dict[str, Any]] | None = None,
    active_decisions: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Normalize explicit backlog tickets or decompose an Epic prompt into single-specialist items."""
    source_items = (
        [dict(t) for t in raw_tickets if isinstance(t, dict)]
        if isinstance(raw_tickets, list) and raw_tickets
        else _parse_epic_lines_to_raw_tickets(epic_prompt, default_language)
    )
    if not source_items:
        raise ValueError("Sprint requires at least one ticket or non-empty epic_prompt.")

    normalized: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for idx, raw in enumerate(source_items[:_MAX_SPRINT_TICKETS], start=1):
        item_id = str(raw.get("sprint_item_id") or raw.get("component_id") or raw.get("id") or "").strip()
        if not item_id or item_id in seen_ids:
            item_id = f"spi-{uuid.uuid4().hex[:10]}"
        seen_ids.add(item_id)
        title = str(raw.get("title") or f"Ticket {idx}").strip()[:240]
        objective = str(raw.get("objective") or raw.get("description") or title).strip()[:4000]
        lang = _resolve_ticket_language(
            str(raw.get("requested_target_language") or ""),
            f"{title} {objective}",
            default_language,
        )
        mtype = str(raw.get("mission_type") or "BUILD_NEW").strip().upper()
        pred_files = _extract_predicted_files(raw.get("predicted_files") or raw.get("files"), objective)
        deps = [str(d).strip() for d in (raw.get("depends_on") or []) if str(d).strip()]
        criteria = [
            str(c).strip()
            for c in (raw.get("acceptance_criteria") or [f"Deliver and verify {title}"])
            if str(c).strip()
        ]
        conflicts = check_decision_conflicts(
            {"title": title, "scope": objective, "acceptance_criteria": criteria},
            list(active_decisions or []),
        )
        normalized.append(
            {
                "sprint_item_id": item_id,
                "component_id": item_id,
                "title": title,
                "objective": objective,
                "requested_target_language": lang,
                "mission_type": mtype,
                "predicted_files": pred_files,
                "depends_on": deps,
                "acceptance_criteria": criteria,
                "complexity": str(raw.get("complexity") or "medium").strip().lower(),
                "decision_conflicts": conflicts,
            }
        )
    return normalized


def _scope_ticket_ids_to_sprint(sprint_id: str, tickets: list[dict[str, Any]]) -> None:
    """Prefix ticket IDs with their sprint: the ID column is unique across all sprints."""
    renamed: dict[str, str] = {}
    used: set[str] = set()
    for idx, ticket in enumerate(tickets, start=1):
        local_id = str(ticket["sprint_item_id"])
        slug = _TICKET_ID_UNSAFE_RE.sub("-", local_id).strip("-")[:60] or f"ticket-{idx}"
        if slug in used:
            slug = f"{slug}-{idx}"
        used.add(slug)
        renamed[local_id] = f"{sprint_id}-{slug}"
    for ticket in tickets:
        local_id = str(ticket["sprint_item_id"])
        ticket["ticket_key"] = local_id
        ticket["sprint_item_id"] = ticket["component_id"] = renamed[local_id]
        ticket["depends_on"] = [renamed[d] for d in ticket["depends_on"] if d in renamed]


def assign_disjoint_sprint_waves(ordered_tickets: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Assign 1-based `wave_index` ensuring dependencies and file-scope disjointness per wave."""
    wave_by_id: dict[str, int] = {}
    wave_claimed_files: dict[int, set[str]] = {}
    wave_has_unscoped: dict[int, bool] = {}

    result: list[dict[str, Any]] = []
    for ticket in ordered_tickets:
        tid = str(ticket["sprint_item_id"])
        deps = [str(d).strip() for d in (ticket.get("depends_on") or []) if str(d).strip() in wave_by_id]
        min_wave = max((wave_by_id[d] + 1 for d in deps), default=1)
        norm_files = {
            str(f).strip().replace("\\", "/").lstrip("/").lower()
            for f in (ticket.get("predicted_files") or [])
            if str(f).strip()
        }

        chosen_wave = min_wave
        while True:
            claimed = wave_claimed_files.get(chosen_wave, set())
            has_unscoped = wave_has_unscoped.get(chosen_wave, False)
            if not norm_files:
                if not claimed and not has_unscoped:
                    break
            elif not has_unscoped and norm_files.isdisjoint(claimed):
                break
            chosen_wave += 1

        wave_by_id[tid] = chosen_wave
        if norm_files:
            wave_claimed_files.setdefault(chosen_wave, set()).update(norm_files)
        else:
            wave_has_unscoped[chosen_wave] = True
        result.append({**ticket, "wave_index": chosen_wave})
    return result


def _build_ticket_feature_contract(
    ticket: dict[str, Any],
    *,
    provider: str,
    model: str,
    build_tier: str,
) -> dict[str, Any]:
    pred_files = list(ticket.get("predicted_files") or [])
    deliverables = pred_files if pred_files else [ticket["title"]]
    raw_fc: dict[str, Any] = {
        "title": ticket["title"],
        "scope": ticket["objective"],
        "engagement_type": ticket["mission_type"],
        "estimated_complexity": ticket.get("complexity") or "medium",
        "recommended_target_language": ticket["requested_target_language"],
        "target_languages": [ticket["requested_target_language"]],
        "deliverables": deliverables,
        "acceptance_criteria": list(ticket.get("acceptance_criteria") or []),
        "out_of_scope": ["Unrelated modules outside declared sprint ticket scope"],
        "build_tier": build_tier,
        "model_provider": provider,
        "model": model,
    }
    return attach_cost_estimate(
        raw_fc,
        mission_type=ticket["mission_type"],
        provider=provider,
        model=model,
    )


def plan_and_quote_sprint(
    settings: Settings,
    *,
    project_id: str,
    title: str,
    epic_prompt: str = "",
    raw_tickets: list[dict[str, Any]] | None = None,
    default_language: str = "python",
    base_branch: str = "main",
    base_commit: str | None = None,
    budget_cap_usd: float | None = None,
    auto_enqueue_merge: bool = False,
    provider: str = "gemini",
    model: str = "gemini-4-tiered",
    build_tier: str = "full_v1",
    tenant_id: str | None = None,
) -> dict[str, Any]:
    """Decompose an Epic/Backlog, validate DAG & file waves, quote SOWs, and persist Sprint."""
    pid = normalize_project_id(project_id)
    sprint_id = f"spr-{uuid.uuid4().hex[:12]}"
    decision_ctx = build_project_decisions_context(settings, pid)
    tickets = decompose_epic_into_tickets(
        epic_prompt=epic_prompt,
        default_language=default_language,
        raw_tickets=raw_tickets,
        active_decisions=decision_ctx.get("active_decisions") or [],
    )
    _scope_ticket_ids_to_sprint(sprint_id, tickets)

    try:
        ordered = validate_component_dag(tickets)
    except (ComponentCycleError, UnresolvedContractChangeError) as exc:
        raise ValueError(str(exc)) from exc

    waved = assign_disjoint_sprint_waves(ordered)
    contracts_by_id: dict[str, dict[str, Any]] = {}
    dag_for_budget: list[dict[str, Any]] = []
    for item in waved:
        iid = str(item["sprint_item_id"])
        fc = _build_ticket_feature_contract(
            item, provider=provider, model=model, build_tier=build_tier
        )
        contracts_by_id[iid] = fc
        est = fc.get("cost_estimate") or {}
        likely = float(est.get("likely_usd") or 0.0)
        dag_for_budget.append(
            {
                "component_id": iid,
                "depends_on": list(item.get("depends_on") or []),
                "estimated_usd": likely,
                "max_reservation_usd": float(est.get("cap_usd") or max(likely * 1.5, likely)),
            }
        )

    component_plan = build_integrated_component_plan(
        dag_for_budget,
        budget_cap_usd=budget_cap_usd,
    )
    unpriced = [
        iid
        for iid, fc in contracts_by_id.items()
        if (fc.get("cost_estimate") or {}).get("likely_usd") is None
    ]
    integration_branch = f"factory/sprint-{sprint_id}"
    binding = storage_sprints.fetch_project_repo_binding(settings, pid)
    resolved_base_commit = base_commit or (
        str(binding["last_synced_commit"])
        if isinstance(binding, dict) and binding.get("last_synced_commit")
        else None
    )

    sprint_row = storage_sprints.create_project_sprint(
        settings,
        project_id=pid,
        sprint_id=sprint_id,
        tenant_id=tenant_id,
        title=title,
        epic_prompt=epic_prompt,
        status="sow_quoted",
        base_branch=base_branch,
        integration_branch=integration_branch,
        base_commit=resolved_base_commit,
        head_commit=resolved_base_commit,
        budget_cap_usd=budget_cap_usd,
        quoted_likely_usd=(
            None if unpriced else float(component_plan["total_estimated_usd"])
        ),
        quoted_reserved_usd=float(component_plan["total_reserved_usd"]),
        auto_enqueue_merge=auto_enqueue_merge,
        plan=component_plan,
        metadata={
            "planned_by": ["AGENT-02-CEO", "AGENT-01-PM"],
            "build_tier": build_tier,
            "unpriced_ticket_ids": unpriced,
        },
    )

    persisted_items: list[dict[str, Any]] = []
    reservations = component_plan.get("child_reservations") or {}
    for sort_idx, item in enumerate(waved):
        iid = str(item["sprint_item_id"])
        fc = contracts_by_id[iid]
        est = fc.get("cost_estimate") or {}
        work_row = storage_projects.upsert_work_item(
            settings,
            project_id=pid,
            title=item["title"],
            status="open",
            source="sprint",
            sort_order=sort_idx,
            metadata={"sprint_id": sprint_id, "sprint_item_id": iid},
        )
        row = storage_sprints.upsert_sprint_item(
            settings,
            sprint_id=sprint_id,
            sprint_item_id=iid,
            project_id=pid,
            work_item_id=str(work_row["work_item_id"]),
            title=item["title"],
            objective=item["objective"],
            requested_target_language=item["requested_target_language"],
            mission_type=item["mission_type"],
            column_state="sow_quoted",
            wave_index=int(item["wave_index"]),
            sort_order=sort_idx,
            depends_on=list(item.get("depends_on") or []),
            predicted_files=list(item.get("predicted_files") or []),
            acceptance_criteria=list(item.get("acceptance_criteria") or []),
            quoted_likely_usd=est.get("likely_usd"),
            metadata={
                "ticket_key": item["ticket_key"],
                "feature_contract": fc,
                "reserved_spend_cap_usd": reservations.get(iid),
                "decision_conflicts": item.get("decision_conflicts") or [],
            },
        )
        persisted_items.append(row)

    return {
        "sprint": sprint_row,
        "items": persisted_items,
        "component_plan": component_plan,
        "total_waves": max((int(i["wave_index"]) for i in persisted_items), default=1),
    }

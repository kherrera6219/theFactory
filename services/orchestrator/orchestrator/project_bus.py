"""project_bus.py — Runtime continuity bus for multi-mission projects.

Mirrors the operator discipline (handoff + work ledger + plan authority) so
agents resume project state when a user keeps adding work to the same project.
"""
from __future__ import annotations

import heapq
import logging
import re
from typing import Any

from .project_identity import resolve_project_id, with_project_identity
from .settings import Settings

LOGGER = logging.getLogger(__name__)


def load_project_graph_summary(
    settings: Settings,
    mission_ids: list[str],
    limit: int = 20,
) -> dict[str, Any]:
    """Query Neo4j mission graphs for prior missions of a returning project."""
    if not getattr(settings, "neo4j_enabled", False) or not mission_ids:
        return {"enabled": False, "edges": [], "node_labels": {}}
    try:
        from .neo4j_store import list_mission_graph

        edges: list[dict[str, Any]] = []
        label_counts: dict[str, int] = {}
        per_mission_limit = max(1, min(int(limit or 20), 50))
        for mid in mission_ids[:5]:
            rows = list_mission_graph(settings, str(mid), per_mission_limit)
            for row in rows:
                if not isinstance(row, dict):
                    continue
                raw_labels = row.get("target_labels")
                labels: list[Any] = raw_labels if isinstance(raw_labels, list) else []
                for lbl in labels:
                    label_counts[str(lbl)] = label_counts.get(str(lbl), 0) + 1
                edges.append(
                    {
                        "mission_id": str(mid),
                        "relation_type": str(row.get("relation_type") or ""),
                        "target_labels": labels,
                    }
                )
        return {
            "enabled": True,
            "edges": edges[:per_mission_limit],
            "node_labels": label_counts,
        }
    except Exception as exc:  # noqa: BLE001
        LOGGER.debug("project_bus.load_project_graph_summary skipped: %s", type(exc).__name__)
        return {"enabled": True, "edges": [], "node_labels": {}, "error": type(exc).__name__}


def ensure_project_bus_for_mission(
    settings: Settings,
    *,
    mission_id: str,
    metadata: dict[str, Any],
    feature_contract: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Bootstrap or load the project bus and attach a snapshot to mission metadata.

    Safe to call multiple times. Does not invent "done" — only seeds open items
    from acceptance criteria when the project has no work items yet.
    """
    from . import storage_projects as sp

    meta = with_project_identity(dict(metadata or {}), mission_id=mission_id)
    project_id = resolve_project_id(meta, mission_id=mission_id)
    project_name = str(meta.get("project_name") or meta.get("source") or project_id)
    source = str(meta.get("source") or "").strip() or None

    try:
        existing = sp.fetch_project(settings, project_id)
        if existing is None:
            sp.upsert_project(
                settings,
                project_id=project_id,
                project_name=project_name,
                source=source,
                status="active",
                metadata={"bootstrapped_by_mission": mission_id},
            )
            sp.upsert_project_handoff(
                settings,
                project_id=project_id,
                current_phase="intake",
                next_action="pm_intake",
                last_mission_id=mission_id,
                plan_revision=0,
                plan_summary=None,
                authority={},
                blockers=[],
                evidence_refs=[],
            )
            _seed_work_items_from_contract(
                settings,
                project_id=project_id,
                mission_id=mission_id,
                feature_contract=feature_contract,
            )
        else:
            sp.upsert_project(
                settings,
                project_id=project_id,
                project_name=project_name,
                source=source or existing.get("source"),
                status="active",
            )
            handoff = sp.fetch_project_handoff(settings, project_id)
            if handoff is None:
                sp.upsert_project_handoff(
                    settings,
                    project_id=project_id,
                    current_phase="intake",
                    next_action="pm_intake",
                    last_mission_id=mission_id,
                )
            else:
                open_items = sp.list_work_items(settings, project_id, status="open", limit=50)
                for item in open_items:
                    if not item.get("mission_id"):
                        sp.upsert_work_item(
                            settings,
                            project_id=project_id,
                            work_item_id=item["work_item_id"],
                            title=item["title"],
                            status="in_progress",
                            source=item.get("source") or "mission",
                            mission_id=mission_id,
                            sort_order=int(item.get("sort_order") or 0),
                            metadata={"claimed_by_mission": mission_id},
                        )
                all_items = sp.list_work_items(settings, project_id, limit=5)
                if not all_items and isinstance(feature_contract, dict):
                    _seed_work_items_from_contract(
                        settings,
                        project_id=project_id,
                        mission_id=mission_id,
                        feature_contract=feature_contract,
                    )

            if isinstance(feature_contract, dict) and feature_contract:
                title = str(feature_contract.get("title") or "").strip()
                criteria = feature_contract.get("acceptance_criteria") or []
                plan_authority = {
                    "feature_contract_title": title,
                    "acceptance_criteria_count": len(criteria)
                    if isinstance(criteria, list)
                    else 0,
                    "mission_id": mission_id,
                }
                sp.upsert_project(
                    settings,
                    project_id=project_id,
                    project_name=project_name,
                    plan_authority=plan_authority,
                )
                prev = sp.fetch_project_handoff(settings, project_id) or {}
                rev = int(prev.get("plan_revision") or 0) + (0 if existing is None else 1)
                sp.upsert_project_handoff(
                    settings,
                    project_id=project_id,
                    current_phase="pm_intake",
                    next_action="build",
                    last_mission_id=mission_id,
                    plan_revision=rev if existing is not None else 0,
                    plan_summary=title or prev.get("plan_summary"),
                    authority=plan_authority,
                    blockers=list(prev.get("blockers") or []),
                    evidence_refs=list(prev.get("evidence_refs") or []),
                )

        bus = sp.load_project_bus(settings, project_id)
        decision_ctx = build_project_decisions_context(settings, project_id)
        prior_mission_ids: list[str] = []
        last_mid = str((bus.get("handoff") or {}).get("last_mission_id") or "").strip()
        if last_mid and last_mid != mission_id:
            prior_mission_ids.append(last_mid)
        graph_summary = (
            load_project_graph_summary(settings, prior_mission_ids, limit=20)
            if prior_mission_ids
            else {"enabled": False, "edges": [], "node_labels": {}}
        )
        meta["project_id"] = project_id
        meta["project_bus"] = {
            "project_id": project_id,
            "handoff": bus.get("handoff"),
            "open_work_item_count": len(bus.get("open_work_items") or []),
            "open_work_items": [
                {
                    "work_item_id": i.get("work_item_id"),
                    "title": i.get("title"),
                    "status": i.get("status"),
                }
                for i in (bus.get("open_work_items") or [])[:20]
            ],
            "plan_revision": (bus.get("handoff") or {}).get("plan_revision"),
            "active_decisions": decision_ctx["active_decisions"],
            "pending_suggestions": decision_ctx["pending_suggestions"],
            "current_accepted_version": decision_ctx["current_accepted_version"],
            "graph_summary": graph_summary,
        }
        return meta
    except Exception as exc:  # noqa: BLE001 — bus must not fail the mission
        LOGGER.warning(
            "project_bus ensure failed for mission %s project %s: %s",
            mission_id,
            project_id,
            exc,
        )
        meta["project_id"] = project_id
        meta["project_bus_error"] = type(exc).__name__
        return meta


def finalize_project_bus_for_mission(
    settings: Settings,
    *,
    mission_id: str,
    metadata: dict[str, Any],
    outcome: str = "complete",
    evidence_ref: str | None = None,
) -> dict[str, Any]:
    """Update handoff and ledger after delivery / complete / block.

    Work items are marked done only when outcome is complete.
    """
    from . import storage_projects as sp

    meta = dict(metadata or {})
    project_id = resolve_project_id(meta, mission_id=mission_id)
    outcome_norm = str(outcome or "complete").strip().lower()
    raw_delivery = meta.get("delivery_summary")
    delivery: dict[str, Any] = raw_delivery if isinstance(raw_delivery, dict) else {}
    evidence = evidence_ref or (
        f"mission:{mission_id}:delivery" if delivery else f"mission:{mission_id}:{outcome_norm}"
    )

    try:
        if outcome_norm in {"complete", "delivered", "success"}:
            sp.mark_work_items_done_for_mission(
                settings,
                project_id=project_id,
                mission_id=mission_id,
                evidence_ref=evidence,
            )
            raw_fc = meta.get("feature_contract")
            fc_dict: dict[str, Any] = raw_fc if isinstance(raw_fc, dict) else {}
            sp.upsert_project_handoff(
                settings,
                project_id=project_id,
                current_phase="delivered",
                next_action="await_follow_on",
                last_mission_id=mission_id,
                plan_summary=str(
                    delivery.get("delivery_title")
                    or fc_dict.get("title")
                    or ""
                )
                or None,
                authority={"last_outcome": "complete", "mission_id": mission_id},
                blockers=[],
                evidence_refs=[evidence],
            )
            sp.upsert_project(settings, project_id=project_id, status="active")
        elif outcome_norm in {"blocked", "failed", "clarifying"}:
            blockers = [
                {
                    "mission_id": mission_id,
                    "outcome": outcome_norm,
                    "reason": str(
                        meta.get("block_reason") or meta.get("failure_reason") or outcome_norm
                    ),
                }
            ]
            sp.upsert_project_handoff(
                settings,
                project_id=project_id,
                current_phase=outcome_norm,
                next_action="operator_review",
                last_mission_id=mission_id,
                blockers=blockers,
                evidence_refs=[evidence],
                authority={"last_outcome": outcome_norm, "mission_id": mission_id},
            )
            if outcome_norm == "failed":
                sp.upsert_project(settings, project_id=project_id, status="paused")
        else:
            sp.upsert_project_handoff(
                settings,
                project_id=project_id,
                current_phase=outcome_norm,
                next_action="continue",
                last_mission_id=mission_id,
                evidence_refs=[evidence],
            )

        bus = sp.load_project_bus(settings, project_id)
        meta["project_bus"] = {
            "project_id": project_id,
            "handoff": bus.get("handoff"),
            "open_work_item_count": len(bus.get("open_work_items") or []),
            "finalized_outcome": outcome_norm,
        }
        return meta
    except Exception as exc:  # noqa: BLE001
        LOGGER.warning(
            "project_bus finalize failed for mission %s project %s: %s",
            mission_id,
            project_id,
            exc,
        )
        meta["project_bus_finalize_error"] = type(exc).__name__
        return meta


def _seed_work_items_from_contract(
    settings: Settings,
    *,
    project_id: str,
    mission_id: str,
    feature_contract: dict[str, Any] | None,
) -> None:
    from . import storage_projects as sp

    if not isinstance(feature_contract, dict):
        return
    criteria = feature_contract.get("acceptance_criteria") or []
    if not isinstance(criteria, list) or not criteria:
        title = str(feature_contract.get("title") or "").strip()
        if title:
            criteria = [title]
        else:
            return
    for idx, item in enumerate(criteria[:40]):
        title = (
            str(item).strip()
            if not isinstance(item, dict)
            else str(item.get("text") or item.get("title") or item.get("criterion") or "").strip()
        )
        if not title:
            continue
        sp.upsert_work_item(
            settings,
            project_id=project_id,
            title=title[:500],
            status="in_progress",
            source="acceptance_criteria",
            mission_id=mission_id,
            sort_order=idx,
            metadata={"seeded_from": "feature_contract"},
        )


def build_project_decisions_context(settings: Settings, project_id: str) -> dict[str, Any]:
    """Read authoritative project decisions and current version, keeping suggestions separate."""
    from . import storage_projects as sp

    try:
        active = sp.list_project_decisions(settings, project_id, limit=100)
        pending = sp.list_project_decisions(
            settings, project_id, status="suggested", limit=50
        )
        versions = sp.list_accepted_versions(settings, project_id, limit=20)
    except RuntimeError as exc:
        if "not initialized" in str(exc).lower() or "init_connection_pool" in str(exc).lower():
            return {
                "active_decisions": [],
                "pending_suggestions": [],
                "current_accepted_version": None,
            }
        LOGGER.warning(
            "project_bus failed to load decisions context for %s: %s",
            project_id,
            exc,
            exc_info=True,
        )
        return {
            "active_decisions": [],
            "pending_suggestions": [],
            "current_accepted_version": None,
        }
    except Exception as exc:  # noqa: BLE001 — log real DB failures while keeping mission flow resilient
        LOGGER.warning(
            "project_bus failed to load decisions context for %s: %s",
            project_id,
            exc,
            exc_info=True,
        )
        return {
            "active_decisions": [],
            "pending_suggestions": [],
            "current_accepted_version": None,
        }

    active_clean = [d for d in active if d.get("status") in {"approved", "pinned"}]
    pending_clean = [d for d in pending if d.get("status") == "suggested"]
    current_ver = next((v for v in versions if v.get("is_current")), None)
    return {
        "active_decisions": active_clean,
        "pending_suggestions": pending_clean,
        "current_accepted_version": current_ver,
    }


def _build_contract_haystack(proposed_contract_or_text: dict[str, Any] | str) -> str:
    if not isinstance(proposed_contract_or_text, dict):
        return str(proposed_contract_or_text or "").lower()
    pieces: list[str] = [
        str(proposed_contract_or_text.get("title") or ""),
        str(proposed_contract_or_text.get("scope") or ""),
    ]
    for key in ("deliverables", "acceptance_criteria", "functional_requirements", "target_languages"):
        val = proposed_contract_or_text.get(key)
        if isinstance(val, list):
            pieces.extend(str(item) for item in val)
    tv = proposed_contract_or_text.get("target_versions")
    if isinstance(tv, dict):
        pieces.extend(f"{k} {v}" for k, v in tv.items())
    return " ".join(pieces).lower()


def _detect_single_decision_conflict(
    decision: dict[str, Any],
    proposed_contract_or_text: dict[str, Any] | str,
    haystack: str,
) -> list[dict[str, Any]]:
    status = str(decision.get("status") or "").lower()
    if status not in {"pinned", "approved"}:
        return []
    key = str(decision.get("decision_key") or "").strip().lower()
    expected = str(decision.get("value") or "").strip().lower()
    if not key or not expected:
        return []

    found: list[dict[str, Any]] = []
    if isinstance(proposed_contract_or_text, dict):
        tv = proposed_contract_or_text.get("target_versions")
        if isinstance(tv, dict):
            for tv_key, tv_val in tv.items():
                if str(tv_key).strip().lower() == key and str(tv_val).strip().lower() != expected:
                    found.append(
                        {
                            "decision_id": decision.get("decision_id"),
                            "decision_key": key,
                            "pinned_value": decision.get("value"),
                            "proposed_value": str(tv_val),
                            "status": status,
                            "reason": f"Proposed {tv_key}={tv_val} conflicts with {status} decision {key}={decision.get('value')}.",
                        }
                    )
    if found:
        return found

    key_tokens = [tok for tok in re.split(r"[_\-\s]+", key) if len(tok) >= 2]
    if key_tokens and any(tok in haystack for tok in key_tokens):
        version_match = re.search(
            rf"(?:{'|'.join(re.escape(t) for t in key_tokens)})\s*(?:=|:|v|version)?\s*(\d+(?:\.\d+)?)",
            haystack,
        )
        if version_match and version_match.group(1).lower() != expected.lstrip("v"):
            found_ver = version_match.group(1)
            found.append(
                {
                    "decision_id": decision.get("decision_id"),
                    "decision_key": key,
                    "pinned_value": decision.get("value"),
                    "proposed_value": found_ver,
                    "status": status,
                    "reason": f"Proposed {key} {found_ver} conflicts with {status} decision {key}={decision.get('value')}.",
                }
            )
    return found


def check_decision_conflicts(
    proposed_contract_or_text: dict[str, Any] | str,
    active_decisions: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Detect conflicts between a proposed contract/upgrade and pinned/approved decisions."""
    if not active_decisions:
        return []
    haystack = _build_contract_haystack(proposed_contract_or_text)
    conflicts: list[dict[str, Any]] = []
    for decision in active_decisions:
        conflicts.extend(_detect_single_decision_conflict(decision, proposed_contract_or_text, haystack))
    return conflicts


class ComponentCycleError(ValueError):
    """Raised when linked project components contain a dependency cycle."""


class UnresolvedContractChangeError(ValueError):
    """Raised when a dependent component expects an outdated or missing upstream contract revision."""


def _parse_component_dep(dep: Any) -> tuple[str, str]:
    if isinstance(dep, dict):
        return (
            str(dep.get("component_id") or "").strip(),
            str(dep.get("expected_output_revision") or "").strip(),
        )
    return str(dep or "").strip(), ""


def _build_component_graph(
    by_id: dict[str, dict[str, Any]],
) -> tuple[dict[str, int], dict[str, list[str]]]:
    in_degree: dict[str, int] = {cid: 0 for cid in by_id}
    dependents: dict[str, list[str]] = {cid: [] for cid in by_id}
    for cid, comp in by_id.items():
        seen: set[str] = set()
        for dep in comp.get("depends_on") or []:
            dep_id, expected_rev = _parse_component_dep(dep)
            if not dep_id or dep_id not in by_id:
                raise UnresolvedContractChangeError(
                    f"Component {cid!r} depends on missing upstream component {dep_id!r}."
                )
            upstream_rev = str(by_id[dep_id].get("output_revision") or "").strip()
            if expected_rev and expected_rev != upstream_rev:
                raise UnresolvedContractChangeError(
                    f"Component {cid!r} expects {dep_id!r} revision {expected_rev!r}, "
                    f"but upstream outputs {upstream_rev!r}."
                )
            if dep_id == cid:
                raise ComponentCycleError(f"Component {cid!r} cannot depend on itself.")
            if dep_id not in seen:
                seen.add(dep_id)
                dependents[dep_id].append(cid)
                in_degree[cid] += 1
    return in_degree, dependents


def validate_component_dag(components: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Topologically order project components while rejecting cycles and contract drift (Phase 6 · F15)."""
    by_id: dict[str, dict[str, Any]] = {}
    order_index: dict[str, int] = {}
    for idx, comp in enumerate(components):
        cid = str(comp.get("component_id") or "").strip()
        if not cid:
            raise ValueError("Every component must define a non-empty component_id")
        if cid in by_id:
            raise ValueError(f"Duplicate component_id: {cid!r}")
        by_id[cid] = dict(comp)
        order_index[cid] = idx

    in_degree, dependents = _build_component_graph(by_id)
    ready: list[tuple[int, str]] = [
        (order_index[cid], cid) for cid, deg in in_degree.items() if deg == 0
    ]
    heapq.heapify(ready)
    ordered: list[dict[str, Any]] = []

    while ready:
        _, current_id = heapq.heappop(ready)
        ordered.append(by_id[current_id])
        for child_id in dependents[current_id]:
            in_degree[child_id] -= 1
            if in_degree[child_id] == 0:
                heapq.heappush(ready, (order_index[child_id], child_id))

    if len(ordered) != len(by_id):
        cycle_nodes = sorted(cid for cid, deg in in_degree.items() if deg > 0)
        raise ComponentCycleError(f"Cyclic dependency among components: {cycle_nodes}")
    return ordered


def build_integrated_component_plan(
    components: list[dict[str, Any]],
    *,
    budget_cap_usd: float | None = None,
) -> dict[str, Any]:
    """Validate component DAG and allocate bounded child spend reservations (Phase 6 · F15)."""
    ordered = validate_component_dag(components)
    total_likely = round(
        sum(float(c.get("estimated_usd") or 0.0) for c in ordered),
        4,
    )
    child_reservations: dict[str, float] = {}
    for comp in ordered:
        cid = str(comp["component_id"])
        est = max(0.0, float(comp.get("estimated_usd") or 0.0))
        ceiling = comp.get("max_reservation_usd")
        res = round(float(ceiling) if ceiling is not None else max(est * 1.5, est), 4)
        child_reservations[cid] = res

    total_reserved = round(sum(child_reservations.values()), 4)
    if budget_cap_usd is not None:
        cap = round(float(budget_cap_usd), 4)
        if total_likely > cap:
            raise ValueError(
                f"Component minimum estimates (${total_likely:.2f}) exceed budget_cap_usd (${cap:.2f})."
            )
        if total_reserved > cap and total_reserved > 0:
            scale = cap / total_reserved
            child_reservations = {
                cid: round(max(float(next(c.get("estimated_usd") or 0.0 for c in ordered if c["component_id"] == cid)), val * scale), 4)
                for cid, val in child_reservations.items()
            }
            total_reserved = round(sum(child_reservations.values()), 4)

    return {
        "schema_version": "integrated_component_plan.v1",
        "ordered_components": ordered,
        "total_estimated_usd": total_likely,
        "total_reserved_usd": total_reserved,
        "budget_cap_usd": budget_cap_usd,
        "child_reservations": child_reservations,
    }

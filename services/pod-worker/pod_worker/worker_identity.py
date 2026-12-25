"""Identity, agent binding, partition, and source-bundle helpers for Pod Workers."""

from __future__ import annotations

import re
import sys
from typing import Any

from shared_runtime.agent_keys import normalize_agent_id

from .logicnode_helpers import safe_to_dict

_SOURCE_BUNDLE_FILE_PATTERN = re.compile(r"^## FILE (.+)$", re.MULTILINE)
_MAX_REPO_CHUNK_CONTEXT_RECORDS = 10

DEFAULT_POD_MANAGER_AGENT_IDS: dict[str, str] = {
    "poda": "AGENT-12-PODA-MGR",
    "podb": "AGENT-18-PODB-MGR",
    "podc": "AGENT-24-PODC-MGR",
    "podd": "AGENT-30-PODD-MGR",
}


def _worker_main() -> Any:
    module = sys.modules.get("pod_worker.main")
    if module is not None:
        return module
    from pod_worker import main as worker_main

    return worker_main


def parse_agent_binding(raw: str) -> tuple[str, ...]:
    """Parse a comma- or whitespace-delimited AGENT_BINDING string into sorted IDs."""
    candidates = re.split(r"[\s,]+", raw.strip())
    normalized = {candidate.strip().upper() for candidate in candidates if candidate.strip()}
    return tuple(sorted(normalized))


def agent_id_from_metadata(metadata: Any) -> str | None:
    """Extract a normalized agent ID from a mission metadata dictionary."""
    if not isinstance(metadata, dict):
        return None
    for key in ("agent_id", "target_agent_id", "selected_agent_id", "assigned_agent_id"):
        normalized = normalize_agent_id(metadata.get(key))
        if normalized:
            return normalized

    nested_agent = metadata.get("agent")
    if isinstance(nested_agent, dict):
        for key in ("agent_id", "id"):
            normalized = normalize_agent_id(nested_agent.get(key))
            if normalized:
                return normalized
    return None


def agent_id_from_payload(payload: dict[str, Any]) -> str | None:
    """Extract a normalized agent ID from an event payload or its nested metadata."""
    wm = _worker_main()
    for key in ("agent_id", "target_agent_id", "selected_agent_id", "assigned_agent_id"):
        normalized = wm._normalize_agent_id(payload.get(key))
        if normalized:
            return str(normalized)
    result = wm._agent_id_from_metadata(payload.get("metadata"))
    return str(result) if isinstance(result, str) else None


def effective_worker_agent_id(agent_id: str | None = None) -> str | None:
    """Resolve the active worker agent ID from explicit argument, env, or single binding."""
    wm = _worker_main()
    normalized_agent_id = wm._normalize_agent_id(agent_id)
    if normalized_agent_id:
        return str(normalized_agent_id)
    if wm.WORKER_AGENT_ID:
        return str(wm.WORKER_AGENT_ID)
    if len(wm.AGENT_BINDINGS) == 1:
        return str(wm.AGENT_BINDINGS[0])
    return None


def condensed_pod_agent_ids(pod_name: str) -> list[str]:
    """Return the condensed-mode roster of agent IDs belonging to *pod_name*."""
    wm = _worker_main()
    return list(wm.CONDENSED_POD_AGENT_IDS.get(pod_name.strip().lower(), ()))


def default_agent_id_for_event(event_type: str, target_language: str | None) -> str | None:
    """Determine the default agent ID for an event when none was explicitly assigned."""
    wm = _worker_main()
    effective_agent_id = wm._effective_worker_agent_id()
    if effective_agent_id:
        return str(effective_agent_id)

    normalized_event_type = str(event_type).strip().upper()
    if normalized_event_type == "MISSION_POD_MANAGER_ASSIGNED":
        return DEFAULT_POD_MANAGER_AGENT_IDS.get(str(wm.POD_NAME).strip().lower())

    specialist = wm.make_specialist_for_language(wm.normalize_language(target_language))
    if specialist is not None:
        specialist_agent_id = getattr(specialist, "agent_id", None)
        return str(specialist_agent_id) if specialist_agent_id is not None else None
    return DEFAULT_POD_MANAGER_AGENT_IDS.get(str(wm.POD_NAME).strip().lower())


def focus_domains_for_pod(mission_metadata: Any) -> list[str]:
    """Extract logic-cluster focus domains assigned to the current pod."""
    if not isinstance(mission_metadata, dict):
        return []
    logic_cluster_doc = mission_metadata.get("logic_clusters")
    if not isinstance(logic_cluster_doc, dict):
        return []
    clusters = logic_cluster_doc.get("clusters")
    if not isinstance(clusters, list):
        return []
    wm = _worker_main()
    pod_name = str(wm.POD_NAME).strip().lower()
    focus_domains: list[str] = []
    for cluster in clusters:
        if not isinstance(cluster, dict):
            continue
        assigned_pod = str(
            cluster.get("assigned_pod")
            or cluster.get("pod_name")
            or cluster.get("pod")
            or ""
        ).strip().lower()
        pod_manager_id = str(cluster.get("pod_manager_agent_id") or "").strip().upper()
        if assigned_pod and assigned_pod != pod_name:
            continue
        default_manager_id = DEFAULT_POD_MANAGER_AGENT_IDS.get(pod_name)
        if not assigned_pod and default_manager_id and pod_manager_id != default_manager_id:
            continue
        domain = str(cluster.get("domain") or "").strip()
        if domain and domain not in focus_domains:
            focus_domains.append(domain)
    return focus_domains


def mission_targets_supported_language(target_language: str) -> bool:
    """Return True when this pod handles *target_language*."""
    wm = _worker_main()
    if target_language and target_language not in wm.SUPPORTED_LANGUAGES:
        return False
    if not target_language and wm.POD_NAME != "podA":
        return False
    return True


def is_provisional_assignment(assignment: Any) -> bool:
    """True when the row was written by the orchestrator, not claimed by a pod.

    The orchestrator writes a provisional row when it emits
    ``MISSION_POD_MANAGER_ASSIGNED`` so that the event has a matching record.
    Such a row means "this mission was routed here", not "a pod is executing it",
    so a worker must still claim it -- otherwise every mission would look
    already-assigned and no worker would ever run its pipeline.
    """
    if not isinstance(assignment, dict):
        return False
    metadata = assignment.get("metadata")
    if not isinstance(metadata, dict):
        metadata = assignment
    return str(metadata.get("assigned_by") or "").strip().lower() == "orchestrator"


def mission_id_for_request(
    path: str,
    *,
    json_body: dict[str, Any] | None,
    params: dict[str, Any] | None,
) -> str | None:
    """Infer a mission_id from request body, query parameters, or path."""
    if isinstance(json_body, dict):
        mission_id = str(json_body.get("mission_id", "")).strip()
        if mission_id:
            return mission_id
    if isinstance(params, dict):
        mission_id = str(params.get("mission_id", "")).strip()
        if mission_id:
            return mission_id
    match = re.search(r"/missions/([^/]+)", path)
    if match:
        return str(match.group(1)).strip()
    return None


def bundle_source_segments(source_code: str) -> list[tuple[str, str]]:
    """Split a multi-file ``## FILE <path>`` source bundle into ``(path, body)`` segments."""
    matches = list(_SOURCE_BUNDLE_FILE_PATTERN.finditer(source_code))
    if not matches:
        return []

    segments: list[tuple[str, str]] = []
    for index, match in enumerate(matches):
        path = str(match.group(1)).strip()
        if not path:
            continue
        body_start = match.end()
        body_end = matches[index + 1].start() if index + 1 < len(matches) else len(source_code)
        body = source_code[body_start:body_end].lstrip("\r\n")
        segments.append((path, body))
    return segments


def subset_source_bundle(source_code: str, assigned_items: list[str]) -> str:
    """Filter a ``## FILE`` source bundle down to files listed in *assigned_items*."""
    if not source_code.strip() or not assigned_items:
        return source_code

    wanted = {str(item).strip() for item in assigned_items if str(item).strip()}
    if not wanted:
        return source_code

    segments = bundle_source_segments(source_code)
    if not segments:
        return source_code

    selected = [(path, body) for path, body in segments if path in wanted]
    if not selected:
        return source_code

    rendered: list[str] = []
    for path, body in selected:
        block = f"## FILE {path}\n{body.rstrip()}".rstrip()
        rendered.append(block)
    return "\n\n".join(rendered).strip() + "\n"


def partition_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """Return the nested partition dictionary if present, else an empty dict."""
    partition = payload.get("partition")
    return partition if isinstance(partition, dict) else {}


def partition_id(payload: dict[str, Any]) -> str:
    """Return the trimmed partition identifier from *payload*."""
    partition = partition_payload(payload)
    return str(partition.get("partition_id", "")).strip()


def partition_items(payload: dict[str, Any]) -> list[str]:
    """Return the assigned item paths for a partitioned mission payload."""
    partition = partition_payload(payload)
    assigned_items = partition.get("assigned_items")
    if not isinstance(assigned_items, list):
        return []
    return [str(item).strip() for item in assigned_items if str(item).strip()]


def apply_partition_suffix(
    logicnodes: list[dict[str, Any]],
    part_id: str,
) -> list[dict[str, Any]]:
    """Suffix node IDs and attach ``partition_id`` metadata for partitioned execution."""
    if not part_id:
        return logicnodes

    wm = _worker_main()
    updated_logicnodes: list[dict[str, Any]] = []
    for logicnode in logicnodes:
        if not isinstance(logicnode, dict):
            continue
        updated = dict(logicnode)
        base_node_id = str(updated.get("node_id", "")).strip() or (
            f"{wm.POD_NAME}.partition.{part_id}"
        )
        if not base_node_id.endswith(f".{part_id}"):
            updated["node_id"] = f"{base_node_id}.{part_id}"
        node_payload = updated.get("node")
        if isinstance(node_payload, dict):
            node_payload = dict(node_payload)
            nested_payload = node_payload.get("payload")
            if not isinstance(nested_payload, dict):
                nested_payload = {}
            else:
                nested_payload = dict(nested_payload)
            nested_payload["partition_id"] = part_id
            node_payload["payload"] = nested_payload
            updated["node"] = node_payload
        updated_logicnodes.append(updated)
    return updated_logicnodes


def logicnode_report_payload(
    agent_pipeline: dict[str, Any],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    """Extract normalized ``(logicnodes, artifacts, report)`` from an agent pipeline result."""
    result_payload = safe_to_dict(agent_pipeline.get("result"))
    artifacts = result_payload.get("artifacts")
    if not isinstance(artifacts, list):
        artifacts = []
    report_payload = safe_to_dict(agent_pipeline.get("report"))
    logicnodes = agent_pipeline.get("logicnodes")
    if not isinstance(logicnodes, list):
        logicnodes = []
    filtered_artifacts = [artifact for artifact in artifacts if isinstance(artifact, dict)]
    return logicnodes, filtered_artifacts, report_payload

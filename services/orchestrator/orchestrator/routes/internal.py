"""Internal orchestrator FastAPI router façade and dependency-injection namespace.

Composes cohesive internal sub-routers while re-exporting all route handlers,
helpers, and storage/LLM dependencies so existing imports and test monkeypatches
against ``orchestrator.routes.internal`` remain 100% backward compatible.

Sub-routers:
- ``internal_logicnodes``: LogicNode persistence and listing.
- ``internal_missions``  : Pod assignments, PM feature contracts, SOWs, broker health,
                           chain traces, testdata/runtime-QC, Refined-IR, partitions.
- ``internal_knowledge`` : Mission knowledge, repo-import indexing, and knowledge graph.
- ``internal_audits``    : Audit events, audit reports, review approvals, build artifacts.
- ``internal_admin``     : Agent heartbeats, prompt registry, and maintenance ops.
- ``internal_workspaces``: Git-backed workspace creation and review.
"""

from __future__ import annotations

import logging

from fastapi import APIRouter

from .. import milvus_store, neo4j_store, object_store, qdrant_store, storage  # noqa: F401
from ..audit_events import record_audit_event  # noqa: F401
from ..llm_delegation import (  # noqa: F401
    generate_pm_feature_contract,
    get_provider_health_summary,
)
from ..mission_flow_v2 import build_mission_charter  # noqa: F401
from .internal_admin import (  # noqa: F401
    create_diagnostics,
    get_prompt_registry,
    trigger_backup,
    upsert_agent_heartbeat,
)
from .internal_admin import (
    router as _admin_router,
)
from .internal_audits import (  # noqa: F401
    create_audit_event,
    create_review_approval,
    get_audit_artifacts,
    get_audit_reports,
    get_build_artifact,
    get_build_artifacts,
    get_mission_audit_events,
    get_review_approval,
    upsert_audit_report,
)
from .internal_audits import (
    router as _audits_router,
)
from .internal_helpers import (  # noqa: F401
    _agent_id_from_metadata,
    _agent_id_from_node,
    _agent_id_from_value,
    _artifact_summary,
    _build_mission_chain_trace,
    _normalize_pm_mission_type,
    _route_provenance_snapshot,
    _scaling_summary,
)
from .internal_knowledge import (  # noqa: F401
    _persist_repo_chunk_batch,
    _repo_chunk_batch_items,
    get_knowledge,
    get_knowledge_graph,
    upsert_knowledge,
    upsert_repo_import_index,
)
from .internal_knowledge import (
    router as _knowledge_router,
)
from .internal_logicnodes import (  # noqa: F401
    get_logicnodes,
    upsert_logicnode,
)
from .internal_logicnodes import (
    router as _logicnodes_router,
)
from .internal_missions import (  # noqa: F401
    _REFINED_IR_MAX_FUNCTIONS,
    _REFINED_IR_MAX_VECTORS_PER_FN,
    create_approved_sow,
    create_pm_feature_contract,
    get_approved_sow,
    get_broker_provider_health,
    get_chain_trace,
    get_mission_runtime_qc,
    get_mission_testdata_manifest,
    get_pod_assignment,
    record_refined_ir_module,
    upsert_partition_result,
    upsert_pod_assignment,
)
from .internal_missions import (
    router as _missions_router,
)
from .internal_workspaces import (  # noqa: F401
    create_workspace,
    review_workspace,
)
from .internal_workspaces import (
    router as _workspaces_router,
)

LOGGER = logging.getLogger(__name__)

router = APIRouter()
router.include_router(_logicnodes_router)
router.include_router(_missions_router)
router.include_router(_knowledge_router)
router.include_router(_audits_router)
router.include_router(_admin_router)
router.include_router(_workspaces_router)

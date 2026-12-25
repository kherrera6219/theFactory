"""Backward-compatible façade for artifact, audit, testing, and QC generators.

Implementation lives in cohesive submodules:
- ``generators_delivery``: deploy readiness, PM delivery summary, logic fusion, VC strategy
- ``generators_audit``   : security analysis, compliance assessment, pod audit verdict
- ``generators_testing`` : integration test generation, failure triage, contract vectors
- ``generators_qc``      : RQCA assessment, QC blocker research, PM QC escalation

Submodules resolve ``_call_with_agent_system``, ``_pkg``, and patchable constants
through this façade so test monkeypatches on ``generators_artifacts`` remain active.
"""

from __future__ import annotations

import importlib
import logging
from typing import Any

from .generators_audit import (
    _DEFAULT_AUDIT_AGENT as _DEFAULT_AUDIT_AGENT,
)
from .generators_audit import (
    _ECONOMY_AUDIT_MODELS as _ECONOMY_AUDIT_MODELS,
)
from .generators_audit import (
    _FLAGSHIP_AUDIT_MODEL_BY_PROVIDER as _FLAGSHIP_AUDIT_MODEL_BY_PROVIDER,
)
from .generators_audit import (
    _MAX_SECURITY_AUDIT_CODE_CHARS as _MAX_SECURITY_AUDIT_CODE_CHARS,
)
from .generators_audit import (
    _POD_AUDIT_AGENTS as _POD_AUDIT_AGENTS,
)
from .generators_audit import (
    _POD_AUDIT_AGENTS_BY_LOWER as _POD_AUDIT_AGENTS_BY_LOWER,
)
from .generators_audit import (
    _assemble_security_audit_code as _assemble_security_audit_code,
)
from .generators_audit import (
    _logicnodes_are_unstated as _logicnodes_are_unstated,
)
from .generators_audit import (
    generate_compliance_assessment,
    generate_pod_audit_verdict,
    generate_security_analysis,
)
from .generators_delivery import (
    MAX_FUSION_NODES,
    build_deploy_readiness_assessment,
    generate_master_logic_stream,
    generate_pm_delivery_summary,
    generate_vc_commit_strategy,
)
from .generators_qc import (
    _BLOCKER_CATEGORIES as _BLOCKER_CATEGORIES,
)
from .generators_qc import (
    _fallback_pm_qc_escalation as _fallback_pm_qc_escalation,
)
from .generators_qc import (
    _fallback_qc_research as _fallback_qc_research,
)
from .generators_qc import (
    _normalize_structured_qc_questions as _normalize_structured_qc_questions,
)
from .generators_qc import (
    build_pm_qc_escalation,
    generate_rqca_assessment,
    research_qc_blocker,
)
from .generators_testing import (
    _BUNDLE_HEADER_RE as _BUNDLE_HEADER_RE,
)
from .generators_testing import (
    _REAL_ASSERT_RE as _REAL_ASSERT_RE,
)
from .generators_testing import (
    _RUNNER_TEST_FRAMEWORK as _RUNNER_TEST_FRAMEWORK,
)
from .generators_testing import (
    _TEST_CODE_MAX_CHARS as _TEST_CODE_MAX_CHARS,
)
from .generators_testing import (
    _TEST_CODE_PROMPT_LIMIT as _TEST_CODE_PROMPT_LIMIT,
)
from .generators_testing import (
    _TESTER_CODE_BUDGET_CHARS as _TESTER_CODE_BUDGET_CHARS,
)
from .generators_testing import (
    _TESTER_FILE_MAX_CHARS as _TESTER_FILE_MAX_CHARS,
)
from .generators_testing import (
    _TRIAGE_FAULTS as _TRIAGE_FAULTS,
)
from .generators_testing import (
    _VACUOUS_ASSERT_RE as _VACUOUS_ASSERT_RE,
)
from .generators_testing import (
    _VITEST_GUIDANCE as _VITEST_GUIDANCE,
)
from .generators_testing import (
    _has_meaningful_assertions as _has_meaningful_assertions,
)
from .generators_testing import (
    _previous_attempt_block as _previous_attempt_block,
)
from .generators_testing import (
    _required_test_framework as _required_test_framework,
)
from .generators_testing import (
    _tester_code_view as _tester_code_view,
)
from .generators_testing import (
    generate_contract_vectors,
    generate_integration_tests,
    triage_test_failure,
)
from .providers import _call_with_agent_system as _call_with_agent_system

LOGGER = logging.getLogger(__name__)


def _pkg() -> Any:
    """Return the public ``llm_delegation`` package module.

    Recommendation helpers are resolved through this accessor so that tests
    which ``monkeypatch.setattr`` them on the package namespace still affect
    these call sites after the monolith was split into this package (#186).
    """
    return importlib.import_module(__package__)


__all__ = [
    "MAX_FUSION_NODES",
    "build_deploy_readiness_assessment",
    "build_pm_qc_escalation",
    "generate_compliance_assessment",
    "generate_contract_vectors",
    "generate_integration_tests",
    "generate_master_logic_stream",
    "generate_pm_delivery_summary",
    "generate_pod_audit_verdict",
    "generate_rqca_assessment",
    "generate_security_analysis",
    "generate_vc_commit_strategy",
    "research_qc_blocker",
    "triage_test_failure",
]

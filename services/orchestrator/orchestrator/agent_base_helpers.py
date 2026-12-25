"""Result schemas, support-role specs, and LogicNode extraction helpers for ``agent_base``."""

from __future__ import annotations

import re
from typing import Any


class AgentResult:
    """Structured result returned by BaseAgent.execute()."""

    __slots__ = ("agent_id", "mission_id", "status", "artifacts", "metadata", "errors")

    def __init__(
        self,
        *,
        agent_id: str,
        mission_id: str,
        status: str,
        artifacts: list[dict[str, Any]] | None = None,
        metadata: dict[str, Any] | None = None,
        errors: list[str] | None = None,
    ) -> None:
        self.agent_id = agent_id
        self.mission_id = mission_id
        self.status = status  # "ok" | "partial" | "failed"
        self.artifacts: list[dict[str, Any]] = artifacts or []
        self.metadata: dict[str, Any] = metadata or {}
        self.errors: list[str] = errors or []

    def to_dict(self) -> dict[str, Any]:
        return {
            "agent_id": self.agent_id,
            "mission_id": self.mission_id,
            "status": self.status,
            "artifacts": self.artifacts,
            "metadata": self.metadata,
            "errors": self.errors,
        }


class ValidationResult:
    """Structured result returned by BaseAgent.validate()."""

    __slots__ = ("agent_id", "mission_id", "passed", "findings", "blocking")

    def __init__(
        self,
        *,
        agent_id: str,
        mission_id: str,
        passed: bool,
        findings: list[str] | None = None,
        blocking: bool = False,
    ) -> None:
        self.agent_id = agent_id
        self.mission_id = mission_id
        self.passed = passed
        self.findings: list[str] = findings or []
        self.blocking = blocking

    def to_dict(self) -> dict[str, Any]:
        return {
            "agent_id": self.agent_id,
            "mission_id": self.mission_id,
            "passed": self.passed,
            "findings": self.findings,
            "blocking": self.blocking,
        }


class AgentReport:
    """Structured report returned by BaseAgent.report()."""

    __slots__ = ("agent_id", "mission_id", "summary", "evidence", "verdict")

    def __init__(
        self,
        *,
        agent_id: str,
        mission_id: str,
        summary: str,
        evidence: list[dict[str, Any]] | None = None,
        verdict: str = "PASS",
    ) -> None:
        self.agent_id = agent_id
        self.mission_id = mission_id
        self.summary = summary
        self.evidence: list[dict[str, Any]] = evidence or []
        self.verdict = verdict  # "PASS" | "FAIL" | "PARTIAL"

    def to_dict(self) -> dict[str, Any]:
        return {
            "agent_id": self.agent_id,
            "mission_id": self.mission_id,
            "summary": self.summary,
            "evidence": self.evidence,
            "verdict": self.verdict,
        }


_SUPPORT_ROLE_SPECS: dict[str, dict[str, str]] = {
    "BROKER": {
        "action_kind": "api_routing_budget",
        "domain": "api_governance",
        "protocol": "rho",
    },
    "ACCOUNTANT": {
        "action_kind": "cost_ledger_audit",
        "domain": "finops",
        "protocol": "rho",
    },
    "SECURITY": {
        "action_kind": "security_threat_scan",
        "domain": "security",
        "protocol": "delta",
    },
    "IS": {
        "action_kind": "knowledge_lake_sync",
        "domain": "knowledge",
        "protocol": "sigma",
    },
    "VC": {
        "action_kind": "provenance_commit_plan",
        "domain": "version_control",
        "protocol": "beta",
    },
    "COMPLIANCE": {
        "action_kind": "license_spdx_audit",
        "domain": "compliance",
        "protocol": "delta",
    },
    "HW": {
        "action_kind": "target_profile_hint",
        "domain": "runtime_profile",
        "protocol": "alpha",
    },
    "TESTER": {
        "action_kind": "integration_test_suite",
        "domain": "quality_assurance",
        "protocol": "delta",
    },
    "DEPLOY": {
        "action_kind": "source_bundle_packaging",
        "domain": "delivery",
        "protocol": "beta",
    },
    "DEPABS": {
        "action_kind": "dependency_sbom_absorption",
        "domain": "dependencies",
        "protocol": "sigma",
    },
    "TESTDATA": {
        "action_kind": "synthetic_fixture_seed",
        "domain": "test_data",
        "protocol": "beta",
    },
    "RQCA": {
        "action_kind": "sandbox_runtime_qc",
        "domain": "runtime_qc",
        "protocol": "delta",
    },
    "DESIGNER": {
        "action_kind": "ui_ux_visual_design_qc",
        "domain": "experience_design",
        "protocol": "omega",
    },
    "AUDIO": {
        "action_kind": "audio_sfx_music_design",
        "domain": "audio_design",
        "protocol": "beta",
    },
}

_LOGICNODE_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "function",
        re.compile(
            r"\b(?:def|function|fn|func|fun)\s+([A-Za-z_][\w']*)"
            r"|([A-Za-z_][\w.]*)\s*<-\s*function\b"
            r"|([A-Za-z_][\w]*)\s*\[[^\]]*\]\s*:="
            r"|\blet\s+(?:rec\s+)?([a-z_][\w']*)\s+[a-z_(]"
            r"|^([a-z_][\w']*)\s*::",
            re.MULTILINE,
        ),
    ),
    (
        "class",
        re.compile(
            r"\b(?:class|struct|enum|interface|trait|classdef|module|data|newtype|type)\s+([A-Za-z_][\w']*)"
        ),
    ),
    (
        "module_dependency",
        re.compile(
            r"\b(?:import|from|using|require|use|open|include|library)\s+([A-Za-z_][\w.:/]*)"
        ),
    ),
)

_IGNORED_CONCEPTS = frozenset({"in", "and", "rec", "type"})


def extract_logicnodes_from_source(
    *,
    agent_id: str,
    language_key: str,
    mission_id: str,
    source_payload: Any,
    language: str,
) -> list[dict[str, Any]]:
    """Produce source-reflective LogicNodes across all 20 specialist languages."""
    source = str(source_payload or "")
    if not source.strip():
        return []
    logicnodes: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for domain, pattern in _LOGICNODE_PATTERNS:
        for match in pattern.finditer(source):
            concept = next((g for g in match.groups() if g), "").strip()
            if concept in _IGNORED_CONCEPTS:
                continue
            key = (domain, concept.lower())
            if not concept or key in seen:
                continue
            seen.add(key)
            node_id = f"{mission_id}:{language_key or language}:{len(logicnodes)}"
            logicnodes.append(
                {
                    "node_id": node_id,
                    "domain": domain,
                    "concept": concept,
                    "intent": f"Preserve {domain} behavior for {concept}.",
                    "language": language,
                    "source": "specialist_agent",
                    "agent_id": agent_id,
                }
            )
            if len(logicnodes) >= 20:
                return logicnodes
    if logicnodes:
        return logicnodes
    return [
        {
            "node_id": f"{mission_id}:{language_key or language}:0",
            "domain": "source_behavior",
            "concept": "source_payload",
            "intent": "Preserve behavior described by the provided source payload.",
            "language": language,
            "source": "specialist_agent",
            "agent_id": agent_id,
        }
    ]

"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState, Suspense } from "react";

import { PageHeader } from "../../../components/page-header";
import { OperatorAuthErrorAction } from "../../../components/operator-auth-error-action";
import { Panel } from "../../../components/panel";
import { useConfirm } from "../../../components/dialog-provider";
import { ErrorBoundary } from "../../../components/error-boundary";
import {
  getMission,
  getMissionChainTrace,
  getMissionEvents,
  getOperationsAgents,
  listMissionAuditReports,
  missionStateStreamUrl,
  parseLiveStateStreamMessage,
  listOperationsLogicNodes,
  missionApiUrl,
  continueMissionSpend,
  resolveMissionQcBlock,
  updateMissionStateWithVault,
  updateMissionMetadata,
  getMissionTokenUsage,
} from "../../../lib/api-client";
import { Tooltip } from "../../../components/tooltip";
import { GLOSSARY } from "../../../lib/glossary";
import { humanizeState, isTerminalState, normalizeState } from "../../../lib/format";
import {
  completionBlockReason,
  getQcBlockerResolution,
  missionDisplayState,
  missionTitle,
  shortMissionId,
} from "../../../lib/mission-status";
import { operatorRecoveryMessage } from "../../../lib/operator-auth-error";
import {
  deriveMissionPhaseDescriptor,
} from "../../../lib/smelt-cycle";
import type {
  MissionEvent,
  MissionChainTrace,
  MissionRecord,
  OperationsAgentRecord,
  OperationsAuditReportRecord,
  OperationsLogicNodeRecord,
  FeatureContract,
  LlmUsageSummary,
} from "../../../lib/types";

// Import all 22 panels from the structured subfolders
import {
  MissionSignalsPanel,
  MissionProgressPanel,
  LogicNodeProgressPanel,
  GeneratedOutputPanel,
  AgentHarnessPanel,
  DeliveryPanel,
  ChainOfCommandTracePanel,
  RouteProvenancePanel,
  PmFeatureContractPanel,
  MissionCharterPanel,
  MissionContractPanel,
  ActiveAgentsPanel,
  EquivalenceReportPanel,
  SecurityCompliancePanel,
  DependencyAbsorptionPanel,
  RuntimeQcPanel,
  AimPanel,
  FusionPanel,
  LogicClustersPanel,
  PodGroupStandardsPanel,
  KnowledgeLakePanel,
  CostPanel,
  AuditEvidencePanel,
  MissionEventLogPanel,
} from "./panels";

const POLL_INTERVAL_MS = 2500;
const STREAM_REFRESH_DEBOUNCE_MS = 500;

function lifecycleEngineLabel(value: string | null | undefined): string | null {
  const normalized = (value ?? "").trim().toLowerCase();
  if (!normalized) return null;
  if (normalized === "mission_flow_v2" || normalized === "missionflow_v2") return "MissionFlow V2";
  if (normalized === "langgraph") return "LangGraph";
  if (normalized === "legacy_v1") return "Legacy V1";
  return value ?? null;
}

function isAgentActive(agent: OperationsAgentRecord, missionId: string): boolean {
  const state = normalizeState(agent.state);
  return (
    agent.active_mission_ids.includes(missionId) &&
    state !== "IDLE" &&
    state !== "PAUSED" &&
    state !== "ERROR"
  );
}

function nodeConfidence(node: OperationsLogicNodeRecord): number | null {
  const candidate = node.node.confidence;
  if (typeof candidate === "number" && Number.isFinite(candidate)) {
    return candidate > 1 ? candidate / 100 : candidate;
  }
  return null;
}

function MissionDetailPageContent() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const missionId = searchParams.get("id") ?? "";
  const stayOnDetail = searchParams.get("stay") === "1";
  const confirm = useConfirm();
  const wasBlockedRef = useRef<boolean | null>(null);

  const [mission, setMission] = useState<MissionRecord | null>(null);
  const [events, setEvents] = useState<MissionEvent[]>([]);
  const [logicNodes, setLogicNodes] = useState<OperationsLogicNodeRecord[]>([]);
  const [chainTrace, setChainTrace] = useState<MissionChainTrace | null>(null);
  const [activeAgents, setActiveAgents] = useState<OperationsAgentRecord[]>([]);
  const [auditReports, setAuditReports] = useState<OperationsAuditReportRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [pausedMonitor, setPausedMonitor] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [lastUpdatedAt, setLastUpdatedAt] = useState<string | null>(null);
  const [transportMode, setTransportMode] = useState<"stream" | "poll" | "paused">("poll");
  const [streamEventsSeen, setStreamEventsSeen] = useState(0);
  const [streamErrors, setStreamErrors] = useState(0);
  const [pollFallbackTicks, setPollFallbackTicks] = useState(0);
  const [tokenUsage, setTokenUsage] = useState<LlmUsageSummary | null>(null);
  const [activeTab, setActiveTab] = useState<"execution" | "agents" | "artifacts" | "contracts" | "events">("execution");
  // 6E — Inline name edit state.
  const [editingName, setEditingName] = useState(false);
  const [nameInput, setNameInput] = useState("");
  const [nameSaving, setNameSaving] = useState(false);
  const nameInputRef = useRef<HTMLInputElement>(null);
  const lastStreamRefreshRef = useRef(0);
  // Monotonic request id — loadDetails also runs on a polling interval, so
  // multiple requests can be in flight at once. A response for a superseded
  // missionId (or a stale poll tick after navigating away) must never
  // overwrite state for the mission actually being viewed.
  const detailsRequestIdRef = useRef(0);

  const loadDetails = useCallback(async (opts?: { manual?: boolean }) => {
    if (!missionId) {
      return;
    }
    if (opts?.manual) {
      setRefreshing(true);
    }
    const requestId = ++detailsRequestIdRef.current;
    try {
      const [missionData, missionEvents, missionChain, nodes, agentSnapshot, reports, tokenUsageData] = await Promise.all([
        getMission(missionId),
        getMissionEvents(missionId, 60),
        getMissionChainTrace(missionId),
        listOperationsLogicNodes({ limit: 400, missionId }),
        getOperationsAgents({ missionLimit: 300, assignmentLimit: 300, eventLimit: 200 }),
        listMissionAuditReports(missionId, 50).catch(() => [] as OperationsAuditReportRecord[]),
        getMissionTokenUsage(missionId).catch(() => null),
      ]);
      if (detailsRequestIdRef.current !== requestId) {
        return;
      }
      setMission(missionData);
      setEvents(missionEvents);
      setChainTrace(missionChain);
      setLogicNodes(nodes);
      setActiveAgents(agentSnapshot.agents.filter((agent: OperationsAgentRecord) => isAgentActive(agent, missionId)));
      setAuditReports(reports);
      setTokenUsage(tokenUsageData);
      setError(null);
      setLastUpdatedAt(new Date().toISOString());
    } catch (loadError) {
      if (detailsRequestIdRef.current !== requestId) {
        return;
      }
      setError(
        operatorRecoveryMessage(
          loadError instanceof Error ? loadError.message : "Unable to load mission details.",
        ),
      );
    } finally {
      if (detailsRequestIdRef.current === requestId) {
        setLoading(false);
        setRefreshing(false);
      }
    }
  }, [missionId]);

  useEffect(() => {
    setLoading(true);
    void loadDetails();
  }, [missionId, loadDetails]);

  const isTerminal = isTerminalState(mission?.state);

  useEffect(() => {
    if (!missionId) {
      return;
    }
    if (pausedMonitor || isTerminal) {
      setTransportMode("paused");
      return;
    }

    const startPollingFallback = () => {
      setTransportMode("poll");
      void loadDetails();
      const intervalId = window.setInterval(() => {
        setPollFallbackTicks((count) => count + 1);
        void loadDetails();
      }, POLL_INTERVAL_MS);
      return () => window.clearInterval(intervalId);
    };

    if (typeof window === "undefined" || typeof window.EventSource === "undefined") {
      return startPollingFallback();
    }

    const streamUrl = missionStateStreamUrl({
      missionId,
      includeAgentEvents: true,
    });
    const eventSource = new EventSource(streamUrl);
    let closeFallback: (() => void) | null = null;
    let streamOpen = false;

    eventSource.onopen = () => {
      streamOpen = true;
      setTransportMode("stream");
      setError(null);
      if (closeFallback) {
        closeFallback();
        closeFallback = null;
      }
    };

    eventSource.onerror = () => {
      setStreamErrors((count) => count + 1);
      if (!streamOpen) {
        if (!closeFallback) {
          closeFallback = startPollingFallback();
        }
        return;
      }
      streamOpen = false;
      eventSource.close();
      if (!closeFallback) {
        closeFallback = startPollingFallback();
      }
    };

    eventSource.addEventListener("state_event", (streamEvent: MessageEvent<string>) => {
      const parsed = parseLiveStateStreamMessage(streamEvent.data);
      if (!parsed) {
        return;
      }
      if (parsed.mission_id !== missionId) {
        return;
      }
      setStreamEventsSeen((count) => count + 1);
      const now = Date.now();
      if ((now - lastStreamRefreshRef.current) < STREAM_REFRESH_DEBOUNCE_MS) {
        return;
      }
      lastStreamRefreshRef.current = now;
      void loadDetails();
    });

    // Keep a periodic heartbeat poll running even when SSE is connected so token
    // spend, active_workers, and live_execution per-file progress never freeze
    // between state transitions (observed ~50m stale dashboard in v2.1.0).
    const heartbeatId = window.setInterval(() => {
      if (document.visibilityState === "visible") {
        void loadDetails();
      }
    }, 10_000);
    const onFocusOrVisible = () => {
      if (document.visibilityState === "visible") {
        void loadDetails();
      }
    };
    window.addEventListener("focus", onFocusOrVisible);
    document.addEventListener("visibilitychange", onFocusOrVisible);

    return () => {
      window.clearInterval(heartbeatId);
      window.removeEventListener("focus", onFocusOrVisible);
      document.removeEventListener("visibilitychange", onFocusOrVisible);
      eventSource.close();
      if (closeFallback) {
        closeFallback();
      }
    };
  }, [missionId, pausedMonitor, isTerminal, loadDetails]);

  const verifiedCount = useMemo(
    () =>
      logicNodes.filter((node) => {
        const status = node.node.status;
        return typeof status === "string" && normalizeState(status) === "VERIFIED";
      }).length,
    [logicNodes],
  );

  const phaseDescriptor = useMemo(
    () =>
      deriveMissionPhaseDescriptor({
        missionState: mission?.state ?? "QUEUED",
        events,
        logicNodeCount: logicNodes.length,
        verifiedLogicNodeCount: verifiedCount,
        routingVersion:
          chainTrace?.routing_version ??
          (typeof mission?.metadata?.routing_version === "string"
            ? mission.metadata.routing_version
            : null),
      }),
    [chainTrace?.routing_version, events, logicNodes.length, mission?.metadata, mission?.state, verifiedCount],
  );

  const lifecycleEngine = useMemo(() => {
    const authoritative = lifecycleEngineLabel(
      mission?.lifecycle_engine ??
        chainTrace?.lifecycle_engine ??
        (typeof mission?.metadata?.lifecycle_engine === "string"
          ? mission.metadata.lifecycle_engine
          : null),
    );
    if (authoritative) return authoritative;
    if (phaseDescriptor.model === "v2") return "MissionFlow V2";
    const rv = (chainTrace?.routing_version ?? "").toLowerCase();
    if (rv.includes("langgraph")) return "LangGraph";
    return "Legacy V1";
  }, [
    mission?.lifecycle_engine,
    mission?.metadata,
    chainTrace?.lifecycle_engine,
    chainTrace?.routing_version,
    phaseDescriptor.model,
  ]);

  const phaseIndex = phaseDescriptor.phaseIndex;
  const phaseName = phaseDescriptor.phaseName;
  const phaseLabel = phaseDescriptor.model === "v2" ? "Mission phase" : "Smelt phase";
  const phaseStepperTitle =
    phaseDescriptor.model === "v2" ? "Mission Phase Stepper" : "Smelt-Cycle Phase Stepper";
  const phaseStepperAriaLabel =
    phaseDescriptor.model === "v2" ? "Mission flow phases" : "Smelt cycle phases";

  const avgConfidence = useMemo(() => {
    const values = logicNodes.map((node) => nodeConfidence(node)).filter((value): value is number => value !== null);
    if (values.length === 0) {
      return "N/A";
    }
    const average = values.reduce((sum, value) => sum + value, 0) / values.length;
    return `${Math.round(average * 1000) / 10}%`;
  }, [logicNodes]);

  const buildArtifacts = useMemo(
    () => chainTrace?.build_artifacts ?? [],
    [chainTrace],
  );
  const generatedCodeArtifact = useMemo(
    () => buildArtifacts.find((artifact) => artifact.artifact_type === "generated_code") ?? null,
    [buildArtifacts],
  );
  const featureContract = chainTrace?.feature_contract ?? null;
  const missionCharter = chainTrace?.mission_charter ?? null;
  const missionContract = chainTrace?.mission_contract ?? null;
  const logicClusters = chainTrace?.logic_clusters?.clusters ?? [];
  const podGroupStandards = useMemo(
    () => Object.entries(chainTrace?.pod_group_standards ?? {}),
    [chainTrace],
  );
  const fetchResult = chainTrace?.fetch_result ?? null;
  const applicationIntelligenceMap = chainTrace?.application_intelligence_map ?? null;
  const equivalenceReport = chainTrace?.equivalence_report ?? null;
  const securityComplianceReport = chainTrace?.security_compliance_report ?? null;
  const dependencyInventory = chainTrace?.dependency_inventory ?? null;
  const dependencyClassificationReport = chainTrace?.dependency_classification_report ?? null;
  const dependencyAbsorptionReport = chainTrace?.dependency_absorption_report ?? null;
  const depabsExecution = chainTrace?.depabs_execution ?? null;
  const sbomDelta = chainTrace?.sbom_delta ?? null;
  const dependencySurvivalJustifications = useMemo(
    () => chainTrace?.dependency_survival_justifications ?? [],
    [chainTrace],
  );
  const testdataManifest = chainTrace?.testdata_manifest ?? null;
  const runtimeQcReport = chainTrace?.runtime_qc_report ?? null;
  const masterLogicStream = chainTrace?.master_logic_stream ?? null;
  const deliverySummary = chainTrace?.delivery_summary ?? null;

  const [continuingSpend, setContinuingSpend] = useState(false);
  const [resolvingQc, setResolvingQc] = useState(false);
  const spendCap = mission?.metadata?.spend_cap;
  const spendPaused = mission?.state?.toUpperCase() === "VERIFIED" && (
    mission.metadata?.spend_cap_hit === true ||
    (typeof spendCap === "object" && spendCap !== null && "state" in spendCap && spendCap.state === "pause")
  );
  const blockInfo = mission ? completionBlockReason(mission) : null;
  const qcResolution = useMemo(() => getQcBlockerResolution(mission), [mission]);

  useEffect(() => {
    wasBlockedRef.current = null;
  }, [missionId]);

  useEffect(() => {
    if (!mission || stayOnDetail || !qcResolution || !qcResolution.needsUserInput) {
      if (mission) {
        wasBlockedRef.current = Boolean(blockInfo);
      }
      return;
    }
    const prevBlocked = wasBlockedRef.current;
    wasBlockedRef.current = true;
    // Redirect automatically to PM Chat when an operator is watching a live mission
    // transition into a QC block requiring input (or just landed on a freshly blocked one).
    if (prevBlocked === true) {
      return;
    }
    if (typeof window !== "undefined") {
      const markerKey = `qc-chat-redirect:${mission.mission_id}:${qcResolution.generatedAt ?? qcResolution.diagnosisSummary.slice(0, 48)}`;
      if (window.sessionStorage.getItem(markerKey)) {
        return;
      }
      if (prevBlocked === false || mission.metadata?.qc_blocker_resolution) {
        window.sessionStorage.setItem(markerKey, "1");
        router.push(`/chat?resolveBlockedMissionId=${encodeURIComponent(mission.mission_id)}`);
      }
    }
  }, [blockInfo, mission, qcResolution, router, stayOnDetail]);

  async function triggerAutoQcRepair() {
    if (!mission || resolvingQc) return;
    setResolvingQc(true);
    setActionError(null);
    try {
      await resolveMissionQcBlock(mission.mission_id, {});
      await loadDetails();
    } catch (resolveErr) {
      setActionError(
        operatorRecoveryMessage(
          resolveErr instanceof Error ? resolveErr.message : "Could not trigger agent QC research and repair.",
        ),
      );
    } finally {
      setResolvingQc(false);
    }
  }

  async function continueSpend() {
    if (!mission || !spendPaused || continuingSpend) return;
    setContinuingSpend(true);
    setActionError(null);
    try {
      const approved = await confirm({
        title: "Continue past the spend cap?",
        message: "The Factory will reuse this build and check the remaining delivery gates. Additional model calls may incur charges.",
        confirmText: "Continue mission",
        cancelText: "Keep paused",
      });
      if (approved) {
        await continueMissionSpend(mission.mission_id);
        await loadDetails();
      }
    } catch (error) {
      setActionError(operatorRecoveryMessage(
        error instanceof Error ? error.message : "Could not continue this mission.",
      ));
    } finally {
      setContinuingSpend(false);
    }
  }

  async function cancelMission() {
    if (!mission) {
      return;
    }
    const confirmed = await confirm({
      title: "Cancel Mission?",
      message:
        `This will immediately stop all active agents for mission ${mission.mission_id.slice(0, 16)}\u2026` +
        " Any work in progress will be lost and the mission will be marked FAILED. This cannot be undone.",
      confirmText: "Yes, Cancel Mission",
      cancelText: "Keep Running",
      dangerous: true,
    });
    if (!confirmed) {
      return;
    }
    setActionError(null);
    try {
      await updateMissionStateWithVault({
        mission_id: mission.mission_id,
        new_state: "FAILED",
        expected_state: mission.state,
      });
      await loadDetails();
    } catch (requestError) {
      setActionError(
        operatorRecoveryMessage(
          requestError instanceof Error ? requestError.message : "Mission state update failed.",
        ),
      );
    }
  }

  /** 6E — Begin editing the mission name. */
  function startEditName() {
    const meta = (mission?.metadata as Record<string, unknown> | undefined) ?? {};
    const currentName =
      String(meta.operator_name ?? meta.name ?? "").trim() ||
      (mission ? missionTitle(mission) : "");
    setNameInput(currentName);
    setEditingName(true);
    requestAnimationFrame(() => nameInputRef.current?.focus());
  }

  /** 6E — Commit the edited name to the backend. */
  async function saveName() {
    if (!mission) return;
    const trimmed = nameInput.trim();
    setEditingName(false);
    const meta = (mission.metadata as Record<string, unknown> | undefined) ?? {};
    const currentDisplayed =
      String(meta.operator_name ?? meta.name ?? "").trim() || missionTitle(mission);
    if (!trimmed || trimmed === currentDisplayed) {
      return;
    }
    setNameSaving(true);
    setActionError(null);
    try {
      const updated = await updateMissionMetadata(mission.mission_id, {
        operator_name: trimmed,
        name: trimmed,
      });
      setMission(updated);
    } catch {
      setActionError("Could not save mission name \u2014 the backend may not support PATCH yet.");
    } finally {
      setNameSaving(false);
    }
  }

  function pauseMonitor() {
    setPausedMonitor((prev) => !prev);
  }

  const activePhaseElapsedLabel = useMemo(() => {
    if (isTerminal) return null;
    const latestTs =
      (chainTrace?.events && chainTrace.events.length > 0
        ? chainTrace.events[chainTrace.events.length - 1]?.ts
        : null) ??
      (events.length > 0 ? events[0]?.ts : null) ??
      mission?.created_at ??
      null;
    if (!latestTs) return null;
    const parsed = new Date(latestTs).getTime();
    if (Number.isNaN(parsed)) return null;
    const seconds = Math.max(0, Math.floor((Date.now() - parsed) / 1000));
    if (seconds < 60) return `${seconds}s`;
    const minutes = Math.floor(seconds / 60);
    return `${minutes}m ${seconds % 60}s`;
  }, [chainTrace?.events, events, isTerminal, mission?.created_at]);

  const hasDependencyArtifacts = Boolean(
    dependencyInventory || dependencyClassificationReport || dependencyAbsorptionReport,
  );
  const hasAimArtifact = Boolean(applicationIntelligenceMap);
  const hasFusionArtifact = Boolean(masterLogicStream);
  const hasKnowledgeArtifact = Boolean(fetchResult);
  const hasSkippedOptionalStages =
    !hasAimArtifact || !hasDependencyArtifacts || !hasFusionArtifact || !hasKnowledgeArtifact;

  return (
    <div className="page shell-page">
      <PageHeader
        eyebrow="Mission Detail"
        title={
          mission ? (() => {
            // Operator-set name first, then the contract title / prompt, so the
            // heading is never just a truncated id.
            const meta = (mission.metadata as Record<string, unknown> | undefined) ?? {};
            const missionName =
              String(meta.operator_name ?? meta.name ?? "").trim() ||
              missionTitle(mission);
            return (
              <span className="mission-name-edit-wrap">
                {editingName ? (
                  /* Edit mode */
                  <>
                    <input
                      ref={nameInputRef}
                      type="text"
                      className="mission-name-input"
                      value={nameInput}
                      maxLength={120}
                      aria-label="Mission name"
                      onChange={(e) => setNameInput(e.target.value)}
                      onKeyDown={(e) => {
                        if (e.key === "Enter") void saveName();
                        if (e.key === "Escape") setEditingName(false);
                      }}
                      onBlur={() => void saveName()}
                    />
                    <button
                      type="button"
                      className="mission-name-edit-btn"
                      aria-label="Cancel editing"
                      onMouseDown={(e) => {
                        e.preventDefault();
                        setEditingName(false);
                      }}
                      onClick={() => setEditingName(false)}
                    >
                      {"\u2715"}
                    </button>
                  </>
                ) : (
                  /* Display mode */
                  <>
                    {missionName ? (
                      <>
                        <span>{missionName}</span>{" "}
                        <span className="mono-id mission-heading-id" style={{ marginLeft: "0.45rem" }}>
                          {shortMissionId(mission.mission_id)}
                        </span>

                        {(mission?.metadata as Record<string, unknown> | undefined)?.source === "fallback" && (
                          <span className="status-badge error" role="alert" aria-live="polite" style={{ marginLeft: "1rem", verticalAlign: "middle" }} title="Mission generated via LLM fallback route due to provider outage.">
                            {"\u26A0\uFE0F"} FALLBACK ROUTE
                          </span>
                        )}
                      </>
                    ) : (
                      <>
                        Mission{" "}
                        <span className="mono-id">{mission.mission_id.slice(0, 12)}{"\u2026"}</span>

                        {(mission?.metadata as Record<string, unknown> | undefined)?.source === "fallback" && (
                          <span className="status-badge error" role="alert" aria-live="polite" style={{ marginLeft: "1rem", verticalAlign: "middle" }} title="Mission generated via LLM fallback route due to provider outage.">
                            {"\u26A0\uFE0F"} FALLBACK ROUTE
                          </span>
                        )}
                      </>
                    )}
                    <button
                      type="button"
                      className="mission-name-edit-btn"
                      aria-label="Edit mission name"
                      title="Click to rename this mission"
                      onClick={startEditName}
                    >
                      {nameSaving ? "\u2026" : "\u270E"}
                    </button>
                  </>
                )}
              </span>
            );
          })()
          : "Mission Detail"
        }
        description={
          mission
            ? (() => {
                const block = completionBlockReason(mission);
                return block
                  ? `Blocked by ${block.gate.toLowerCase()}: ${block.reason}`
                  : `Status ${missionDisplayState(mission)}. Phases, agents, artifacts, and events for this mission.`;
              })()
            : "Loading mission diagnostics."
        }
        actions={
          <div className="inline-actions">
            <Link href="/missions" className="secondary-button shell-link-button">
              Back to Missions
            </Link>
            {mission && (
              <Link
                href={`/chat?continueMissionId=${encodeURIComponent(mission.mission_id)}`}
                className="secondary-button shell-link-button"
              >
                Continue with PM
              </Link>
            )}
            <button
              type="button"
              className="secondary-button"
              data-testid="mission-detail-refresh"
              disabled={refreshing}
              onClick={() => void loadDetails({ manual: true })}
              title="Refresh mission status, file progress, and token spend now"
            >
              {refreshing ? "Refreshing…" : "Refresh"}
            </button>
            {/* A finished mission has nothing to pause or cancel: show its state
                instead of disabled controls that still looked clickable. */}
            {!mission || isTerminal ? null : (
              <>
                <button
                  type="button"
                  className="secondary-button"
                  title="Toggle live refresh without affecting backend execution"
                  onClick={pauseMonitor}
                >
                  {pausedMonitor ? "Resume Monitor" : "Pause Monitor"}
                </button>
                <button
                  type="button"
                  className="danger-button"
                  onClick={() => void cancelMission()}
                >
                  Cancel Mission
                </button>
              </>
            )}
          </div>
        }
      />

      {error && (
        <div className="error-box">
          {error}
          <OperatorAuthErrorAction error={error} />
        </div>
      )}
      {actionError && (
        <div className="error-box">
          {actionError}
          <OperatorAuthErrorAction error={actionError} />
        </div>
      )}
      {pausedMonitor && (
        <p className="warning-box">Live refresh paused locally. Click "Resume Monitor" to continue.</p>
      )}
      {blockInfo && blockInfo.gate !== "Spend cap" && qcResolution && (
        <section className="warning-box" role="status" aria-label="QC Blocker Resolution" style={{ display: "grid", gap: "8px" }}>
          <div>
            <strong>Blocked at {blockInfo.gate}:</strong> {qcResolution.diagnosisSummary}
          </div>
          {qcResolution.rootCauses.length > 0 && (
            <ul style={{ margin: 0, paddingLeft: "1.2rem" }}>
              {qcResolution.rootCauses.slice(0, 4).map((cause, idx) => (
                <li key={idx}>{cause}</li>
              ))}
            </ul>
          )}
          <div className="inline-actions">
            <Link
              href={`/chat?resolveBlockedMissionId=${encodeURIComponent(mission!.mission_id)}`}
              className="primary-button shell-link-button"
            >
              Resolve in PM Chat (Choose Options)
            </Link>
            <button
              type="button"
              className="secondary-button"
              onClick={() => void triggerAutoQcRepair()}
              disabled={resolvingQc}
            >
              {resolvingQc ? "Dispatching Agents\u2026" : "Auto-Research & Fix Now"}
            </button>
          </div>
        </section>
      )}
      {Boolean(
        chainTrace?.delivery_summary?.degraded ||
          (mission?.metadata as Record<string, unknown> | undefined)?.generation_degraded,
      ) && (
        <p className="warning-box" role="status">
          Degraded fallback path detected: specialist generation used fallback output
          {(mission?.metadata as Record<string, unknown> | undefined)?.generation_degraded_blocked
            ? " and completion was blocked by MISSION_FALLBACK_POLICY."
            : " (marked degraded for transparency)."}
        </p>
      )}

      {mission?.state === "COMPLETE" && deliverySummary && (
        <section className="delivery-banner" aria-label="Mission delivery summary">
          <div>
            <p className="eyebrow">Delivered</p>
            <h2>{deliverySummary.delivery_title}</h2>
            <p>
              {(() => {
                const raw = String(deliverySummary.delivery_summary ?? "");
                if (raw.length <= 260 || !raw.endsWith("...")) return raw;
                const cut = raw.slice(0, 260).lastIndexOf(" ");
                return cut > 80 ? `${raw.slice(0, cut)}…` : raw;
              })()}
            </p>
            {(() => {
              const meta = (mission.metadata as Record<string, unknown> | undefined) ?? {};
              const sec = meta.security_qc_report as Record<string, unknown> | undefined;
              const vis = meta.visual_qc_report as Record<string, unknown> | undefined;
              const rqc = meta.runtime_qc_report as Record<string, unknown> | undefined;
              const eqv = meta.equivalence_report as Record<string, unknown> | undefined;
              const behav = eqv?.behavioural as Record<string, unknown> | undefined;
              const stubbed = Array.isArray(rqc?.external_deps_stubbed) ? (rqc.external_deps_stubbed as string[]) : [];
              const warns: string[] = [];
              if (String(sec?.verdict ?? "").toUpperCase() === "FAIL") warns.push("Security QC reported FAIL");
              if (String(vis?.verdict ?? "").toUpperCase() === "FAIL") warns.push("Visual/UX/Audio QC reported FAIL");
              if (String(behav?.status ?? "").toLowerCase() === "failed") warns.push("Behavioral equivalence reported FAILED");
              if (String(rqc?.verdict ?? "").toUpperCase() === "DRY_RUN") warns.push("Runtime QC was DRY_RUN (not live)");
              if (stubbed.length > 0) warns.push(`Typecheck stubbed external deps (${stubbed.join(", ")})`);
              if (warns.length === 0) return null;
              return (
                <p className="warning-box" role="status" style={{ marginTop: "0.4rem", padding: "0.35rem 0.6rem", fontSize: "0.82rem" }}>
                  Note: {warns.join(" · ")}. Review Requirement Receipts in Output before deploying.
                </p>
              );
            })()}
            {deliverySummary.usage_notes && (
              <p className="muted">{deliverySummary.usage_notes}</p>
            )}
          </div>
          <div className="delivery-banner-actions">
            {generatedCodeArtifact && (
              <>
                <Link
                  href={`/missions/output?id=${encodeURIComponent(missionId)}`}
                  className="primary-button shell-link-button"
                >
                  View Generated Code
                </Link>
                <a
                  className="secondary-button shell-link-button"
                  href={missionApiUrl(
                    `/v1/missions/${encodeURIComponent(missionId)}/artifact?artifact_type=generated_code`,
                  )}
                >
                  Download
                </a>
              </>
            )}
            {!generatedCodeArtifact && deliverySummary.primary_artifact_type && (
              <span className="muted">{deliverySummary.primary_artifact_type}</span>
            )}
          </div>
        </section>
      )}

      <ErrorBoundary>
        <MissionProgressPanel
          mission={mission}
          chainTrace={chainTrace}
          events={events}
          phaseLabel={phaseLabel}
          phaseName={phaseName}
          lastUpdatedAt={lastUpdatedAt}
          transportMode={transportMode}
          streamEventsSeen={streamEventsSeen}
          pollFallbackTicks={pollFallbackTicks}
          activeAgentCount={activeAgents.length}
          buildArtifactCount={buildArtifacts.length}
          plannedSlices={missionCharter?.slices ?? featureContract?.slices}
          tokenUsage={tokenUsage}
        />
      </ErrorBoundary>

      {!mission && loading ? (
        <Panel title="Mission Phase Stepper">
          <p className="muted">Loading mission phase timeline…</p>
        </Panel>
      ) : (
      <Panel title={phaseStepperTitle}>
        <ol className="phase-stepper" aria-label={phaseStepperAriaLabel}>
          {phaseDescriptor.phases.map((phase, index) => {
            const isFinishedMission = mission?.state === "COMPLETE" && index === phaseIndex;
            const complete = index < phaseIndex || isFinishedMission;
            const active = index === phaseIndex && !isFinishedMission;
            return (
              <li
                key={phase}
                className={`phase-step ${complete ? "complete" : ""} ${active ? "active" : ""}`}
                aria-current={active ? "step" : undefined}
              >
                <span
                  className="phase-marker"
                  aria-label={complete ? "Completed" : active ? "Active" : "Pending"}
                >
                  {complete ? "\u2713" : active ? "\u25CF" : "\u25CB"}
                </span>
                {GLOSSARY[phase.toUpperCase().replace(/\s/g, "_")] ??
                GLOSSARY[phase] ? (
                  <Tooltip
                    content={
                      (GLOSSARY[phase.toUpperCase().replace(/\s/g, "_")] ?? GLOSSARY[phase])
                        .definition
                    }
                    side="bottom"
                  >
                    <span className="phase-name">{phase}</span>
                  </Tooltip>
                ) : (
                  <span className="phase-name">{phase}</span>
                )}
                {active && activePhaseElapsedLabel && (
                  <span className="phase-elapsed-badge" title="Elapsed time in current phase">
                    {activePhaseElapsedLabel}
                  </span>
                )}
              </li>
            );
          })}
        </ol>
      </Panel>
      )}

      {/* Phase 2B — Tabbed progressive disclosure replacing the flat 22-panel grid */}
      <div className="mission-tabs" role="tablist" aria-label="Mission detail sections">
        {(["execution", "agents", "artifacts", "contracts", "events"] as const).map((tab) => (
          <button
            key={tab}
            type="button"
            role="tab"
            aria-selected={activeTab === tab}
            aria-controls={`tab-panel-${tab}`}
            className={`mission-tab${activeTab === tab ? " active" : ""}`}
            onClick={() => setActiveTab(tab)}
          >
            {tab.charAt(0).toUpperCase() + tab.slice(1)}
          </button>
        ))}
      </div>

      {/* Execution tab — live signals, node progress, active agents */}
      <div
        id="tab-panel-execution"
        role="tabpanel"
        aria-labelledby="tab-execution"
        hidden={activeTab !== "execution"}
        className="mission-tab-panels"
      >
        <ErrorBoundary><MissionSignalsPanel loading={loading} mission={mission} chainTrace={chainTrace} lifecycleEngine={lifecycleEngine} phaseLabel={phaseLabel} phaseName={phaseName} lastUpdatedAt={lastUpdatedAt} transportMode={transportMode} streamEventsSeen={streamEventsSeen} streamErrors={streamErrors} pollFallbackTicks={pollFallbackTicks} /></ErrorBoundary>
        <ErrorBoundary><LogicNodeProgressPanel missionId={missionId} missionType={chainTrace?.mission_type ?? missionContract?.mission_type ?? null} logicNodes={logicNodes} verifiedCount={verifiedCount} avgConfidence={avgConfidence} /></ErrorBoundary>
        <ErrorBoundary><ChainOfCommandTracePanel chainTrace={chainTrace} /></ErrorBoundary>
        <ErrorBoundary><ActiveAgentsPanel activeAgents={activeAgents} /></ErrorBoundary>
        <ErrorBoundary>
          <CostPanel
            tokenUsage={tokenUsage}
            onContinueSpend={spendPaused ? continueSpend : undefined}
            continuingSpend={continuingSpend}
            quoted={
              featureContract?.cost_estimate ??
              (typeof mission?.metadata?.feature_contract === "object" &&
              mission.metadata.feature_contract &&
              "cost_estimate" in mission.metadata.feature_contract
                ? (mission.metadata.feature_contract as { cost_estimate?: FeatureContract["cost_estimate"] })
                    .cost_estimate
                : null) ??
              null
            }
          />
        </ErrorBoundary>
      </div>

      {/* Agents tab — per-mission agent activation timeline and live LLM invocations */}
      <div
        id="tab-panel-agents"
        role="tabpanel"
        aria-labelledby="tab-agents"
        hidden={activeTab !== "agents"}
        className="mission-tab-panels"
      >
        <ErrorBoundary><ActiveAgentsPanel activeAgents={activeAgents} /></ErrorBoundary>
        <section className="card" aria-label="Agent Activation Timeline">
          <div className="card-header">
            <h2 className="card-title">Agent Activation Timeline</h2>
            <span className="badge">
              {(tokenUsage?.activations?.length ?? 0)} LLM calls
            </span>
          </div>
          {(() => {
            const stageActivations = Array.isArray(
              (mission?.metadata as Record<string, unknown> | undefined)?.agent_activations,
            )
              ? ((mission?.metadata as Record<string, unknown>).agent_activations as Array<{
                  agent_id?: string;
                  stage?: string;
                  status?: string;
                  event_type?: string | null;
                  provider?: string | null;
                  model?: string | null;
                  source?: string | null;
                  recorded_at?: string | null;
                }>)
              : [];
            const llmActivations = tokenUsage?.activations ?? [];
            if (stageActivations.length === 0 && llmActivations.length === 0) {
              return (
                <p className="muted">
                  No agent activations recorded yet for this mission.
                </p>
              );
            }
            return (
              <div className="stack">
                {llmActivations.length > 0 && (
                  <div>
                    <h3 className="card-subtitle">LLM Invocations</h3>
                    <div className="table-wrap">
                      <table className="data-table">
                        <thead>
                          <tr>
                            <th>Agent</th>
                            <th>Provider / Model</th>
                            <th>Tokens</th>
                            <th>Route</th>
                            <th>Status</th>
                            <th>Timestamp</th>
                          </tr>
                        </thead>
                        <tbody>
                          {llmActivations.map((act, idx) => (
                            <tr key={`${act.agent_id}-${act.created_at ?? idx}`}>
                              <td><code>{act.agent_id}</code></td>
                              <td>{act.provider} / {act.model}</td>
                              <td>{act.input_tokens} in / {act.output_tokens} out</td>
                              <td>{act.routing_source ?? act.source ?? "default"}</td>
                              <td>{act.call_succeeded === false ? "failed" : "ok"}</td>
                              <td>{act.created_at ?? "-"}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </div>
                )}
                {stageActivations.length > 0 && (
                  <div>
                    <h3 className="card-subtitle">Pipeline Stage Activations</h3>
                    <div className="table-wrap">
                      <table className="data-table">
                        <thead>
                          <tr>
                            <th>Stage</th>
                            <th>Agent</th>
                            <th>Event</th>
                            <th>Source / Model</th>
                            <th>Status</th>
                            <th>Recorded At</th>
                          </tr>
                        </thead>
                        <tbody>
                          {stageActivations.map((item, idx) => (
                            <tr key={`${item.stage ?? "stage"}-${item.agent_id ?? idx}`}>
                              <td><code>{item.stage ?? "-"}</code></td>
                              <td><code>{item.agent_id ?? "-"}</code></td>
                              <td>{item.event_type ?? "-"}</td>
                              <td>{[item.source, item.provider, item.model].filter(Boolean).join(" / ") || "-"}</td>
                              <td>{item.status ?? "completed"}</td>
                              <td>{item.recorded_at ?? "-"}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </div>
                )}
              </div>
            );
          })()}
        </section>
      </div>

      {/* Artifacts tab — generated output, build artifacts, quality gates, and optional/brownfield stages */}
      <div
        id="tab-panel-artifacts"
        role="tabpanel"
        aria-labelledby="tab-artifacts"
        hidden={activeTab !== "artifacts"}
        className="mission-tab-panels"
      >
        <ErrorBoundary><GeneratedOutputPanel missionId={missionId} generatedCodeArtifact={generatedCodeArtifact} /></ErrorBoundary>
        <ErrorBoundary>
          <DeliveryPanel
            missionId={missionId}
            buildArtifacts={buildArtifacts}
            missionMetadata={(mission?.metadata as Record<string, unknown> | undefined) ?? null}
            plannedSlices={missionCharter?.slices ?? featureContract?.slices ?? null}
            missionState={mission?.state ?? null}
          />
        </ErrorBoundary>
        <ErrorBoundary>
          <AgentHarnessPanel
            activations={
              Array.isArray((mission?.metadata as Record<string, unknown> | undefined)?.agent_activations)
                ? ((mission?.metadata as Record<string, unknown>).agent_activations as Array<Record<string, unknown>>)
                : []
            }
          />
        </ErrorBoundary>
        <ErrorBoundary><RuntimeQcPanel runtimeQcReport={runtimeQcReport} testdataManifest={testdataManifest} deltaAuditGate={(mission?.metadata as Record<string, unknown> | undefined)?.delta_audit_gate ?? null} /></ErrorBoundary>
        <ErrorBoundary><EquivalenceReportPanel equivalenceReport={equivalenceReport} /></ErrorBoundary>
        <ErrorBoundary><SecurityCompliancePanel securityComplianceReport={securityComplianceReport} /></ErrorBoundary>
        <ErrorBoundary><AuditEvidencePanel auditReports={auditReports} /></ErrorBoundary>
        {hasDependencyArtifacts && (
          <ErrorBoundary><DependencyAbsorptionPanel dependencyInventory={dependencyInventory} dependencyClassificationReport={dependencyClassificationReport} dependencyAbsorptionReport={dependencyAbsorptionReport} depabsExecution={depabsExecution} sbomDelta={sbomDelta} dependencySurvivalJustifications={dependencySurvivalJustifications} /></ErrorBoundary>
        )}
        {hasAimArtifact && (
          <ErrorBoundary><AimPanel applicationIntelligenceMap={applicationIntelligenceMap} /></ErrorBoundary>
        )}
        {hasFusionArtifact && (
          <ErrorBoundary><FusionPanel masterLogicStream={masterLogicStream} /></ErrorBoundary>
        )}
        {hasKnowledgeArtifact && (
          <ErrorBoundary><KnowledgeLakePanel fetchResult={fetchResult} /></ErrorBoundary>
        )}
        {hasSkippedOptionalStages && (
          <details className="skipped-stages-drawer">
            <summary className="skipped-stages-summary">
              Optional / Skipped Pipeline Diagnostics
            </summary>
            <div className="skipped-stages-grid">
              {!hasAimArtifact && (
                <ErrorBoundary><AimPanel applicationIntelligenceMap={applicationIntelligenceMap} /></ErrorBoundary>
              )}
              {!hasDependencyArtifacts && (
                <ErrorBoundary><DependencyAbsorptionPanel dependencyInventory={dependencyInventory} dependencyClassificationReport={dependencyClassificationReport} dependencyAbsorptionReport={dependencyAbsorptionReport} depabsExecution={depabsExecution} sbomDelta={sbomDelta} dependencySurvivalJustifications={dependencySurvivalJustifications} /></ErrorBoundary>
              )}
              {!hasFusionArtifact && (
                <ErrorBoundary><FusionPanel masterLogicStream={masterLogicStream} /></ErrorBoundary>
              )}
              {!hasKnowledgeArtifact && (
                <ErrorBoundary><KnowledgeLakePanel fetchResult={fetchResult} /></ErrorBoundary>
              )}
            </div>
          </details>
        )}
      </div>

      {/* Contracts tab — planning artifacts and specifications */}
      <div
        id="tab-panel-contracts"
        role="tabpanel"
        aria-labelledby="tab-contracts"
        hidden={activeTab !== "contracts"}
        className="mission-tab-panels"
      >
        <ErrorBoundary><PmFeatureContractPanel featureContract={featureContract} /></ErrorBoundary>
        <ErrorBoundary><MissionCharterPanel missionCharter={missionCharter} /></ErrorBoundary>
        <ErrorBoundary><MissionContractPanel missionContract={missionContract} /></ErrorBoundary>
        <ErrorBoundary><PodGroupStandardsPanel podGroupStandards={podGroupStandards} /></ErrorBoundary>
        <ErrorBoundary><LogicClustersPanel logicClusters={logicClusters} /></ErrorBoundary>
        <ErrorBoundary><RouteProvenancePanel chainTrace={chainTrace} /></ErrorBoundary>
      </div>

      {/* Events tab — mission event log */}
      <div
        id="tab-panel-events"
        role="tabpanel"
        aria-labelledby="tab-events"
        hidden={activeTab !== "events"}
        className="mission-tab-panels"
      >
        <ErrorBoundary><MissionEventLogPanel events={events} model={phaseDescriptor.model} /></ErrorBoundary>
      </div>
    </div>
  );
}

export default function MissionDetailPage() {
  return (
    <Suspense fallback={<div className="panel-loading-state"><p>Loading mission details...</p></div>}>
      <MissionDetailPageContent />
    </Suspense>
  );
}

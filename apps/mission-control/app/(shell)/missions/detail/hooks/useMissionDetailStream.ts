"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import {
  getMission,
  getMissionChainTrace,
  getMissionEvents,
  getMissionTokenUsage,
  getOperationsAgents,
  listMissionAuditReports,
  listOperationsLogicNodes,
  missionStateStreamUrl,
  parseLiveStateStreamMessage,
} from "../../../../lib/api-client";
import { isTerminalState, normalizeState } from "../../../../lib/format";
import { operatorRecoveryMessage } from "../../../../lib/operator-auth-error";
import { deriveMissionPhaseDescriptor } from "../../../../lib/smelt-cycle";
import type {
  LlmUsageSummary,
  MissionChainTrace,
  MissionEvent,
  MissionRecord,
  OperationsAgentRecord,
  OperationsAuditReportRecord,
  OperationsLogicNodeRecord,
} from "../../../../lib/types";
import {
  computeActivePhaseElapsedLabel,
  isAgentActive,
  lifecycleEngineLabel,
  nodeConfidence,
} from "../detail-helpers";

const POLL_INTERVAL_MS = 2500;
const STREAM_REFRESH_DEBOUNCE_MS = 500;
const SSE_RETRY_BASE_DELAY_MS = 2_000;
const SSE_RETRY_MAX_DELAY_MS = 30_000;
const SSE_MAX_RETRIES = 3;
const SSE_RECOVERY_PROBE_INTERVAL_MS = 60_000;

export function computeSseRetryDelayMs(attempt: number, randomValue = Math.random()): number {
  const safeAttempt = Math.max(1, Math.floor(attempt));
  const cappedExp = Math.min(SSE_RETRY_MAX_DELAY_MS, SSE_RETRY_BASE_DELAY_MS * 2 ** (safeAttempt - 1));
  const clampedRandom = Math.min(1, Math.max(0, randomValue));
  return Math.min(SSE_RETRY_MAX_DELAY_MS, Math.round(cappedExp * clampedRandom));
}

export function useMissionDetailStream(missionId: string) {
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
  const [lastUpdatedAt, setLastUpdatedAt] = useState<string | null>(null);
  const [transportMode, setTransportMode] = useState<"stream" | "poll" | "paused">("poll");
  const [streamEventsSeen, setStreamEventsSeen] = useState(0);
  const [streamErrors, setStreamErrors] = useState(0);
  const [pollFallbackTicks, setPollFallbackTicks] = useState(0);
  const [tokenUsage, setTokenUsage] = useState<LlmUsageSummary | null>(null);

  const mountedRef = useRef(true);
  const lastStreamRefreshRef = useRef(0);
  // Monotonic request id + AbortController + in-flight dedup guard —
  // loadDetails also runs on a polling interval, so stale or duplicate
  // requests must never overwrite state for the active mission.
  const detailsRequestIdRef = useRef(0);
  const detailsAbortRef = useRef<AbortController | null>(null);
  const inFlightMissionRef = useRef<string | null>(null);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      detailsRequestIdRef.current += 1;
      detailsAbortRef.current?.abort();
      detailsAbortRef.current = null;
      inFlightMissionRef.current = null;
    };
  }, []);

  const loadDetails = useCallback(
    async (opts?: { manual?: boolean }) => {
      if (!missionId) {
        return;
      }
      if (!opts?.manual && inFlightMissionRef.current === missionId) {
        return;
      }
      if (opts?.manual && mountedRef.current) {
        setRefreshing(true);
      }
      detailsAbortRef.current?.abort();
      const abortController = new AbortController();
      detailsAbortRef.current = abortController;
      inFlightMissionRef.current = missionId;
      const requestId = ++detailsRequestIdRef.current;
      try {
        const [
          missionData,
          missionEvents,
          missionChain,
          nodes,
          agentSnapshot,
          reports,
          tokenUsageData,
        ] = await Promise.all([
          getMission(missionId, 3, abortController.signal),
          getMissionEvents(missionId, 60, abortController.signal),
          getMissionChainTrace(missionId, abortController.signal),
          listOperationsLogicNodes({ limit: 400, missionId }, abortController.signal),
          getOperationsAgents(
            {
              missionLimit: 300,
              assignmentLimit: 300,
              eventLimit: 200,
            },
            abortController.signal,
          ),
          listMissionAuditReports(missionId, 50, abortController.signal).catch(
            () => [] as OperationsAuditReportRecord[],
          ),
          getMissionTokenUsage(missionId, abortController.signal).catch(() => null),
        ]);
        if (
          !mountedRef.current ||
          abortController.signal.aborted ||
          detailsRequestIdRef.current !== requestId
        ) {
          return;
        }
        setMission(missionData);
        setEvents(missionEvents);
        setChainTrace(missionChain);
        setLogicNodes(nodes);
        setActiveAgents(
          agentSnapshot.agents.filter((agent: OperationsAgentRecord) =>
            isAgentActive(agent, missionId),
          ),
        );
        setAuditReports(reports);
        setTokenUsage(tokenUsageData);
        setError(null);
        setLastUpdatedAt(new Date().toISOString());
      } catch (loadError) {
        if (
          !mountedRef.current ||
          abortController.signal.aborted ||
          detailsRequestIdRef.current !== requestId
        ) {
          return;
        }
        setError(
          operatorRecoveryMessage(
            loadError instanceof Error
              ? loadError.message
              : "Unable to load mission details.",
          ),
        );
      } finally {
        if (detailsAbortRef.current === abortController) {
          detailsAbortRef.current = null;
          inFlightMissionRef.current = null;
        }
        if (mountedRef.current && detailsRequestIdRef.current === requestId) {
          setLoading(false);
          setRefreshing(false);
        }
      }
    },
    [missionId],
  );

  useEffect(() => {
    setLoading(true);
    void loadDetails();
    return () => {
      detailsRequestIdRef.current += 1;
      detailsAbortRef.current?.abort();
      detailsAbortRef.current = null;
      inFlightMissionRef.current = null;
    };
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

    let cancelled = false;

    const startPollingFallback = () => {
      if (cancelled) return () => {};
      setTransportMode("poll");
      void loadDetails();
      const intervalId = window.setInterval(() => {
        if (cancelled) return;
        setPollFallbackTicks((count) => count + 1);
        void loadDetails();
      }, POLL_INTERVAL_MS);
      return () => window.clearInterval(intervalId);
    };

    if (typeof window === "undefined" || typeof window.EventSource === "undefined") {
      const stopFallback = startPollingFallback();
      return () => {
        cancelled = true;
        stopFallback();
      };
    }

    const streamUrl = missionStateStreamUrl({
      missionId,
      includeAgentEvents: true,
    });
    let activeEventSource: EventSource | null = null;
    let closeFallback: (() => void) | null = null;
    let retryTimeoutId: number | null = null;
    let recoveryProbeTimeoutId: number | null = null;
    let retryCount = 0;

    const clearRetryTimer = () => {
      if (retryTimeoutId !== null) {
        window.clearTimeout(retryTimeoutId);
        retryTimeoutId = null;
      }
      if (recoveryProbeTimeoutId !== null) {
        window.clearTimeout(recoveryProbeTimeoutId);
        recoveryProbeTimeoutId = null;
      }
    };

    const scheduleRecoveryProbe = () => {
      if (cancelled || recoveryProbeTimeoutId !== null) return;
      recoveryProbeTimeoutId = window.setTimeout(() => {
        recoveryProbeTimeoutId = null;
        if (cancelled) return;
        if (document.visibilityState === "hidden") {
          scheduleRecoveryProbe();
          return;
        }
        connectStream();
      }, SSE_RECOVERY_PROBE_INTERVAL_MS);
    };

    const connectStream = () => {
      if (cancelled) return;
      const eventSource = new EventSource(streamUrl);
      activeEventSource = eventSource;

      eventSource.onopen = () => {
        if (cancelled || activeEventSource !== eventSource) return;
        retryCount = 0;
        clearRetryTimer();
        setTransportMode("stream");
        setError(null);
        if (closeFallback) {
          closeFallback();
          closeFallback = null;
        }
      };

      eventSource.onerror = () => {
        if (cancelled || activeEventSource !== eventSource) return;
        setStreamErrors((count) => count + 1);
        eventSource.close();
        activeEventSource = null;
        if (!closeFallback) {
          closeFallback = startPollingFallback();
        }
        if (retryCount < SSE_MAX_RETRIES && retryTimeoutId === null) {
          retryCount += 1;
          const retryDelayMs = computeSseRetryDelayMs(retryCount);
          retryTimeoutId = window.setTimeout(() => {
            retryTimeoutId = null;
            connectStream();
          }, retryDelayMs);
        } else if (retryCount >= SSE_MAX_RETRIES) {
          scheduleRecoveryProbe();
        }
      };

      eventSource.addEventListener("state_event", (streamEvent: MessageEvent<string>) => {
        if (cancelled || activeEventSource !== eventSource) return;
        const parsed = parseLiveStateStreamMessage(streamEvent.data);
        if (!parsed) {
          return;
        }
        if (parsed.mission_id !== missionId) {
          return;
        }
        setStreamEventsSeen((count) => count + 1);
        const now = Date.now();
        if (now - lastStreamRefreshRef.current < STREAM_REFRESH_DEBOUNCE_MS) {
          return;
        }
        lastStreamRefreshRef.current = now;
        void loadDetails();
      });
    };

    connectStream();

    // Keep a periodic heartbeat poll running even when SSE is connected so token
    // spend, active_workers, and live_execution per-file progress never freeze
    // between state transitions (observed ~50m stale dashboard in v2.1.0).
    const heartbeatId = window.setInterval(() => {
      if (!cancelled && document.visibilityState === "visible") {
        void loadDetails();
      }
    }, 10_000);
    const onFocusOrVisible = () => {
      if (!cancelled && document.visibilityState === "visible") {
        void loadDetails();
      }
    };
    window.addEventListener("focus", onFocusOrVisible);
    document.addEventListener("visibilitychange", onFocusOrVisible);

    return () => {
      cancelled = true;
      clearRetryTimer();
      window.clearInterval(heartbeatId);
      window.removeEventListener("focus", onFocusOrVisible);
      document.removeEventListener("visibilitychange", onFocusOrVisible);
      activeEventSource?.close();
      activeEventSource = null;
      if (closeFallback) {
        closeFallback();
      }
    };
  }, [missionId, pausedMonitor, isTerminal, loadDetails]);

  const pauseMonitor = useCallback(() => {
    setPausedMonitor((prev) => !prev);
  }, []);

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
    [
      chainTrace?.routing_version,
      events,
      logicNodes.length,
      mission?.metadata,
      mission?.state,
      verifiedCount,
    ],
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

  const avgConfidence = useMemo(() => {
    const values = logicNodes
      .map((node) => nodeConfidence(node))
      .filter((value): value is number => value !== null);
    if (values.length === 0) {
      return "N/A";
    }
    const average = values.reduce((sum, value) => sum + value, 0) / values.length;
    return `${Math.round(average * 1000) / 10}%`;
  }, [logicNodes]);

  const activePhaseElapsedLabel = useMemo(
    () =>
      computeActivePhaseElapsedLabel({
        isTerminal,
        chainTraceEvents: chainTrace?.events,
        events,
        createdAt: mission?.created_at,
      }),
    [chainTrace?.events, events, isTerminal, mission?.created_at],
  );

  return {
    mission,
    setMission,
    events,
    logicNodes,
    chainTrace,
    activeAgents,
    auditReports,
    loading,
    refreshing,
    pausedMonitor,
    error,
    lastUpdatedAt,
    transportMode,
    streamEventsSeen,
    streamErrors,
    pollFallbackTicks,
    tokenUsage,
    isTerminal,
    loadDetails,
    pauseMonitor,
    verifiedCount,
    phaseDescriptor,
    lifecycleEngine,
    avgConfidence,
    activePhaseElapsedLabel,
  };
}

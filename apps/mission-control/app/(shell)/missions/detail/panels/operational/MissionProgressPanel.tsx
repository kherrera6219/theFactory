'use client';

import React, { useEffect, useState } from 'react';
import { Panel } from '../../../../../components/panel';
import {
  ETA_BY_STATE,
  PROGRESS_BY_STATE,
  formatTime,
  isTerminalState,
  normalizeState,
} from '../../../../../lib/format';
import {
  estimatedMissionProgress,
  formatCompactElapsed,
  isPhaseSlow,
} from '../../../../../lib/mission-progress';
import { completionBlockReason, missionDisplayState } from '../../../../../lib/mission-status';
import { buildSliceTimelineItems } from '../../../../../lib/slice-delivery';
import type { LlmUsageSummary, MissionSlicePlanItem, MissionChainEvent, MissionChainTrace, MissionEvent, MissionRecord } from '../../../../../lib/types';

type MissionProgressPanelProps = {
  mission: MissionRecord | null;
  chainTrace: MissionChainTrace | null;
  events: MissionEvent[];
  phaseLabel: string;
  phaseName: string;
  lastUpdatedAt: string | null;
  transportMode: "stream" | "poll" | "paused";
  streamEventsSeen: number;
  pollFallbackTicks: number;
  activeAgentCount: number;
  buildArtifactCount: number;
  plannedSlices?: MissionSlicePlanItem[] | null;
  tokenUsage?: LlmUsageSummary | null;
};

function latestChainEvent(chainTrace: MissionChainTrace | null): MissionChainEvent | null {
  const events = chainTrace?.events ?? [];
  return events.length > 0 ? events[events.length - 1] : null;
}

function latestMissionEvent(events: MissionEvent[]): MissionEvent | null {
  return events.length > 0 ? events[0] : null;
}

function secondsSince(value: string | null | undefined, now = Date.now()): number | null {
  if (!value) {
    return null;
  }
  const parsed = new Date(value).getTime();
  if (Number.isNaN(parsed)) {
    return null;
  }
  return Math.max(0, Math.floor((now - parsed) / 1000));
}

function formatDuration(seconds: number | null): string {
  if (seconds === null) {
    return "unknown";
  }
  if (seconds < 60) {
    return `${seconds}s`;
  }
  const minutes = Math.floor(seconds / 60);
  const remainingSeconds = seconds % 60;
  if (minutes < 60) {
    return remainingSeconds > 0 ? `${minutes}m ${remainingSeconds}s` : `${minutes}m`;
  }
  const hours = Math.floor(minutes / 60);
  const remainingMinutes = minutes % 60;
  return remainingMinutes > 0 ? `${hours}h ${remainingMinutes}m` : `${hours}h`;
}

function eventLabel(eventType: string | null | undefined): string {
  return String(eventType ?? "No event yet")
    .replace(/^MISSION_/, "")
    .replaceAll("_", " ")
    .toLowerCase()
    .replace(/(^\w|\s\w)/g, (match) => match.toUpperCase());
}

function eventDetail(details: Record<string, unknown> | undefined): string | null {
  if (!details) return null;
  for (const key of ["user_message", "message", "reason", "error", "detail"]) {
    const value = details[key];
    if (typeof value === "string" && value.trim()) {
      return value.trim().slice(0, 180);
    }
  }
  return null;
}

function activityState(params: {
  missionState: string;
  transportMode: "stream" | "poll" | "paused";
  secondsSinceRefresh: number | null;
  secondsSinceEvent: number | null;
  lastEventType: string | null;
  lastEventDetail: string | null;
  buildArtifactCount: number;
}): { tone: "live" | "retrying" | "stale"; label: string; detail: string; nextAction: string } {
  const eventType = String(params.lastEventType ?? "").toUpperCase();
  if (params.missionState === "CLARIFYING" || eventType.includes("CLARIF")) {
    return {
      tone: "retrying",
      label: "Waiting for PM answers",
      detail: params.lastEventDetail ?? "The mission is paused until clarification is provided.",
      nextAction: "Answer the PM questions or continue with recommended defaults.",
    };
  }
  if (eventType.includes("BLOCKED") || eventType.includes("GATED")) {
    return {
      tone: "stale",
      label: "Blocked",
      detail: params.lastEventDetail ?? "The backend reported a blocking condition.",
      nextAction: "Review the latest event and rerun after the blocking issue is resolved.",
    };
  }
  if (eventType.includes("WAIT") || eventType.includes("RETRY")) {
    return {
      tone: "retrying",
      label: "Waiting",
      detail: params.lastEventDetail ?? "The backend is retrying or waiting on a dependency.",
      nextAction: "Keep monitoring unless the quiet time continues to climb.",
    };
  }
  if (isTerminalState(params.missionState)) {
    return {
      tone: params.missionState === "FAILED" ? "stale" : "live",
      label: params.missionState === "FAILED" ? "Stopped" : "Finished",
      detail: params.missionState === "FAILED" ? "Mission ended in failure." : "Mission completed.",
      nextAction:
        params.missionState === "FAILED"
          ? "Open the event log and fix the reported failure."
          : params.buildArtifactCount > 0
            ? "Open the output folder or continue with PM for follow-up work."
            : "Review generated output and delivery notes.",
    };
  }
  if (params.transportMode === "paused") {
    return {
      tone: "stale",
      label: "Monitor paused",
      detail: "Resume monitoring to refresh the live view.",
      nextAction: "Resume live monitoring.",
    };
  }
  if (params.secondsSinceRefresh !== null && params.secondsSinceRefresh > 45) {
    return {
      tone: "stale",
      label: "Refresh stale",
      detail: "The browser has not received a recent mission update.",
      nextAction: "Refresh the page or check runtime health if the timestamp does not move.",
    };
  }
  if (params.secondsSinceEvent !== null && params.secondsSinceEvent > 180) {
    return {
      tone: "retrying",
      label: "Long-running phase",
      detail: "The backend is still being polled; this phase may take longer on larger builds.",
      nextAction: "Keep monitoring; inspect logs if quiet time continues beyond this phase estimate.",
    };
  }
  return {
    tone: "live",
    label: "Working",
    detail: "Recent mission activity is visible.",
    nextAction: "No user action needed.",
  };
}

export function MissionProgressPanel({
  mission,
  chainTrace,
  events,
  phaseLabel,
  phaseName,
  lastUpdatedAt,
  transportMode,
  streamEventsSeen,
  pollFallbackTicks,
  activeAgentCount,
  buildArtifactCount,
  plannedSlices,
  tokenUsage,
}: MissionProgressPanelProps) {
  const missionState = normalizeState(mission?.state);
  const eta = ETA_BY_STATE[missionState] ?? "varies by mission size";
  const chainEvent = latestChainEvent(chainTrace);
  const missionEvent = latestMissionEvent(events);
  const lastEventType = chainEvent?.event_type ?? missionEvent?.event_type ?? null;
  const lastEventAt = chainEvent?.ts ?? missionEvent?.ts ?? null;
  const lastEventDetail = eventDetail(chainEvent?.details);
  const secondsSinceEvent = secondsSince(lastEventAt);
  const secondsSinceRefresh = secondsSince(lastUpdatedAt);
  const blockReason = mission ? completionBlockReason(mission) : null;
  const baseActivity = activityState({
    missionState,
    transportMode,
    secondsSinceRefresh,
    secondsSinceEvent,
    lastEventType,
    lastEventDetail,
    buildArtifactCount,
  });
  // A completion-blocked mission is parked, not progressing: say which gate
  // stopped it (the spend cap was recorded as "runtime QC" before 2026-11-23).
  const activity = blockReason
    ? {
        tone: "stale" as const,
        label: `Blocked: ${blockReason.gate}`,
        detail: blockReason.reason,
        nextAction:
          blockReason.gate === "Spend cap"
            ? "Open Token Usage & Cost Analysis to continue this build past its cap."
            : "Open the Events tab, fix the gate's finding, then relaunch or continue with PM.",
      }
    : baseActivity;
  const settled = isTerminalState(missionState) || blockReason !== null;
  const [clock, setClock] = useState(() => Date.now());
  useEffect(() => {
    if (settled || !mission) return;
    const timer = window.setInterval(() => setClock(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, [mission, settled]);
  const liveSecondsInPhase = settled ? null : secondsSince(lastEventAt ?? mission?.created_at, clock);
  const progress = estimatedMissionProgress(missionState, liveSecondsInPhase, settled);
  const baseProgress = PROGRESS_BY_STATE[missionState] ?? 10;
  const isEstimated = !settled && progress > baseProgress;
  const slowPhase = !settled && isPhaseSlow(missionState, liveSecondsInPhase);
  const effectiveActivity =
    slowPhase && activity.tone === "live"
      ? {
          tone: "retrying" as const,
          label: "Taking longer than usual",
          detail: `${phaseName} is still running (${formatCompactElapsed(liveSecondsInPhase)} in this phase).`,
          nextAction: "Keep monitoring; large codegen or QC steps can take several minutes.",
        }
      : activity;
  const slices = buildSliceTimelineItems(mission?.metadata, plannedSlices, mission?.state);
  const activeSlice = settled ? undefined : slices.find((slice) => slice.status === "active");
  const completedSlices = slices.filter((slice) => slice.status === "verified").length;
  const hasCommittedSlices =
    Array.isArray(mission?.metadata?.slices_completed) &&
    mission.metadata.slices_completed.length > 0;
  const rawWave =
    mission?.metadata?.slice_wave_progress &&
    typeof mission.metadata.slice_wave_progress === "object" &&
    !Array.isArray(mission.metadata.slice_wave_progress)
      ? (mission.metadata.slice_wave_progress as Record<string, unknown>)
      : null;
  const waveStatus = typeof rawWave?.status === "string" ? rawWave.status : null;
  const waveIndex = typeof rawWave?.wave_index === "number" ? rawWave.wave_index : null;
  const waveTotal = typeof rawWave?.total_waves === "number" ? rawWave.total_waves : null;
  const waveWorkers = typeof rawWave?.active_workers === "number" ? rawWave.active_workers : 0;
  const rawLiveExec =
    mission?.metadata?.live_execution &&
    typeof mission.metadata.live_execution === "object" &&
    !Array.isArray(mission.metadata.live_execution)
      ? (mission.metadata.live_execution as Record<string, unknown>)
      : null;
  const liveFilesTotal = typeof rawLiveExec?.files_total === "number" ? rawLiveExec.files_total : null;
  const liveFilesDone = typeof rawLiveExec?.files_completed === "number" ? rawLiveExec.files_completed : null;
  const liveCurrentFiles = Array.isArray(rawLiveExec?.current_files)
    ? rawLiveExec.current_files.filter((x): x is string => typeof x === "string")
    : [];
  const liveMode = typeof rawLiveExec?.mode === "string" ? rawLiveExec.mode : null;
  const livePhase = typeof rawLiveExec?.phase === "string" ? rawLiveExec.phase : null;
  const liveSummary = typeof rawLiveExec?.summary === "string" ? rawLiveExec.summary : null;
  const liveAttempt = typeof rawLiveExec?.attempt === "number" ? rawLiveExec.attempt : null;
  const liveMaxAttempts = typeof rawLiveExec?.max_attempts === "number" ? rawLiveExec.max_attempts : null;
  const liveErrorCount = typeof rawLiveExec?.error_count === "number" ? rawLiveExec.error_count : null;
  const liveWorkers = typeof rawLiveExec?.active_workers === "number" ? rawLiveExec.active_workers : 0;
  const liveMaxWorkers = typeof rawLiveExec?.max_workers === "number" ? rawLiveExec.max_workers : 3;
  const liveEstRemainingS =
    typeof rawLiveExec?.estimated_remaining_seconds === "number"
      ? rawLiveExec.estimated_remaining_seconds
      : null;
  const effectiveWorkers = Math.max(liveWorkers, waveWorkers, activeAgentCount > 0 ? activeAgentCount : 0);
  const workforceBadge =
    settled
      ? `${tokenUsage?.by_agent?.length ?? 0} agents participated · 70 registered`
      : effectiveWorkers > 1
        ? `Team · ${effectiveWorkers}/${liveMaxWorkers} active workers`
        : "Solo · 1 active agent";
  const rawPromo =
    mission?.metadata?.file_promotion_summary &&
    typeof mission.metadata.file_promotion_summary === "object" &&
    !Array.isArray(mission.metadata.file_promotion_summary)
      ? (mission.metadata.file_promotion_summary as Record<string, unknown>)
      : null;
  const promoSummary = rawPromo
    ? `${Number(rawPromo.generated ?? 0)} generated · ${Number(rawPromo.validated ?? 0)} validated · ${Number(rawPromo.integrated ?? 0)} integrated`
    : null;
  const lastUsageTs =
    tokenUsage?.activations && tokenUsage.activations.length > 0
      ? tokenUsage.activations[tokenUsage.activations.length - 1]?.created_at ?? null
      : null;
  const engagedAgents = tokenUsage?.by_agent?.length ?? 0;
  const topAgent = tokenUsage?.by_agent && tokenUsage.by_agent.length > 0 ? tokenUsage.by_agent[0] : null;
  const totalTokensLive = tokenUsage?.total_tokens ?? 0;
  const thinkingTokensLive = tokenUsage?.total_thinking_tokens ?? 0;
  const estCostLive = tokenUsage?.estimated_cost_usd;
  const waveActiveLabel =
    !settled && waveStatus === "running" && waveIndex !== null && waveTotal !== null && waveWorkers > 1
      ? `Wave ${waveIndex}/${waveTotal} · ${waveWorkers} parallel sub-agents coding`
      : null;
  const transportLabel =
    transportMode === "stream"
      ? `${streamEventsSeen} stream event${streamEventsSeen === 1 ? "" : "s"}`
      : transportMode === "poll"
        ? `${pollFallbackTicks} poll refresh${pollFallbackTicks === 1 ? "" : "es"}`
        : "paused";

  return (
    <Panel title="Live Progress" className="mission-progress-panel">
      {!mission && <p className="muted">Loading mission progress...</p>}
      {mission && (
        <>
          <div className="mission-progress-header">
            <div>
              <span className={`connection-chip ${effectiveActivity.tone}`}>
                {!settled && effectiveActivity.tone !== "stale" && (
                  <span className="mission-live-pulse" aria-hidden="true" />
                )}
                {effectiveActivity.label}
              </span>
              <h2>{missionDisplayState(mission)}</h2>
              <p className="muted">{effectiveActivity.detail}</p>
              <p
                data-testid="workforce-mode-badge"
                className={effectiveWorkers > 1 ? "progress-pill progress-pill--team" : "progress-pill"}
              >
                {workforceBadge}
                {!settled && engagedAgents > 0 ? ` · ${engagedAgents} engaged` : ""}
              </p>
              {waveActiveLabel && (
                <p
                  data-testid="slice-wave-progress-pill"
                  className="progress-pill progress-pill--wave"
                >
                  {waveActiveLabel}
                </p>
              )}
              {(() => {
                const meta = (mission?.metadata as Record<string, unknown> | undefined) ?? null;
                const rolePlan =
                  meta?.expanded_role_plan && typeof meta.expanded_role_plan === "object"
                    ? (meta.expanded_role_plan as Record<string, unknown>)
                    : null;
                const selected = Array.isArray(rolePlan?.selected_roles)
                  ? rolePlan.selected_roles.filter((r): r is string => typeof r === "string")
                  : [];
                const podEDialects = Array.isArray(rolePlan?.pod_e_dialects)
                  ? rolePlan.pod_e_dialects.filter((d): d is string => typeof d === "string")
                  : [];
                if (selected.length === 0 && podEDialects.length === 0) return null;
                return (
                  <p
                    data-testid="expanded-role-active-pill"
                    className="progress-pill--roles"
                  >
                    {selected.length > 0
                      ? `Expanded roles (${selected.length}): ${selected.slice(0, 5).map((id) => id.replace(/^AGENT-\d+-/, "")).join(", ")}${selected.length > 5 ? ` +${selected.length - 5}` : ""}`
                      : ""}
                    {podEDialects.length > 0
                      ? `${selected.length > 0 ? " · " : ""}Pod E Legacy: ${podEDialects.join(", ")}`
                      : ""}
                  </p>
                );
              })()}
            </div>
            <div
              className="mission-progress-percent"
              aria-label={`Progress ${isEstimated ? `about ${progress} percent (estimated)` : `${progress}%`}`}
            >
              {isEstimated ? `~${progress}%` : `${progress}%`}
            </div>
          </div>

          <div
            className={`mission-progress-meter${slowPhase ? " slow" : ""}`}
            role="progressbar"
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={progress}
            aria-valuetext={isEstimated ? `About ${progress}% (estimated)` : `${progress}%`}
            aria-label="Mission progress"
          >
            <span style={{ width: `${progress}%` }} />
          </div>
          {isEstimated && (
            <p className="help-text mt-2">
              ~{progress}% (estimated from {formatCompactElapsed(liveSecondsInPhase)} in {phaseName})
            </p>
          )}

          <dl className="mission-progress-facts">
            <div>
              <dt>{phaseLabel}</dt>
              <dd>{phaseName}</dd>
            </div>
            {slices.length > 0 && (
              <div>
                <dt>Build slices</dt>
                <dd>
                  {completedSlices} of {slices.length}{' '}
                  {hasCommittedSlices || !settled ? 'committed' : 'delivered'}
                  {activeSlice ? ` · ${activeSlice.title}` : ''}
                </dd>
              </div>
            )}
            {!settled && livePhase === "runtime_qc" && (
              <div>
                <dt>Runtime QC</dt>
                <dd data-testid="live-runtime-qc">
                  {liveSummary ?? "Running runtime checks"}
                  {liveAttempt !== null && liveMaxAttempts !== null
                    ? ` · Attempt ${liveAttempt}/${liveMaxAttempts}`
                    : ''}
                  {liveErrorCount !== null && liveErrorCount > 0
                    ? ` · ${liveErrorCount} issue${liveErrorCount === 1 ? '' : 's'}`
                    : ''}
                  {liveCurrentFiles.length > 0 ? ` · ${liveCurrentFiles.join(', ')}` : ''}
                </dd>
              </div>
            )}
            {!settled && livePhase !== "runtime_qc" && liveFilesTotal !== null && liveFilesDone !== null && (
              <div>
                <dt>Files in slice</dt>
                <dd data-testid="live-slice-files">
                  {liveFilesDone}/{liveFilesTotal} done ({Math.max(0, liveFilesTotal - liveFilesDone)} left)
                  {liveMode ? ` · ${liveMode}` : ''}
                  {liveCurrentFiles.length > 0 ? ` · ${liveCurrentFiles.join(', ')}` : ''}
                  {liveEstRemainingS !== null ? ` · ETA ~${formatDuration(liveEstRemainingS)}` : ''}
                </dd>
              </div>
            )}
            {promoSummary && (
              <div>
                <dt>File checks</dt>
                <dd>{promoSummary}</dd>
              </div>
            )}
            {tokenUsage && (totalTokensLive > 0 || tokenUsage.call_count > 0) && (
              <div>
                <dt>Live token ticker</dt>
                <dd data-testid="live-token-ticker" className="tabular-nums">
                  {totalTokensLive.toLocaleString()} tokens
                  {thinkingTokensLive > 0 ? ` (${thinkingTokensLive.toLocaleString()} thinking)` : ''}
                  {` · ${tokenUsage.call_count} call${tokenUsage.call_count === 1 ? '' : 's'}`}
                  {estCostLive != null ? ` · $${estCostLive.toFixed(4)}` : ''}
                  {topAgent ? ` · ${topAgent.agent_id} (${topAgent.model})` : ''}
                  {!settled && lastUsageTs ? ` · last ${formatDuration(secondsSince(lastUsageTs, clock))} ago` : ''}
                </dd>
              </div>
            )}
            {!settled && (
              <>
                <div>
                  <dt>Elapsed</dt>
                  <dd>{formatDuration(secondsSince(mission.created_at, clock))}</dd>
                </div>
                <div>
                  <dt>Time in phase</dt>
                  <dd>{formatDuration(liveSecondsInPhase)}</dd>
                </div>
              </>
            )}
            <div>
              <dt>Last event</dt>
              <dd>{eventLabel(lastEventType)}</dd>
            </div>
            {!settled ? (
              <div>
                <dt>Quiet time</dt>
                <dd>{formatDuration(secondsSince(lastEventAt, clock))}</dd>
              </div>
            ) : null}
            <div>
              <dt>Refresh</dt>
              <dd>{lastUpdatedAt ? `${formatTime(lastUpdatedAt)} (${transportLabel})` : transportLabel}</dd>
            </div>
            {!settled ? (
              <>
                <div>
                  <dt>Active agents</dt>
                  <dd>{activeAgentCount}</dd>
                </div>
                <div>
                  <dt>Typical step estimate</dt>
                  <dd>{eta}</dd>
                </div>
              </>
            ) : null}
            <div>
              <dt>Next action</dt>
              <dd>{effectiveActivity.nextAction}</dd>
            </div>
          </dl>
        </>
      )}
    </Panel>
  );
}

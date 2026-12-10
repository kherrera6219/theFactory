/**
 * Time-based intra-phase progress helpers for running missions.
 *
 * Mirrors Chat's `lib/pm-progress.ts`: server state transitions happen at coarse
 * milestones (e.g. RUNNING 62% -> GATING 74%), so during a long codegen or QC
 * phase the bar looks frozen unless we advance an honest estimate capped below
 * the next milestone and flag slow phases.
 */

import { PROGRESS_BY_STATE, isTerminalState, normalizeState } from "./format";
import { isCompletionBlocked } from "./mission-status";
import type { MissionRecord } from "./types";

const ORDERED_PROGRESS: readonly [string, number][] = [
  ["INTAKE", 8],
  ["QUEUED", 25],
  ["PM_INTAKE", 32],
  ["CEO_DELEGATED", 40],
  ["POD_ASSIGNED", 48],
  ["SPECIALIST_ASSIGNED", 56],
  ["RUNNING", 62],
  ["GATING", 74],
  ["FUSION", 82],
  ["VERIFIED", 88],
  ["COMPLETE", 100],
];

export const TYPICAL_PHASE_SECONDS: Record<string, number> = {
  INTAKE: 20,
  QUEUED: 20,
  PM_INTAKE: 45,
  CEO_DELEGATED: 30,
  POD_ASSIGNED: 30,
  SPECIALIST_ASSIGNED: 120,
  RUNNING: 120,
  GATING: 60,
  FUSION: 60,
  VERIFIED: 45,
};

export const SLOW_PHASE_SECONDS: Record<string, number> = {
  INTAKE: 60,
  QUEUED: 60,
  PM_INTAKE: 120,
  CEO_DELEGATED: 90,
  POD_ASSIGNED: 90,
  SPECIALIST_ASSIGNED: 300,
  RUNNING: 300,
  GATING: 180,
  FUSION: 180,
  VERIFIED: 150,
};

type MissionLike = Pick<MissionRecord, "mission_id" | "state"> &
  Partial<Pick<MissionRecord, "metadata">>;

/** True when a mission is actively executing (neither terminal nor completion-blocked). */
export function isMissionInProgress(mission: MissionLike | null | undefined): boolean {
  if (!mission) return false;
  return !isTerminalState(mission.state) && !isCompletionBlocked(mission);
}

/** Next milestone percentage after `state`, or 100 at the end of the pipeline. */
export function nextStateProgress(state: string | null | undefined): number {
  const normalized = normalizeState(state);
  const idx = ORDERED_PROGRESS.findIndex(([key]) => key === normalized);
  if (idx === -1) return 100;
  return ORDERED_PROGRESS[Math.min(idx + 1, ORDERED_PROGRESS.length - 1)]?.[1] ?? 100;
}

/**
 * Progress percentage for a mission.
 * When `settled` (terminal or completion-blocked), returns the exact milestone
 * `PROGRESS_BY_STATE[state]`. While running, smoothly approaches `nextState - 1`
 * based on `secondsInPhase` so active phases visibly move without ever claiming
 * the next state.
 */
export function estimatedMissionProgress(
  state: string | null | undefined,
  secondsInPhase: number | null | undefined,
  settled: boolean,
): number {
  const normalized = normalizeState(state);
  const base = PROGRESS_BY_STATE[normalized] ?? 10;
  if (settled || isTerminalState(normalized)) {
    return base;
  }
  const next = nextStateProgress(normalized);
  const maxEstimated = Math.max(base, next - 1);
  if (maxEstimated <= base) {
    return base;
  }
  const elapsed = Math.max(0, secondsInPhase ?? 0);
  if (elapsed === 0) {
    return base;
  }
  const typical = TYPICAL_PHASE_SECONDS[normalized] ?? 60;
  const fraction = 1 - Math.exp(-elapsed / typical);
  return Math.min(maxEstimated, Math.round(base + (maxEstimated - base) * fraction));
}

export function isPhaseSlow(
  state: string | null | undefined,
  secondsInPhase: number | null | undefined,
): boolean {
  if (secondsInPhase == null) return false;
  const normalized = normalizeState(state);
  if (isTerminalState(normalized)) return false;
  const threshold = SLOW_PHASE_SECONDS[normalized] ?? 180;
  return secondsInPhase >= threshold;
}

export function formatCompactElapsed(seconds: number | null): string {
  if (seconds === null || !Number.isFinite(seconds)) return "—";
  const s = Math.max(0, Math.floor(seconds));
  if (s < 60) return `${s}s`;
  const m = Math.floor(s / 60);
  const remS = s % 60;
  if (m < 60) return `${m}m ${String(remS).padStart(2, "0")}s`;
  const h = Math.floor(m / 60);
  const remM = m % 60;
  return `${h}h ${String(remM).padStart(2, "0")}m`;
}

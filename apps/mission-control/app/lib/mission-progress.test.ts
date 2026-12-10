import { describe, expect, it } from "vitest";

import {
  estimatedMissionProgress,
  formatCompactElapsed,
  isMissionInProgress,
  isPhaseSlow,
  nextStateProgress,
} from "./mission-progress";

describe("mission progress helpers", () => {
  it("recognizes active vs terminal and completion-blocked missions", () => {
    expect(isMissionInProgress({ mission_id: "m1", state: "RUNNING" })).toBe(true);
    expect(isMissionInProgress({ mission_id: "m2", state: "COMPLETE" })).toBe(false);
    expect(isMissionInProgress({ mission_id: "m3", state: "FAILED" })).toBe(false);
    expect(
      isMissionInProgress({
        mission_id: "m4",
        state: "VERIFIED",
        metadata: { last_chain_event_type: "MISSION_COMPLETION_BLOCKED" },
      }),
    ).toBe(false);
    expect(isMissionInProgress(null)).toBe(false);
  });

  it("advances estimated progress asymptotically without reaching the next milestone", () => {
    expect(nextStateProgress("RUNNING")).toBe(74);
    expect(estimatedMissionProgress("RUNNING", 0, false)).toBe(62);
    const mid = estimatedMissionProgress("RUNNING", 120, false);
    expect(mid).toBeGreaterThan(62);
    expect(mid).toBeLessThan(74);
    const long = estimatedMissionProgress("RUNNING", 10_000, false);
    expect(long).toBe(73);
    expect(estimatedMissionProgress("RUNNING", 120, true)).toBe(62);
    expect(estimatedMissionProgress("COMPLETE", 120, true)).toBe(100);
  });

  it("flags slow phases per state threshold", () => {
    expect(isPhaseSlow("RUNNING", 120)).toBe(false);
    expect(isPhaseSlow("RUNNING", 300)).toBe(true);
    expect(isPhaseSlow("PM_INTAKE", 120)).toBe(true);
    expect(isPhaseSlow("COMPLETE", 999)).toBe(false);
    expect(isPhaseSlow("RUNNING", null)).toBe(false);
  });

  it("formats compact elapsed durations", () => {
    expect(formatCompactElapsed(null)).toBe("—");
    expect(formatCompactElapsed(9)).toBe("9s");
    expect(formatCompactElapsed(75)).toBe("1m 15s");
    expect(formatCompactElapsed(3665)).toBe("1h 01m");
  });
});

import { describe, expect, it } from "vitest";

import { buildRecoveryAction } from "./recovery-options";
import type { MissionRecord } from "./types";

function makeMission(overrides: Partial<MissionRecord> = {}): MissionRecord {
  return {
    mission_id: "mission-rec-1",
    state: "COMPLETE",
    prompt: "Build app",
    requested_target_language: "python",
    metadata: {},
    created_at: "2026-12-16T00:00:00Z",
    ...overrides,
  };
}

describe("buildRecoveryAction", () => {
  it("routes spend-cap blocks to spend review and interactive QC blocks to PM Chat", () => {
    const spendMission = makeMission({
      state: "VERIFIED",
      metadata: {
        last_chain_event_type: "MISSION_COMPLETION_BLOCKED",
        chain_trace: [
          {
            event_type: "MISSION_COMPLETION_BLOCKED",
            details: { gate: "spend_cap", actual_usd: 1.5, cap_usd: 1.0 },
          },
        ],
      },
    });
    expect(buildRecoveryAction(spendMission)).toMatchObject({
      kind: "spend_cap",
      label: "Review Spend Cap",
      href: "/missions/detail?id=mission-rec-1#spend-cap",
    });

    const interactivePreservation = makeMission({
      state: "VERIFIED",
      metadata: {
        last_chain_event_type: "MISSION_COMPLETION_BLOCKED",
        qc_blocker_resolution: {
          needs_user_input: true,
          diagnosis_summary: "Choose legacy endpoint vs updated schema",
          questions_structured: [{ question: "Keep v1?", options: ["Yes", "No"] }],
        },
        chain_trace: [
          {
            event_type: "MISSION_COMPLETION_BLOCKED",
            details: { gate: "preservation", reason: "2 tests regressed" },
          },
        ],
      },
    });
    expect(buildRecoveryAction(interactivePreservation)).toMatchObject({
      kind: "preservation",
      label: "Resolve in PM Chat",
      href: "/chat?resolveBlockedMissionId=mission-rec-1",
    });
  });

  it("handles FAILED and COMPLETE missions cleanly", () => {
    const failed = makeMission({
      state: "FAILED",
      metadata: { failure_reason: "Provider timeout" },
    });
    expect(buildRecoveryAction(failed)).toMatchObject({
      kind: "failed",
      label: "Inspect Failure",
      summary: "Provider timeout",
    });

    expect(buildRecoveryAction(makeMission()).kind).toBe("none");
  });
});

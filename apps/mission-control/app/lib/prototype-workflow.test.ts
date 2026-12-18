import { describe, expect, it } from "vitest";

import { summarizeWorkflowReplay } from "./prototype-workflow";

describe("prototype-workflow helpers (Phase 5)", () => {
  it("keeps mock backend integration clearly labeled and separates visual sign-off", () => {
    const mockPassed = summarizeWorkflowReplay({
      workflow_name: "dispatch-retry",
      status: "passed",
      passed: true,
      backend_mode: "mock",
      real_integration_verified: true, // even if mistakenly set, mock mode refuses to claim real integration
      visual_signoff_separate: true,
    });
    expect(mockPassed.tone).toBe("healthy");
    expect(mockPassed.integrationNote).toContain("not a real backend integration");

    const dupFailed = summarizeWorkflowReplay({
      workflow_name: "dispatch-retry",
      status: "failed",
      passed: false,
      reason: "duplicate_record_detected",
      backend_mode: "fixture",
    });
    expect(dupFailed.tone).toBe("critical");
    expect(dupFailed.label).toContain("duplicate_record_detected");
  });
});

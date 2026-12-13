import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import { ChatClarificationPanel } from "./components/ChatClarificationPanel";
import { getQcBlockerResolution } from "../../lib/mission-status";

describe("QC blocker PM chat resolution", () => {
  it("extracts backend qc_blocker_resolution structured options and excludes spend caps", () => {
    const blockedMission = {
      mission_id: "mission-blocked-1",
      state: "VERIFIED",
      prompt: "Build game",
      metadata: {
        last_chain_event_type: "MISSION_COMPLETION_BLOCKED",
        chain_trace: [
          {
            event_type: "MISSION_COMPLETION_BLOCKED",
            details: { gate: "runtime_qc", reason: "runtime QC did not pass" },
          },
        ],
        qc_blocker_resolution: {
          gate: "runtime_qc",
          status: "awaiting_user_decision",
          awaiting_user_decision: true,
          needs_user_input: true,
          attempts_run: 2,
          diagnosis_summary: "Missing export executeCombat",
          root_causes: ["src/main.ts imports executeCombat from hexAndCombat.ts"],
          conversational_reply: "I found why QC stopped.",
          questions: ["How should agents repair this?"],
          questions_structured: [
            {
              id: "qc_decision_1",
              question: "How should agents repair this?",
              recommended_default: "Export executeCombat and re-run",
              options: [
                "Export executeCombat and re-run",
                "Simplify combat resolution handler",
              ],
            },
          ],
        },
      },
    };

    const resolved = getQcBlockerResolution(blockedMission);
    expect(resolved).not.toBeNull();
    expect(resolved?.gate).toBe("runtime_qc");
    expect(resolved?.questionsStructured[0]?.options).toHaveLength(2);

    const spendBlocked = {
      ...blockedMission,
      metadata: {
        ...blockedMission.metadata,
        spend_cap_hit: true,
        spend_cap: { state: "pause", actual_usd: 2.1, cap_usd: 2.0 },
      },
    };
    expect(getQcBlockerResolution(spendBlocked)).toBeNull();
  });

  it("renders ChatClarificationPanel with QC blocker labels and option pills", () => {
    const html = renderToStaticMarkup(
      React.createElement(ChatClarificationPanel, {
        clarificationPrompt: {
          questions: ["How should agents resolve the baseline conflict?"],
          defaults: ["Fix patch so baseline tests pass"],
          structured: [
            {
              id: "preservation_conflict",
              question: "How should agents resolve the baseline conflict?",
              impact: "Determines legacy API compatibility.",
              recommended_default: "Fix patch so baseline tests pass",
              options: [
                "Fix patch so baseline tests pass",
                "Authorize behavior update",
              ],
            },
          ],
          contract: {
            title: "Lunar Tactics",
            languages: "typescript",
            scope: "Hex tactics",
            estimatedDuration: "Repair & Re-verify",
            outOfScope: [],
            deliverables: [],
            acceptance: [],
            assumptions: [],
            risks: [],
            engagementType: "BUILD_NEW",
            launchPrompt: "Build game",
          },
        },
        handleProceedWithClarificationDefaults: vi.fn(async () => {}),
        handleSubmitClarificationAnswers: vi.fn(async () => {}),
        handleEditClarificationAnswers: vi.fn(),
        thinking: false,
        launching: false,
        panelTitle: "PM QC Blocker Resolution",
        statusChipLabel: "QC Decision Required",
        submitButtonLabel: "Apply Decision & Resume Build",
        defaultsButtonLabel: "Proceed with Recommended Option",
        editButtonLabel: "Customize Response",
      }),
    );

    expect(html).toContain("PM QC Blocker Resolution");
    expect(html).toContain("QC Decision Required");
    expect(html).toContain("Apply Decision &amp; Resume Build");
    expect(html).toContain("Proceed with Recommended Option");
    expect(html).toContain("Fix patch so baseline tests pass");
    expect(html).toContain("Authorize behavior update");
  });
});

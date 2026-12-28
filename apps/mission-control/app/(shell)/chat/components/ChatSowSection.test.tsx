import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { DisplayFeatureContract } from "../chat-types";
import { ChatSowSection } from "./ChatSowSection";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

function makeContract(overrides: Partial<DisplayFeatureContract> = {}): DisplayFeatureContract {
  return {
    engagementType: "BUILD_NEW",
    title: "Payroll Reconciliation API",
    languages: "Python",
    scope: "Build a payroll reconciliation service with CSV import.",
    estimatedDuration: "3–8 min",
    launchPrompt: "Build payroll reconciliation API",
    outOfScope: ["Mobile app"],
    deliverables: ["src/reconcile.py", "tests/test_reconcile.py"],
    functionalRequirements: ["Parse payroll CSV", "Detect mismatches"],
    acceptance: ["Unit tests pass", "Handles empty rows"],
    assumptions: ["UTF-8 CSV input"],
    risks: ["Floating point rounding"],
    baselinePolicy: "greenfield",
    recommendedTargetLanguage: {
      language: "python",
      maturity_tier: "Tier 1",
      rationale: "Best stdlib CSV and Decimal support",
    },
    targetVersions: { python: "3.12" },
    slices: [
      { id: "slice-1", title: "Parser", files: ["src/parser.py"] },
      { id: "slice-2", title: "Reconciler", files: ["src/reconcile.py"], depends_on: ["slice-1"] },
    ],
    pricingKnown: true,
    likelyUsd: 0.45,
    highUsd: 1.1,
    capUsd: 2.0,
    minutesLow: 3,
    minutesHigh: 8,
    spendPolicy: "pause",
    rawContract: {
      title: "Payroll Reconciliation API",
      summary: "Build a payroll reconciliation service with CSV import.",
    },
    ...overrides,
  };
}

describe("ChatSowSection", () => {
  let container: HTMLDivElement;
  let root: Root;

  beforeEach(() => {
    container = document.createElement("div");
    document.body.appendChild(container);
    root = createRoot(container);
  });

  afterEach(async () => {
    await act(async () => {
      root.unmount();
    });
    container.remove();
  });

  it("renders empty placeholder when no contract and no clarification prompt", async () => {
    await act(async () => {
      root.render(
        <ChatSowSection
          contract={null}
          hasClarificationPrompt={false}
          continuationContext={null}
          launching={false}
          confirmAndLaunch={vi.fn()}
          setContract={vi.fn()}
        />,
      );
    });
    expect(container.textContent).toContain("Your Statement of Work appears here");

    // Returns null when clarification prompt is active without contract
    await act(async () => {
      root.render(
        <ChatSowSection
          contract={null}
          hasClarificationPrompt
          continuationContext={null}
          launching={false}
          confirmAndLaunch={vi.fn()}
          setContract={vi.fn()}
        />,
      );
    });
    expect(container.innerHTML).toBe("");
  });

  it("renders full SOW details, spend policy radios, change-order diff, prototype views, and launch/edit modal", async () => {
    const confirmAndLaunch = vi.fn().mockResolvedValue(undefined);
    let currentContract: DisplayFeatureContract | null = makeContract({
      degraded: true,
      degradedReason: "Offline fallback",
      changeOrderDiff: {
        stale_base: false,
        impact_certainty: "uncertain",
        uncertainty_note: "Estimated impact",
        spend_delta_usd: 0.25,
        added_criteria: ["Add audit log"],
        removed_criteria: ["Drop legacy export"],
        retained_criteria: ["Unit tests pass"],
        affected_criteria: ["CSV schema"],
        impacted_files: ["src/reconcile.py"],
        impacted_screens: ["Dashboard"],
        proposed_checks: ["pytest"],
        decision_conflicts: [
          {
            decision_key: "python",
            pinned_value: "3.11",
            proposed_value: "3.12",
            status: "pinned",
            reason: "Pinned to 3.11",
          },
        ],
      },
      prototypeOption: {
        enabled: true,
        likelyUsd: 0.15,
        viewports: ["desktop"],
        states: ["empty", "success"],
        views: [{ id: "v1", title: "Summary Table", status: "pending" }],
      },
    });
    const setContract = vi.fn((updater) => {
      currentContract = typeof updater === "function" ? updater(currentContract) : updater;
    });

    await act(async () => {
      root.render(
        <ChatSowSection
          contract={currentContract}
          hasClarificationPrompt={false}
          continuationContext={{ missionId: "m-prev", changeOrder: true, sourceSummary: "prior" } as never}
          launching={false}
          confirmAndLaunch={confirmAndLaunch}
          setContract={setContract}
        />,
      );
    });

    expect(container.textContent).toContain("Change order");
    expect(container.textContent).toContain("Fallback planning output");
    expect(container.textContent).toContain("Change Order Diff & Impact");
    expect(container.textContent).toContain("Prototype Design Option");

    // Click launch button
    const launchBtn = Array.from(container.querySelectorAll("button")).find((b) =>
      b.textContent?.includes("Accept SOW and start"),
    );
    expect(launchBtn?.disabled).toBe(false);
    await act(async () => {
      launchBtn?.click();
    });
    expect(confirmAndLaunch).toHaveBeenCalledTimes(1);

    // Toggle spend policy radio
    const continueRadio = container.querySelector(
      'input[type="radio"][value="continue"]',
    ) as HTMLInputElement;
    await act(async () => {
      continueRadio.click();
    });
    expect(setContract).toHaveBeenCalled();

    // Approve prototype view
    const approveViewBtn = Array.from(container.querySelectorAll("button")).find((b) =>
      b.textContent?.includes("Approve view"),
    );
    await act(async () => {
      approveViewBtn?.click();
    });
    expect(currentContract?.prototypeOption?.views[0]?.status).toBe("approved");

    // Open Edit modal, submit, and also verify Escape closes modal
    const editBtn = Array.from(container.querySelectorAll("button")).find(
      (b) => b.textContent?.trim() === "Edit",
    );
    await act(async () => {
      editBtn?.click();
    });
    expect(container.querySelector('[role="dialog"]')).not.toBeNull();

    const form = container.querySelector("form") as HTMLFormElement;
    await act(async () => {
      form.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }));
    });
    expect(container.querySelector('[role="dialog"]')).toBeNull();

    // Re-open and close with Escape
    const editBtnAgain = Array.from(container.querySelectorAll("button")).find(
      (b) => b.textContent?.trim() === "Edit",
    );
    await act(async () => {
      editBtnAgain?.click();
    });
    expect(container.querySelector('[role="dialog"]')).not.toBeNull();
    await act(async () => {
      window.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
    });
    expect(container.querySelector('[role="dialog"]')).toBeNull();
  });

  it("blocks launch when clarifying questions, stale base, or missing out-of-scope apply", async () => {
    const blockedCases: Array<{
      contract: DisplayFeatureContract;
      hasClarificationPrompt: boolean;
      expectedReason: string;
    }> = [
      {
        contract: makeContract(),
        hasClarificationPrompt: true,
        expectedReason: "Answer the clarifying questions",
      },
      {
        contract: makeContract({
          changeOrderDiff: {
            stale_base: true,
            impact_certainty: "verified",
            added_criteria: [],
            removed_criteria: [],
            retained_criteria: [],
            affected_criteria: [],
            impacted_files: [],
            impacted_screens: [],
            proposed_checks: [],
          },
        }),
        hasClarificationPrompt: false,
        expectedReason: "stale change-order diff",
      },
      {
        contract: makeContract({ outOfScope: [], degraded: false }),
        hasClarificationPrompt: false,
        expectedReason: "Out of Scope exclusion",
      },
    ];

    for (const testCase of blockedCases) {
      await act(async () => {
        root.render(
          <ChatSowSection
            contract={testCase.contract}
            hasClarificationPrompt={testCase.hasClarificationPrompt}
            continuationContext={null}
            launching={false}
            confirmAndLaunch={vi.fn()}
            setContract={vi.fn()}
          />,
        );
      });
      expect(container.textContent).toContain(testCase.expectedReason);
    }
  });
});

import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { RepoRulesSuggestionBanner } from "./RepoRulesSuggestionBanner";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const updateProjectDecisionMock = vi.fn();

vi.mock("../../../lib/project-decisions", () => ({
  updateProjectDecision: (...args: unknown[]) => updateProjectDecisionMock(...args),
}));

const CONVENTIONS = {
  project_id: "proj-rules",
  detected_files: ["AGENTS.md"],
  staged_count: 1,
  quarantined_count: 1,
  staged_suggestions: [
    {
      decision_id: "dec-1",
      project_id: "proj-rules",
      decision_key: "lint_rule",
      title: "Strict TypeScript",
      value: "Never use any.",
      status: "suggested",
    },
  ],
};

describe("RepoRulesSuggestionBanner", () => {
  let container: HTMLDivElement;
  let root: Root;

  beforeEach(() => {
    container = document.createElement("div");
    document.body.appendChild(container);
    root = createRoot(container);
    updateProjectDecisionMock.mockReset();
  });

  afterEach(async () => {
    await act(async () => {
      root.unmount();
    });
    container.remove();
  });

  it("keeps the rule card visible and renders role=alert error when updateProjectDecision fails", async () => {
    updateProjectDecisionMock.mockRejectedValueOnce(new Error("Database offline"));

    await act(async () => {
      root.render(<RepoRulesSuggestionBanner conventions={CONVENTIONS} />);
    });

    const approveBtn = Array.from(container.querySelectorAll("button")).find((b) =>
      b.textContent?.includes("Approve Rule"),
    )!;

    await act(async () => {
      approveBtn.click();
      await Promise.resolve();
      await Promise.resolve();
    });

    const alert = container.querySelector('[role="alert"]');
    expect(alert?.textContent).toContain("Database offline");
    expect(container.textContent).toContain("Strict TypeScript");
  });

  it("removes the card only after updateProjectDecision resolves", async () => {
    updateProjectDecisionMock.mockResolvedValueOnce({ status: "approved" });

    await act(async () => {
      root.render(<RepoRulesSuggestionBanner conventions={CONVENTIONS} />);
    });

    const approveBtn = Array.from(container.querySelectorAll("button")).find((b) =>
      b.textContent?.includes("Approve Rule"),
    )!;

    await act(async () => {
      approveBtn.click();
      await Promise.resolve();
      await Promise.resolve();
    });

    expect(updateProjectDecisionMock).toHaveBeenCalledWith("proj-rules", "dec-1", {
      status: "approved",
    });
    expect(container.textContent).not.toContain("Strict TypeScript");
  });
});

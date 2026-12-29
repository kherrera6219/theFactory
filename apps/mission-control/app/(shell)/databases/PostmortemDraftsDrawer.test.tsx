// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const fetchJsonMock = vi.fn();
const updateDecisionMock = vi.fn();

vi.mock("../../lib/api-client", () => ({
  fetchJson: (...args: unknown[]) => fetchJsonMock(...args),
  missionApiUrl: (path: string) => `http://localhost:8100${path}`,
}));

vi.mock("../../lib/project-decisions", () => ({
  updateProjectDecision: (...args: unknown[]) => updateDecisionMock(...args),
}));

import { PostmortemDraftsDrawer } from "./PostmortemDraftsDrawer";
import { RepoRulesSuggestionBanner } from "../repo/components/RepoRulesSuggestionBanner";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

describe("PostmortemDraftsDrawer & RepoRulesSuggestionBanner", () => {
  let container: HTMLDivElement;
  let root: Root;

  beforeEach(() => {
    fetchJsonMock.mockReset();
    updateDecisionMock.mockReset();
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

  it("scans recurring AGENT-06-IS lessons and promotes a project-scoped draft pack", async () => {
    const onPromoted = vi.fn();
    fetchJsonMock
      .mockResolvedValueOnce({
        candidates: [
          {
            candidate_id: "pmc-ts01",
            project_id: "lunar-tactics",
            owner: "lunar-tactics",
            pack_id: "house-lunar-tactics-playbooks",
            category: "rqca_verified_repair",
            language: "typescript",
            topic: "esm-imports",
            recurrence_count: 3,
            mission_ids: ["m1", "m2", "m3"],
            title: "Prevent recurring typescript esm imports defects",
            summary: "Always include .js extension in relative TypeScript ESM imports.",
          },
        ],
      })
      .mockResolvedValueOnce({
        pack_id: "house-lunar-tactics-playbooks",
        owner: "lunar-tactics",
        candidate_digest: "d".repeat(64),
        expected_generation: 0,
        staged_import: { import_id: "imp-123", state: "staged" },
      });

    await act(async () => {
      root.render(
        <PostmortemDraftsDrawer defaultProjectId="lunar-tactics" onPromoted={onPromoted} />,
      );
    });

    const scanBtn = Array.from(container.querySelectorAll("button")).find((b) =>
      b.textContent?.includes("Scan Recurring Lessons"),
    ) as HTMLButtonElement;
    await act(async () => {
      scanBtn.click();
    });

    expect(container.textContent).toContain("Prevent recurring typescript esm imports defects");
    const promoteBtn = Array.from(container.querySelectorAll("button")).find((b) =>
      b.textContent?.includes("Promote to Draft Playbook"),
    ) as HTMLButtonElement;
    await act(async () => {
      promoteBtn.click();
    });

    expect(onPromoted).toHaveBeenCalledWith({
      packId: "house-lunar-tactics-playbooks",
      owner: "lunar-tactics",
      importId: "imp-123",
      digest: "d".repeat(64),
      generation: 0,
      approved: false,
    });
  });

  it("renders staged imported AGENTS.md suggestions and quarantine warnings", async () => {
    updateDecisionMock.mockResolvedValue({ status: "approved" });

    await act(async () => {
      root.render(
        <RepoRulesSuggestionBanner
          conventions={{
            project_id: "billing-app",
            detected_files: ["AGENTS.md", "CLAUDE.md"],
            staged_count: 1,
            quarantined_count: 2,
            staged_suggestions: [
              {
                decision_id: "dec-imp-1",
                project_id: "billing-app",
                decision_key: "repo_rule.testing_01",
                title: "[AGENTS.md] Testing",
                value: "Run pytest -q before submitting changes.",
                status: "suggested",
              },
            ],
          }}
        />,
      );
    });

    expect(container.textContent).toContain("2 suspicious directive(s) were quarantined");
    expect(container.textContent).toContain("Run pytest -q before submitting changes.");

    const approveBtn = Array.from(container.querySelectorAll("button")).find((b) =>
      b.textContent?.includes("Approve Rule"),
    ) as HTMLButtonElement;
    await act(async () => {
      approveBtn.click();
    });

    expect(updateDecisionMock).toHaveBeenCalledWith("billing-app", "dec-imp-1", {
      status: "approved",
    });
  });
});

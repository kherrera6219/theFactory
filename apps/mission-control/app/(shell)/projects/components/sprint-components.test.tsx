import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { RepoLocalGitBindFields } from "../../repo/components/RepoLocalGitBindFields";
import { MergeQueuePanel } from "./MergeQueuePanel";
import { ProjectRepoBindingCard } from "./ProjectRepoBindingCard";
import { SprintBoardView } from "./SprintBoardView";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

describe("Pillar 1 & 2 Sprint Board, Merge Queue, and Repo Binding UI components", () => {
  let container: HTMLDivElement;
  let root: Root;

  beforeEach(() => {
    container = document.createElement("div");
    document.body.appendChild(container);
    root = createRoot(container);
  });

  afterEach(async () => {
    vi.restoreAllMocks();
    await act(async () => {
      root.unmount();
    });
    container.remove();
  });

  it("renders SprintBoardView 6-column Kanban, opens SprintPlannerModal, approves SOW, and enqueues merge", async () => {
    const onOpenMergeQueue = vi.fn();
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      const method = init?.method || "GET";
      if (url.endsWith("/sprints") && method === "GET") {
        return new Response(
          JSON.stringify([
            {
              sprint_id: "spr-1",
              project_id: "project-billing",
              title: "Billing Q1 Sprint",
              status: "sow_quoted",
              integration_branch: "factory/sprint-spr-1",
              quoted_likely_usd: 1.45,
              budget_cap_usd: 10.0,
            },
          ]),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.endsWith("/sprints/spr-1") && method === "GET") {
        return new Response(
          JSON.stringify({
            sprint: {
              sprint_id: "spr-1",
              project_id: "project-billing",
              title: "Billing Q1 Sprint",
              status: "sow_quoted",
              integration_branch: "factory/sprint-spr-1",
              quoted_likely_usd: 1.45,
            },
            items: [
              {
                sprint_item_id: "spi-1",
                sprint_id: "spr-1",
                title: "Invoice Validator",
                objective: "Validate invoice totals",
                requested_target_language: "python",
                column_state: "cto_review",
                wave_index: 1,
                predicted_files: ["billing/validator.py"],
                quoted_likely_usd: 0.72,
                mission_id: "mission-101",
              },
            ],
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.endsWith("/sprints") && method === "POST") {
        return new Response(
          JSON.stringify({ sprint: { sprint_id: "spr-1" } }),
          { status: 201, headers: { "Content-Type": "application/json" } },
        );
      }
      return new Response(JSON.stringify({ ok: true }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });

    await act(async () => {
      root.render(<SprintBoardView projectId="project-billing" onOpenMergeQueue={onOpenMergeQueue} />);
    });

    expect(container.textContent).toContain("Backlog");
    expect(container.textContent).toContain("SOW Quoted");
    expect(container.textContent).toContain("In Engineering");
    expect(container.textContent).toContain("CTO Review");
    expect(container.textContent).toContain("Merge Queue");
    expect(container.textContent).toContain("Shipped");
    expect(container.textContent).toContain("Invoice Validator");

    // Trigger Approve Sprint SOW & Launch Wave
    const approveSowBtn = Array.from(container.querySelectorAll("button")).find((b) =>
      b.textContent?.includes("Approve Sprint SOW"),
    );
    await act(async () => {
      approveSowBtn?.click();
    });

    // Trigger Approve & Enqueue Merge on the CTO Review card
    const enqueueBtn = Array.from(container.querySelectorAll("button")).find((b) =>
      b.textContent?.includes("Approve & Enqueue Merge"),
    );
    await act(async () => {
      enqueueBtn?.click();
    });
    expect(onOpenMergeQueue).toHaveBeenCalledTimes(1);

    // Open SprintPlannerModal, fill fields, submit, and close
    const planBtn = Array.from(container.querySelectorAll("button")).find((b) =>
      b.textContent?.includes("Plan Multi-Mission Sprint"),
    );
    await act(async () => {
      planBtn?.click();
    });
    expect(container.querySelector('[role="dialog"]')).not.toBeNull();

    const titleInput = container.querySelector<HTMLInputElement>("#sprint-title-input");
    const budgetInput = container.querySelector<HTMLInputElement>("#sprint-budget-input");
    const epicArea = container.querySelector<HTMLTextAreaElement>("#sprint-epic-textarea");
    await act(async () => {
      const nativeInputSetter = Object.getOwnPropertyDescriptor(
        window.HTMLInputElement.prototype,
        "value",
      )?.set;
      const nativeAreaSetter = Object.getOwnPropertyDescriptor(
        window.HTMLTextAreaElement.prototype,
        "value",
      )?.set;
      if (titleInput && nativeInputSetter) {
        nativeInputSetter.call(titleInput, "Sprint Alpha");
        titleInput.dispatchEvent(new Event("input", { bubbles: true }));
      }
      if (budgetInput && nativeInputSetter) {
        nativeInputSetter.call(budgetInput, "12.50");
        budgetInput.dispatchEvent(new Event("input", { bubbles: true }));
      }
      if (epicArea && nativeAreaSetter) {
        nativeAreaSetter.call(epicArea, "- Build module A\n- Build module B");
        epicArea.dispatchEvent(new Event("input", { bubbles: true }));
      }
    });
    const plannerForm = container.querySelector("form");
    await act(async () => {
      plannerForm?.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }));
    });
    expect(container.querySelector('[role="dialog"]')).toBeNull();

    // Null projectId empty-state coverage
    await act(async () => {
      root.render(
        <div>
          <SprintBoardView projectId={null} />
          <MergeQueuePanel projectId={null} />
          <ProjectRepoBindingCard projectId={null} />
        </div>,
      );
    });
    expect(container.textContent).toContain("Select a project");
  });

  it("renders MergeQueuePanel, runs process-next, and spawns conflict-repair mission", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      const method = init?.method || "GET";
      if (url.endsWith("/merge-queue") && method === "GET") {
        return new Response(
          JSON.stringify([
            {
              queue_id: "mq-1",
              project_id: "project-billing",
              mission_id: "mission-101",
              source_branch: "mission/101",
              source_commit: "1111222233334444",
              target_branch: "factory/sprint-1",
              status: "queued",
              position: 1,
            },
            {
              queue_id: "mq-2",
              project_id: "project-billing",
              mission_id: "mission-102",
              source_branch: "mission/102",
              source_commit: "5555666677778888",
              target_branch: "factory/sprint-1",
              status: "conflict_escalated",
              position: 2,
              conflict_files: ["billing/calc.py"],
            },
          ]),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.endsWith("/process-next") && method === "POST") {
        return new Response(JSON.stringify({ status: "merged" }), { status: 200 });
      }
      return new Response(JSON.stringify({ repair_mission_id: "mission-repair-99" }), {
        status: 200,
      });
    });

    await act(async () => {
      root.render(<MergeQueuePanel projectId="project-billing" />);
    });

    expect(container.textContent).toContain("mission-101");
    expect(container.textContent).toContain("Conflicts: billing/calc.py");

    const processBtn = Array.from(container.querySelectorAll("button")).find((b) =>
      b.textContent?.includes("Run Rebase & Verification Gate"),
    );
    await act(async () => {
      processBtn?.click();
    });
    expect(container.textContent).toContain("AGENT-07-VC result: merged");

    const resolveBtn = Array.from(container.querySelectorAll("button")).find((b) =>
      b.textContent?.includes("Spawn Conflict-Repair Mission"),
    );
    await act(async () => {
      resolveBtn?.click();
    });
    expect(container.textContent).toContain("mission-repair-99");
  });

  it("renders ProjectRepoBindingCard and RepoLocalGitBindFields opt-in mirror sync controls", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/repo-binding")) {
        return new Response(
          JSON.stringify({
            bound: true,
            binding: {
              binding_id: "bind-1",
              project_id: "project-billing",
              display_path: "billing-repo",
              default_branch: "main",
              last_synced_commit: "abcdef1234567890",
              dirty_tree_detected: true,
            },
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      return new Response(
        JSON.stringify({
          binding: { binding_id: "bind-1", project_id: "project-billing" },
          repository: { workspace_id: "ws-1", branch: "main", base_commit: "abcdef1234567890" },
          index_stats: { files_reparsed: 1, files_reused: 5 },
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    });

    await act(async () => {
      root.render(
        <div>
          <ProjectRepoBindingCard projectId="project-billing" />
          <RepoLocalGitBindFields
            localPath="C:/repos/billing"
            onLocalPathChange={vi.fn()}
            sourceRef="main"
            onSourceRefChange={vi.fn()}
            displayName="Billing"
            subdirectory="/"
          />
        </div>,
      );
    });

    expect(container.textContent).toContain("billing-repo");
    expect(container.textContent).toContain("Dirty working tree untouched");

    const syncBtn = Array.from(container.querySelectorAll("button")).find((b) =>
      b.textContent?.includes("Incremental Fetch & Delta Index"),
    );
    await act(async () => {
      syncBtn?.click();
    });
    expect(container.textContent).toContain("reparsed=1, reused=5");

    const optInChk = container.querySelector<HTMLInputElement>("#repo-optin-git-bind");
    await act(async () => {
      optInChk?.click();
    });
    const bindBtn = Array.from(container.querySelectorAll("button")).find(
      (b) => !b.disabled && b.textContent?.includes("Bind & Sync Bare Mirror"),
    );
    expect(bindBtn).toBeDefined();
    await act(async () => {
      bindBtn?.click();
    });
    expect(container.textContent).toContain("abcdef123456");

    // Exercise error branch + clean badge on RepoLocalGitBindFields
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(JSON.stringify({ detail: "Not a git repo" }), {
        status: 400,
        headers: { "Content-Type": "application/json" },
      }),
    );
    await act(async () => {
      bindBtn?.click();
    });
    expect(container.textContent).toContain("Not a git repo");

    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          synced_commit: "999988887777",
          dirty_tree_detected: false,
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      ),
    );
    await act(async () => {
      bindBtn?.click();
    });
    expect(container.textContent).toContain("Working tree clean");

    // Also exercise ProjectRepoBindingCard bind action
    const pathInput = container.querySelector<HTMLInputElement>("#project-bind-host-path");
    const nativeInputSetter = Object.getOwnPropertyDescriptor(
      window.HTMLInputElement.prototype,
      "value",
    )?.set;
    await act(async () => {
      if (pathInput && nativeInputSetter) {
        nativeInputSetter.call(pathInput, "C:/repos/billing");
        pathInput.dispatchEvent(new Event("input", { bubbles: true }));
      }
    });
    const cardBindBtn = Array.from(container.querySelectorAll("button")).find((b) =>
      b.textContent?.includes("Bind & Sync Bare Mirror"),
    );
    await act(async () => {
      cardBindBtn?.click();
    });
    expect(container.textContent).toContain("Bare Git mirror synced");
  });
});

import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { DialogProvider } from "../../components/dialog-provider";

const replaceMock = vi.fn();
let currentSearchParams = new URLSearchParams();

vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace: replaceMock, push: vi.fn() }),
  usePathname: () => "/projects",
  useSearchParams: () => currentSearchParams,
}));

const listOperationsProjectsMock = vi.fn();
const listProjectAuditEventsMock = vi.fn();
vi.mock("../../lib/api-client", () => ({
  listOperationsProjects: (...args: unknown[]) => listOperationsProjectsMock(...args),
  listProjectAuditEvents: (...args: unknown[]) => listProjectAuditEventsMock(...args),
}));

const fetchProjectDecisionsMock = vi.fn();
const fetchProjectAcceptedVersionsMock = vi.fn();
const updateProjectDecisionMock = vi.fn();
const restoreProjectAcceptedVersionMock = vi.fn();
const createProjectDecisionMock = vi.fn();
const exportProjectDecisionsBundleMock = vi.fn();

vi.mock("../../lib/project-decisions", async () => {
  const actual = await vi.importActual<typeof import("../../lib/project-decisions")>(
    "../../lib/project-decisions",
  );
  return {
    ...actual,
    fetchProjectDecisions: (...args: unknown[]) => fetchProjectDecisionsMock(...args),
    fetchProjectAcceptedVersions: (...args: unknown[]) => fetchProjectAcceptedVersionsMock(...args),
    updateProjectDecision: (...args: unknown[]) => updateProjectDecisionMock(...args),
    restoreProjectAcceptedVersion: (...args: unknown[]) =>
      restoreProjectAcceptedVersionMock(...args),
    createProjectDecision: (...args: unknown[]) => createProjectDecisionMock(...args),
    exportProjectDecisionsBundle: (...args: unknown[]) => exportProjectDecisionsBundleMock(...args),
  };
});

vi.mock("./components/SprintBoardView", () => ({
  SprintBoardView: ({ projectId }: { projectId: string | null }) => (
    <div data-testid="sprint-board-stub">SprintBoard:{projectId}</div>
  ),
}));
vi.mock("./components/MergeQueuePanel", () => ({
  MergeQueuePanel: () => <div data-testid="merge-queue-stub">MergeQueue</div>,
}));
vi.mock("./components/ProjectRepoBindingCard", () => ({
  ProjectRepoBindingCard: () => <div data-testid="repo-bind-stub">RepoBinding</div>,
}));
vi.mock("./components/ProjectEpicsTab", () => ({
  ProjectEpicsTab: () => <div data-testid="epics-stub">Epics</div>,
}));
vi.mock("./components/DeepWikiTab", () => ({
  DeepWikiTab: () => <div data-testid="deepwiki-stub">DeepWiki</div>,
}));

import ProjectsPage from "./page";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

async function flush() {
  for (let i = 0; i < 6; i++) {
    await Promise.resolve();
  }
}

describe("ProjectsPage", () => {
  let container: HTMLDivElement;
  let root: Root;

  beforeEach(() => {
    container = document.createElement("div");
    document.body.appendChild(container);
    root = createRoot(container);
    currentSearchParams = new URLSearchParams();
    replaceMock.mockReset();
    listProjectAuditEventsMock.mockResolvedValue([]);
    listOperationsProjectsMock.mockResolvedValue([
      {
        project_id: "proj-alpha",
        project_name: "Alpha",
        source: "repo",
        status: "ACTIVE",
        mission_count: 2,
        failed_count: 0,
        complete_count: 2,
        last_updated_at: "2026-12-30T10:00:00Z",
      },
      {
        project_id: "proj-beta",
        project_name: "Beta",
        source: "chat",
        status: "ACTIVE",
        mission_count: 1,
        failed_count: 0,
        complete_count: 1,
        last_updated_at: "2026-12-29T10:00:00Z",
      },
    ]);
    fetchProjectDecisionsMock.mockResolvedValue({
      project_id: "proj-alpha",
      active_decisions: [
        {
          decision_id: "d-1",
          project_id: "proj-alpha",
          decision_key: "runtime",
          title: "Runtime",
          value: "node22",
          source: "pm",
          owner: "cto",
          status: "approved",
        },
      ],
      pending_suggestions: [
        {
          decision_id: "s-1",
          project_id: "proj-alpha",
          decision_key: "linter",
          title: "Linter",
          value: "eslint",
          source: "pm",
          owner: "pm",
          status: "suggested",
        },
      ],
    });
    fetchProjectAcceptedVersionsMock.mockResolvedValue([
      {
        version_id: "v-irrev",
        project_id: "proj-alpha",
        mission_id: "m-1",
        git_commit: "111122223333",
        is_current: true,
        accepted_by: "cto",
        accepted_at: "2026-12-30T09:00:00Z",
        data_plan: { reversible: false, reason: "Destructive column drop" },
      },
    ]);
    updateProjectDecisionMock.mockReset();
    restoreProjectAcceptedVersionMock.mockReset();
  });

  afterEach(async () => {
    await act(async () => {
      root.unmount();
    });
    container.remove();
  });

  it("supports keyboard-accessible project row buttons, ?tab= deep links, and tab URL sync", async () => {
    currentSearchParams = new URLSearchParams("tab=sprints");
    await act(async () => {
      root.render(
        <DialogProvider>
          <ProjectsPage />
        </DialogProvider>,
      );
      await flush();
    });

    expect(container.querySelector('[data-testid="sprint-board-stub"]')?.textContent).toBe(
      "SprintBoard:proj-alpha",
    );

    const betaBtn = Array.from(container.querySelectorAll("button")).find(
      (b) => b.textContent === "proj-beta",
    )!;
    expect(betaBtn.getAttribute("aria-pressed")).toBe("false");

    await act(async () => {
      betaBtn.click();
      await flush();
    });
    expect(betaBtn.getAttribute("aria-pressed")).toBe("true");
    expect(container.querySelector('[data-testid="sprint-board-stub"]')?.textContent).toBe(
      "SprintBoard:proj-beta",
    );

    const mergeQueueTab = container.querySelector<HTMLButtonElement>("#projects-tab-mergeQueue")!;
    await act(async () => {
      mergeQueueTab.click();
      await flush();
    });
    expect(replaceMock).toHaveBeenCalledWith("/projects?tab=mergeQueue", { scroll: false });
    expect(container.querySelector('[data-testid="merge-queue-stub"]')).not.toBeNull();
  });

  it("surfaces mutation errors honestly and requires confirm dialog for irreversible version restore", async () => {
    updateProjectDecisionMock.mockRejectedValueOnce(new Error("Decision patch denied"));
    restoreProjectAcceptedVersionMock.mockResolvedValueOnce({
      project_id: "proj-alpha",
      version_id: "v-irrev",
      preserves_current_pointer: true,
      restored_workspace: { workspace_id: "ws-restore-1" },
      code_plan: {},
      data_plan: {},
      external_effects_plan: {},
    });

    await act(async () => {
      root.render(
        <DialogProvider>
          <ProjectsPage />
        </DialogProvider>,
      );
      await flush();
    });

    const pinBtn = Array.from(container.querySelectorAll("button")).find(
      (b) => b.textContent === "Pin",
    )!;
    await act(async () => {
      pinBtn.click();
      await flush();
    });
    expect(container.textContent).toContain("Project decision action failed");
    expect(container.textContent).toContain("Decision patch denied");

    // Click Restore on irreversible version -> confirm dialog opens; Cancel aborts
    const restoreBtn = Array.from(container.querySelectorAll("button")).find(
      (b) => b.textContent === "Restore into New Workspace",
    )!;
    await act(async () => {
      restoreBtn.click();
      await flush();
    });
    expect(container.textContent).toContain("Restore irreversible data checkpoint?");
    expect(restoreProjectAcceptedVersionMock).not.toHaveBeenCalled();

    const cancelBtn = Array.from(container.querySelectorAll("button")).find(
      (b) => b.textContent === "Cancel",
    )!;
    await act(async () => {
      cancelBtn.click();
      await flush();
    });
    expect(restoreProjectAcceptedVersionMock).not.toHaveBeenCalled();

    // Open again and confirm -> calls restoreProjectAcceptedVersion
    await act(async () => {
      restoreBtn.click();
      await flush();
    });
    const confirmBtn = Array.from(container.querySelectorAll("button")).find(
      (b) => b.textContent === "Restore Anyway",
    )!;
    await act(async () => {
      confirmBtn.click();
      await flush();
    });
    expect(restoreProjectAcceptedVersionMock).toHaveBeenCalledWith("proj-alpha", "v-irrev");
    expect(container.textContent).toContain("ws-restore-1");
  });
});

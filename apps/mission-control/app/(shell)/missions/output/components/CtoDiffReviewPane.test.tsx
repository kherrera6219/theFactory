import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { InlineCommentDraft } from "../../../../lib/diff-hunks";
import type { MissionRecord } from "../../../../lib/types";
import { ProjectEpicsTab } from "../../../projects/components/ProjectEpicsTab";
import { CodeViewerPane } from "./CodeViewerPane";
import { ComparisonReplayPane } from "./ComparisonReplayPane";
import { CtoDiffReviewPane } from "./CtoDiffReviewPane";
import { ReviewBatchBar } from "./ReviewBatchBar";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

function setNativeValue(el: HTMLInputElement | HTMLTextAreaElement, value: string) {
  const proto =
    el instanceof HTMLTextAreaElement ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
  const setter = Object.getOwnPropertyDescriptor(proto, "value")?.set;
  setter?.call(el, value);
  el.dispatchEvent(new Event("input", { bubbles: true }));
  el.dispatchEvent(new Event("change", { bubbles: true }));
}

describe("CTO Inline PR Diff Review & Full-Stack Epics UI", () => {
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

  it("keeps CodeViewerPane read-only views intact while supporting opt-in Review PR mode", async () => {
    const onAddComment = vi.fn();
    const onToggleHunk = vi.fn();

    await act(async () => {
      root.render(
        <CodeViewerPane
          artifact={null}
          loading={false}
          activeFile={{
            path: "src/app.py",
            name: "app.py",
            directory: "src",
            content: "def calc(x):\n    return x * 2\n",
            language: "python",
            sizeBytes: 31,
            lineCount: 2,
          }}
          originalFileContent={"def calc(x):\n    return x + 1\n"}
          workspaceDiffText={"--- a/src/app.py\n+++ b/src/app.py\n@@ -1,2 +1,2 @@\n-    return x + 1\n+    return x * 2"}
          enableReviewMode
          defaultSpecialistId="AGENT-12-PYTHON"
          hunkDecisions={{}}
          onToggleHunkDecision={onToggleHunk}
          reviewComments={[]}
          onAddReviewComment={onAddComment}
          onRemoveReviewComment={vi.fn()}
        />,
      );
    });

    const findBtn = (txt: string) =>
      Array.from(container.querySelectorAll("button")).find((b) =>
        b.textContent?.includes(txt),
      );

    expect(findBtn("Code")).toBeDefined();
    expect(findBtn("Diff")).toBeDefined();
    expect(findBtn("Patch")).toBeDefined();
    expect(findBtn("Review PR")).toBeDefined();

    await act(async () => {
      findBtn("Review PR")?.click();
    });
    expect(container.querySelector('[data-testid="cto-diff-review-pane"]')).not.toBeNull();
  });

  it("supports unified/split layout, hunk revert toggle, line-range selection, and @specialist comments", async () => {
    const comments: InlineCommentDraft[] = [
      {
        comment_id: "cmt-1",
        file_path: "src/service.py",
        start_line: 2,
        end_line: 3,
        side: "new",
        mention_agent_id: "AGENT-05-SECURITY",
        severity: "must_fix",
        instruction: "Validate input bounds.",
        dom_context: {
          selector: "#submit-btn",
          tag_name: "button",
          computed_styles: { color: "rgb(0,0,0)" },
        },
      },
    ];
    const onToggleHunk = vi.fn();
    const onAddComment = vi.fn();
    const onRemoveComment = vi.fn();

    await act(async () => {
      root.render(
        <CtoDiffReviewPane
          filePath="src/service.py"
          beforeText={"a = 1\nb = 2\nc = 3"}
          afterText={"a = 1\nb = 20\nc = 30"}
          defaultSpecialistId="AGENT-12-PYTHON"
          hunkDecisions={{}}
          onToggleHunkDecision={onToggleHunk}
          comments={comments}
          onAddComment={onAddComment}
          onRemoveComment={onRemoveComment}
        />,
      );
    });

    expect(container.textContent).toContain("@AGENT-05-SECURITY");
    expect(container.textContent).toContain("#submit-btn");

    // Toggle hunk revert
    const findBtn = (txt: string) =>
      Array.from(container.querySelectorAll("button")).find((b) =>
        b.textContent?.includes(txt),
      );
    await act(async () => {
      findBtn("Revert Hunk")?.click();
    });
    expect(onToggleHunk).toHaveBeenCalledWith("hunk-1", "revert");

    // Switch to Side-by-Side split layout
    await act(async () => {
      findBtn("Side-by-Side")?.click();
    });
    expect(container.querySelectorAll(".cto-split-cell").length).toBeGreaterThan(0);

    // Click line button then Shift+click another line to select a range and submit comment
    const lineBtns = Array.from(container.querySelectorAll(".cto-line-btn")) as HTMLButtonElement[];
    await act(async () => {
      lineBtns[0]?.dispatchEvent(new MouseEvent("click", { bubbles: true, shiftKey: false }));
    });
    await act(async () => {
      lineBtns[lineBtns.length - 1]?.dispatchEvent(
        new MouseEvent("click", { bubbles: true, shiftKey: true }),
      );
    });

    const textarea = container.querySelector("textarea.cto-comment-textarea") as HTMLTextAreaElement;
    expect(textarea).not.toBeNull();
    await act(async () => {
      setNativeValue(textarea, "Add parameterized SQL guard here");
    });

    const stageBtn = findBtn("Stage Comment");
    await act(async () => {
      stageBtn?.click();
    });
    expect(onAddComment).toHaveBeenCalledTimes(1);
    expect(onAddComment.mock.calls[0]?.[0]?.instruction).toBe("Add parameterized SQL guard here");

    // Remove existing comment
    const removeBtn = container.querySelector(
      'button[aria-label="Remove comment cmt-1"]',
    ) as HTMLButtonElement;
    await act(async () => {
      removeBtn.click();
    });
    expect(onRemoveComment).toHaveBeenCalledWith("cmt-1");
  });

  it("renders ReviewBatchBar states and ComparisonReplayPane selector-drift warning", async () => {
    const onApply = vi.fn();
    const onClear = vi.fn();

    await act(async () => {
      root.render(
        <div>
          <ReviewBatchBar
            commentCount={0}
            revertCount={0}
            applying={false}
            error={null}
            lastSummary={null}
            onApply={onApply}
            onClear={onClear}
          />
        </div>,
      );
    });
    expect(container.querySelector('[data-testid="cto-review-batch-bar"]')).toBeNull();

    await act(async () => {
      root.render(
        <div>
          <ReviewBatchBar
            commentCount={2}
            revertCount={1}
            applying={false}
            error="Revision conflict"
            lastSummary="Updated 1 file"
            onApply={onApply}
            onClear={onClear}
          />
          <ComparisonReplayPane
            mission={
              {
                mission_id: "m-replay-1",
                state: "COMPLETE",
                created_at: "2026-12-28T00:00:00Z",
                metadata: {
                  workflow_replay: {
                    status: "needs_remap_confirmation",
                    passed: false,
                    backend_mode: "fixture",
                    fixture_identity: "sandbox-browser:1",
                    remap_issues: [{ step_index: 0, kind: "missing_control" }],
                  },
                },
              } as unknown as MissionRecord
            }
          />
        </div>,
      );
    });

    expect(container.textContent).toContain("2 comment(s) · 1 hunk revert(s)");
    expect(container.textContent).toContain("Revision conflict");
    expect(container.textContent).toContain("Selector drift detected on 1 control(s)");

    const buttons = Array.from(container.querySelectorAll("button"));
    await act(async () => {
      buttons.find((b) => b.textContent?.includes("Discard Draft"))?.click();
      buttons.find((b) => b.textContent?.includes("Apply Review Revisions"))?.click();
    });
    expect(onClear).toHaveBeenCalledTimes(1);
    expect(onApply).toHaveBeenCalledTimes(1);
  });

  it("renders ProjectEpicsTab and drives create, approve-rfc, prototype sign-off, and integration verify", async () => {
    const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
      if (url.endsWith("/epics") && (!init?.method || init.method === "GET")) {
        return new Response(
          JSON.stringify([
            {
              epic_id: "EPIC-1001",
              project_id: "proj-1",
              title: "Inventory Portal",
              state: "AWAITING_RFC_APPROVAL",
              contract_digest: "abcd1234ef567890",
              enable_designer_prototype: true,
              components: [
                {
                  component_id: "backend_api",
                  title: "Backend API",
                  target_language: "python",
                  subpath: "services/api",
                  reserved_usd: 4.5,
                  child_mission_id: "m-child-1",
                  status: "SPAWNED",
                  unit_passed: true,
                },
              ],
            },
            {
              epic_id: "EPIC-1002",
              project_id: "proj-1",
              title: "Design Gate Epic",
              state: "AWAITING_PROTOTYPE_SIGNOFF",
              contract_digest: "1122334455667788",
              enable_designer_prototype: true,
              prototype: {
                views: [{ view_id: "view-home", title: "Home", approval_status: "pending" }],
              },
              components: [],
            },
            {
              epic_id: "EPIC-1003",
              project_id: "proj-1",
              title: "Active E2E Epic",
              state: "IN_PROGRESS",
              contract_digest: "9988776655443322",
              enable_designer_prototype: false,
              components: [],
            },
          ]),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      return new Response(JSON.stringify({ ok: true }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });
    vi.stubGlobal("fetch", fetchMock);

    await act(async () => {
      root.render(<ProjectEpicsTab projectId="proj-1" />);
    });

    expect(container.textContent).toContain("Inventory Portal");
    expect(container.textContent).toContain("services/api");

    const inputs = container.querySelectorAll("input[type='text']");
    const textarea = container.querySelector("textarea") as HTMLTextAreaElement;
    await act(async () => {
      setNativeValue(inputs[0] as HTMLInputElement, "Billing Epic");
      setNativeValue(textarea, "Create invoices REST API and dashboard");
    });

    const findBtn = (txt: string) =>
      Array.from(container.querySelectorAll("button")).find((b) =>
        b.textContent?.includes(txt),
      );

    await act(async () => {
      findBtn("Draft Architect RFC")?.click();
    });
    await act(async () => {
      findBtn("Approve View")?.click();
    });
    await act(async () => {
      findBtn("Freeze Contract")?.click();
    });
    await act(async () => {
      findBtn("AGENT-10-TESTER")?.click();
    });

    const calledUrls = fetchMock.mock.calls.map((c) => String(c[0]));
    expect(calledUrls.some((u) => u.endsWith("/v1/projects/proj-1/epics"))).toBe(true);
    expect(calledUrls.some((u) => u.includes("/prototype/review"))).toBe(true);
    expect(calledUrls.some((u) => u.includes("/approve-rfc"))).toBe(true);
    expect(calledUrls.some((u) => u.includes("/verify-integration"))).toBe(true);
  });
});

import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { MergeQueuePanel } from "./MergeQueuePanel";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

async function flush(): Promise<void> {
  await act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 0));
  });
}

describe("MergeQueuePanel 409 surfacing, loading state, and AbortController", () => {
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

  it("shows actionable MERGE_QUEUE_ENABLED banner and disables actions on HTTP 409", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          detail: "Merge Queue is disabled (set MERGE_QUEUE_ENABLED=true to activate).",
        }),
        { status: 409, headers: { "Content-Type": "application/json" } },
      ),
    );

    await act(async () => {
      root.render(<MergeQueuePanel projectId="proj-1" />);
    });
    await flush();

    expect(container.textContent).toContain("Merge Queue disabled");
    expect(container.textContent).toContain("MERGE_QUEUE_ENABLED=true");
    const processBtn = Array.from(container.querySelectorAll("button")).find((b) =>
      b.textContent?.includes("Run Rebase"),
    );
    expect(processBtn?.disabled).toBe(true);
  });

  it("surfaces non-409 load errors instead of showing an empty queue", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(JSON.stringify({ detail: "Upstream timeout" }), {
        status: 504,
        headers: { "Content-Type": "application/json" },
      }),
    );

    await act(async () => {
      root.render(<MergeQueuePanel projectId="proj-1" />);
    });
    await flush();

    expect(container.textContent).toContain("Merge Queue error");
    expect(container.textContent).toContain("Upstream timeout");
  });

  it("shows loading indicator and aborts in-flight fetch on unmount", async () => {
    let capturedSignal: AbortSignal | undefined;
    let resolveFetch!: (res: Response) => void;
    vi.spyOn(globalThis, "fetch").mockImplementationOnce((_input, init) => {
      capturedSignal = init?.signal ?? undefined;
      return new Promise<Response>((resolve) => {
        resolveFetch = resolve;
      });
    });

    await act(async () => {
      root.render(<MergeQueuePanel projectId="proj-1" />);
    });
    expect(container.querySelector('[role="status"]')?.textContent).toContain("Loading merge queue");

    await act(async () => {
      root.unmount();
    });
    expect(capturedSignal?.aborted).toBe(true);
    resolveFetch(new Response(JSON.stringify([]), { status: 200 }));
    root = createRoot(container);
  });

  it("transitions to disabled state when process-next returns HTTP 409", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      if (String(input).endsWith("/process-next") && init?.method === "POST") {
        return new Response(
          JSON.stringify({
            detail: "Merge Queue is disabled (set MERGE_QUEUE_ENABLED=true to activate).",
          }),
          { status: 409, headers: { "Content-Type": "application/json" } },
        );
      }
      return new Response(
        JSON.stringify([
          {
            queue_id: "mq-1",
            project_id: "proj-1",
            mission_id: "m-1",
            source_branch: "mission/1",
            source_commit: "abc123456789",
            target_branch: "factory/main",
            status: "queued",
            position: 1,
          },
        ]),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    });

    await act(async () => {
      root.render(<MergeQueuePanel projectId="proj-1" />);
    });
    await flush();

    const processBtn = Array.from(container.querySelectorAll("button")).find((b) =>
      b.textContent?.includes("Run Rebase"),
    );
    expect(processBtn?.disabled).toBe(false);

    await act(async () => {
      processBtn?.click();
    });
    await flush();

    expect(container.textContent).toContain("MERGE_QUEUE_ENABLED=true");
    expect(processBtn?.disabled).toBe(true);
  });

  async function renderAndProcess(result: Response): Promise<HTMLButtonElement | undefined> {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      if (String(input).endsWith("/process-next") && init?.method === "POST") return result;
      return new Response(
        JSON.stringify([
          {
            queue_id: "mq-1",
            project_id: "proj-1",
            mission_id: "m-1",
            source_branch: "mission/1",
            source_commit: "abc123456789",
            target_branch: "factory/main",
            status: "queued",
            position: 1,
          },
          {
            queue_id: "mq-0",
            project_id: "proj-1",
            mission_id: "m-0",
            source_branch: "mission/0",
            source_commit: "def123456789",
            target_branch: "factory/main",
            status: "gate_failed",
            position: 0,
            gate_report: { failure_gate: "runtime_qc", detail: "2 tests failed" },
          },
        ]),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    });
    await act(async () => {
      root.render(<MergeQueuePanel projectId="proj-1" />);
    });
    await flush();
    const button = Array.from(container.querySelectorAll("button")).find((b) =>
      b.textContent?.includes("Run Rebase"),
    );
    await act(async () => {
      button?.click();
    });
    await flush();
    return button;
  }

  it("keeps the queue usable when a 409 is only a conflict", async () => {
    const button = await renderAndProcess(
      new Response(JSON.stringify({ detail: "Item is already being merged" }), {
        status: 409,
        headers: { "Content-Type": "application/json" },
      }),
    );
    expect(container.textContent).toContain("Item is already being merged");
    expect(container.textContent).not.toContain("Merge Queue disabled");
    expect(button?.disabled).toBe(false);
  });

  it("shows a failed merge as a failure, with the reason", async () => {
    await renderAndProcess(
      new Response(JSON.stringify({ processed: true, status: "gate_failed" }), { status: 200 }),
    );
    expect(container.textContent).toContain("Not merged: a check failed.");
    expect(container.textContent).toContain("2 tests failed");
  });
});

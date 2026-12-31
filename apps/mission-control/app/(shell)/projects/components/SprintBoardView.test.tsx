import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { SprintBoardView } from "./SprintBoardView";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

async function flush(): Promise<void> {
  await act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 0));
  });
}

describe("SprintBoardView 409 surfacing, loading state, and AbortController", () => {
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

  it("shows actionable SPRINT_BOARD_ENABLED banner and disables planning button on HTTP 409", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          detail: "Sprint Board is disabled (set SPRINT_BOARD_ENABLED=true to activate).",
        }),
        { status: 409, headers: { "Content-Type": "application/json" } },
      ),
    );

    await act(async () => {
      root.render(<SprintBoardView projectId="proj-1" />);
    });
    await flush();

    expect(container.textContent).toContain("Sprint Board disabled");
    expect(container.textContent).toContain("SPRINT_BOARD_ENABLED=true");
    const planBtn = Array.from(container.querySelectorAll("button")).find((b) =>
      b.textContent?.includes("Plan Multi-Mission Sprint"),
    );
    expect(planBtn?.disabled).toBe(true);
  });

  it("shows non-409 load error and does not mask it as empty state", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(JSON.stringify({ detail: "Database unreachable" }), {
        status: 503,
        headers: { "Content-Type": "application/json" },
      }),
    );

    await act(async () => {
      root.render(<SprintBoardView projectId="proj-1" />);
    });
    await flush();

    expect(container.textContent).toContain("Sprint Board error");
    expect(container.textContent).toContain("Database unreachable");
  });

  it("shows loading indicator, avoids refetching sprint list on sprint switch, and aborts on unmount", async () => {
    let listFetchCount = 0;
    const signals: AbortSignal[] = [];

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (init?.signal) {
        signals.push(init.signal);
      }
      if (url.endsWith("/sprints")) {
        listFetchCount += 1;
        return new Response(
          JSON.stringify([
            {
              sprint_id: "spr-1",
              project_id: "proj-1",
              title: "Sprint One",
              status: "active",
              integration_branch: "factory/spr-1",
            },
            {
              sprint_id: "spr-2",
              project_id: "proj-1",
              title: "Sprint Two",
              status: "sow_quoted",
              integration_branch: "factory/spr-2",
            },
          ]),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      return new Response(
        JSON.stringify({
          sprint: {
            sprint_id: url.endsWith("spr-2") ? "spr-2" : "spr-1",
            project_id: "proj-1",
            title: url.endsWith("spr-2") ? "Sprint Two" : "Sprint One",
            status: url.endsWith("spr-2") ? "sow_quoted" : "active",
            integration_branch: url.endsWith("spr-2") ? "factory/spr-2" : "factory/spr-1",
          },
          items: [],
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    });

    await act(async () => {
      root.render(<SprintBoardView projectId="proj-1" />);
    });
    await flush();

    expect(listFetchCount).toBe(1);
    const sprintSelect = container.querySelector(
      'select[aria-label="Select active sprint"]',
    ) as HTMLSelectElement;
    expect(sprintSelect).not.toBeNull();

    await act(async () => {
      const setter = Object.getOwnPropertyDescriptor(
        window.HTMLSelectElement.prototype,
        "value",
      )?.set;
      setter?.call(sprintSelect, "spr-2");
      sprintSelect.dispatchEvent(new Event("change", { bubbles: true }));
    });
    await flush();

    expect(listFetchCount).toBe(1);
    expect(container.textContent).toContain("factory/spr-2");

    await act(async () => {
      root.unmount();
    });
    expect(signals.some((s) => s.aborted)).toBe(true);
    // Recreate root for afterEach cleanup
    root = createRoot(container);
  });

  it("shows loading status while initial fetch is pending", async () => {
    let resolveFetch!: (res: Response) => void;
    vi.spyOn(globalThis, "fetch").mockReturnValueOnce(
      new Promise<Response>((resolve) => {
        resolveFetch = resolve;
      }),
    );

    await act(async () => {
      root.render(<SprintBoardView projectId="proj-1" />);
    });
    expect(container.querySelector('[role="status"]')?.textContent).toContain("Loading sprints");

    await act(async () => {
      resolveFetch(
        new Response(JSON.stringify([]), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      );
    });
    await flush();
    expect(container.querySelector('[role="status"]')).toBeNull();
  });

  it("disables controls when approve-sow returns HTTP 409", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.endsWith("/sprints") && !init?.method) {
        return new Response(
          JSON.stringify([
            {
              sprint_id: "spr-1",
              project_id: "proj-1",
              title: "Sprint One",
              status: "sow_quoted",
              integration_branch: "factory/spr-1",
            },
          ]),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.endsWith("/sprints/spr-1")) {
        return new Response(
          JSON.stringify({
            sprint: {
              sprint_id: "spr-1",
              project_id: "proj-1",
              title: "Sprint One",
              status: "sow_quoted",
              integration_branch: "factory/spr-1",
            },
            items: [],
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      return new Response(
        JSON.stringify({ detail: "Sprint Board is disabled" }),
        { status: 409, headers: { "Content-Type": "application/json" } },
      );
    });

    await act(async () => {
      root.render(<SprintBoardView projectId="proj-1" />);
    });
    await flush();

    const approveBtn = Array.from(container.querySelectorAll("button")).find((b) =>
      b.textContent?.includes("Approve Sprint SOW"),
    );
    await act(async () => {
      approveBtn?.click();
    });
    await flush();

    expect(container.textContent).toContain("SPRINT_BOARD_ENABLED=true");
    expect(approveBtn?.disabled).toBe(true);
  });
});

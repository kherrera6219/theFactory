import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const fetchJsonMock = vi.fn();

vi.mock("../../../lib/api-client", () => {
  class MockApiError extends Error {
    statusCode: number;
    constructor(message: string, statusCode: number) {
      super(message);
      this.statusCode = statusCode;
    }
  }
  return {
    ApiError: MockApiError,
    fetchJson: (...args: unknown[]) => fetchJsonMock(...args),
    missionApiUrl: (p: string) => `/api/gateway${p}`,
  };
});

import { ApiError } from "../../../lib/api-client";
import { ProjectEpicsTab } from "./ProjectEpicsTab";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

async function flush(): Promise<void> {
  await act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 0));
  });
}

describe("ProjectEpicsTab lifecycle flag, loading state, and 409 form disabling", () => {
  let container: HTMLDivElement;
  let root: Root;

  beforeEach(() => {
    fetchJsonMock.mockReset();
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

  it("shows loading state while fetching epics", async () => {
    let resolveFetch!: (rows: unknown[]) => void;
    fetchJsonMock.mockReturnValueOnce(
      new Promise<unknown[]>((resolve) => {
        resolveFetch = resolve;
      }),
    );

    await act(async () => {
      root.render(<ProjectEpicsTab projectId="proj-1" />);
    });
    expect(container.querySelector('[role="status"]')?.textContent).toContain("Loading epics");

    await act(async () => {
      resolveFetch([]);
    });
    await flush();
    expect(container.querySelector('[role="status"]')).toBeNull();
  });

  it("disables the entire creation form when HTTP 409 MULTI_DEPARTMENT_EPICS_ENABLED is returned", async () => {
    fetchJsonMock.mockRejectedValueOnce(
      new ApiError(
        "Multi-Department Contract Epics are disabled. Set MULTI_DEPARTMENT_EPICS_ENABLED=true to opt in.",
        409,
      ),
    );

    await act(async () => {
      root.render(<ProjectEpicsTab projectId="proj-1" />);
    });
    await flush();

    expect(container.textContent).toContain("MULTI_DEPARTMENT_EPICS_ENABLED=true");
    const inputs = Array.from(
      container.querySelectorAll<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>("input, select, textarea"),
    );
    expect(inputs.length).toBeGreaterThanOrEqual(4);
    for (const el of inputs) {
      expect(el.disabled).toBe(true);
    }
    const submitBtn = container.querySelector<HTMLButtonElement>('button[type="submit"]');
    expect(submitBtn?.disabled).toBe(true);
  });

  it("passes start_lifecycle: true on both approve-rfc and prototype/review calls", async () => {
    const sampleEpics = [
      {
        epic_id: "epic-rfc",
        project_id: "proj-1",
        title: "Inventory API",
        state: "AWAITING_RFC_APPROVAL",
        contract_digest: "1234567890abcdef",
        enable_designer_prototype: false,
        budget_cap_usd: 5,
        contract: {
          api_endpoints: [{ method: "POST", path: "/items", summary: "Add an item" }],
          sql_migrations: [{ version: "001_items", up_sql: "CREATE TABLE items (id int);" }],
        },
        components: [
          {
            component_id: "api-backend",
            title: "Backend",
            target_language: "python",
            subpath: "backend",
            reserved_usd: 0.45,
            child_mission_id: null,
            status: "pending",
            unit_passed: false,
          },
        ],
      },
      {
        epic_id: "epic-proto",
        project_id: "proj-1",
        title: "Dashboard UI",
        state: "AWAITING_PROTOTYPE_SIGNOFF",
        contract_digest: "abcdef1234567890",
        enable_designer_prototype: true,
        prototype: {
          views: [
            {
              view_id: "view-home",
              title: "Home View",
              approval_status: "pending",
              states: { empty: { summary: "Shows a prompt to add stock" } },
            },
          ],
        },
        components: [],
      },
    ];

    fetchJsonMock
      .mockResolvedValueOnce(sampleEpics)
      .mockResolvedValueOnce({ ok: true })
      .mockResolvedValueOnce(sampleEpics)
      .mockResolvedValueOnce({ ok: true })
      .mockResolvedValueOnce(sampleEpics)
      .mockResolvedValueOnce({ ok: true })
      .mockResolvedValueOnce(sampleEpics);

    await act(async () => {
      root.render(<ProjectEpicsTab projectId="proj-1" />);
    });
    await flush();

    // The operator can read what they are approving.
    const review = container.querySelector('[data-testid="epic-contract-review"]');
    expect(review?.textContent).toContain("POST /items");
    expect(review?.textContent).toContain("CREATE TABLE items");
    expect(review?.textContent).toContain("$0.45");
    expect(review?.textContent).toContain("$5.00");
    expect(container.textContent).toContain("Shows a prompt to add stock");

    const approveRfcBtn = Array.from(container.querySelectorAll("button")).find((b) =>
      b.textContent?.includes("Freeze Contract"),
    );
    expect(approveRfcBtn).toBeDefined();
    await act(async () => {
      approveRfcBtn?.click();
    });
    await flush();

    const rfcCall = fetchJsonMock.mock.calls.find((c) => String(c[0]).includes("/approve-rfc"));
    expect(rfcCall).toBeDefined();
    expect(JSON.parse(String(rfcCall?.[1]?.body))).toMatchObject({
      spawn_children: true,
      start_lifecycle: true,
    });

    const approveViewBtn = Array.from(container.querySelectorAll("button")).find(
      (b) => b.textContent === "Approve View",
    );
    expect(approveViewBtn).toBeDefined();
    await act(async () => {
      approveViewBtn?.click();
    });
    await flush();

    const protoCall = fetchJsonMock.mock.calls.find((c) =>
      String(c[0]).includes("/prototype/review"),
    );
    expect(protoCall).toBeDefined();
    expect(JSON.parse(String(protoCall?.[1]?.body))).toMatchObject({
      view_id: "view-home",
      decision: "approved",
      spawn_children: true,
      start_lifecycle: true,
    });

    const rejectBtn = Array.from(container.querySelectorAll("button")).find(
      (b) => b.textContent === "Reject View",
    );
    await act(async () => {
      rejectBtn?.click();
    });
    await flush();
    const decisions = fetchJsonMock.mock.calls
      .filter((c) => String(c[0]).includes("/prototype/review"))
      .map((c) => JSON.parse(String(c[1]?.body)).decision);
    expect(decisions).toEqual(["approved", "rejected"]);
  });
});

import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const fetchJsonMock = vi.fn();
const listOperationsProjectsMock = vi.fn();

vi.mock("../../lib/api-client", () => {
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
    listOperationsProjects: (...args: unknown[]) => listOperationsProjectsMock(...args),
    missionApiUrl: (p: string) => `/api/gateway${p}`,
  };
});

import { ApiError } from "../../lib/api-client";
import { NightShiftConsolePane } from "./NightShiftConsolePane";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

async function flush(): Promise<void> {
  await act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 0));
  });
}

function setValue(el: HTMLInputElement | HTMLSelectElement, value: string): void {
  const proto =
    el instanceof HTMLSelectElement
      ? window.HTMLSelectElement.prototype
      : window.HTMLInputElement.prototype;
  const setter = Object.getOwnPropertyDescriptor(proto, "value")?.set;
  setter?.call(el, value);
  el.dispatchEvent(new Event(el instanceof HTMLSelectElement ? "change" : "input", { bubbles: true }));
}

const SAMPLE_POLICY = {
  project_id: "acme-billing",
  enabled: false,
  manual_path_verified: true,
  cron_expr: "0 2 * * *",
  timezone: "UTC",
  nightly_cap_usd: 0.75,
  weekly_cap_usd: 3.5,
  routing_mode: "tier4_economy" as const,
  ollama_model: null,
  enabled_jobs: ["cve_dep_hygiene", "security_license_scan"],
  pause_when_active_missions: true,
  emergency_stopped: false,
  last_run_at: null,
  next_run_at: null,
};

describe("NightShiftConsolePane", () => {
  let container: HTMLDivElement;
  let root: Root;

  beforeEach(() => {
    fetchJsonMock.mockReset();
    listOperationsProjectsMock.mockReset();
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

  it("loads project policy, saves updated CFO caps/routing/ollama model, and triggers a dry run", async () => {
    listOperationsProjectsMock.mockResolvedValueOnce([
      { project_id: "acme-billing", project_name: "Acme Billing" },
    ]);
    fetchJsonMock
      .mockResolvedValueOnce(SAMPLE_POLICY)
      .mockResolvedValueOnce({
        ...SAMPLE_POLICY,
        enabled: true,
        nightly_cap_usd: 1.25,
        weekly_cap_usd: 5.0,
        routing_mode: "local_ollama",
        ollama_model: "qwen2.5-coder:14b",
      })
      .mockResolvedValueOnce({
        executed: true,
        read_only: true,
        run: { run_id: "nsr-1", status: "completed", spent_usd: 0.0 },
        proposals: [{ proposal_id: "nsp-1", title: "Bump pkg" }],
      });

    await act(async () => {
      root.render(<NightShiftConsolePane />);
    });
    await flush();

    expect(fetchJsonMock).toHaveBeenCalledWith(
      "/api/gateway/v1/projects/acme-billing/nightshift-policy",
      expect.anything(),
    );

    const nightlyInput = container.querySelector('input[type="number"]') as HTMLInputElement;
    const weeklyInput = container.querySelectorAll('input[type="number"]')[1] as HTMLInputElement;
    const routingSelect = container.querySelectorAll("select")[1] as HTMLSelectElement;
    await act(async () => {
      setValue(nightlyInput, "1.25");
      setValue(weeklyInput, "5.00");
      setValue(routingSelect, "local_ollama");
    });

    const ollamaInput = container.querySelector(
      'input[placeholder*="qwen"]',
    ) as HTMLInputElement;
    expect(ollamaInput).not.toBeNull();
    await act(async () => {
      setValue(ollamaInput, "qwen2.5-coder:14b");
    });

    const saveBtn = Array.from(container.querySelectorAll("button")).find(
      (b) => b.textContent === "Save Policy",
    );
    await act(async () => {
      saveBtn?.click();
    });
    await flush();

    const putCall = fetchJsonMock.mock.calls.find((c) => c[1]?.method === "PUT");
    expect(putCall).toBeDefined();
    expect(JSON.parse(String(putCall?.[1]?.body))).toMatchObject({
      nightly_cap_usd: 1.25,
      weekly_cap_usd: 5,
      routing_mode: "local_ollama",
      ollama_model: "qwen2.5-coder:14b",
    });
    expect(container.textContent).toContain("Saved Night Shift policy for acme-billing");

    const dryRunBtn = Array.from(container.querySelectorAll("button")).find(
      (b) => b.textContent === "Trigger Dry Run",
    );
    await act(async () => {
      dryRunBtn?.click();
    });
    await flush();

    expect(fetchJsonMock).toHaveBeenCalledWith(
      "/api/gateway/v1/projects/acme-billing/nightshift/trigger-dry-run",
      expect.objectContaining({ method: "POST" }),
    );
    expect(container.textContent).toContain("1 proposal(s)");
  });

  it("shows explicit disabled-flag notice and disables controls on HTTP 409", async () => {
    listOperationsProjectsMock.mockResolvedValueOnce([]);
    fetchJsonMock.mockRejectedValueOnce(
      new ApiError("Night Shift Scheduler is disabled (NIGHTSHIFT_SCHEDULER_ENABLED=false).", 409),
    );

    await act(async () => {
      root.render(<NightShiftConsolePane initialProjectId="proj-1" />);
    });
    await flush();

    expect(container.textContent).toContain("NIGHTSHIFT_SCHEDULER_ENABLED=true");
    const saveBtn = Array.from(container.querySelectorAll("button")).find(
      (b) => b.textContent === "Save Policy",
    );
    const dryRunBtn = Array.from(container.querySelectorAll("button")).find(
      (b) => b.textContent === "Trigger Dry Run",
    );
    expect(saveBtn?.disabled).toBe(true);
    expect(dryRunBtn?.disabled).toBe(true);
  });

  it("supports emergency stop button and skipped dry-run status", async () => {
    listOperationsProjectsMock.mockResolvedValueOnce([]);
    fetchJsonMock
      .mockResolvedValueOnce(SAMPLE_POLICY)
      .mockResolvedValueOnce({
        executed: false,
        reason: "no_accepted_workspace",
      })
      .mockResolvedValueOnce({
        ...SAMPLE_POLICY,
        emergency_stopped: true,
      });

    await act(async () => {
      root.render(<NightShiftConsolePane initialProjectId="acme-billing" />);
    });
    await flush();

    const dryRunBtn = Array.from(container.querySelectorAll("button")).find(
      (b) => b.textContent === "Trigger Dry Run",
    );
    await act(async () => {
      dryRunBtn?.click();
    });
    await flush();
    expect(container.textContent).toContain("no_accepted_workspace");

    const stopBtn = Array.from(container.querySelectorAll("button")).find(
      (b) => b.textContent === "Emergency Stop Now",
    );
    await act(async () => {
      stopBtn?.click();
    });
    await flush();
    expect(container.textContent).toContain("Emergency stop activated");
  });

  it("validates spend caps and surfaces network errors", async () => {
    listOperationsProjectsMock.mockRejectedValueOnce(new Error("offline"));
    fetchJsonMock.mockResolvedValueOnce({
      ...SAMPLE_POLICY,
      manual_path_verified: false,
    });

    await act(async () => {
      root.render(<NightShiftConsolePane initialProjectId="acme-billing" />);
    });
    await flush();

    expect(container.textContent).toContain("At least one accepted project version");
    const nightlyInput = container.querySelector('input[type="number"]') as HTMLInputElement;
    await act(async () => {
      setValue(nightlyInput, "999");
    });
    const saveBtn = Array.from(container.querySelectorAll("button")).find(
      (b) => b.textContent === "Save Policy",
    );
    await act(async () => {
      saveBtn?.click();
    });
    await flush();
    expect(container.textContent).toContain("between $0.00 and $500.00");
  });
});

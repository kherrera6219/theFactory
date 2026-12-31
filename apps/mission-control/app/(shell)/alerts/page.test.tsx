import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const replaceMock = vi.fn();
let currentTab: string | null = null;

vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace: replaceMock }),
  usePathname: () => "/alerts",
  useSearchParams: () => {
    const p = new URLSearchParams();
    if (currentTab) p.set("tab", currentTab);
    return p;
  },
}));

vi.mock("../../lib/api-client", () => ({
  listOperationsAlerts: vi.fn(async () => []),
  updateAlertState: vi.fn(async () => ({ alert_id: "a1", state: "resolved" })),
  listOperationsProjects: vi.fn(async () => []),
  fetchJson: vi.fn(async () => ({
    generated_at: "2026-12-28T08:00:00Z",
    digest: {
      scheduler_enabled: false,
      enabled_projects_count: 0,
      pending_proposals_count: 0,
      high_critical_pending_count: 0,
      approved_missions_count: 0,
      spent_24h_usd: 0,
      spent_7d_usd: 0,
      total_nightly_cap_usd: 0,
      total_weekly_cap_usd: 0,
      budget_capped_runs_24h: 0,
    },
    proposals: [],
  })),
  missionApiUrl: (p: string) => `/api/gateway${p}`,
  ApiError: class extends Error {
    statusCode: number;
    constructor(msg: string, code: number) {
      super(msg);
      this.statusCode = code;
    }
  },
}));

import { LocaleProvider } from "../../components/locale-provider";
import AlertsPage from "./page";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

async function flush(): Promise<void> {
  await act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 0));
  });
}

describe("AlertsPage tabs and URL query sync", () => {
  let container: HTMLDivElement;
  let root: Root;

  beforeEach(() => {
    replaceMock.mockReset();
    currentTab = null;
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

  it("syncs activeTab to ?tab= query param and mounts NightShiftConsolePane", async () => {
    await act(async () => {
      root.render(
        <LocaleProvider>
          <AlertsPage />
        </LocaleProvider>,
      );
    });
    await flush();

    const nightShiftTab = Array.from(container.querySelectorAll('[role="tab"]')).find(
      (b) => b.textContent?.includes("Night Shift Console"),
    ) as HTMLButtonElement;
    expect(nightShiftTab).toBeDefined();

    await act(async () => {
      nightShiftTab.click();
    });
    expect(replaceMock).toHaveBeenCalledWith("/alerts?tab=nightshift", { scroll: false });

    currentTab = "nightshift";
    await act(async () => {
      root.render(
        <LocaleProvider>
          <AlertsPage />
        </LocaleProvider>,
      );
    });
    await flush();
    expect(container.textContent).toContain("Night Shift Scheduler & CFO Policy");
  });
});

import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const fetchJsonMock = vi.fn();

vi.mock("../../lib/api-client", () => ({
  fetchJson: (...args: unknown[]) => fetchJsonMock(...args),
  missionApiUrl: (p: string) => `/api/gateway${p}`,
}));

import { DialogProvider } from "../../components/dialog-provider";
import { LocaleProvider } from "../../components/locale-provider";
import { DecisionInboxPanel } from "./DecisionInboxPanel";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

async function flush(): Promise<void> {
  await act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 0));
  });
}

function setValue(el: HTMLInputElement | HTMLTextAreaElement, value: string): void {
  const proto =
    el instanceof HTMLTextAreaElement
      ? window.HTMLTextAreaElement.prototype
      : window.HTMLInputElement.prototype;
  const setter = Object.getOwnPropertyDescriptor(proto, "value")?.set;
  setter?.call(el, value);
  el.dispatchEvent(new Event("input", { bubbles: true }));
}

const SAMPLE_INBOX = {
  generated_at: "2026-12-28T08:00:00Z",
  digest: {
    scheduler_enabled: true,
    enabled_projects_count: 1,
    pending_proposals_count: 1,
    high_critical_pending_count: 1,
    approved_missions_count: 0,
    spent_24h_usd: 0.1,
    spent_7d_usd: 0.4,
    total_nightly_cap_usd: 0.5,
    total_weekly_cap_usd: 2.5,
    budget_capped_runs_24h: 0,
  },
  proposals: [
    {
      proposal_id: "nsp-42",
      run_id: "nsr-42",
      project_id: "proj-alpha",
      proposal_kind: "cve_dep_hygiene",
      severity: "high" as const,
      title: "Patch urllib3",
      summary: "CVE fix candidate.",
      agent_id: "AGENT-39-DEPABS",
      evidence: { cve: "CVE-2026-0001" },
      proposed_patch_text: "-urllib3==1.0\n+urllib3==2.0",
      estimated_fix_cost_usd: 0.4,
      run_spent_usd: 0.02,
      state: "pending_cto" as const,
      spawned_mission_id: null,
      created_at: "2026-12-28T07:00:00Z",
    },
  ],
};

describe("DecisionInboxPanel approval safety", () => {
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

  it("opens inline confirmation dialog, validates spend cap, submits without decided_by, and closes on Escape", async () => {
    const onCount = vi.fn();
    fetchJsonMock
      .mockResolvedValueOnce(SAMPLE_INBOX)
      .mockResolvedValueOnce({ spawned_mission_id: "mission-99" })
      .mockResolvedValueOnce({ ...SAMPLE_INBOX, proposals: [] });

    await act(async () => {
      root.render(
        <LocaleProvider>
          <DialogProvider>
            <DecisionInboxPanel onPendingCountChange={onCount} />
          </DialogProvider>
        </LocaleProvider>,
      );
    });
    await flush();

    expect(onCount).toHaveBeenCalledWith(1);
    const openBtn = Array.from(container.querySelectorAll("button")).find((b) =>
      b.textContent?.includes("Approve & Launch Fix"),
    );
    await act(async () => {
      openBtn?.click();
    });

    let dialog = container.querySelector('[role="dialog"]') as HTMLFormElement;
    expect(dialog).not.toBeNull();
    expect(dialog.textContent).toContain("Est. $0.40");

    // Escape closes without submitting
    await act(async () => {
      window.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
    });
    expect(container.querySelector('[role="dialog"]')).toBeNull();

    // Re-open, enter invalid cap, verify validation alert
    const reopenBtn = Array.from(container.querySelectorAll("button")).find((b) =>
      b.textContent?.includes("Approve & Launch Fix"),
    );
    await act(async () => {
      reopenBtn?.click();
    });
    dialog = container.querySelector('[role="dialog"]') as HTMLFormElement;
    const capInput = dialog.querySelector('input[type="number"]') as HTMLInputElement;
    const noteInput = dialog.querySelector("textarea") as HTMLTextAreaElement;
    await act(async () => {
      setValue(capInput, "0.01");
    });
    await act(async () => {
      dialog.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }));
    });
    expect(dialog.querySelector('[role="alert"]')?.textContent).toContain("between $0.05 and $250.00");

    // Valid submit omits decided_by
    await act(async () => {
      setValue(capInput, "1.50");
      setValue(noteInput, "Run tests first");
    });
    await act(async () => {
      dialog.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }));
    });
    await flush();

    const approveCall = fetchJsonMock.mock.calls.find((c) =>
      String(c[0]).includes("/proposals/nsp-42/approve"),
    );
    expect(approveCall).toBeDefined();
    expect(JSON.parse(String(approveCall?.[1]?.body))).toEqual({
      spend_cap_usd: 1.5,
      operator_note: "Run tests first",
    });
  });

  it("omits decided_by on dismiss and displays fetch errors", async () => {
    fetchJsonMock
      .mockResolvedValueOnce(SAMPLE_INBOX)
      .mockResolvedValueOnce({ proposal: { ...SAMPLE_INBOX.proposals[0], state: "dismissed" } })
      .mockRejectedValueOnce(new Error("Gateway down"));

    await act(async () => {
      root.render(
        <LocaleProvider>
          <DialogProvider>
            <DecisionInboxPanel />
          </DialogProvider>
        </LocaleProvider>,
      );
    });
    await flush();

    const dismissBtn = Array.from(container.querySelectorAll("button")).find(
      (b) => b.textContent === "Dismiss",
    );
    await act(async () => {
      dismissBtn?.click();
    });
    await flush();

    // Nothing is sent until the operator confirms.
    expect(fetchJsonMock.mock.calls.some((c) => String(c[0]).includes("/dismiss"))).toBe(false);
    const confirmBtn = Array.from(
      document.querySelectorAll('[role="dialog"] button, [role="alertdialog"] button'),
    ).find((b) => b.textContent === "Dismiss") as HTMLButtonElement | undefined;
    expect(confirmBtn).toBeDefined();
    await act(async () => {
      confirmBtn?.click();
    });
    await flush();

    const dismissCall = fetchJsonMock.mock.calls.find((c) =>
      String(c[0]).includes("/proposals/nsp-42/dismiss"),
    );
    expect(JSON.parse(String(dismissCall?.[1]?.body))).toEqual({ action: "dismissed" });
    expect(container.textContent).toContain("Gateway down");
  });
});

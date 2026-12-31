import { act, type ReactNode } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const fetchJsonMock = vi.fn();

vi.mock("../../lib/api-client", () => ({
  fetchJson: (...args: unknown[]) => fetchJsonMock(...args),
  missionApiUrl: (p: string) => `/api/gateway${p}`,
}));

import { DialogProvider } from "../../components/dialog-provider";
import { LocaleProvider } from "../../components/locale-provider";
import {
  NIGHTSHIFT_RUNTIME_MESSAGES,
  translateNightshift,
} from "../../lib/i18n-slices/nightshift-runtime";
import { isSystemMission, withoutSystemMissions } from "../../lib/mission-status";
import { DecisionInboxPanel } from "../alerts/DecisionInboxPanel";
import { RuntimeEnginePanel } from "../settings/components/RuntimeEnginePanel";
import { ExecutiveDecisionInboxCard } from "./ExecutiveDecisionInboxCard";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

async function flushMicrotasks(): Promise<void> {
  await act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 0));
  });
}

function setInputValue(el: HTMLInputElement | HTMLTextAreaElement, value: string): void {
  const proto =
    el instanceof HTMLTextAreaElement
      ? window.HTMLTextAreaElement.prototype
      : window.HTMLInputElement.prototype;
  const setter = Object.getOwnPropertyDescriptor(proto, "value")?.set;
  setter?.call(el, value);
  el.dispatchEvent(new Event("input", { bubbles: true }));
}

describe("Pillar 7 UI — i18n parity, system mission filtering, Decision Inbox & Runtime Selector", () => {
  let container: HTMLDivElement;
  let root: Root;

  beforeEach(() => {
    fetchJsonMock.mockReset();
    container = document.createElement("div");
    document.body.appendChild(container);
    root = createRoot(container);
    window.localStorage.clear();
  });

  afterEach(async () => {
    await act(async () => {
      root.unmount();
    });
    container.remove();
    window.localStorage.clear();
  });

  async function renderTree(node: ReactNode): Promise<void> {
    await act(async () => {
      root.render(
        <LocaleProvider>
          <DialogProvider>{node}</DialogProvider>
        </LocaleProvider>,
      );
    });
    await flushMicrotasks();
  }

  it("enforces 100% 4-locale key and placeholder parity across en/es/fr/ar", () => {
    const enKeys = Object.keys(NIGHTSHIFT_RUNTIME_MESSAGES.en).sort();
    for (const loc of ["es", "fr", "ar"] as const) {
      expect(Object.keys(NIGHTSHIFT_RUNTIME_MESSAGES[loc]).sort()).toEqual(enKeys);
      for (const key of enKeys) {
        const k = key as keyof typeof NIGHTSHIFT_RUNTIME_MESSAGES.en;
        const enPlaceholders = [...NIGHTSHIFT_RUNTIME_MESSAGES.en[k].matchAll(/\{[A-Za-z0-9_]+\}/g)]
          .map((m) => m[0])
          .sort();
        const locPlaceholders = [
          ...NIGHTSHIFT_RUNTIME_MESSAGES[loc][k].matchAll(/\{[A-Za-z0-9_]+\}/g),
        ]
          .map((m) => m[0])
          .sort();
        expect(locPlaceholders).toEqual(enPlaceholders);
      }
    }
    expect(
      translateNightshift("en", "inbox.cfoSpend", {
        spent24h: "0.12",
        capNightly: "0.50",
        spent7d: "0.48",
        capWeekly: "2.50",
      }),
    ).toContain("$0.12 / $0.50");
    expect(translateNightshift("ar", "inbox.title")).toBeTruthy();
    expect(translateNightshift(undefined, "inbox.title")).toBe(
      "Executive Decision Inbox (Night Shift)",
    );
  });

  it("excludes system-nightshift-* rows from user mission counts", () => {
    expect(isSystemMission("system-nightshift-nsr-123")).toBe(true);
    expect(isSystemMission("mission-user-1")).toBe(false);
    expect(
      withoutSystemMissions([
        { mission_id: "system-nightshift-nsr-123" },
        { mission_id: "mission-user-1" },
      ]),
    ).toEqual([{ mission_id: "mission-user-1" }]);
  });

  it("stays hidden on Launch Pad when Night Shift is dormant and empty", async () => {
    fetchJsonMock.mockResolvedValueOnce({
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
    });

    await renderTree(<ExecutiveDecisionInboxCard />);
    expect(fetchJsonMock).toHaveBeenCalledTimes(1);
    expect(container.textContent).toBe("");
  });

  it("requires inline confirmation with spend cap and omits hardcoded decided_by before launching a fix mission", async () => {
    const sampleInbox = {
      generated_at: "2026-12-28T08:00:00Z",
      digest: {
        scheduler_enabled: true,
        enabled_projects_count: 1,
        pending_proposals_count: 1,
        high_critical_pending_count: 1,
        approved_missions_count: 0,
        spent_24h_usd: 0.14,
        spent_7d_usd: 0.42,
        total_nightly_cap_usd: 0.5,
        total_weekly_cap_usd: 2.5,
        budget_capped_runs_24h: 1,
      },
      proposals: [
        {
          proposal_id: "nsp-101",
          run_id: "nsr-101",
          project_id: "acme-billing",
          proposal_kind: "cve_dep_hygiene",
          severity: "critical",
          title: "Upgrade pypdf to >= 7.2.0",
          summary: "Detected CVE-2026-150312 in requirements.txt.",
          agent_id: "AGENT-39-DEPABS",
          evidence: { advisory: "CVE-2026-150312" },
          proposed_patch_text: "-pypdf==6.0.0\n+pypdf==7.2.0",
          estimated_fix_cost_usd: 0.28,
          run_spent_usd: 0.04,
          state: "pending_cto",
          spawned_mission_id: null,
          created_at: "2026-12-28T07:30:00Z",
        },
      ],
    };
    fetchJsonMock
      .mockResolvedValueOnce(sampleInbox)
      .mockResolvedValueOnce({ spawned_mission_id: "mission-fix-777" })
      .mockResolvedValueOnce({ ...sampleInbox, proposals: [] });

    await renderTree(<ExecutiveDecisionInboxCard />);
    expect(container.textContent).toContain("Upgrade pypdf to >= 7.2.0");

    const approveBtn = Array.from(container.querySelectorAll("button")).find((btn) =>
      btn.textContent?.includes("Approve & Launch Fix"),
    );
    expect(approveBtn).toBeDefined();

    await act(async () => {
      approveBtn?.click();
    });
    await flushMicrotasks();

    // Must NOT call /approve on single click!
    expect(fetchJsonMock).toHaveBeenCalledTimes(1);
    const dialog = container.querySelector('[role="dialog"]');
    expect(dialog).not.toBeNull();
    expect(dialog?.textContent).toContain("Est. $0.28");

    const capInput = dialog?.querySelector('input[type="number"]') as HTMLInputElement;
    const noteInput = dialog?.querySelector("textarea") as HTMLTextAreaElement;
    await act(async () => {
      setInputValue(capInput, "1.25");
      setInputValue(noteInput, "Pin exact wheel version");
    });

    const form = dialog as HTMLFormElement;
    await act(async () => {
      form.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }));
    });
    await flushMicrotasks();

    const approveCall = fetchJsonMock.mock.calls.find((c) =>
      String(c[0]).includes("/proposals/nsp-101/approve"),
    );
    expect(approveCall).toBeDefined();
    const sentBody = JSON.parse(String(approveCall?.[1]?.body)) as Record<string, unknown>;
    expect(sentBody).toEqual({
      spend_cap_usd: 1.25,
      operator_note: "Pin exact wheel version",
    });
    expect(sentBody).not.toHaveProperty("decided_by");
    expect(container.textContent).toContain("mission-fix-777");
  });

  it("renders DecisionInboxPanel filters/actions and RuntimeEnginePanel profile selector", async () => {
    const sampleProposal = {
      proposal_id: "nsp-202",
      run_id: "nsr-202",
      project_id: "acme-core",
      proposal_kind: "security_license_finding",
      severity: "high" as const,
      title: "Rotate hardcoded API key",
      summary: "Static crypto audit found secret literal.",
      agent_id: "AGENT-05-SECURITY",
      evidence: { rule: "SEC-001" },
      proposed_patch_text: null,
      estimated_fix_cost_usd: 0.35,
      run_spent_usd: 0.02,
      state: "pending_cto" as const,
      spawned_mission_id: "mission-prev-1",
      created_at: "2026-12-28T07:45:00Z",
    };
    fetchJsonMock.mockResolvedValue({
      generated_at: "2026-12-28T08:00:00Z",
      digest: {
        scheduler_enabled: true,
        enabled_projects_count: 1,
        pending_proposals_count: 1,
        high_critical_pending_count: 1,
        approved_missions_count: 1,
        spent_24h_usd: 0.05,
        spent_7d_usd: 0.2,
        total_nightly_cap_usd: 0.5,
        total_weekly_cap_usd: 2.5,
        budget_capped_runs_24h: 1,
      },
      proposals: [sampleProposal],
    });

    const setRuntimeConfigMock = vi.fn(async (next: Record<string, string>) => ({
      runtimeKind: next.runtimeKind ?? "external-docker",
      topologyProfile: next.topologyProfile ?? "company-lite",
      ramEstimate: {
        profile: "company-lite",
        estimatedIdleRamGb: 1.9,
        activeDatabases: ["PostgreSQL", "Redis", "Qdrant"],
        sleepingDatabases: ["Milvus", "Neo4j", "SeaweedFS"],
      },
    }));
    (window as unknown as { electronAPI?: unknown }).electronAPI = {
      isElectron: true,
      getRuntimeConfig: vi.fn(async () => ({
        runtimeKind: "external-docker",
        topologyProfile: "full",
      })),
      setRuntimeConfig: setRuntimeConfigMock,
    };

    try {
      await renderTree(
        <>
          <DecisionInboxPanel />
          <RuntimeEnginePanel runtimeSummary={null} />
        </>,
      );

      expect(container.textContent).toContain("Rotate hardcoded API key");
      const buttons = Array.from(container.querySelectorAll("button"));
      const approveBtn = buttons.find((btn) => btn.textContent?.includes("Approve & Launch Fix"));
      const snoozeBtn = buttons.find((btn) => btn.textContent === "Snooze");
      const filterAllBtn = buttons.find((btn) => btn.textContent === "All");

      await act(async () => {
        approveBtn?.click();
      });
      await flushMicrotasks();

      const dialog = container.querySelector('[role="dialog"]') as HTMLFormElement;
      expect(dialog).not.toBeNull();
      await act(async () => {
        dialog.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }));
      });
      await flushMicrotasks();

      await act(async () => {
        snoozeBtn?.click();
      });
      await flushMicrotasks();
      await act(async () => {
        filterAllBtn?.click();
      });
      await flushMicrotasks();

      const liteButton = Array.from(container.querySelectorAll("button")).find((btn) =>
        btn.textContent?.includes("Company-Lite"),
      );
      const wslButton = Array.from(container.querySelectorAll("button")).find((btn) =>
        btn.textContent?.includes("Embedded WSL 2"),
      );
      expect(liteButton).toBeDefined();
      expect(wslButton).toBeDefined();
      await act(async () => {
        liteButton?.click();
      });
      await flushMicrotasks();
      await act(async () => {
        wslButton?.click();
      });
      await flushMicrotasks();
      expect(setRuntimeConfigMock).toHaveBeenCalled();
    } finally {
      delete (window as unknown as { electronAPI?: unknown }).electronAPI;
    }
  });
});

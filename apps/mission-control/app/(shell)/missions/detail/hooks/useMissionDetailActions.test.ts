import { act, createElement } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const pushMock = vi.fn();
const confirmMock = vi.fn();
const continueMissionSpendMock = vi.fn();
const resolveMissionQcBlockMock = vi.fn();
const updateMissionMetadataMock = vi.fn();
const updateMissionStateWithVaultMock = vi.fn();

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: pushMock }),
}));

vi.mock("../../../../components/dialog-provider", () => ({
  useConfirm: () => confirmMock,
}));

vi.mock("../../../../lib/api-client", () => ({
  continueMissionSpend: (...args: unknown[]) => continueMissionSpendMock(...args),
  resolveMissionQcBlock: (...args: unknown[]) => resolveMissionQcBlockMock(...args),
  updateMissionMetadata: (...args: unknown[]) => updateMissionMetadataMock(...args),
  updateMissionStateWithVault: (...args: unknown[]) => updateMissionStateWithVaultMock(...args),
}));

import type { MissionRecord } from "../../../../lib/types";
import {
  useMissionDetailActions,
  type UseMissionDetailActionsParams,
} from "./useMissionDetailActions";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

function makeMission(overrides?: Partial<MissionRecord>): MissionRecord {
  return {
    mission_id: "mission-1234567890",
    state: "EXECUTING",
    prompt: "Build demo app",
    created_at: "2026-12-25T00:00:00.000Z",
    metadata: {},
    ...overrides,
  } as MissionRecord;
}

function makeBlockedMission(overrides?: Partial<MissionRecord>): MissionRecord {
  return makeMission({
    state: "VERIFIED",
    metadata: {
      last_chain_event_type: "MISSION_COMPLETION_BLOCKED",
      chain_trace: [
        {
          event_type: "MISSION_COMPLETION_BLOCKED",
          details: { gate: "runtime_qc", reason: "Tests failed" },
        },
      ],
      qc_blocker_resolution: {
        gate: "Runtime Qc",
        status: "awaiting_user_decision",
        awaiting_user_decision: true,
        needs_user_input: true,
        attempts_run: 2,
        diagnosis_summary: "Type error in src/app.ts",
        root_causes: ["Missing import"],
        conversational_reply: "Need direction",
        generated_at: "2026-12-25T01:00:00.000Z",
        questions_structured: [
          {
            id: "q1",
            question: "How to fix?",
            recommended_default: "Patch import",
            options: ["Patch import", "Revert"],
          },
        ],
      },
    },
    ...overrides,
  });
}

describe("useMissionDetailActions", () => {
  let container: HTMLDivElement;
  let root: Root;

  beforeEach(() => {
    container = document.createElement("div");
    document.body.appendChild(container);
    root = createRoot(container);
    window.sessionStorage.clear();
    pushMock.mockReset();
    confirmMock.mockReset();
    continueMissionSpendMock.mockReset();
    resolveMissionQcBlockMock.mockReset();
    updateMissionMetadataMock.mockReset();
    updateMissionStateWithVaultMock.mockReset();
  });

  afterEach(async () => {
    await act(async () => {
      root.unmount();
    });
    container.remove();
    vi.restoreAllMocks();
  });

  function setup(initial: Partial<UseMissionDetailActionsParams>) {
    let latest!: ReturnType<typeof useMissionDetailActions>;
    const setMission = vi.fn();
    const loadDetails = vi.fn().mockResolvedValue(undefined);
    let props: UseMissionDetailActionsParams = {
      missionId: "mission-1234567890",
      stayOnDetail: false,
      mission: makeMission(),
      setMission,
      loadDetails,
      ...initial,
    };

    function Harness() {
      latest = useMissionDetailActions(props);
      return null;
    }

    return {
      mount: async () => {
        await act(async () => {
          root.render(createElement(Harness));
        });
      },
      rerender: async (patch: Partial<UseMissionDetailActionsParams>) => {
        props = { ...props, ...patch };
        await act(async () => {
          root.render(createElement(Harness));
        });
      },
      get: () => latest,
      setMission,
      loadDetails,
    };
  }

  it("auto-redirects once to PM chat when a mission is blocked and needs user input", async () => {
    const blocked = makeBlockedMission();
    const h = setup({ mission: blocked, stayOnDetail: false });
    await h.mount();

    expect(pushMock).toHaveBeenCalledWith(
      "/chat?resolveBlockedMissionId=mission-1234567890",
    );

    // Rerendering same blocked mission does not redirect again
    await h.rerender({ mission: makeBlockedMission() });
    expect(pushMock).toHaveBeenCalledTimes(1);

    // Changing missionId resets guard, but existing sessionStorage marker blocks duplicate redirect
    await h.rerender({ missionId: "other-id", mission: makeBlockedMission() });
    expect(pushMock).toHaveBeenCalledTimes(1);
  });

  it("skips auto-redirect when stayOnDetail is true and still redirects if sessionStorage fails", async () => {
    const h1 = setup({ mission: makeBlockedMission(), stayOnDetail: true });
    await h1.mount();
    expect(pushMock).not.toHaveBeenCalled();

    await act(async () => {
      root.unmount();
    });
    root = createRoot(container);

    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new DOMException("SecurityError", "SecurityError");
    });
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new DOMException("SecurityError", "SecurityError");
    });

    const h2 = setup({ mission: makeBlockedMission(), stayOnDetail: false });
    await h2.mount();
    expect(pushMock).toHaveBeenCalledTimes(1);
  });

  it("handles triggerAutoQcRepair success and error paths", async () => {
    resolveMissionQcBlockMock.mockResolvedValueOnce({ ok: true });
    const h = setup({ mission: makeBlockedMission(), stayOnDetail: true });
    await h.mount();

    await act(async () => {
      await h.get().triggerAutoQcRepair();
    });
    expect(resolveMissionQcBlockMock).toHaveBeenCalledWith("mission-1234567890", {});
    expect(h.loadDetails).toHaveBeenCalledTimes(1);
    expect(h.get().resolvingQc).toBe(false);

    resolveMissionQcBlockMock.mockRejectedValueOnce(new Error("operator session expired"));
    await act(async () => {
      await h.get().triggerAutoQcRepair();
    });
    expect(h.get().actionError).toContain("Mission Control is unlocked for local operation");

    resolveMissionQcBlockMock.mockRejectedValueOnce("raw");
    await act(async () => {
      await h.get().triggerAutoQcRepair();
    });
    expect(h.get().actionError).toBe("Could not trigger agent QC research and repair.");
  });

  it("detects spendPaused and handles continueSpend approval, cancel, and error", async () => {
    const pausedMission = makeMission({
      state: "VERIFIED",
      metadata: { spend_cap: { state: "pause", actual_usd: 5, cap_usd: 4 } },
    });
    const h = setup({ mission: pausedMission });
    await h.mount();
    expect(h.get().spendPaused).toBe(true);

    confirmMock.mockResolvedValueOnce(false);
    await act(async () => {
      await h.get().continueSpend();
    });
    expect(continueMissionSpendMock).not.toHaveBeenCalled();

    confirmMock.mockResolvedValueOnce(true);
    continueMissionSpendMock.mockResolvedValueOnce({ ok: true });
    await act(async () => {
      await h.get().continueSpend();
    });
    expect(continueMissionSpendMock).toHaveBeenCalledWith("mission-1234567890");
    expect(h.loadDetails).toHaveBeenCalledTimes(1);

    confirmMock.mockResolvedValueOnce(true);
    continueMissionSpendMock.mockRejectedValueOnce(new Error("Spend denied"));
    await act(async () => {
      await h.get().continueSpend();
    });
    expect(h.get().actionError).toBe("Spend denied");

    confirmMock.mockResolvedValueOnce(true);
    continueMissionSpendMock.mockRejectedValueOnce("raw");
    await act(async () => {
      await h.get().continueSpend();
    });
    expect(h.get().actionError).toBe("Could not continue this mission.");
  });

  it("handles cancelMission confirmation, cancellation, null mission, and errors", async () => {
    const hNull = setup({ mission: null });
    await hNull.mount();
    await act(async () => {
      await hNull.get().cancelMission();
    });
    expect(confirmMock).not.toHaveBeenCalled();

    await hNull.rerender({ mission: makeMission() });
    confirmMock.mockResolvedValueOnce(false);
    await act(async () => {
      await hNull.get().cancelMission();
    });
    expect(updateMissionStateWithVaultMock).not.toHaveBeenCalled();

    confirmMock.mockResolvedValueOnce(true);
    updateMissionStateWithVaultMock.mockResolvedValueOnce({ ok: true });
    await act(async () => {
      await hNull.get().cancelMission();
    });
    expect(updateMissionStateWithVaultMock).toHaveBeenCalledWith({
      mission_id: "mission-1234567890",
      new_state: "FAILED",
      expected_state: "EXECUTING",
    });
    expect(hNull.loadDetails).toHaveBeenCalledTimes(1);

    confirmMock.mockResolvedValueOnce(true);
    updateMissionStateWithVaultMock.mockRejectedValueOnce(new Error("Conflict 409"));
    await act(async () => {
      await hNull.get().cancelMission();
    });
    expect(hNull.get().actionError).toBe("Conflict 409");

    confirmMock.mockResolvedValueOnce(true);
    updateMissionStateWithVaultMock.mockRejectedValueOnce("raw");
    await act(async () => {
      await hNull.get().cancelMission();
    });
    expect(hNull.get().actionError).toBe("Mission state update failed.");
  });

  it("handles inline rename startEditName and saveName happy, unchanged, and error paths", async () => {
    const mission = makeMission({ metadata: { operator_name: "Original Name" } });
    const h = setup({ mission });
    await h.mount();

    await act(async () => {
      h.get().startEditName();
    });
    expect(h.get().editingName).toBe(true);
    expect(h.get().nameInput).toBe("Original Name");

    // Unchanged name does not call API
    await act(async () => {
      await h.get().saveName();
    });
    expect(h.get().editingName).toBe(false);
    expect(updateMissionMetadataMock).not.toHaveBeenCalled();

    // Updated name saves via API
    const updated = makeMission({ metadata: { operator_name: "Renamed", name: "Renamed" } });
    updateMissionMetadataMock.mockResolvedValueOnce(updated);
    await act(async () => {
      h.get().setNameInput("  Renamed  ");
    });
    await act(async () => {
      await h.get().saveName();
    });
    expect(updateMissionMetadataMock).toHaveBeenCalledWith("mission-1234567890", {
      operator_name: "Renamed",
      name: "Renamed",
    });
    expect(h.setMission).toHaveBeenCalledWith(updated);
    expect(h.get().nameSaving).toBe(false);

    // Error path
    updateMissionMetadataMock.mockRejectedValueOnce(new Error("Save failed"));
    await act(async () => {
      h.get().setNameInput("Bad Name");
    });
    await act(async () => {
      await h.get().saveName();
    });
    expect(h.get().actionError).toBe("Save failed");

    updateMissionMetadataMock.mockRejectedValueOnce("raw");
    await act(async () => {
      h.get().setNameInput("Other Name");
    });
    await act(async () => {
      await h.get().saveName();
    });
    expect(h.get().actionError).toBe("Could not save mission name.");

    // Blank name and null mission no-op; startEditName falls back to meta.name and missionTitle
    updateMissionMetadataMock.mockClear();
    await act(async () => {
      h.get().setNameInput("   ");
    });
    await act(async () => {
      await h.get().saveName();
    });
    expect(updateMissionMetadataMock).not.toHaveBeenCalled();

    await h.rerender({ mission: makeMission({ metadata: { name: "Meta Name" } }) });
    await act(async () => {
      h.get().startEditName();
    });
    expect(h.get().nameInput).toBe("Meta Name");

    await h.rerender({ mission: makeMission({ prompt: "Fallback Title Prompt", metadata: {} }) });
    await act(async () => {
      h.get().startEditName();
    });
    expect(h.get().nameInput).toBe("Fallback Title Prompt");

    await h.rerender({ mission: null });
    await act(async () => {
      h.get().startEditName();
      await h.get().saveName();
      await h.get().triggerAutoQcRepair();
      await h.get().continueSpend();
    });
    expect(resolveMissionQcBlockMock).not.toHaveBeenCalled();
    expect(continueMissionSpendMock).not.toHaveBeenCalled();
    expect(updateMissionMetadataMock).not.toHaveBeenCalled();
  });

  it("handles spend_cap_hit flag, unblocked-to-blocked transition, and duplicate guards on unmount", async () => {
    const h = setup({ mission: makeMission({ state: "EXECUTING", metadata: {} }) });
    await h.mount();
    expect(h.get().spendPaused).toBe(false);
    expect(pushMock).not.toHaveBeenCalled();

    // Transition from unblocked -> blocked triggers redirect
    await h.rerender({
      mission: makeBlockedMission({
        metadata: {
          last_chain_event_type: "MISSION_COMPLETION_BLOCKED",
          chain_trace: [
            { event_type: "MISSION_COMPLETION_BLOCKED", details: { gate: "runtime_qc", reason: "Fail" } },
          ],
        },
      }),
    });
    expect(pushMock).toHaveBeenCalledTimes(1);

    // spend_cap_hit === true triggers spendPaused
    await h.rerender({
      mission: makeMission({ state: "VERIFIED", metadata: { spend_cap_hit: true } }),
    });
    expect(h.get().spendPaused).toBe(true);

    // Unmount while triggerAutoQcRepair is in flight skips state updates
    let resolveQc!: (v: unknown) => void;
    resolveMissionQcBlockMock.mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          resolveQc = resolve;
        }),
    );
    let p!: Promise<void>;
    await act(async () => {
      p = h.get().triggerAutoQcRepair();
    });
    await act(async () => {
      root.unmount();
    });
    resolveQc({ ok: true });
    await p;
    expect(h.loadDetails).not.toHaveBeenCalled();
  });
});

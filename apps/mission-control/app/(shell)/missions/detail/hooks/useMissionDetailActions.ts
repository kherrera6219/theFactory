"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";

import { useConfirm } from "../../../../components/dialog-provider";
import {
  continueMissionSpend,
  resolveMissionQcBlock,
  updateMissionMetadata,
  updateMissionStateWithVault,
} from "../../../../lib/api-client";
import {
  completionBlockReason,
  getQcBlockerResolution,
  missionTitle,
} from "../../../../lib/mission-status";
import { operatorRecoveryMessage } from "../../../../lib/operator-auth-error";
import type { MissionRecord } from "../../../../lib/types";

export interface UseMissionDetailActionsParams {
  missionId: string;
  stayOnDetail: boolean;
  mission: MissionRecord | null;
  setMission: React.Dispatch<React.SetStateAction<MissionRecord | null>>;
  loadDetails: (opts?: { manual?: boolean }) => Promise<void>;
}

export function useMissionDetailActions({
  missionId,
  stayOnDetail,
  mission,
  setMission,
  loadDetails,
}: UseMissionDetailActionsParams) {
  const router = useRouter();
  const confirm = useConfirm();
  const mountedRef = useRef(true);
  const wasBlockedRef = useRef<boolean | null>(null);
  const nameInputRef = useRef<HTMLInputElement>(null);

  const [actionError, setActionError] = useState<string | null>(null);
  const [continuingSpend, setContinuingSpend] = useState(false);
  const [resolvingQc, setResolvingQc] = useState(false);
  // 6E — Inline name edit state.
  const [editingName, setEditingName] = useState(false);
  const [nameInput, setNameInput] = useState("");
  const [nameSaving, setNameSaving] = useState(false);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  const spendCap = mission?.metadata?.spend_cap;
  const spendPaused =
    mission?.state?.toUpperCase() === "VERIFIED" &&
    (mission.metadata?.spend_cap_hit === true ||
      (typeof spendCap === "object" &&
        spendCap !== null &&
        "state" in spendCap &&
        spendCap.state === "pause"));
  const blockInfo = useMemo(
    () => (mission ? completionBlockReason(mission) : null),
    [mission],
  );
  const qcResolution = useMemo(() => getQcBlockerResolution(mission), [mission]);

  useEffect(() => {
    wasBlockedRef.current = null;
  }, [missionId]);

  useEffect(() => {
    if (!mission || stayOnDetail || !qcResolution || !qcResolution.needsUserInput) {
      if (mission) {
        wasBlockedRef.current = Boolean(blockInfo);
      }
      return;
    }
    const prevBlocked = wasBlockedRef.current;
    wasBlockedRef.current = true;
    // Redirect automatically to PM Chat when an operator is watching a live mission
    // transition into a QC block requiring input (or just landed on a freshly blocked one).
    if (prevBlocked === true) {
      return;
    }
    if (typeof window !== "undefined") {
      const markerKey = `qc-chat-redirect:${mission.mission_id}:${qcResolution.generatedAt ?? qcResolution.diagnosisSummary.slice(0, 48)}`;
      let alreadyRedirected = false;
      try {
        alreadyRedirected = Boolean(window.sessionStorage.getItem(markerKey));
      } catch {
        alreadyRedirected = false;
      }
      if (alreadyRedirected) {
        return;
      }
      if (prevBlocked === false || mission.metadata?.qc_blocker_resolution) {
        try {
          window.sessionStorage.setItem(markerKey, "1");
        } catch {
          // Storage unavailable (private mode/quota); still navigate to chat.
        }
        router.push(
          `/chat?resolveBlockedMissionId=${encodeURIComponent(mission.mission_id)}`,
        );
      }
    }
  }, [blockInfo, mission, qcResolution, router, stayOnDetail]);

  const triggerAutoQcRepair = useCallback(async () => {
    if (!mission || resolvingQc) return;
    setResolvingQc(true);
    setActionError(null);
    try {
      await resolveMissionQcBlock(mission.mission_id, {});
      if (!mountedRef.current) return;
      await loadDetails();
    } catch (resolveErr) {
      if (!mountedRef.current) return;
      setActionError(
        operatorRecoveryMessage(
          resolveErr instanceof Error
            ? resolveErr.message
            : "Could not trigger agent QC research and repair.",
        ),
      );
    } finally {
      if (mountedRef.current) {
        setResolvingQc(false);
      }
    }
  }, [loadDetails, mission, resolvingQc]);

  const continueSpend = useCallback(async () => {
    if (!mission || !spendPaused || continuingSpend) return;
    setContinuingSpend(true);
    setActionError(null);
    try {
      const approved = await confirm({
        title: "Continue past the spend cap?",
        message:
          "The Factory will reuse this build and check the remaining delivery gates. Additional model calls may incur charges.",
        confirmText: "Continue mission",
        cancelText: "Keep paused",
      });
      if (!mountedRef.current) return;
      if (approved) {
        await continueMissionSpend(mission.mission_id);
        if (!mountedRef.current) return;
        await loadDetails();
      }
    } catch (continueErr) {
      if (!mountedRef.current) return;
      setActionError(
        operatorRecoveryMessage(
          continueErr instanceof Error
            ? continueErr.message
            : "Could not continue this mission.",
        ),
      );
    } finally {
      if (mountedRef.current) {
        setContinuingSpend(false);
      }
    }
  }, [confirm, continuingSpend, loadDetails, mission, spendPaused]);

  const cancelMission = useCallback(async () => {
    if (!mission) {
      return;
    }
    const confirmed = await confirm({
      title: "Cancel Mission?",
      message:
        `This will immediately stop all active agents for mission ${mission.mission_id.slice(0, 16)}\u2026` +
        " Any work in progress will be lost and the mission will be marked FAILED. This cannot be undone.",
      confirmText: "Yes, Cancel Mission",
      cancelText: "Keep Running",
      dangerous: true,
    });
    if (!confirmed || !mountedRef.current) {
      return;
    }
    setActionError(null);
    try {
      await updateMissionStateWithVault({
        mission_id: mission.mission_id,
        new_state: "FAILED",
        expected_state: mission.state,
      });
      if (!mountedRef.current) return;
      await loadDetails();
    } catch (requestError) {
      if (!mountedRef.current) return;
      setActionError(
        operatorRecoveryMessage(
          requestError instanceof Error
            ? requestError.message
            : "Mission state update failed.",
        ),
      );
    }
  }, [confirm, loadDetails, mission]);

  /** 6E — Begin editing the mission name. */
  const startEditName = useCallback(() => {
    const meta = (mission?.metadata as Record<string, unknown> | undefined) ?? {};
    const currentName =
      String(meta.operator_name ?? meta.name ?? "").trim() ||
      (mission ? missionTitle(mission) : "");
    setNameInput(currentName);
    setEditingName(true);
    requestAnimationFrame(() => nameInputRef.current?.focus());
  }, [mission]);

  /** 6E — Commit the edited name to the backend. */
  const saveName = useCallback(async () => {
    if (!mission) return;
    const trimmed = nameInput.trim();
    setEditingName(false);
    const meta = (mission.metadata as Record<string, unknown> | undefined) ?? {};
    const currentDisplayed =
      String(meta.operator_name ?? meta.name ?? "").trim() || missionTitle(mission);
    if (!trimmed || trimmed === currentDisplayed) {
      return;
    }
    setNameSaving(true);
    setActionError(null);
    try {
      const updated = await updateMissionMetadata(mission.mission_id, {
        operator_name: trimmed,
        name: trimmed,
      });
      if (!mountedRef.current) return;
      setMission(updated);
    } catch (saveErr) {
      if (!mountedRef.current) return;
      setActionError(
        operatorRecoveryMessage(
          saveErr instanceof Error
            ? saveErr.message
            : "Could not save mission name.",
        ),
      );
    } finally {
      if (mountedRef.current) {
        setNameSaving(false);
      }
    }
  }, [mission, nameInput, setMission]);

  return {
    actionError,
    spendPaused,
    continuingSpend,
    resolvingQc,
    blockInfo,
    qcResolution,
    editingName,
    setEditingName,
    nameInput,
    setNameInput,
    nameSaving,
    nameInputRef,
    triggerAutoQcRepair,
    continueSpend,
    cancelMission,
    startEditName,
    saveName,
  };
}

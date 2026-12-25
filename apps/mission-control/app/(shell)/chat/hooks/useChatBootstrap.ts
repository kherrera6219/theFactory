"use client";

import { useEffect, useRef } from "react";

import {
  createWorkspaceReview,
  getMission,
  getMissionChainTrace,
  getMissionOutputFolderStatus,
  listMissionBuildArtifacts,
} from "../../../lib/api-client";
import {
  REPO_HANDOFF_STORAGE_KEY,
  parseRepoPmHandoff,
  type OfficialFactoryMissionType,
} from "../../../lib/chat-repo-import";
import {
  getQcBlockerResolution,
  missionTitle,
  type QcBlockerResolution,
} from "../../../lib/mission-status";
import { operatorRecoveryMessage } from "../../../lib/operator-auth-error";
import type { RepoReviewResponse } from "../../../lib/types";
import {
  artifactFilename,
  continuationPromptText,
  initialWelcomeMessage,
  makeId,
} from "../chat-helpers";
import type {
  ChatMessage,
  ClarificationPrompt,
  ContinuationContext,
  DisplayFeatureContract,
} from "../chat-types";

export type QcBlockerContext = {
  missionId: string;
  title: string;
  resolution: QcBlockerResolution;
};

export interface UseChatBootstrapParams {
  continueMissionRef: React.MutableRefObject<string | null>;
  resolveBlockedRef: React.MutableRefObject<string | null>;
  repoImportRef: React.MutableRefObject<RepoReviewResponse | null>;
  sendMessageRef: React.MutableRefObject<(messageOverride?: string) => Promise<void>>;
  setContinuationContext: React.Dispatch<React.SetStateAction<ContinuationContext | null>>;
  setQcBlockerContext: React.Dispatch<React.SetStateAction<QcBlockerContext | null>>;
  setRepoImport: React.Dispatch<React.SetStateAction<RepoReviewResponse | null>>;
  setPreferredOfficialType: React.Dispatch<
    React.SetStateAction<OfficialFactoryMissionType | null>
  >;
  setMessages: React.Dispatch<React.SetStateAction<ChatMessage[]>>;
  setInput: React.Dispatch<React.SetStateAction<string>>;
  setContract: React.Dispatch<React.SetStateAction<DisplayFeatureContract | null>>;
  setClarificationPrompt: React.Dispatch<React.SetStateAction<ClarificationPrompt | null>>;
  setFiles: React.Dispatch<React.SetStateAction<File[]>>;
  setActiveSessionId: React.Dispatch<React.SetStateAction<string | null>>;
  setError: React.Dispatch<React.SetStateAction<string | null>>;
}

export function useChatBootstrap({
  continueMissionRef,
  resolveBlockedRef,
  repoImportRef,
  sendMessageRef,
  setContinuationContext,
  setQcBlockerContext,
  setRepoImport,
  setPreferredOfficialType,
  setMessages,
  setInput,
  setContract,
  setClarificationPrompt,
  setFiles,
  setActiveSessionId,
  setError,
}: UseChatBootstrapParams) {
  const repoHandoffRef = useRef<string | null>(null);

  useEffect(() => {
    if (typeof window === "undefined") {
      return;
    }
    const params = new URLSearchParams(window.location.search);
    const continueMissionId = params.get("continueMissionId")?.trim() ?? "";
    if (!continueMissionId || continueMissionRef.current === continueMissionId) {
      return;
    }
    continueMissionRef.current = continueMissionId;
    let cancelled = false;

    async function loadContinuingMission() {
      const timestamp = new Date().toISOString();
      try {
        const [mission, chainTraceResult, artifactsResult, outputFolderResult] =
          await Promise.all([
            getMission(continueMissionId),
            getMissionChainTrace(continueMissionId).catch(() => null),
            listMissionBuildArtifacts(continueMissionId, 25).catch(() => []),
            getMissionOutputFolderStatus(continueMissionId).catch(() => null),
          ]);
        if (cancelled) {
          return;
        }
        const chainTrace = chainTraceResult;
        const artifacts = artifactsResult;
        const outputFolder = outputFolderResult;
        const metadata = mission.metadata ?? {};
        const missionName =
          typeof metadata.name === "string" && metadata.name.trim()
            ? metadata.name.trim()
            : mission.prompt?.slice(0, 80) || continueMissionId;
        const priorContract = chainTrace?.feature_contract;
        const priorCost = priorContract?.cost_estimate;
        const metaWs = metadata.workspace as { workspace_id?: unknown } | undefined;
        const priorWorkspaceId =
          (typeof metaWs?.workspace_id === "string" && metaWs.workspace_id.trim()) ||
          `ws-${continueMissionId}`;
        let recoveredReview: RepoReviewResponse | null = null;
        if (
          priorWorkspaceId &&
          (!outputFolder?.exists ||
            artifacts.length === 0 ||
            String(mission.state || "").toUpperCase() !== "COMPLETE")
        ) {
          recoveredReview = await createWorkspaceReview({
            workspaceId: priorWorkspaceId,
            subdirectory: "/",
            missionType: "update",
            description: `Resume and complete prior mission ${continueMissionId}`,
            displayName: missionName,
            forkFromHead: true,
          }).catch(() => null);
        }
        if (cancelled) {
          return;
        }
        const hasRecoveredWs = Boolean(recoveredReview && recoveredReview.files.length > 0);
        const context: ContinuationContext = {
          missionId: continueMissionId,
          state: mission.state,
          title: missionName,
          targetLanguage: mission.requested_target_language ?? undefined,
          outputFolder: outputFolder
            ? {
                path: outputFolder.path,
                exists: outputFolder.exists,
                fileCount: outputFolder.fileCount,
                totalBytes: outputFolder.totalBytes,
              }
            : undefined,
          artifactRefs: artifacts.map((artifact) => ({
            artifactId: artifact.artifact_id,
            artifactType: artifact.artifact_type,
            status: artifact.status,
            filename: artifactFilename(artifact),
          })),
          deliveryTitle: chainTrace?.delivery_summary?.delivery_title,
          deliverySummary: chainTrace?.delivery_summary?.delivery_summary,
          changeOrder: true,
          priorSowId:
            typeof mission.metadata?.sow_id === "string"
              ? mission.metadata.sow_id
              : undefined,
          priorPrompt:
            hasRecoveredWs && typeof mission.prompt === "string" && mission.prompt.trim()
              ? mission.prompt.trim()
              : undefined,
          failureReason:
            hasRecoveredWs &&
            typeof metadata.failure_reason === "string" &&
            metadata.failure_reason.trim()
              ? metadata.failure_reason.trim()
              : undefined,
          recoveredWorkspace:
            hasRecoveredWs && recoveredReview
              ? {
                  workspaceId: recoveredReview.repository.workspace_id || priorWorkspaceId,
                  sourceWorkspaceId: priorWorkspaceId,
                  fileCount: recoveredReview.files.length,
                  files: recoveredReview.files.map((f) => f.path),
                }
              : undefined,
          priorCost: priorCost
            ? {
                likely_usd: priorCost.likely_usd,
                high_usd: priorCost.high_usd,
                cap_usd: priorCost.cap_usd,
                pricing_known: priorCost.pricing_known,
              }
            : undefined,
        };
        if (hasRecoveredWs && recoveredReview) {
          repoImportRef.current = recoveredReview;
          setRepoImport(recoveredReview);
          setPreferredOfficialType("IMPORT_MODERNIZE");
        }
        setContinuationContext(context);
        setMessages([
          initialWelcomeMessage(),
          {
            id: makeId("pm-continue"),
            role: "pm",
            text:
              hasRecoveredWs && recoveredReview
                ? `Resuming mission ${continueMissionId} (${missionName}). I automatically recovered ${recoveredReview.files.length} working files already saved in the prior mission's Git workspace (along with the original specification) — your previous progress is preserved. Review the pre-filled request below and click Send to finish the remaining work.`
                : `Continuing mission ${continueMissionId} (${missionName}) as a change order. ` +
                  "I loaded the prior output and the last factory quote so we can scope the delta before you accept a new SOW.",
            ts: timestamp,
          },
        ]);
        setInput(`${continuationPromptText(context)}\n`);
      } catch (loadError) {
        if (cancelled) {
          return;
        }
        setContinuationContext({
          missionId: continueMissionId,
          state: "unknown",
          title: continueMissionId,
          artifactRefs: [],
          changeOrder: true,
        });
        setMessages([
          initialWelcomeMessage(),
          {
            id: makeId("pm-continue"),
            role: "pm",
            text:
              `Continuing mission ${continueMissionId}. ` +
              "I could not load the mission summary, but I can still use this mission ID as the baseline for your next change.",
            ts: timestamp,
          },
        ]);
        setInput(
          `Continue work on existing mission ${continueMissionId}.\n` +
            "Use the prior mission output as the project baseline.\n" +
            "Next change request:\n",
        );
        setError(
          loadError instanceof Error ? loadError.message : "Unable to load mission summary.",
        );
      } finally {
        if (!cancelled) {
          setContract(null);
          setClarificationPrompt(null);
          setFiles([]);
          setActiveSessionId(null);
        }
      }
    }

    void loadContinuingMission();
    return () => {
      cancelled = true;
      if (continueMissionRef.current === continueMissionId) {
        continueMissionRef.current = null;
      }
    };
  }, [
    continueMissionRef,
    repoImportRef,
    setActiveSessionId,
    setClarificationPrompt,
    setContinuationContext,
    setContract,
    setError,
    setFiles,
    setInput,
    setMessages,
    setPreferredOfficialType,
    setRepoImport,
  ]);

  useEffect(() => {
    if (typeof window === "undefined") {
      return;
    }
    const params = new URLSearchParams(window.location.search);
    const blockedId = params.get("resolveBlockedMissionId")?.trim() ?? "";
    if (!blockedId || resolveBlockedRef.current === blockedId) {
      return;
    }
    resolveBlockedRef.current = blockedId;
    let cancelled = false;

    async function loadBlockedMission() {
      const timestamp = new Date().toISOString();
      try {
        const mission = await getMission(blockedId);
        if (cancelled) return;
        const resolution = getQcBlockerResolution(mission);
        const title = missionTitle(mission);
        if (!resolution) {
          setMessages([
            initialWelcomeMessage(),
            {
              id: makeId("pm-qc-clear"),
              role: "pm",
              text: `Mission ${blockedId} (${title}) does not currently have an active QC decision blocker.`,
              ts: timestamp,
            },
          ]);
          return;
        }
        const rawContract =
          (mission.metadata?.feature_contract as Record<string, unknown> | undefined) ?? {};
        const displayContract: DisplayFeatureContract = {
          title:
            typeof rawContract.title === "string" && rawContract.title.trim()
              ? rawContract.title
              : title,
          languages: mission.requested_target_language || "typescript",
          scope:
            typeof rawContract.summary === "string"
              ? rawContract.summary
              : resolution.diagnosisSummary,
          estimatedDuration: "Repair & Re-verify",
          outOfScope: [],
          deliverables: [],
          acceptance: Array.isArray(rawContract.acceptance_criteria)
            ? rawContract.acceptance_criteria.map(String)
            : [],
          assumptions: [],
          risks: resolution.rootCauses,
          engagementType: mission.mission_type || "BUILD_NEW",
          launchPrompt: mission.prompt || title,
        };
        const rootLines =
          resolution.rootCauses.length > 0
            ? `\n\nDiagnosed root causes:\n${resolution.rootCauses.map((r, i) => `${i + 1}. ${r}`).join("\n")}`
            : "";
        setQcBlockerContext({ missionId: blockedId, title, resolution });
        setContract(displayContract);
        setContinuationContext(null);
        setMessages([
          initialWelcomeMessage(),
          {
            id: makeId("pm-qc-blocked"),
            role: "pm",
            text: `${resolution.conversationalReply}${rootLines}`,
            ts: timestamp,
          },
        ]);
        setClarificationPrompt({
          questions: resolution.questions,
          defaults: resolution.questionsStructured.map((q) => q.recommended_default),
          structured: resolution.questionsStructured,
          contract: displayContract,
        });
      } catch (loadErr) {
        if (cancelled) return;
        setError(
          operatorRecoveryMessage(
            loadErr instanceof Error
              ? loadErr.message
              : "Unable to load blocked mission diagnostics.",
          ),
        );
      }
    }

    void loadBlockedMission();
    return () => {
      cancelled = true;
      if (resolveBlockedRef.current === blockedId) {
        resolveBlockedRef.current = null;
      }
    };
  }, [
    resolveBlockedRef,
    setClarificationPrompt,
    setContinuationContext,
    setContract,
    setError,
    setMessages,
    setQcBlockerContext,
  ]);

  useEffect(() => {
    if (typeof window === "undefined") {
      return;
    }
    const params = new URLSearchParams(window.location.search);
    if (params.get("fromRepo") !== "1") {
      return;
    }
    let raw: string | null = null;
    try {
      raw = window.sessionStorage.getItem(REPO_HANDOFF_STORAGE_KEY);
    } catch {
      return;
    }
    const parsed = parseRepoPmHandoff(raw);
    if (!parsed) {
      return;
    }
    const handoffKey = `${parsed.review.repository.archive_id}:${parsed.officialMissionType}`;
    if (repoHandoffRef.current === handoffKey) {
      return;
    }
    repoHandoffRef.current = handoffKey;
    repoImportRef.current = parsed.review;
    setRepoImport(parsed.review);
    setPreferredOfficialType(parsed.officialMissionType);
    const description =
      parsed.description.trim() ||
      `Draft a Statement of Work to ${parsed.officialMissionType} the imported project ${parsed.review.repository.display_name}.`;
    setMessages([
      initialWelcomeMessage(),
      {
        id: makeId("pm-repo"),
        role: "pm",
        text:
          `I have the reviewed ZIP for ${parsed.review.repository.display_name} ` +
          `(${parsed.review.source_stats.bundled_files} bundled files). ` +
          `Recommended engagement: ${parsed.officialMissionType}. I will draft the SOW next.`,
        ts: new Date().toISOString(),
      },
    ]);
    setInput(description);
    let cancelled = false;
    const timer = window.setTimeout(() => {
      if (!cancelled) {
        void sendMessageRef.current(description);
      }
    }, 0);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
      if (repoHandoffRef.current === handoffKey) {
        repoHandoffRef.current = null;
      }
    };
  }, [
    repoImportRef,
    sendMessageRef,
    setInput,
    setMessages,
    setPreferredOfficialType,
    setRepoImport,
  ]);
}

"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";

import {
  createApprovedSow,
  createMission,
  indexRepoImport,
} from "../../../lib/api-client";
import {
  buildRepoImportLaunchMetadata,
  officialMissionTypeFromRepoChoice,
  type OfficialFactoryMissionType,
} from "../../../lib/chat-repo-import";
import { inferRequestedTargetLanguage } from "../../../lib/language";
import { fitConversationContext } from "../../../lib/mission-metadata-budget";
import type { RepoReviewResponse } from "../../../lib/types";
import { compactLaunchConversationContext, safeFileName } from "../chat-helpers";
import type { ContinuationContext, DisplayFeatureContract } from "../chat-types";

export interface UseChatLaunchParams {
  files: File[];
  contract: DisplayFeatureContract | null;
  continuationContext: ContinuationContext | null;
  preferredOfficialType: OfficialFactoryMissionType | null;
  continueMissionRef: React.MutableRefObject<string | null>;
  repoImportRef: React.MutableRefObject<RepoReviewResponse | null>;
  readFilesAsText: (fileList: File[]) => Promise<string>;
  setError: React.Dispatch<React.SetStateAction<string | null>>;
}

export function useChatLaunch({
  files,
  contract,
  continuationContext,
  preferredOfficialType,
  continueMissionRef,
  repoImportRef,
  readFilesAsText,
  setError,
}: UseChatLaunchParams) {
  const router = useRouter();
  const mountedRef = useRef(true);
  const [launching, setLaunching] = useState(false);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  const confirmAndLaunch = useCallback(async () => {
    const launchContract = contract;
    if (!launchContract) {
      return;
    }
    setLaunching(true);
    setError(null);
    try {
      const imported = repoImportRef.current;
      const sourceCode = imported?.source_code || (await readFilesAsText(files));
      if (!mountedRef.current) return;
      const officialType = officialMissionTypeFromRepoChoice(
        launchContract.engagementType ||
          preferredOfficialType ||
          (imported ? "IMPORT_MODERNIZE" : "BUILD_NEW"),
      );
      const requestedTargetLanguage = inferRequestedTargetLanguage({
        prompt: launchContract.launchPrompt,
        filePaths: [
          ...files.map((file) => file.name),
          ...(imported?.files.map((file) => file.path) ?? []),
        ],
        contractLanguages: launchContract.languages,
      });
      const compactedContext = compactLaunchConversationContext(
        launchContract.conversationContext,
        launchContract,
      );
      // The gateway rejects the whole request with 422 when serialized metadata
      // exceeds 4096 bytes. Per-field caps above allow far more than that, so
      // budget the assembled object and shed context until it actually fits —
      // otherwise a thorough PM clarification makes the mission unlaunchable.
      let sowId: string | undefined;
      if (launchContract.rawContract) {
        const approved = await createApprovedSow({
          feature_contract: {
            ...launchContract.rawContract,
            on_spend_cap: launchContract.spendPolicy ?? "pause",
          },
          approved_by: "operator",
          unpriced_ack: launchContract.pricingKnown === false,
        });
        if (!mountedRef.current) return;
        sowId = approved.sow_id;
      }
      const { metadata: launchMetadata } = fitConversationContext(
        compactedContext,
        (conversationContext) => ({
          source: "mission-control-chat",
          attached_files: files.map((item) => safeFileName(item)),
          inferred_requested_target_language: requestedTargetLanguage,
          conversation_context: conversationContext,
          user_intent: "finalize_plan",
          sow_id: sowId,
          mission_type: officialType,
          launch_confirmed_at: new Date().toISOString(),
          launch_source: "feature-contract-confirmation",
          continued_from_mission_id: continueMissionRef.current,
          change_order: continueMissionRef.current
            ? {
                prior_mission_id: continueMissionRef.current,
                prior_sow_id: continuationContext?.priorSowId,
                prior_likely_usd: continuationContext?.priorCost?.likely_usd,
                prior_cap_usd: continuationContext?.priorCost?.cap_usd,
              }
            : undefined,
          repo_import: imported
            ? (buildRepoImportLaunchMetadata(imported) ?? undefined)
            : undefined,
          workspace: imported?.repository.workspace_id
            ? {
                workspace_id: imported.repository.workspace_id,
                ...(imported.repository.base_commit
                  ? { base_commit: imported.repository.base_commit }
                  : {}),
              }
            : undefined,
          continued_from: continuationContext
            ? {
                mission_id: continuationContext.missionId,
                state: continuationContext.state,
                title: continuationContext.title,
                output_folder: continuationContext.outputFolder,
                artifact_refs: continuationContext.artifactRefs,
                delivery_title: continuationContext.deliveryTitle,
                ...(continuationContext.recoveredWorkspace
                  ? {
                      recovered_workspace_id:
                        continuationContext.recoveredWorkspace.workspaceId,
                      recovered_file_count:
                        continuationContext.recoveredWorkspace.fileCount,
                    }
                  : {}),
              }
            : undefined,
          contract: {
            title: launchContract.title,
            languages: launchContract.languages,
            scope: launchContract.scope,
            estimated_duration: launchContract.estimatedDuration,
          },
        }),
      );
      const mission = await createMission({
        prompt: launchContract.launchPrompt,
        requested_target_language: requestedTargetLanguage,
        mission_type: officialType,
        source_code: sourceCode || undefined,
        metadata: launchMetadata,
      });
      if (!mountedRef.current) return;
      if (imported && imported.repository.archive_id && imported.repository.archive_sha256) {
        try {
          await indexRepoImport({
            mission_id: mission.mission_id,
            import_id: imported.repository.archive_id,
            archive_sha256: imported.repository.archive_sha256,
            display_name: imported.repository.display_name,
            source_ref: imported.repository.source_ref,
            files: imported.files
              .filter((file) => file.text_available)
              .map((file) => ({
                path: file.path,
                language: file.language,
                content_excerpt: file.content_excerpt,
                bytes: file.bytes,
                estimated_lines: file.estimated_lines,
                sha: file.sha,
                overlay_action: file.overlay_action,
              })),
          });
        } catch (indexError) {
          if (mountedRef.current) {
            setError(
              `Mission launched, but repository indexing failed: ${
                indexError instanceof Error ? indexError.message : "unknown error"
              }. PM intake may stay paused until indexing succeeds.`,
            );
          }
        }
      }
      if (!mountedRef.current) return;
      router.push(`/missions/detail?id=${mission.mission_id}`);
    } catch (launchError) {
      if (!mountedRef.current) return;
      setError(
        launchError instanceof Error ? launchError.message : "Mission launch failed.",
      );
    } finally {
      if (mountedRef.current) {
        setLaunching(false);
      }
    }
  }, [
    continueMissionRef,
    continuationContext,
    contract,
    files,
    preferredOfficialType,
    readFilesAsText,
    repoImportRef,
    router,
    setError,
  ]);

  return {
    launching,
    confirmAndLaunch,
  };
}

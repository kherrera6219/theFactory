"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";

import {
  createPmFeatureContract,
  resolveMissionQcBlock,
} from "../../../lib/api-client";
import {
  officialMissionTypeFromIntent,
  officialMissionTypeFromRepoChoice,
  type OfficialFactoryMissionType,
} from "../../../lib/chat-repo-import";
import { inferRequestedTargetLanguage } from "../../../lib/language";
import { operatorRecoveryMessage } from "../../../lib/operator-auth-error";
import { sanitizeUserText } from "../../../lib/security";
import type { RepoReviewResponse } from "../../../lib/types";
import {
  buildClarificationPrompt,
  buildFullLaunchPrompt,
  buildPmConversationContext,
  buildSelectedClarificationAnswersText,
  clarificationAnswersText,
  clarificationEditTemplate,
  detectLanguages,
  errorMessage,
  formatFactoryTime,
  makeId,
  summarizeScope,
} from "../chat-helpers";
import type {
  ChatMessage,
  ClarificationPrompt,
  ContinuationContext,
  DisplayFeatureContract,
} from "../chat-types";
import type { QcBlockerContext } from "./useChatBootstrap";

export interface UseChatWorkflowParams {
  input: string;
  setInput: React.Dispatch<React.SetStateAction<string>>;
  files: File[];
  messages: ChatMessage[];
  setMessages: React.Dispatch<React.SetStateAction<ChatMessage[]>>;
  contract: DisplayFeatureContract | null;
  setContract: React.Dispatch<React.SetStateAction<DisplayFeatureContract | null>>;
  clarificationPrompt: ClarificationPrompt | null;
  setClarificationPrompt: React.Dispatch<React.SetStateAction<ClarificationPrompt | null>>;
  continuationContext: ContinuationContext | null;
  qcBlockerContext: QcBlockerContext | null;
  setQcBlockerContext: React.Dispatch<React.SetStateAction<QcBlockerContext | null>>;
  preferredOfficialType: OfficialFactoryMissionType | null;
  repoImportRef: React.MutableRefObject<RepoReviewResponse | null>;
  readFilesAsText: (fileList: File[]) => Promise<string>;
  setError: React.Dispatch<React.SetStateAction<string | null>>;
}

export function useChatWorkflow({
  input,
  setInput,
  files,
  messages,
  setMessages,
  contract,
  setContract,
  clarificationPrompt,
  setClarificationPrompt,
  continuationContext,
  qcBlockerContext,
  setQcBlockerContext,
  preferredOfficialType,
  repoImportRef,
  readFilesAsText,
  setError,
}: UseChatWorkflowParams) {
  const router = useRouter();
  const mountedRef = useRef(true);
  const thinkingRef = useRef(false);
  const pmAbortRef = useRef<AbortController | null>(null);
  const [thinking, setThinking] = useState(false);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      thinkingRef.current = false;
      pmAbortRef.current?.abort();
      pmAbortRef.current = null;
    };
  }, []);

  const submitQcBlockerDecision = useCallback(
    async (operatorDecision: string, selectedOptions: Record<string, string> = {}) => {
      if (!qcBlockerContext || thinkingRef.current) return;
      const targetMissionId = qcBlockerContext.missionId;
      thinkingRef.current = true;
      setError(null);
      setThinking(true);
      const timestamp = new Date().toISOString();
      setMessages((current) => [
        ...current,
        { id: makeId("user"), role: "user", text: operatorDecision, ts: timestamp },
      ]);
      try {
        await resolveMissionQcBlock(targetMissionId, {
          operator_decision: operatorDecision,
          selected_options: selectedOptions,
        });
        if (!mountedRef.current) return;
        setMessages((current) => [
          ...current,
          {
            id: makeId("pm-qc-resumed"),
            role: "pm",
            text: "Decision recorded — dispatching the specialist and RQCA agents to research, repair, and re-verify the build.",
            ts: new Date().toISOString(),
          },
        ]);
        setClarificationPrompt(null);
        setQcBlockerContext(null);
        setInput("");
        router.push(`/missions/detail?id=${encodeURIComponent(targetMissionId)}&stay=1`);
      } catch (resolveErr) {
        if (!mountedRef.current) return;
        const msg = operatorRecoveryMessage(
          resolveErr instanceof Error
            ? resolveErr.message
            : "Unable to resume blocked mission.",
        );
        setError(msg);
      } finally {
        thinkingRef.current = false;
        if (mountedRef.current) {
          setThinking(false);
        }
      }
    },
    [
      qcBlockerContext,
      router,
      setClarificationPrompt,
      setError,
      setInput,
      setMessages,
      setQcBlockerContext,
    ],
  );

  const sendMessage = useCallback(
    async (messageOverride?: string) => {
      if (thinkingRef.current) return;
      const normalized = sanitizeUserText(messageOverride ?? input);
      if (normalized.length < 3) {
        setError("Enter at least 3 characters to continue.");
        return;
      }
      if (qcBlockerContext) {
        await submitQcBlockerDecision(normalized);
        return;
      }

      thinkingRef.current = true;
      pmAbortRef.current?.abort();
      const abortController = new AbortController();
      pmAbortRef.current = abortController;
      setError(null);
      setClarificationPrompt(null);
      setThinking(true);
      const timestamp = new Date().toISOString();
      const contextContract = contract ?? clarificationPrompt?.contract ?? null;

      const userText =
        files.length > 0
          ? `${normalized}\n\nAttached files: ${files.map((item) => item.name).join(", ")}`
          : normalized;
      const nextUserMessage: ChatMessage = {
        id: makeId("user"),
        role: "user",
        text: userText,
        ts: timestamp,
      };

      setMessages((current) => [...current, nextUserMessage]);

      try {
        const sourceCode =
          repoImportRef.current?.source_code || (await readFilesAsText(files));
        if (!mountedRef.current || abortController.signal.aborted) return;
        const detected = detectLanguages(files);
        const conversationContext = buildPmConversationContext({
          messages,
          nextUserMessage,
          contract: contextContract,
          files,
          continuation: continuationContext,
        });
        const launchPrompt = buildFullLaunchPrompt(messages, nextUserMessage);
        let acknowledgement = "Request received. I have prepared a feature contract.";
        let generatedContract: DisplayFeatureContract;
        let blocksLaunchForClarification = false;
        let pendingClarifyingQuestions: string[] = [];
        let pendingStructuredQuestions: NonNullable<ClarificationPrompt["structured"]> = [];
        let pmPreviewError: unknown = null;
        try {
          const pmPreview = await createPmFeatureContract(
            {
              prompt: normalized,
              mission_type:
                preferredOfficialType ??
                (repoImportRef.current
                  ? officialMissionTypeFromIntent(normalized)
                  : undefined),
              workspace_id: repoImportRef.current?.repository.workspace_id ?? undefined,
              conversation_context: conversationContext,
              user_intent: conversationContext.user_intent,
              source_code: sourceCode || undefined,
              requestedTargetLanguage: inferRequestedTargetLanguage({
                prompt: launchPrompt,
                filePaths: files.map((file) => file.name),
              }),
            },
            abortController.signal,
          );
          if (!mountedRef.current || abortController.signal.aborted) return;
          const featureContract = pmPreview.feature_contract;
          const clarifyingQuestions = featureContract.clarifying_questions ?? [];
          pendingClarifyingQuestions = clarifyingQuestions;
          pendingStructuredQuestions = featureContract.clarifying_questions_structured ?? [];
          const needsClarification =
            featureContract.intake_status === "needs_clarification" ||
            (typeof featureContract.ambiguity_score === "number" &&
              featureContract.ambiguity_score >= 0.7);
          blocksLaunchForClarification = needsClarification && clarifyingQuestions.length > 0;
          const conversationalReply =
            typeof featureContract.conversational_reply === "string"
              ? featureContract.conversational_reply.trim()
              : "";
          if (needsClarification && clarifyingQuestions.length > 0) {
            acknowledgement = [
              conversationalReply ||
                `I drafted an initial feature contract for "${featureContract.title || "New Mission"}".`,
              !conversationalReply && featureContract.summary
                ? `\n${featureContract.summary}\n`
                : "",
              "Before launching the factory, please review these key product decisions:",
              ...clarifyingQuestions.map((question, index) => `${index + 1}. ${question}`),
              "\nYou can select options in the PM Clarification panel, proceed with the recommended defaults, or inspect the full SOW in the studio pane.",
            ]
              .filter(Boolean)
              .join("\n");
          } else {
            acknowledgement = [
              conversationalReply ||
                `I drafted a feature contract for review: **${featureContract.title || "New Mission"}**`,
              !conversationalReply ? featureContract.summary : "",
              featureContract.acceptance_criteria &&
              featureContract.acceptance_criteria.length > 0
                ? `Key Acceptance Criteria:\n${featureContract.acceptance_criteria
                    .slice(0, 4)
                    .map((c, i) => `${i + 1}. ${c}`)
                    .join("\n")}`
                : "",
              "Please review the full Statement of Work in the studio pane. Click 'Accept SOW and start' to begin execution.",
            ]
              .filter(Boolean)
              .join("\n\n");
          }
          generatedContract = {
            title: featureContract.title || "New Mission",
            languages:
              featureContract.target_languages.length > 0
                ? featureContract.target_languages.join(", ")
                : detected,
            scope: featureContract.summary || summarizeScope(normalized),
            estimatedDuration: formatFactoryTime(featureContract),
            outOfScope: featureContract.out_of_scope ?? [],
            deliverables: (featureContract.deliverables ?? []).map((item) =>
              typeof item === "string" ? item : item.name,
            ),
            acceptance: featureContract.acceptance_criteria ?? [],
            assumptions: featureContract.assumptions ?? [],
            risks: featureContract.risk_notes ?? [],
            functionalRequirements: featureContract.functional_requirements ?? [],
            nonFunctionalRequirements: featureContract.non_functional_requirements ?? [],
            engagementType: officialMissionTypeFromRepoChoice(
              featureContract.engagement_type ||
                preferredOfficialType ||
                (repoImportRef.current
                  ? officialMissionTypeFromIntent(normalized)
                  : "BUILD_NEW"),
            ),
            baselinePolicy: featureContract.baseline_policy,
            slices: Array.isArray(featureContract.slices)
              ? featureContract.slices
              : undefined,
            targetVersions: featureContract.target_versions,
            recommendedTargetLanguage: featureContract.recommended_target_language,
            likelyUsd: featureContract.cost_estimate?.likely_usd,
            highUsd: featureContract.cost_estimate?.high_usd,
            capUsd: featureContract.cost_estimate?.cap_usd,
            pricingKnown: featureContract.cost_estimate?.pricing_known,
            minutesLow:
              featureContract.cost_estimate?.estimated_minutes_low ??
              featureContract.timeline?.estimated_minutes_low,
            minutesHigh:
              featureContract.cost_estimate?.estimated_minutes_high ??
              featureContract.timeline?.estimated_minutes_high,
            rawContract: Object.fromEntries(Object.entries(featureContract)),
            launchPrompt,
            source: pmPreview.source,
            degraded:
              featureContract.degraded === true || pmPreview.source === "fallback",
            degradedReason: featureContract.degraded_reason,
            modelProvider: pmPreview.model_provider ?? featureContract.model_provider ?? null,
            model: pmPreview.model ?? featureContract.model ?? null,
            conversationContext,
            userIntent: conversationContext.user_intent,
          };
        } catch (contractError) {
          if (abortController.signal.aborted) {
            return;
          }
          // Do not substitute a Builder preview dressed up as a contract: it is a
          // different system, has no SOW, and hid the real failure (usually a
          // timeout). Say what happened; the message stays in the box to retry.
          pmPreviewError = contractError;
          throw new Error(
            `the PM Agent could not draft a Statement of Work (${errorMessage(pmPreviewError)}). ` +
              "Your message is still in the box — press Send to try again.",
          );
        }

        if (!mountedRef.current || abortController.signal.aborted) return;
        setMessages((current) => [
          ...current,
          {
            id: makeId("pm"),
            role: "pm",
            text: acknowledgement,
            ts: new Date().toISOString(),
          },
        ]);
        setClarificationPrompt(
          blocksLaunchForClarification
            ? buildClarificationPrompt(
                pendingClarifyingQuestions,
                generatedContract,
                pendingStructuredQuestions,
              )
            : null,
        );
        setContract(generatedContract);
        setInput("");
      } catch (requestError) {
        if (!mountedRef.current || abortController.signal.aborted) return;
        const rawMessage =
          requestError instanceof Error
            ? requestError.message
            : "Unable to reach PM services.";
        const message = operatorRecoveryMessage(rawMessage);
        setMessages((current) => [
          ...current,
          {
            id: makeId("pm-error"),
            role: "pm",
            text: `I could not process that request right now: ${message}`,
            ts: new Date().toISOString(),
          },
        ]);
        setError(message);
      } finally {
        if (pmAbortRef.current === abortController) {
          pmAbortRef.current = null;
          thinkingRef.current = false;
        }
        if (mountedRef.current) {
          setThinking(false);
        }
      }
    },
    [
      clarificationPrompt,
      continuationContext,
      contract,
      files,
      input,
      messages,
      preferredOfficialType,
      qcBlockerContext,
      readFilesAsText,
      repoImportRef,
      setClarificationPrompt,
      setContract,
      setError,
      setInput,
      setMessages,
      submitQcBlockerDecision,
    ],
  );

  const handleEditClarificationAnswers = useCallback(() => {
    if (!clarificationPrompt) return;
    setInput(clarificationEditTemplate(clarificationPrompt));
  }, [clarificationPrompt, setInput]);

  const handleProceedWithClarificationDefaults = useCallback(async () => {
    if (!clarificationPrompt) return;
    if (qcBlockerContext) {
      const selected: Record<string, string> = {};
      (clarificationPrompt.structured ?? []).forEach((q, idx) => {
        selected[q.id || `qc_decision_${idx + 1}`] =
          clarificationPrompt.defaults[idx] || q.recommended_default;
      });
      await submitQcBlockerDecision(
        clarificationAnswersText(clarificationPrompt),
        selected,
      );
      return;
    }
    await sendMessage(clarificationAnswersText(clarificationPrompt));
  }, [clarificationPrompt, qcBlockerContext, sendMessage, submitQcBlockerDecision]);

  const handleSubmitClarificationAnswers = useCallback(
    async (selectedAnswers: Record<number, string>) => {
      if (!clarificationPrompt) return;
      if (qcBlockerContext) {
        const selected: Record<string, string> = {};
        (clarificationPrompt.structured ?? []).forEach((q, idx) => {
          selected[q.id || `qc_decision_${idx + 1}`] =
            selectedAnswers[idx]?.trim() ||
            clarificationPrompt.defaults[idx] ||
            q.recommended_default;
        });
        await submitQcBlockerDecision(
          buildSelectedClarificationAnswersText(clarificationPrompt, selectedAnswers),
          selected,
        );
        return;
      }
      await sendMessage(
        buildSelectedClarificationAnswersText(clarificationPrompt, selectedAnswers),
      );
    },
    [clarificationPrompt, qcBlockerContext, sendMessage, submitQcBlockerDecision],
  );

  return {
    thinking,
    sendMessage,
    handleEditClarificationAnswers,
    handleProceedWithClarificationDefaults,
    handleSubmitClarificationAnswers,
  };
}

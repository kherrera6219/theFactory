"use client";

import Link from "next/link";

import { hasRecoverableContinuationBaseline } from "../chat-helpers";
import type {
  ClarificationPrompt,
  ContinuationContext,
  DisplayFeatureContract,
} from "../chat-types";
import type { QcBlockerContext } from "../hooks/useChatBootstrap";

export interface ChatStatusBannersProps {
  continuationContext: ContinuationContext | null;
  contract: DisplayFeatureContract | null;
  clarificationPrompt: ClarificationPrompt | null;
  qcBlockerContext: QcBlockerContext | null;
  thinking: boolean;
  launching: boolean;
  resetConversation: () => void;
  confirmAndLaunch: () => Promise<void>;
}

export function ChatStatusBanners({
  continuationContext,
  contract,
  clarificationPrompt,
  qcBlockerContext,
  thinking,
  launching,
  resetConversation,
  confirmAndLaunch,
}: ChatStatusBannersProps) {
  return (
    <>
      {continuationContext && !hasRecoverableContinuationBaseline(continuationContext) && (
        <div
          className="warning-box"
          role="alert"
          style={{
            display: "flex",
            justifyContent: "space-between",
            alignItems: "center",
            gap: "12px",
            flexWrap: "wrap",
          }}
        >
          <span>
            Prior mission <strong>{continuationContext.missionId}</strong> (
            {continuationContext.state}) produced no output folder or build artifacts. Paste
            the full product specification below or start a new chat before launching —
            continuing with an empty baseline will generate a placeholder recovery console
            instead of your app.
          </span>
          <button type="button" className="secondary-button" onClick={resetConversation}>
            Start Fresh Chat
          </button>
        </div>
      )}

      {contract && !clarificationPrompt && !thinking && (
        <div
          className="sow-ready-banner"
          role="status"
          aria-label="Statement of Work ready"
        >
          <div>
            <strong>Statement of Work Ready</strong>
            <div className="muted" style={{ fontSize: "0.82rem" }}>
              {contract.title}
              {contract.pricingKnown && contract.likelyUsd != null
                ? ` · Likely $${contract.likelyUsd.toFixed(2)}`
                : ""}
            </div>
          </div>
          <div className="inline-actions">
            <button
              type="button"
              onClick={() => void confirmAndLaunch()}
              disabled={
                launching ||
                Boolean(contract.changeOrderDiff?.stale_base) ||
                (!hasRecoverableContinuationBaseline(continuationContext) &&
                  /mission recovery\s*(&|and)\s*scoping/i.test(contract.title || "")) ||
                (contract.outOfScope.length === 0 && !contract.degraded)
              }
            >
              {launching ? "Launching..." : "Accept SOW & Start Mission"}
            </button>
            <button
              type="button"
              className="secondary-button"
              onClick={() => {
                document
                  .getElementById("chat-sow-panel")
                  ?.scrollIntoView({ behavior: "smooth", block: "start" });
              }}
            >
              View SOW
            </button>
          </div>
        </div>
      )}

      {qcBlockerContext && (
        <div
          className="warning-box"
          role="status"
          style={{
            display: "flex",
            justifyContent: "space-between",
            alignItems: "center",
            gap: "12px",
            flexWrap: "wrap",
          }}
        >
          <span>
            Resolving QC blocker for <strong>{qcBlockerContext.title}</strong> (
            {qcBlockerContext.resolution.gate}).
          </span>
          <Link
            href={`/missions/detail?id=${encodeURIComponent(qcBlockerContext.missionId)}&stay=1`}
            className="secondary-button shell-link-button"
          >
            View Mission Diagnostics
          </Link>
        </div>
      )}
    </>
  );
}

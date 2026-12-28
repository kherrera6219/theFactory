"use client";

import Link from "next/link";

import { ErrorRecoveryCard } from "../../../../components/error-recovery-card";
import { useLocale } from "../../../../components/locale-provider";
import { OperatorAuthErrorAction } from "../../../../components/operator-auth-error-action";
import { missionApiUrl } from "../../../../lib/api-client";
import type { QcBlockerResolution } from "../../../../lib/mission-status";
import type {
  MissionBuildArtifactRecord,
  MissionChainTrace,
  MissionRecord,
} from "../../../../lib/types";
import {
  collectDeliveryQualityWarnings,
  formatDeliverySummaryText,
} from "../detail-helpers";

export interface MissionStatusBannersProps {
  missionId: string;
  mission: MissionRecord | null;
  chainTrace: MissionChainTrace | null;
  generatedCodeArtifact: MissionBuildArtifactRecord | null;
  error: string | null;
  actionError: string | null;
  pausedMonitor: boolean;
  blockInfo: { gate: string; reason: string } | null;
  qcResolution: QcBlockerResolution | null;
  resolvingQc: boolean;
  triggerAutoQcRepair: () => Promise<void>;
  onRetryLoad?: () => void;
}

export function MissionStatusBanners({
  missionId,
  mission,
  chainTrace,
  generatedCodeArtifact,
  error,
  actionError,
  pausedMonitor,
  blockInfo,
  qcResolution,
  resolvingQc,
  triggerAutoQcRepair,
  onRetryLoad,
}: MissionStatusBannersProps) {
  const { t } = useLocale();
  const deliverySummary = chainTrace?.delivery_summary ?? null;
  const missionMeta = (mission?.metadata as Record<string, unknown> | undefined) ?? undefined;
  const deliveryWarnings =
    mission?.state === "COMPLETE" && deliverySummary
      ? collectDeliveryQualityWarnings(missionMeta)
      : [];

  return (
    <>
      {error && !mission ? (
        <ErrorRecoveryCard
          headingLevel="h2"
          title={t("missionDetail.title")}
          message={error}
          whatYouCanDo="Verify the local runtime gateway is reachable, then retry loading mission diagnostics."
          onRetry={onRetryLoad}
          retryLabel={t("common.retry")}
        />
      ) : error ? (
        <div className="error-box">
          {error}
          <OperatorAuthErrorAction error={error} />
        </div>
      ) : null}
      {actionError && (
        <div className="error-box">
          {actionError}
          <OperatorAuthErrorAction error={actionError} />
        </div>
      )}
      {pausedMonitor && (
        <p className="warning-box">
          Live refresh paused locally. Click &quot;{t("missionDetail.resumeMonitor")}&quot; to continue.
        </p>
      )}
      {blockInfo && blockInfo.gate !== "Spend cap" && mission && (
        <section
          className="warning-box"
          role="status"
          aria-label="QC Blocker Resolution"
          data-testid="qc-blocker-cta-banner"
          style={{ display: "grid", gap: "8px" }}
        >
          <div>
            <strong>Blocked at {blockInfo.gate}:</strong>{" "}
            {qcResolution?.diagnosisSummary ?? blockInfo.reason}
          </div>
          {qcResolution && qcResolution.rootCauses.length > 0 && (
            <ul style={{ margin: 0, paddingLeft: "1.2rem" }}>
              {qcResolution.rootCauses.slice(0, 4).map((cause, idx) => (
                <li key={idx}>{cause}</li>
              ))}
            </ul>
          )}
          <div className="inline-actions">
            <Link
              href={`/chat?resolveBlockedMissionId=${encodeURIComponent(mission.mission_id)}`}
              className="primary-button shell-link-button"
            >
              {t("missionDetail.resolveBlockerCta")}
            </Link>
            {qcResolution && (
              <button
                type="button"
                className="secondary-button"
                onClick={() => void triggerAutoQcRepair()}
                disabled={resolvingQc}
              >
                {resolvingQc ? t("missionDetail.dispatchingAgents") : t("missionDetail.autoRepairCta")}
              </button>
            )}
          </div>
        </section>
      )}
      {Boolean(
        chainTrace?.delivery_summary?.degraded || missionMeta?.generation_degraded,
      ) && (
        <p className="warning-box" role="status">
          Degraded fallback path detected: specialist generation used fallback output
          {missionMeta?.generation_degraded_blocked
            ? " and completion was blocked by MISSION_FALLBACK_POLICY."
            : " (marked degraded for transparency)."}
        </p>
      )}

      {mission?.state === "COMPLETE" && deliverySummary && (
        <section className="delivery-banner" aria-label="Mission delivery summary">
          <div>
            <p className="eyebrow">Delivered</p>
            <h2>{deliverySummary.delivery_title}</h2>
            <p>{formatDeliverySummaryText(deliverySummary.delivery_summary)}</p>
            {deliveryWarnings.length > 0 && (
              <p
                className="warning-box"
                role="status"
                style={{
                  marginTop: "0.4rem",
                  padding: "0.35rem 0.6rem",
                  fontSize: "0.82rem",
                }}
              >
                Note: {deliveryWarnings.join(" · ")}. Review Requirement Receipts in Output
                before deploying.
              </p>
            )}
            {deliverySummary.usage_notes && (
              <p className="muted">{deliverySummary.usage_notes}</p>
            )}
          </div>
          <div className="delivery-banner-actions">
            {generatedCodeArtifact && (
              <>
                <Link
                  href={`/missions/output?id=${encodeURIComponent(missionId)}`}
                  className="primary-button shell-link-button"
                >
                  View Generated Code
                </Link>
                <a
                  className="secondary-button shell-link-button"
                  href={missionApiUrl(
                    `/v1/missions/${encodeURIComponent(missionId)}/artifact?artifact_type=generated_code`,
                  )}
                >
                  Download
                </a>
              </>
            )}
            {!generatedCodeArtifact && deliverySummary.primary_artifact_type && (
              <span className="muted">{deliverySummary.primary_artifact_type}</span>
            )}
          </div>
        </section>
      )}
    </>
  );
}

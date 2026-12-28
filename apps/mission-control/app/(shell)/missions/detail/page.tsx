"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useMemo, useState } from "react";

import { ErrorBoundary } from "../../../components/error-boundary";
import { useLocale } from "../../../components/locale-provider";
import { PageHeader } from "../../../components/page-header";
import { SkeletonLoader } from "../../../components/skeleton-loader";
import { completionBlockReason, missionDisplayState } from "../../../lib/mission-status";
import { MissionDetailTabs } from "./components/MissionDetailTabs";
import { MissionHeaderTitle } from "./components/MissionHeaderTitle";
import { MissionPhaseStepper } from "./components/MissionPhaseStepper";
import { MissionStatusBanners } from "./components/MissionStatusBanners";
import type { MissionDetailTab } from "./detail-helpers";
import { useMissionDetailActions } from "./hooks/useMissionDetailActions";
import { useMissionDetailStream } from "./hooks/useMissionDetailStream";
import { MissionProgressPanel } from "./panels";

function MissionDetailPageContent() {
  const { t } = useLocale();
  const searchParams = useSearchParams();
  const missionId = searchParams.get("id") ?? "";
  const stayOnDetail = searchParams.get("stay") === "1";
  const [activeTab, setActiveTab] = useState<MissionDetailTab>("execution");

  const {
    mission,
    setMission,
    events,
    logicNodes,
    chainTrace,
    activeAgents,
    auditReports,
    loading,
    refreshing,
    pausedMonitor,
    error,
    lastUpdatedAt,
    transportMode,
    streamEventsSeen,
    streamErrors,
    pollFallbackTicks,
    tokenUsage,
    isTerminal,
    loadDetails,
    pauseMonitor,
    verifiedCount,
    phaseDescriptor,
    lifecycleEngine,
    avgConfidence,
    activePhaseElapsedLabel,
  } = useMissionDetailStream(missionId);

  const {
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
  } = useMissionDetailActions({
    missionId,
    stayOnDetail,
    mission,
    setMission,
    loadDetails,
  });

  const phaseIndex = phaseDescriptor.phaseIndex;
  const phaseName = phaseDescriptor.phaseName;
  const phaseLabel = phaseDescriptor.model === "v2" ? "Mission phase" : "Smelt phase";
  const phaseStepperTitle =
    phaseDescriptor.model === "v2" ? "Mission Phase Stepper" : "Smelt-Cycle Phase Stepper";
  const phaseStepperAriaLabel =
    phaseDescriptor.model === "v2" ? "Mission flow phases" : "Smelt cycle phases";

  const buildArtifacts = useMemo(() => chainTrace?.build_artifacts ?? [], [chainTrace]);
  const generatedCodeArtifact = useMemo(
    () => buildArtifacts.find((artifact) => artifact.artifact_type === "generated_code") ?? null,
    [buildArtifacts],
  );
  const featureContract = chainTrace?.feature_contract ?? null;
  const missionCharter = chainTrace?.mission_charter ?? null;

  return (
    <div className="page shell-page">
      <PageHeader
        eyebrow={t("missionDetail.eyebrow")}
        title={
          mission ? (
            <MissionHeaderTitle
              mission={mission}
              editingName={editingName}
              setEditingName={setEditingName}
              nameInput={nameInput}
              setNameInput={setNameInput}
              nameSaving={nameSaving}
              nameInputRef={nameInputRef}
              startEditName={startEditName}
              saveName={saveName}
            />
          ) : (
            t("missionDetail.title")
          )
        }
        description={
          mission
            ? (() => {
                const block = completionBlockReason(mission);
                return block
                  ? `Blocked by ${block.gate.toLowerCase()}: ${block.reason}`
                  : `Status ${missionDisplayState(mission)}. Phases, agents, artifacts, and events for this mission.`;
              })()
            : t("missionDetail.loading")
        }
        actions={
          <div className="inline-actions">
            <Link href="/missions" className="secondary-button shell-link-button">
              {t("missionDetail.backToMissions")}
            </Link>
            {mission && (
              <Link
                href={`/chat?continueMissionId=${encodeURIComponent(mission.mission_id)}`}
                className="secondary-button shell-link-button"
              >
                {t("missionDetail.continueWithPm")}
              </Link>
            )}
            <button
              type="button"
              className="secondary-button"
              data-testid="mission-detail-refresh"
              disabled={refreshing}
              onClick={() => void loadDetails({ manual: true })}
              title="Refresh mission status, file progress, and token spend now"
            >
              {refreshing ? t("missionDetail.refreshing") : t("missionDetail.refresh")}
            </button>
            {/* A finished mission has nothing to pause or cancel: show its state
                instead of disabled controls that still looked clickable. */}
            {!mission || isTerminal ? null : (
              <>
                <button
                  type="button"
                  className="secondary-button"
                  title="Toggle live refresh without affecting backend execution"
                  onClick={pauseMonitor}
                >
                  {pausedMonitor ? t("missionDetail.resumeMonitor") : t("missionDetail.pauseMonitor")}
                </button>
                <button
                  type="button"
                  className="danger-button"
                  onClick={() => void cancelMission()}
                >
                  {t("missionDetail.cancelMission")}
                </button>
              </>
            )}
          </div>
        }
      />

      <MissionStatusBanners
        missionId={missionId}
        mission={mission}
        chainTrace={chainTrace}
        generatedCodeArtifact={generatedCodeArtifact}
        error={error}
        actionError={actionError}
        pausedMonitor={pausedMonitor}
        blockInfo={blockInfo}
        qcResolution={qcResolution}
        resolvingQc={resolvingQc}
        triggerAutoQcRepair={triggerAutoQcRepair}
        onRetryLoad={() => void loadDetails({ manual: true })}
      />

      {loading && !mission && !error ? (
        <SkeletonLoader variant="panel" lines={4} label={t("missionDetail.loading")} />
      ) : null}

      <ErrorBoundary>
        <MissionProgressPanel
          mission={mission}
          chainTrace={chainTrace}
          events={events}
          phaseLabel={phaseLabel}
          phaseName={phaseName}
          lastUpdatedAt={lastUpdatedAt}
          transportMode={transportMode}
          streamEventsSeen={streamEventsSeen}
          pollFallbackTicks={pollFallbackTicks}
          activeAgentCount={activeAgents.length}
          buildArtifactCount={buildArtifacts.length}
          plannedSlices={missionCharter?.slices ?? featureContract?.slices}
          tokenUsage={tokenUsage}
        />
      </ErrorBoundary>

      <MissionPhaseStepper
        mission={mission}
        loading={loading}
        phases={phaseDescriptor.phases}
        phaseIndex={phaseIndex}
        phaseStepperTitle={phaseStepperTitle}
        phaseStepperAriaLabel={phaseStepperAriaLabel}
        activePhaseElapsedLabel={activePhaseElapsedLabel}
      />

      <MissionDetailTabs
        missionId={missionId}
        activeTab={activeTab}
        setActiveTab={setActiveTab}
        loading={loading}
        mission={mission}
        events={events}
        logicNodes={logicNodes}
        chainTrace={chainTrace}
        activeAgents={activeAgents}
        auditReports={auditReports}
        tokenUsage={tokenUsage}
        buildArtifacts={buildArtifacts}
        generatedCodeArtifact={generatedCodeArtifact}
        lifecycleEngine={lifecycleEngine}
        phaseLabel={phaseLabel}
        phaseName={phaseName}
        phaseModel={phaseDescriptor.model}
        lastUpdatedAt={lastUpdatedAt}
        transportMode={transportMode}
        streamEventsSeen={streamEventsSeen}
        streamErrors={streamErrors}
        pollFallbackTicks={pollFallbackTicks}
        verifiedCount={verifiedCount}
        avgConfidence={avgConfidence}
        spendPaused={spendPaused}
        continuingSpend={continuingSpend}
        continueSpend={continueSpend}
      />
    </div>
  );
}

export default function MissionDetailPage() {
  return (
    <Suspense
      fallback={
        <div className="page shell-page">
          <SkeletonLoader variant="panel" lines={4} label="Loading mission details..." />
        </div>
      }
    >
      <MissionDetailPageContent />
    </Suspense>
  );
}

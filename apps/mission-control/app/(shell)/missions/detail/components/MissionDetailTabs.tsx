"use client";

import { useMemo } from "react";

import { ErrorBoundary } from "../../../../components/error-boundary";
import type { MissionPhaseModel } from "../../../../lib/smelt-cycle";
import type {
  MissionBuildArtifactRecord,
  LlmUsageSummary,
  MissionChainTrace,
  MissionEvent,
  MissionRecord,
  OperationsAgentRecord,
  OperationsAuditReportRecord,
  OperationsLogicNodeRecord,
} from "../../../../lib/types";
import {
  extractQuotedCostEstimate,
  MISSION_DETAIL_TABS,
  type MissionDetailTab,
} from "../detail-helpers";
import {
  ActiveAgentsPanel,
  AgentHarnessPanel,
  AimPanel,
  AuditEvidencePanel,
  ChainOfCommandTracePanel,
  CostPanel,
  DeliveryPanel,
  DependencyAbsorptionPanel,
  EquivalenceReportPanel,
  FusionPanel,
  GeneratedOutputPanel,
  KnowledgeLakePanel,
  LogicClustersPanel,
  LogicNodeProgressPanel,
  MissionCharterPanel,
  MissionContractPanel,
  MissionEventLogPanel,
  MissionSignalsPanel,
  PmFeatureContractPanel,
  PodGroupStandardsPanel,
  RouteProvenancePanel,
  RuntimeQcPanel,
  SecurityCompliancePanel,
} from "../panels";
import { DeepWikiTab } from "../../../projects/components/DeepWikiTab";
import { AgentActivationTimeline } from "./AgentActivationTimeline";

export interface MissionDetailTabsProps {
  missionId: string;
  activeTab: MissionDetailTab;
  setActiveTab: React.Dispatch<React.SetStateAction<MissionDetailTab>>;
  loading: boolean;
  mission: MissionRecord | null;
  events: MissionEvent[];
  logicNodes: OperationsLogicNodeRecord[];
  chainTrace: MissionChainTrace | null;
  activeAgents: OperationsAgentRecord[];
  auditReports: OperationsAuditReportRecord[];
  tokenUsage: LlmUsageSummary | null;
  buildArtifacts: MissionBuildArtifactRecord[];
  generatedCodeArtifact: MissionBuildArtifactRecord | null;
  lifecycleEngine: string;
  phaseLabel: string;
  phaseName: string;
  phaseModel: MissionPhaseModel;
  lastUpdatedAt: string | null;
  transportMode: "stream" | "poll" | "paused";
  streamEventsSeen: number;
  streamErrors: number;
  pollFallbackTicks: number;
  verifiedCount: number;
  avgConfidence: string;
  spendPaused: boolean;
  continuingSpend: boolean;
  continueSpend: () => Promise<void>;
}

export function MissionDetailTabs({
  missionId,
  activeTab,
  setActiveTab,
  loading,
  mission,
  events,
  logicNodes,
  chainTrace,
  activeAgents,
  auditReports,
  tokenUsage,
  buildArtifacts,
  generatedCodeArtifact,
  lifecycleEngine,
  phaseLabel,
  phaseName,
  phaseModel,
  lastUpdatedAt,
  transportMode,
  streamEventsSeen,
  streamErrors,
  pollFallbackTicks,
  verifiedCount,
  avgConfidence,
  spendPaused,
  continuingSpend,
  continueSpend,
}: MissionDetailTabsProps) {
  const featureContract = chainTrace?.feature_contract ?? null;
  const missionCharter = chainTrace?.mission_charter ?? null;
  const missionContract = chainTrace?.mission_contract ?? null;
  const logicClusters = chainTrace?.logic_clusters?.clusters ?? [];
  const podGroupStandards = useMemo(
    () => Object.entries(chainTrace?.pod_group_standards ?? {}),
    [chainTrace],
  );
  const fetchResult = chainTrace?.fetch_result ?? null;
  const applicationIntelligenceMap = chainTrace?.application_intelligence_map ?? null;
  const equivalenceReport = chainTrace?.equivalence_report ?? null;
  const securityComplianceReport = chainTrace?.security_compliance_report ?? null;
  const dependencyInventory = chainTrace?.dependency_inventory ?? null;
  const dependencyClassificationReport =
    chainTrace?.dependency_classification_report ?? null;
  const dependencyAbsorptionReport = chainTrace?.dependency_absorption_report ?? null;
  const depabsExecution = chainTrace?.depabs_execution ?? null;
  const sbomDelta = chainTrace?.sbom_delta ?? null;
  const dependencySurvivalJustifications = useMemo(
    () => chainTrace?.dependency_survival_justifications ?? [],
    [chainTrace],
  );
  const testdataManifest = chainTrace?.testdata_manifest ?? null;
  const runtimeQcReport = chainTrace?.runtime_qc_report ?? null;
  const masterLogicStream = chainTrace?.master_logic_stream ?? null;

  const hasDependencyArtifacts = Boolean(
    dependencyInventory || dependencyClassificationReport || dependencyAbsorptionReport,
  );
  const hasAimArtifact = Boolean(applicationIntelligenceMap);
  const hasFusionArtifact = Boolean(masterLogicStream);
  const hasKnowledgeArtifact = Boolean(fetchResult);
  const hasSkippedOptionalStages =
    !hasAimArtifact || !hasDependencyArtifacts || !hasFusionArtifact || !hasKnowledgeArtifact;

  const missionMeta = (mission?.metadata as Record<string, unknown> | undefined) ?? null;
  const agentActivations = Array.isArray(missionMeta?.agent_activations)
    ? (missionMeta.agent_activations as Array<Record<string, unknown>>)
    : [];

  return (
    <>
      {/* Phase 2B — Tabbed progressive disclosure replacing the flat 22-panel grid */}
      <div className="mission-tabs" role="tablist" aria-label="Mission detail sections">
        {MISSION_DETAIL_TABS.map((tab) => (
          <button
            key={tab}
            type="button"
            role="tab"
            aria-selected={activeTab === tab}
            aria-controls={`tab-panel-${tab}`}
            className={`mission-tab${activeTab === tab ? " active" : ""}`}
            onClick={() => setActiveTab(tab)}
          >
            {tab.charAt(0).toUpperCase() + tab.slice(1)}
          </button>
        ))}
      </div>

      {/* Execution tab — live signals, node progress, active agents */}
      <div
        id="tab-panel-execution"
        role="tabpanel"
        aria-labelledby="tab-execution"
        hidden={activeTab !== "execution"}
        className="mission-tab-panels"
      >
        <ErrorBoundary>
          <MissionSignalsPanel
            loading={loading}
            mission={mission}
            chainTrace={chainTrace}
            lifecycleEngine={lifecycleEngine}
            phaseLabel={phaseLabel}
            phaseName={phaseName}
            lastUpdatedAt={lastUpdatedAt}
            transportMode={transportMode}
            streamEventsSeen={streamEventsSeen}
            streamErrors={streamErrors}
            pollFallbackTicks={pollFallbackTicks}
          />
        </ErrorBoundary>
        <ErrorBoundary>
          <LogicNodeProgressPanel
            missionId={missionId}
            missionType={chainTrace?.mission_type ?? missionContract?.mission_type ?? null}
            logicNodes={logicNodes}
            verifiedCount={verifiedCount}
            avgConfidence={avgConfidence}
          />
        </ErrorBoundary>
        <ErrorBoundary>
          <ChainOfCommandTracePanel chainTrace={chainTrace} />
        </ErrorBoundary>
        <ErrorBoundary>
          <ActiveAgentsPanel activeAgents={activeAgents} />
        </ErrorBoundary>
        <ErrorBoundary>
          <CostPanel
            tokenUsage={tokenUsage}
            onContinueSpend={spendPaused ? continueSpend : undefined}
            continuingSpend={continuingSpend}
            quoted={extractQuotedCostEstimate(featureContract, mission)}
          />
        </ErrorBoundary>
      </div>

      {/* Agents tab — per-mission agent activation timeline and live LLM invocations */}
      <div
        id="tab-panel-agents"
        role="tabpanel"
        aria-labelledby="tab-agents"
        hidden={activeTab !== "agents"}
        className="mission-tab-panels"
      >
        <ErrorBoundary>
          <ActiveAgentsPanel activeAgents={activeAgents} />
        </ErrorBoundary>
        <AgentActivationTimeline mission={mission} tokenUsage={tokenUsage} />
      </div>

      {/* Artifacts tab — generated output, build artifacts, quality gates, and optional/brownfield stages */}
      <div
        id="tab-panel-artifacts"
        role="tabpanel"
        aria-labelledby="tab-artifacts"
        hidden={activeTab !== "artifacts"}
        className="mission-tab-panels"
      >
        <ErrorBoundary>
          <GeneratedOutputPanel
            missionId={missionId}
            generatedCodeArtifact={generatedCodeArtifact}
          />
        </ErrorBoundary>
        <ErrorBoundary>
          <DeliveryPanel
            missionId={missionId}
            buildArtifacts={buildArtifacts}
            missionMetadata={missionMeta}
            plannedSlices={missionCharter?.slices ?? featureContract?.slices ?? null}
            missionState={mission?.state ?? null}
          />
        </ErrorBoundary>
        <ErrorBoundary>
          <AgentHarnessPanel activations={agentActivations} />
        </ErrorBoundary>
        <ErrorBoundary>
          <RuntimeQcPanel
            runtimeQcReport={runtimeQcReport}
            testdataManifest={testdataManifest}
            deltaAuditGate={missionMeta?.delta_audit_gate ?? null}
          />
        </ErrorBoundary>
        <ErrorBoundary>
          <EquivalenceReportPanel equivalenceReport={equivalenceReport} />
        </ErrorBoundary>
        <ErrorBoundary>
          <SecurityCompliancePanel securityComplianceReport={securityComplianceReport} />
        </ErrorBoundary>
        <ErrorBoundary>
          <AuditEvidencePanel auditReports={auditReports} />
        </ErrorBoundary>
        {hasDependencyArtifacts && (
          <ErrorBoundary>
            <DependencyAbsorptionPanel
              dependencyInventory={dependencyInventory}
              dependencyClassificationReport={dependencyClassificationReport}
              dependencyAbsorptionReport={dependencyAbsorptionReport}
              depabsExecution={depabsExecution}
              sbomDelta={sbomDelta}
              dependencySurvivalJustifications={dependencySurvivalJustifications}
            />
          </ErrorBoundary>
        )}
        {hasAimArtifact && (
          <ErrorBoundary>
            <AimPanel applicationIntelligenceMap={applicationIntelligenceMap} />
          </ErrorBoundary>
        )}
        <ErrorBoundary>
          <DeepWikiTab key={missionId} missionId={missionId} />
        </ErrorBoundary>
        {hasFusionArtifact && (
          <ErrorBoundary>
            <FusionPanel masterLogicStream={masterLogicStream} />
          </ErrorBoundary>
        )}
        {hasKnowledgeArtifact && (
          <ErrorBoundary>
            <KnowledgeLakePanel fetchResult={fetchResult} />
          </ErrorBoundary>
        )}
        {hasSkippedOptionalStages && (
          <details className="skipped-stages-drawer">
            <summary className="skipped-stages-summary">
              Optional / Skipped Pipeline Diagnostics
            </summary>
            <div className="skipped-stages-grid">
              {!hasAimArtifact && (
                <ErrorBoundary>
                  <AimPanel applicationIntelligenceMap={applicationIntelligenceMap} />
                </ErrorBoundary>
              )}
              {!hasDependencyArtifacts && (
                <ErrorBoundary>
                  <DependencyAbsorptionPanel
                    dependencyInventory={dependencyInventory}
                    dependencyClassificationReport={dependencyClassificationReport}
                    dependencyAbsorptionReport={dependencyAbsorptionReport}
                    depabsExecution={depabsExecution}
                    sbomDelta={sbomDelta}
                    dependencySurvivalJustifications={dependencySurvivalJustifications}
                  />
                </ErrorBoundary>
              )}
              {!hasFusionArtifact && (
                <ErrorBoundary>
                  <FusionPanel masterLogicStream={masterLogicStream} />
                </ErrorBoundary>
              )}
              {!hasKnowledgeArtifact && (
                <ErrorBoundary>
                  <KnowledgeLakePanel fetchResult={fetchResult} />
                </ErrorBoundary>
              )}
            </div>
          </details>
        )}
      </div>

      {/* Contracts tab — planning artifacts and specifications */}
      <div
        id="tab-panel-contracts"
        role="tabpanel"
        aria-labelledby="tab-contracts"
        hidden={activeTab !== "contracts"}
        className="mission-tab-panels"
      >
        <ErrorBoundary>
          <PmFeatureContractPanel featureContract={featureContract} />
        </ErrorBoundary>
        <ErrorBoundary>
          <MissionCharterPanel missionCharter={missionCharter} />
        </ErrorBoundary>
        <ErrorBoundary>
          <MissionContractPanel missionContract={missionContract} />
        </ErrorBoundary>
        <ErrorBoundary>
          <PodGroupStandardsPanel podGroupStandards={podGroupStandards} />
        </ErrorBoundary>
        <ErrorBoundary>
          <LogicClustersPanel logicClusters={logicClusters} />
        </ErrorBoundary>
        <ErrorBoundary>
          <RouteProvenancePanel chainTrace={chainTrace} />
        </ErrorBoundary>
      </div>

      {/* Events tab — mission event log */}
      <div
        id="tab-panel-events"
        role="tabpanel"
        aria-labelledby="tab-events"
        hidden={activeTab !== "events"}
        className="mission-tab-panels"
      >
        <ErrorBoundary>
          <MissionEventLogPanel events={events} model={phaseModel} />
        </ErrorBoundary>
      </div>
    </>
  );
}

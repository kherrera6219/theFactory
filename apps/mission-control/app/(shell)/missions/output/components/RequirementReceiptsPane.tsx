'use client';

import React from 'react';
import Link from 'next/link';

import { useLocale } from '../../../../components/locale-provider';
import { SkeletonLoader } from '../../../../components/skeleton-loader';
import {
  buildRequirementReceipts,
  extractGapAndSweepSummary,
  type GateTone,
  type ReceiptStatus,
} from '../../../../lib/requirement-receipts';
import type { MissionChainTrace, MissionRecord } from '../../../../lib/types';

interface RequirementReceiptsPaneProps {
  missionId: string;
  mission: MissionRecord | null;
  chainTrace: MissionChainTrace | null;
  loading?: boolean;
}

const TONE_CLASS: Record<GateTone, string> = {
  healthy: 'tone-text--healthy',
  warning: 'tone-text--warning',
  critical: 'tone-text--critical',
  neutral: 'tone-text--neutral',
};

const STATUS_BADGE: Record<ReceiptStatus, { label: string; toneClass: string }> = {
  verified: { label: 'Verified', toneClass: 'tone-text--healthy' },
  failed: { label: 'Failed', toneClass: 'tone-text--critical' },
  blocked: { label: 'Blocked', toneClass: 'tone-text--warning' },
  unverified: { label: 'Unverified', toneClass: 'tone-text--neutral' },
};

interface VisualAudioSummary {
  verdict: string;
  visualScore: number | null;
  uxJourneyScore: number | null;
  modernityGrade: string | null;
  captureMode: string | null;
  audioVerdict: string | null;
  muteControlDetected: boolean | null;
  userStoryCount: number;
  userJourneyCount: number;
  findings: string[];
  hasAudioAgent: boolean;
}

function asRecord(value: unknown): Record<string, unknown> | null {
  return value && typeof value === 'object' && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;
}

function asStringArray(value: unknown): string[] {
  if (!Array.isArray(value)) return [];
  return value.filter((item): item is string => typeof item === 'string' && item.trim().length > 0);
}

function asNumberOrNull(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) ? value : null;
}

function extractVisualAudioSummary(mission: MissionRecord | null): VisualAudioSummary | null {
  const meta = asRecord(mission?.metadata);
  if (!meta) return null;
  const report = asRecord(meta.visual_qc_report);
  const brief = asRecord(meta.visual_design_brief);
  const audioBrief = asRecord(meta.audio_design_brief);
  if (!report && !brief) return null;

  const briefStories = Array.isArray(brief?.user_stories) ? brief.user_stories.length : 0;
  const briefJourneys = Array.isArray(brief?.user_journeys) ? brief.user_journeys.length : 0;
  const findings = [
    ...asStringArray(report?.layout_defects),
    ...asStringArray(report?.journey_findings),
    ...asStringArray(report?.audio_findings),
  ].slice(0, 6);

  return {
    verdict: typeof report?.verdict === 'string' ? report.verdict.toUpperCase() : 'PLANNED',
    visualScore: asNumberOrNull(report?.visual_score),
    uxJourneyScore: asNumberOrNull(report?.ux_journey_score),
    modernityGrade: typeof report?.modernity_grade === 'string' ? report.modernity_grade : null,
    captureMode: typeof report?.capture_mode === 'string' ? report.capture_mode : null,
    audioVerdict: typeof report?.audio_verdict === 'string' ? report.audio_verdict.toUpperCase() : null,
    muteControlDetected:
      typeof report?.mute_control_detected === 'boolean' ? report.mute_control_detected : null,
    userStoryCount: asNumberOrNull(report?.user_story_count) ?? briefStories,
    userJourneyCount: asNumberOrNull(report?.user_journey_count) ?? briefJourneys,
    findings,
    hasAudioAgent: Boolean(report?.audio_agent_id || audioBrief),
  };
}

function verdictToneClass(verdict: string | null): string {
  switch ((verdict || '').toUpperCase()) {
    case 'PASS':
      return 'tone-text--healthy';
    case 'WARN':
    case 'PLANNED':
      return 'tone-text--warning';
    case 'FAIL':
    case 'MISSING':
      return 'tone-text--critical';
    default:
      return 'tone-text--neutral';
  }
}

interface GovernanceSummary {
  buildTierLabel: string | null;
  standardsCount: number;
  securityVerdict: string | null;
  highCriticalCount: number;
  docsPaths: string[];
  hasStandards: boolean;
  hasSecurity: boolean;
  hasDocs: boolean;
}

const BUILD_TIER_LABELS: Record<string, string> = {
  prototype_mvp: 'Prototype / MVP',
  full_v1: 'Full Working v1',
  enterprise_grade: 'Enterprise-Grade',
};

function extractGovernanceSummary(mission: MissionRecord | null): GovernanceSummary | null {
  const meta = asRecord(mission?.metadata);
  if (!meta) return null;
  const dossier = asRecord(meta.standards_dossier);
  const secSpec = asRecord(meta.security_architecture_spec);
  const secQc = asRecord(meta.security_qc_report);
  const docsPack = asRecord(meta.documentation_pack);
  const rawTier = typeof meta.build_tier === 'string' ? meta.build_tier.toLowerCase() : null;
  if (!dossier && !secSpec && !secQc && !docsPack && !rawTier) return null;

  const standardsCount = Array.isArray(dossier?.standards) ? dossier.standards.length : 0;
  const docsPaths = asStringArray(docsPack?.generated_paths);
  return {
    buildTierLabel: rawTier ? (BUILD_TIER_LABELS[rawTier] ?? rawTier) : null,
    standardsCount,
    securityVerdict: typeof secQc?.verdict === 'string' ? secQc.verdict.toUpperCase() : null,
    highCriticalCount: asNumberOrNull(secQc?.high_critical_count) ?? 0,
    docsPaths,
    hasStandards: Boolean(dossier),
    hasSecurity: Boolean(secSpec || secQc),
    hasDocs: Boolean(docsPack),
  };
}

export function RequirementReceiptsPane({
  missionId,
  mission,
  chainTrace,
  loading = false,
}: RequirementReceiptsPaneProps) {
  const { t } = useLocale();
  const receipts = buildRequirementReceipts(mission, chainTrace);
  const experience = extractVisualAudioSummary(mission);
  const governance = extractGovernanceSummary(mission);
  const gapSweep = extractGapAndSweepSummary(mission);

  if (loading && !mission && !chainTrace) {
    return (
      <section aria-label={t('output.receiptsTitle')} data-testid="requirement-receipts-pane" className="receipts-pane">
        <div className="receipts-pane-header">{t('output.receiptsTitle')}</div>
        <div className="receipts-pane-body">
          <SkeletonLoader variant="list" lines={3} label={t('output.receiptsLoading')} />
        </div>
      </section>
    );
  }

  return (
    <section aria-label={t('output.receiptsTitle')} data-testid="requirement-receipts-pane" className="receipts-pane">
      <div className="receipts-pane-header">{t('output.receiptsTitle')}</div>
      <div className="receipts-pane-body">
        <div className="receipts-chip-row">
          <span className={`receipts-chip ${TONE_CLASS[receipts.gates.runtimeQc.tone]}`}>
            QC: {receipts.gates.runtimeQc.label}
          </span>
          <span className={`receipts-chip ${TONE_CLASS[receipts.gates.preservation.tone]}`}>
            Baseline: {receipts.gates.preservation.label}
          </span>
          <span className={`receipts-chip ${TONE_CLASS[receipts.gates.behavioural.tone]}`}>
            Behaviour: {receipts.gates.behavioural.label}
          </span>
        </div>

        {receipts.items.length === 0 ? (
          <p className="receipts-empty">No formal SOW requirements attached to this mission.</p>
        ) : (
          <ul className="receipts-list">
            {receipts.items.map((item) => {
              const badge = STATUS_BADGE[item.status];
              return (
                <li key={item.id} className="receipts-item">
                  <div className="receipts-item-head">
                    <span className="receipts-item-text">{item.text}</span>
                    <span className={`receipts-item-status ${badge.toneClass}`}>{badge.label}</span>
                  </div>
                  <span className="receipts-item-evidence">{item.evidence}</span>
                </li>
              );
            })}
          </ul>
        )}

        {experience && (
          <div data-testid="visual-audio-qc-card" className="receipts-card">
            <div className="receipts-card-head">
              <span className="receipts-card-title">Visual, UX Journey &amp; Audio QC</span>
              <span className={`receipts-card-verdict ${verdictToneClass(experience.verdict)}`}>
                {experience.verdict}
              </span>
            </div>
            <div className="receipts-chip-row--sm">
              {experience.visualScore !== null && (
                <span className="receipts-chip--sm">Visual: {experience.visualScore}/100</span>
              )}
              {experience.uxJourneyScore !== null && (
                <span className="receipts-chip--sm">UX Journey: {experience.uxJourneyScore}/100</span>
              )}
              {experience.modernityGrade && (
                <span className="receipts-chip--sm">
                  Grade: {experience.modernityGrade.replace(/_/g, ' ')}
                </span>
              )}
              {experience.captureMode && (
                <span className="receipts-chip--sm tone-text--neutral">
                  Capture: {experience.captureMode.replace(/_/g, ' ')}
                </span>
              )}
              {experience.audioVerdict && experience.audioVerdict !== 'NOT_APPLICABLE' && (
                <span className={`receipts-chip--sm ${verdictToneClass(experience.audioVerdict)}`}>
                  Audio: {experience.audioVerdict}
                </span>
              )}
              {experience.hasAudioAgent && experience.muteControlDetected !== null && (
                <span className="receipts-chip--sm">
                  Mute Control: {experience.muteControlDetected ? 'Yes' : 'Missing'}
                </span>
              )}
              {(experience.userStoryCount > 0 || experience.userJourneyCount > 0) && (
                <span className="receipts-chip--sm tone-text--neutral">
                  {experience.userStoryCount} stories · {experience.userJourneyCount} journeys
                </span>
              )}
            </div>
            {experience.findings.length > 0 && (
              <ul className="receipts-findings">
                {experience.findings.map((finding, idx) => (
                  <li key={`${idx}-${finding.slice(0, 24)}`}>{finding}</li>
                ))}
              </ul>
            )}
            <div className="receipts-footnote">
              Reviewed by AGENT-42-DESIGNER{experience.hasAudioAgent ? ' · Audio by AGENT-43-AUDIO' : ''}
            </div>
          </div>
        )}

        {governance && (
          <div data-testid="standards-security-docs-card" className="receipts-card">
            <div className="receipts-card-head">
              <span className="receipts-card-title">Standards, Security &amp; Documentation</span>
              {governance.buildTierLabel && (
                <span className="receipts-card-verdict tone-text--info">{governance.buildTierLabel}</span>
              )}
            </div>
            <div className="receipts-chip-row--sm">
              {governance.hasStandards && (
                <span className="receipts-chip--sm">Standards: {governance.standardsCount}</span>
              )}
              {governance.securityVerdict && (
                <span className={`receipts-chip--sm ${verdictToneClass(governance.securityVerdict)}`}>
                  Security QC: {governance.securityVerdict}
                  {governance.highCriticalCount > 0 ? ` (${governance.highCriticalCount} high/crit)` : ''}
                </span>
              )}
              {governance.hasDocs && (
                <span className="receipts-chip--sm tone-text--neutral">
                  Docs: {governance.docsPaths.length}
                </span>
              )}
            </div>
            {governance.docsPaths.length > 0 && (
              <div className="receipts-meta">
                Bundled: {governance.docsPaths.slice(0, 6).join(', ')}
                {governance.docsPaths.length > 6 ? ` (+${governance.docsPaths.length - 6} more)` : ''}
              </div>
            )}
            <div className="receipts-footnote">
              {[
                governance.hasStandards ? 'Standards by AGENT-06-IS' : null,
                governance.hasSecurity ? 'Security by AGENT-05-SECURITY' : null,
              ]
                .filter(Boolean)
                .join(' · ') || 'Tiered documentation generated at delivery'}
            </div>
          </div>
        )}

        {(() => {
          const meta = asRecord(mission?.metadata);
          if (!meta) return null;
          const rolePlan = asRecord(meta.expanded_role_plan);
          const podE = asRecord(meta.pod_e_analysis);
          const valReport = asRecord(meta.requirement_validation_report);
          const postReports = asRecord(meta.postbuild_specialty_reports);
          const deltaVerdicts = asRecord(meta.support_delta_verdicts);
          if (!rolePlan && !podE && !valReport && !postReports && !deltaVerdicts) return null;
          const selectedRoles = asStringArray(rolePlan?.selected_roles);
          const skippedCount = asRecord(rolePlan?.skipped_roles)
            ? Object.keys(asRecord(rolePlan?.skipped_roles) ?? {}).length
            : 0;
          const podEDialects = asStringArray(podE?.dialects);
          const podEUnsup = asStringArray(podE?.unsupported_constructs);
          // A legacy PASS can reflect keyword coverage. Keep the card consistent
          // with the assertion-backed receipts displayed above.
          const reportVerdict = typeof valReport?.verdict === 'string' ? valReport.verdict.toUpperCase() : null;
          const valVerified = receipts.items.filter((item) => item.status === 'verified').length;
          const valTotal = receipts.items.length;
          const valVerdict = reportVerdict === 'PASS' && (!valTotal || valVerified !== valTotal)
            ? 'REVIEW'
            : reportVerdict;
          const valDigest = typeof valReport?.artifact_digest === 'string' ? valReport.artifact_digest.slice(0, 12) : null;
          const valStale = valReport?.stale_evidence_invalidated === true;
          const valUnverified = asStringArray(valReport?.unverified_mandatory);
          const postEntries = Object.entries(postReports ?? {}).filter(([id]) => id !== 'AGENT-60-VALIDATOR');
          const deltaEntries = deltaVerdicts ? Object.entries(deltaVerdicts) : [];
          return (
            <div data-testid="expanded-roster-validation-card" className="receipts-card--subtle">
              <div className="receipts-card-head">
                <strong className="receipts-card-title--normal">Expanded Roster &amp; Requirement Validation</strong>
                {valVerdict && (
                  <span className={`receipts-card-verdict ${verdictToneClass(valVerdict)}`}>
                    {valVerdict}
                    {valTotal > 0 ? ` · ${valVerified}/${valTotal} verified` : ''}
                    {valDigest ? ` · ${valDigest}` : ''}
                  </span>
                )}
              </div>
              {rolePlan && (
                <div className="receipts-meta">
                  Activated: {selectedRoles.length > 0 ? selectedRoles.join(', ') : 'None (zero idle spend)'}
                  {skippedCount > 0 ? ` · ${skippedCount} idle (0 tokens)` : ''}
                </div>
              )}
              {podE && podEDialects.length > 0 && (
                <div className="receipts-meta">
                  Pod E Legacy ({podEDialects.join(', ')}; read-only, original_executed=false)
                  {podEUnsup.length > 0 ? ` · ${podEUnsup.length} flagged construct(s)` : ''}
                </div>
              )}
              {valStale && (
                <div className="receipts-meta tone-text--warning">
                  Previous validation evidence invalidated after artifact change.
                </div>
              )}
              {valUnverified.length > 0 && (
                <div className="receipts-meta">
                  Unverified mandatory: {valUnverified.slice(0, 3).join('; ')}
                  {valUnverified.length > 3 ? ` (+${valUnverified.length - 3} more)` : ''}
                </div>
              )}
              {postEntries.length > 0 && (
                <div className="receipts-chip-row--xs">
                  {postEntries.map(([aid, doc]) => {
                    const rec = asRecord(doc);
                    const st = typeof rec?.verdict === 'string'
                      ? rec.verdict.toUpperCase()
                      : typeof rec?.status === 'string'
                        ? rec.status.toUpperCase()
                        : 'ADVISORY';
                    return (
                      <span key={aid} className={`receipts-chip--sm ${verdictToneClass(st)}`}>
                        {aid.replace(/^AGENT-\d+-/, '')}: {st}
                      </span>
                    );
                  })}
                </div>
              )}
              {deltaEntries.length > 0 && (
                <div className="receipts-footnote">
                  Isolated Delta verdicts:{' '}
                  {deltaEntries
                    .map(([k, v]) => {
                      const rec = asRecord(v);
                      return `${k}=${rec?.passed === true ? 'PASS' : String(rec?.audit_result ?? 'WARN').toUpperCase()}`;
                    })
                    .join(' · ')}
                </div>
              )}
            </div>
          );
        })()}

        {(() => {
          const meta = asRecord(mission?.metadata);
          const waveGates: unknown[] = Array.isArray(meta?.slice_wave_gates) ? (meta.slice_wave_gates as unknown[]) : [];
          const rqc = asRecord(meta?.runtime_qc_report);
          const eqv = asRecord(meta?.equivalence_report);
          const behav = asRecord(eqv?.behavioural);
          const stubbedDeps = asStringArray(rqc?.external_deps_stubbed);
          const isStubbedScope = rqc?.verified_scope_detail === 'typecheck_with_external_stubs' || stubbedDeps.length > 0;
          const partialRetained = rqc?.repair_partial_progress === true;
          const errBefore = typeof rqc?.repair_error_count_before === 'number' ? rqc.repair_error_count_before : null;
          const errAfter = typeof rqc?.repair_error_count_after === 'number' ? rqc.repair_error_count_after : null;
          const behavFailed = String(behav?.status ?? '').toLowerCase() === 'failed';
          const rqcDryRun = String(rqc?.verdict ?? '').toUpperCase() === 'DRY_RUN';
          if (waveGates.length === 0 && !isStubbedScope && !partialRetained && !behavFailed && !rqcDryRun) {
            return null;
          }
          return (
            <div data-testid="wave-gates-and-evidence-card" className="receipts-card--subtle">
              <strong className="receipts-card-title--normal">Wave Gates &amp; Evidence Honesty</strong>
              {(behavFailed || rqcDryRun) && (
                <div className="tone-text--critical cost-cell-strong">
                  {behavFailed ? 'Behavioral equivalence FAILED' : ''}
                  {behavFailed && rqcDryRun ? ' · ' : ''}
                  {rqcDryRun ? 'Runtime QC was DRY_RUN (not executed live)' : ''}
                </div>
              )}
              {isStubbedScope && (
                <div className="tone-text--warning">
                  Offline typecheck stubbed external package(s): {stubbedDeps.length > 0 ? stubbedDeps.join(', ') : 'external deps'} (runtime compatibility not proven by stub).
                </div>
              )}
              {partialRetained && errBefore !== null && errAfter !== null && (
                <div className="tone-text--info">
                  Partial repair progress retained: {errBefore} → {errAfter} errors
                </div>
              )}
              {waveGates.length > 0 && (
                <div className="receipts-chip-row--xs">
                  {waveGates.map((raw: unknown, idx: number) => {
                    const g = asRecord(raw);
                    const status = String(g?.status ?? 'NOT_EXECUTED').toUpperCase();
                    const wIdx = typeof g?.wave_index === 'number' ? g.wave_index : idx + 1;
                    const before = typeof g?.error_count_before === 'number' ? g.error_count_before : null;
                    const after = typeof g?.error_count_after === 'number' ? g.error_count_after : null;
                    return (
                      <span
                        key={`wave-${wIdx}-${idx}`}
                        className={`receipts-chip--sm ${verdictToneClass(status)}`}
                      >
                        Wave {wIdx}: {status}
                        {before !== null && after !== null ? ` (${before}→${after})` : ''}
                      </span>
                    );
                  })}
                </div>
              )}
            </div>
          );
        })()}

        {gapSweep && (
          <div data-testid="gap-and-error-sweep-card" className="receipts-card--subtle">
            <div className="receipts-card-head">
              <strong className="receipts-card-title--normal">Gap &amp; Live Error Sweep</strong>
              <div className="receipts-chip-row--xs">
                {gapSweep.gapVerdict && (
                  <span className={`receipts-chip--bold ${verdictToneClass(gapSweep.gapVerdict)}`}>
                    Gap: {gapSweep.gapVerdict}
                  </span>
                )}
                {gapSweep.sweepVerdict && (
                  <span className={`receipts-chip--bold ${verdictToneClass(gapSweep.sweepVerdict)}`}>
                    {gapSweep.sweepMode === 'non_ui' ? 'Entrypoint' : 'Error Sweep'}: {gapSweep.sweepVerdict}
                  </span>
                )}
              </div>
            </div>
            {gapSweep.gapVerdict && (
              <div className="tone-text--neutral">
                {gapSweep.filesScanned} file(s) · {gapSweep.blockingCount} blocking · {gapSweep.warningCount} warning(s)
                {gapSweep.truncationCount > 0 ? ` · ${gapSweep.truncationCount} truncated` : ''}
                {gapSweep.crossSliceCount > 0 ? ` · ${gapSweep.crossSliceCount} seam gap(s)` : ''}
              </div>
            )}
            {gapSweep.sweepMode === 'web' && (
              <div className="tone-text--neutral">
                {gapSweep.controlsSwept} control(s) swept · {gapSweep.pageErrorCount} page error(s) · {gapSweep.consoleErrorCount} console error(s) · {gapSweep.deadClickCount} dead click(s)
              </div>
            )}
            {gapSweep.sweepMode === 'non_ui' && gapSweep.entrypoint && (
              <div className="tone-text--neutral">
                Entrypoint <code>{gapSweep.entrypoint}</code>
                {gapSweep.entrypointExitCode !== null ? ` · exit ${gapSweep.entrypointExitCode}` : ''}
              </div>
            )}
            {gapSweep.findings.length > 0 && (
              <ul className="receipts-findings--danger">
                {gapSweep.findings.map((msg, idx) => (
                  <li key={`gap-finding-${idx}`}>{msg}</li>
                ))}
              </ul>
            )}
          </div>
        )}

        <div className="receipts-actions">
          {receipts.blocked ? (
            <Link
              href={`/chat?resolveBlockedMissionId=${encodeURIComponent(missionId)}`}
              className="secondary-button shell-link-button compact-btn--link"
            >
              Resolve Blocker in PM Chat
            </Link>
          ) : (
            <Link
              href="/chat"
              className="secondary-button shell-link-button compact-btn--link"
            >
              Request Follow-Up Change
            </Link>
          )}
        </div>
      </div>
    </section>
  );
}

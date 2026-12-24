'use client';

import React from 'react';
import Link from 'next/link';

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

const TONE_COLOR: Record<GateTone, string> = {
  healthy: '#22c55e',
  warning: '#eab308',
  critical: '#ef4444',
  neutral: 'var(--color-text-muted)',
};

const STATUS_BADGE: Record<ReceiptStatus, { label: string; color: string }> = {
  verified: { label: 'Verified', color: '#22c55e' },
  failed: { label: 'Failed', color: '#ef4444' },
  blocked: { label: 'Blocked', color: '#eab308' },
  unverified: { label: 'Unverified', color: 'var(--color-text-muted)' },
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

function verdictColor(verdict: string | null): string {
  switch ((verdict || '').toUpperCase()) {
    case 'PASS':
      return '#22c55e';
    case 'WARN':
    case 'PLANNED':
      return '#eab308';
    case 'FAIL':
    case 'MISSING':
      return '#ef4444';
    default:
      return 'var(--color-text-muted)';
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
  const receipts = buildRequirementReceipts(mission, chainTrace);
  const experience = extractVisualAudioSummary(mission);
  const governance = extractGovernanceSummary(mission);
  const gapSweep = extractGapAndSweepSummary(mission);

  if (loading && !mission && !chainTrace) {
    return (
      <section
        aria-label="Requirement receipts"
        data-testid="requirement-receipts-pane"
        style={{
          background: 'var(--color-surface)',
          border: '1px solid var(--color-border)',
          borderRadius: 'var(--radius-md)',
          overflow: 'hidden',
        }}
      >
        <div
          style={{
            padding: '0.5rem 0.75rem',
            borderBottom: '1px solid var(--color-border)',
            background: 'var(--color-surface-offset)',
            fontSize: 'var(--text-xs)',
            fontWeight: 600,
            textTransform: 'uppercase',
            letterSpacing: '0.05em',
            color: 'var(--color-text-muted)',
          }}
        >
          Requirement Receipts
        </div>
        <p style={{ padding: '0.75rem', margin: 0, fontSize: '0.8rem', color: 'var(--color-text-muted)' }}>
          Loading requirement receipts...
        </p>
      </section>
    );
  }

  return (
    <section
      aria-label="Requirement receipts"
      data-testid="requirement-receipts-pane"
      style={{
        background: 'var(--color-surface)',
        border: '1px solid var(--color-border)',
        borderRadius: 'var(--radius-md)',
        overflow: 'hidden',
      }}
    >
      <div
        style={{
          padding: '0.5rem 0.75rem',
          borderBottom: '1px solid var(--color-border)',
          background: 'var(--color-surface-offset)',
          fontSize: 'var(--text-xs)',
          fontWeight: 600,
          textTransform: 'uppercase',
          letterSpacing: '0.05em',
          color: 'var(--color-text-muted)',
        }}
      >
        Requirement Receipts
      </div>
      <div style={{ padding: '0.75rem', display: 'flex', flexDirection: 'column', gap: '0.6rem' }}>
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.35rem', fontSize: '0.75rem' }}>
          <span
            style={{
              border: '1px solid var(--color-border)',
              borderRadius: '999px',
              padding: '0.15rem 0.5rem',
              color: TONE_COLOR[receipts.gates.runtimeQc.tone],
            }}
          >
            QC: {receipts.gates.runtimeQc.label}
          </span>
          <span
            style={{
              border: '1px solid var(--color-border)',
              borderRadius: '999px',
              padding: '0.15rem 0.5rem',
              color: TONE_COLOR[receipts.gates.preservation.tone],
            }}
          >
            Baseline: {receipts.gates.preservation.label}
          </span>
          <span
            style={{
              border: '1px solid var(--color-border)',
              borderRadius: '999px',
              padding: '0.15rem 0.5rem',
              color: TONE_COLOR[receipts.gates.behavioural.tone],
            }}
          >
            Behaviour: {receipts.gates.behavioural.label}
          </span>
        </div>

        {receipts.items.length === 0 ? (
          <p style={{ margin: 0, fontSize: '0.8rem', color: 'var(--color-text-muted)' }}>
            No formal SOW requirements attached to this mission.
          </p>
        ) : (
          <ul
            style={{
              listStyle: 'none',
              margin: 0,
              padding: 0,
              display: 'flex',
              flexDirection: 'column',
              gap: '0.45rem',
            }}
          >
            {receipts.items.map((item) => {
              const badge = STATUS_BADGE[item.status];
              return (
                <li
                  key={item.id}
                  style={{
                    border: '1px solid var(--color-border)',
                    borderRadius: 'var(--radius-sm)',
                    padding: '0.45rem 0.55rem',
                    fontSize: '0.78rem',
                    display: 'flex',
                    flexDirection: 'column',
                    gap: '0.2rem',
                  }}
                >
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: '0.4rem', minWidth: 0 }}>
                    <span style={{ fontWeight: 500, minWidth: 0, overflowWrap: 'anywhere' }}>{item.text}</span>
                    <span
                      style={{
                        fontSize: '0.72rem',
                        fontWeight: 600,
                        color: badge.color,
                        whiteSpace: 'nowrap',
                        flexShrink: 0,
                      }}
                    >
                      {badge.label}
                    </span>
                  </div>
                  <span style={{ fontSize: '0.72rem', color: 'var(--color-text-muted)', overflowWrap: 'anywhere' }}>
                    {item.evidence}
                  </span>
                </li>
              );
            })}
          </ul>
        )}

        {experience && (
          <div
            data-testid="visual-audio-qc-card"
            style={{
              border: '1px solid var(--color-border)',
              borderRadius: 'var(--radius-sm)',
              padding: '0.55rem 0.65rem',
              background: 'var(--color-surface-offset)',
              display: 'flex',
              flexDirection: 'column',
              gap: '0.4rem',
              fontSize: '0.76rem',
            }}
          >
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '0.4rem' }}>
              <span style={{ fontWeight: 600, fontSize: '0.74rem', textTransform: 'uppercase', letterSpacing: '0.04em' }}>
                Visual, UX Journey &amp; Audio QC
              </span>
              <span style={{ fontWeight: 600, fontSize: '0.72rem', color: verdictColor(experience.verdict) }}>
                {experience.verdict}
              </span>
            </div>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.35rem', fontSize: '0.73rem' }}>
              {experience.visualScore !== null && (
                <span style={{ border: '1px solid var(--color-border)', borderRadius: '999px', padding: '0.1rem 0.45rem' }}>
                  Visual: {experience.visualScore}/100
                </span>
              )}
              {experience.uxJourneyScore !== null && (
                <span style={{ border: '1px solid var(--color-border)', borderRadius: '999px', padding: '0.1rem 0.45rem' }}>
                  UX Journey: {experience.uxJourneyScore}/100
                </span>
              )}
              {experience.modernityGrade && (
                <span style={{ border: '1px solid var(--color-border)', borderRadius: '999px', padding: '0.1rem 0.45rem' }}>
                  Grade: {experience.modernityGrade.replace(/_/g, ' ')}
                </span>
              )}
              {experience.captureMode && (
                <span style={{ border: '1px solid var(--color-border)', borderRadius: '999px', padding: '0.1rem 0.45rem', color: 'var(--color-text-muted)' }}>
                  Capture: {experience.captureMode.replace(/_/g, ' ')}
                </span>
              )}
              {experience.audioVerdict && experience.audioVerdict !== 'NOT_APPLICABLE' && (
                <span
                  style={{
                    border: '1px solid var(--color-border)',
                    borderRadius: '999px',
                    padding: '0.1rem 0.45rem',
                    color: verdictColor(experience.audioVerdict),
                  }}
                >
                  Audio: {experience.audioVerdict}
                </span>
              )}
              {experience.hasAudioAgent && experience.muteControlDetected !== null && (
                <span style={{ border: '1px solid var(--color-border)', borderRadius: '999px', padding: '0.1rem 0.45rem' }}>
                  Mute Control: {experience.muteControlDetected ? 'Yes' : 'Missing'}
                </span>
              )}
              {(experience.userStoryCount > 0 || experience.userJourneyCount > 0) && (
                <span style={{ border: '1px solid var(--color-border)', borderRadius: '999px', padding: '0.1rem 0.45rem', color: 'var(--color-text-muted)' }}>
                  {experience.userStoryCount} stories · {experience.userJourneyCount} journeys
                </span>
              )}
            </div>
            {experience.findings.length > 0 && (
              <ul style={{ margin: 0, paddingLeft: '1rem', display: 'flex', flexDirection: 'column', gap: '0.15rem', color: 'var(--color-text-muted)', fontSize: '0.72rem' }}>
                {experience.findings.map((finding, idx) => (
                  <li key={`${idx}-${finding.slice(0, 24)}`}>{finding}</li>
                ))}
              </ul>
            )}
            <div style={{ fontSize: '0.68rem', color: 'var(--color-text-muted)' }}>
              Reviewed by AGENT-42-DESIGNER{experience.hasAudioAgent ? ' · Audio by AGENT-43-AUDIO' : ''}
            </div>
          </div>
        )}

        {governance && (
          <div
            data-testid="standards-security-docs-card"
            style={{
              border: '1px solid var(--color-border)',
              borderRadius: 'var(--radius-sm)',
              padding: '0.55rem 0.65rem',
              background: 'var(--color-surface-offset)',
              display: 'flex',
              flexDirection: 'column',
              gap: '0.4rem',
              fontSize: '0.76rem',
            }}
          >
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '0.4rem' }}>
              <span style={{ fontWeight: 600, fontSize: '0.74rem', textTransform: 'uppercase', letterSpacing: '0.04em' }}>
                Standards, Security &amp; Documentation
              </span>
              {governance.buildTierLabel && (
                <span style={{ fontWeight: 600, fontSize: '0.72rem', color: 'var(--color-accent, #38bdf8)' }}>
                  {governance.buildTierLabel}
                </span>
              )}
            </div>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.35rem', fontSize: '0.73rem' }}>
              {governance.hasStandards && (
                <span style={{ border: '1px solid var(--color-border)', borderRadius: '999px', padding: '0.1rem 0.45rem' }}>
                  Standards: {governance.standardsCount}
                </span>
              )}
              {governance.securityVerdict && (
                <span
                  style={{
                    border: '1px solid var(--color-border)',
                    borderRadius: '999px',
                    padding: '0.1rem 0.45rem',
                    color: verdictColor(governance.securityVerdict),
                  }}
                >
                  Security QC: {governance.securityVerdict}
                  {governance.highCriticalCount > 0 ? ` (${governance.highCriticalCount} high/crit)` : ''}
                </span>
              )}
              {governance.hasDocs && (
                <span style={{ border: '1px solid var(--color-border)', borderRadius: '999px', padding: '0.1rem 0.45rem', color: 'var(--color-text-muted)' }}>
                  Docs: {governance.docsPaths.length}
                </span>
              )}
            </div>
            {governance.docsPaths.length > 0 && (
              <div style={{ fontSize: '0.71rem', color: 'var(--color-text-muted)' }}>
                Bundled: {governance.docsPaths.slice(0, 6).join(', ')}
                {governance.docsPaths.length > 6 ? ` (+${governance.docsPaths.length - 6} more)` : ''}
              </div>
            )}
            <div style={{ fontSize: '0.68rem', color: 'var(--color-text-muted)' }}>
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
          const valVerdict = typeof valReport?.verdict === 'string' ? valReport.verdict.toUpperCase() : null;
          const valVerified = asNumberOrNull(valReport?.verified_count);
          const valTotal = asNumberOrNull(valReport?.total_requirements);
          const valDigest = typeof valReport?.artifact_digest === 'string' ? valReport.artifact_digest.slice(0, 12) : null;
          const valStale = valReport?.stale_evidence_invalidated === true;
          const valUnverified = asStringArray(valReport?.unverified_mandatory);
          const postEntries = postReports ? Object.entries(postReports) : [];
          const deltaEntries = deltaVerdicts ? Object.entries(deltaVerdicts) : [];
          return (
            <div
              data-testid="expanded-roster-validation-card"
              style={{
                border: '1px solid var(--color-border)',
                borderRadius: '6px',
                padding: '0.55rem 0.65rem',
                background: 'rgba(148, 163, 184, 0.04)',
                display: 'grid',
                gap: '0.35rem',
              }}
            >
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '0.5rem', flexWrap: 'wrap' }}>
                <strong style={{ fontSize: '0.78rem' }}>Expanded Roster &amp; Requirement Validation</strong>
                {valVerdict && (
                  <span style={{ fontSize: '0.72rem', fontWeight: 600, color: verdictColor(valVerdict) }}>
                    {valVerdict}
                    {valVerified !== null && valTotal !== null ? ` · ${valVerified}/${valTotal} verified` : ''}
                    {valDigest ? ` · ${valDigest}` : ''}
                  </span>
                )}
              </div>
              {rolePlan && (
                <div style={{ fontSize: '0.71rem', color: 'var(--color-text-muted)' }}>
                  Activated: {selectedRoles.length > 0 ? selectedRoles.join(', ') : 'None (zero idle spend)'}
                  {skippedCount > 0 ? ` · ${skippedCount} idle (0 tokens)` : ''}
                </div>
              )}
              {podE && podEDialects.length > 0 && (
                <div style={{ fontSize: '0.71rem', color: 'var(--color-text-muted)' }}>
                  Pod E Legacy ({podEDialects.join(', ')}; read-only, original_executed=false)
                  {podEUnsup.length > 0 ? ` · ${podEUnsup.length} flagged construct(s)` : ''}
                </div>
              )}
              {valStale && (
                <div style={{ fontSize: '0.71rem', color: '#eab308' }}>
                  Previous validation evidence invalidated after artifact change.
                </div>
              )}
              {valUnverified.length > 0 && (
                <div style={{ fontSize: '0.71rem', color: 'var(--color-text-muted)' }}>
                  Unverified mandatory: {valUnverified.slice(0, 3).join('; ')}
                  {valUnverified.length > 3 ? ` (+${valUnverified.length - 3} more)` : ''}
                </div>
              )}
              {postEntries.length > 0 && (
                <div style={{ display: 'flex', gap: '0.4rem', flexWrap: 'wrap', fontSize: '0.71rem' }}>
                  {postEntries.map(([aid, doc]) => {
                    const rec = asRecord(doc);
                    const st = typeof rec?.verdict === 'string'
                      ? rec.verdict.toUpperCase()
                      : typeof rec?.status === 'string'
                        ? rec.status.toUpperCase()
                        : 'ADVISORY';
                    return (
                      <span
                        key={aid}
                        style={{
                          border: '1px solid var(--color-border)',
                          borderRadius: '999px',
                          padding: '0.1rem 0.45rem',
                          color: verdictColor(st),
                        }}
                      >
                        {aid.replace(/^AGENT-\d+-/, '')}: {st}
                      </span>
                    );
                  })}
                </div>
              )}
              {deltaEntries.length > 0 && (
                <div style={{ fontSize: '0.68rem', color: 'var(--color-text-muted)' }}>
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
            <div
              data-testid="wave-gates-and-evidence-card"
              style={{
                border: '1px solid var(--color-border)',
                borderRadius: 'var(--radius-sm)',
                padding: '0.55rem 0.65rem',
                background: 'rgba(148, 163, 184, 0.04)',
                display: 'grid',
                gap: '0.35rem',
                fontSize: '0.72rem',
              }}
            >
              <strong style={{ fontSize: '0.76rem' }}>Wave Gates &amp; Evidence Honesty</strong>
              {(behavFailed || rqcDryRun) && (
                <div style={{ color: '#ef4444', fontWeight: 600 }}>
                  {behavFailed ? 'Behavioral equivalence FAILED' : ''}
                  {behavFailed && rqcDryRun ? ' · ' : ''}
                  {rqcDryRun ? 'Runtime QC was DRY_RUN (not executed live)' : ''}
                </div>
              )}
              {isStubbedScope && (
                <div style={{ color: '#eab308' }}>
                  Offline typecheck stubbed external package(s): {stubbedDeps.length > 0 ? stubbedDeps.join(', ') : 'external deps'} (runtime compatibility not proven by stub).
                </div>
              )}
              {partialRetained && errBefore !== null && errAfter !== null && (
                <div style={{ color: '#38bdf8' }}>
                  Partial repair progress retained: {errBefore} → {errAfter} errors
                </div>
              )}
              {waveGates.length > 0 && (
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.35rem' }}>
                  {waveGates.map((raw: unknown, idx: number) => {
                    const g = asRecord(raw);
                    const status = String(g?.status ?? 'NOT_EXECUTED').toUpperCase();
                    const wIdx = typeof g?.wave_index === 'number' ? g.wave_index : idx + 1;
                    const before = typeof g?.error_count_before === 'number' ? g.error_count_before : null;
                    const after = typeof g?.error_count_after === 'number' ? g.error_count_after : null;
                    return (
                      <span
                        key={`wave-${wIdx}-${idx}`}
                        style={{
                          border: '1px solid var(--color-border)',
                          borderRadius: '999px',
                          padding: '0.1rem 0.45rem',
                          color: verdictColor(status),
                        }}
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
          <div
            data-testid="gap-and-error-sweep-card"
            style={{
              border: '1px solid var(--color-border)',
              borderRadius: '6px',
              padding: '0.55rem 0.65rem',
              background: 'rgba(148, 163, 184, 0.04)',
              display: 'grid',
              gap: '0.35rem',
              fontSize: '0.72rem',
            }}
          >
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '0.4rem', flexWrap: 'wrap' }}>
              <strong style={{ fontSize: '0.76rem' }}>Gap &amp; Live Error Sweep</strong>
              <div style={{ display: 'flex', gap: '0.35rem', flexWrap: 'wrap' }}>
                {gapSweep.gapVerdict && (
                  <span
                    style={{
                      border: '1px solid var(--color-border)',
                      borderRadius: '999px',
                      padding: '0.08rem 0.45rem',
                      fontWeight: 600,
                      color: verdictColor(gapSweep.gapVerdict),
                    }}
                  >
                    Gap: {gapSweep.gapVerdict}
                  </span>
                )}
                {gapSweep.sweepVerdict && (
                  <span
                    style={{
                      border: '1px solid var(--color-border)',
                      borderRadius: '999px',
                      padding: '0.08rem 0.45rem',
                      fontWeight: 600,
                      color: verdictColor(gapSweep.sweepVerdict),
                    }}
                  >
                    {gapSweep.sweepMode === 'non_ui' ? 'Entrypoint' : 'Error Sweep'}: {gapSweep.sweepVerdict}
                  </span>
                )}
              </div>
            </div>
            {gapSweep.gapVerdict && (
              <div style={{ color: 'var(--color-text-muted)' }}>
                {gapSweep.filesScanned} file(s) · {gapSweep.blockingCount} blocking · {gapSweep.warningCount} warning(s)
                {gapSweep.truncationCount > 0 ? ` · ${gapSweep.truncationCount} truncated` : ''}
                {gapSweep.crossSliceCount > 0 ? ` · ${gapSweep.crossSliceCount} seam gap(s)` : ''}
              </div>
            )}
            {gapSweep.sweepMode === 'web' && (
              <div style={{ color: 'var(--color-text-muted)' }}>
                {gapSweep.controlsSwept} control(s) swept · {gapSweep.pageErrorCount} page error(s) · {gapSweep.consoleErrorCount} console error(s) · {gapSweep.deadClickCount} dead click(s)
              </div>
            )}
            {gapSweep.sweepMode === 'non_ui' && gapSweep.entrypoint && (
              <div style={{ color: 'var(--color-text-muted)' }}>
                Entrypoint <code>{gapSweep.entrypoint}</code>
                {gapSweep.entrypointExitCode !== null ? ` · exit ${gapSweep.entrypointExitCode}` : ''}
              </div>
            )}
            {gapSweep.findings.length > 0 && (
              <ul style={{ margin: '0.15rem 0 0', paddingLeft: '1rem', color: '#f87171', display: 'grid', gap: '0.15rem' }}>
                {gapSweep.findings.map((msg, idx) => (
                  <li key={`gap-finding-${idx}`} style={{ wordBreak: 'break-word' }}>
                    {msg}
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}

        <div style={{ display: 'flex', gap: '0.4rem', flexWrap: 'wrap', paddingTop: '0.2rem' }}>
          {receipts.blocked ? (
            <Link
              href={`/chat?resolveBlockedMissionId=${encodeURIComponent(missionId)}`}
              className="secondary-button shell-link-button"
              style={{ fontSize: '0.78rem', padding: '0.3rem 0.6rem' }}
            >
              Resolve Blocker in PM Chat
            </Link>
          ) : (
            <Link
              href="/chat"
              className="secondary-button shell-link-button"
              style={{ fontSize: '0.78rem', padding: '0.3rem 0.6rem' }}
            >
              Request Follow-Up Change
            </Link>
          )}
        </div>
      </div>
    </section>
  );
}

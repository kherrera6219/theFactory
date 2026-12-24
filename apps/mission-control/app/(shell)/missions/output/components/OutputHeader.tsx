'use client';

import React from 'react';
import Link from 'next/link';
import { missionApiUrl } from '../../../../lib/api-client';
import {
  completionBlockReason,
  isCompletionBlocked,
  missionDisplayState,
  missionStateTone,
  missionTitle,
} from '../../../../lib/mission-status';
import type { MissionRecord, MissionBuildArtifactRecord } from '../../../../lib/types';

interface OutputHeaderProps {
  missionId: string;
  mission: MissionRecord | null;
  generatedCodeArtifact: MissionBuildArtifactRecord | null;
  loading?: boolean;
  onCopy: () => void;
  copied: boolean;
  accepted: boolean;
  accepting: boolean;
  onAccept: () => void;
  canPreview?: boolean;
  previewActive?: boolean;
  previewLoading?: boolean;
  onTogglePreview?: () => void;
  canOpenFolder?: boolean;
  onOpenFolder?: () => void;
}

/**
 * Top bar for the Output page.
 * Shows: Back link | Mission name + state badge | Preview / Open Folder / Downloads / Copy button.
 */
export function OutputHeader({
  missionId,
  mission,
  generatedCodeArtifact,
  loading = false,
  onCopy,
  copied,
  accepted,
  accepting,
  onAccept,
  canPreview = false,
  previewActive = false,
  previewLoading = false,
  onTogglePreview,
  canOpenFolder = false,
  onOpenFolder,
}: OutputHeaderProps) {
  const displayName = mission ? missionTitle(mission) : 'Mission Output';

  const blocked = mission ? isCompletionBlocked(mission) : false;
  const blockReason = mission ? completionBlockReason(mission) : null;
  const acceptDisabled = accepting || loading || blocked || !generatedCodeArtifact?.artifact_text;
  const artifactTypeParam = encodeURIComponent(generatedCodeArtifact?.artifact_type || 'generated_code');
  const stateLabel = mission
    ? blocked && blockReason?.gate && blockReason.gate.toLowerCase() !== 'completion gate'
      ? `Blocked: ${blockReason.gate}`
      : missionDisplayState(mission)
    : null;
  const tone = mission ? missionStateTone(mission) : 'info';
  const badgeClass =
    tone === 'healthy' && !blocked && mission?.state === 'COMPLETE'
      ? 'success'
      : tone === 'warning' || tone === 'critical'
        ? tone
        : '';

  return (
    <header
      style={{
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'space-between',
        gap: '1rem',
        flexWrap: 'wrap',
        marginBottom: '1.25rem',
      }}
    >
      {/* Left: back + title */}
      <div style={{ display: 'flex', alignItems: 'center', gap: '1rem', minWidth: 0 }}>
        <Link
          href={`/missions/detail?id=${encodeURIComponent(missionId)}`}
          className="secondary-button shell-link-button"
          aria-label="Back to mission detail"
          style={{ whiteSpace: 'nowrap', flexShrink: 0 }}
        >
          ← Back
        </Link>
        <h1
          style={{
            fontSize: 'var(--text-xl, 1.5rem)',
            fontWeight: 600,
            margin: 0,
            overflow: 'hidden',
            textOverflow: 'ellipsis',
            whiteSpace: 'nowrap',
          }}
        >
          {displayName}
        </h1>
        {stateLabel && (
          <span
            className={`status-badge ${badgeClass}`.trim()}
            aria-label={`Mission state: ${stateLabel}`}
            title={blockReason?.reason ?? undefined}
          >
            {stateLabel}
          </span>
        )}
      </div>

      {/* Right: actions */}
      <div className="inline-actions">
        {accepted ? (
          <span
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              justifyContent: 'center',
              padding: '6px 12px',
              borderRadius: 'var(--radius-control)',
              background: 'var(--success-bg, rgba(16, 185, 129, 0.15))',
              color: 'var(--success, #10b981)',
              fontWeight: 600,
              fontSize: '0.9em',
              border: '1px solid var(--success, #10b981)',
            }}
          >
            ✓ Accepted
          </span>
        ) : (
          <button
            type="button"
            className="primary-button"
            onClick={onAccept}
            disabled={acceptDisabled}
            title={
              blocked
                ? 'Delivery is blocked by a completion gate'
                : loading || !generatedCodeArtifact?.artifact_text
                  ? 'Waiting for verified artifact bytes'
                  : undefined
            }
            style={{
              marginTop: 0,
              minHeight: '38px',
              display: 'inline-flex',
              alignItems: 'center',
              justifyContent: 'center',
              gap: '8px',
              padding: '8px 12px',
              fontSize: '0.9rem',
              fontWeight: 650,
              lineHeight: 1,
              whiteSpace: 'nowrap',
              cursor: acceptDisabled ? 'not-allowed' : 'pointer',
              opacity: acceptDisabled ? 0.55 : 1,
              border: '1px solid transparent',
              borderRadius: 'var(--radius-control)',
              background: 'linear-gradient(120deg, var(--accent), var(--accent-dim))',
              color: '#fff',
            }}
          >
            {accepting ? 'Accepting...' : 'Accept Code'}
          </button>
        )}
        {canPreview && onTogglePreview && (
          <button
            type="button"
            className="secondary-button"
            style={{ marginTop: 0, whiteSpace: 'nowrap' }}
            onClick={onTogglePreview}
            disabled={previewLoading}
            aria-label={previewActive ? 'Stop live app preview' : 'Preview generated app'}
          >
            {previewLoading ? 'Starting...' : previewActive ? 'Stop Preview' : 'Preview App'}
          </button>
        )}
        {canOpenFolder && onOpenFolder && (
          <button
            type="button"
            className="secondary-button"
            style={{ marginTop: 0, whiteSpace: 'nowrap' }}
            onClick={onOpenFolder}
            aria-label="Open output folder in Explorer"
          >
            Open Folder
          </button>
        )}
        {generatedCodeArtifact && (
          <>
            <a
              className="secondary-button shell-link-button"
              href={missionApiUrl(
                `/v1/missions/${encodeURIComponent(missionId)}/artifact?artifact_type=${artifactTypeParam}&format=zip`,
              )}
              aria-label="Download generated project as ZIP archive"
            >
              Download ZIP
            </a>
            <a
              className="secondary-button shell-link-button"
              href={missionApiUrl(
                `/v1/missions/${encodeURIComponent(missionId)}/artifact?artifact_type=${artifactTypeParam}&format=raw`,
              )}
              aria-label="Download generated code"
            >
              Download
            </a>
            <a
              className="secondary-button shell-link-button"
              href={missionApiUrl(
                `/v1/missions/${encodeURIComponent(missionId)}/export/patch?format=raw`,
              )}
              aria-label="Download unified git patch"
            >
              Download .patch
            </a>
            <a
              className="secondary-button shell-link-button"
              href={missionApiUrl(
                `/v1/missions/${encodeURIComponent(missionId)}/export/sbom`,
              )}
              aria-label="Download signed CycloneDX SBOM"
            >
              Download SBOM
            </a>
          </>
        )}
        {generatedCodeArtifact?.artifact_text && (
          <button
            type="button"
            className="secondary-button"
            style={{ marginTop: 0, whiteSpace: 'nowrap' }}
            onClick={onCopy}
            aria-label="Copy code to clipboard"
          >
            {copied ? '✓ Copied' : 'Copy'}
          </button>
        )}
      </div>
    </header>
  );
}

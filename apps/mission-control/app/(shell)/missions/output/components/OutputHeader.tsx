'use client';

import React, { useState } from 'react';
import Link from 'next/link';
import { useLocale } from '../../../../components/locale-provider';
import { missionApiUrl } from '../../../../lib/api-client';
import { useSprintTranslation } from '../../../../lib/i18n-slices/sprints';
import {
  completionBlockReason,
  isCompletionBlocked,
  missionDisplayState,
  missionStateTone,
  missionTitle,
} from '../../../../lib/mission-status';
import type { MissionRecord, MissionBuildArtifactRecord } from '../../../../lib/types';
import { PushLocalBranchModal } from './PushLocalBranchModal';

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
  const { t } = useLocale();
  const { ts } = useSprintTranslation();
  const [pushModalOpen, setPushModalOpen] = useState(false);
  const displayName = mission ? missionTitle(mission) : t('output.title');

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
    <header className="output-header">
      {/* Left: back + title */}
      <div className="output-header-left">
        <Link
          href={`/missions/detail?id=${encodeURIComponent(missionId)}`}
          className="secondary-button shell-link-button nowrap"
          aria-label="Back to mission detail"
        >
          {t('output.back')}
        </Link>
        <h1 className="output-header-title">{displayName}</h1>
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
          <span className="output-accepted-badge">{t('output.accepted')}</span>
        ) : (
          <button
            type="button"
            className="primary-button output-accept-btn"
            onClick={onAccept}
            disabled={acceptDisabled}
            title={
              blocked
                ? 'Delivery is blocked by a completion gate'
                : loading || !generatedCodeArtifact?.artifact_text
                  ? 'Waiting for verified artifact bytes'
                  : undefined
            }
          >
            {accepting ? t('output.accepting') : t('output.acceptCode')}
          </button>
        )}
        {canPreview && onTogglePreview && (
          <button
            type="button"
            className="secondary-button output-accept-btn"
            onClick={onTogglePreview}
            disabled={previewLoading}
            aria-label={previewActive ? 'Stop live app preview' : 'Preview generated app'}
          >
            {previewLoading
              ? t('output.startingPreview')
              : previewActive
                ? t('output.stopPreview')
                : t('output.previewApp')}
          </button>
        )}
        {canOpenFolder && onOpenFolder && (
          <button
            type="button"
            className="secondary-button output-accept-btn"
            onClick={onOpenFolder}
            aria-label="Open output folder in Explorer"
          >
            {t('output.openFolder')}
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
            <button
              type="button"
              className="secondary-button output-accept-btn"
              disabled={acceptDisabled}
              onClick={() => setPushModalOpen(true)}
              aria-label="Push verified factory branch to bound local Git repository"
            >
              {ts('pushBranch.button')}
            </button>
          </>
        )}
        {generatedCodeArtifact?.artifact_text && (
          <button
            type="button"
            className="secondary-button output-accept-btn"
            onClick={onCopy}
            aria-label="Copy code to clipboard"
          >
            {copied ? t('output.copied') : t('output.copy')}
          </button>
        )}
      </div>
      <PushLocalBranchModal
        missionId={missionId}
        mission={mission}
        open={pushModalOpen}
        onClose={() => setPushModalOpen(false)}
      />
    </header>
  );
}

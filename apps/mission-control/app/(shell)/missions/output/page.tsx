"use client";

import React, { useState, useEffect, useCallback, useRef, Suspense } from 'react';
import Link from 'next/link';
import { useSearchParams } from 'next/navigation';
import { useArtifactData } from './hooks/useArtifactData';
import { OutputHeader } from './components/OutputHeader';
import { FileTreePane } from './components/FileTreePane';
import { CodeViewerPane } from './components/CodeViewerPane';
import { ReviewBatchBar } from './components/ReviewBatchBar';
import { ArtifactMetaPane } from './components/ArtifactMetaPane';
import { ComparisonReplayPane } from './components/ComparisonReplayPane';
import { LivePreviewPane } from './components/LivePreviewPane';
import { RequirementReceiptsPane } from './components/RequirementReceiptsPane';
import { ErrorRecoveryCard } from '../../../components/error-recovery-card';
import { useLocale } from '../../../components/locale-provider';
import { SkeletonLoader } from '../../../components/skeleton-loader';
import { EmptyState, SystemMessage } from '../../../components/status';
import {
  approveReviewArtifact,
  buildIdempotencyKey,
  fetchJson,
  getMissionOutputFolderStatus,
  getReviewApprovalStatus,
  missionApiUrl,
  openMissionOutputFolder,
  openMissionOutputInVsCode,
  startMissionPreview,
  stopMissionPreview,
  type MissionOutputFolderStatus,
  type MissionPreviewSession,
} from '../../../lib/api-client';
import { copyToClipboard } from '../../../lib/clipboard';
import { useCompanyUi } from '../../../lib/i18n-slices/company-ui';
import {
  REVIEW_REQUEST_TIMEOUT_MS,
  describeReviewFailure,
  describeRevisionResult,
  isUnknownReviewOutcome,
  type ReviewRevisionReport,
} from '../../../lib/review-revision';
import type { HunkDecision, InlineCommentDraft } from '../../../lib/diff-hunks';

type ApplyReviewResponse = { report?: ReviewRevisionReport };

/**
 * Full-page Output viewer — the dedicated IDE workspace for "show me what you built".
 *
 * Route: /missions/output?id={missionId}
 */
function OutputPageContent({ onRevisionApplied }: { onRevisionApplied: (summary: string) => void }) {
  const ui = useCompanyUi();
  const { t } = useLocale();
  const searchParams = useSearchParams();
  const missionId = searchParams.get('id') ?? '';

  const {
    mission,
    chainTrace,
    generatedCodeArtifact,
    allArtifacts,
    virtualFiles,
    sourceFilesByPath,
    workspaceTree,
    workspaceDiff,
    modifiedPaths,
    loadWorkspaceFile,
    loading,
    error,
  } = useArtifactData(missionId);

  const [selectedArtifactId, setSelectedArtifactId] = useState<string | null>(null);
  const [selectedFilePath, setSelectedFilePath] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const [copiedPath, setCopiedPath] = useState(false);

  const [folderStatus, setFolderStatus] = useState<MissionOutputFolderStatus | null>(null);
  const [previewSession, setPreviewSession] = useState<MissionPreviewSession | null>(null);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [previewError, setPreviewError] = useState<string | null>(null);
  const [accepted, setAccepted] = useState(false);
  const [accepting, setAccepting] = useState(false);
  const [acceptError, setAcceptError] = useState<string | null>(null);

  const [reviewComments, setReviewComments] = useState<InlineCommentDraft[]>([]);
  const [hunkDecisionsByFile, setHunkDecisionsByFile] = useState<
    Record<string, Record<string, HunkDecision>>
  >({});
  const [applyingReview, setApplyingReview] = useState(false);
  const [reviewError, setReviewError] = useState<string | null>(null);

  const activeArtifact =
    allArtifacts.find((a) => a.artifact_id === selectedArtifactId) ??
    generatedCodeArtifact ??
    allArtifacts[0] ??
    null;

  const activeDigest = (() => {
    const raw = (activeArtifact as { digest_sha256?: unknown } | null)?.digest_sha256;
    if (typeof raw === 'string' && raw.trim().length >= 8) {
      return raw.trim();
    }
    const text = activeArtifact?.artifact_text ?? '';
    let h1 = 0x811c9dc5;
    let h2 = 0x811c9dc5;
    for (let i = 0; i < text.length; i++) {
      h1 = Math.imul(h1 ^ text.charCodeAt(i), 0x01000193) >>> 0;
      h2 = Math.imul(h2 ^ text.charCodeAt(text.length - 1 - i), 0x01000193) >>> 0;
    }
    return `${text.length.toString(16)}-${h1.toString(16).padStart(8, '0')}${h2.toString(16).padStart(8, '0')}`;
  })();

  const revisionFingerprint =
    missionId && activeArtifact
      ? `${missionId}:${activeArtifact.artifact_id}:${activeArtifact.artifact_type}:${activeDigest}`
      : missionId;

  useEffect(() => {
    if (!missionId) return;
    let cancelled = false;
    getMissionOutputFolderStatus(missionId)
      .then((status) => {
        if (!cancelled) setFolderStatus(status);
      })
      .catch(() => {
        if (!cancelled) setFolderStatus(null);
      });
    return () => {
      cancelled = true;
    };
  }, [missionId]);

  useEffect(() => {
    if (!missionId || !revisionFingerprint) {
      setAccepted(false);
      return;
    }
    let cancelled = false;
    const storageKey = `mission-control:accepted-delivery:${revisionFingerprint}`;

    const readLocalFallback = (): boolean => {
      try {
        const stored = localStorage.getItem(storageKey);
        if (!stored) return false;
        const parsed = JSON.parse(stored) as { fingerprint?: unknown };
        return parsed.fingerprint === revisionFingerprint;
      } catch {
        return false;
      }
    };

    getReviewApprovalStatus('delivery', revisionFingerprint)
      .then((status) => {
        if (cancelled) return;
        if (status.approved) {
          setAccepted(true);
          if (status.receipt) {
            try {
              localStorage.setItem(storageKey, JSON.stringify(status.receipt));
            } catch {
              // Storage unavailable; server state remains authoritative.
            }
          }
        } else {
          setAccepted(false);
        }
      })
      .catch(() => {
        if (!cancelled) {
          setAccepted(readLocalFallback());
        }
      });

    return () => {
      cancelled = true;
    };
  }, [missionId, revisionFingerprint]);

  const handleAccept = useCallback(async () => {
    if (!missionId || !activeArtifact || !activeArtifact.artifact_text) return;
    setAccepting(true);
    setAcceptError(null);
    try {
      const receipt = await approveReviewArtifact({
        scope: 'delivery',
        fingerprint: revisionFingerprint,
        summary: `Accepted ${activeArtifact.artifact_type} (${activeArtifact.artifact_id}) for mission ${missionId}.`,
        metadata: {
          mission_id: missionId,
          artifact_id: activeArtifact.artifact_id,
          artifact_type: activeArtifact.artifact_type,
          artifact_digest: activeDigest,
          accepted_at: new Date().toISOString(),
        },
      });
      const key = `mission-control:accepted-delivery:${revisionFingerprint}`;
      localStorage.setItem(key, JSON.stringify(receipt));
      setAccepted(true);
    } catch (err) {
      setAcceptError(err instanceof Error ? err.message : 'Unable to accept delivery.');
    } finally {
      setAccepting(false);
    }
  }, [missionId, activeArtifact, activeDigest, revisionFingerprint]);

  const activeVirtualFile =
    virtualFiles.find((f) => f.path === selectedFilePath) ??
    (modifiedPaths.length > 0
      ? virtualFiles.find((f) => f.path === modifiedPaths[0])
      : undefined) ??
    virtualFiles[0] ??
    null;

  const handleSelectVirtualFile = useCallback(
    (filePath: string) => {
      setSelectedFilePath(filePath);
      if (workspaceTree?.workspace_id) {
        void loadWorkspaceFile(filePath);
      }
    },
    [workspaceTree?.workspace_id, loadWorkspaceFile],
  );

  const originalFileContent = activeVirtualFile
    ? sourceFilesByPath[activeVirtualFile.path] ?? sourceFilesByPath[activeVirtualFile.name] ?? null
    : null;

  const handleCopy = useCallback(async () => {
    const textToCopy = activeVirtualFile?.content ?? activeArtifact?.artifact_text;
    if (!textToCopy) return;
    const success = await copyToClipboard(textToCopy);
    if (success) {
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    }
  }, [activeVirtualFile, activeArtifact]);

  const handleCopyPath = useCallback(async () => {
    if (!folderStatus?.exists) return;
    const success = await copyToClipboard(folderStatus.path);
    if (success) {
      setCopiedPath(true);
      setTimeout(() => setCopiedPath(false), 1500);
    }
  }, [folderStatus]);

  useEffect(() => {
    if (!missionId) return;
    return () => {
      void stopMissionPreview(missionId).catch(() => {});
    };
  }, [missionId]);

  const handleTogglePreview = useCallback(async () => {
    if (!missionId) return;
    setPreviewError(null);
    if (previewSession) {
      await stopMissionPreview(missionId).catch(() => {});
      setPreviewSession(null);
      return;
    }
    setPreviewLoading(true);
    try {
      const session = await startMissionPreview(missionId);
      setPreviewSession(session);
    } catch (err) {
      setPreviewError(err instanceof Error ? err.message : 'Unable to start app preview.');
    } finally {
      setPreviewLoading(false);
    }
  }, [missionId, previewSession]);

  const handleOpenFolder = useCallback(() => {
    if (!missionId) return;
    void openMissionOutputFolder(missionId).catch((err) => {
      setPreviewError(err instanceof Error ? err.message : 'Unable to open output folder.');
    });
  }, [missionId]);

  const handleOpenVsCode = useCallback(() => {
    if (!missionId) return;
    void openMissionOutputInVsCode(missionId).catch((err) => {
      setPreviewError(err instanceof Error ? err.message : 'Unable to open output folder in VS Code.');
    });
  }, [missionId]);

  const hunkRevertsList = Object.entries(hunkDecisionsByFile).flatMap(([fp, map]) =>
    Object.entries(map)
      .filter(([, dec]) => dec === 'revert')
      .map(([hunkId]) => ({ file_path: fp, hunk_id: hunkId })),
  );

  // Kept only while a request's outcome is unknown, so a retry replays its result
  // instead of paying for the same revision twice.
  const pendingReviewRef = useRef<{ body: string; key: string } | null>(null);

  const submitReviewBatch = useCallback(
    async (commentsToApply: InlineCommentDraft[], revertsToApply: Array<{ file_path: string; hunk_id: string }>) => {
      if (!missionId || (commentsToApply.length === 0 && revertsToApply.length === 0)) return;
      setApplyingReview(true);
      setReviewError(null);
      const body = JSON.stringify({
        base_revision_fingerprint: revisionFingerprint,
        hunk_reverts: revertsToApply,
        comments: commentsToApply,
      });
      const pending = pendingReviewRef.current;
      const key = pending?.body === body ? pending.key : buildIdempotencyKey();
      pendingReviewRef.current = { body, key };
      try {
        const res = await fetchJson<ApplyReviewResponse>(
          missionApiUrl(`/v1/missions/${encodeURIComponent(missionId)}/apply-review-comments`),
          {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', 'Idempotency-Key': key },
            body,
            timeoutMs: REVIEW_REQUEST_TIMEOUT_MS,
          },
        );
        pendingReviewRef.current = null;
        onRevisionApplied(describeRevisionResult(res.report, ui));
      } catch (err) {
        if (!isUnknownReviewOutcome(err)) pendingReviewRef.current = null;
        setReviewError(describeReviewFailure(err, ui));
      } finally {
        setApplyingReview(false);
      }
    },
    [missionId, onRevisionApplied, revisionFingerprint, ui],
  );

  if (!missionId) {
    return (
      <div className="page shell-page">
        <EmptyState
          title="Choose a mission to view its output"
          action={
            <Link href="/missions/history" className="secondary-button shell-link-button">
              Open Mission History
            </Link>
          }
        >
          This page shows the code a mission generated. Open it from a mission&apos;s detail page,
          or pick one from Mission History.
        </EmptyState>
      </div>
    );
  }

  if (error) {
    return (
      <div className="page shell-page">
        <ErrorRecoveryCard
          headingLevel="h1"
          title={t('output.loadFailed')}
          message={error}
          whatYouCanDo="Ensure the mission exists and the local runtime gateway is reachable, then reload this page."
          onReload={() => window.location.reload()}
        />
      </div>
    );
  }

  const showFileTree = virtualFiles.length > 1 || allArtifacts.length > 1;
  const activeFilePath = activeVirtualFile?.path ?? 'output';
  const assignedSpecialist = String(
    (mission?.metadata as Record<string, unknown> | undefined)?.assigned_specialist_agent_id ??
      'AGENT-12-PYTHON',
  );

  return (
    <div
      style={{
        padding: 'var(--space-6)',
        maxWidth: '1240px',
        margin: '0 auto',
      }}
    >
      <OutputHeader
        missionId={missionId}
        mission={mission}
        generatedCodeArtifact={activeArtifact}
        loading={loading}
        onCopy={() => void handleCopy()}
        copied={copied}
        accepted={accepted}
        accepting={accepting}
        onAccept={() => void handleAccept()}
        canPreview={Boolean(folderStatus?.exists)}
        previewActive={Boolean(previewSession)}
        previewLoading={previewLoading}
        onTogglePreview={() => void handleTogglePreview()}
        canOpenFolder={Boolean(folderStatus?.exists && folderStatus.canOpenFolder)}
        onOpenFolder={handleOpenFolder}
      />

      {previewError && (
        <div style={{ marginBottom: 'var(--space-4)' }}>
          <SystemMessage tone="critical" title="Live preview error">
            <p>{previewError}</p>
          </SystemMessage>
        </div>
      )}

      {previewSession && (
        <LivePreviewPane
          missionId={missionId}
          mission={mission}
          session={previewSession}
          onStop={() => void handleTogglePreview()}
          onOpenFolder={folderStatus?.canOpenFolder ? handleOpenFolder : undefined}
          onOpenVsCode={folderStatus?.canOpenVsCode ? handleOpenVsCode : undefined}
          virtualFiles={virtualFiles}
          defaultFilePath={activeFilePath}
          applyingRevision={applyingReview}
          onQueueElementComment={(c) => setReviewComments((prev) => [...prev, c])}
          stagedReviewCount={reviewComments.length + hunkRevertsList.length}
          onApplyElementCommentNow={(c) =>
            void submitReviewBatch([...reviewComments, c], hunkRevertsList)
          }
        />
      )}

      {acceptError && (
        <div style={{ marginBottom: 'var(--space-4)' }}>
          <SystemMessage tone="critical" title="Delivery acceptance failed">
            <p>{acceptError}</p>
          </SystemMessage>
        </div>
      )}

      <ReviewBatchBar
        commentCount={reviewComments.length}
        revertCount={hunkRevertsList.length}
        applying={applyingReview}
        error={reviewError}
        lastSummary={null}
        onApply={() => void submitReviewBatch(reviewComments, hunkRevertsList)}
        onClear={() => {
          setReviewComments([]);
          setHunkDecisionsByFile({});
          setReviewError(null);
        }}
      />

      {folderStatus?.exists ? (
        <button
          type="button"
          onClick={() => void handleCopyPath()}
          className="output-path-card"
        >
          <span>
            📁 Delivered to: <code className="mono-id tone-text--info">{folderStatus.path}</code>
            {' '}({folderStatus.fileCount} file{folderStatus.fileCount === 1 ? '' : 's'})
          </span>
          <span className="output-path-hint">
            {copiedPath ? '✓ Copied path' : 'Copy local path'}
          </span>
        </button>
      ) : null}

      <div
        style={{
          display: 'grid',
          gridTemplateColumns: showFileTree ? '220px minmax(0, 1fr) 260px' : 'minmax(0, 1fr) 260px',
          gap: 'var(--space-4)',
          alignItems: 'start',
        }}
      >
        {showFileTree && (
          <FileTreePane
            artifacts={allArtifacts}
            selectedArtifactId={selectedArtifactId ?? activeArtifact?.artifact_id ?? null}
            onSelect={setSelectedArtifactId}
            virtualFiles={virtualFiles}
            selectedFilePath={activeVirtualFile?.path ?? null}
            onSelectFile={handleSelectVirtualFile}
            modifiedPaths={modifiedPaths}
          />
        )}

        <CodeViewerPane
          artifact={activeArtifact}
          loading={loading}
          activeFile={activeVirtualFile}
          originalFileContent={originalFileContent}
          workspaceDiffText={workspaceDiff?.diff ?? null}
          enableReviewMode={mission?.state === 'COMPLETE' || mission?.state === 'VERIFIED'}
          defaultSpecialistId={assignedSpecialist}
          hunkDecisions={hunkDecisionsByFile[activeFilePath] ?? {}}
          onToggleHunkDecision={(hunkId, next) =>
            setHunkDecisionsByFile((prev) => ({
              ...prev,
              [activeFilePath]: { ...(prev[activeFilePath] ?? {}), [hunkId]: next },
            }))
          }
          reviewComments={reviewComments}
          onAddReviewComment={(c) => setReviewComments((prev) => [...prev, c])}
          onRemoveReviewComment={(id) =>
            setReviewComments((prev) => prev.filter((item) => item.comment_id !== id))
          }
        />

        <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-4)' }}>
          <RequirementReceiptsPane
            missionId={missionId}
            mission={mission}
            chainTrace={chainTrace}
            loading={loading}
          />
          <ComparisonReplayPane mission={mission} />
          <ArtifactMetaPane artifact={activeArtifact} chainTrace={chainTrace} loading={loading} />
        </div>
      </div>
    </div>
  );
}

export default function OutputPage() {
  const [refreshTick, setRefreshTick] = useState(0);
  const [bannerNote, setBannerNote] = useState<string | null>(null);

  return (
    <Suspense
      fallback={
        <div className="page shell-page">
          <SkeletonLoader variant="panel" lines={4} label="Loading output viewer..." />
        </div>
      }
    >
      {bannerNote && (
        <div style={{ maxWidth: '1240px', margin: 'var(--space-4) auto 0', padding: '0 var(--space-6)' }}>
          <SystemMessage tone="info" title="Workspace Revision Updated">
            <p>{bannerNote}</p>
          </SystemMessage>
        </div>
      )}
      <OutputPageContent
        key={refreshTick}
        onRevisionApplied={(msg) => {
          setBannerNote(msg);
          setRefreshTick((k) => k + 1);
        }}
      />
    </Suspense>
  );
}

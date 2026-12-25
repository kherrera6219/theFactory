'use client';

import React from 'react';
import type { MissionBuildArtifactRecord, MissionChainTrace } from '../../../../lib/types';

interface ArtifactMetaPaneProps {
  artifact: MissionBuildArtifactRecord | null;
  chainTrace: MissionChainTrace | null;
  loading?: boolean;
}

function formatBytes(bytes: number): string {
  if (bytes === 0) return '0 B';
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

function countLines(text: string): number {
  if (!text) return 0;
  return text.split('\n').length;
}

/**
 * Right-column metadata pane for the Output page.
 * Shows artifact identity fields, storage provenance, and the
 * delivery_summary from the chain trace.
 */
export function ArtifactMetaPane({ artifact, chainTrace, loading = false }: ArtifactMetaPaneProps) {
  const deliverySummary = chainTrace?.delivery_summary ?? null;
  const filename = String(
    (artifact?.manifest as { filename?: string } | undefined)?.filename ??
      artifact?.artifact_id ??
      '—',
  );
  const lineCount = artifact?.artifact_text ? countLines(artifact.artifact_text) : null;

  return (
    <aside aria-label="Artifact metadata" className="artifact-meta-aside">
      {/* Artifact identity */}
      <section className="receipts-pane">
        <div className="receipts-pane-header">Artifact</div>
        {artifact ? (
          <dl className="artifact-meta-dl">
            <MetaRow label="File">
              <span className="mono-id code-pane-filename">{filename}</span>
            </MetaRow>
            <MetaRow label="Size">
              {formatBytes(artifact.size_bytes)}
              {lineCount !== null && (
                <span className="tone-text--neutral">
                  {' '}&mdash; {lineCount.toLocaleString()} lines
                </span>
              )}
            </MetaRow>
            <MetaRow label="Type">{artifact.artifact_type}</MetaRow>
            <MetaRow label="Storage">{artifact.storage_backend}</MetaRow>
            {artifact.digest_sha256 && (
              <MetaRow label="SHA-256">
                <span className="mono-id receipts-item-evidence">{artifact.digest_sha256}</span>
              </MetaRow>
            )}
            {artifact.created_at && (
              <MetaRow label="Created">
                <time dateTime={artifact.created_at}>
                  {new Date(artifact.created_at).toLocaleString()}
                </time>
              </MetaRow>
            )}
          </dl>
        ) : (
          <p className="artifact-meta-empty">
            {loading ? 'Loading artifact metadata...' : 'No artifact data.'}
          </p>
        )}
      </section>

      {/* Delivery summary */}
      {deliverySummary && (
        <section className="receipts-pane">
          <div className="receipts-pane-header">Delivery</div>
          <div className="artifact-meta-delivery">
            {deliverySummary.delivery_title && (
              <p className="artifact-meta-delivery-title">{deliverySummary.delivery_title}</p>
            )}
            {deliverySummary.delivery_summary && (
              <p className="artifact-meta-delivery-summary">{deliverySummary.delivery_summary}</p>
            )}
            {deliverySummary.usage_notes && (
              <p className="artifact-meta-delivery-notes">{deliverySummary.usage_notes}</p>
            )}
          </div>
        </section>
      )}
    </aside>
  );
}

// ── helpers ──────────────────────────────────────────────────────────────────

function MetaRow({
  label,
  children,
}: {
  label: string;
  children: React.ReactNode;
}) {
  return (
    <div className="artifact-meta-row">
      <dt className="artifact-meta-dt">{label}</dt>
      <dd className="artifact-meta-dd">{children}</dd>
    </div>
  );
}

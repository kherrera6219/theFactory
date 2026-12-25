"use client";

import { Panel } from "../../../components/panel";
import { EmptyState } from "../../../components/status";
import type { RepoReadinessReport } from "../../../lib/repo-readiness";
import { formatBytes, type RepoFile, type RepoFileOverlayAction } from "./types";

interface RepoStepSelectFilesProps {
  locked: boolean;
  fileFilter: string;
  onFileFilterChange: (value: string) => void;
  visibleFiles: RepoFile[];
  selectedCount: number;
  selectedLines: number;
  overlayCounts: Record<RepoFileOverlayAction, number>;
  readinessReport: RepoReadinessReport;
  onToggleFile: (path: string) => void;
  onUpdateOverlay: (path: string, action: RepoFileOverlayAction) => void;
  onSelectTopFiles: (count: number) => void;
  onClearSelection: () => void;
}

export function RepoStepSelectFiles({
  locked,
  fileFilter,
  onFileFilterChange,
  visibleFiles,
  selectedCount,
  selectedLines,
  overlayCounts,
  readinessReport,
  onToggleFile,
  onUpdateOverlay,
  onSelectTopFiles,
  onClearSelection,
}: RepoStepSelectFilesProps) {
  return (
    <Panel title="Step 2: Select Files and Overlay Actions" className={`step-panel ${locked ? "locked" : ""}`}>
      {locked && (
        <EmptyState title="File selection unlocks after import" compact>
          Import a ZIP archive to preview files, choose inclusion scope, and assign overlay actions.
        </EmptyState>
      )}
      {!locked && (
        <>
          <div className="inline-actions">
            <input
              type="text"
              value={fileFilter}
              onChange={(event) => onFileFilterChange(event.target.value)}
              placeholder="Filter files by path..."
            />
            <button type="button" className="secondary-button" onClick={() => onSelectTopFiles(25)}>
              Select Top 25
            </button>
            <button type="button" className="secondary-button" onClick={() => onSelectTopFiles(100)}>
              Select Top 100
            </button>
            <button type="button" className="secondary-button" onClick={onClearSelection}>
              Clear Selection
            </button>
          </div>
          <ul className="repo-file-list">
            {visibleFiles.map((file) => (
              <li key={file.path} className="repo-file-item">
                <label className="inline-toggle">
                  <input type="checkbox" checked={file.selected} onChange={() => onToggleFile(file.path)} />
                  <span>
                    {file.path} - {file.language} - {formatBytes(file.bytes)} - {file.estimatedLines} LOC
                  </span>
                </label>
                <label>
                  Overlay
                  <select
                    value={file.overlayAction}
                    onChange={(event) =>
                      onUpdateOverlay(file.path, event.target.value as RepoFileOverlayAction)
                    }
                  >
                    <option value="include">Include (direct edits)</option>
                    <option value="reference">Reference (context only)</option>
                    <option value="exclude">Exclude</option>
                  </select>
                </label>
              </li>
            ))}
          </ul>
          <p className="help-text">
            Selected: {selectedCount} files - {selectedLines} estimated lines - Overlays: include{" "}
            {overlayCounts.include}, reference {overlayCounts.reference}, exclude {overlayCounts.exclude}
          </p>
          <div data-testid="repo-preflight-readiness" className="repo-readiness-card">
            <p className="repo-readiness-title">
              Preflight Readiness Check:{" "}
              {readinessReport.primaryLanguage
                ? `${readinessReport.primaryLanguage} (${readinessReport.maturityTier?.tier ?? "Unmapped tier"})`
                : "Unrecognized primary language"}
            </p>
            <p className="help-text m-0">
              Included: {readinessReport.includedCount} · Excluded: {readinessReport.excludedCount} ·{" "}
              Manifests: {readinessReport.detectedManifests.length > 0 ? readinessReport.detectedManifests.join(", ") : "None"} ·{" "}
              Tests: {readinessReport.detectedTestFiles.length} · Size: {formatBytes(readinessReport.totalBytes)}
            </p>
            {readinessReport.maturityTier ? (
              <p className="help-text progress-pill--roles">
                Toolchain: {readinessReport.maturityTier.label}
              </p>
            ) : null}
            {readinessReport.warnings.length > 0 ? (
              <ul className="repo-readiness-warnings">
                {readinessReport.warnings.map((warning) => (
                  <li key={warning}>{warning}</li>
                ))}
              </ul>
            ) : null}
          </div>
        </>
      )}
    </Panel>
  );
}

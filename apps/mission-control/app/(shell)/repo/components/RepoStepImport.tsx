"use client";

import { Panel } from "../../../components/panel";
import type { RepoImportResponse } from "../../../lib/types";
import { RepoLocalGitBindFields } from "./RepoLocalGitBindFields";
import { formatBytes, type RepoSourceMode } from "./types";

interface RepoStepImportProps {
  sourceMode: RepoSourceMode;
  onSelectSourceMode: (mode: RepoSourceMode) => void;
  interactive: boolean;
  archiveFile: File | null;
  onArchiveChange: (file: File | null) => void;
  localPath: string;
  onLocalPathChange: (value: string) => void;
  gitUrl: string;
  onGitUrlChange: (value: string) => void;
  displayName: string;
  onDisplayNameChange: (value: string) => void;
  sourceRef: string;
  onSourceRefChange: (value: string) => void;
  subdirectory: string;
  onSubdirectoryChange: (value: string) => void;
  maxFiles: number;
  onMaxFilesChange: (value: number) => void;
  importing: boolean;
  onImport: () => void;
  importSnapshot: RepoImportResponse | null;
  importLogs: string[];
}

export function RepoStepImport({
  sourceMode,
  onSelectSourceMode,
  interactive,
  archiveFile,
  onArchiveChange,
  localPath,
  onLocalPathChange,
  gitUrl,
  onGitUrlChange,
  displayName,
  onDisplayNameChange,
  sourceRef,
  onSourceRefChange,
  subdirectory,
  onSubdirectoryChange,
  maxFiles,
  onMaxFilesChange,
  importing,
  onImport,
  importSnapshot,
  importLogs,
}: RepoStepImportProps) {
  const importDisabled =
    importing ||
    (sourceMode === "zip"
      ? !archiveFile
      : sourceMode === "local"
        ? !localPath.trim()
        : !gitUrl.trim());

  const importLabel = importing
    ? "Importing..."
    : sourceMode === "zip"
      ? "Import ZIP"
      : sourceMode === "local"
        ? "Import Local Workspace"
        : "Clone Git Workspace";

  return (
    <Panel title="Step 1: Import Repository Source" className="step-panel">
      <div className="inline-actions inline-actions--mb" role="tablist" aria-label="Repository source mode">
        <button
          type="button"
          role="tab"
          aria-selected={sourceMode === "zip"}
          className={sourceMode === "zip" ? "primary-button" : "secondary-button"}
          onClick={() => onSelectSourceMode("zip")}
        >
          ZIP Archive
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={sourceMode === "local"}
          className={sourceMode === "local" ? "primary-button" : "secondary-button"}
          onClick={() => onSelectSourceMode("local")}
        >
          Local Folder
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={sourceMode === "git"}
          className={sourceMode === "git" ? "primary-button" : "secondary-button"}
          onClick={() => onSelectSourceMode("git")}
        >
          Git URL
        </button>
      </div>

      {sourceMode === "zip" && (
        <>
          <label htmlFor="repo-archive">Repository ZIP archive</label>
          <div className="repo-url-row">
            <input
              id="repo-archive"
              disabled={!interactive}
              type="file"
              accept=".zip,application/zip"
              className="flex-1"
              onChange={(event) => onArchiveChange(event.target.files?.[0] ?? null)}
            />
            {archiveFile && (
              <span className="repo-local-hint muted">
                {archiveFile.name} - {formatBytes(archiveFile.size)}
              </span>
            )}
          </div>
        </>
      )}

      {sourceMode === "local" && (
        <div className="mb-3">
          <label htmlFor="repo-local-path">Local repository directory path</label>
          <input
            id="repo-local-path"
            type="text"
            className="full-width"
            value={localPath}
            onChange={(event) => onLocalPathChange(event.target.value)}
            placeholder="C:/projects/my-app or /workspace/my-app"
          />
          <RepoLocalGitBindFields
            localPath={localPath}
            onLocalPathChange={onLocalPathChange}
            sourceRef={sourceRef}
            onSourceRefChange={onSourceRefChange}
            displayName={displayName}
            subdirectory={subdirectory}
          />
        </div>
      )}

      {sourceMode === "git" && (
        <div className="mb-3">
          <label htmlFor="repo-git-url">Git repository URL</label>
          <input
            id="repo-git-url"
            type="text"
            className="full-width"
            value={gitUrl}
            onChange={(event) => onGitUrlChange(event.target.value)}
            placeholder="https://github.com/org/repo.git"
          />
        </div>
      )}

      <div className="filters-grid">
        <label>
          Display name
          <input
            type="text"
            value={displayName}
            onChange={(event) => onDisplayNameChange(event.target.value)}
            placeholder="sample-platform"
          />
        </label>
        <label>
          Source ref
          <input
            type="text"
            value={sourceRef}
            onChange={(event) => onSourceRefChange(event.target.value)}
            placeholder="main or commit SHA"
          />
        </label>
        <label>
          Subdirectory
          <input
            type="text"
            value={subdirectory}
            onChange={(event) => onSubdirectoryChange(event.target.value)}
            placeholder="/"
          />
        </label>
        <label>
          Max files
          <input
            type="number"
            min={50}
            max={800}
            value={maxFiles}
            onChange={(event) =>
              onMaxFilesChange(Math.max(50, Math.min(800, Number(event.target.value) || 300)))
            }
          />
        </label>
      </div>

      <div className="inline-actions">
        <button type="button" onClick={onImport} disabled={importDisabled}>
          {importLabel}
        </button>
      </div>

      {importSnapshot && (
        <ul className="summary-list">
          <li>
            <strong>Source</strong>
            <span>{importSnapshot.repository.display_name} ({importSnapshot.repository.source})</span>
          </li>
          {importSnapshot.repository.workspace_id && (
            <li>
              <strong>Workspace ID</strong>
              <span>{importSnapshot.repository.workspace_id}</span>
            </li>
          )}
          {importSnapshot.repository.base_commit && (
            <li>
              <strong>Base commit</strong>
              <span>{importSnapshot.repository.base_commit.slice(0, 12)}</span>
            </li>
          )}
          <li>
            <strong>Source ref</strong>
            <span>{importSnapshot.repository.source_ref || "zip-upload"}</span>
          </li>
          <li>
            <strong>Archive SHA-256</strong>
            <span>{importSnapshot.repository.archive_sha256.slice(0, 12)}</span>
          </li>
          <li>
            <strong>Root prefix</strong>
            <span>{importSnapshot.repository.root_prefix || "/"}</span>
          </li>
          <li>
            <strong>Files</strong>
            <span>{importSnapshot.stats.total_files}</span>
          </li>
          <li>
            <strong>Estimated lines</strong>
            <span>{importSnapshot.stats.estimated_total_lines}</span>
          </li>
        </ul>
      )}

      {importLogs.length > 0 && (
        <ul className="summary-list">
          {importLogs.map((line) => (
            <li key={line}>
              <span>{line}</span>
            </li>
          ))}
        </ul>
      )}
    </Panel>
  );
}

"use client";

import React, { useState } from "react";

import { StatusBadge, SystemMessage } from "../../../components/status";
import { electronShowOpenDialog, isElectron } from "../../../lib/electron-bridge";
import { useSprintTranslation } from "../../../lib/i18n-slices/sprints";
import { useCompanyUi } from "../../../lib/i18n-slices/company-ui";

export type LocalGitBindSummary = {
  binding_id?: string;
  project_id?: string;
  workspace_id?: string;
  base_commit?: string;
  dirty_tree_detected?: boolean;
  files_reparsed?: number;
  files_reused?: number;
};

interface RepoLocalGitBindFieldsProps {
  localPath: string;
  onLocalPathChange: (value: string) => void;
  sourceRef: string;
  onSourceRefChange: (value: string) => void;
  displayName: string;
  subdirectory: string;
}

export function RepoLocalGitBindFields({
  localPath,
  onLocalPathChange,
  sourceRef,
  onSourceRefChange,
  displayName,
  subdirectory,
}: RepoLocalGitBindFieldsProps) {
  const ui = useCompanyUi();
  const { ts } = useSprintTranslation();
  const [bindOptIn, setBindOptIn] = useState(false);
  const [syncing, setSyncing] = useState(false);
  const [bindError, setBindError] = useState<string | null>(null);
  const [summary, setSummary] = useState<LocalGitBindSummary | null>(null);

  const canBrowse = isElectron();

  async function handleBrowse() {
    const chosen = await electronShowOpenDialog({
      title: ts("repoBind.hostPathLabel"),
      properties: ["openDirectory"],
    });
    if (chosen && chosen[0]) {
      onLocalPathChange(chosen[0]);
      setBindError(null);
    }
  }

  async function handleBindMirror() {
    if (!localPath.trim()) return;
    setSyncing(true);
    setBindError(null);
    try {
      const resp = await fetch("/api/local/git-bridge/bind", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          host_path: localPath.trim(),
          display_name: displayName.trim() || undefined,
          branch: sourceRef.trim() || undefined,
          subdirectory: subdirectory.trim() || "/",
        }),
      });
      const data = (await resp.json().catch(() => ({}))) as Record<string, unknown>;
      if (!resp.ok) {
        throw new Error(
          typeof data.detail === "string" ? data.detail : `HTTP ${resp.status}`,
        );
      }
      const repo = (data.repository ?? {}) as Record<string, unknown>;
      const binding = (data.binding ?? {}) as Record<string, unknown>;
      const stats = (data.index_stats ?? {}) as Record<string, unknown>;
      if (typeof repo.branch === "string" && repo.branch) {
        onSourceRefChange(repo.branch);
      }
      setSummary({
        binding_id:
          typeof binding.binding_id === "string" ? binding.binding_id : undefined,
        project_id:
          typeof binding.project_id === "string" ? binding.project_id : undefined,
        workspace_id:
          typeof repo.workspace_id === "string" ? repo.workspace_id : undefined,
        base_commit:
          typeof repo.base_commit === "string"
            ? repo.base_commit
            : typeof data.synced_commit === "string"
              ? data.synced_commit
              : undefined,
        dirty_tree_detected: Boolean(
          repo.dirty_tree_detected ?? data.dirty_tree_detected,
        ),
        files_reparsed:
          typeof stats.files_reparsed === "number" ? stats.files_reparsed : undefined,
        files_reused:
          typeof stats.files_reused === "number" ? stats.files_reused : undefined,
      });
    } catch (err) {
      setBindError(
        err instanceof Error ? err.message : ui("Unable to sync bare Git mirror."),
      );
    } finally {
      setSyncing(false);
    }
  }

  return (
    <div className="repo-bind-box">
      <div className="inline-actions">
        <label htmlFor="repo-optin-git-bind">
          <input
            id="repo-optin-git-bind"
            type="checkbox"
            checked={bindOptIn}
            onChange={(e) => setBindOptIn(e.target.checked)}
          />{" "}
          <strong>{ts("repoBind.title")}</strong>
        </label>
        {canBrowse && (
          <button
            type="button"
            className="secondary-button"
            onClick={() => void handleBrowse()}
          >
            {ts("repoBind.browseButton")}
          </button>
        )}
      </div>
      <p className="muted">{ts("repoBind.subtitle")}</p>

      {bindOptIn && (
        <>
          <div className="inline-actions">
            <button
              type="button"
              className="secondary-button"
              disabled={syncing || !localPath.trim()}
              onClick={() => void handleBindMirror()}
            >
              {syncing ? ts("repoBind.bindingBusy") : ts("repoBind.bindButton")}
            </button>
          </div>

          {summary && (
            <div className="inline-actions">
              <StatusBadge tone={summary.dirty_tree_detected ? "warning" : "healthy"}>
                {summary.dirty_tree_detected
                  ? ts("repoBind.dirtyBadge")
                  : ts("repoBind.cleanBadge")}
              </StatusBadge>
              {summary.base_commit && (
                <span className="muted">
                  {ts("repoBind.lastCommit", {
                    commit: summary.base_commit.slice(0, 12),
                  })}
                </span>
              )}
              {typeof summary.files_reused === "number" && (
                <span className="muted">
                  {ui(
                    "Delta reused: {0} · reparsed: {1}",
                    summary.files_reused,
                    summary.files_reparsed ?? 0,
                  )}
                </span>
              )}
            </div>
          )}

          {bindError && (
            <SystemMessage tone="critical" title={ui("Local Git binding failed")}>
              {bindError}
            </SystemMessage>
          )}
        </>
      )}
    </div>
  );
}

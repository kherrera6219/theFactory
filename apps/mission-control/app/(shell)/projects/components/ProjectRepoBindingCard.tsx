"use client";

import React, { useCallback, useEffect, useState } from "react";

import { Panel } from "../../../components/panel";
import { EmptyState, StatusBadge, SystemMessage } from "../../../components/status";
import { electronShowOpenDialog, isElectron } from "../../../lib/electron-bridge";
import { useSprintTranslation } from "../../../lib/i18n-slices/sprints";
import { useCompanyUi } from "../../../lib/i18n-slices/company-ui";

type BindingRecord = {
  binding_id: string;
  project_id: string;
  display_path: string;
  default_branch: string;
  last_synced_commit?: string | null;
  dirty_tree_detected?: boolean;
  updated_at?: string | null;
};

interface ProjectRepoBindingCardProps {
  projectId: string | null;
}

export function ProjectRepoBindingCard({ projectId }: ProjectRepoBindingCardProps) {
  const ui = useCompanyUi();
  const { ts } = useSprintTranslation();
  const [binding, setBinding] = useState<BindingRecord | null>(null);
  const [hostPath, setHostPath] = useState("");
  const [branch, setBranch] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [unavailable, setUnavailable] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    void fetch("/api/local/git-bridge/bind")
      .then(async (resp) => (resp.ok ? ((await resp.json()) as { detail?: unknown }) : null))
      .then((data) => {
        if (!cancelled && typeof data?.detail === "string") setUnavailable(data.detail);
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, []);

  const loadBinding = useCallback(async (pid: string) => {
    try {
      const resp = await fetch(
        `/api/gateway/v1/projects/${encodeURIComponent(pid)}/repo-binding`,
      );
      if (!resp.ok) {
        throw new Error(`HTTP ${resp.status}`);
      }
      setLoadError(null);
      const data = (await resp.json()) as {
        bound?: boolean;
        binding?: BindingRecord | null;
      };
      setBinding(data.bound && data.binding ? data.binding : null);
      if (data.binding?.default_branch) {
        setBranch(data.binding.default_branch);
      }
    } catch (err) {
      setBinding(null);
      setLoadError(err instanceof Error ? err.message : ui("Request failed"));
    }
  }, [ui]);

  useEffect(() => {
    setError(null);
    setMessage(null);
    if (!projectId) {
      setBinding(null);
      return;
    }
    void loadBinding(projectId);
  }, [projectId, loadBinding]);

  if (!projectId) {
    return (
      <Panel title={ts("repoBind.title")} className="projects-full-span">
        <EmptyState title={ui("Select a project above to configure local Git binding")} compact>
          {ts("repoBind.subtitle")}
        </EmptyState>
      </Panel>
    );
  }

  async function handleBrowse() {
    const selected = await electronShowOpenDialog({
      title: ts("repoBind.hostPathLabel"),
      properties: ["openDirectory"],
    });
    if (selected && selected[0]) {
      setHostPath(selected[0]);
    }
  }

  async function handleBind() {
    if (!projectId || !hostPath.trim()) return;
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      const resp = await fetch("/api/local/git-bridge/bind", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          project_id: projectId,
          host_path: hostPath.trim(),
          branch: branch.trim() || undefined,
        }),
      });
      const data = (await resp.json().catch(() => ({}))) as Record<string, unknown>;
      if (!resp.ok) {
        throw new Error(
          typeof data.detail === "string" ? data.detail : `HTTP ${resp.status}`,
        );
      }
      await loadBinding(projectId);
      setMessage(ui("Bare Git mirror synced and delta-indexed."));
    } catch (err) {
      setError(err instanceof Error ? err.message : ui("Binding failed."));
    } finally {
      setBusy(false);
    }
  }

  async function handleIncrementalSync() {
    if (!projectId) return;
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      const resp = await fetch("/api/local/git-bridge/sync", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ project_id: projectId, branch: branch.trim() || undefined }),
      });
      const data = (await resp.json().catch(() => ({}))) as Record<string, unknown>;
      if (!resp.ok) {
        throw new Error(
          typeof data.detail === "string" ? data.detail : `HTTP ${resp.status}`,
        );
      }
      const stats = (data.index_stats ?? {}) as Record<string, unknown>;
      await loadBinding(projectId);
      setMessage(
        ui("Incremental fetch complete (reparsed={0}, reused={1}).", String(stats.files_reparsed ?? 0), String(stats.files_reused ?? 0)),
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : ui("Incremental sync failed."));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Panel title={`${ts("repoBind.title")}: ${projectId}`} className="projects-full-span">
      <p className="muted">{ts("repoBind.subtitle")}</p>

      {loadError && (
        <SystemMessage tone="warning" title={ts("repoBind.loadFailedTitle")}>
          {ts("repoBind.loadFailedBody", { reason: loadError })}
        </SystemMessage>
      )}
      {unavailable && (
        <SystemMessage tone="info" title={ts("repoBind.unavailableTitle")}>
          {unavailable}
        </SystemMessage>
      )}

      {binding && (
        <div className="sprint-kpi-strip">
          <span>
            <strong>{ui("Repo:")}</strong> {binding.display_path || binding.project_id}
          </span>
          <span>
            <strong>{ui("Branch:")}</strong> {binding.default_branch}
          </span>
          {binding.last_synced_commit && (
            <span>
              <strong>HEAD:</strong> {binding.last_synced_commit.slice(0, 12)}
            </span>
          )}
          <StatusBadge tone={binding.dirty_tree_detected ? "warning" : "healthy"}>
            {binding.dirty_tree_detected
              ? ts("repoBind.dirtyBadge")
              : ts("repoBind.cleanBadge")}
          </StatusBadge>
        </div>
      )}

      <div className="sprint-form-stack">
        <label htmlFor="project-bind-host-path">{ts("repoBind.hostPathLabel")}</label>
        <div className="inline-actions">
          <input
            id="project-bind-host-path"
            type="text"
            className="flex-1"
            value={hostPath}
            onChange={(e) => setHostPath(e.target.value)}
            placeholder="C:/projects/my-repo"
          />
          {isElectron() && (
            <button
              type="button"
              className="secondary-button"
              onClick={() => void handleBrowse()}
            >
              {ts("repoBind.browseButton")}
            </button>
          )}
        </div>

        <label htmlFor="project-bind-branch">{ts("repoBind.branchLabel")}</label>
        <input
          id="project-bind-branch"
          type="text"
          value={branch}
          onChange={(e) => setBranch(e.target.value)}
          placeholder="main"
        />

        <div className="inline-actions">
          <button
            type="button"
            disabled={busy || !hostPath.trim()}
            onClick={() => void handleBind()}
          >
            {busy ? ts("repoBind.bindingBusy") : ts("repoBind.bindButton")}
          </button>
          {binding && (
            <button
              type="button"
              className="secondary-button"
              disabled={busy}
              onClick={() => void handleIncrementalSync()}
            >
              {ts("repoBind.syncButton")}
            </button>
          )}
        </div>
      </div>

      {message && (
        <SystemMessage tone="success" title={ui("Mirror synced")}>
          {message}
        </SystemMessage>
      )}
      {error && (
        <SystemMessage tone="critical" title={ui("Local Git binding error")}>
          {error}
        </SystemMessage>
      )}
    </Panel>
  );
}

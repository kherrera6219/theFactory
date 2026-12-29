"use client";

import { useState } from "react";

import { StatusBadge } from "../../components/status";
import { fetchJson, missionApiUrl } from "../../lib/api-client";
import { useDeepWikiMemoryT } from "../../lib/i18n-slices/deepwiki-memory";

export interface PostmortemCandidateItem {
  candidate_id: string;
  project_id: string;
  owner: string;
  pack_id: string;
  category: string;
  language: string;
  topic: string;
  recurrence_count: number;
  mission_ids: string[];
  title: string;
  summary: string;
}

export interface PostmortemPromotedPayload {
  packId: string;
  owner: string;
  importId: string;
  digest: string;
  generation: number;
  approved: boolean;
}

export interface PostmortemDraftsDrawerProps {
  defaultProjectId?: string;
  disabled?: boolean;
  onPromoted: (staged: PostmortemPromotedPayload) => void;
}

export function PostmortemDraftsDrawer({
  defaultProjectId = "",
  disabled = false,
  onPromoted,
}: PostmortemDraftsDrawerProps) {
  const tm = useDeepWikiMemoryT();
  const [projectId, setProjectId] = useState(defaultProjectId);
  const [candidates, setCandidates] = useState<PostmortemCandidateItem[]>([]);
  const [scanned, setScanned] = useState(false);
  const [busy, setBusy] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  async function handleScan() {
    const cleanPid = projectId.trim();
    if (!cleanPid) return;
    setBusy(true);
    setErrorMsg(null);
    try {
      const resp = await fetchJson<{
        candidates: PostmortemCandidateItem[];
      }>(
        missionApiUrl(
          `/v1/knowledge-packs/postmortem/candidates?project_id=${encodeURIComponent(cleanPid)}&min_recurrence=1`,
        ),
      );
      setCandidates(resp.candidates ?? []);
      setScanned(true);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to scan post-mortem lessons.");
    } finally {
      setBusy(false);
    }
  }

  async function handlePromote(cand: PostmortemCandidateItem) {
    setBusy(true);
    setErrorMsg(null);
    try {
      const resp = await fetchJson<{
        pack_id: string;
        owner: string;
        candidate_digest: string;
        expected_generation: number;
        staged_import: { import_id: string; state: string };
      }>(missionApiUrl("/v1/knowledge-packs/postmortem/promote"), {
        method: "POST",
        body: JSON.stringify({
          project_id: cand.project_id,
          candidate_id: cand.candidate_id,
          title: cand.title,
          summary: cand.summary,
          language: cand.language,
          topic: cand.topic,
          category: cand.category,
        }),
      });
      onPromoted({
        packId: resp.pack_id,
        owner: resp.owner,
        importId: String(resp.staged_import?.import_id ?? ""),
        digest: String(resp.candidate_digest ?? ""),
        generation: Number(resp.expected_generation ?? 0),
        approved: resp.staged_import?.state === "approved",
      });
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to promote draft playbook.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="postmortem-drawer" aria-label={tm("postmortem.title")}>
      <strong>{tm("postmortem.title")}</strong>
      <div className="muted">{tm("postmortem.subtitle")}</div>
      <div className="postmortem-controls">
        <label htmlFor="postmortem-project-input" className="muted">
          {tm("postmortem.projectLabel")}:
        </label>
        <input
          id="postmortem-project-input"
          type="text"
          className="kl-owner-input"
          value={projectId}
          onChange={(e) => setProjectId(e.target.value)}
          placeholder="e.g. lunar-tactics"
        />
        <button
          type="button"
          className="secondary-button"
          disabled={disabled || busy || !projectId.trim()}
          onClick={() => void handleScan()}
        >
          {tm("postmortem.scanButton")}
        </button>
      </div>

      {errorMsg && (
        <div role="alert" className="kl-alert-error">
          {errorMsg}
        </div>
      )}

      {scanned && candidates.length === 0 && (
        <p className="muted">{tm("postmortem.empty")}</p>
      )}

      {candidates.length > 0 && (
        <ul className="card-list">
          {candidates.map((cand) => (
            <li key={cand.candidate_id} className="info-card">
              <div>
                <strong>{cand.title}</strong>{" "}
                <StatusBadge tone="info">{cand.language}</StatusBadge>{" "}
                <StatusBadge tone="warning">
                  {tm("postmortem.recurrence", { count: cand.recurrence_count })}
                </StatusBadge>
              </div>
              <p className="muted">{cand.summary}</p>
              <button
                type="button"
                className="primary-button"
                disabled={disabled || busy}
                onClick={() => void handlePromote(cand)}
              >
                {tm("postmortem.promoteButton")}
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

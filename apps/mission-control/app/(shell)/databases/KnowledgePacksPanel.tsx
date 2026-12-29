"use client";

import { useCallback, useEffect, useState } from "react";

import { Panel } from "../../components/panel";
import { StatusBadge, type StatusTone } from "../../components/status";
import { PostmortemDraftsDrawer } from "./PostmortemDraftsDrawer";

function packTone(state: string): StatusTone {
  const s = state.toLowerCase();
  if (s === "published" || s === "verified" || s === "ready") return "healthy";
  if (s === "pending" || s === "staged" || s === "approved" || s === "draft_for_review") return "info";
  if (s === "superseded" || s === "disabled") return "neutral";
  if (s === "failed" || s === "revoked" || s === "invalid") return "critical";
  return "warning";
}
import {
  approveKnowledgePack,
  getKnowledgePackRevisions,
  listKnowledgePacks,
  previewKnowledgePack,
  processKnowledgePackJobs,
  publishKnowledgePack,
  queryKnowledgePacks,
  revokeKnowledgePack,
  rollbackKnowledgePack,
  stageKnowledgePack,
  uploadKnowledgePack,
  type KnowledgePackRevisionsResponse,
  type KnowledgePackSummary,
} from "../../lib/api-client";

export function KnowledgePacksPanel() {
  const [packs, setPacks] = useState<KnowledgePackSummary[]>([]);
  const [selectedPack, setSelectedPack] = useState<string>("");
  const [scope, setScope] = useState<"organization" | "project">("organization");
  const [owner, setOwner] = useState<string>("default");
  const [revisionsData, setRevisionsData] = useState<KnowledgePackRevisionsResponse | null>(null);
  const [previewResult, setPreviewResult] = useState<Record<string, unknown> | null>(null);
  const [stagedInfo, setStagedInfo] = useState<{
    importId: string;
    digest: string;
    generation: number;
    approved: boolean;
  } | null>(null);
  const [queryText, setQueryText] = useState("");
  const [queryHits, setQueryHits] = useState<
    Array<{ id: string; title: string; summary: string; score: number }>
  >([]);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const loadPacks = useCallback(async () => {
    try {
      const resp = await listKnowledgePacks();
      setPacks(resp.packs ?? []);
      setErrorMessage(null);
      setSelectedPack((curr) => curr || resp.packs?.[0]?.pack_id || "");
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Failed to load knowledge packs");
    }
  }, []);

  const loadRevisions = useCallback(async (packName: string, targetScope = scope, targetOwner = owner) => {
    if (!packName) {
      setRevisionsData(null);
      return;
    }
    const cleanOwner = targetOwner.trim() || "default";
    try {
      const resp = await getKnowledgePackRevisions(packName, targetScope, cleanOwner);
      setRevisionsData(resp);
    } catch {
      setRevisionsData(null);
    }
  }, [scope, owner]);

  useEffect(() => {
    void loadPacks();
  }, [loadPacks]);

  useEffect(() => {
    if (selectedPack) {
      void loadRevisions(selectedPack);
    }
  }, [selectedPack, loadRevisions]);

  async function runAction(label: string, fn: () => Promise<void>) {
    setBusy(true);
    setErrorMessage(null);
    setStatusMessage(null);
    try {
      await fn();
    } catch (err) {
      setErrorMessage(`${label} failed: ${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setBusy(false);
    }
  }

  async function handlePreview(packName: string) {
    await runAction("Preview", async () => {
      const cleanOwner = owner.trim() || "default";
      const res = await previewKnowledgePack({ pack_name: packName, scope, owner: cleanOwner });
      setPreviewResult(res);
      setSelectedPack(packName);
      setStatusMessage(
        `Previewed ${packName} (${scope}/${cleanOwner}): ${String(res.eligible_count ?? 0)} eligible docs, 0 DB writes, $0.00 cost.`,
      );
      await loadRevisions(packName, scope, cleanOwner);
    });
  }

  async function handleStage(packName: string) {
    await runAction("Stage", async () => {
      const cleanOwner = owner.trim() || "default";
      const prev = await previewKnowledgePack({ pack_name: packName, scope, owner: cleanOwner });
      const digest = String(prev.candidate_digest ?? "");
      const generation = Number(revisionsData?.pack?.generation ?? prev.base_generation ?? 0);
      const res = await stageKnowledgePack({
        pack_name: packName,
        scope,
        owner: cleanOwner,
        idempotency_key: `ui-${scope}-${cleanOwner}-${packName}-${digest.slice(0, 12)}`,
        expected_digest: digest,
        expected_generation: generation,
      });
      const importId = String(res.import_id ?? "");
      setStagedInfo({ importId, digest, generation, approved: res.state === "approved" });
      setPreviewResult(prev);
      setStatusMessage(
        `Staged ${packName} (${scope}/${cleanOwner}) as draft import ${importId}. Hidden until approved & published.`,
      );
      await loadRevisions(packName, scope, cleanOwner);
    });
  }

  async function handleApprove() {
    if (!stagedInfo) return;
    await runAction("Approve", async () => {
      await approveKnowledgePack({
        import_id: stagedInfo.importId,
        expected_digest: stagedInfo.digest,
      });
      setStagedInfo({ ...stagedInfo, approved: true });
      setStatusMessage(`Approved exact digest ${stagedInfo.digest.slice(0, 12)}…`);
      await loadRevisions(selectedPack);
    });
  }

  async function handlePublish() {
    if (!stagedInfo) return;
    await runAction("Publish", async () => {
      const res = await publishKnowledgePack({
        import_id: stagedInfo.importId,
        expected_generation: stagedInfo.generation,
        expected_digest: stagedInfo.digest,
      });
      setStagedInfo(null);
      setStatusMessage(
        `Published generation ${String(res.generation ?? "?")} (${String(res.jobs_enqueued ?? 0)} mirror jobs queued).`,
      );
      await loadRevisions(selectedPack);
    });
  }

  async function handleQuery() {
    if (!queryText.trim()) return;
    await runAction("Query", async () => {
      const cleanOwner = owner.trim() || "default";
      const res = await queryKnowledgePacks({
        query: queryText.trim(),
        scope,
        owner: cleanOwner,
        review_import_id: stagedInfo?.importId,
        top_k: 5,
      });
      setQueryHits(res.results ?? []);
      const backendLabel = res.backend_used ? ` via ${res.backend_used}` : "";
      const cacheLabel = res.cache_hit ? " (cache hit)" : "";
      setStatusMessage(
        `Found ${res.results.length} result(s) across ${res.eligible_doc_count} eligible doc(s)${backendLabel}${cacheLabel}${stagedInfo ? " (review mode)" : ""}.`,
      );
    });
  }

  async function handleProcessJobs() {
    await runAction("Process mirror jobs", async () => {
      const res = await processKnowledgePackJobs({ limit: 100 });
      setStatusMessage(
        `Processed ${String(res.processed ?? 0)} jobs: ${String(res.verified ?? 0)} verified, ${String(res.skipped ?? 0)} skipped, ${String(res.failed ?? 0)} failed.`,
      );
      await loadRevisions(selectedPack);
    });
  }

  async function handleUploadZip(file: File) {
    await runAction("Upload pack ZIP", async () => {
      const buf = new Uint8Array(await file.arrayBuffer());
      let binary = "";
      for (let i = 0; i < buf.length; i += 0x8000) {
        binary += String.fromCharCode(...buf.subarray(i, i + 0x8000));
      }
      const res = await uploadKnowledgePack({ archive_b64: btoa(binary) });
      const packId = String(res.pack_id ?? "");
      setPreviewResult(res);
      setStatusMessage(
        `Uploaded custom pack ${packId}: ${String(res.eligible_count ?? 0)} eligible doc(s) validated offline. Ready to stage.`,
      );
      await loadPacks();
      if (packId) {
        setSelectedPack(packId);
        await loadRevisions(packId);
      }
    });
  }

  async function handleRollback(targetRevId: string) {
    if (!revisionsData?.pack) return;
    await runAction("Rollback", async () => {
      const res = await rollbackKnowledgePack({
        pack_key: revisionsData.pack_key,
        target_revision_id: targetRevId,
        expected_generation: revisionsData.pack!.generation,
        reason: "Operator rollback from Databases console",
      });
      setStatusMessage(`Rolled back to ${targetRevId} (generation ${String(res.generation ?? "?")}).`);
      await loadRevisions(selectedPack);
    });
  }

  async function handleRevoke(revId: string) {
    if (!revisionsData?.pack) return;
    await runAction("Revoke", async () => {
      const res = await revokeKnowledgePack({
        pack_key: revisionsData.pack_key,
        revision_id: revId,
        reason: "Operator revocation from Databases console",
      });
      setStatusMessage(
        `Revoked ${revId} (${String(res.affected_snapshot_count ?? 0)} pinned snapshot(s) flagged).`,
      );
      await loadRevisions(selectedPack);
    });
  }

  return (
    <Panel
      title="Knowledge Lake Packs"
      description="Preview, stage, review, approve, publish, roll back, and mirror curated playbook packs."
    >
      {errorMessage && (
        <div role="alert" className="kl-alert-error">
          {errorMessage}
        </div>
      )}
      {statusMessage && (
        <div role="status" className="kl-alert-status">
          {statusMessage}
        </div>
      )}

      <div className="kl-controls-row">
        <label htmlFor="kl-scope-select" className="muted">
          Scope:
        </label>
        <select
          id="kl-scope-select"
          value={scope}
          onChange={(e) => setScope(e.target.value === "project" ? "project" : "organization")}
        >
          <option value="organization">organization</option>
          <option value="project">project</option>
        </select>
        <label htmlFor="kl-owner-input" className="muted">
          Owner:
        </label>
        <input
          id="kl-owner-input"
          type="text"
          className="kl-owner-input"
          value={owner}
          onChange={(e) => setOwner(e.target.value)}
          placeholder="default"
        />
        <button type="button" className="secondary-button" disabled={busy} onClick={() => void loadPacks()}>
          Refresh Packs
        </button>
        <button type="button" className="secondary-button" disabled={busy} onClick={() => void handleProcessJobs()}>
          Process Mirror Jobs
        </button>
        <label className={busy ? "secondary-button kl-upload-label--disabled" : "secondary-button kl-upload-label"}>
          Upload Pack (.zip)
          <input
            type="file"
            accept=".zip,application/zip"
            disabled={busy}
            className="kl-upload-input"
            onChange={(e) => {
              const f = e.target.files?.[0];
              e.target.value = "";
              if (f) void handleUploadZip(f);
            }}
          />
        </label>
      </div>
      <div className="muted kl-policy-note">
        Local-first policy: preview and staging write zero external data ($0.00). External embedding APIs are
        only called during mirror processing when a cloud embedding provider is explicitly configured.
      </div>

      <PostmortemDraftsDrawer
        defaultProjectId={scope === "project" && owner !== "default" ? owner : ""}
        disabled={busy}
        onPromoted={(promoted) => {
          setScope("project");
          setOwner(promoted.owner);
          setSelectedPack(promoted.packId);
          setStagedInfo({
            importId: promoted.importId,
            digest: promoted.digest,
            generation: promoted.generation,
            approved: promoted.approved,
          });
          setStatusMessage(
            `Staged AGENT-06-IS post-mortem draft pack ${promoted.packId} (project/${promoted.owner}) as import ${promoted.importId}. Approve exact digest to publish.`,
          );
          void loadPacks();
          void loadRevisions(promoted.packId, "project", promoted.owner);
        }}
      />

      {packs.length > 0 && (
        <table className="data-table" aria-label="Registered Knowledge Lake packs">
          <thead>
            <tr>
              <th>Pack</th>
              <th>Version</th>
              <th>Docs</th>
              <th>Bytes</th>
              <th>Status</th>
              <th>Actions</th>
            </tr>
          </thead>
          <tbody>
            {packs.map((pack) => (
              <tr key={pack.pack_id}>
                <td>
                  <button
                    type="button"
                    className="secondary-button compact-btn--row"
                    onClick={() => setSelectedPack(pack.pack_id)}
                  >
                    <code>{pack.pack_id}</code>
                  </button>
                </td>
                <td>{pack.version}</td>
                <td>{pack.eligible_count}</td>
                <td>{pack.total_raw_bytes.toLocaleString()}</td>
                <td>
                  <StatusBadge
                    tone={pack.valid ? packTone(pack.release_status) : "critical"}
                    label={pack.valid ? pack.release_status : "invalid"}
                  />
                </td>
                <td className="kl-actions-cell">
                  <button
                    type="button"
                    className="secondary-button"
                    disabled={busy || !pack.valid}
                    onClick={() => void handlePreview(pack.pack_id)}
                  >
                    Preview
                  </button>
                  <button
                    type="button"
                    className="secondary-button"
                    disabled={busy || !pack.valid}
                    onClick={() => void handleStage(pack.pack_id)}
                  >
                    Stage Draft
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}

      {stagedInfo && (
        <div className="kl-staged-card">
          <strong>Staged import:</strong> <code>{stagedInfo.importId}</code> · digest{" "}
          <code>{stagedInfo.digest.slice(0, 12)}…</code>
          <div className="kl-staged-actions">
            <button
              type="button"
              className="secondary-button"
              disabled={busy || stagedInfo.approved}
              onClick={() => void handleApprove()}
            >
              {stagedInfo.approved ? "Approved" : "Approve Exact Digest"}
            </button>
            <button
              type="button"
              className="primary-button"
              disabled={busy || !stagedInfo.approved}
              onClick={() => void handlePublish()}
            >
              Publish
            </button>
          </div>
        </div>
      )}

      {previewResult && (() => {
        const diff = (previewResult.diff ?? {}) as Record<string, unknown>;
        const added = Array.isArray(diff.added) ? diff.added.length : 0;
        const changed = Array.isArray(diff.changed) ? diff.changed.length : 0;
        const unchanged = Array.isArray(diff.unchanged) ? diff.unchanged.length : 0;
        const removed = Array.isArray(diff.removed) ? diff.removed.length : 0;
        return (
          <div className="muted kl-preview-meta">
            Last preview: <code>{String(previewResult.pack_id ?? selectedPack)}</code> · digest{" "}
            <code>{String(previewResult.candidate_digest ?? "").slice(0, 16)}…</code> · diff +{added} / ~{changed} / ={unchanged} / -{removed} · excluded{" "}
            {Array.isArray(previewResult.excluded_unlisted_files)
              ? previewResult.excluded_unlisted_files.length
              : 0}{" "}
            unlisted file(s)
          </div>
        );
      })()}

      <div className="kl-query-row">
        <label htmlFor="kl-preview-query" className="muted">
          Test retrieval:
        </label>
        <input
          id="kl-preview-query"
          type="text"
          className="kl-query-input"
          value={queryText}
          onChange={(e) => setQueryText(e.target.value)}
          placeholder="e.g. Write a user story with observable acceptance criteria"
        />
        <button type="button" className="secondary-button" disabled={busy} onClick={() => void handleQuery()}>
          Search
        </button>
      </div>

      {queryHits.length > 0 && (
        <ul className="kl-query-hits">
          {queryHits.map((hit) => (
            <li key={hit.id} className="kl-query-hit">
              <code>{hit.id}</code> — <strong>{hit.title}</strong> (score {hit.score})
            </li>
          ))}
        </ul>
      )}

      {revisionsData && (
        <div className="mt-4">
          <div className="kl-revisions-head">
            <span className="muted">
              Selected: <code>{revisionsData.pack_key}</code> (gen{" "}
              {revisionsData.pack?.generation ?? 0})
            </span>
            {Object.entries(revisionsData.store_status ?? {}).map(([store, st]) => (
              <StatusBadge key={store} tone={packTone(st)} label={`${store}: ${st}`} />
            ))}
          </div>
          {revisionsData.revisions.length > 0 && (
            <table className="data-table" aria-label="Knowledge pack revision history">
              <thead>
                <tr>
                  <th>Revision</th>
                  <th>Label</th>
                  <th>State</th>
                  <th>Approved By</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {revisionsData.revisions.map((rev) => (
                  <tr key={rev.revision_id}>
                    <td><code>{rev.revision_id}</code></td>
                    <td>{rev.release_label}</td>
                    <td><StatusBadge tone={packTone(rev.state)} label={rev.state} /></td>
                    <td>{rev.approval_actor ?? "—"}</td>
                    <td className="kl-actions-cell">
                      {rev.state === "superseded" && (
                        <button
                          type="button"
                          className="secondary-button"
                          disabled={busy}
                          onClick={() => void handleRollback(rev.revision_id)}
                        >
                          Roll Back
                        </button>
                      )}
                      {rev.state === "published" && (
                        <button
                          type="button"
                          className="secondary-button"
                          disabled={busy}
                          onClick={() => void handleRevoke(rev.revision_id)}
                        >
                          Revoke
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      )}
    </Panel>
  );
}

"use client";

import { useState } from "react";

import { StatusBadge } from "../../../components/status";
import { useDeepWikiMemoryT } from "../../../lib/i18n-slices/deepwiki-memory";
import { updateProjectDecision } from "../../../lib/project-decisions";

export interface ImportedRepoRuleSuggestion {
  decision_id: string;
  project_id: string;
  decision_key: string;
  title: string;
  value: string;
  status: string;
  metadata?: {
    source_file?: string;
    line?: number;
  };
}

export interface DiscoveredRepoConventions {
  project_id: string;
  detected_files: string[];
  staged_count: number;
  quarantined_count: number;
  staged_suggestions: ImportedRepoRuleSuggestion[];
}

export interface RepoRulesSuggestionBannerProps {
  conventions: DiscoveredRepoConventions | null | undefined;
}

export function RepoRulesSuggestionBanner({
  conventions,
}: RepoRulesSuggestionBannerProps) {
  const tm = useDeepWikiMemoryT();
  const [dismissedIds, setDismissedIds] = useState<Record<string, string>>({});
  const [pendingIds, setPendingIds] = useState<Record<string, boolean>>({});
  const [actionError, setActionError] = useState<string | null>(null);

  if (
    !conventions ||
    (conventions.staged_suggestions.length === 0 && conventions.quarantined_count === 0)
  ) {
    return null;
  }

  async function handleAction(item: ImportedRepoRuleSuggestion, nextStatus: "approved" | "forgotten") {
    setActionError(null);
    setPendingIds((prev) => ({ ...prev, [item.decision_id]: true }));
    try {
      await updateProjectDecision(item.project_id, item.decision_id, { status: nextStatus });
      setDismissedIds((prev) => ({ ...prev, [item.decision_id]: nextStatus }));
    } catch (err) {
      setActionError(
        err instanceof Error
          ? err.message
          : `Failed to ${nextStatus === "approved" ? "approve" : "dismiss"} rule "${item.title}".`,
      );
    } finally {
      setPendingIds((prev) => {
        const next = { ...prev };
        delete next[item.decision_id];
        return next;
      });
    }
  }

  const pendingItems = conventions.staged_suggestions.filter(
    (s) => !dismissedIds[s.decision_id],
  );

  return (
    <section className="repo-rules-banner" aria-label={tm("repoRules.title")}>
      <strong>{tm("repoRules.title")}</strong>
      <p className="muted">{tm("repoRules.subtitle")}</p>

      {actionError && (
        <div role="alert" className="kl-alert-error">
          {actionError}
        </div>
      )}

      {conventions.quarantined_count > 0 && (
        <div role="status" className="kl-alert-error">
          {tm("repoRules.quarantinedWarning", { count: conventions.quarantined_count })}
        </div>
      )}

      {pendingItems.length > 0 && (
        <ul className="card-list">
          {pendingItems.map((item) => {
            const busy = Boolean(pendingIds[item.decision_id]);
            return (
              <li key={item.decision_id} className="info-card">
                <div>
                  <strong>{item.title}</strong>{" "}
                  <StatusBadge tone="warning">{item.decision_key}</StatusBadge>
                </div>
                <p>{item.value}</p>
                <div className="inline-actions">
                  <button
                    type="button"
                    className="primary-button"
                    disabled={busy}
                    onClick={() => void handleAction(item, "approved")}
                  >
                    {tm("repoRules.approve")}
                  </button>
                  <button
                    type="button"
                    className="secondary-button"
                    disabled={busy}
                    onClick={() => void handleAction(item, "forgotten")}
                  >
                    {tm("repoRules.dismiss")}
                  </button>
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}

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

  if (
    !conventions ||
    (conventions.staged_suggestions.length === 0 && conventions.quarantined_count === 0)
  ) {
    return null;
  }

  async function handleAction(item: ImportedRepoRuleSuggestion, nextStatus: "approved" | "forgotten") {
    try {
      await updateProjectDecision(item.project_id, item.decision_id, { status: nextStatus });
    } catch {
      // Allow offline preview interaction even when DB decision row was dry-run staged.
    }
    setDismissedIds((prev) => ({ ...prev, [item.decision_id]: nextStatus }));
  }

  const pendingItems = conventions.staged_suggestions.filter(
    (s) => !dismissedIds[s.decision_id],
  );

  return (
    <section className="repo-rules-banner" aria-label={tm("repoRules.title")}>
      <strong>{tm("repoRules.title")}</strong>
      <p className="muted">{tm("repoRules.subtitle")}</p>

      {conventions.quarantined_count > 0 && (
        <div role="status" className="kl-alert-error">
          {tm("repoRules.quarantinedWarning", { count: conventions.quarantined_count })}
        </div>
      )}

      {pendingItems.length > 0 && (
        <ul className="card-list">
          {pendingItems.map((item) => (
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
                  onClick={() => void handleAction(item, "approved")}
                >
                  {tm("repoRules.approve")}
                </button>
                <button
                  type="button"
                  className="secondary-button"
                  onClick={() => void handleAction(item, "forgotten")}
                >
                  {tm("repoRules.dismiss")}
                </button>
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

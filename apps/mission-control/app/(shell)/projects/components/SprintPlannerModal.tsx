"use client";

import React, { useEffect, useState } from "react";

import { SystemMessage } from "../../../components/status";
import { useSprintTranslation } from "../../../lib/i18n-slices/sprints";

interface SprintPlannerModalProps {
  projectId: string;
  open: boolean;
  onClose: () => void;
  onCreated: (sprintId: string) => void;
}

const SPECIALIST_LANGUAGES = [
  "python",
  "typescript",
  "javascript",
  "go",
  "rust",
  "java",
  "csharp",
  "cpp",
  "ruby",
  "php",
  "kotlin",
  "scala",
  "zig",
] as const;

export function SprintPlannerModal({
  projectId,
  open,
  onClose,
  onCreated,
}: SprintPlannerModalProps) {
  const { ts } = useSprintTranslation();
  const [title, setTitle] = useState("");
  const [epicPrompt, setEpicPrompt] = useState("");
  const [defaultLanguage, setDefaultLanguage] = useState("python");
  const [budgetCap, setBudgetCap] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        onClose();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, onClose]);

  if (!open) {
    return null;
  }

  async function handleSubmit(event: React.FormEvent) {
    event.preventDefault();
    if (!title.trim() || !epicPrompt.trim()) return;
    setSubmitting(true);
    setError(null);
    const parsedCap = budgetCap.trim() ? Number(budgetCap.trim()) : undefined;
    if (parsedCap !== undefined && (!Number.isFinite(parsedCap) || parsedCap <= 0)) {
      setError("Budget cap must be a positive USD number.");
      setSubmitting(false);
      return;
    }

    try {
      const resp = await fetch(
        `/api/gateway/v1/projects/${encodeURIComponent(projectId)}/sprints`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            title: title.trim(),
            epic_prompt: epicPrompt.trim(),
            default_language: defaultLanguage,
            ...(parsedCap ? { budget_cap_usd: parsedCap } : {}),
          }),
        },
      );
      const data = (await resp.json().catch(() => ({}))) as Record<string, unknown>;
      if (!resp.ok) {
        throw new Error(
          typeof data.detail === "string" ? data.detail : `HTTP ${resp.status}`,
        );
      }
      const sprint = (data.sprint ?? {}) as { sprint_id?: string };
      setTitle("");
      setEpicPrompt("");
      setBudgetCap("");
      if (sprint.sprint_id) {
        onCreated(sprint.sprint_id);
      }
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to create Sprint plan.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div
      className="sprint-modal-backdrop"
      role="dialog"
      aria-modal="true"
      aria-labelledby="sprint-planner-modal-title"
    >
      <div className="sprint-modal-card">
        <h2 id="sprint-planner-modal-title">{ts("sprint.plannerTitle")}</h2>
        <form className="sprint-form-stack" onSubmit={(e) => void handleSubmit(e)}>
          <label htmlFor="sprint-title-input">{ts("sprint.titleLabel")}</label>
          <input
            id="sprint-title-input"
            type="text"
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            placeholder="Q1 Billing & Audit Refactor"
          />

          <label htmlFor="sprint-lang-select">{ts("sprint.langLabel")}</label>
          <select
            id="sprint-lang-select"
            value={defaultLanguage}
            onChange={(e) => setDefaultLanguage(e.target.value)}
          >
            {SPECIALIST_LANGUAGES.map((lang) => (
              <option key={lang} value={lang}>
                {lang}
              </option>
            ))}
          </select>

          <label htmlFor="sprint-budget-input">{ts("sprint.budgetLabel")}</label>
          <input
            id="sprint-budget-input"
            type="number"
            step="0.01"
            min="0.05"
            value={budgetCap}
            onChange={(e) => setBudgetCap(e.target.value)}
            placeholder="10.00"
          />

          <label htmlFor="sprint-epic-textarea">{ts("sprint.epicLabel")}</label>
          <textarea
            id="sprint-epic-textarea"
            rows={5}
            value={epicPrompt}
            onChange={(e) => setEpicPrompt(e.target.value)}
            placeholder={
              "- Add invoice validation rules in billing/validators.py\n- Add ledger export formatter in billing/exporter.py"
            }
          />

          <div className="inline-actions">
            <button
              type="submit"
              className="primary-button"
              disabled={submitting || !title.trim() || !epicPrompt.trim()}
            >
              {submitting ? "Planning..." : ts("sprint.submitPlan")}
            </button>
            <button
              type="button"
              className="secondary-button"
              onClick={onClose}
            >
              {ts("sprint.cancel")}
            </button>
          </div>
        </form>

        {error && (
          <SystemMessage tone="critical" title="Sprint planning error">
            {error}
          </SystemMessage>
        )}
      </div>
    </div>
  );
}

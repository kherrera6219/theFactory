"use client";

import React, { useEffect, useRef, useState } from "react";

import { SystemMessage } from "../../../../components/status";
import { useSprintTranslation } from "../../../../lib/i18n-slices/sprints";
import type { MissionRecord } from "../../../../lib/types";
import { useCompanyUi } from "../../../../lib/i18n-slices/company-ui";

const FOCUSABLE_SELECTOR = [
  "a[href]",
  "button:not([disabled])",
  "input:not([disabled])",
  "select:not([disabled])",
  "textarea:not([disabled])",
  '[tabindex]:not([tabindex="-1"])',
].join(", ");

interface PushLocalBranchModalProps {
  missionId: string;
  mission: MissionRecord | null;
  open: boolean;
  onClose: () => void;
}

type PushBranchResult = {
  branch_name: string;
  pushed_commit: string;
  base_branch?: string;
  review_commands?: string[];
};

function defaultFactoryBranch(missionId: string): string {
  const slug = missionId
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9._-]+/g, "-")
    .replace(/^-+|-+$/g, "");
  return `factory/${slug || "delivery"}`;
}

export function PushLocalBranchModal({
  missionId,
  mission,
  open,
  onClose,
}: PushLocalBranchModalProps) {
  const ui = useCompanyUi();
  const { ts } = useSprintTranslation();
  const [branchName, setBranchName] = useState(() => defaultFactoryBranch(missionId));
  const [forceUpdate, setForceUpdate] = useState(false);
  const [pushing, setPushing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<PushBranchResult | null>(null);
  const dialogRef = useRef<HTMLDivElement | null>(null);
  const branchInputRef = useRef<HTMLInputElement | null>(null);
  const previousFocusRef = useRef<HTMLElement | null>(null);

  useEffect(() => {
    setBranchName(defaultFactoryBranch(missionId));
    setResult(null);
    setError(null);
  }, [missionId]);

  useEffect(() => {
    if (!open) return;
    previousFocusRef.current =
      document.activeElement instanceof HTMLElement ? document.activeElement : null;
    branchInputRef.current?.focus();

    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.preventDefault();
        onClose();
        return;
      }
      if (event.key !== "Tab") {
        return;
      }
      const container = dialogRef.current;
      if (!container) {
        return;
      }
      const focusables = Array.from(
        container.querySelectorAll<HTMLElement>(FOCUSABLE_SELECTOR),
      ).filter((el) => !el.hasAttribute("hidden"));
      if (focusables.length === 0) {
        event.preventDefault();
        return;
      }
      const first = focusables[0];
      const last = focusables[focusables.length - 1];
      const active = document.activeElement;
      if (event.shiftKey && (active === first || !container.contains(active))) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && (active === last || !container.contains(active))) {
        event.preventDefault();
        first.focus();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => {
      window.removeEventListener("keydown", onKeyDown);
      const target = previousFocusRef.current;
      previousFocusRef.current = null;
      if (target && target.isConnected) {
        target.focus();
      }
    };
  }, [open, onClose]);

  if (!open) {
    return null;
  }

  const projectId =
    mission?.project_id ||
    (typeof mission?.metadata?.project_id === "string"
      ? mission.metadata.project_id
      : undefined);

  async function handlePush(event: React.FormEvent) {
    event.preventDefault();
    setPushing(true);
    setError(null);
    setResult(null);
    try {
      const resp = await fetch("/api/local/git-bridge/push-branch", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          mission_id: missionId,
          ...(projectId ? { project_id: projectId } : {}),
          branch_name: branchName.trim(),
          force_update: forceUpdate,
        }),
      });
      const data = (await resp.json().catch(() => ({}))) as Record<string, unknown>;
      if (!resp.ok) {
        throw new Error(
          typeof data.detail === "string" ? data.detail : `HTTP ${resp.status}`,
        );
      }
      setResult({
        branch_name:
          typeof data.branch_name === "string" ? data.branch_name : branchName.trim(),
        pushed_commit:
          typeof data.pushed_commit === "string" ? data.pushed_commit : "",
        base_branch:
          typeof data.base_branch === "string" ? data.base_branch : "main",
        review_commands: Array.isArray(data.review_commands)
          ? (data.review_commands as string[])
          : undefined,
      });
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : ui("Unable to push verified branch to local repository."),
      );
    } finally {
      setPushing(false);
    }
  }

  return (
    <div
      className="sprint-modal-backdrop"
      role="dialog"
      aria-modal="true"
      aria-labelledby="push-local-branch-title"
    >
      <div ref={dialogRef} className="sprint-modal-card">
        <h2 id="push-local-branch-title">{ts("pushBranch.modalTitle")}</h2>
        <p className="muted">{ts("pushBranch.modalDesc")}</p>

        <form className="sprint-form-stack" onSubmit={(e) => void handlePush(e)}>
          <label htmlFor="push-factory-branch-input">
            {ts("pushBranch.branchInputLabel")}
          </label>
          <input
            ref={branchInputRef}
            id="push-factory-branch-input"
            type="text"
            value={branchName}
            onChange={(e) => setBranchName(e.target.value)}
            placeholder="factory/mission-slug"
          />

          <label htmlFor="push-factory-force-chk">
            <input
              id="push-factory-force-chk"
              type="checkbox"
              checked={forceUpdate}
              onChange={(e) => setForceUpdate(e.target.checked)}
            />{" "}
            {ts("pushBranch.forceLabel")}
          </label>

          <div className="inline-actions">
            <button
              type="submit"
              className="primary-button"
              disabled={pushing || !branchName.trim()}
            >
              {pushing ? ts("pushBranch.pushing") : ts("pushBranch.submitButton")}
            </button>
            <button
              type="button"
              className="secondary-button"
              onClick={onClose}
            >
              {ts("pushBranch.closeButton")}
            </button>
          </div>
        </form>

        {error && (
          <SystemMessage tone="critical" title={ui("Branch push blocked")}>
            {error}
          </SystemMessage>
        )}

        {result && (
          <div className="sprint-form-stack">
            <SystemMessage
              tone="success"
              title={ts("pushBranch.successTitle", { branch: result.branch_name })}
            >
              {ui(
                "Commit {0} pushed without altering your working tree.",
                result.pushed_commit.slice(0, 12),
              )}
            </SystemMessage>
            {result.review_commands && result.review_commands.length > 0 && (
              <pre className="repo-command-pre">
                {result.review_commands.join("\n")}
              </pre>
            )}
          </div>
        )}
      </div>
    </div>
  );
}

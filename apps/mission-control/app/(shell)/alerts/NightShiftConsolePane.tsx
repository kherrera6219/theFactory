"use client";

import { useCallback, useEffect, useId, useState } from "react";

import { Panel } from "../../components/panel";
import { EmptyState, StatusBadge, SystemMessage } from "../../components/status";
import {
  ApiError,
  fetchJson,
  listOperationsProjects,
  missionApiUrl,
} from "../../lib/api-client";
import type { OperationsProjectRecord } from "../../lib/types";
import { useCompanyUi } from "../../lib/i18n-slices/company-ui";

export type NightShiftRoutingMode =
  | "local_ollama"
  | "tier4_economy"
  | "tiered_standard";

export type NightShiftPolicyRecord = {
  project_id: string;
  enabled: boolean;
  manual_path_verified: boolean;
  cron_expr: string;
  timezone: string;
  nightly_cap_usd: number;
  weekly_cap_usd: number;
  routing_mode: NightShiftRoutingMode;
  ollama_model: string | null;
  enabled_jobs: string[];
  pause_when_active_missions: boolean;
  emergency_stopped: boolean;
  last_run_at: string | null;
  next_run_at: string | null;
};

export type NightShiftDryRunResult = {
  executed: boolean;
  reason?: string;
  read_only?: boolean;
  project_id?: string;
  run?: {
    run_id?: string;
    status?: string;
    spent_usd?: number;
  };
  proposals?: Array<{ proposal_id: string; title: string }>;
};

const AVAILABLE_JOBS: ReadonlyArray<{ key: string; label: string }> = [
  { key: "cve_dep_hygiene", label: "CVE & dependency hygiene" },
  { key: "dep_absorption_trial", label: "Dependency absorption trial" },
  { key: "security_license_scan", label: "Security & license scan" },
  { key: "workflow_replay", label: "Workflow replay regression check" },
  { key: "issue_reproduction", label: "Open issue reproduction" },
];

const ROUTING_MODE_OPTIONS: ReadonlyArray<{
  value: NightShiftRoutingMode;
  label: string;
}> = [
  { value: "local_ollama", label: "Local Ollama ($0 cloud spend)" },
  { value: "tier4_economy", label: "Tier 4 Economy (low-cost cloud)" },
  { value: "tiered_standard", label: "Tiered Standard (balanced)" },
];

function isAbortError(err: unknown): boolean {
  return err instanceof Error && err.name === "AbortError";
}

function isFeatureDisabled409(err: unknown): boolean {
  if (err instanceof ApiError && err.statusCode === 409) {
    return true;
  }
  const msg = err instanceof Error ? err.message : "";
  return msg.includes("NIGHTSHIFT_SCHEDULER_ENABLED");
}

export function NightShiftConsolePane({
  initialProjectId = "",
}: {
  initialProjectId?: string;
}) {
  const ui = useCompanyUi();
  const baseId = useId();
  const [projects, setProjects] = useState<OperationsProjectRecord[]>([]);
  const [projectIdInput, setProjectIdInput] = useState(initialProjectId);
  const [activeProjectId, setActiveProjectId] = useState(initialProjectId.trim());

  const [policy, setPolicy] = useState<NightShiftPolicyRecord | null>(null);
  const [enabled, setEnabled] = useState(false);
  const [cronExpr, setCronExpr] = useState("0 2 * * *");
  const [timezone, setTimezone] = useState("UTC");
  const [nightlyCapUsd, setNightlyCapUsd] = useState("0.50");
  const [weeklyCapUsd, setWeeklyCapUsd] = useState("2.50");
  const [routingMode, setRoutingMode] =
    useState<NightShiftRoutingMode>("tier4_economy");
  const [ollamaModel, setOllamaModel] = useState("");
  const [enabledJobs, setEnabledJobs] = useState<string[]>(
    AVAILABLE_JOBS.map((j) => j.key),
  );
  const [pauseWhenActive, setPauseWhenActive] = useState(true);
  const [emergencyStopped, setEmergencyStopped] = useState(false);

  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [runningDryRun, setRunningDryRun] = useState(false);
  const [flagDisabled, setFlagDisabled] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [dryRunResult, setDryRunResult] = useState<NightShiftDryRunResult | null>(
    null,
  );

  const applyPolicy = useCallback((record: NightShiftPolicyRecord) => {
    setPolicy(record);
    setEnabled(Boolean(record.enabled));
    setCronExpr(record.cron_expr || "0 2 * * *");
    setTimezone(record.timezone || "UTC");
    setNightlyCapUsd(Number(record.nightly_cap_usd ?? 0.5).toFixed(2));
    setWeeklyCapUsd(Number(record.weekly_cap_usd ?? 2.5).toFixed(2));
    const mode = record.routing_mode;
    setRoutingMode(
      mode === "local_ollama" ||
        mode === "tier4_economy" ||
        mode === "tiered_standard"
        ? mode
        : "tier4_economy",
    );
    setOllamaModel(record.ollama_model ?? "");
    setEnabledJobs(
      Array.isArray(record.enabled_jobs)
        ? record.enabled_jobs
        : AVAILABLE_JOBS.map((j) => j.key),
    );
    setPauseWhenActive(Boolean(record.pause_when_active_missions));
    setEmergencyStopped(Boolean(record.emergency_stopped));
  }, []);

  useEffect(() => {
    let cancelled = false;
    void (async () => {
      try {
        const list = await listOperationsProjects(100);
        if (cancelled) return;
        const rows = Array.isArray(list) ? list : [];
        setProjects(rows);
        if (!initialProjectId.trim() && rows.length > 0) {
          const firstPid = rows[0].project_id;
          setProjectIdInput((prev) => prev || firstPid);
          setActiveProjectId((prev) => prev || firstPid);
        }
      } catch {
        // Manual project ID input stays available when operations projects are unreachable.
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [initialProjectId]);

  const loadPolicy = useCallback(
    async (pid: string, signal?: AbortSignal) => {
      const cleaned = pid.trim();
      if (!cleaned) {
        setPolicy(null);
        return;
      }
      setLoading(true);
      setError(null);
      setStatusMessage(null);
      setFlagDisabled(false);
      setDryRunResult(null);
      try {
        const record = await fetchJson<NightShiftPolicyRecord>(
          missionApiUrl(
            `/v1/projects/${encodeURIComponent(cleaned)}/nightshift-policy`,
          ),
          signal ? { signal } : undefined,
        );
        if (signal?.aborted) return;
        applyPolicy(record);
      } catch (err) {
        if (isAbortError(err) || signal?.aborted) return;
        setPolicy(null);
        if (isFeatureDisabled409(err)) {
          setFlagDisabled(true);
          setError(
            err instanceof Error && err.message
              ? err.message
              : ui("Night Shift Scheduler is disabled (NIGHTSHIFT_SCHEDULER_ENABLED=false)."),
          );
        } else {
          setError(
            err instanceof Error
              ? err.message
              : ui("Unable to load Night Shift policy."),
          );
        }
      } finally {
        if (!signal?.aborted) {
          setLoading(false);
        }
      }
    },
    [applyPolicy, ui],
  );

  useEffect(() => {
    if (!activeProjectId) {
      setPolicy(null);
      return;
    }
    const controller = new AbortController();
    void loadPolicy(activeProjectId, controller.signal);
    return () => {
      controller.abort();
    };
  }, [activeProjectId, loadPolicy]);

  function toggleJob(jobKey: string) {
    setEnabledJobs((prev) =>
      prev.includes(jobKey)
        ? prev.filter((item) => item !== jobKey)
        : [...prev, jobKey],
    );
  }

  async function savePolicy(overrideEmergencyStopped?: boolean) {
    const pid = activeProjectId.trim();
    if (!pid) {
      setError(ui("Select or enter a project ID before saving policy."));
      return;
    }
    const nightly = Number(nightlyCapUsd);
    const weekly = Number(weeklyCapUsd);
    if (!Number.isFinite(nightly) || nightly < 0 || nightly > 500) {
      setError(ui("Nightly CFO spend cap must be between $0.00 and $500.00."));
      return;
    }
    if (!Number.isFinite(weekly) || weekly < 0 || weekly > 2500) {
      setError(ui("Weekly CFO spend cap must be between $0.00 and $2500.00."));
      return;
    }
    const nextEmergency =
      overrideEmergencyStopped !== undefined
        ? overrideEmergencyStopped
        : emergencyStopped;

    setSaving(true);
    setError(null);
    setStatusMessage(null);
    try {
      const updated = await fetchJson<NightShiftPolicyRecord>(
        missionApiUrl(
          `/v1/projects/${encodeURIComponent(pid)}/nightshift-policy`,
        ),
        {
          method: "PUT",
          body: JSON.stringify({
            enabled,
            cron_expr: cronExpr.trim() || "0 2 * * *",
            timezone: timezone.trim() || "UTC",
            nightly_cap_usd: nightly,
            weekly_cap_usd: Math.max(nightly, weekly),
            routing_mode: routingMode,
            ollama_model:
              routingMode === "local_ollama" && ollamaModel.trim()
                ? ollamaModel.trim()
                : null,
            enabled_jobs: enabledJobs,
            pause_when_active_missions: pauseWhenActive,
            emergency_stopped: nextEmergency,
          }),
        },
      );
      applyPolicy(updated);
      setFlagDisabled(false);
      setStatusMessage(
        updated.emergency_stopped
          ? ui("Emergency stop activated for {0}. Scheduled runs are halted.", pid)
          : ui("Saved Night Shift policy for {0}.", pid),
      );
    } catch (err) {
      if (isFeatureDisabled409(err)) {
        setFlagDisabled(true);
      }
      setError(
        err instanceof Error
          ? err.message
          : ui("Unable to save Night Shift policy."),
      );
    } finally {
      setSaving(false);
    }
  }

  async function handleTriggerDryRun() {
    const pid = activeProjectId.trim();
    if (!pid) {
      setError(ui("Select or enter a project ID before triggering a dry run."));
      return;
    }
    setRunningDryRun(true);
    setError(null);
    setStatusMessage(null);
    setDryRunResult(null);
    try {
      const result = await fetchJson<NightShiftDryRunResult>(
        missionApiUrl(
          `/v1/projects/${encodeURIComponent(pid)}/nightshift/trigger-dry-run`,
        ),
        { method: "POST", body: JSON.stringify({}) },
      );
      setDryRunResult(result);
      setFlagDisabled(false);
      setStatusMessage(
        result.executed
          ? ui("Dry-run completed ({0}, {1} proposal(s)).", result.run?.status ?? "completed", result.proposals?.length ?? 0)
          : ui("Dry-run skipped: {0}.", result.reason ?? "not executed"),
      );
    } catch (err) {
      if (isFeatureDisabled409(err)) {
        setFlagDisabled(true);
      }
      setError(
        err instanceof Error
          ? err.message
          : ui("Unable to trigger Night Shift dry run."),
      );
    } finally {
      setRunningDryRun(false);
    }
  }

  const controlsDisabled = flagDisabled || saving || runningDryRun || !activeProjectId;

  return (
    <Panel
      title={ui("Night Shift Scheduler & CFO Policy")}
      description={ui("Configure opt-in overnight read-only maintenance sweeps, CFO spend caps, model routing, emergency stops, and manual dry runs.")}
      actions={
        policy ? (
          <StatusBadge
            tone={
              policy.emergency_stopped
                ? "critical"
                : policy.enabled
                  ? "healthy"
                  : "neutral"
            }
          >
            {policy.emergency_stopped
              ? ui("Emergency Stopped")
              : policy.enabled
                ? ui("Schedule Enabled")
                : ui("Paused (Default Off)")}
          </StatusBadge>
        ) : null
      }
    >
      <form
        className="nightshift-console-grid"
        onSubmit={(e) => {
          e.preventDefault();
          setActiveProjectId(projectIdInput.trim());
        }}
      >
        {projects.length > 0 && (
          <label className="nightshift-field" htmlFor={`${baseId}-project-select`}>
            <span>{ui("Project")}</span>
            <select
              id={`${baseId}-project-select`}
              value={
                projects.some((p) => p.project_id === activeProjectId)
                  ? activeProjectId
                  : ""
              }
              onChange={(e) => {
                const next = e.target.value;
                setProjectIdInput(next);
                setActiveProjectId(next);
              }}
            >
              <option value="">{ui("Select a project…")}</option>
              {projects.map((proj) => (
                <option key={proj.project_id} value={proj.project_id}>
                  {proj.project_name || proj.project_id} ({proj.project_id})
                </option>
              ))}
            </select>
          </label>
        )}

        <label className="nightshift-field" htmlFor={`${baseId}-project-id`}>
          <span>{ui("Project ID")}</span>
          <input
            id={`${baseId}-project-id`}
            type="text"
            value={projectIdInput}
            onChange={(e) => setProjectIdInput(e.target.value)}
            placeholder="e.g. acme-billing"
          />
        </label>

        <div className="nightshift-field">
          <span>{ui("Load Policy")}</span>
          <button
            type="submit"
            className="secondary-button"
            disabled={!projectIdInput.trim() || loading}
          >
            {loading ? ui("Loading…") : ui("Load Project Policy")}
          </button>
        </div>
      </form>

      {flagDisabled && (
        <SystemMessage tone="warning" title={ui("Night Shift scheduler disabled")}>
          {ui(
            "Set {0} on the orchestrator service and restart the stack to enable scheduled runs and policy mutations.",
            "NIGHTSHIFT_SCHEDULER_ENABLED=true",
          )}
        </SystemMessage>
      )}

      {error && !flagDisabled && (
        <SystemMessage tone="critical" title={ui("Night Shift console error")}>
          {error}
        </SystemMessage>
      )}

      {statusMessage && (
        <SystemMessage
          tone={emergencyStopped ? "warning" : "success"}
          title={ui("Night Shift update")}
        >
          <span role="status">{statusMessage}</span>
        </SystemMessage>
      )}

      {loading && (
        <p className="muted" role="status">
          {ui("Loading Night Shift policy…")}
        </p>
      )}

      {!activeProjectId && !loading && (
        <EmptyState title={ui("Select a project to configure Night Shift")} compact>
          {ui("Choose a project above or enter a project ID to inspect its CFO spend caps and run a read-only dry run.")}
        </EmptyState>
      )}

      {activeProjectId && !loading && (
        <form
          noValidate
          onSubmit={(e) => {
            e.preventDefault();
            void savePolicy();
          }}
        >
          <div className="nightshift-console-grid">
            <label className="nightshift-field" htmlFor={`${baseId}-nightly-cap`}>
              <span>{ui("Nightly CFO Spend Cap (USD)")}</span>
              <input
                id={`${baseId}-nightly-cap`}
                type="number"
                min="0"
                max="500"
                step="0.05"
                value={nightlyCapUsd}
                disabled={controlsDisabled}
                onChange={(e) => setNightlyCapUsd(e.target.value)}
              />
            </label>

            <label className="nightshift-field" htmlFor={`${baseId}-weekly-cap`}>
              <span>{ui("Weekly CFO Spend Cap (USD)")}</span>
              <input
                id={`${baseId}-weekly-cap`}
                type="number"
                min="0"
                max="2500"
                step="0.05"
                value={weeklyCapUsd}
                disabled={controlsDisabled}
                onChange={(e) => setWeeklyCapUsd(e.target.value)}
              />
            </label>

            <label className="nightshift-field" htmlFor={`${baseId}-routing-mode`}>
              <span>{ui("Routing Mode")}</span>
              <select
                id={`${baseId}-routing-mode`}
                value={routingMode}
                disabled={controlsDisabled}
                onChange={(e) =>
                  setRoutingMode(e.target.value as NightShiftRoutingMode)
                }
              >
                {ROUTING_MODE_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {ui(opt.label)}
                  </option>
                ))}
              </select>
            </label>

            {routingMode === "local_ollama" && (
              <label className="nightshift-field" htmlFor={`${baseId}-ollama-model`}>
                <span>{ui("Local Ollama Model")}</span>
                <input
                  id={`${baseId}-ollama-model`}
                  type="text"
                  value={ollamaModel}
                  disabled={controlsDisabled}
                  onChange={(e) => setOllamaModel(e.target.value)}
                  placeholder="e.g. qwen2.5-coder:14b"
                />
              </label>
            )}

            <label className="nightshift-field" htmlFor={`${baseId}-cron`}>
              <span>{ui("Schedule (Cron Expression)")}</span>
              <input
                id={`${baseId}-cron`}
                type="text"
                value={cronExpr}
                disabled={controlsDisabled}
                onChange={(e) => setCronExpr(e.target.value)}
                placeholder="0 2 * * *"
              />
            </label>

            <label className="nightshift-field" htmlFor={`${baseId}-timezone`}>
              <span>{ui("Timezone")}</span>
              <input
                id={`${baseId}-timezone`}
                type="text"
                value={timezone}
                disabled={controlsDisabled}
                onChange={(e) => setTimezone(e.target.value)}
                placeholder="UTC"
              />
            </label>
          </div>

          <fieldset className="nightshift-jobs-group" disabled={controlsDisabled}>
            <legend>{ui("Enabled Maintenance Jobs")}</legend>
            {AVAILABLE_JOBS.map((job) => (
              <label
                key={job.key}
                className="nightshift-checkbox-label"
                htmlFor={`${baseId}-job-${job.key}`}
              >
                <input
                  id={`${baseId}-job-${job.key}`}
                  type="checkbox"
                  checked={enabledJobs.includes(job.key)}
                  onChange={() => toggleJob(job.key)}
                />
                <span>{ui(job.label)}</span>
              </label>
            ))}
          </fieldset>

          <div className="nightshift-jobs-group">
            <label
              className="nightshift-checkbox-label"
              htmlFor={`${baseId}-enabled`}
            >
              <input
                id={`${baseId}-enabled`}
                type="checkbox"
                checked={enabled}
                disabled={controlsDisabled}
                onChange={(e) => setEnabled(e.target.checked)}
              />
              <span>{ui("Enable Scheduled Night Shift Runs")}</span>
            </label>

            <label
              className="nightshift-checkbox-label"
              htmlFor={`${baseId}-pause-active`}
            >
              <input
                id={`${baseId}-pause-active`}
                type="checkbox"
                checked={pauseWhenActive}
                disabled={controlsDisabled}
                onChange={(e) => setPauseWhenActive(e.target.checked)}
              />
              <span>{ui("Yield when daytime missions are active")}</span>
            </label>

            <label
              className="nightshift-checkbox-label"
              htmlFor={`${baseId}-emergency-stop`}
            >
              <input
                id={`${baseId}-emergency-stop`}
                type="checkbox"
                checked={emergencyStopped}
                disabled={controlsDisabled}
                onChange={(e) => setEmergencyStopped(e.target.checked)}
              />
              <span>{ui("Emergency Stop (halt all Night Shift runs)")}</span>
            </label>
          </div>

          {policy && !policy.manual_path_verified && (
            <p className="muted">
              {ui("Note: At least one accepted project version is required before enabling automated overnight scheduling.")}
            </p>
          )}

          <div className="inline-actions">
            <button
              type="submit"
              className="primary-button"
              disabled={controlsDisabled}
            >
              {saving ? ui("Saving…") : ui("Save Policy")}
            </button>
            <button
              type="button"
              className="secondary-button"
              disabled={controlsDisabled || emergencyStopped}
              onClick={() => void handleTriggerDryRun()}
            >
              {runningDryRun ? ui("Running Dry Run…") : ui("Trigger Dry Run")}
            </button>
            <button
              type="button"
              className="ghost-button"
              disabled={controlsDisabled}
              onClick={() => void savePolicy(!emergencyStopped)}
            >
              {emergencyStopped ? ui("Clear Emergency Stop") : ui("Emergency Stop Now")}
            </button>
          </div>
        </form>
      )}

      {dryRunResult && (
        <div className="nightshift-proposal-card" role="status">
          <div className="nightshift-proposal-header">
            <strong>{ui("Last Dry-Run Result")}</strong>
            <StatusBadge tone={dryRunResult.executed ? "healthy" : "warning"}>
              {dryRunResult.executed
                ? dryRunResult.run?.status ?? "executed"
                : dryRunResult.reason ?? "skipped"}
            </StatusBadge>
          </div>
          <p className="muted">
            {dryRunResult.executed
              ? ui("Read-only sweep created {0} proposal(s) · Spend: ${1}", dryRunResult.proposals?.length ?? 0, Number(dryRunResult.run?.spent_usd ?? 0).toFixed(4))
              : ui("No sweep ran (reason: {0}).", dryRunResult.reason ?? "unknown")}
          </p>
        </div>
      )}
    </Panel>
  );
}

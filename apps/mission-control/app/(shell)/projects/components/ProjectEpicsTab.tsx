"use client";

import React, { useCallback, useEffect, useId, useState } from "react";
import Link from "next/link";
import { StatusBadge, SystemMessage } from "../../../components/status";
import { ApiError, fetchJson, missionApiUrl } from "../../../lib/api-client";
import { useEpicsReviewI18n } from "../../../lib/i18n-slices/epics-review";
import { useCompanyUi } from "../../../lib/i18n-slices/company-ui";

type EpicComponentRecord = {
  component_id: string;
  title: string;
  target_language: string;
  subpath: string;
  reserved_usd: number;
  child_mission_id: string | null;
  status: string;
  unit_passed: boolean;
};

type PrototypeViewRecord = {
  view_id: string;
  title: string;
  approval_status: "pending" | "approved" | "rejected";
  kind?: string;
  component_references?: string[];
  states?: Record<string, { summary?: string }>;
};

type EpicContract = {
  api_endpoints?: { method?: string; path?: string; summary?: string }[];
  sql_migrations?: { version?: string; up_sql?: string }[];
};

type EpicRecord = {
  epic_id: string;
  project_id: string;
  title: string;
  state: string;
  contract_digest: string | null;
  contract?: EpicContract;
  budget_cap_usd?: number | null;
  enable_designer_prototype: boolean;
  prototype?: { views?: PrototypeViewRecord[] };
  integration_report?: {
    integration_passed?: boolean;
    schema_compatibility?: { passed?: boolean };
    migration_check?: { passed?: boolean };
    e2e_check?: { passed?: boolean; backend_mode?: string };
  };
  components?: EpicComponentRecord[];
};

/** What the operator is agreeing to, shown before the approve button. */
function EpicContractReview({ epic }: { epic: EpicRecord }) {
  const ui = useCompanyUi();
  const endpoints = epic.contract?.api_endpoints ?? [];
  const migrations = epic.contract?.sql_migrations ?? [];
  const reserved = (epic.components ?? []).reduce((sum, c) => sum + (c.reserved_usd || 0), 0);
  return (
    <section aria-label={ui("Contract for {0}", epic.title)} data-testid="epic-contract-review">
      <h3>{ui("Contract to approve")}</h3>
      <p>
        {typeof epic.budget_cap_usd === "number"
          ? ui(
              "Up to ${0} for {1} components, within a ${2} budget.",
              reserved.toFixed(2),
              (epic.components ?? []).length,
              epic.budget_cap_usd.toFixed(2),
            )
          : ui(
              "Up to ${0} for {1} components. No overall budget is set.",
              reserved.toFixed(2),
              (epic.components ?? []).length,
            )}
      </p>
      <h4>API</h4>
      <ul>
        {endpoints.map((ep, index) => (
          <li key={`${ep.method}-${ep.path}-${index}`}>
            <code>
              {ep.method} {ep.path}
            </code>
            {ep.summary ? ` ${ep.summary}` : ""}
          </li>
        ))}
        {endpoints.length === 0 && <li>{ui("No endpoints")}</li>}
      </ul>
      <h4>{ui("Database changes")}</h4>
      {migrations.map((mig, index) => (
        <details key={`${mig.version}-${index}`}>
          <summary>{mig.version || ui("Migration {0}", index + 1)}</summary>
          <pre className="code-block">{mig.up_sql}</pre>
        </details>
      ))}
      {migrations.length === 0 && <p>{ui("None")}</p>}
    </section>
  );
}

function isEpicsDisabledError(err: unknown): boolean {
  if (err instanceof ApiError && err.statusCode === 409) {
    return err.message.includes("MULTI_DEPARTMENT_EPICS_ENABLED") ||
      err.message.toLowerCase().includes("disabled");
  }
  return err instanceof Error && err.message.includes("MULTI_DEPARTMENT_EPICS_ENABLED");
}

export function ProjectEpicsTab({ projectId }: { projectId: string }) {
  const ui = useCompanyUi();
  const { tr } = useEpicsReviewI18n();
  const formId = useId();
  const [epics, setEpics] = useState<EpicRecord[]>([]);
  const [loading, setLoading] = useState(false);
  const [featureDisabled, setFeatureDisabled] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [title, setTitle] = useState("");
  const [prompt, setPrompt] = useState("");
  const [backendLang, setBackendLang] = useState("python");
  const [enablePrototype, setEnablePrototype] = useState(false);
  const [submitting, setSubmitting] = useState(false);

  const loadEpics = useCallback(async () => {
    if (!projectId) return;
    setLoading(true);
    setError(null);
    setFeatureDisabled(false);
    try {
      const rows = await fetchJson<EpicRecord[]>(
        missionApiUrl(`/v1/projects/${encodeURIComponent(projectId)}/epics`),
      );
      setEpics(Array.isArray(rows) ? rows : []);
    } catch (err) {
      if (isEpicsDisabledError(err)) {
        setFeatureDisabled(true);
      }
      setError(err instanceof Error ? err.message : ui("Unable to load project epics."));
    } finally {
      setLoading(false);
    }
  }, [projectId, ui]);

  useEffect(() => {
    void loadEpics();
  }, [loadEpics]);

  const handleCreateEpic = async (e: React.FormEvent) => {
    e.preventDefault();
    if (featureDisabled || !title.trim() || !prompt.trim()) return;
    setSubmitting(true);
    setError(null);
    try {
      await fetchJson<EpicRecord>(
        missionApiUrl(`/v1/projects/${encodeURIComponent(projectId)}/epics`),
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            title: title.trim(),
            prompt: prompt.trim(),
            require_human_rfc_approval: true,
            enable_designer_prototype: enablePrototype,
            components: [
              {
                component_id: "api-backend",
                title: "Backend API Service",
                target_language: backendLang,
                subpath: "backend",
                depends_on: [],
                estimated_usd: 0.45,
              },
              {
                component_id: "web-ui",
                title: "Frontend Web UI",
                target_language: "typescript",
                subpath: "frontend",
                depends_on: [],
                estimated_usd: 0.55,
              },
            ],
          }),
        },
      );
      setTitle("");
      setPrompt("");
      await loadEpics();
    } catch (err) {
      if (isEpicsDisabledError(err)) {
        setFeatureDisabled(true);
      }
      setError(err instanceof Error ? err.message : ui("Failed to create full-stack epic."));
    } finally {
      setSubmitting(false);
    }
  };

  const handleApproveRfc = async (epicId: string) => {
    if (featureDisabled) return;
    setSubmitting(true);
    setError(null);
    try {
      await fetchJson(
        missionApiUrl(
          `/v1/projects/${encodeURIComponent(projectId)}/epics/${encodeURIComponent(
            epicId,
          )}/approve-rfc`,
        ),
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            approved_by: "operator",
            spawn_children: true,
            start_lifecycle: true,
          }),
        },
      );
      await loadEpics();
    } catch (err) {
      if (isEpicsDisabledError(err)) {
        setFeatureDisabled(true);
      }
      setError(err instanceof Error ? err.message : ui("Failed to approve RFC."));
    } finally {
      setSubmitting(false);
    }
  };

  const handlePrototypeDecision = async (
    epicId: string,
    viewId: string,
    decision: "approved" | "rejected",
  ) => {
    if (featureDisabled) return;
    setSubmitting(true);
    setError(null);
    try {
      await fetchJson(
        missionApiUrl(
          `/v1/projects/${encodeURIComponent(projectId)}/epics/${encodeURIComponent(
            epicId,
          )}/prototype/review`,
        ),
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            view_id: viewId,
            decision,
            spawn_children: true,
            start_lifecycle: true,
          }),
        },
      );
      await loadEpics();
    } catch (err) {
      if (isEpicsDisabledError(err)) {
        setFeatureDisabled(true);
      }
      setError(err instanceof Error ? err.message : ui("Failed to review prototype view."));
    } finally {
      setSubmitting(false);
    }
  };

  const handleVerifyIntegration = async (epicId: string) => {
    if (featureDisabled) return;
    setSubmitting(true);
    setError(null);
    try {
      await fetchJson(
        missionApiUrl(
          `/v1/projects/${encodeURIComponent(projectId)}/epics/${encodeURIComponent(
            epicId,
          )}/verify-integration`,
        ),
        { method: "POST" },
      );
      await loadEpics();
    } catch (err) {
      if (isEpicsDisabledError(err)) {
        setFeatureDisabled(true);
      }
      setError(err instanceof Error ? err.message : ui("Integration verification failed."));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <section
      className="project-epics-panel"
      aria-label={tr("epics.tabTitle")}
      data-testid="project-epics-tab"
    >
      {featureDisabled && (
        <SystemMessage tone="warning" title={ui("Multi-Department Epics disabled")}>
          <p>
            {error ? `${error} ` : ""}
            {ui(
              "Set {0} on the orchestrator service to create and run contract-locked epics.",
              "MULTI_DEPARTMENT_EPICS_ENABLED=true",
            )}
          </p>
        </SystemMessage>
      )}

      <form className="project-epic-card" onSubmit={(e) => void handleCreateEpic(e)}>
        <h2 style={{ margin: 0, fontSize: "1.05rem" }}>{tr("epics.createTitle")}</h2>
        <div className="cto-comment-controls">
          <label htmlFor={`${formId}-title`} className="sr-only">
            {ui("Epic title")}
          </label>
          <input
            id={`${formId}-title`}
            type="text"
            disabled={featureDisabled || submitting}
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            placeholder={ui("Epic title (e.g. Inventory Portal)")}
          />
          <label htmlFor={`${formId}-lang`} className="sr-only">
            {ui("Backend specialist language")}
          </label>
          <select
            id={`${formId}-lang`}
            disabled={featureDisabled || submitting}
            value={backendLang}
            onChange={(e) => setBackendLang(e.target.value)}
          >
            <option value="python">{ui("Backend: Python (AGENT-12)")}</option>
            <option value="go">{ui("Backend: Go (AGENT-20)")}</option>
            <option value="rust">{ui("Backend: Rust (AGENT-19)")}</option>
            <option value="java">{ui("Backend: Java (AGENT-22)")}</option>
          </select>
          <label htmlFor={`${formId}-proto`} style={{ fontSize: "var(--text-xs)" }}>
            <input
              id={`${formId}-proto`}
              type="checkbox"
              disabled={featureDisabled || submitting}
              checked={enablePrototype}
              onChange={(e) => setEnablePrototype(e.target.checked)}
            />{" "}
            {ui("Require AGENT-42-DESIGNER Prototype Sign-Off")}
          </label>
        </div>
        <label htmlFor={`${formId}-prompt`} className="sr-only">
          {ui("Epic specification prompt")}
        </label>
        <textarea
          id={`${formId}-prompt`}
          className="cto-comment-textarea"
          disabled={featureDisabled || submitting}
          value={prompt}
          onChange={(e) => setPrompt(e.target.value)}
          placeholder={ui("Describe API endpoints, SQL tables, and UI workflows...")}
          rows={2}
        />
        <div>
          <button
            type="submit"
            className="primary-button compact-btn"
            disabled={
              featureDisabled ||
              submitting ||
              title.trim().length < 2 ||
              prompt.trim().length < 3
            }
          >
            {tr("epics.draftRfc")}
          </button>
        </div>
      </form>

      {error && !featureDisabled && (
        <SystemMessage tone="critical" title={ui("Epic operation error")}>
          <p>{error}</p>
        </SystemMessage>
      )}

      {loading && (
        <p className="muted" role="status">
          {ui("Loading epics…")}
        </p>
      )}

      {!loading && epics.length === 0 && !featureDisabled ? (
        <p className="muted">{tr("epics.empty")}</p>
      ) : (
        epics.map((epic) => {
          const protoViews = epic.prototype?.views ?? [];
          return (
            <article key={epic.epic_id} className="project-epic-card">
              <div className="cto-comment-controls">
                <strong>{epic.title}</strong>
                <StatusBadge
                  tone={
                    epic.state === "COMPLETE"
                      ? "healthy"
                      : epic.state === "BLOCKED" || epic.state === "FAILED"
                        ? "critical"
                        : "info"
                  }
                >
                  {epic.state}
                </StatusBadge>
                {epic.contract_digest && (
                  <code className="preview-chip mono-id">
                    OpenAPI 3.1 + SQL: {epic.contract_digest.slice(0, 12)}
                  </code>
                )}
              </div>

              {(epic.components ?? []).length > 0 && (
                <div className="preview-chip-grid">
                  {(epic.components ?? []).map((comp) => (
                    <span key={comp.component_id} className="preview-chip mono-id">
                      {comp.component_id} ({comp.target_language} · {comp.subpath}/ · {comp.status})
                      {comp.child_mission_id ? (
                        <>
                          {" "}
                          <Link
                            href={`/missions/detail?id=${encodeURIComponent(comp.child_mission_id)}`}
                          >
                            [{comp.child_mission_id.slice(0, 12)}]
                          </Link>
                        </>
                      ) : null}
                    </span>
                  ))}
                </div>
              )}

              {epic.state === "AWAITING_PROTOTYPE_SIGNOFF" && protoViews.length > 0 && (
                <div className="cto-comment-controls">
                  {protoViews.map((v) => (
                    <div key={v.view_id} className="inline-actions">
                      <span className="preview-chip">
                        {v.title}: {v.approval_status}
                      </span>
                      <details>
                        <summary>{ui("What {0} contains", v.title)}</summary>
                        <p>
                          {v.kind ? `${ui("Type: {0}.", v.kind)} ` : ""}
                          {(v.component_references ?? []).length > 0
                            ? ui("Uses: {0}.", (v.component_references ?? []).join(", "))
                            : ""}
                        </p>
                        <ul>
                          {Object.entries(v.states ?? {}).map(([name, state]) => (
                            <li key={name}>
                              {name}: {state.summary ?? ui("no description")}
                            </li>
                          ))}
                        </ul>
                      </details>
                      <button
                        type="button"
                        className="secondary-button compact-btn--xs"
                        disabled={submitting || featureDisabled}
                        onClick={() => void handlePrototypeDecision(epic.epic_id, v.view_id, "approved")}
                      >
                        {ui("Approve View")}
                      </button>
                      <button
                        type="button"
                        className="secondary-button compact-btn--xs"
                        disabled={submitting || featureDisabled || v.approval_status === "rejected"}
                        aria-label={ui("Reject {0}", v.title)}
                        onClick={() => void handlePrototypeDecision(epic.epic_id, v.view_id, "rejected")}
                      >
                        {ui("Reject View")}
                      </button>
                    </div>
                  ))}
                </div>
              )}

              {epic.state === "AWAITING_RFC_APPROVAL" && <EpicContractReview epic={epic} />}

              <div className="inline-actions">
                {epic.state === "AWAITING_RFC_APPROVAL" && (
                  <button
                    type="button"
                    className="primary-button compact-btn"
                    disabled={submitting || featureDisabled}
                    onClick={() => void handleApproveRfc(epic.epic_id)}
                  >
                    {tr("epics.approveRfc")}
                  </button>
                )}
                {(epic.state === "IN_PROGRESS" || epic.state === "BLOCKED") && (
                  <button
                    type="button"
                    className="secondary-button compact-btn"
                    disabled={submitting || featureDisabled}
                    onClick={() => void handleVerifyIntegration(epic.epic_id)}
                  >
                    {tr("epics.verifyE2e")}
                  </button>
                )}
              </div>
            </article>
          );
        })
      )}
    </section>
  );
}

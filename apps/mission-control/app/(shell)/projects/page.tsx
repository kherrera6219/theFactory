"use client";

import { Suspense, useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";

import { useConfirm } from "../../components/dialog-provider";
import { ErrorRecoveryCard } from "../../components/error-recovery-card";
import { useLocale } from "../../components/locale-provider";
import { PageHeader } from "../../components/page-header";
import { Panel } from "../../components/panel";
import { SkeletonLoader } from "../../components/skeleton-loader";
import { EmptyState, StatusBadge, SystemMessage } from "../../components/status";
import { listOperationsProjects, listProjectAuditEvents } from "../../lib/api-client";
import { formatDateTime, humanizeState } from "../../lib/format";
import {
  createProjectDecision,
  exportProjectDecisionsBundle,
  fetchProjectAcceptedVersions,
  fetchProjectDecisions,
  formatVersionRestoreSummary,
  restoreProjectAcceptedVersion,
  updateProjectDecision,
  type ProjectAcceptedVersionRecord,
  type ProjectDecisionRecord,
  type ProjectVersionRestoreResponse,
} from "../../lib/project-decisions";
import { TEMPLATE_CATALOG } from "../../lib/template-catalog";
import { useDeepWikiMemoryT } from "../../lib/i18n-slices/deepwiki-memory";
import { useEpicsReviewI18n } from "../../lib/i18n-slices/epics-review";
import { useSprintTranslation } from "../../lib/i18n-slices/sprints";
import type { OperationsAuditEventRecord, OperationsProjectRecord } from "../../lib/types";
import { DeepWikiTab } from "./components/DeepWikiTab";
import { MergeQueuePanel } from "./components/MergeQueuePanel";
import { ProjectEpicsTab } from "./components/ProjectEpicsTab";
import { ProjectRepoBindingCard } from "./components/ProjectRepoBindingCard";
import { SprintBoardView } from "./components/SprintBoardView";

type ProjectsViewTab =
  | "overview"
  | "sprints"
  | "mergeQueue"
  | "repoBinding"
  | "epics"
  | "deepwiki";

const VALID_PROJECTS_TABS = new Set<ProjectsViewTab>([
  "overview",
  "sprints",
  "mergeQueue",
  "repoBinding",
  "epics",
  "deepwiki",
]);

function resolveProjectsTab(raw: string | null): ProjectsViewTab {
  if (raw && VALID_PROJECTS_TABS.has(raw as ProjectsViewTab)) {
    return raw as ProjectsViewTab;
  }
  return "overview";
}

function projectStatusTone(status: string): "healthy" | "warning" | "critical" | "info" {
  const upper = status.toUpperCase();
  if (upper.includes("FAIL")) return "critical";
  if (upper.includes("PAUS") || upper.includes("BLOCK") || upper.includes("CLARIF")) return "warning";
  if (upper.includes("COMPLET") || upper.includes("ACTIVE") || upper.includes("DELIVER")) return "healthy";
  return "info";
}

export default function ProjectsPage() {
  return (
    <Suspense fallback={<SkeletonLoader variant="list" lines={4} label="Loading projects" />}>
      <ProjectsPageContent />
    </Suspense>
  );
}

function ProjectsPageContent() {
  const { t } = useLocale();
  const { ts } = useSprintTranslation();
  const { tr } = useEpicsReviewI18n();
  const tm = useDeepWikiMemoryT();
  const confirm = useConfirm();
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const urlTab = resolveProjectsTab(searchParams.get("tab"));
  const [activeTab, setActiveTabState] = useState<ProjectsViewTab>(urlTab);
  const [projects, setProjects] = useState<OperationsProjectRecord[]>([]);
  const [selectedProjectId, setSelectedProjectId] = useState<string | null>(null);
  const [auditEvents, setAuditEvents] = useState<OperationsAuditEventRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [auditLoading, setAuditLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [auditError, setAuditError] = useState<string | null>(null);
  const [activeDecisions, setActiveDecisions] = useState<ProjectDecisionRecord[]>([]);
  const [suggestedDecisions, setSuggestedDecisions] = useState<ProjectDecisionRecord[]>([]);
  const [versions, setVersions] = useState<ProjectAcceptedVersionRecord[]>([]);
  const [decisionStatusMsg, setDecisionStatusMsg] = useState<string | null>(null);
  const [decisionError, setDecisionError] = useState<string | null>(null);
  const [restoreResult, setRestoreResult] = useState<ProjectVersionRestoreResponse | null>(null);
  const [newDecisionKey, setNewDecisionKey] = useState("");
  const [newDecisionValue, setNewDecisionValue] = useState("");

  useEffect(() => {
    setActiveTabState(urlTab);
  }, [urlTab]);

  const setActiveTab = useCallback(
    (tab: ProjectsViewTab) => {
      setActiveTabState(tab);
      const nextParams = new URLSearchParams(searchParams.toString());
      if (tab === "overview") {
        nextParams.delete("tab");
      } else {
        nextParams.set("tab", tab);
      }
      const query = nextParams.toString();
      router.replace(query ? `${pathname}?${query}` : pathname, { scroll: false });
    },
    [pathname, router, searchParams],
  );

  useEffect(() => {
    let cancelled = false;
    const load = async () => {
      setLoading(true);
      setError(null);
      try {
        const operationProjects = await listOperationsProjects(200);
        if (!cancelled) {
          setProjects(operationProjects);
        }
      } catch (loadError) {
        if (!cancelled) {
          setError(loadError instanceof Error ? loadError.message : "Unable to load project signals.");
          setProjects([]);
        }
      } finally {
        if (!cancelled) {
          setLoading(false);
        }
      }
    };
    void load();
    return () => {
      cancelled = true;
    };
  }, []);

  const sortedProjects = useMemo(
    () =>
      [...projects].sort(
        (left, right) => new Date(right.last_updated_at).getTime() - new Date(left.last_updated_at).getTime(),
      ),
    [projects],
  );

  useEffect(() => {
    if (!sortedProjects.length) {
      setSelectedProjectId(null);
      return;
    }
    setSelectedProjectId((current) =>
      current && sortedProjects.some((project) => project.project_id === current)
        ? current
        : sortedProjects[0].project_id,
    );
  }, [sortedProjects]);

  useEffect(() => {
    if (!selectedProjectId) {
      setAuditEvents([]);
      setAuditError(null);
      setAuditLoading(false);
      setActiveDecisions([]);
      setSuggestedDecisions([]);
      setVersions([]);
      setRestoreResult(null);
      return;
    }
    let cancelled = false;
    const loadAudit = async () => {
      setAuditLoading(true);
      setAuditError(null);
      try {
        const events = await listProjectAuditEvents({ projectId: selectedProjectId, limit: 200 });
        if (!cancelled) {
          setAuditEvents(events);
        }
      } catch (loadError) {
        if (!cancelled) {
          setAuditError(loadError instanceof Error ? loadError.message : "Unable to load project audit events.");
          setAuditEvents([]);
        }
      } finally {
        if (!cancelled) {
          setAuditLoading(false);
        }
      }
    };
    const loadContinuity = async () => {
      try {
        const [decResp, verResp] = await Promise.all([
          fetchProjectDecisions(selectedProjectId),
          fetchProjectAcceptedVersions(selectedProjectId),
        ]);
        if (!cancelled) {
          setActiveDecisions(decResp.active_decisions ?? []);
          setSuggestedDecisions(decResp.pending_suggestions ?? []);
          setVersions(verResp ?? []);
        }
      } catch {
        if (!cancelled) {
          setActiveDecisions([]);
          setSuggestedDecisions([]);
          setVersions([]);
        }
      }
    };
    void loadAudit();
    void loadContinuity();
    return () => {
      cancelled = true;
    };
  }, [selectedProjectId]);

  const reloadSelectedContinuity = async (projectId: string) => {
    try {
      const [decResp, verResp] = await Promise.all([
        fetchProjectDecisions(projectId),
        fetchProjectAcceptedVersions(projectId),
      ]);
      setActiveDecisions(decResp.active_decisions ?? []);
      setSuggestedDecisions(decResp.pending_suggestions ?? []);
      setVersions(verResp ?? []);
    } catch {
      // keep existing UI state on transient refresh error
    }
  };

  const handleCreatePinnedDecision = async () => {
    if (!selectedProjectId || !newDecisionKey.trim() || !newDecisionValue.trim()) return;
    setDecisionStatusMsg(null);
    setDecisionError(null);
    try {
      await createProjectDecision(selectedProjectId, {
        decision_key: newDecisionKey.trim(),
        title: newDecisionKey.trim(),
        value: newDecisionValue.trim(),
        status: "pinned",
        supersede_active: true,
      });
      setNewDecisionKey("");
      setNewDecisionValue("");
      await reloadSelectedContinuity(selectedProjectId);
      setDecisionStatusMsg("Pinned decision saved.");
    } catch (err) {
      const message = err instanceof Error ? err.message : "Failed to save decision.";
      setDecisionError(message);
      setDecisionStatusMsg(message);
    }
  };

  const handleUpdateDecision = async (
    projectId: string,
    decisionId: string,
    status: "pinned" | "approved" | "forgotten",
    label: string,
  ) => {
    setDecisionStatusMsg(null);
    setDecisionError(null);
    try {
      await updateProjectDecision(projectId, decisionId, { status });
      await reloadSelectedContinuity(projectId);
      setDecisionStatusMsg(`${label} saved.`);
    } catch (err) {
      const message = err instanceof Error ? err.message : `Failed to update decision (${label}).`;
      setDecisionError(message);
      setDecisionStatusMsg(message);
    }
  };

  const handleRestoreVersion = async (
    projectId: string,
    ver: ProjectAcceptedVersionRecord,
    dataReversible: boolean,
    dataLabel: string,
  ) => {
    setDecisionStatusMsg(null);
    setDecisionError(null);
    if (!dataReversible) {
      const confirmed = await confirm({
        title: "Restore irreversible data checkpoint?",
        message: `Version ${ver.version_id} includes non-reversible data changes (${dataLabel}). Restoring will create a new workspace without moving the current release pointer, but database recovery is not reversible. Continue?`,
        confirmText: "Restore Anyway",
        cancelText: "Cancel",
        dangerous: true,
      });
      if (!confirmed) {
        return;
      }
    }
    try {
      const restored = await restoreProjectAcceptedVersion(projectId, ver.version_id);
      setRestoreResult(restored);
      setDecisionStatusMsg(`Restore plan prepared for ${ver.version_id}.`);
    } catch (err) {
      const message = err instanceof Error ? err.message : `Failed to restore version ${ver.version_id}.`;
      setDecisionError(message);
      setDecisionStatusMsg(message);
    }
  };

  const handleExportDecisions = async () => {
    if (!selectedProjectId) return;
    setDecisionError(null);
    try {
      const bundle = await exportProjectDecisionsBundle(selectedProjectId);
      const blob = new Blob([JSON.stringify(bundle, null, 2)], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = `${selectedProjectId}-decisions.json`;
      anchor.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      const message = err instanceof Error ? err.message : "Failed to export decisions.";
      setDecisionError(message);
      setDecisionStatusMsg(message);
    }
  };

  const selectedProject = sortedProjects.find((project) => project.project_id === selectedProjectId) ?? null;

  return (
    <div className="page shell-page">
      <PageHeader
        compact
        eyebrow={t("projects.eyebrow")}
        title={t("projects.title")}
        description={t("projects.description")}
      />

      <Panel title="Project Portfolio">
        {loading && <SkeletonLoader variant="list" lines={3} label={t("projects.loadingPortfolio")} />}
        {error && (
          <ErrorRecoveryCard
            headingLevel="h2"
            title={t("projects.unavailable")}
            message={error}
            whatYouCanDo="Project signals are derived from mission metadata and will populate when the runtime is live."
            onReload={() => window.location.reload()}
          />
        )}
        {/* eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex -- Scrollable region must be keyboard-focusable (WCAG 2.1.1 / axe scrollable-region-focusable). */}
        <div className="table-wrap" role="region" tabIndex={0} aria-label="Scrollable project portfolio table">
          <table className="data-table">
            <caption className="sr-only">
              Project catalog with source, status, mission counts, and last update timestamp.
            </caption>
            <thead>
              <tr>
                <th scope="col">Project ID</th>
                <th scope="col">Source</th>
                <th scope="col">Status</th>
                <th scope="col">Missions</th>
                <th scope="col">Failed</th>
                <th scope="col">Complete</th>
                <th scope="col">Last Updated</th>
              </tr>
            </thead>
            <tbody>
              {sortedProjects.map((project) => {
                const isSelected = project.project_id === selectedProjectId;
                return (
                  <tr
                    key={project.project_id}
                    data-selected={isSelected ? "true" : undefined}
                    onClick={() => setSelectedProjectId(project.project_id)}
                    style={{ cursor: "pointer" }}
                  >
                    <td>
                      <button
                        type="button"
                        aria-pressed={isSelected}
                        onClick={(event) => {
                          event.stopPropagation();
                          setSelectedProjectId(project.project_id);
                        }}
                        style={{
                          background: "transparent",
                          border: "none",
                          padding: 0,
                          color: "inherit",
                          font: "inherit",
                          textAlign: "start",
                          cursor: "pointer",
                          textDecoration: isSelected ? "underline" : "none",
                        }}
                      >
                        {project.project_id}
                      </button>
                    </td>
                    <td>{project.project_name ?? project.source}</td>
                    <td>
                      <StatusBadge tone={projectStatusTone(project.status)}>
                        {humanizeState(project.status)}
                      </StatusBadge>
                    </td>
                    <td>{project.mission_count}</td>
                    <td>{project.failed_count}</td>
                    <td>{project.complete_count}</td>
                    <td>{formatDateTime(project.last_updated_at)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        {!loading && sortedProjects.length === 0 && (
          <EmptyState title="No projects available yet" compact>
            Imported repositories and mission groups will appear here after live mission metadata is available.
          </EmptyState>
        )}
      </Panel>

      <div
        className="projects-tab-bar"
        role="tablist"
        aria-label="Project engineering views"
      >
        {(
          [
            ["overview", ts("projects.tab.overview")],
            ["sprints", ts("projects.tab.sprints")],
            ["mergeQueue", ts("projects.tab.mergeQueue")],
            ["repoBinding", ts("projects.tab.repoBinding")],
            ["epics", tr("epics.tabTitle")],
            ["deepwiki", tm("wiki.title")],
          ] as const
        ).map(([tabKey, label]) => (
          <button
            key={tabKey}
            id={`projects-tab-${tabKey}`}
            type="button"
            role="tab"
            aria-selected={activeTab === tabKey}
            aria-controls={`projects-tabpanel-${tabKey}`}
            className={activeTab === tabKey ? "primary-button" : "secondary-button"}
            onClick={() => setActiveTab(tabKey)}
          >
            {label}
          </button>
        ))}
      </div>

      {activeTab === "sprints" && (
        <div
          id="projects-tabpanel-sprints"
          role="tabpanel"
          aria-labelledby="projects-tab-sprints"
          className="projects-full-span"
        >
          <SprintBoardView
            projectId={selectedProjectId}
            onOpenMergeQueue={() => setActiveTab("mergeQueue")}
          />
        </div>
      )}

      {activeTab === "mergeQueue" && (
        <div
          id="projects-tabpanel-mergeQueue"
          role="tabpanel"
          aria-labelledby="projects-tab-mergeQueue"
          className="projects-full-span"
        >
          <MergeQueuePanel projectId={selectedProjectId} />
        </div>
      )}

      {activeTab === "repoBinding" && (
        <div
          id="projects-tabpanel-repoBinding"
          role="tabpanel"
          aria-labelledby="projects-tab-repoBinding"
          className="projects-full-span"
        >
          <ProjectRepoBindingCard key={selectedProjectId} projectId={selectedProjectId} />
        </div>
      )}

      {activeTab === "epics" && (
        <div
          id="projects-tabpanel-epics"
          role="tabpanel"
          aria-labelledby="projects-tab-epics"
          className="projects-full-span"
        >
          {selectedProjectId ? (
            <ProjectEpicsTab projectId={selectedProjectId} />
          ) : (
            <EmptyState title={tr("epics.tabTitle")} compact>
              Select a project from the portfolio above to plan and verify multi-department full-stack epics.
            </EmptyState>
          )}
        </div>
      )}

      {activeTab === "deepwiki" && (
        <div
          id="projects-tabpanel-deepwiki"
          role="tabpanel"
          aria-labelledby="projects-tab-deepwiki"
          className="projects-full-span"
        >
          <DeepWikiTab key={selectedProjectId} projectId={selectedProjectId} />
        </div>
      )}

      {activeTab === "overview" && (
        <>
      <Panel
        title={selectedProject ? `Audit Timeline: ${selectedProject.project_name ?? selectedProject.project_id}` : "Audit Timeline"}
      >
        {auditLoading && <SkeletonLoader variant="list" lines={3} label={t("projects.loadingAudit")} />}
        {auditError && (
          <SystemMessage tone="critical" title="Audit timeline is unavailable">
            {auditError}
          </SystemMessage>
        )}
        {!auditLoading && !auditError && !selectedProject && (
          <EmptyState title="Select a project to view audit events" compact>
            Project audit trails appear after imported repositories or grouped missions produce runtime evidence.
          </EmptyState>
        )}
        {!auditLoading && !auditError && selectedProject && (
          <p className="muted">
            Showing the latest {auditEvents.length} recorded agent actions for <strong>{selectedProject.project_id}</strong>.
          </p>
        )}
        {/* eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex -- Scrollable region must be keyboard-focusable (WCAG 2.1.1 / axe scrollable-region-focusable). */}
        <div className="table-wrap" role="region" tabIndex={0} aria-label="Scrollable project audit table">
          <table className="data-table">
            <caption className="sr-only">
              Project audit log with event type, mission, agent, service, tool, and timing details.
            </caption>
            <thead>
              <tr>
                <th scope="col">When</th>
                <th scope="col">Event</th>
                <th scope="col">Mission</th>
                <th scope="col">Agent</th>
                <th scope="col">Service</th>
                <th scope="col">Tool</th>
                <th scope="col">Object</th>
                <th scope="col">Duration</th>
              </tr>
            </thead>
            <tbody>
              {auditEvents.map((event) => (
                <tr key={event.event_id}>
                  <td>{formatDateTime(event.created_at)}</td>
                  <td>
                    <strong>{event.event_type}</strong>
                    <div className="muted">{humanizeState(event.status)}</div>
                  </td>
                  <td>{event.mission_id}</td>
                  <td>{event.agent_id}</td>
                  <td>{event.service_name}</td>
                  <td>{event.tool_name ?? "—"}</td>
                  <td>{event.object_id ?? event.object_type ?? "—"}</td>
                  <td>{typeof event.duration_ms === "number" ? `${event.duration_ms} ms` : "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {!auditLoading && !auditError && selectedProject && auditEvents.length === 0 && (
          <EmptyState title="No audit events recorded yet" compact>
            Agent actions, tool calls, and mission evidence will appear once this project has runtime activity.
          </EmptyState>
        )}
      </Panel>

      <Panel
        title={selectedProject ? `Project Decisions & Versions: ${selectedProject.project_name ?? selectedProject.project_id}` : "Project Decisions & Versions"}
      >
        {!selectedProject ? (
          <EmptyState title="Select a project above to inspect pinned decisions and accepted releases" compact>
            Versioned architectural decisions and accepted release checkpoints stay isolated per project.
          </EmptyState>
        ) : (
          <div style={{ display: "grid", gap: "1rem" }}>
            <div className="inline-actions" style={{ flexWrap: "wrap", alignItems: "center" }}>
              <input
                type="text"
                aria-label="Decision key"
                placeholder="Key (e.g. java_version)"
                value={newDecisionKey}
                onChange={(e) => setNewDecisionKey(e.target.value)}
              />
              <input
                type="text"
                aria-label="Decision value"
                placeholder="Pinned value (e.g. 8)"
                value={newDecisionValue}
                onChange={(e) => setNewDecisionValue(e.target.value)}
              />
              <button type="button" onClick={() => void handleCreatePinnedDecision()}>
                Pin Decision
              </button>
              <button type="button" className="secondary-button" onClick={() => void handleExportDecisions()}>
                Export Decisions JSON
              </button>
              {decisionStatusMsg && !decisionError && <span className="muted">{decisionStatusMsg}</span>}
            </div>

            {decisionError && (
              <SystemMessage tone="critical" title="Project decision action failed">
                {decisionError}
              </SystemMessage>
            )}

            <div>
              <h3>Authoritative Decisions ({activeDecisions.length})</h3>
              {activeDecisions.length === 0 ? (
                <p className="muted">No approved or pinned decisions recorded for this project yet.</p>
              ) : (
                <ul className="card-list">
                  {activeDecisions.map((d) => (
                    <li key={d.decision_id} className="info-card">
                      <strong>{d.decision_key}</strong>: {d.value}{" "}
                      <StatusBadge tone={d.status === "pinned" ? "healthy" : "info"}>{d.status}</StatusBadge>
                      <div className="muted">
                        Source: {d.source} · Owner: {d.owner}
                        {d.effective_revision ? ` · Rev: ${d.effective_revision.slice(0, 12)}` : ""}
                      </div>
                      <div className="inline-actions" style={{ marginTop: "0.5rem" }}>
                        {d.status !== "pinned" && (
                          <button
                            type="button"
                            className="secondary-button"
                            onClick={() =>
                              void handleUpdateDecision(
                                selectedProject.project_id,
                                d.decision_id,
                                "pinned",
                                "Pin",
                              )
                            }
                          >
                            Pin
                          </button>
                        )}
                        <button
                          type="button"
                          className="secondary-button"
                          onClick={() =>
                            void handleUpdateDecision(
                              selectedProject.project_id,
                              d.decision_id,
                              "forgotten",
                              "Forget",
                            )
                          }
                        >
                          Forget
                        </button>
                      </div>
                    </li>
                  ))}
                </ul>
              )}
            </div>

            {suggestedDecisions.length > 0 && (
              <div>
                <h3>Pending PM Suggestions ({suggestedDecisions.length})</h3>
                <ul className="card-list">
                  {suggestedDecisions.map((s) => (
                    <li key={s.decision_id} className="info-card">
                      <strong>{s.decision_key}</strong>: {s.value}{" "}
                      <StatusBadge tone="warning">suggested</StatusBadge>
                      <div className="inline-actions" style={{ marginTop: "0.5rem" }}>
                        <button
                          type="button"
                          onClick={() =>
                            void handleUpdateDecision(
                              selectedProject.project_id,
                              s.decision_id,
                              "approved",
                              "Approve",
                            )
                          }
                        >
                          Approve
                        </button>
                        <button
                          type="button"
                          className="secondary-button"
                          onClick={() =>
                            void handleUpdateDecision(
                              selectedProject.project_id,
                              s.decision_id,
                              "forgotten",
                              "Dismiss",
                            )
                          }
                        >
                          Dismiss
                        </button>
                      </div>
                    </li>
                  ))}
                </ul>
              </div>
            )}

            <div>
              <h3>Accepted Versions Timeline ({versions.length})</h3>
              {versions.length === 0 ? (
                <p className="muted">No accepted version checkpoints stored yet.</p>
              ) : (
                <ul className="card-list">
                  {versions.map((ver) => {
                    const summary = formatVersionRestoreSummary(ver);
                    return (
                      <li key={ver.version_id} className="info-card">
                        <strong>{ver.version_id}</strong>{" "}
                        {ver.is_current && <StatusBadge tone="healthy">Current release</StatusBadge>}
                        <div className="muted">Mission: {ver.mission_id} · Accepted {formatDateTime(ver.accepted_at)}</div>
                        <div style={{ marginTop: "0.35rem", fontSize: "0.9rem" }}>
                          <div><strong>Code plan:</strong> {summary.codeLabel}</div>
                          <div>
                            <strong>Data plan:</strong>{" "}
                            <span style={!summary.dataReversible ? { color: "var(--danger)" } : undefined}>
                              {summary.dataLabel}
                            </span>
                          </div>
                          <div><strong>External effects:</strong> {summary.externalLabel}</div>
                        </div>
                        <div className="inline-actions" style={{ marginTop: "0.5rem" }}>
                          <button
                            type="button"
                            className="secondary-button"
                            onClick={() =>
                              void handleRestoreVersion(
                                selectedProject.project_id,
                                ver,
                                summary.dataReversible,
                                summary.dataLabel,
                              )
                            }
                          >
                            Restore into New Workspace
                          </button>
                        </div>
                      </li>
                    );
                  })}
                </ul>
              )}
              {restoreResult && (
                <SystemMessage tone="info" title={`Restore plan prepared for ${restoreResult.version_id}`}>
                  Current release pointer preserved.{" "}
                  {restoreResult.restored_workspace?.workspace_id
                    ? `Disposable workspace created: ${restoreResult.restored_workspace.workspace_id}`
                    : restoreResult.code_plan?.note}
                </SystemMessage>
              )}
            </div>
          </div>
        )}
      </Panel>

      <Panel title="Template Catalog">
        <ul className="card-list">
          {TEMPLATE_CATALOG.map((template) => (
            <li key={template.id} className="info-card">
              <h3>{template.title}</h3>
              <p>{template.summary}</p>
              <p className="muted">
                Category: {template.category}
                {template.version ? ` · v${template.version}` : ""}
              </p>
              {template.validated ? (
                <div className="inline-actions" style={{ alignItems: "center" }}>
                  <StatusBadge tone="healthy">Validated Kit</StatusBadge>
                  <Link
                    href={`/chat?template=${encodeURIComponent(template.id)}`}
                    className="secondary-button shell-link-button"
                  >
                    Start from Kit
                  </Link>
                </div>
              ) : (
                <span className="coming-soon-tag" aria-live="polite">
                  Coming soon
                </span>
              )}
            </li>
          ))}
        </ul>
      </Panel>
        </>
      )}
    </div>
  );
}

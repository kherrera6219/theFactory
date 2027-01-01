"use client";

import { Suspense, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";

import { OperatorAuthErrorAction } from "../../components/operator-auth-error-action";
import { PageHeader } from "../../components/page-header";
import { Panel } from "../../components/panel";
import { EmptyState, StatusBadge, SystemMessage } from "../../components/status";
import {
  fetchJson,
  listOperationsAlerts,
  missionApiUrl,
  updateAlertState,
} from "../../lib/api-client";
import { formatDateTime } from "../../lib/format";
import { useNightshiftI18n } from "../../lib/i18n-slices/nightshift-runtime";
import { shortMissionId } from "../../lib/mission-status";
import { operatorRecoveryMessage } from "../../lib/operator-auth-error";
import type { AlertRecord, OperationsAlertRecord } from "../../lib/types";
import type { NightShiftInboxResponse } from "../components/ExecutiveDecisionInboxCard";
import { DecisionInboxPanel } from "./DecisionInboxPanel";
import { NightShiftConsolePane } from "./NightShiftConsolePane";

type AlertsTab = "incidents" | "decision-inbox" | "nightshift";

function parseAlertsTab(raw: string | null): AlertsTab {
  if (raw === "decision-inbox" || raw === "nightshift") {
    return raw;
  }
  return "incidents";
}

function mapAlertRecord(record: OperationsAlertRecord): AlertRecord {
  return {
    id: record.alert_id,
    title: record.title,
    severity: record.severity,
    state: record.state,
    source: record.source,
    createdAt: record.created_at,
    recommendation: record.recommendation,
    missionIds: record.mission_ids,
  };
}

function nextAlertState(current: AlertRecord["state"]): AlertRecord["state"] {
  if (current === "open") {
    return "acknowledged";
  }
  if (current === "acknowledged") {
    return "resolved";
  }
  return "resolved";
}

function AlertsPageContent() {
  const { tn } = useNightshiftI18n();
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const activeTab = parseAlertsTab(searchParams.get("tab"));

  const [pendingDecisionsCount, setPendingDecisionsCount] = useState<number | null>(null);
  const [alerts, setAlerts] = useState<AlertRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [severityFilter, setSeverityFilter] = useState<"all" | AlertRecord["severity"]>("all");
  const [pendingAlertId, setPendingAlertId] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  function selectTab(nextTab: AlertsTab) {
    const params = new URLSearchParams(searchParams.toString());
    if (nextTab === "incidents") {
      params.delete("tab");
    } else {
      params.set("tab", nextTab);
    }
    const query = params.toString();
    router.replace(query ? `${pathname}?${query}` : pathname, { scroll: false });
  }

  useEffect(() => {
    let cancelled = false;
    const load = async () => {
      setLoading(true);
      setError(null);
      try {
        const operationAlerts = await listOperationsAlerts(100);
        if (!cancelled) {
          setAlerts(operationAlerts.map(mapAlertRecord));
        }
      } catch (loadError) {
        if (!cancelled) {
          setError(
            loadError instanceof Error
              ? loadError.message
              : "Unable to load live alert signals.",
          );
          setAlerts([]);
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

  useEffect(() => {
    let cancelled = false;
    void fetchJson<NightShiftInboxResponse>(missionApiUrl("/v1/nightshift/inbox?state=pending_cto&limit=1"))
      .then((data) => {
        if (!cancelled && !data.digest.degraded) {
          setPendingDecisionsCount(data.digest.pending_proposals_count);
        }
      })
      // The tab keeps its placeholder; opening it shows the actual error.
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, []);

  const openCount = useMemo(() => alerts.filter((item) => item.state === "open").length, [alerts]);
  const visibleAlerts = useMemo(
    () =>
      severityFilter === "all"
        ? alerts
        : alerts.filter((item) => item.severity === severityFilter),
    [alerts, severityFilter],
  );

  async function advanceAlert(alertId: string) {
    const current = alerts.find((item) => item.id === alertId);
    if (!current || current.state === "resolved") {
      return;
    }
    const targetState = nextAlertState(current.state);
    setActionError(null);
    setPendingAlertId(alertId);
    try {
      await updateAlertState(alertId, targetState as "acknowledged" | "resolved");
      setAlerts((prev) =>
        prev.map((item) => (item.id === alertId ? { ...item, state: targetState } : item)),
      );
    } catch (advanceError) {
      setActionError(
        operatorRecoveryMessage(
          advanceError instanceof Error
            ? advanceError.message
            : "Unable to update this alert. Try again.",
        ),
      );
    } finally {
      setPendingAlertId(null);
    }
  }

  return (
    <div className="page shell-page">
      <PageHeader
        compact
        eyebrow="Alerts"
        title="Incident and Alert Center"
        description="Review current operational alerts, acknowledge ownership, and guide remediation actions."
        actions={
          <div className="filter-tabs" role="tablist" aria-label="Alert center views">
            <button
              type="button"
              role="tab"
              aria-selected={activeTab === "incidents"}
              className={activeTab === "incidents" ? "active" : ""}
              onClick={() => selectTab("incidents")}
            >
              {tn("alerts.tabIncidents")}
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={activeTab === "decision-inbox"}
              className={activeTab === "decision-inbox" ? "active" : ""}
              onClick={() => selectTab("decision-inbox")}
            >
              {tn("alerts.tabDecisionInbox", { count: pendingDecisionsCount ?? "–" })}
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={activeTab === "nightshift"}
              className={activeTab === "nightshift" ? "active" : ""}
              onClick={() => selectTab("nightshift")}
            >
              Night Shift Console
            </button>
          </div>
        }
      />

      {activeTab === "decision-inbox" ? (
        <DecisionInboxPanel onPendingCountChange={setPendingDecisionsCount} />
      ) : activeTab === "nightshift" ? (
        <NightShiftConsolePane />
      ) : (
        <>
          <Panel title="Alert Summary">
            {loading && <p className="muted">Collecting live alert signals...</p>}
            {error && (
              <SystemMessage
                tone="critical"
                title="Alert signals are unavailable"
                action={
                  <Link href="/settings" className="secondary-button shell-link-button">
                    Configure Runtime
                  </Link>
                }
              >
                {error} Incident data will appear when the operations API is reachable.
              </SystemMessage>
            )}
            {!loading && !error && <p className="muted">Open alerts: {openCount}</p>}
          </Panel>

          <Panel title="Active and Recent Alerts">
            <div className="filter-tabs" aria-label="Alert severity filters">
              {(["all", "critical", "high", "medium", "low"] as const).map((severity) => (
                <button
                  key={severity}
                  type="button"
                  className={severityFilter === severity ? "active" : ""}
                  onClick={() => setSeverityFilter(severity)}
                >
                  {severity === "all" ? "All" : severity}
                </button>
              ))}
            </div>
            {actionError && (
              <SystemMessage tone="critical" title="Unable to update alert">
                {actionError}
                <OperatorAuthErrorAction error={actionError} />
              </SystemMessage>
            )}
            {!loading && !error && alerts.length === 0 && (
              <EmptyState title="No active alerts" compact>
                Alert history and remediation recommendations will appear here when the operations service reports incidents.
              </EmptyState>
            )}
            {!loading && !error && alerts.length > 0 && visibleAlerts.length === 0 && (
              <EmptyState title="No alerts match this severity" compact>
                Select another severity filter to review the current alert queue.
              </EmptyState>
            )}
            <ul className="card-list">
              {visibleAlerts.map((alert) => (
                <li key={alert.id} className={`info-card alert-${alert.severity}`}>
                  <div className="panel-title-row">
                    <h3>{alert.title}</h3>
                    <StatusBadge tone={alert.state === "resolved" ? "healthy" : alert.state === "acknowledged" ? "warning" : "critical"}>
                      {alert.state}
                    </StatusBadge>
                  </div>
                  <p>{alert.recommendation}</p>
                  {alert.missionIds && alert.missionIds.length > 0 ? (
                    <ul className="alert-mission-links" aria-label="Affected missions">
                      {alert.missionIds.map((missionId) => (
                        <li key={missionId}>
                          <Link href={`/missions/detail?id=${encodeURIComponent(missionId)}`} className="mono-id">
                            {shortMissionId(missionId)}
                          </Link>
                        </li>
                      ))}
                    </ul>
                  ) : null}
                  <dl className="card-meta">
                    <div>
                      <dt>Severity</dt>
                      <dd>{alert.severity}</dd>
                    </div>
                    <div>
                      <dt>Source</dt>
                      <dd>{alert.source}</dd>
                    </div>
                    <div>
                      <dt>{alert.missionIds ? "Blocked since" : "Observed"}</dt>
                      <dd>{formatDateTime(alert.createdAt)}</dd>
                    </div>
                  </dl>
                  {alert.state !== "resolved" && (
                    <button
                      type="button"
                      className="secondary-button"
                      disabled={pendingAlertId === alert.id}
                      onClick={() => void advanceAlert(alert.id)}
                    >
                      {pendingAlertId === alert.id
                        ? "Saving..."
                        : alert.state === "open"
                          ? "Acknowledge"
                          : "Mark Resolved"}
                    </button>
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

export default function AlertsPage() {
  return (
    <Suspense fallback={<div className="page shell-page"><p className="muted">Loading alerts…</p></div>}>
      <AlertsPageContent />
    </Suspense>
  );
}

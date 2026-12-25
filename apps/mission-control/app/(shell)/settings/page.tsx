"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import {
  isElectron,
  electronGetAppVersion,
  electronGenerateDiagnostics,
} from "../../lib/electron-bridge";

import { OperatorUnlockForm } from "../../components/operator-unlock-form";
import { PageHeader } from "../../components/page-header";
import { Panel } from "../../components/panel";
import { EmptyState, StatusBadge, SystemMessage } from "../../components/status";
import {
  createDiagnosticBundle,
  fetchJson,
  getOperationsAgentIntegrations,
  getOperationsSummary,
  triggerBackup,
} from "../../lib/api-client";
import { formatDateTime } from "../../lib/format";
import type { OperationsAgentIntegrationsSnapshot, OperationsSummary } from "../../lib/types";
import {
  DEFAULT_MODEL_OPTION,
  MODEL_OPTIONS,
  STATIC_AGENT_SLOTS,
  modelOptionFor,
  type ModelOption,
} from "./model-options";


type VaultSlotRecord = {
  slot_id: string;
  provider: string;
  model?: string;
  status: "set" | "expiring" | "expired" | "missing";
  last_rotated_at: string | null;
  masked_preview: string | null;
  expires_at: string | null;
  ttl_seconds: number | null;
  rotation_due: boolean;
};

type VaultListResponse = {
  slots?: VaultSlotRecord[];
};

type VaultMutationResponse = {
  detail?: string;
};

type VaultTestResponse = {
  unavailable?: boolean;
  valid?: boolean;
  reason?: string;
  detail?: string;
  live_checked?: boolean;
};

type SlotRow = {
  slotId: string;
  provider: string;
  model: string;
  title: string;
  status: "set" | "expiring" | "expired" | "missing" | "loading";
  lastRotatedAt: string | null;
  maskedPreview: string | null;
  expiresAt: string | null;
  rotationDue: boolean;
};



// FIX #2 / #6: Consistent status description + tone mapping
function describeVaultStatus(status: SlotRow["status"]): string {
  if (status === "loading") return "Checking…";
  if (status === "expiring") return "Expiring";
  if (status === "expired") return "Expired";
  if (status === "set") return "Set";
  return "Missing";
}

function vaultStatusTone(status: SlotRow["status"]): "healthy" | "warning" | "critical" | "neutral" {
  if (status === "loading") return "neutral";
  if (status === "set") return "healthy";
  if (status === "expiring") return "warning";
  if (status === "expired") return "critical";
  // FIX #6: "missing" now maps to "critical" with badge styling so it's immediately visible
  return "critical";
}

export default function SettingsPage() {
  const [maintenanceLoading, setMaintenanceLoading] = useState(false);
  const [maintenanceMessage, setMaintenanceMessage] = useState<string | null>(null);
  const [maintenanceError, setMaintenanceError] = useState<string | null>(null);

  async function handleCreateDiagnostics() {
    setMaintenanceLoading(true);
    setMaintenanceMessage(null);
    setMaintenanceError(null);
    try {
      const res = await createDiagnosticBundle();
      setMaintenanceMessage(`Diagnostic bundle generated at: ${res.bundle_path}`);
    } catch (err: unknown) {
      setMaintenanceError(err instanceof Error ? err.message : "Failed to generate diagnostics.");
    } finally {
      setMaintenanceLoading(false);
    }
  }

  // A9 — Offline (desktop-local) diagnostics: works without the backend/internet.
  async function handleOfflineDiagnostics() {
    setMaintenanceLoading(true);
    setMaintenanceMessage(null);
    setMaintenanceError(null);
    try {
      const folder = await electronGenerateDiagnostics();
      if (folder) {
        setMaintenanceMessage(`Offline diagnostics saved locally at: ${folder}`);
      } else {
        setMaintenanceError("Offline diagnostics are only available in the desktop app.");
      }
    } catch (err: unknown) {
      setMaintenanceError(err instanceof Error ? err.message : "Failed to generate offline diagnostics.");
    } finally {
      setMaintenanceLoading(false);
    }
  }

  async function handleTriggerBackup() {
    setMaintenanceLoading(true);
    setMaintenanceMessage(null);
    setMaintenanceError(null);
    try {
      const res = await triggerBackup();
      setMaintenanceMessage(`Backup successfully created at: ${res.backup_path}`);
    } catch (err: unknown) {
      setMaintenanceError(err instanceof Error ? err.message : "Failed to trigger backup.");
    } finally {
      setMaintenanceLoading(false);
    }
  }

  const [snapshot, setSnapshot] = useState<OperationsAgentIntegrationsSnapshot | null>(null);
  const [vaultSlots, setVaultSlots] = useState<VaultSlotRecord[]>([]);
  const [vaultLoaded, setVaultLoaded] = useState(false);
  const [selectedSlotId, setSelectedSlotId] = useState<string>("");
  const [selectedModel, setSelectedModel] = useState<ModelOption["model"]>(DEFAULT_MODEL_OPTION.model);
  const [slotSecretInput, setSlotSecretInput] = useState("");
  const [slotLoading, setSlotLoading] = useState(false);
  const [slotMessage, setSlotMessage] = useState<string | null>(null);
  const [slotError, setSlotError] = useState<string | null>(null);
  const [slotSearch, setSlotSearch] = useState("");
  const [orchestratorOffline, setOrchestratorOffline] = useState(false);
  // FIX #4: Slide-in edit panel visibility — opens when a row is clicked
  const slotOperation = useRef(0);
  const [editPanelOpen, setEditPanelOpen] = useState(false);
  const [appVersion, setAppVersion] = useState<string | null>(null);
  const [runtimeSummary, setRuntimeSummary] = useState<OperationsSummary | null>(null);
  // Every agent normally uses the same provider key; setting 41 slots one by
  // one was the only option.
  const [applyToAllAgents, setApplyToAllAgents] = useState(false);
  const [routeSaving, setRouteSaving] = useState(false);
  const [routeMessage, setRouteMessage] = useState<string | null>(null);
  const [routeError, setRouteError] = useState<string | null>(null);

  useEffect(() => {
    if (isElectron()) {
      void electronGetAppVersion().then((v) => v && setAppVersion(v));
    }
    void getOperationsSummary()
      .then(setRuntimeSummary)
      .catch(() => setRuntimeSummary(null));
  }, []);

  async function loadVaultAndAgents() {
    setSlotError(null);

    const vaultRequest = fetchJson<VaultListResponse>("/api/vault", { method: "GET" })
      .then((vaultPayload) => {
        setVaultSlots(Array.isArray(vaultPayload.slots) ? vaultPayload.slots : []);
        setVaultLoaded(true);
      })
      .catch((reason: unknown) => {
        setVaultLoaded(true);
        setSlotError(reason instanceof Error ? reason.message : "Unable to load vault metadata.");
      });

    const integrationsRequest = getOperationsAgentIntegrations()
      .then((value) => {
        setSnapshot(value);
        setOrchestratorOffline(false);
      })
      .catch((reason: unknown) => {
        // Only mark offline for actual network/gateway failures (502/503/504, fetch error).
        // Auth errors (401/403) mean the backend IS reachable — don't hide the page.
        const statusCode =
          reason && typeof reason === "object" && "statusCode" in reason
            ? Number((reason as { statusCode?: unknown }).statusCode)
            : NaN;
        const isGatewayOrServiceDown = statusCode === 502 || statusCode === 503 || statusCode === 504;
        const isFetchError =
          reason instanceof Error &&
          (reason.message === "Failed to fetch" ||
            reason.message.includes("NetworkError") ||
            reason.message.includes("ECONNREFUSED"));
        if (isGatewayOrServiceDown || isFetchError) {
          setOrchestratorOffline(true);
        }
      });

    await Promise.allSettled([vaultRequest, integrationsRequest]);
  }

  useEffect(() => {
    void loadVaultAndAgents();
  }, []);

  const rows = useMemo<SlotRow[]>(() => {
    const slotMap = new Map<string, VaultSlotRecord>();
    vaultSlots.forEach((slot) => {
      slotMap.set(slot.slot_id.toUpperCase(), slot);
    });

    const agentSource = snapshot
      ? snapshot.agents.map((agent) => ({
          agentId: agent.agent_id,
          name: agent.name,
          provider: String(agent.llm_recommendation.provider ?? "operator"),
          model: String(agent.llm_recommendation.model ?? "n/a"),
        }))
      : STATIC_AGENT_SLOTS;

    const agentRows = agentSource.map((agent) => {
      const slotId = `${agent.agentId}-API-KEY`;
      const existing = slotMap.get(slotId.toUpperCase());
      const hasExplicitSlotModel =
        Boolean(
          existing &&
            existing.status !== "missing" &&
            existing.model &&
            !["gemini-4-tiered", "openai-tiered", "claude-tiered"].includes(existing.model) &&
            ["gemini", "openai", "anthropic"].includes(existing.provider),
        );
      return {
        slotId,
        // Prefer an explicit operator-saved per-agent provider/model from a set
        // slot (so changing an agent's model in Settings sticks immediately).
        // Missing slots and "gemini-4-tiered" pins follow the live routing
        // snapshot (or the current static Gemini 4 Tiered roster when offline).
        provider: hasExplicitSlotModel && existing?.provider ? existing.provider : agent.provider,
        model: hasExplicitSlotModel && existing?.model ? existing.model : agent.model,
        title: `${agent.agentId} (${agent.name})`,
        status: !vaultLoaded ? ("loading" as const) : (existing?.status ?? ("missing" as const)),
        lastRotatedAt: existing?.last_rotated_at ?? null,
        maskedPreview: existing?.masked_preview ?? null,
        expiresAt: existing?.expires_at ?? null,
        rotationDue: existing?.rotation_due ?? false,
      };
    });

    const extraSlots: SlotRow[] = [
      {
        slotId: "KNOWLEDGE-EMBEDDING-API-KEY",
        provider: slotMap.get("KNOWLEDGE-EMBEDDING-API-KEY")?.provider ?? "gemini",
        model: slotMap.get("KNOWLEDGE-EMBEDDING-API-KEY")?.model ?? "gemini-embedding-2",
        title: "Knowledge Embedding Key",
        status: !vaultLoaded ? "loading" : (slotMap.get("KNOWLEDGE-EMBEDDING-API-KEY")?.status ?? "missing"),
        lastRotatedAt: slotMap.get("KNOWLEDGE-EMBEDDING-API-KEY")?.last_rotated_at ?? null,
        maskedPreview: slotMap.get("KNOWLEDGE-EMBEDDING-API-KEY")?.masked_preview ?? null,
        expiresAt: slotMap.get("KNOWLEDGE-EMBEDDING-API-KEY")?.expires_at ?? null,
        rotationDue: slotMap.get("KNOWLEDGE-EMBEDDING-API-KEY")?.rotation_due ?? false,
      },
      {
        slotId: "GITHUB-TOKEN",
        provider: "github",
        model: "repo-scope",
        title: "GitHub Personal Access Token",
        status: !vaultLoaded ? "loading" : (slotMap.get("GITHUB-TOKEN")?.status ?? "missing"),
        lastRotatedAt: slotMap.get("GITHUB-TOKEN")?.last_rotated_at ?? null,
        maskedPreview: slotMap.get("GITHUB-TOKEN")?.masked_preview ?? null,
        expiresAt: slotMap.get("GITHUB-TOKEN")?.expires_at ?? null,
        rotationDue: slotMap.get("GITHUB-TOKEN")?.rotation_due ?? false,
      },
    ];

    return [...agentRows, ...extraSlots].sort((left, right) => left.slotId.localeCompare(right.slotId));
  }, [snapshot, vaultLoaded, vaultSlots]);

  useEffect(() => {
    if (!selectedSlotId && rows.length > 0) {
      setSelectedSlotId(rows[0].slotId);
    }
  }, [rows, selectedSlotId]);

  const selectedSlot = useMemo(
    () => rows.find((row) => row.slotId === selectedSlotId) ?? null,
    [rows, selectedSlotId],
  );
  const selectedModelOption = modelOptionFor(selectedModel);
  const selectedSlotCanChooseModel = Boolean(selectedSlot?.slotId.startsWith("AGENT-"));

  const hasAnyKeyData = useMemo(
    () => rows.some((row) => row.maskedPreview !== null || row.lastRotatedAt !== null || row.expiresAt !== null),
    [rows],
  );

  // FIX #5: Full-width search, placed directly above table heading
  const filteredRows = useMemo(() => {
    const q = slotSearch.trim().toLowerCase();
    if (!q) return rows;
    return rows.filter(
      (row) =>
        row.slotId.toLowerCase().includes(q) ||
        row.provider.toLowerCase().includes(q) ||
        row.model.toLowerCase().includes(q),
    );
  }, [rows, slotSearch]);


  const AGENT_SLOT_PATTERN = /^AGENT-.+-API-KEY$/i;

  async function saveVaultSlot() {
    if (!selectedSlot) { setSlotError("Select a slot before saving."); return; }
    const secret = slotSecretInput.trim();
    const provider = selectedSlotCanChooseModel ? selectedModelOption.provider : selectedSlot.provider;
    const model = selectedSlotCanChooseModel ? selectedModelOption.model : selectedSlot.model;
    const isModelOnlyUpdate =
      secret.length === 0 &&
      !applyToAllAgents &&
      selectedSlotCanChooseModel &&
      (selectedSlot.status === "set" || selectedSlot.status === "expiring");

    if (isModelOnlyUpdate) {
      setSlotLoading(true); setSlotError(null); setSlotMessage(null);
      try {
        await fetchJson<VaultMutationResponse>("/api/vault", {
          method: "PATCH",
          body: JSON.stringify({
            slot_id: selectedSlot.slotId,
            provider,
            model,
          }),
        });
        setSlotMessage(`Updated model for ${selectedSlot.slotId}.`);
        await loadVaultAndAgents();
      } catch (requestError) {
        setSlotError(requestError instanceof Error ? requestError.message : "Unable to update slot model.");
      } finally {
        setSlotLoading(false);
      }
      return;
    }

    if (secret.length < 8) { setSlotError("Secret must contain at least 8 characters."); return; }
    setSlotLoading(true); setSlotError(null); setSlotMessage(null);
    const targets =
      applyToAllAgents && AGENT_SLOT_PATTERN.test(selectedSlot.slotId)
        ? rows.filter((row) => AGENT_SLOT_PATTERN.test(row.slotId))
        : [selectedSlot];
    try {
      for (const target of targets) {
        await fetchJson<VaultMutationResponse>("/api/vault", {
          method: "POST",
          body: JSON.stringify({
            slot_id: target.slotId,
            // Bulk apply keeps each slot's own model unless it is the one being edited.
            provider: target.slotId === selectedSlot.slotId ? provider : target.provider,
            model: target.slotId === selectedSlot.slotId ? model : target.model,
            secret,
          }),
        });
      }
      setSlotSecretInput("");
      setApplyToAllAgents(false);
      setSlotMessage(
        targets.length > 1 ? `Saved the key to ${targets.length} agent slots.` : `Saved ${selectedSlot.slotId}.`,
      );
      await loadVaultAndAgents();
    } catch (requestError) {
      setSlotError(requestError instanceof Error ? requestError.message : "Unable to save slot.");
    } finally {
      setSlotLoading(false);
    }
  }

  async function testVaultSlot() {
    if (!selectedSlot) { setSlotError("Select a slot before testing."); return; }
    const operation = ++slotOperation.current;
    setSlotLoading(true); setSlotError(null); setSlotMessage(null);
    try {
      const payload = await fetchJson<VaultTestResponse>("/api/vault/test", {
        method: "POST",
        body: JSON.stringify({
          slot_id: selectedSlot.slotId,
          provider: selectedSlotCanChooseModel ? selectedModelOption.provider : selectedSlot.provider,
          model: selectedSlotCanChooseModel ? selectedModelOption.model : selectedSlot.model,
          secret: slotSecretInput.trim().length > 0 ? slotSecretInput.trim() : undefined,
        }),
      });
      if (operation !== slotOperation.current) return;
      const label = payload.unavailable ? "Verification unavailable"
        : payload.live_checked ? (payload.valid ? "Provider accepted" : "Provider rejected")
        : payload.valid ? "Format only (unverified)" : "Invalid format";
      setSlotMessage(`${label}: ${payload.reason}`);
    } catch (requestError) {
      if (operation !== slotOperation.current) return;
      setSlotError(requestError instanceof Error ? requestError.message : "Unable to test slot.");
    } finally {
      setSlotLoading(false);
    }
  }

  async function clearVaultSlot() {
    if (!selectedSlot) return;
    setSlotLoading(true); setSlotError(null); setSlotMessage(null);
    try {
      await fetchJson<VaultMutationResponse>("/api/vault", {
        method: "DELETE",
        body: JSON.stringify({ slot_id: selectedSlot.slotId }),
      });
      setSlotSecretInput("");
      setSlotMessage(`Cleared ${selectedSlot.slotId}.`);
      await loadVaultAndAgents();
    } catch (requestError) {
      setSlotError(requestError instanceof Error ? requestError.message : "Unable to clear slot.");
    } finally {
      setSlotLoading(false);
    }
  }

  const activeLlmRouteSlot = useMemo(
    () => vaultSlots.find((slot) => slot.slot_id === "ACTIVE-LLM-ROUTE") ?? null,
    [vaultSlots],
  );

  async function saveActiveLlmRoute(option: ModelOption) {
    setRouteSaving(true);
    setRouteError(null);
    setRouteMessage(null);
    try {
      await fetchJson<VaultMutationResponse>("/api/vault", {
        method: "POST",
        body: JSON.stringify({
          slot_id: "ACTIVE-LLM-ROUTE",
          provider: option.provider,
          model: option.model,
          // Not a credential — this slot carries routing metadata only, per
          // the vault-slot abstraction's existing generic (provider, model)
          // shape. A fixed placeholder satisfies the vault schema's required
          // secret field.
          secret: "active-route",
        }),
      });
      setRouteMessage(`Primary provider set to ${option.label}.`);
      setTimeout(() => setRouteMessage(null), 3000);
      await loadVaultAndAgents();
    } catch (requestError) {
      setRouteError(
        requestError instanceof Error ? requestError.message : "Unable to set primary provider.",
      );
    } finally {
      setRouteSaving(false);
    }
  }

  // FIX #4: Open edit panel and scroll to it
  function openEditPanel(slotId: string) {
    slotOperation.current++;
    const row = rows.find((candidate) => candidate.slotId === slotId);
    setSelectedSlotId(slotId);
    setSelectedModel(modelOptionFor(row?.model).model);
    setSlotMessage(null);
    setSlotError(null);
    setSlotSecretInput("");
    setEditPanelOpen(true);
    // Scroll edit panel into view on next tick
    setTimeout(() => {
      document.getElementById("vault-edit-panel")?.scrollIntoView({ behavior: "smooth", block: "nearest" });
    }, 50);
  }

  // FIX #3: Section numbering helper for visual hierarchy
  const SECTION = (n: number, title: string) => `${n}. ${title}`;
  const vaultColumnWidths = hasAnyKeyData
    ? ["30%", "10%", "16%", "10%", "14%", "10%", "10%", "10%"]
    : ["30%", "10%", "16%", "10%", "10%"];

  return (
    <div className="page shell-page">
      <PageHeader
        compact
        eyebrow="Settings"
        title="Local Runtime and Integrations"
        description="Configure API endpoints, execution limits, and local integration credentials for enterprise operations."
      />

      {/* FIX #3: Clear section hierarchy — numbered panels */}
      {/* FIX #7: Offline status in header area with strong visual treatment */}
      {orchestratorOffline && (
        <SystemMessage tone="warning" title="Runtime offline">
          Orchestrator unreachable at port 8100. Vault keys can still be configured using the static agent roster below. The live roster will load automatically when services restart.
        </SystemMessage>
      )}

      <OperatorUnlockForm />

      {/* SECTION 1 — Runtime. These used to be editable "preferences" (parallel
          agents, CPU/memory %, topology) that were saved to browser storage and
          read by nothing, so changing them did nothing. Show the real values. */}
      <Panel
        title={SECTION(1, "Runtime")}
        description="Read from the running factory. Change them in the stack's environment, then restart the factory."
      >
        <ul className="summary-list">
          <li>
            <strong>Agent topology</strong>
            <span>
              {runtimeSummary?.topology_mode
                ? runtimeSummary.topology_mode === "condensed"
                  ? "Condensed — shared pod workers"
                  : runtimeSummary.topology_mode
                : "Unavailable"}
            </span>
          </li>
          <li>
            <strong>Knowledge embeddings</strong>
            <span>
              {runtimeSummary?.knowledge_embedding_provider
                ? ["gemini", "openai"].includes(runtimeSummary.knowledge_embedding_provider)
                  ? `${runtimeSummary.knowledge_embedding_provider} — semantic search on`
                  : `${runtimeSummary.knowledge_embedding_provider} — semantic search off`
                : "Unavailable"}
            </span>
          </li>
          <li>
            <strong>Gateway</strong>
            <span>Reached through this app&apos;s <code>/api/gateway</code> proxy</span>
          </li>
        </ul>
        <p className="help-text" style={{ marginTop: "12px" }}>
          Desktop app: edit <code>%APPDATA%\theFactory Mission Control\backend.env</code>. Docker:
          edit the repository <code>.env</code>. Topology is set by <code>TOPOLOGY_MODE</code>; the
          dedicated per-language containers use the <code>full-dedicated-agents</code> compose profile.
        </p>
      </Panel>

      {/* SECTION 2 — Vault */}
      <Panel
        title={SECTION(2, "API Key Vault Slots")}
        description={
          isElectron()
            ? "Each key is encrypted at rest in the local OS vault and injected at runtime only."
            : "Browser preview: API keys for the desktop app live in the encrypted Windows vault inside %APPDATA% and appear as Missing here when opened in a standalone browser."
        }
        actions={
          <button type="button" className="secondary-button" onClick={() => void loadVaultAndAgents()}>
            Refresh
          </button>
        }
      >
        {slotError && !orchestratorOffline && (
          <SystemMessage tone="critical" title="Vault metadata could not be loaded">
            {slotError}
          </SystemMessage>
        )}
        <p className="help-text">
          Provider and GitHub keys are stored server-side in the configured vault backend and never
          returned in plaintext. Click <strong>Configure</strong> on any row to set or rotate a key.
        </p>

        {/* FIX #5: Full-width search spanning the table width */}
        <input
          type="search"
          className="table-search"
          placeholder="Filter by slot ID, provider, or model…"
          aria-label="Search vault slots"
          value={slotSearch}
          onChange={(e) => setSlotSearch(e.target.value)}
          style={{ width: "100%", marginBottom: "10px" }}
        />

        {/* FIX #1: table-wrap enables horizontal scroll; column widths prevent mid-word wrapping */}
        <div
          className="table-wrap"
          role="region"
          // eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex -- Scrollable region must be keyboard-focusable (WCAG 2.1.1 / axe scrollable-region-focusable).
          tabIndex={0}
          aria-label="Scrollable API key vault slots table"
          style={{ overflowX: "auto", width: "100%" }}
        >
          <table className="data-table" style={{ tableLayout: "fixed", width: "100%", minWidth: "700px" }}>
            <caption className="sr-only">Vault slots for all agents and operator integrations.</caption>
            <colgroup>
              {vaultColumnWidths.map((width, index) => (
                <col key={`${width}-${index}`} style={{ width }} />
              ))}
            </colgroup>
            <thead>
              <tr>
                <th scope="col">Slot ID</th>
                <th scope="col">Provider</th>
                <th scope="col">Model</th>
                <th scope="col">Status</th>
                {hasAnyKeyData && <th scope="col">Masked</th>}
                {hasAnyKeyData && <th scope="col">Last rotated</th>}
                {hasAnyKeyData && <th scope="col">Expires</th>}
                <th scope="col">Actions</th>
              </tr>
            </thead>
            <tbody>
              {filteredRows.map((row) => (
                <tr
                  key={row.slotId}
                  style={row.slotId === selectedSlotId ? { background: "var(--bg-elevated)" } : undefined}
                >
                  {/* FIX #1: overflow-hidden + text-overflow on ID cell */}
                  <td className="mono-id" style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                    {row.slotId}
                  </td>
                  <td>{row.provider}</td>
                  <td style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{row.model}</td>
                  <td>
                    {/* FIX #6: "missing" now shows as critical badge — visually distinct */}
                    <StatusBadge tone={vaultStatusTone(row.status)}>
                      {describeVaultStatus(row.status)}
                    </StatusBadge>
                  </td>
                  {/* FIX #1: Masked value truncated, not an asterisk overflow */}
                  {hasAnyKeyData && (
                    <td style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap", fontFamily: "monospace", fontSize: "12px" }}>
                      {row.maskedPreview ?? "—"}
                    </td>
                  )}
                  {hasAnyKeyData && <td style={{ fontSize: "12px" }}>{row.lastRotatedAt ? formatDateTime(row.lastRotatedAt) : "—"}</td>}
                  {hasAnyKeyData && <td style={{ fontSize: "12px" }}>{row.expiresAt ? formatDateTime(row.expiresAt) : "—"}</td>}
                  <td>
                    {/* FIX #2: All Configure buttons styled consistently as secondary-button */}
                    <button
                      type="button"
                      className="secondary-button"
                      onClick={() => openEditPanel(row.slotId)}
                    >
                      Configure
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Panel>

      {/* FIX #4: Edit panel is inline directly below the table — no scroll to bottom of page.
          It is hidden until the user clicks Configure on a row. */}
      {editPanelOpen && (
        <Panel
          id="vault-edit-panel"
          title={selectedSlot ? `Configure: ${selectedSlot.slotId}` : "Configure vault slot"}
          actions={
            <button
              type="button"
              className="secondary-button"
              onClick={() => { slotOperation.current++; setEditPanelOpen(false); setSlotMessage(null); setSlotError(null); setSlotSecretInput(""); }}
            >
              Close
            </button>
          }
        >
          {!selectedSlot && (
            <EmptyState title="No vault slot selected" compact>
              Click Configure on a row in the table above.
            </EmptyState>
          )}
          {selectedSlot && (
            <>
              <ul className="summary-list">
                <li><strong>Slot</strong><span>{selectedSlot.slotId}</span></li>
                <li>
                  <strong>Provider</strong>
                  <span>{selectedSlotCanChooseModel ? selectedModelOption.provider : selectedSlot.provider}</span>
                </li>
                <li>
                  <strong>Model</strong>
                  <span>{selectedSlotCanChooseModel ? selectedModelOption.model : selectedSlot.model}</span>
                </li>
                <li>
                  <strong>Status</strong>
                  <span>
                    <StatusBadge tone={vaultStatusTone(selectedSlot.status)}>
                      {describeVaultStatus(selectedSlot.status)}
                    </StatusBadge>
                  </span>
                </li>
                <li><strong>Expires</strong><span>{selectedSlot.expiresAt ? formatDateTime(selectedSlot.expiresAt) : "n/a"}</span></li>
                <li><strong>Rotation due</strong><span>{selectedSlot.rotationDue ? "Yes" : "No"}</span></li>
              </ul>
              {selectedSlotCanChooseModel && (
                <label htmlFor="vault-model" style={{ display: "block", marginTop: "12px" }}>
                  Model
                  <select
                    id="vault-model"
                    value={selectedModel}
                    onChange={(event) =>
                      setSelectedModel(modelOptionFor(event.target.value).model)
                    }
                    style={{ width: "100%", marginTop: "6px" }}
                  >
                    {MODEL_OPTIONS.map((option) => (
                      <option key={option.model} value={option.model}>
                        {option.label}
                      </option>
                    ))}
                  </select>
                </label>
              )}
              {selectedSlotCanChooseModel && (
                <p className="help-text" style={{ marginTop: "8px" }}>
                  {selectedModelOption.provider} / {selectedModelOption.endpoint} / effort {selectedModelOption.effort}
                </p>
              )}
              {selectedSlotCanChooseModel && selectedModel === "gemini-4-argon" && (
                <div className="warning-box" role="alert" style={{ marginTop: "10px", display: "flex", justifyContent: "space-between", alignItems: "center", gap: "10px", flexWrap: "wrap" }}>
                  <span style={{ fontSize: "0.82rem" }}>
                    Global override <code>gemini-4-argon</code> disables Gemini 4 Tiered routing (13 Carbon / 38 Neon / 7 Helium / 12 Hydrogen).
                  </span>
                  <button
                    type="button"
                    className="secondary-button"
                    onClick={() => setSelectedModel(modelOptionFor("gemini-4-tiered").model)}
                  >
                    Switch to Gemini 4 Tiered
                  </button>
                </div>
              )}
              <label htmlFor="vault-secret" style={{ display: "block", marginTop: "12px" }}>
                New secret
              </label>
              <input
                id="vault-secret"
                type="password"
                value={slotSecretInput}
                onChange={(event) => setSlotSecretInput(event.target.value)}
                autoComplete="off"
                placeholder={
                  selectedSlotCanChooseModel && (selectedSlot.status === "set" || selectedSlot.status === "expiring")
                    ? "Leave blank to keep saved key, or paste a new secret"
                    : `Paste new secret for ${selectedSlot.slotId}`
                }
                style={{ width: "100%", marginTop: "6px" }}
              />
              {/^AGENT-.+-API-KEY$/i.test(selectedSlot.slotId) ? (
                <label className="inline-toggle" style={{ marginLeft: 0, marginTop: "10px" }}>
                  <input
                    type="checkbox"
                    checked={applyToAllAgents}
                    onChange={(event) => setApplyToAllAgents(event.target.checked)}
                  />{" "}
                  Apply this key to all{" "}
                  {rows.filter((row) => /^AGENT-.+-API-KEY$/i.test(row.slotId)).length} agent slots
                </label>
              ) : null}
              <div className="inline-actions" style={{ marginTop: "12px" }}>
                <button type="button" onClick={() => void saveVaultSlot()} disabled={slotLoading}>
                  {slotLoading ? "Saving…" : "Save"}
                </button>
                <button type="button" className="secondary-button" onClick={() => void testVaultSlot()} disabled={slotLoading}>
                  Test
                </button>
                <button type="button" className="secondary-button" onClick={() => void clearVaultSlot()} disabled={slotLoading}>
                  Clear
                </button>
              </div>
            </>
          )}
          {/* FIX #10: Inline feedback immediately below the action buttons */}
          {slotMessage && (
            <SystemMessage tone="success" title="Vault updated">
              {slotMessage}
            </SystemMessage>
          )}
          {slotError && editPanelOpen && (
            <SystemMessage tone="critical" title="Vault action failed">
              {slotError}
            </SystemMessage>
          )}
        </Panel>
      )}

      {/* SECTION 3 — Primary LLM Provider (vault-path override of LLM_PROVIDER/*_MODEL env defaults) */}
      <Panel title={SECTION(3, "Primary LLM Provider")}>
        <p className="help-text">
          Choose a role-tiered preset (<strong>Gemini 4 Tiered</strong>, <strong>OpenAI Tiered</strong>,
          or <strong>Claude Tiered</strong>) to automatically match model tiers to each of the 70 agents
          (<strong>T1 Flagship</strong> for executive/security/compliance/RQCA/design/architect/review/privacy/validator/Pod E lead;{" "}
          <strong>T2 Advanced</strong> for specialists/PM/managers/testing/DB/SRE/game/legacy;{" "}
          <strong>T3 Production</strong> for platform/a11y/i18n/mobile/integration/VB/Pascal;{" "}
          <strong>T4 Economy</strong> for pod audits/knowledge/docs/VC/deploy/ops — with automatic flagship
          escalation on complex or failing pod audits). Individual per-agent overrides in Section 2 always
          take precedence (<strong>Custom</strong> mode).
        </p>
        <div className="inline-actions" role="group" aria-label="Tiered routing presets" style={{ marginBottom: "10px", flexWrap: "wrap" }}>
          {MODEL_OPTIONS.filter((option) => option.tier === "Preset").map((option) => {
            const isActive =
              activeLlmRouteSlot?.provider === option.provider && activeLlmRouteSlot?.model === option.model;
            return (
              <button
                key={option.model}
                type="button"
                className={isActive ? "primary-button" : "secondary-button"}
                disabled={routeSaving}
                aria-pressed={isActive}
                onClick={() => void saveActiveLlmRoute(option)}
                style={{ display: "grid", gap: "2px", textAlign: "left" }}
              >
                <span>
                  {option.label}
                  {isActive ? " (active)" : ""}
                </span>
                <span style={{ fontSize: "0.72rem", fontWeight: 400, opacity: 0.82 }}>
                  {option.endpoint}
                </span>
              </button>
            );
          })}
        </div>
        <div className="inline-actions" role="group" aria-label="Primary LLM provider selection" style={{ flexWrap: "wrap" }}>
          {MODEL_OPTIONS.filter((option) => option.tier !== "Preset").map((option) => {
            const isActive =
              activeLlmRouteSlot?.provider === option.provider && activeLlmRouteSlot?.model === option.model;
            return (
              <button
                key={option.model}
                type="button"
                className={isActive ? "primary-button" : "secondary-button"}
                disabled={routeSaving}
                aria-pressed={isActive}
                onClick={() => void saveActiveLlmRoute(option)}
                style={{ display: "grid", gap: "2px", textAlign: "left" }}
              >
                <span>
                  {option.label}
                  {isActive ? " (active)" : ""}
                </span>
                <span style={{ fontSize: "0.72rem", fontWeight: 400, opacity: 0.82 }}>
                  {option.endpoint}
                </span>
              </button>
            );
          })}
        </div>
        <p className="help-text">
          {activeLlmRouteSlot
            ? `Current selection: ${activeLlmRouteSlot.provider} / ${activeLlmRouteSlot.model}.`
            : "No vault override set — using the runtime's .env default."}
        </p>
        <p className="help-text">
          Opt-in evidence recommendations remain advisory only: manual selection above always takes
          precedence and thin or policy-excluded providers never auto-switch your active route.
        </p>
        {routeMessage && (
          <SystemMessage tone="success" title="Primary provider updated">
            {routeMessage}
          </SystemMessage>
        )}
        {routeError && (
          <SystemMessage tone="critical" title="Unable to update primary provider">
            {routeError}
          </SystemMessage>
        )}
      </Panel>

      {/* SECTION 4 — Knowledge Embeddings */}
      <Panel title={SECTION(4, "Knowledge Embeddings")}>
        <p className="help-text">
          The orchestrator embeds knowledge-lake documents so agents can perform semantic similarity
          search over library documentation. Store the embedding key in the vault slot below for
          operator setup tracking, and mirror it to the orchestrator environment when containers are
          started.
        </p>
        <ul className="summary-list">
          <li>
            <strong>Vault slot</strong>
            <span className="mono-id">KNOWLEDGE-EMBEDDING-API-KEY</span>
          </li>
          <li>
            <strong>Provider env var</strong>
            <span className="mono-id">KNOWLEDGE_EMBEDDING_PROVIDER</span>
          </li>
          <li>
            <strong>Running provider</strong>
            <span>
              {runtimeSummary?.knowledge_embedding_provider ? (
                <code>{runtimeSummary.knowledge_embedding_provider}</code>
              ) : (
                "Unavailable"
              )}
              {runtimeSummary?.knowledge_embedding_provider &&
              !["gemini", "openai"].includes(runtimeSummary.knowledge_embedding_provider)
                ? " — hash vectors only, no semantic search"
                : ""}
            </span>
          </li>
          <li>
            <strong>Dedicated key env var</strong>
            <span className="mono-id">KNOWLEDGE_EMBEDDING_API_KEY</span>
          </li>
          <li>
            <strong>Key fallback</strong>
            <span>
              <code>GEMINI_API_KEY</code> or <code>OPENAI_API_KEY</code> (matched to provider)
            </span>
          </li>
          <li>
            <strong>Vector dimensions</strong>
            <span>
              <code>QDRANT_VECTOR_SIZE</code> — default 256 (minimum recommended for semantic separation)
            </span>
          </li>
        </ul>
        <div className="inline-actions" style={{ marginTop: "12px" }}>
          <button
            type="button"
            className="secondary-button"
            onClick={() => openEditPanel("KNOWLEDGE-EMBEDDING-API-KEY")}
          >
            Configure embedding key
          </button>
        </div>
        {(() => {
          const embeddingSlot = vaultSlots.find(
            (s) => s.slot_id.toUpperCase() === "KNOWLEDGE-EMBEDDING-API-KEY",
          );
          const embeddingSet = embeddingSlot && embeddingSlot.status !== "missing";
          if (embeddingSet) {
            return (
              <SystemMessage tone="success" title="Embedding key configured">
                The <code>KNOWLEDGE-EMBEDDING-API-KEY</code> vault slot is{" "}
                <strong>{embeddingSlot.status}</strong>. Semantic search is{" "}
                {runtimeSummary?.knowledge_embedding_provider &&
                ["gemini", "openai"].includes(runtimeSummary.knowledge_embedding_provider)
                  ? "on in the running orchestrator."
                  : "on once the orchestrator runs with a real provider and this key in its environment."}
              </SystemMessage>
            );
          }
          return (
            <SystemMessage tone="warning" title="Real embeddings are off by default">
              To enable semantic search: set <code>KNOWLEDGE_EMBEDDING_PROVIDER=gemini</code> (or{" "}
              <code>openai</code>) and supply an API key via{" "}
              <code>KNOWLEDGE_EMBEDDING_API_KEY</code> (or the matching{" "}
              <code>GEMINI_API_KEY</code> / <code>OPENAI_API_KEY</code>) in your{" "}
              <code>.env</code> file, or use the <strong>Configure embedding key</strong> button
              above to store it in the vault.
            </SystemMessage>
          );
        })()}
      </Panel>

      {/* SECTION 4 — Software Version */}
      <Panel title={SECTION(5, "Software Version")}>
        <div className="filters-grid">
          <div>
            <p className="eyebrow">Current version</p>
            <p className="mono-id">
              {isElectron()
                ? (appVersion ?? "…")
                : (process.env.NEXT_PUBLIC_APP_VERSION ?? "2.2.0")}
            </p>
          </div>
        </div>
        <p className="help-text" style={{ marginTop: "12px" }}>
          Updates are delivered via the <strong>theFactory Mission Control</strong> Windows installer.
          Download the latest installer from your release channel and run it to upgrade.
        </p>
      </Panel>

      {/* SECTION 5 — Maintenance */}
      <Panel title={SECTION(6, "System Maintenance")}>
        <p className="help-text">
          Enterprise tools for data resilience and diagnostics. Export system state for support or
          trigger a full backup of all factory database volumes.
        </p>
        <div className="inline-actions">
          <button type="button" className="secondary-button" onClick={() => void handleCreateDiagnostics()} disabled={maintenanceLoading}>
            {maintenanceLoading ? "Processing…" : "Export diagnostic bundle"}
          </button>
          <button type="button" className="secondary-button" onClick={() => void handleTriggerBackup()} disabled={maintenanceLoading}>
            {maintenanceLoading ? "Processing…" : "Run full stateful backup"}
          </button>
          {isElectron() && (
            <button type="button" className="secondary-button" onClick={() => void handleOfflineDiagnostics()} disabled={maintenanceLoading}>
              {maintenanceLoading ? "Processing…" : "Generate offline diagnostics"}
            </button>
          )}
        </div>
        {maintenanceMessage && (
          <SystemMessage tone="success" title="Maintenance complete">
            {maintenanceMessage}
          </SystemMessage>
        )}
        {maintenanceError && (
          <SystemMessage tone="critical" title="Maintenance failed">
            {maintenanceError}
          </SystemMessage>
        )}
      </Panel>

      {/* FIX #8: Status bar padding — spacer so last panel clears the bottom status bar */}
      <div style={{ height: "56px" }} aria-hidden="true" />
    </div>
  );
}

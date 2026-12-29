"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import {
  isElectron,
  electronGetAppVersion,
  electronGenerateDiagnostics,
} from "../../lib/electron-bridge";

import { ErrorRecoveryCard } from "../../components/error-recovery-card";
import { useLocale } from "../../components/locale-provider";
import { OperatorUnlockForm } from "../../components/operator-unlock-form";
import { PageHeader } from "../../components/page-header";
import { Panel } from "../../components/panel";
import { SkeletonLoader } from "../../components/skeleton-loader";
import { SystemMessage } from "../../components/status";
import {
  createDiagnosticBundle,
  fetchJson,
  getOperationsAgentIntegrations,
  getOperationsSummary,
  triggerBackup,
} from "../../lib/api-client";
import type { OperationsAgentIntegrationsSnapshot, OperationsSummary } from "../../lib/types";
import {
  DEFAULT_MODEL_OPTION,
  STATIC_AGENT_SLOTS,
  modelOptionFor,
  type ModelOption,
} from "./model-options";
import { KnowledgeEmbeddingsPanel } from "./components/KnowledgeEmbeddingsPanel";
import { PrimaryProviderPanel } from "./components/PrimaryProviderPanel";
import { RuntimeEnginePanel } from "./components/RuntimeEnginePanel";
import { SystemMaintenancePanel } from "./components/SystemMaintenancePanel";
import { VaultSlotsPanel } from "./components/VaultSlotsPanel";
import {
  AGENT_SLOT_PATTERN,
  type SlotRow,
  type VaultListResponse,
  type VaultMutationResponse,
  type VaultSlotRecord,
  type VaultTestResponse,
} from "./components/types";

function isOfflineOrTimeoutError(reason: unknown): boolean {
  const statusCode =
    reason && typeof reason === "object" && "statusCode" in reason
      ? Number((reason as { statusCode?: unknown }).statusCode)
      : NaN;
  if (statusCode === 408 || statusCode === 502 || statusCode === 503 || statusCode === 504) {
    return true;
  }
  return (
    reason instanceof Error &&
    (reason.message === "Failed to fetch" ||
      reason.message.includes("NetworkError") ||
      reason.message.includes("ECONNREFUSED") ||
      reason.message.includes("took too long to respond"))
  );
}

export default function SettingsPage() {
  const { t } = useLocale();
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
  const [integrationsError, setIntegrationsError] = useState<string | null>(null);
  const slotOperation = useRef(0);
  const [editPanelOpen, setEditPanelOpen] = useState(false);
  const [appVersion, setAppVersion] = useState<string | null>(null);
  const [runtimeSummary, setRuntimeSummary] = useState<OperationsSummary | null>(null);
  const [applyToAllAgents, setApplyToAllAgents] = useState(false);
  const [routeSaving, setRouteSaving] = useState(false);
  const [routeMessage, setRouteMessage] = useState<string | null>(null);
  const [routeError, setRouteError] = useState<string | null>(null);

  useEffect(() => {
    if (isElectron()) {
      void electronGetAppVersion()
        .then((v) => v && setAppVersion(v))
        .catch((reason: unknown) => {
          console.warn("Unable to read desktop app version:", reason);
        });
    }
    void getOperationsSummary()
      .then(setRuntimeSummary)
      .catch((reason: unknown) => {
        setRuntimeSummary(null);
        if (!isOfflineOrTimeoutError(reason)) {
          console.warn("Unable to load operations summary:", reason);
          setIntegrationsError((prev) =>
            prev ?? (reason instanceof Error ? reason.message : "Unable to load runtime summary."),
          );
        }
      });
  }, []);

  async function loadVaultAndAgents() {
    setSlotError(null);
    setIntegrationsError(null);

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
        setIntegrationsError(null);
      })
      .catch((reason: unknown) => {
        if (isOfflineOrTimeoutError(reason)) {
          setOrchestratorOffline(true);
          return;
        }
        setOrchestratorOffline(false);
        setIntegrationsError(
          reason instanceof Error ? reason.message : "Unable to load agent integrations.",
        );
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
      const hasExplicitSlotModel = Boolean(
        existing &&
          existing.status !== "missing" &&
          existing.model &&
          !["gemini-4-tiered", "openai-tiered", "claude-tiered"].includes(existing.model) &&
          ["gemini", "openai", "anthropic"].includes(existing.provider),
      );
      return {
        slotId,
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
          body: JSON.stringify({ slot_id: selectedSlot.slotId, provider, model }),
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

  function openEditPanel(slotId: string) {
    slotOperation.current++;
    const row = rows.find((candidate) => candidate.slotId === slotId);
    setSelectedSlotId(slotId);
    setSelectedModel(modelOptionFor(row?.model, row?.provider).model);
    setSlotMessage(null);
    setSlotError(null);
    setSlotSecretInput("");
    setEditPanelOpen(true);
    setTimeout(() => {
      document.getElementById("vault-edit-panel")?.scrollIntoView({ behavior: "smooth", block: "nearest" });
    }, 50);
  }

  const SECTION = (n: number, title: string) => `${n}. ${title}`;

  return (
    <div className="page shell-page">
      <PageHeader
        compact
        eyebrow={t("settings.eyebrow")}
        title={t("settings.title")}
        description={t("settings.description")}
      />

      {orchestratorOffline && (
        <SystemMessage tone="warning" title="Runtime offline">
          Orchestrator unreachable at port 8100. Vault keys can still be configured using the static agent roster below. The live roster will load automatically when services restart.
        </SystemMessage>
      )}

      {integrationsError && (
        <ErrorRecoveryCard
          headingLevel="h2"
          title={t("settings.integrationsUnavailable")}
          message={integrationsError}
          whatYouCanDo="Check that the local runtime gateway is running and retry loading integration status."
          onRetry={() => void loadVaultAndAgents()}
          retryLabel={t("common.retry")}
        />
      )}

      {!vaultLoaded && (
        <SkeletonLoader variant="panel" lines={3} label={t("settings.loadingVault")} />
      )}

      <OperatorUnlockForm />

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
        <p className="help-text mt-3">
          Desktop app: edit <code>%APPDATA%\theFactory Mission Control\backend.env</code>. Docker:
          edit the repository <code>.env</code>. Topology is set by <code>TOPOLOGY_MODE</code>; the
          dedicated per-language containers use the <code>full-dedicated-agents</code> compose profile.
        </p>
      </Panel>

      <RuntimeEnginePanel runtimeSummary={runtimeSummary} />

      <VaultSlotsPanel
        title={SECTION(2, "API Key Vault Slots")}
        rows={rows}
        filteredRows={filteredRows}
        hasAnyKeyData={hasAnyKeyData}
        selectedSlotId={selectedSlotId}
        selectedSlot={selectedSlot}
        selectedModel={selectedModel}
        onSelectModel={setSelectedModel}
        slotSearch={slotSearch}
        onSlotSearchChange={setSlotSearch}
        slotSecretInput={slotSecretInput}
        onSlotSecretInputChange={setSlotSecretInput}
        applyToAllAgents={applyToAllAgents}
        onApplyToAllAgentsChange={setApplyToAllAgents}
        slotLoading={slotLoading}
        slotMessage={slotMessage}
        slotError={slotError}
        orchestratorOffline={orchestratorOffline}
        editPanelOpen={editPanelOpen}
        onRefresh={() => void loadVaultAndAgents()}
        onOpenEditPanel={openEditPanel}
        onCloseEditPanel={() => {
          slotOperation.current++;
          setEditPanelOpen(false);
          setSlotMessage(null);
          setSlotError(null);
          setSlotSecretInput("");
        }}
        onSave={() => void saveVaultSlot()}
        onTest={() => void testVaultSlot()}
        onClear={() => void clearVaultSlot()}
      />

      <PrimaryProviderPanel
        title={SECTION(3, "Primary LLM Provider")}
        activeLlmRouteSlot={activeLlmRouteSlot}
        routeSaving={routeSaving}
        routeMessage={routeMessage}
        routeError={routeError}
        onSelectRoute={(option) => void saveActiveLlmRoute(option)}
      />

      <KnowledgeEmbeddingsPanel
        title={SECTION(4, "Knowledge Embeddings")}
        runtimeSummary={runtimeSummary}
        vaultSlots={vaultSlots}
        onConfigureKey={() => openEditPanel("KNOWLEDGE-EMBEDDING-API-KEY")}
      />

      <SystemMaintenancePanel
        versionTitle={SECTION(5, "Software Version")}
        maintenanceTitle={SECTION(6, "System Maintenance")}
        appVersion={appVersion}
        maintenanceLoading={maintenanceLoading}
        maintenanceMessage={maintenanceMessage}
        maintenanceError={maintenanceError}
        onCreateDiagnostics={() => void handleCreateDiagnostics()}
        onTriggerBackup={() => void handleTriggerBackup()}
        onOfflineDiagnostics={() => void handleOfflineDiagnostics()}
      />

      <div className="bottom-spacer" aria-hidden="true" />
    </div>
  );
}

import "server-only";

import {
  hasHashicorpVaultConfig,
  vaultDeleteVaultSlot,
  vaultGetVaultSecret,
  vaultListVaultSlots,
  vaultUpdateVaultSlotMetadata,
  vaultUpsertVaultSlot,
} from "./vault-hashicorp";
import { preflightProviderCall, testSecret, type ProviderPreflightResult } from "./vault-preflight";
import {
  ACTIVE_LLM_ROUTE_SLOT_ID,
  AGENT_API_KEY_SLOT_PATTERN,
  isValidEncryptionKey,
  maskSecret,
  normalizeSlotId,
  TIERED_PRESET_MODELS,
  VAULT_ENCRYPTION_KEY,
  VaultCorruptError,
  VaultTimeoutError,
  VaultUnavailableError,
  VaultValidationError,
  type ActiveLlmRoute,
  type MissionVaultContext,
  type VaultBackend,
  type VaultSlotRecord,
} from "./vault-shared";
import {
  localDeleteVaultSlot,
  localGetVaultSecret,
  localListVaultSlots,
  localUpdateVaultSlotMetadata,
  localUpsertVaultSlot,
  memoryDeleteVaultSlot,
  memoryGetVaultSecret,
  memoryListVaultSlots,
  memoryUpdateVaultSlotMetadata,
  memoryUpsertVaultSlot,
} from "./vault-storage";

export {
  ACTIVE_LLM_ROUTE_SLOT_ID,
  VaultCorruptError,
  VaultTimeoutError,
  VaultUnavailableError,
  VaultValidationError,
  preflightProviderCall,
  testSecret,
  type ActiveLlmRoute,
  type MissionVaultContext,
  type ProviderPreflightResult,
  type VaultSlotRecord,
};

let memoryFallbackWarned = false;

function isProductionVaultRuntime(): boolean {
  const environment = process.env.ENVIRONMENT?.trim().toLowerCase();
  const appEnv = process.env.APP_ENV?.trim().toLowerCase();
  const factoryEnv = process.env.FACTORY_ENV?.trim().toLowerCase();
  const runtimeEnv = process.env.NEXT_PUBLIC_RUNTIME_ENV?.trim().toLowerCase();
  return (
    process.env.NODE_ENV === "production" ||
    environment === "production" ||
    appEnv === "production" ||
    factoryEnv === "production" ||
    runtimeEnv === "production"
  );
}

function getVaultBackend(): VaultBackend {
  if (hasHashicorpVaultConfig()) {
    return "hashicorp-vault";
  }
  if (isValidEncryptionKey(VAULT_ENCRYPTION_KEY)) {
    return "local-encrypted";
  }
  if (isProductionVaultRuntime()) {
    throw new VaultUnavailableError(
      "Mission Control vault cannot degrade to volatile in-memory storage in production. Configure HashiCorp Vault or a 64-hex MISSION_CONTROL_ADMIN_KEY.",
    );
  }
  if (!memoryFallbackWarned && process.env.NODE_ENV !== "test" && !process.env.VITEST) {
    memoryFallbackWarned = true;
    console.warn(
      "Mission Control vault running in volatile in-memory mode because MISSION_CONTROL_ADMIN_KEY is not a 64-hex-character key.",
    );
  }
  return "memory";
}

// ─── Public API ───────────────────────────────────────────────────────────────

export async function listVaultSlots(): Promise<VaultSlotRecord[]> {
  const backend = getVaultBackend();
  let slots: VaultSlotRecord[] = [];
  if (backend === "local-encrypted") slots = localListVaultSlots();
  else if (backend === "hashicorp-vault") slots = await vaultListVaultSlots();
  else slots = memoryListVaultSlots();

  const hasOperatorKey = slots.some((s) => s.slot_id === "OPERATOR-API-KEY");
  if (!hasOperatorKey) {
    const fallback = process.env.INTERNAL_SERVICE_API_KEY?.trim();
    if (fallback) {
      slots.push({
        slot_id: "OPERATOR-API-KEY",
        provider: "operator",
        status: "set",
        last_rotated_at: new Date().toISOString(),
        masked_preview: maskSecret(fallback),
        expires_at: null,
        ttl_seconds: null,
        rotation_due: false,
        backend: backend,
      });
    }
  }
  return slots;
}

export async function upsertVaultSlot(
  slotId: string,
  provider: string,
  secret: string,
  model?: string,
): Promise<VaultSlotRecord> {
  const backend = getVaultBackend();
  if (backend === "local-encrypted") return localUpsertVaultSlot(slotId, provider, secret, model);
  if (backend === "hashicorp-vault") return vaultUpsertVaultSlot(slotId, provider, secret, model);
  return memoryUpsertVaultSlot(slotId, provider, secret, model);
}

export async function updateVaultSlotMetadata(
  slotId: string,
  provider: string,
  model?: string,
): Promise<VaultSlotRecord> {
  const backend = getVaultBackend();
  if (backend === "local-encrypted") return localUpdateVaultSlotMetadata(slotId, provider, model);
  if (backend === "hashicorp-vault") return vaultUpdateVaultSlotMetadata(slotId, provider, model);
  return memoryUpdateVaultSlotMetadata(slotId, provider, model);
}

export async function deleteVaultSlot(slotId: string): Promise<boolean> {
  const backend = getVaultBackend();
  if (backend === "local-encrypted") return localDeleteVaultSlot(slotId);
  if (backend === "hashicorp-vault") return vaultDeleteVaultSlot(slotId);
  return memoryDeleteVaultSlot(slotId);
}

export async function getVaultSecret(slotId: string): Promise<string | null> {
  const normalizedSlot = normalizeSlotId(slotId);
  const backend = getVaultBackend();
  let secret: string | null = null;
  if (backend === "local-encrypted") secret = localGetVaultSecret(normalizedSlot);
  else if (backend === "hashicorp-vault") secret = await vaultGetVaultSecret(normalizedSlot);
  else secret = memoryGetVaultSecret(normalizedSlot);

  if (!secret && normalizedSlot === "OPERATOR-API-KEY") {
    const fallback = process.env.INTERNAL_SERVICE_API_KEY?.trim();
    if (fallback) {
      return fallback;
    }
  }
  return secret;
}

/** The operator's selected primary LLM provider/model, or null when unset
 * (callers should fall back to their existing .env-driven default). */
export async function getActiveLlmRoute(): Promise<ActiveLlmRoute | null> {
  const slots = await listVaultSlots();
  const routeSlot = slots.find((slot) => slot.slot_id === ACTIVE_LLM_ROUTE_SLOT_ID);
  if (!routeSlot || routeSlot.status === "missing") {
    return null;
  }
  if (
    routeSlot.provider !== "openai" &&
    routeSlot.provider !== "anthropic" &&
    routeSlot.provider !== "gemini"
  ) {
    return null;
  }
  if (!routeSlot.model) {
    return null;
  }
  return { provider: routeSlot.provider, model: routeSlot.model };
}

/** Resolves provider keys (including per-agent AGENT-*-API-KEY fallbacks),
 * optional global active route, and explicit per-agent model overrides to
 * forward with mission/PM requests. */
export async function getMissionVaultContext(): Promise<MissionVaultContext> {
  const slots = await listVaultSlots();
  const activeAgentSlots = slots.filter(
    (slot) =>
      AGENT_API_KEY_SLOT_PATTERN.test(slot.slot_id) &&
      (slot.status === "set" || slot.status === "expiring"),
  );

  const resolveProviderKey = async (provider: "gemini" | "openai" | "anthropic"): Promise<string> => {
    const direct = await getVaultSecret(`${provider.toUpperCase()}-API-KEY`);
    if (direct) return direct;
    const candidate = activeAgentSlots.find((slot) => slot.provider === provider);
    if (!candidate) return "";
    return (await getVaultSecret(candidate.slot_id)) || "";
  };

  const [geminiKey, openaiKey, anthropicKey, activeRoute] = await Promise.all([
    resolveProviderKey("gemini"),
    resolveProviderKey("openai"),
    resolveProviderKey("anthropic"),
    getActiveLlmRoute(),
  ]);

  const agentRoutes: Record<string, { provider: string; model: string }> = {};
  for (const slot of activeAgentSlots) {
    if (
      (slot.provider === "gemini" || slot.provider === "openai" || slot.provider === "anthropic") &&
      slot.model &&
      !TIERED_PRESET_MODELS.has(slot.model)
    ) {
      const agentId = slot.slot_id.replace(/-API-KEY$/i, "");
      agentRoutes[agentId] = { provider: slot.provider, model: slot.model };
    }
  }

  return {
    gemini_api_key: geminiKey,
    openai_api_key: openaiKey,
    anthropic_api_key: anthropicKey,
    ...(activeRoute
      ? { llm_provider: activeRoute.provider, llm_model: activeRoute.model }
      : {}),
    ...(Object.keys(agentRoutes).length > 0
      ? { agent_routes_json: JSON.stringify(agentRoutes) }
      : {}),
  };
}

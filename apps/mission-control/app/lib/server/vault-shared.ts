import "server-only";

import { homedir } from "node:os";
import { join } from "node:path";

export class VaultValidationError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "VaultValidationError";
  }
}

export class VaultCorruptError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "VaultCorruptError";
  }
}

export class VaultUnavailableError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "VaultUnavailableError";
  }
}

export class VaultTimeoutError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "VaultTimeoutError";
  }
}

export const SLOT_ID_PATTERN = /^[A-Z0-9][A-Z0-9_-]{0,127}$/;

// Well-known slot storing the operator's primary-provider selection from
// Settings. Reuses the generic vault-slot abstraction (provider + model,
// same as any other slot) rather than a new storage subsystem; the "secret"
// field is a fixed non-sensitive placeholder since this slot carries routing
// metadata, not a credential.
export const ACTIVE_LLM_ROUTE_SLOT_ID = "ACTIVE-LLM-ROUTE";
export const AGENT_API_KEY_SLOT_PATTERN = /^AGENT-.+-API-KEY$/i;

export type VaultProvider = "openai" | "anthropic" | "gemini" | "github" | "operator";
export type VaultModel =
  | "gpt-6.3-astra"
  | "gpt-6.2-sol"
  | "gpt-6.1-terra"
  | "gpt-6.1-terrea"
  | "gpt-6-luna"
  | "gpt-5.6"
  | "openai-tiered"
  | "claude-fable-5-2"
  | "claude-opus-5-5"
  | "claude-sonnet-5-5"
  | "claude-haiku-5-5"
  | "claude-ops-5.5"
  | "claude-opus-5.5"
  | "claude-opus-4-8"
  | "claude-tiered"
  | "gemini-4-tiered"
  | "gemini-4-carbon"
  | "gemini-4-neon"
  | "gemini-4-helium"
  | "gemini-helium"
  | "gemini-4-hydrogen"
  | "gemini-4-argon"
  | "gemini-3.8-flash"
  | "gemini-embedding-2"
  | "gemini-embedding-001"
  | "text-embedding-3-large"
  | "text-embedding-3-small";

export const TIERED_PRESET_MODELS = new Set<string>([
  "gemini-4-tiered",
  "openai-tiered",
  "claude-tiered",
]);

// Superseded Gemini revisions migrated forward on read rather than preserved so
// stored pins automatically follow role-tiered Gemini 4 routing unless the operator
// explicitly chooses a specific Carbon / Neon / Hydrogen tier.
const SUPERSEDED_GEMINI_MODELS = new Set([
  "gemini-3.5-flash",
  "gemini-3.6-flash",
  "gemini-3.7-flash",
  "gemini-3.8-flash",
  "gemini-4-argon",
]);
export const CURRENT_GEMINI_MODEL: VaultModel = "gemini-4-tiered";
const SUPERSEDED_OPENAI_MODELS = new Set(["gpt-5.5", "gpt-5.6"]);
export const CURRENT_OPENAI_MODEL: VaultModel = "gpt-6.1-terrea";
const SUPERSEDED_ANTHROPIC_MODELS = new Set([
  "claude-opus-4-8",
  "claude-ops-5.5",
  "claude-opus-5.5",
]);
export const CURRENT_ANTHROPIC_MODEL: VaultModel = "claude-opus-5-5";

export type VaultBackend = "memory" | "local-encrypted" | "hashicorp-vault";

export type VaultEntry = {
  slotId: string;
  provider: VaultProvider;
  model?: VaultModel;
  secret: string;
  createdAt: string;
  updatedAt: string;
  expiresAt: string;
  ttlSeconds: number;
};

export type EncryptedBlob = {
  iv: string;
  authTag: string;
  ciphertext: string;
};

export type VaultFileEntry = Omit<VaultEntry, "secret"> & { secret: EncryptedBlob };

export type VaultFileData = {
  version: number;
  entries: Record<string, VaultFileEntry>;
};

export type VaultSlotRecord = {
  slot_id: string;
  provider: VaultProvider;
  model?: VaultModel;
  status: "set" | "expiring" | "expired" | "missing";
  last_rotated_at: string | null;
  masked_preview: string | null;
  expires_at: string | null;
  ttl_seconds: number | null;
  rotation_due: boolean;
  backend?: VaultBackend;
};

export type ActiveLlmRoute = {
  provider: "openai" | "anthropic" | "gemini";
  model: string;
};

export type MissionVaultContext = {
  gemini_api_key: string;
  openai_api_key: string;
  anthropic_api_key: string;
  llm_provider?: "openai" | "anthropic" | "gemini";
  llm_model?: string;
  agent_routes_json?: string;
};

export const DEFAULT_SLOT_TTL_SECONDS = Math.max(
  3600,
  Number(process.env.VAULT_SLOT_TTL_SECONDS?.trim() || "0") ||
    Math.max(1, Number(process.env.VAULT_SLOT_TTL_DAYS?.trim() || "90")) * 86400,
);
const ROTATION_WARNING_SECONDS = Math.max(
  3600,
  Number(process.env.VAULT_SLOT_ROTATION_WARNING_SECONDS?.trim() || "0") ||
    Math.max(1, Number(process.env.VAULT_SLOT_ROTATION_WARNING_DAYS?.trim() || "14")) * 86400,
);
const ENFORCE_SLOT_TTL =
  (process.env.VAULT_ENFORCE_SLOT_TTL?.trim().toLowerCase() ?? "true") !== "false";

// Local encrypted file backend — uses MISSION_CONTROL_ADMIN_KEY for AES-256-GCM
export const VAULT_ENCRYPTION_KEY = process.env.MISSION_CONTROL_ADMIN_KEY?.trim() ?? "";
export const VAULT_DATA_FILE =
  process.env.VAULT_DATA_PATH?.trim() ||
  join(/* turbopackIgnore: true */ homedir(), ".thefactory", "vault.json");

export function isValidEncryptionKey(key: string): boolean {
  // Must be exactly 64 hex chars (32 bytes for AES-256)
  return /^[0-9a-f]{64}$/i.test(key);
}

export function normalizeProvider(value: string): VaultProvider {
  const candidate = value.toLowerCase();
  if (candidate === "openai") return "openai";
  if (candidate === "anthropic") return "anthropic";
  if (candidate === "gemini") return "gemini";
  if (candidate === "github") return "github";
  return "operator";
}

export function normalizeModel(value: string | undefined, provider: VaultProvider): VaultModel | undefined {
  const candidate = (value ?? "").trim();
  if (candidate === "openai-tiered") return "openai-tiered";
  if (candidate === "gpt-6.3-astra") return "gpt-6.3-astra";
  if (candidate === "gpt-6.2-sol") return "gpt-6.2-sol";
  if (candidate === "gpt-6.1-terra") return "gpt-6.1-terra";
  if (candidate === "gpt-6.1-terrea") return "gpt-6.1-terrea";
  if (candidate === "gpt-6-luna") return "gpt-6-luna";
  if (SUPERSEDED_OPENAI_MODELS.has(candidate)) return CURRENT_OPENAI_MODEL;
  if (candidate === "gpt-5.6") return "gpt-5.6";
  if (candidate === "claude-tiered") return "claude-tiered";
  if (candidate === "claude-fable-5-2") return "claude-fable-5-2";
  if (candidate === "claude-opus-5-5") return "claude-opus-5-5";
  if (candidate === "claude-sonnet-5-5") return "claude-sonnet-5-5";
  if (candidate === "claude-haiku-5-5") return "claude-haiku-5-5";
  if (SUPERSEDED_ANTHROPIC_MODELS.has(candidate)) return CURRENT_ANTHROPIC_MODEL;
  if (candidate === "claude-opus-4-8") return "claude-opus-4-8";
  if (candidate === "gemini-4-tiered") return "gemini-4-tiered";
  if (candidate === "gemini-4-carbon") return "gemini-4-carbon";
  if (candidate === "gemini-4-neon") return "gemini-4-neon";
  if (candidate === "gemini-4-helium" || candidate === "gemini-helium") return "gemini-4-helium";
  if (candidate === "gemini-4-hydrogen") return "gemini-4-hydrogen";
  if (SUPERSEDED_GEMINI_MODELS.has(candidate)) return CURRENT_GEMINI_MODEL;
  if (candidate === "gemini-4-argon") return "gemini-4-argon";
  if (candidate === "gemini-3.8-flash") return "gemini-3.8-flash";
  if (candidate === "gemini-embedding-2") return "gemini-embedding-2";
  if (candidate === "gemini-embedding-001") return "gemini-embedding-001";
  if (candidate === "text-embedding-3-large") return "text-embedding-3-large";
  if (candidate === "text-embedding-3-small") return "text-embedding-3-small";
  if (provider === "openai") return CURRENT_OPENAI_MODEL;
  if (provider === "anthropic") return CURRENT_ANTHROPIC_MODEL;
  if (provider === "gemini") return CURRENT_GEMINI_MODEL;
  return undefined;
}

export function normalizeSlotId(slotId: string): string {
  const normalized = slotId.trim().toUpperCase();
  if (!SLOT_ID_PATTERN.test(normalized)) {
    throw new VaultValidationError("Invalid vault slot_id.");
  }
  return normalized;
}

export function maskSecret(secret: string): string {
  const trimmed = secret.trim();
  if (trimmed.length <= 4) {
    return "****";
  }
  return `${trimmed.slice(0, 4)}${"*".repeat(Math.max(4, trimmed.length - 4))}`;
}

export function addSeconds(timestamp: string, seconds: number): string {
  const base = new Date(timestamp);
  return new Date(base.getTime() + seconds * 1000).toISOString();
}

export function resolveTtlSeconds(value: unknown): number {
  const parsed = Number(value);
  if (!Number.isFinite(parsed)) {
    return DEFAULT_SLOT_TTL_SECONDS;
  }
  return Math.max(3600, Math.floor(parsed));
}

export function resolveExpiresAt(updatedAt: string, expiresAt?: unknown, ttlSeconds?: unknown): string {
  if (typeof expiresAt === "string" && expiresAt.trim().length > 0) {
    return expiresAt;
  }
  return addSeconds(updatedAt, resolveTtlSeconds(ttlSeconds));
}

export function isExpired(entry: VaultEntry): boolean {
  return ENFORCE_SLOT_TTL && Date.parse(entry.expiresAt) <= Date.now();
}

export function isRotationDue(entry: VaultEntry): boolean {
  return Date.parse(entry.expiresAt) <= Date.now() + ROTATION_WARNING_SECONDS * 1000;
}

export function toSlotRecord(entry: VaultEntry, backend: VaultBackend): VaultSlotRecord {
  const expired = isExpired(entry);
  const rotationDue = isRotationDue(entry);
  const status: VaultSlotRecord["status"] = expired
    ? "expired"
    : rotationDue
      ? "expiring"
      : "set";

  return {
    slot_id: entry.slotId,
    provider: entry.provider,
    model: entry.model,
    status,
    last_rotated_at: entry.updatedAt,
    masked_preview: maskSecret(entry.secret),
    expires_at: entry.expiresAt,
    ttl_seconds: entry.ttlSeconds,
    rotation_due: rotationDue,
    backend,
  };
}

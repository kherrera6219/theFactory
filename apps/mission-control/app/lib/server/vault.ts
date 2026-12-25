import "server-only";

import { createCipheriv, createDecipheriv, randomBytes } from "node:crypto";
import { chmodSync, existsSync, mkdirSync, readFileSync, renameSync, rmSync, writeFileSync } from "node:fs";
import { homedir } from "node:os";
import { dirname, join } from "node:path";

import { fetchUpstreamWithTimeout, isUpstreamTimeoutError } from "./upstream-fetch";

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

const SLOT_ID_PATTERN = /^[A-Z0-9][A-Z0-9_-]{0,127}$/;
const VAULT_REQUEST_TIMEOUT_MS = 10_000;

type VaultProvider = "openai" | "anthropic" | "gemini" | "github" | "operator";
type VaultModel =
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

const TIERED_PRESET_MODELS = new Set<string>([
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
const CURRENT_GEMINI_MODEL: VaultModel = "gemini-4-tiered";
const SUPERSEDED_OPENAI_MODELS = new Set(["gpt-5.5", "gpt-5.6"]);
const CURRENT_OPENAI_MODEL: VaultModel = "gpt-6.1-terrea";
const SUPERSEDED_ANTHROPIC_MODELS = new Set([
  "claude-opus-4-8",
  "claude-ops-5.5",
  "claude-opus-5.5",
]);
const CURRENT_ANTHROPIC_MODEL: VaultModel = "claude-opus-5-5";

type VaultBackend = "memory" | "local-encrypted" | "hashicorp-vault";

type VaultEntry = {
  slotId: string;
  provider: VaultProvider;
  model?: VaultModel;
  secret: string;
  createdAt: string;
  updatedAt: string;
  expiresAt: string;
  ttlSeconds: number;
};

type CachedToken = {
  token: string;
  expiresAt: number;
};

type EncryptedBlob = {
  iv: string;
  authTag: string;
  ciphertext: string;
};

type VaultFileEntry = Omit<VaultEntry, "secret"> & { secret: EncryptedBlob };

type VaultFileData = {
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

// In-memory fallback (no persistence, no encryption)
const vaultMemory = new Map<string, VaultEntry>();

let cachedVaultToken: CachedToken | null = null;

const VAULT_ADDR = process.env.VAULT_ADDR?.trim() ?? "";
const VAULT_TOKEN = process.env.VAULT_TOKEN?.trim() ?? "";
const VAULT_ROLE_ID = process.env.VAULT_ROLE_ID?.trim() ?? "";
const VAULT_SECRET_ID = process.env.VAULT_SECRET_ID?.trim() ?? "";
const VAULT_NAMESPACE = process.env.VAULT_NAMESPACE?.trim() ?? "";
const VAULT_KV_MOUNT = process.env.VAULT_KV_MOUNT?.trim() || "secret";
const VAULT_KV_PREFIX =
  process.env.VAULT_KV_PREFIX?.trim().replace(/^\/+|\/+$/g, "") || "thefactory/mission-control";
const TOKEN_RENEWAL_WINDOW_MS = 60_000;
const DEFAULT_SLOT_TTL_SECONDS = Math.max(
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
const VAULT_ENCRYPTION_KEY = process.env.MISSION_CONTROL_ADMIN_KEY?.trim() ?? "";
const VAULT_DATA_FILE =
  process.env.VAULT_DATA_PATH?.trim() ||
  join(/* turbopackIgnore: true */ homedir(), ".thefactory", "vault.json");

// ─── Helpers ──────────────────────────────────────────────────────────────────

function isValidEncryptionKey(key: string): boolean {
  // Must be exactly 64 hex chars (32 bytes for AES-256)
  return /^[0-9a-f]{64}$/i.test(key);
}

function normalizeProvider(value: string): VaultProvider {
  const candidate = value.toLowerCase();
  if (candidate === "openai") return "openai";
  if (candidate === "anthropic") return "anthropic";
  if (candidate === "gemini") return "gemini";
  if (candidate === "github") return "github";
  return "operator";
}

function normalizeModel(value: string | undefined, provider: VaultProvider): VaultModel | undefined {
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

function normalizeSlotId(slotId: string): string {
  const normalized = slotId.trim().toUpperCase();
  if (!SLOT_ID_PATTERN.test(normalized)) {
    throw new VaultValidationError("Invalid vault slot_id.");
  }
  return normalized;
}

function maskSecret(secret: string): string {
  const trimmed = secret.trim();
  if (trimmed.length <= 4) {
    return "****";
  }
  return `${trimmed.slice(0, 4)}${"*".repeat(Math.max(4, trimmed.length - 4))}`;
}

let memoryFallbackWarned = false;

function getVaultBackend(): VaultBackend {
  if (VAULT_ADDR && (VAULT_TOKEN || (VAULT_ROLE_ID && VAULT_SECRET_ID))) {
    return "hashicorp-vault";
  }
  if (isValidEncryptionKey(VAULT_ENCRYPTION_KEY)) {
    return "local-encrypted";
  }
  if (!memoryFallbackWarned && process.env.NODE_ENV !== "test" && !process.env.VITEST) {
    memoryFallbackWarned = true;
    console.warn(
      "Mission Control vault running in volatile in-memory mode because MISSION_CONTROL_ADMIN_KEY is not a 64-hex-character key.",
    );
  }
  return "memory";
}

function addSeconds(timestamp: string, seconds: number): string {
  const base = new Date(timestamp);
  return new Date(base.getTime() + seconds * 1000).toISOString();
}

function resolveTtlSeconds(value: unknown): number {
  const parsed = Number(value);
  if (!Number.isFinite(parsed)) {
    return DEFAULT_SLOT_TTL_SECONDS;
  }
  return Math.max(3600, Math.floor(parsed));
}

function resolveExpiresAt(updatedAt: string, expiresAt?: unknown, ttlSeconds?: unknown): string {
  if (typeof expiresAt === "string" && expiresAt.trim().length > 0) {
    return expiresAt;
  }
  return addSeconds(updatedAt, resolveTtlSeconds(ttlSeconds));
}

function isExpired(entry: VaultEntry): boolean {
  return ENFORCE_SLOT_TTL && Date.parse(entry.expiresAt) <= Date.now();
}

function isRotationDue(entry: VaultEntry): boolean {
  return Date.parse(entry.expiresAt) <= Date.now() + ROTATION_WARNING_SECONDS * 1000;
}

function toSlotRecord(entry: VaultEntry, backend: VaultBackend): VaultSlotRecord {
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

// ─── AES-256-GCM encryption ───────────────────────────────────────────────────

function encryptSecret(plaintext: string, keyHex: string): EncryptedBlob {
  const key = Buffer.from(keyHex, "hex"); // 32 bytes
  const iv = randomBytes(12); // 96-bit IV — GCM recommended size
  const cipher = createCipheriv("aes-256-gcm", key, iv);
  const ciphertext = Buffer.concat([cipher.update(plaintext, "utf8"), cipher.final()]);
  return {
    iv: iv.toString("hex"),
    authTag: cipher.getAuthTag().toString("hex"),
    ciphertext: ciphertext.toString("hex"),
  };
}

function decryptSecret(blob: EncryptedBlob, keyHex: string): string {
  const key = Buffer.from(keyHex, "hex");
  const decipher = createDecipheriv("aes-256-gcm", key, Buffer.from(blob.iv, "hex"));
  decipher.setAuthTag(Buffer.from(blob.authTag, "hex"));
  const plaintext = Buffer.concat([
    decipher.update(Buffer.from(blob.ciphertext, "hex")),
    decipher.final(),
  ]);
  return plaintext.toString("utf8");
}

// ─── Local encrypted file backend ─────────────────────────────────────────────

type LocalVaultSnapshot = {
  entries: Map<string, VaultEntry>;
  preserved: Record<string, VaultFileEntry>;
};

function readLocalVaultSnapshot(): LocalVaultSnapshot {
  const entries = new Map<string, VaultEntry>();
  const preserved: Record<string, VaultFileEntry> = {};
  let raw: string;
  try {
    raw = readFileSync(/* turbopackIgnore: true */ VAULT_DATA_FILE, "utf8");
  } catch (error) {
    if ((error as NodeJS.ErrnoException)?.code === "ENOENT") {
      return { entries, preserved };
    }
    console.error("Failed to read local vault file:", error);
    throw new VaultCorruptError("Local vault file could not be read.");
  }

  let data: VaultFileData;
  try {
    const parsed: unknown = JSON.parse(raw);
    if (
      typeof parsed !== "object" ||
      parsed === null ||
      Array.isArray(parsed) ||
      typeof (parsed as { entries?: unknown }).entries !== "object" ||
      (parsed as { entries?: unknown }).entries === null ||
      Array.isArray((parsed as { entries?: unknown }).entries)
    ) {
      throw new Error("Invalid vault JSON structure.");
    }
    data = parsed as VaultFileData;
  } catch (error) {
    console.error("Failed to parse local vault file:", error);
    throw new VaultCorruptError("Local vault file is corrupt or malformed.");
  }

  for (const [slotId, entry] of Object.entries(data.entries ?? {})) {
    try {
      const secret = decryptSecret(entry.secret, VAULT_ENCRYPTION_KEY);
      const provider = normalizeProvider(String(entry.provider ?? "operator"));
      const model = normalizeModel(entry.model, provider);
      entries.set(slotId, { ...entry, provider, model, secret });
    } catch {
      console.warn(`Preserving unreadable encrypted vault entry for slot ${slotId}.`);
      preserved[slotId] = entry;
    }
  }
  return { entries, preserved };
}

function readLocalVaultFile(): Map<string, VaultEntry> {
  return readLocalVaultSnapshot().entries;
}

function writeLocalVaultFile(
  memory: Map<string, VaultEntry>,
  preserved: Record<string, VaultFileEntry> = {},
): void {
  const entries: Record<string, VaultFileEntry> = { ...preserved };
  for (const [slotId, entry] of memory) {
    entries[slotId] = { ...entry, secret: encryptSecret(entry.secret, VAULT_ENCRYPTION_KEY) };
  }
  const dir = dirname(/* turbopackIgnore: true */ VAULT_DATA_FILE);
  if (!existsSync(/* turbopackIgnore: true */ dir)) {
    mkdirSync(/* turbopackIgnore: true */ dir, { recursive: true, mode: 0o700 });
  }
  const pending = `${VAULT_DATA_FILE}.${randomBytes(12).toString("hex")}.tmp`;
  try {
    writeFileSync(pending, JSON.stringify({ version: 1, entries }, null, 2),
      { encoding: "utf8", mode: 0o600, flag: "wx" });
    renameSync(pending, /* turbopackIgnore: true */ VAULT_DATA_FILE);
  } finally {
    rmSync(pending, { force: true });
  }
  if (process.platform !== "win32") {
    try {
      chmodSync(/* turbopackIgnore: true */ VAULT_DATA_FILE, 0o600);
    } catch {
      // Best-effort permission tightening on non-POSIX filesystems.
    }
  }
}

// Next route bundles can have distinct module caches. Read one snapshot per operation.
function localListVaultSlots(): VaultSlotRecord[] {
  return Array.from(readLocalVaultFile().values())
    .sort((a, b) => a.slotId.localeCompare(b.slotId))
    .map((item) => toSlotRecord(item, "local-encrypted"));
}

function localUpsertVaultSlot(
  slotId: string,
  provider: string,
  secret: string,
  model?: string,
): VaultSlotRecord {
  const normalizedSlot = normalizeSlotId(slotId);
  const normalizedSecret = secret.trim();
  if (!normalizedSlot || !normalizedSecret) {
    throw new VaultValidationError("slot_id and secret are required");
  }
  const updatedAt = new Date().toISOString();
  const ttlSeconds = DEFAULT_SLOT_TTL_SECONDS;
  const { entries: memory, preserved } = readLocalVaultSnapshot();
  const existing = memory.get(normalizedSlot);
  const normalizedProvider = normalizeProvider(provider);
  const entry: VaultEntry = {
    slotId: normalizedSlot,
    provider: normalizedProvider,
    model: normalizeModel(model, normalizedProvider),
    secret: normalizedSecret,
    createdAt: existing?.createdAt ?? updatedAt,
    updatedAt,
    expiresAt: addSeconds(updatedAt, ttlSeconds),
    ttlSeconds,
  };
  memory.set(normalizedSlot, entry);
  delete preserved[normalizedSlot];
  writeLocalVaultFile(memory, preserved);
  return toSlotRecord(entry, "local-encrypted");
}

function localUpdateVaultSlotMetadata(
  slotId: string,
  provider: string,
  model?: string,
): VaultSlotRecord {
  const normalizedSlot = normalizeSlotId(slotId);
  const { entries: memory, preserved } = readLocalVaultSnapshot();
  const existing = memory.get(normalizedSlot);
  if (!existing || isExpired(existing)) {
    throw new VaultValidationError("Vault slot does not exist.");
  }
  const normalizedProvider = normalizeProvider(provider);
  const entry: VaultEntry = {
    ...existing,
    provider: normalizedProvider,
    model: normalizeModel(model, normalizedProvider),
    updatedAt: new Date().toISOString(),
  };
  memory.set(normalizedSlot, entry);
  writeLocalVaultFile(memory, preserved);
  return toSlotRecord(entry, "local-encrypted");
}

function localDeleteVaultSlot(slotId: string): boolean {
  const normalizedSlot = normalizeSlotId(slotId);
  const { entries: memory, preserved } = readLocalVaultSnapshot();
  let removed = memory.delete(normalizedSlot);
  if (Object.prototype.hasOwnProperty.call(preserved, normalizedSlot)) {
    delete preserved[normalizedSlot];
    removed = true;
  }
  if (removed) writeLocalVaultFile(memory, preserved);
  return removed;
}

function localGetVaultSecret(slotId: string): string | null {
  const entry = readLocalVaultFile().get(normalizeSlotId(slotId));
  if (!entry || isExpired(entry)) return null;
  return entry.secret;
}

// ─── In-memory backend (fallback — no persistence, no encryption) ──────────────

function memoryListVaultSlots(): VaultSlotRecord[] {
  return Array.from(vaultMemory.values())
    .sort((left, right) => left.slotId.localeCompare(right.slotId))
    .map((item) => toSlotRecord(item, "memory"));
}

function memoryUpsertVaultSlot(
  slotId: string,
  provider: string,
  secret: string,
  model?: string,
): VaultSlotRecord {
  const normalizedSlot = normalizeSlotId(slotId);
  const normalizedSecret = secret.trim();
  if (!normalizedSlot || !normalizedSecret) {
    throw new Error("slot_id and secret are required");
  }

  const updatedAt = new Date().toISOString();
  const ttlSeconds = DEFAULT_SLOT_TTL_SECONDS;
  const normalizedProvider = normalizeProvider(provider);
  const entry: VaultEntry = {
    slotId: normalizedSlot,
    provider: normalizedProvider,
    model: normalizeModel(model, normalizedProvider),
    secret: normalizedSecret,
    createdAt: updatedAt,
    updatedAt,
    expiresAt: addSeconds(updatedAt, ttlSeconds),
    ttlSeconds,
  };
  vaultMemory.set(normalizedSlot, entry);
  return toSlotRecord(entry, "memory");
}

function memoryUpdateVaultSlotMetadata(
  slotId: string,
  provider: string,
  model?: string,
): VaultSlotRecord {
  const normalizedSlot = normalizeSlotId(slotId);
  const existing = vaultMemory.get(normalizedSlot);
  if (!existing || isExpired(existing)) {
    throw new Error("Vault slot does not exist.");
  }
  const normalizedProvider = normalizeProvider(provider);
  const entry: VaultEntry = {
    ...existing,
    provider: normalizedProvider,
    model: normalizeModel(model, normalizedProvider),
    updatedAt: new Date().toISOString(),
  };
  vaultMemory.set(normalizedSlot, entry);
  return toSlotRecord(entry, "memory");
}

function memoryDeleteVaultSlot(slotId: string): boolean {
  return vaultMemory.delete(normalizeSlotId(slotId));
}

function memoryGetVaultSecret(slotId: string): string | null {
  const entry = vaultMemory.get(normalizeSlotId(slotId));
  if (!entry || isExpired(entry)) {
    return null;
  }
  return entry.secret;
}

// ─── HashiCorp Vault backend ───────────────────────────────────────────────────

function vaultApiUrl(path: string): string {
  return `${VAULT_ADDR.replace(/\/+$/, "")}${path}`;
}

function vaultHeaders(token: string, includeJson = false): HeadersInit {
  const headers: Record<string, string> = {
    "X-Vault-Token": token,
  };
  if (VAULT_NAMESPACE) {
    headers["X-Vault-Namespace"] = VAULT_NAMESPACE;
  }
  if (includeJson) {
    headers["Content-Type"] = "application/json";
  }
  return headers;
}

function vaultEntryDataPath(slotId: string): string {
  return `/v1/${VAULT_KV_MOUNT}/data/${VAULT_KV_PREFIX}/${encodeURIComponent(slotId)}`;
}

function vaultEntryMetadataPath(slotId: string): string {
  return `/v1/${VAULT_KV_MOUNT}/metadata/${VAULT_KV_PREFIX}/${encodeURIComponent(slotId)}`;
}

function vaultListMetadataPath(): string {
  return `/v1/${VAULT_KV_MOUNT}/metadata/${VAULT_KV_PREFIX}`;
}

async function vaultFetchJson<T>(path: string, init: RequestInit): Promise<T | null> {
  let response: Response;
  try {
    response = await fetchUpstreamWithTimeout(vaultApiUrl(path), {
      ...init,
      cache: "no-store",
      timeoutMs: VAULT_REQUEST_TIMEOUT_MS,
    });
  } catch (error) {
    if (isUpstreamTimeoutError(error)) {
      throw new VaultTimeoutError("HashiCorp Vault request timed out.");
    }
    throw new VaultUnavailableError("Unable to reach HashiCorp Vault.");
  }
  if (response.status === 404) {
    return null;
  }
  if (response.status >= 500) {
    throw new VaultUnavailableError(`HashiCorp Vault returned HTTP ${response.status}.`);
  }
  if (!response.ok) {
    const detail = await response.text();
    throw new Error(detail || `Vault request failed with status ${response.status}.`);
  }
  const payload = (await response.json()) as T;
  return payload;
}

async function resolveVaultToken(): Promise<string> {
  if (VAULT_TOKEN) {
    return VAULT_TOKEN;
  }
  if (cachedVaultToken && cachedVaultToken.expiresAt > Date.now() + TOKEN_RENEWAL_WINDOW_MS) {
    return cachedVaultToken.token;
  }
  if (!VAULT_ADDR || !VAULT_ROLE_ID || !VAULT_SECRET_ID) {
    throw new Error("Vault AppRole credentials are not configured.");
  }

  type VaultLoginResponse = {
    auth?: {
      client_token?: string;
      lease_duration?: number;
    };
  };

  const payload = await vaultFetchJson<VaultLoginResponse>("/v1/auth/approle/login", {
    method: "POST",
    headers: { "Content-Type": "application/json", ...(VAULT_NAMESPACE ? { "X-Vault-Namespace": VAULT_NAMESPACE } : {}) },
    body: JSON.stringify({
      role_id: VAULT_ROLE_ID,
      secret_id: VAULT_SECRET_ID,
    }),
  });
  const token = payload?.auth?.client_token?.trim() ?? "";
  if (!token) {
    throw new Error("Vault AppRole login did not return a client token.");
  }
  const leaseDurationSeconds = Number(payload?.auth?.lease_duration ?? 3600);
  cachedVaultToken = {
    token,
    expiresAt: Date.now() + Math.max(60, leaseDurationSeconds) * 1000,
  };
  return token;
}

async function vaultReadEntry(slotId: string): Promise<VaultEntry | null> {
  const token = await resolveVaultToken();
  type VaultDataResponse = {
    data?: {
      data?: {
        provider?: string;
        model?: string;
        secret?: string;
        created_at?: string;
        updated_at?: string;
        expires_at?: string;
        ttl_seconds?: number;
      };
    };
  };

  const payload = await vaultFetchJson<VaultDataResponse>(vaultEntryDataPath(slotId), {
    method: "GET",
    headers: vaultHeaders(token),
  });
  const data = payload?.data?.data;
  if (!data?.secret) {
    return null;
  }
  const provider = normalizeProvider(String(data.provider ?? "operator"));
  return {
    slotId,
    provider,
    model: normalizeModel(data.model, provider),
    secret: String(data.secret),
    createdAt: String(data.created_at ?? data.updated_at ?? new Date().toISOString()),
    updatedAt: String(data.updated_at ?? new Date().toISOString()),
    expiresAt: resolveExpiresAt(String(data.updated_at ?? new Date().toISOString()), data.expires_at, data.ttl_seconds),
    ttlSeconds: resolveTtlSeconds(data.ttl_seconds),
  };
}

async function vaultListVaultSlots(): Promise<VaultSlotRecord[]> {
  const token = await resolveVaultToken();
  type VaultListResponse = {
    data?: {
      keys?: string[];
    };
  };
  const payload = await vaultFetchJson<VaultListResponse>(vaultListMetadataPath(), {
    method: "LIST",
    headers: vaultHeaders(token),
  });
  const keys = Array.isArray(payload?.data?.keys) ? payload.data.keys : [];
  const records = await Promise.all(
    keys
      .map((item) => normalizeSlotId(String(item).replace(/\/+$/, "")))
      .filter((item) => item.length > 0)
      .map(async (slotId) => vaultReadEntry(slotId)),
  );
  return records
    .filter((item): item is VaultEntry => item !== null)
    .sort((left, right) => left.slotId.localeCompare(right.slotId))
    .map((item) => toSlotRecord(item, "hashicorp-vault"));
}

async function vaultUpsertVaultSlot(
  slotId: string,
  provider: string,
  secret: string,
  model?: string,
): Promise<VaultSlotRecord> {
  const normalizedSlot = normalizeSlotId(slotId);
  const normalizedSecret = secret.trim();
  if (!normalizedSlot || !normalizedSecret) {
    throw new Error("slot_id and secret are required");
  }
  const updatedAt = new Date().toISOString();
  const ttlSeconds = DEFAULT_SLOT_TTL_SECONDS;
  const normalizedProvider = normalizeProvider(provider);
  const normalizedModel = normalizeModel(model, normalizedProvider);
  const token = await resolveVaultToken();
  await vaultFetchJson(vaultEntryDataPath(normalizedSlot), {
    method: "POST",
    headers: vaultHeaders(token, true),
    body: JSON.stringify({
      data: {
        slot_id: normalizedSlot,
        provider: normalizedProvider,
        model: normalizedModel,
        secret: normalizedSecret,
        created_at: updatedAt,
        updated_at: updatedAt,
        expires_at: addSeconds(updatedAt, ttlSeconds),
        ttl_seconds: ttlSeconds,
      },
    }),
  });
  return toSlotRecord(
    {
      slotId: normalizedSlot,
      provider: normalizedProvider,
      model: normalizedModel,
      secret: normalizedSecret,
      createdAt: updatedAt,
      updatedAt,
      expiresAt: addSeconds(updatedAt, ttlSeconds),
      ttlSeconds,
    },
    "hashicorp-vault",
  );
}

async function vaultUpdateVaultSlotMetadata(
  slotId: string,
  provider: string,
  model?: string,
): Promise<VaultSlotRecord> {
  const normalizedSlot = normalizeSlotId(slotId);
  const existing = await vaultReadEntry(normalizedSlot);
  if (!existing || isExpired(existing)) {
    throw new Error("Vault slot does not exist.");
  }
  const normalizedProvider = normalizeProvider(provider);
  const normalizedModel = normalizeModel(model, normalizedProvider);
  const updatedAt = new Date().toISOString();
  const token = await resolveVaultToken();
  await vaultFetchJson(vaultEntryDataPath(normalizedSlot), {
    method: "POST",
    headers: vaultHeaders(token, true),
    body: JSON.stringify({
      data: {
        slot_id: normalizedSlot,
        provider: normalizedProvider,
        model: normalizedModel,
        secret: existing.secret,
        created_at: existing.createdAt,
        updated_at: updatedAt,
        expires_at: existing.expiresAt,
        ttl_seconds: existing.ttlSeconds,
      },
    }),
  });
  return toSlotRecord(
    {
      ...existing,
      provider: normalizedProvider,
      model: normalizedModel,
      updatedAt,
    },
    "hashicorp-vault",
  );
}

async function vaultDeleteVaultSlot(slotId: string): Promise<boolean> {
  const normalizedSlot = normalizeSlotId(slotId);
  const token = await resolveVaultToken();
  let response: Response;
  try {
    response = await fetchUpstreamWithTimeout(vaultApiUrl(vaultEntryMetadataPath(normalizedSlot)), {
      method: "DELETE",
      headers: vaultHeaders(token),
      cache: "no-store",
      timeoutMs: VAULT_REQUEST_TIMEOUT_MS,
    });
  } catch (error) {
    if (isUpstreamTimeoutError(error)) {
      throw new VaultTimeoutError("HashiCorp Vault delete request timed out.");
    }
    throw new VaultUnavailableError("Unable to reach HashiCorp Vault.");
  }
  if (response.status === 404) {
    return false;
  }
  if (response.status >= 500) {
    throw new VaultUnavailableError(`HashiCorp Vault returned HTTP ${response.status}.`);
  }
  if (!response.ok) {
    const detail = await response.text();
    throw new Error(detail || `Vault delete failed with status ${response.status}.`);
  }
  return true;
}

async function vaultGetVaultSecret(slotId: string): Promise<string | null> {
  const entry = await vaultReadEntry(normalizeSlotId(slotId));
  if (!entry || isExpired(entry)) {
    return null;
  }
  return entry.secret;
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

export function testSecret(provider: string, secret: string): { valid: boolean; reason: string } {
  const normalizedProvider = normalizeProvider(provider);
  const candidate = secret.trim();
  if (candidate.length < 8) {
    return { valid: false, reason: "Secret appears too short." };
  }
  if (normalizedProvider === "openai") {
    return candidate.startsWith("sk-") && !candidate.startsWith("sk-ant-")
      ? { valid: true, reason: "OpenAI key format looks valid." }
      : { valid: false, reason: "OpenAI keys usually start with sk-." };
  }
  if (normalizedProvider === "anthropic") {
    return candidate.startsWith("sk-ant-")
      ? { valid: true, reason: "Anthropic key format looks valid." }
      : { valid: false, reason: "Anthropic keys usually start with sk-ant-." };
  }
  if (normalizedProvider === "gemini") {
    return candidate.length >= 20 && !candidate.startsWith("sk-")
      ? { valid: true, reason: "Gemini key format looks valid." }
      : { valid: false, reason: "Gemini key appears too short." };
  }
  if (normalizedProvider === "github") {
    return candidate.startsWith("ghp_") || candidate.startsWith("github_pat_")
      ? { valid: true, reason: "GitHub token format looks valid." }
      : { valid: false, reason: "GitHub PAT usually starts with ghp_ or github_pat_." };
  }

  return { valid: true, reason: "Operator key stored." };
}

// Base URLs/headers mirror services/orchestrator/orchestrator/llm_delegation/config.py
// exactly, so a preflight pass/fail reflects what the real mission pipeline will see.
const OPENAI_BASE_URL = (process.env.OPENAI_BASE_URL?.trim() || "https://api.openai.com/v1").replace(/\/+$/, "");
const ANTHROPIC_BASE_URL = (process.env.ANTHROPIC_BASE_URL?.trim() || "https://api.anthropic.com/v1").replace(/\/+$/, "");
const ANTHROPIC_VERSION = process.env.ANTHROPIC_VERSION?.trim() || "2023-06-01";
const GEMINI_BASE_URL = (process.env.GEMINI_BASE_URL?.trim() || "https://generativelanguage.googleapis.com/v1beta").replace(/\/+$/, "");
const PREFLIGHT_TIMEOUT_MS = 8_000;

export type ProviderPreflightResult = {
  unavailable?: boolean;
  valid: boolean;
  reason: string;
  live_checked: boolean;
};

async function fetchWithTimeout(input: string, init: RequestInit): Promise<Response> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), PREFLIGHT_TIMEOUT_MS);
  try {
    return await fetch(input, { ...init, signal: controller.signal });
  } finally {
    clearTimeout(timer);
  }
}

/** Real, minimal outbound call per provider — used by the Settings "Test
 * Connection" action so operators see the actual live provider status
 * rather than just a key-format guess. */
export async function preflightProviderCall(
  provider: string,
  secret: string,
  model?: string,
): Promise<ProviderPreflightResult> {
  const normalizedProvider = normalizeProvider(provider);
  const resolvedModel = normalizeModel(model, normalizedProvider);
  const candidate = secret.trim();

  try {

    if (normalizedProvider === "openai") {
      const response = await fetchWithTimeout(`${OPENAI_BASE_URL}/models`, {
        method: "GET",
        headers: { Authorization: `Bearer ${candidate}` },
      });
      if (response.ok) {
        return { valid: true, reason: "OpenAI accepted the key (models list call succeeded).", live_checked: true };
      }
      if (response.status === 429 || response.status >= 500) {
        return { valid: false, unavailable: true, live_checked: false,
          reason: `Provider unavailable (HTTP ${response.status}). Retry later.` };
      }
      return {
        valid: false,
        reason: `OpenAI rejected the key (HTTP ${response.status}).`,
        live_checked: true,
      };
    }

    if (normalizedProvider === "anthropic") {
      const response = await fetchWithTimeout(`${ANTHROPIC_BASE_URL}/messages`, {
        method: "POST",
        headers: {
          "x-api-key": candidate,
          "anthropic-version": ANTHROPIC_VERSION,
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          model: resolvedModel || CURRENT_ANTHROPIC_MODEL,
          max_tokens: 1,
          messages: [{ role: "user", content: "ping" }],
        }),
      });
      if (response.ok) {
        return { valid: true, reason: "Anthropic accepted the key (minimal message call succeeded).", live_checked: true };
      }
      if (response.status === 429 || response.status >= 500) {
        return { valid: false, unavailable: true, live_checked: false,
          reason: `Provider unavailable (HTTP ${response.status}). Retry later.` };
      }
      return {
        valid: false,
        reason: `Anthropic rejected the key or model (HTTP ${response.status}).`,
        live_checked: true,
      };
    }

    if (normalizedProvider === "gemini") {
      const candidateModel = resolvedModel || CURRENT_GEMINI_MODEL;
      const geminiModel = candidateModel === "gemini-4-tiered" ? "gemini-4-hydrogen" : candidateModel;

      const response = await fetchWithTimeout(
        `${GEMINI_BASE_URL}/models/${geminiModel}:generateContent`,
        {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "x-goog-api-key": candidate,
          },
          body: JSON.stringify({
            contents: [{ parts: [{ text: "ping" }] }],
            generationConfig: { maxOutputTokens: 1 },
          }),
        },
      );
      if (response.ok) {
        return { valid: true, reason: "Gemini accepted the key (minimal generateContent call succeeded).", live_checked: true };
      }
      if (response.status === 429 || response.status >= 500) {
        return { valid: false, unavailable: true, live_checked: false,
          reason: `Provider unavailable (HTTP ${response.status}). Retry later.` };
      }
      return {
        valid: false,
        reason: `Gemini rejected the key or model (HTTP ${response.status}).`,
        live_checked: true,
      };
    }

    // No live call defined for this provider (github PAT, operator key) —
    // format validity is the best available signal.
    const formatResult = testSecret(provider, secret);
    return { ...formatResult, live_checked: false };
  } catch (error) {
    const rawMessage = error instanceof Error ? error.message : "network error";
    const trimmedSecret = secret.trim();
    const redactedMessage = (
      trimmedSecret
        ? rawMessage
            .replaceAll(trimmedSecret, "[REDACTED]")
            .replaceAll(encodeURIComponent(trimmedSecret), "[REDACTED]")
        : rawMessage
    ).replace(/([?&]key=)[^&\s]+/gi, "$1[REDACTED]");
    return {
      valid: false,
      unavailable: true,
      reason: `Unable to reach ${normalizedProvider} to verify the key: ${redactedMessage}.`,
      live_checked: false,
    };
  }
}

// Well-known slot storing the operator's primary-provider selection from
// Settings. Reuses the generic vault-slot abstraction (provider + model,
// same as any other slot) rather than a new storage subsystem; the "secret"
// field is a fixed non-sensitive placeholder since this slot carries routing
// metadata, not a credential.
export const ACTIVE_LLM_ROUTE_SLOT_ID = "ACTIVE-LLM-ROUTE";

export type ActiveLlmRoute = {
  provider: "openai" | "anthropic" | "gemini";
  model: string;
};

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

export type MissionVaultContext = {
  gemini_api_key: string;
  openai_api_key: string;
  anthropic_api_key: string;
  llm_provider?: "openai" | "anthropic" | "gemini";
  llm_model?: string;
  agent_routes_json?: string;
};

const AGENT_API_KEY_SLOT_PATTERN = /^AGENT-.+-API-KEY$/i;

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

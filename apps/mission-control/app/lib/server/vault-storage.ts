import "server-only";

import { randomBytes } from "node:crypto";
import { chmodSync, existsSync, mkdirSync, readFileSync, renameSync, rmSync, writeFileSync } from "node:fs";
import { dirname } from "node:path";

import { decryptSecret, encryptSecret } from "./vault-crypto";
import {
  addSeconds,
  DEFAULT_SLOT_TTL_SECONDS,
  isExpired,
  normalizeModel,
  normalizeProvider,
  normalizeSlotId,
  toSlotRecord,
  VAULT_DATA_FILE,
  VAULT_ENCRYPTION_KEY,
  VaultCorruptError,
  VaultValidationError,
  type VaultEntry,
  type VaultFileData,
  type VaultFileEntry,
  type VaultSlotRecord,
} from "./vault-shared";

// In-memory fallback (no persistence, no encryption)
const vaultMemory = new Map<string, VaultEntry>();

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
      const secret = decryptSecret(entry.secret, VAULT_ENCRYPTION_KEY, slotId);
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
    entries[slotId] = { ...entry, secret: encryptSecret(entry.secret, VAULT_ENCRYPTION_KEY, slotId) };
  }
  const dir = dirname(/* turbopackIgnore: true */ VAULT_DATA_FILE);
  if (!existsSync(/* turbopackIgnore: true */ dir)) {
    mkdirSync(/* turbopackIgnore: true */ dir, { recursive: true, mode: 0o700 });
  }
  const pending = `${VAULT_DATA_FILE}.${randomBytes(12).toString("hex")}.tmp`;
  try {
    writeFileSync(pending, JSON.stringify({ version: 1, entries }, null, 2), {
      encoding: "utf8",
      mode: 0o600,
      flag: "wx",
    });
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
export function localListVaultSlots(): VaultSlotRecord[] {
  return Array.from(readLocalVaultFile().values())
    .sort((a, b) => a.slotId.localeCompare(b.slotId))
    .map((item) => toSlotRecord(item, "local-encrypted"));
}

export function localUpsertVaultSlot(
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

export function localUpdateVaultSlotMetadata(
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

export function localDeleteVaultSlot(slotId: string): boolean {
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

export function localGetVaultSecret(slotId: string): string | null {
  const entry = readLocalVaultFile().get(normalizeSlotId(slotId));
  if (!entry || isExpired(entry)) return null;
  return entry.secret;
}

// ─── In-memory backend (fallback — no persistence, no encryption) ──────────────

export function memoryListVaultSlots(): VaultSlotRecord[] {
  return Array.from(vaultMemory.values())
    .sort((left, right) => left.slotId.localeCompare(right.slotId))
    .map((item) => toSlotRecord(item, "memory"));
}

export function memoryUpsertVaultSlot(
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

export function memoryUpdateVaultSlotMetadata(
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

export function memoryDeleteVaultSlot(slotId: string): boolean {
  return vaultMemory.delete(normalizeSlotId(slotId));
}

export function memoryGetVaultSecret(slotId: string): string | null {
  const entry = vaultMemory.get(normalizeSlotId(slotId));
  if (!entry || isExpired(entry)) {
    return null;
  }
  return entry.secret;
}

import "server-only";

import { fetchUpstreamWithTimeout, isUpstreamTimeoutError } from "./upstream-fetch";
import {
  addSeconds,
  DEFAULT_SLOT_TTL_SECONDS,
  isExpired,
  normalizeModel,
  normalizeProvider,
  normalizeSlotId,
  resolveExpiresAt,
  resolveTtlSeconds,
  toSlotRecord,
  VaultTimeoutError,
  VaultUnavailableError,
  type VaultEntry,
  type VaultSlotRecord,
} from "./vault-shared";

type CachedToken = {
  token: string;
  expiresAt: number;
};

let cachedVaultToken: CachedToken | null = null;
let inflightLoginPromise: Promise<string> | null = null;

class VaultForbiddenError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "VaultForbiddenError";
  }
}

function isUsingAppRoleAuth(): boolean {
  return !VAULT_TOKEN && Boolean(VAULT_ADDR && VAULT_ROLE_ID && VAULT_SECRET_ID);
}

const VAULT_REQUEST_TIMEOUT_MS = 10_000;
const VAULT_ADDR = process.env.VAULT_ADDR?.trim() ?? "";
const VAULT_TOKEN = process.env.VAULT_TOKEN?.trim() ?? "";
const VAULT_ROLE_ID = process.env.VAULT_ROLE_ID?.trim() ?? "";
const VAULT_SECRET_ID = process.env.VAULT_SECRET_ID?.trim() ?? "";
const VAULT_NAMESPACE = process.env.VAULT_NAMESPACE?.trim() ?? "";
const VAULT_KV_MOUNT = process.env.VAULT_KV_MOUNT?.trim() || "secret";
const VAULT_KV_PREFIX =
  process.env.VAULT_KV_PREFIX?.trim().replace(/^\/+|\/+$/g, "") || "thefactory/mission-control";
const TOKEN_RENEWAL_WINDOW_MS = 60_000;

export function hasHashicorpVaultConfig(): boolean {
  return Boolean(VAULT_ADDR && (VAULT_TOKEN || (VAULT_ROLE_ID && VAULT_SECRET_ID)));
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
    const message = detail || `Vault request failed with status ${response.status}.`;
    if (response.status === 403) {
      throw new VaultForbiddenError(message);
    }
    throw new Error(message);
  }
  const payload = (await response.json()) as T;
  return payload;
}

async function resolveVaultToken(forceRefresh = false): Promise<string> {
  if (VAULT_TOKEN) {
    return VAULT_TOKEN;
  }
  if (forceRefresh) {
    cachedVaultToken = null;
  }
  if (cachedVaultToken && cachedVaultToken.expiresAt > Date.now() + TOKEN_RENEWAL_WINDOW_MS) {
    return cachedVaultToken.token;
  }
  if (!VAULT_ADDR || !VAULT_ROLE_ID || !VAULT_SECRET_ID) {
    throw new Error("Vault AppRole credentials are not configured.");
  }

  if (inflightLoginPromise) {
    return inflightLoginPromise;
  }

  type VaultLoginResponse = {
    auth?: {
      client_token?: string;
      lease_duration?: number;
    };
  };

  const loginPromise = (async () => {
    const payload = await vaultFetchJson<VaultLoginResponse>("/v1/auth/approle/login", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        ...(VAULT_NAMESPACE ? { "X-Vault-Namespace": VAULT_NAMESPACE } : {}),
      },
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
  })();

  inflightLoginPromise = loginPromise;
  try {
    return await loginPromise;
  } finally {
    if (inflightLoginPromise === loginPromise) {
      inflightLoginPromise = null;
    }
  }
}

async function withVaultAuthRetry<T>(operation: (token: string) => Promise<T>): Promise<T> {
  const token = await resolveVaultToken(false);
  try {
    return await operation(token);
  } catch (error) {
    if (error instanceof VaultForbiddenError && isUsingAppRoleAuth()) {
      const refreshedToken = await resolveVaultToken(true);
      return operation(refreshedToken);
    }
    throw error;
  }
}

async function vaultReadEntry(slotId: string): Promise<VaultEntry | null> {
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

  const payload = await withVaultAuthRetry((token) =>
    vaultFetchJson<VaultDataResponse>(vaultEntryDataPath(slotId), {
      method: "GET",
      headers: vaultHeaders(token),
    }),
  );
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

export async function vaultListVaultSlots(): Promise<VaultSlotRecord[]> {
  type VaultListResponse = {
    data?: {
      keys?: string[];
    };
  };
  const payload = await withVaultAuthRetry((token) =>
    vaultFetchJson<VaultListResponse>(vaultListMetadataPath(), {
      method: "LIST",
      headers: vaultHeaders(token),
    }),
  );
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

export async function vaultUpsertVaultSlot(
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
  await withVaultAuthRetry((token) =>
    vaultFetchJson(vaultEntryDataPath(normalizedSlot), {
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
    }),
  );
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

export async function vaultUpdateVaultSlotMetadata(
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
  await withVaultAuthRetry((token) =>
    vaultFetchJson(vaultEntryDataPath(normalizedSlot), {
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
    }),
  );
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

export async function vaultDeleteVaultSlot(slotId: string): Promise<boolean> {
  const normalizedSlot = normalizeSlotId(slotId);
  return withVaultAuthRetry(async (token) => {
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
      const message = detail || `Vault delete failed with status ${response.status}.`;
      if (response.status === 403) {
        throw new VaultForbiddenError(message);
      }
      throw new Error(message);
    }
    return true;
  });
}

export async function vaultGetVaultSecret(slotId: string): Promise<string | null> {
  const entry = await vaultReadEntry(normalizeSlotId(slotId));
  if (!entry || isExpired(entry)) {
    return null;
  }
  return entry.secret;
}

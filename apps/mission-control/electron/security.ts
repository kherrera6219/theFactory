import fs from "node:fs";
import path from "node:path";

import { parseEnvText } from "./factory-stack";

export type NavigationAction = "allow-internal" | "open-external" | "deny";

export type SafeStorageLike = {
  isEncryptionAvailable(): boolean;
  encryptString(plainText: string): Buffer;
  decryptString(encrypted: Buffer): string;
};

const HEX_64_RE = /^[0-9a-f]{64}$/i;
const ADMIN_KEY_ENV_LINE_RE = /^(\s*MISSION_CONTROL_ADMIN_KEY\s*=).*$/m;

export function classifyNavigationUrl(rawUrl: string, allowedOrigin: string): NavigationAction {
  let parsed: URL;
  let allowed: URL;
  try {
    parsed = new URL(rawUrl);
    allowed = new URL(allowedOrigin);
  } catch {
    return "deny";
  }

  if (parsed.origin === allowed.origin && parsed.origin !== "null") {
    return "allow-internal";
  }
  if (parsed.protocol === "https:" || parsed.protocol === "http:") {
    return "open-external";
  }
  return "deny";
}

function isValidHexKey(value: string): boolean {
  return HEX_64_RE.test(value.trim());
}

function scrubAdminKeyFromEnvFile(envPath: string): void {
  if (!fs.existsSync(envPath)) return;
  const raw = fs.readFileSync(envPath, "utf-8");
  const match = raw.match(ADMIN_KEY_ENV_LINE_RE);
  if (!match) return;
  const currentValue = match[0].slice(match[1].length).trim();
  if (!currentValue) return;

  const updated = raw.replace(ADMIN_KEY_ENV_LINE_RE, "$1");
  const tmpPath = `${envPath}.tmp-${process.pid}`;
  fs.writeFileSync(tmpPath, updated, { encoding: "utf-8", mode: 0o600 });
  fs.renameSync(tmpPath, envPath);
}

/**
 * Protects `MISSION_CONTROL_ADMIN_KEY` at rest using Electron safeStorage
 * (Windows DPAPI / macOS Keychain / Linux Secret Service) so the AES-256 vault
 * key is not left in plaintext alongside `vault.json`.
 *
 * Automatically migrates a legacy plaintext key from `backend.env` on first
 * run and scrubs the plaintext line once safely encrypted.
 */
export function resolveProtectedAdminKey(options: {
  userDataDir: string;
  envPath: string;
  cryptoBackend: SafeStorageLike;
}): { adminKey: string | null; migrated: boolean; protectedAtRest: boolean } {
  const blobPath = path.join(options.userDataDir, "vault", "vault-admin-key.dpapi");
  const canEncrypt = options.cryptoBackend.isEncryptionAvailable();

  if (fs.existsSync(blobPath) && canEncrypt) {
    try {
      const encrypted = fs.readFileSync(blobPath);
      const decrypted = options.cryptoBackend.decryptString(encrypted).trim();
      if (isValidHexKey(decrypted)) {
        scrubAdminKeyFromEnvFile(options.envPath);
        return { adminKey: decrypted, migrated: false, protectedAtRest: true };
      }
    } catch {
      // Fall through to env file check if the stored blob is unreadable.
    }
  }

  let envKey = "";
  if (fs.existsSync(options.envPath)) {
    const parsed = parseEnvText(fs.readFileSync(options.envPath, "utf-8"));
    envKey = (parsed.MISSION_CONTROL_ADMIN_KEY ?? "").trim();
  }

  if (isValidHexKey(envKey)) {
    if (canEncrypt) {
      fs.mkdirSync(path.dirname(blobPath), { recursive: true });
      const encrypted = options.cryptoBackend.encryptString(envKey);
      const tmpBlob = `${blobPath}.tmp-${process.pid}`;
      fs.writeFileSync(tmpBlob, encrypted, { mode: 0o600 });
      fs.renameSync(tmpBlob, blobPath);
      scrubAdminKeyFromEnvFile(options.envPath);
      return { adminKey: envKey, migrated: true, protectedAtRest: true };
    }
    return { adminKey: envKey, migrated: false, protectedAtRest: false };
  }

  return { adminKey: null, migrated: false, protectedAtRest: false };
}

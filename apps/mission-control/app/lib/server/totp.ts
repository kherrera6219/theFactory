import { createHash, createHmac, timingSafeEqual } from "node:crypto";

import { setNxExKey } from "./shared-state-store";

const BASE32_ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567";
const BASE32_LOOKUP = new Map<string, number>();
for (let index = 0; index < BASE32_ALPHABET.length; index++) {
  BASE32_LOOKUP.set(BASE32_ALPHABET[index], index);
}

const DEFAULT_STEP_SECONDS = 30;
const DEFAULT_DIGITS = 6;
const DEFAULT_WINDOW_STEPS = 1;
const MAX_USED_TOTP_STEPS = 20_000;

// Maps `${secretHash}:${step}` -> expiry timestamp in ms (end of acceptance window).
const usedTotpSteps = new Map<string, number>();
let lastTotpPruneMs = -1;

export interface VerifyTotpOptions {
  timestampMs?: number;
  window?: number;
  stepSeconds?: number;
  digits?: number;
}

/**
 * Decode an RFC 4648 base32 secret into raw key bytes.
 * Ignores whitespace, hyphens, and trailing `=` padding.
 * Returns null if the input is empty or contains invalid characters.
 */
export function decodeBase32(input: string): Buffer | null {
  const normalized = input.replace(/[\s-]+/g, "").toUpperCase().replace(/=+$/, "");
  if (!normalized) {
    return null;
  }

  let bits = 0;
  let value = 0;
  const output: number[] = [];

  for (let i = 0; i < normalized.length; i++) {
    const ch = normalized[i];
    const index = BASE32_LOOKUP.get(ch);
    if (index === undefined) {
      return null;
    }
    value = (value << 5) | index;
    bits += 5;
    if (bits >= 8) {
      bits -= 8;
      output.push((value >>> bits) & 0xff);
    }
  }

  if (output.length === 0) {
    return null;
  }
  return Buffer.from(output);
}

function hashSecret(key: Buffer): string {
  return createHash("sha256").update(key).digest("hex").slice(0, 16);
}

function computeTotpForStep(key: Buffer, step: number, digits: number): string {
  const counter = Buffer.alloc(8);
  counter.writeBigUInt64BE(BigInt(step));

  const digest = createHmac("sha1", key).update(counter).digest();
  const offset = digest[digest.length - 1] & 0x0f;
  const binary =
    ((digest[offset] & 0x7f) << 24) |
    ((digest[offset + 1] & 0xff) << 16) |
    ((digest[offset + 2] & 0xff) << 8) |
    (digest[offset + 3] & 0xff);

  const otp = binary % 10 ** digits;
  return String(otp).padStart(digits, "0");
}

function safeEqualCode(left: string, right: string): boolean {
  const leftBuf = Buffer.from(left, "utf-8");
  const rightBuf = Buffer.from(right, "utf-8");
  if (leftBuf.length !== rightBuf.length) {
    return false;
  }
  return timingSafeEqual(leftBuf, rightBuf);
}

function pruneUsedTotpSteps(nowMs: number): void {
  if (usedTotpSteps.size < MAX_USED_TOTP_STEPS) {
    return;
  }
  if (nowMs !== lastTotpPruneMs) {
    lastTotpPruneMs = nowMs;
    for (const [entryKey, expiresAtMs] of usedTotpSteps) {
      if (expiresAtMs <= nowMs) {
        usedTotpSteps.delete(entryKey);
      }
    }
  }
  while (usedTotpSteps.size >= MAX_USED_TOTP_STEPS) {
    const oldestKey = usedTotpSteps.keys().next().value;
    if (oldestKey === undefined) break;
    usedTotpSteps.delete(oldestKey);
  }
}

export function getConfiguredTotpSecret(): string {
  return process.env.MISSION_CONTROL_TOTP_SECRET?.trim() ?? "";
}

export function isMfaRequired(): boolean {
  return getConfiguredTotpSecret().length > 0;
}

export function clearUsedTotpSteps(): void {
  usedTotpSteps.clear();
  lastTotpPruneMs = -1;
}

/**
 * Generate an RFC 6238 HMAC-SHA1 TOTP code for a base32-encoded secret.
 */
export function generateTotpCode(
  secret: string,
  timestampMs = Date.now(),
  stepSeconds = DEFAULT_STEP_SECONDS,
  digits = DEFAULT_DIGITS,
): string {
  const key = decodeBase32(secret);
  if (!key) {
    throw new Error("TOTP secret must be a valid non-empty base32 string.");
  }
  const step = Math.floor(timestampMs / 1000 / stepSeconds);
  return computeTotpForStep(key, step, digits);
}

function findMatchedTotpStep(
  secret: string,
  candidateCode: string,
  options: VerifyTotpOptions = {},
): {
  matchedStep: number;
  replayKey: string;
  expiresAtMs: number;
  ttlSec: number;
  timestampMs: number;
} | null {
  const digits = options.digits ?? DEFAULT_DIGITS;
  const stepSeconds = options.stepSeconds ?? DEFAULT_STEP_SECONDS;
  const windowSteps = options.window ?? DEFAULT_WINDOW_STEPS;
  const timestampMs = options.timestampMs ?? Date.now();

  const normalizedCode = candidateCode.trim();
  if (normalizedCode.length !== digits || !/^\d+$/.test(normalizedCode)) {
    return null;
  }

  const key = decodeBase32(secret);
  if (!key) {
    return null;
  }

  pruneUsedTotpSteps(timestampMs);

  const currentStep = Math.floor(timestampMs / 1000 / stepSeconds);
  const secretHash = hashSecret(key);

  let matchedStep: number | null = null;
  for (let delta = -windowSteps; delta <= windowSteps; delta++) {
    const candidateStep = currentStep + delta;
    if (candidateStep < 0) {
      continue;
    }
    const expected = computeTotpForStep(key, candidateStep, digits);
    if (safeEqualCode(expected, normalizedCode) && matchedStep === null) {
      matchedStep = candidateStep;
    }
  }

  if (matchedStep === null) {
    return null;
  }

  const replayKey = `${secretHash}:${matchedStep}`;
  // Keep the step marked used until its entire acceptance window has elapsed.
  const expiresAtMs = (matchedStep + windowSteps + 1) * stepSeconds * 1000;
  const ttlSec = Math.max(1, Math.ceil((expiresAtMs - timestampMs) / 1000));
  return { matchedStep, replayKey, expiresAtMs, ttlSec, timestampMs };
}

/**
 * Verify an RFC 6238 HMAC-SHA1 TOTP code with ±window step skew (default ±1),
 * constant-time comparison, and bounded single-use replay prevention.
 */
export function verifyTotpCode(
  secret: string,
  candidateCode: string,
  options: VerifyTotpOptions = {},
): boolean {
  const match = findMatchedTotpStep(secret, candidateCode, options);
  if (!match) {
    return false;
  }

  const existingExpiry = usedTotpSteps.get(match.replayKey);
  if (existingExpiry !== undefined && existingExpiry > match.timestampMs) {
    return false;
  }

  usedTotpSteps.delete(match.replayKey);
  usedTotpSteps.set(match.replayKey, match.expiresAtMs);
  return true;
}

/**
 * Distributed RFC 6238 TOTP verification backed by `shared-state-store`
 * (Redis `SET ... NX EX` across replicas, with automatic memory fallback).
 */
export async function verifyTotpCodeAsync(
  secret: string,
  candidateCode: string,
  options: VerifyTotpOptions = {},
): Promise<boolean> {
  const match = findMatchedTotpStep(secret, candidateCode, options);
  if (!match) {
    return false;
  }

  const existingExpiry = usedTotpSteps.get(match.replayKey);
  if (existingExpiry !== undefined && existingExpiry > match.timestampMs) {
    return false;
  }

  const claimed = await setNxExKey(`mc:totp:used:${match.replayKey}`, "1", match.ttlSec);
  if (!claimed) {
    usedTotpSteps.delete(match.replayKey);
    usedTotpSteps.set(match.replayKey, match.expiresAtMs);
    return false;
  }

  usedTotpSteps.delete(match.replayKey);
  usedTotpSteps.set(match.replayKey, match.expiresAtMs);
  return true;
}

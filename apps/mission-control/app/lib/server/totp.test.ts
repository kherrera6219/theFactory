// @vitest-environment node
import { afterEach, beforeEach, describe, expect, it } from "vitest";

import {
  clearUsedTotpSteps,
  decodeBase32,
  generateTotpCode,
  isMfaRequired,
  verifyTotpCode,
  verifyTotpCodeAsync,
} from "./totp";
import { clearLocalSharedStateForTest } from "./shared-state-store";

// RFC 6238 Appendix B public test vector: ASCII "12345678901234567890"
function toBase32(input: string): string {
  const alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567";
  const bytes = Buffer.from(input, "ascii");
  let bits = 0;
  let value = 0;
  let out = "";
  for (const byte of bytes) {
    value = (value << 8) | byte;
    bits += 8;
    while (bits >= 5) {
      out += alphabet[(value >>> (bits - 5)) & 31];
      bits -= 5;
    }
  }
  if (bits > 0) {
    out += alphabet[(value << (5 - bits)) & 31];
  }
  return out;
}

const RFC6238_SECRET_BASE32 = toBase32("12345678901234567890");
const SECOND_SECRET_BASE32 = "JBSWY3DPEHPK3PXP";

describe("RFC 6238 TOTP helper", () => {
  beforeEach(() => {
    clearUsedTotpSteps();
  });

  afterEach(() => {
    clearUsedTotpSteps();
    clearLocalSharedStateForTest();
    delete process.env.MISSION_CONTROL_TOTP_SECRET;
    delete process.env.MISSION_CONTROL_REDIS_URL;
  });

  it("decodes valid RFC 4648 base32 secrets and rejects invalid input", () => {
    expect(decodeBase32(RFC6238_SECRET_BASE32)?.toString("ascii")).toBe("12345678901234567890");
    expect(decodeBase32("gezd-gnbv gy3t qojq===")).not.toBeNull();
    expect(decodeBase32("")).toBeNull();
    expect(decodeBase32("   ")).toBeNull();
    expect(decodeBase32("INVALID!0189")).toBeNull();
  });

  it.each([
    [59_000, "287082"],
    [1_111_111_109_000, "081804"],
    [1_111_111_111_000, "050471"],
    [1_234_567_890_000, "005924"],
    [2_000_000_000_000, "279037"],
    [20_000_000_000_000, "353130"],
  ])("matches RFC 6238 SHA-1 test vector at %d ms -> %s", (timestampMs, expected) => {
    expect(generateTotpCode(RFC6238_SECRET_BASE32, timestampMs)).toBe(expected);
  });

  it("throws when generating a code with an invalid secret", () => {
    expect(() => generateTotpCode("not-valid-base32!01")).toThrow(/base32/i);
  });

  it("accepts codes within ±1 step skew and rejects codes outside the window", () => {
    const baseMs = 1_700_000_010_000;
    const prevCode = generateTotpCode(RFC6238_SECRET_BASE32, baseMs - 30_000);
    const currCode = generateTotpCode(RFC6238_SECRET_BASE32, baseMs);
    const nextCode = generateTotpCode(RFC6238_SECRET_BASE32, baseMs + 30_000);
    const tooOldCode = generateTotpCode(RFC6238_SECRET_BASE32, baseMs - 60_000);
    const tooNewCode = generateTotpCode(RFC6238_SECRET_BASE32, baseMs + 60_000);

    expect(verifyTotpCode(RFC6238_SECRET_BASE32, prevCode, { timestampMs: baseMs })).toBe(true);
    expect(verifyTotpCode(RFC6238_SECRET_BASE32, currCode, { timestampMs: baseMs })).toBe(true);
    expect(verifyTotpCode(RFC6238_SECRET_BASE32, nextCode, { timestampMs: baseMs })).toBe(true);
    expect(verifyTotpCode(RFC6238_SECRET_BASE32, tooOldCode, { timestampMs: baseMs })).toBe(false);
    expect(verifyTotpCode(RFC6238_SECRET_BASE32, tooNewCode, { timestampMs: baseMs })).toBe(false);
  });

  it("prevents single-use replay across the acceptance window and clears cleanly", () => {
    const baseMs = 1_700_000_040_000;
    const code = generateTotpCode(RFC6238_SECRET_BASE32, baseMs);

    expect(verifyTotpCode(RFC6238_SECRET_BASE32, code, { timestampMs: baseMs })).toBe(true);
    // Immediate replay
    expect(verifyTotpCode(RFC6238_SECRET_BASE32, code, { timestampMs: baseMs })).toBe(false);
    // Replay while still inside ±1 step skew window
    expect(verifyTotpCode(RFC6238_SECRET_BASE32, code, { timestampMs: baseMs + 30_000 })).toBe(
      false,
    );

    // Different secret is tracked independently
    const otherCode = generateTotpCode(SECOND_SECRET_BASE32, baseMs);
    expect(verifyTotpCode(SECOND_SECRET_BASE32, otherCode, { timestampMs: baseMs })).toBe(true);

    // After clearing used steps, the code can be accepted again in tests
    clearUsedTotpSteps();
    expect(verifyTotpCode(RFC6238_SECRET_BASE32, code, { timestampMs: baseMs })).toBe(true);
  });

  it("rejects malformed codes and invalid secrets during verification", () => {
    const baseMs = 1_700_000_040_000;
    const valid = generateTotpCode(RFC6238_SECRET_BASE32, baseMs);

    expect(verifyTotpCode("", valid, { timestampMs: baseMs })).toBe(false);
    expect(verifyTotpCode("invalid!0189", valid, { timestampMs: baseMs })).toBe(false);
    expect(verifyTotpCode(RFC6238_SECRET_BASE32, "", { timestampMs: baseMs })).toBe(false);
    expect(verifyTotpCode(RFC6238_SECRET_BASE32, "12345", { timestampMs: baseMs })).toBe(false);
    expect(verifyTotpCode(RFC6238_SECRET_BASE32, "12345a", { timestampMs: baseMs })).toBe(false);
    expect(verifyTotpCode(RFC6238_SECRET_BASE32, "1234567", { timestampMs: baseMs })).toBe(false);
  });

  it("checks MISSION_CONTROL_TOTP_SECRET in isMfaRequired", () => {
    delete process.env.MISSION_CONTROL_TOTP_SECRET;
    expect(isMfaRequired()).toBe(false);

    process.env.MISSION_CONTROL_TOTP_SECRET = "   ";
    expect(isMfaRequired()).toBe(false);

    process.env.MISSION_CONTROL_TOTP_SECRET = RFC6238_SECRET_BASE32;
    expect(isMfaRequired()).toBe(true);
  });

  it("blocks cross-replica TOTP replay via shared-state-store in verifyTotpCodeAsync", async () => {
    const baseMs = 1_700_000_040_000;
    const code = generateTotpCode(RFC6238_SECRET_BASE32, baseMs);

    expect(await verifyTotpCodeAsync(RFC6238_SECRET_BASE32, code, { timestampMs: baseMs })).toBe(true);
    // Simulate a second replica whose in-memory usedTotpSteps map is empty,
    // while shared-state-store still holds the claimed replay key.
    clearUsedTotpSteps();
    expect(await verifyTotpCodeAsync(RFC6238_SECRET_BASE32, code, { timestampMs: baseMs })).toBe(false);
    // Subsequent local check is now hydrated and rejected immediately too.
    expect(await verifyTotpCodeAsync(RFC6238_SECRET_BASE32, code, { timestampMs: baseMs })).toBe(false);
    // Invalid code returns false cleanly.
    expect(await verifyTotpCodeAsync(RFC6238_SECRET_BASE32, "999999", { timestampMs: baseMs })).toBe(false);
  });
});

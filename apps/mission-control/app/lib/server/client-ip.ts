import { createHash } from "node:crypto";

const SAFE_IP_KEY_RE = /^[0-9a-fA-F.:]{1,64}$/;

export function isTrustProxyHeadersEnabled(): boolean {
  return process.env.MISSION_CONTROL_TRUST_PROXY_HEADERS?.trim().toLowerCase() === "true";
}

/**
 * Sanitize an extracted IP string before using it as a Redis or Map key segment.
 * Accepts standard IPv4/IPv6 characters up to 64 chars; hashes any malformed or
 * untrusted string to prevent Redis key injection or unbounded key lengths.
 */
export function sanitizeClientIpForKey(raw: string): string {
  const trimmed = raw.trim();
  if (!trimmed || trimmed === "direct" || trimmed === "unknown") {
    return trimmed || "direct";
  }
  if (SAFE_IP_KEY_RE.test(trimmed)) {
    return trimmed.toLowerCase();
  }
  const digest = createHash("sha256").update(trimmed, "utf8").digest("hex").slice(0, 24);
  return `h_${digest}`;
}

/**
 * Extract the client IP for rate limiting.
 *
 * `X-Forwarded-For` and `X-Real-IP` are ONLY trusted when
 * `MISSION_CONTROL_TRUST_PROXY_HEADERS=true`. When enabled, picks the
 * rightmost non-empty `X-Forwarded-For` hop (the immediate address appended by
 * the trusted reverse proxy, preventing leftmost client header spoofing).
 */
export function extractClientIp(request: Request): string {
  if (!isTrustProxyHeadersEnabled()) {
    return "direct";
  }
  const forwardedFor = request.headers.get("x-forwarded-for");
  if (forwardedFor) {
    const hops = forwardedFor
      .split(",")
      .map((part) => part.trim())
      .filter((part) => part.length > 0);
    if (hops.length > 0) {
      return sanitizeClientIpForKey(hops[hops.length - 1]);
    }
  }
  const realIp = request.headers.get("x-real-ip")?.trim();
  if (realIp) {
    return sanitizeClientIpForKey(realIp);
  }
  return "direct";
}

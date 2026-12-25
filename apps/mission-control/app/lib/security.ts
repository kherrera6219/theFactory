const LOCAL_HOSTS = new Set(["localhost", "127.0.0.1"]);

export function clampNumber(value: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, value));
}

export function safeJsonParse<T>(raw: string, fallback: T): T {
  try {
    return JSON.parse(raw) as T;
  } catch {
    return fallback;
  }
}

export function isAllowedLocalApiBase(urlText: string): boolean {
  try {
    const parsed = new URL(urlText);
    return (
      (parsed.protocol === "http:" || parsed.protocol === "https:") &&
      LOCAL_HOSTS.has(parsed.hostname)
    );
  } catch {
    return false;
  }
}

export function stripControlChars(raw: string): string {
  let out = "";
  for (let i = 0; i < raw.length; i += 1) {
    const code = raw.charCodeAt(i);
    if ((code >= 0x00 && code <= 0x08) || (code >= 0x0b && code <= 0x1f) || code === 0x7f) {
      continue;
    }
    out += raw[i];
  }
  return out;
}

export function sanitizeUserText(raw: string): string {
  return stripControlChars(raw).trim();
}

export function sanitizeErrorForDisplay(raw: string | undefined, fallback: string): string {
  const cleaned = sanitizeUserText(raw ?? "");
  if (!cleaned) {
    return fallback;
  }
  const redacted = cleaned
    .replace(/\b[A-Za-z]:\\[^\s"'`]+/g, "[path]")
    .replace(/\/(?:Users|home|app|var|etc|tmp|opt)\/[^\s"'`]+/g, "[path]")
    .replace(/https?:\/\/[^\s"'`]+/gi, "[url]")
    .slice(0, 240);
  return redacted || fallback;
}

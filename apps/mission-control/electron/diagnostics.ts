// A8 + A9 — Crash handling and offline diagnostics (Local-First Error Handling
// Standard §17, §18). Everything here is fully offline and secret-free: nothing is
// ever uploaded, and environment values / document contents are never written.

import { app, dialog } from "electron";
import { mkdirSync, writeFileSync, readFileSync, existsSync, renameSync } from "fs";
import path from "path";

import { readPersistedRuntimeConfigFile } from "./factory-stack";
import type { RuntimeProbeState } from "./runtime-provider";

export const DIAGNOSTIC_BUNDLE_MAX_BYTES = 50 * 1024 * 1024;
export const DIAGNOSTIC_RETENTION_DAYS = 14;

const BEARER_TOKEN_RE = /\bBearer[ \t]+[A-Za-z0-9._~+/=-]+/gi;
const BASIC_AUTH_RE = /\bBasic[ \t]+([A-Za-z0-9+/=_-]{4,})/gi;
const API_KEY_TOKEN_RE =
  /(?<![A-Za-z0-9])(?:sk-[A-Za-z0-9_-]{8,}|gh[pousr]_[A-Za-z0-9]{8,}|github_pat_[A-Za-z0-9_]{8,}|(?:AKIA|ASIA)[0-9A-Z]{16}(?![0-9A-Z])|AIza[0-9A-Za-z_-]{20,}|xox[bpars]-[A-Za-z0-9-]+)/g;
const STANDALONE_JWT_RE =
  /(?<![A-Za-z0-9_-])eyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}(?![A-Za-z0-9_-])/g;
const WINDOWS_SID_RE = /(?<![A-Za-z0-9])S-1-5-[0-9-]+/g;
const WINDOWS_USER_DIR_JSON_RE = /[A-Za-z]:\\\\Users\\\\[^\\/:*?"<>|\r\n]+/gi;
const WINDOWS_USER_DIR_RE = /[A-Za-z]:[\\/]Users[\\/][^\\/:*?"<>|\r\n]+/gi;
const UNC_USER_DIR_JSON_RE = /\\\\\\\\[^\\/:*?"<>|\r\n]+\\\\[A-Za-z]\$\\\\Users\\\\[^\\/:*?"<>|\r\n]+/gi;
const UNC_USER_DIR_RE = /\\\\[^\\/:*?"<>|\r\n]+\\[A-Za-z]\$\\Users\\[^\\/:*?"<>|\r\n]+/gi;
const POSIX_HOME_DIR_RE = /(?<![A-Za-z0-9_:.])\/home\/[^\\/:*?"<>|\r\n\s]+/g;

const MAX_REDACTION_DEPTH = 12;

function isPrivateKeyLabel(label: string): boolean {
  if (!label.endsWith("PRIVATE KEY") && label !== "PGP PRIVATE KEY BLOCK") return false;
  for (let i = 0; i < label.length; i += 1) {
    const code = label.charCodeAt(i);
    const isUpper = code >= 65 && code <= 90;
    const isDigit = code >= 48 && code <= 57;
    if (!isUpper && !isDigit && code !== 32) return false;
  }
  return true;
}

/** Linear-time PEM private key redactor that fails closed on unterminated blocks. */
function redactPemBlocks(input: string): string {
  const beginMarker = "-----BEGIN ";
  const endMarker = "-----END ";
  const first = input.indexOf(beginMarker);
  if (first === -1) return input;

  let out = "";
  let cursor = 0;
  let start = first;
  while (start !== -1) {
    const labelStart = start + beginMarker.length;
    const headerEnd = input.indexOf("-----", labelStart);
    if (headerEnd === -1) {
      break;
    }
    const label = input.slice(labelStart, headerEnd);
    if (!isPrivateKeyLabel(label)) {
      const nextPos = labelStart;
      out += input.slice(cursor, nextPos);
      cursor = nextPos;
      start = input.indexOf(beginMarker, cursor);
      continue;
    }

    out += input.slice(cursor, start);
    out += "[REDACTED_PRIVATE_KEY]";

    const afterBegin = headerEnd + 5;
    const endPos = input.indexOf(endMarker, afterBegin);
    if (endPos === -1) {
      // Unterminated private key block: redact to EOF (fail closed).
      return out;
    }
    const endClose = input.indexOf("-----", endPos + endMarker.length);
    if (endClose === -1) {
      return out;
    }
    cursor = endClose + 5;
    start = input.indexOf(beginMarker, cursor);
  }
  out += input.slice(cursor);
  return out;
}

function isUrlDelimiter(code: number): boolean {
  return (
    code <= 32 ||
    code === 34 || // "
    code === 39 || // '
    code === 60 || // <
    code === 62 || // >
    code === 41 || // )
    code === 93 || // ]
    code === 125 // }
  );
}

function isSchemeChar(code: number): boolean {
  return (
    (code >= 65 && code <= 90) ||
    (code >= 97 && code <= 122) ||
    (code >= 48 && code <= 57) ||
    code === 43 || // +
    code === 45 || // -
    code === 46 // .
  );
}

function isAsciiAlpha(code: number): boolean {
  return (code >= 65 && code <= 90) || (code >= 97 && code <= 122);
}

function isAsciiAlnum(code: number): boolean {
  return isAsciiAlpha(code) || (code >= 48 && code <= 57);
}

function isRelPathChar(code: number): boolean {
  return (
    isAsciiAlnum(code) ||
    code === 46 || // .
    code === 95 || // _
    code === 126 || // ~
    code === 58 || // :
    code === 47 || // /
    code === 64 || // @
    code === 33 || // !
    code === 36 || // $
    code === 38 || // &
    code === 39 || // '
    code === 40 || // (
    code === 41 || // )
    code === 42 || // *
    code === 43 || // +
    code === 44 || // ,
    code === 59 || // ;
    code === 61 || // =
    code === 45 // -
  );
}

function adjustUrlEndForEscapedQuote(s: string, start: number, end: number): number {
  if (end < s.length && s.charCodeAt(end) === 34) {
    let bs = 0;
    let idx = end - 1;
    while (idx >= start && s.charCodeAt(idx) === 92) {
      bs += 1;
      idx -= 1;
    }
    if (bs % 2 === 1) {
      return end - 1;
    }
  }
  return end;
}

function findNextSchemeSep(s: string, fromIndex: number): { index: number; length: number } | null {
  const plainIdx = s.indexOf("://", fromIndex);
  const escapedIdx = s.indexOf(":\\/\\/", fromIndex);
  if (plainIdx === -1 && escapedIdx === -1) return null;
  if (plainIdx !== -1 && (escapedIdx === -1 || plainIdx <= escapedIdx)) {
    return { index: plainIdx, length: 3 };
  }
  return { index: escapedIdx, length: 5 };
}

/** Linear-time URL userinfo and query-string redactor (no ReDoS backtracking). */
function redactUrls(input: string): string {
  // Pass 1: full scheme:// and JSON-escaped scheme:\/\/ URLs (userinfo + query string).
  let s = input;
  let sep = findNextSchemeSep(s, 0);
  if (sep !== null) {
    let out = "";
    let cursor = 0;
    while (sep !== null) {
      const sepIdx = sep.index;
      const sepLen = sep.length;
      let schemeStart = sepIdx;
      while (schemeStart > cursor && isSchemeChar(s.charCodeAt(schemeStart - 1))) {
        schemeStart -= 1;
      }
      if (schemeStart === sepIdx || !isAsciiAlpha(s.charCodeAt(schemeStart))) {
        sep = findNextSchemeSep(s, sepIdx + sepLen);
        continue;
      }

      const bodyStart = sepIdx + sepLen;
      let urlEnd = bodyStart;
      while (urlEnd < s.length && !isUrlDelimiter(s.charCodeAt(urlEnd))) {
        urlEnd += 1;
      }
      urlEnd = adjustUrlEndForEscapedQuote(s, bodyStart, urlEnd);

      // Compute authority boundary (before first '/', '\/', '?', or '#').
      let authEnd = bodyStart;
      while (authEnd < urlEnd) {
        const ch = s.charCodeAt(authEnd);
        if (ch === 47 || ch === 63 || ch === 35) break;
        if (ch === 92 && authEnd + 1 < urlEnd && s.charCodeAt(authEnd + 1) === 47) break;
        authEnd += 1;
      }

      const authority = s.slice(bodyStart, authEnd);
      const atPos = authority.lastIndexOf("@");
      const newAuthority =
        atPos !== -1 ? `[REDACTED_CREDENTIALS]@${authority.slice(atPos + 1)}` : authority;

      const rest = s.slice(authEnd, urlEnd);
      const qPos = rest.indexOf("?");
      let newRest = rest;
      if (qPos !== -1) {
        const hashPos = rest.indexOf("#", qPos + 1);
        const queryPart = hashPos === -1 ? rest.slice(qPos + 1) : rest.slice(qPos + 1, hashPos);
        const fragment = hashPos === -1 ? "" : rest.slice(hashPos);
        if (queryPart !== "<redacted>") {
          newRest = `${rest.slice(0, qPos)}?<redacted>${fragment}`;
        }
      }

      out += s.slice(cursor, bodyStart);
      out += newAuthority;
      out += newRest;
      cursor = urlEnd;
      sep = findNextSchemeSep(s, cursor);
    }
    out += s.slice(cursor);
    s = out;
  }

  // Pass 2: relative paths containing '?' (with or without leading '/', including JSON-escaped '\/').
  let qIdx = s.indexOf("?");
  if (qIdx === -1) return s;

  let out = "";
  let cursor = 0;
  let scanFloor = 0;
  while (qIdx !== -1) {
    let scan = qIdx;
    let seenSlash = false;
    while (scan > scanFloor) {
      const prevCode = s.charCodeAt(scan - 1);
      const isEscapedSlash =
        prevCode === 92 && scan < s.length && s.charCodeAt(scan) === 47;
      if (!isRelPathChar(prevCode) && !isEscapedSlash) break;
      if (prevCode === 61 && seenSlash) break; // stop at key=path boundary
      scan -= 1;
      if (prevCode === 47) {
        seenSlash = true;
      }
    }

    if (!seenSlash || scan === qIdx) {
      scanFloor = qIdx + 1;
      qIdx = s.indexOf("?", qIdx + 1);
      continue;
    }

    let queryEnd = qIdx + 1;
    while (queryEnd < s.length) {
      const ch = s.charCodeAt(queryEnd);
      if (isUrlDelimiter(ch) || ch === 35) break;
      queryEnd += 1;
    }
    queryEnd = adjustUrlEndForEscapedQuote(s, qIdx + 1, queryEnd);

    const queryPart = s.slice(qIdx + 1, queryEnd);
    if (queryPart.length === 0 || queryPart === "<redacted>") {
      scanFloor = queryEnd;
      qIdx = s.indexOf("?", queryEnd);
      continue;
    }

    out += s.slice(cursor, qIdx + 1);
    out += "<redacted>";
    cursor = queryEnd;
    scanFloor = queryEnd;
    qIdx = s.indexOf("?", cursor);
  }
  out += s.slice(cursor);
  return out;
}

function isEmailWordChar(code: number): boolean {
  return (
    isAsciiAlnum(code) ||
    code === 46 || // .
    code === 95 || // _
    code === 37 || // %
    code === 43 || // +
    code === 45 || // -
    code === 64 // @
  );
}

function looksLikeEmail(token: string): boolean {
  const at = token.indexOf("@");
  if (at <= 0 || at !== token.lastIndexOf("@")) return false;
  const domain = token.slice(at + 1);
  if (domain.length === 0 || domain.startsWith(".") || domain.endsWith(".")) return false;
  const dot = domain.lastIndexOf(".");
  if (dot <= 0) return false;
  const tld = domain.slice(dot + 1);
  if (tld.length < 2) return false;
  for (let i = 0; i < tld.length; i += 1) {
    if (!isAsciiAlpha(tld.charCodeAt(i))) return false;
  }
  return true;
}

/** Linear-time email redactor (no ReDoS backtracking). */
function redactEmails(input: string): string {
  if (!input.includes("@")) return input;
  let out = "";
  let i = 0;
  while (i < input.length) {
    if (!isEmailWordChar(input.charCodeAt(i))) {
      out += input[i];
      i += 1;
      continue;
    }
    let end = i;
    while (end < input.length && isEmailWordChar(input.charCodeAt(end))) {
      end += 1;
    }
    let coreEnd = end;
    while (coreEnd > i && input.charCodeAt(coreEnd - 1) === 46) {
      coreEnd -= 1;
    }
    const candidate = input.slice(i, coreEnd);
    if (looksLikeEmail(candidate)) {
      out += "[REDACTED_EMAIL]";
      out += input.slice(coreEnd, end);
    } else {
      out += input.slice(i, end);
    }
    i = end;
  }
  return out;
}

function redactBasicAuth(input: string): string {
  return input.replace(BASIC_AUTH_RE, (fullMatch, token: string, offset: number) => {
    const prefixStart = Math.max(0, offset - 32);
    const prefix = input.slice(prefixStart, offset);
    const afterAuthHeader = /authorization["']?\s*[:=]\s*$/i.test(prefix);
    if (afterAuthHeader) {
      return "Basic [REDACTED_TOKEN]";
    }
    if (token.length >= 8) {
      let hasBase64Signal = false;
      for (let i = 0; i < token.length; i += 1) {
        const c = token.charCodeAt(i);
        const prev = i > 0 ? token.charCodeAt(i - 1) : 0;
        if (
          (c >= 48 && c <= 57) ||
          c === 43 ||
          c === 47 ||
          c === 61 ||
          (c >= 65 && c <= 90 && prev >= 97 && prev <= 122) ||
          (c >= 65 && c <= 90 && prev >= 65 && prev <= 90)
        ) {
          hasBase64Signal = true;
          break;
        }
      }
      if (hasBase64Signal) {
        return "Basic [REDACTED_TOKEN]";
      }
    }
    return fullMatch;
  });
}

export function redactDiagnosticText(input: string): string {
  if (!input) return "";
  let s = redactPemBlocks(input);
  s = s.replace(BEARER_TOKEN_RE, "Bearer [REDACTED_TOKEN]");
  s = redactBasicAuth(s);
  s = s.replace(STANDALONE_JWT_RE, "[REDACTED_TOKEN]");
  s = s.replace(API_KEY_TOKEN_RE, "[REDACTED_TOKEN]");
  s = s.replace(WINDOWS_SID_RE, "[REDACTED_SID]");
  // Redact URLs before user-dir placeholders so `file:///C:/Users/alice?token=secret`
  // keeps its query string redacted (angle brackets in `<USER_DIR>` are URL delimiters).
  s = redactUrls(s);
  s = s.replace(UNC_USER_DIR_JSON_RE, "<USER_DIR>");
  s = s.replace(UNC_USER_DIR_RE, "<USER_DIR>");
  s = s.replace(WINDOWS_USER_DIR_JSON_RE, "<USER_DIR>");
  s = s.replace(WINDOWS_USER_DIR_RE, "<USER_DIR>");
  s = s.replace(POSIX_HOME_DIR_RE, "<USER_DIR>");
  s = redactEmails(s);
  return s;
}

export function redactDiagnosticPayload(value: unknown, maxDepth = MAX_REDACTION_DEPTH): unknown {
  const seen = new WeakSet<object>();

  function visit(current: unknown, depth: number): unknown {
    if (typeof current === "string") {
      return redactDiagnosticText(current);
    }
    if (
      current === null ||
      current === undefined ||
      typeof current === "number" ||
      typeof current === "boolean"
    ) {
      return current;
    }
    if (typeof current === "bigint") {
      return String(current);
    }
    if (typeof current !== "object") {
      return redactDiagnosticText(String(current));
    }
    if (current instanceof Date) {
      return Number.isNaN(current.getTime()) ? "Invalid Date" : current.toISOString();
    }
    if (current instanceof URL) {
      return redactDiagnosticText(current.toString());
    }
    if (current instanceof RegExp) {
      return redactDiagnosticText(current.toString());
    }
    if (Buffer.isBuffer(current)) {
      return `[BUFFER:${current.byteLength} bytes]`;
    }
    if (depth >= maxDepth) {
      return "[REDACTED_DEPTH_LIMIT]";
    }
    if (seen.has(current)) {
      return "[CIRCULAR]";
    }
    seen.add(current);
    try {
      if (current instanceof Error) {
        const errOut: Record<string, unknown> = {
          name: redactDiagnosticText(current.name),
          message: redactDiagnosticText(current.message),
          stack: redactDiagnosticText(current.stack ?? "")
            .split("\n")
            .slice(0, 40),
        };
        const maybeCode = (current as Error & { code?: unknown }).code;
        if (maybeCode !== undefined) {
          errOut.code = visit(maybeCode, depth + 1);
        }
        if ("cause" in current && current.cause !== undefined) {
          errOut.cause = visit(current.cause, depth + 1);
        }
        return errOut;
      }

      if (current instanceof Set) {
        return Array.from(current, (item) => visit(item, depth + 1));
      }

      if (current instanceof Map) {
        return Array.from(current.entries(), ([k, v]) => [visit(k, depth + 1), visit(v, depth + 1)]);
      }

      if (Array.isArray(current)) {
        return current.map((item) => visit(item, depth + 1));
      }

      const out: Record<string, unknown> = {};
      for (const [key, entry] of Object.entries(current as Record<string, unknown>)) {
        const safeKey = redactDiagnosticText(key);
        const safeVal = visit(entry, depth + 1);
        Object.defineProperty(out, safeKey, {
          value: safeVal,
          enumerable: true,
          configurable: true,
          writable: true,
        });
      }
      return out;
    } finally {
      seen.delete(current);
    }
  }

  return visit(value, 0);
}

// %LOCALAPPDATA%\theFactory\Diagnostics on Windows (app.getPath("userData")
// resolves under %APPDATA%/%LOCALAPPDATA% per Electron platform conventions).
function diagnosticsDir(): string {
  const dir = path.join(app.getPath("userData"), "Diagnostics");
  mkdirSync(dir, { recursive: true });
  return dir;
}

// Redact anything that looks like a secret. We never log raw env values; we only
// record the *names* of secret-bearing variables so a report is reproducible
// without leaking the values themselves.
function sanitizedEnvNames(): string[] {
  const SECRET_HINT = /(KEY|SECRET|PASSWORD|TOKEN|CREDENTIAL|PRIVATE)/i;
  return Object.keys(process.env)
    .filter((name) => SECRET_HINT.test(name))
    .sort();
}

function baseDiagnostics(): Record<string, unknown> {
  const userData = app.getPath("userData");
  const runtimeCfg = readPersistedRuntimeConfigFile(path.join(userData, "runtime-config.json"));
  return {
    generated_at: new Date().toISOString(),
    app_version: app.getVersion(),
    electron_version: process.versions.electron,
    chrome_version: process.versions.chrome,
    node_version: process.versions.node,
    platform: process.platform,
    arch: process.arch,
    runtime_backend: runtimeCfg.runtimeKind,
    topology_profile: runtimeCfg.topologyProfile,
    // Names only — never values.
    redacted_secret_env_names: sanitizedEnvNames(),
    uploads_disabled: true,
  };
}

export function classifyRuntimeFailure(state: RuntimeProbeState, rawOutput = ""): {
  category: string;
  recoverable: boolean;
} {
  const lower = rawOutput.toLowerCase();
  if (lower.includes("no space left") || lower.includes("disk full")) {
    return { category: "disk_exhaustion", recoverable: true };
  }
  if (lower.includes("port is already allocated") || lower.includes("address already in use")) {
    return { category: "port_conflict", recoverable: true };
  }
  if (lower.includes("manifest unknown") || lower.includes("digest mismatch")) {
    return { category: "image_mismatch", recoverable: true };
  }
  const byState: Record<RuntimeProbeState, { category: string; recoverable: boolean }> = {
    ready: { category: "none", recoverable: true },
    "daemon-stopped": { category: "daemon_failure", recoverable: true },
    "cli-missing": { category: "missing_docker_cli", recoverable: true },
    "wsl-missing": { category: "missing_wsl", recoverable: true },
    "virtualization-disabled": { category: "virtualization_disabled", recoverable: false },
    "policy-denied": { category: "policy_denial", recoverable: false },
    "distro-missing": { category: "unprovisioned_engine", recoverable: true },
    "distro-ownership-mismatch": { category: "ownership_conflict", recoverable: false },
    "port-conflict": { category: "port_conflict", recoverable: true },
    "disk-exhausted": { category: "disk_exhaustion", recoverable: true },
  };
  return byState[state] ?? { category: "unhealthy_services", recoverable: true };
}

function atomicWriteJson(filePath: string, obj: unknown): void {
  const tmp = `${filePath}.tmp`;
  writeFileSync(tmp, JSON.stringify(obj, null, 2) + "\n", { encoding: "utf-8" });
  // fs.renameSync is atomic on the same volume (POSIX + NTFS).
  renameSync(tmp, filePath);
}

/**
 * A8 — Write a sanitized crash report locally and offer a safe restart.
 * Never includes secrets, env values, or document contents; never uploads.
 */
function writeCrashReport(kind: string, error: unknown): string {
  const dir = diagnosticsDir();
  const reportPath = path.join(dir, "crash-report.json");
  const err = error instanceof Error ? error : new Error(String(error));
  const report = {
    ...baseDiagnostics(),
    crash_kind: kind,
    error_name: redactDiagnosticText(err.name),
    error_message: redactDiagnosticText(err.message),
    // Stack frames can contain file paths; scrub user dirs, secrets, SIDs, and emails.
    stack: redactDiagnosticText(err.stack ?? "")
      .split("\n")
      .slice(0, 40),
  };
  try {
    atomicWriteJson(reportPath, report);
  } catch {
    // Best-effort — a crash handler must never throw.
  }
  return reportPath;
}

/**
 * Record a sanitized renderer/child-process incident locally without throwing.
 * Never includes secrets, env values, or document contents; never uploads.
 */
export function recordProcessIncident(kind: string, details: Record<string, unknown>): string {
  try {
    const dir = diagnosticsDir();
    const reportPath = path.join(dir, "crash-report.json");
    const sanitizedDetails = redactDiagnosticPayload(details) as Record<string, unknown>;
    const report = {
      ...baseDiagnostics(),
      crash_kind: kind,
      ...sanitizedDetails,
    };
    atomicWriteJson(reportPath, report);
    return reportPath;
  } catch {
    // Best-effort — incident recording must never throw.
    return "";
  }
}

/**
 * A8 — Install application-boundary handlers for uncaught exceptions and unhandled
 * promise rejections. Saves a local crash report and offers the user a safe restart.
 */
export function installCrashHandlers(): void {
  const handle = (kind: string) => (error: unknown) => {
    const reportPath = writeCrashReport(kind, error);
    try {
      const choice = dialog.showMessageBoxSync({
        type: "error",
        title: "theFactory encountered a problem",
        message: "Something went wrong and the application needs attention.",
        detail:
          `A diagnostic report was saved locally (no data was uploaded):\n${reportPath}\n\n` +
          "You can restart the application or quit.",
        buttons: ["Restart", "Quit"],
        defaultId: 0,
        cancelId: 1,
      });
      if (choice === 0) {
        app.relaunch();
      }
    } catch {
      // If the dialog itself fails, fall through to quit.
    } finally {
      app.exit(1);
    }
  };

  process.on("uncaughtException", handle("uncaughtException"));
  process.on("unhandledRejection", handle("unhandledRejection"));
}

/**
 * A9 — Generate the offline diagnostics bundle: the standard artifacts under the
 * local Diagnostics folder. Returns the folder path. Fully offline, secret-free.
 */
export function generateDiagnostics(): string {
  const dir = diagnosticsDir();

  atomicWriteJson(path.join(dir, "diagnostics.json"), baseDiagnostics());

  // integrity-report.json — placeholder structure the backend can populate later.
  atomicWriteJson(path.join(dir, "integrity-report.json"), {
    generated_at: new Date().toISOString(),
    checks: [],
    note: "Integrity checks are recorded by the orchestrator audit pipeline.",
  });

  // Ensure the expected log files exist (empty if the app hasn't written them yet)
  // so the bundle always contains the standard set named by §18.
  for (const name of ["application.log", "security.log", "audit.log"]) {
    const p = path.join(dir, name);
    if (!existsSync(p)) {
      writeFileSync(p, "", { encoding: "utf-8" });
    }
  }

  // crash-report.json is written on demand by the crash handler; reference it.
  const crashPath = path.join(dir, "crash-report.json");
  if (!existsSync(crashPath)) {
    atomicWriteJson(crashPath, { generated_at: new Date().toISOString(), crashes: "none" });
  } else {
    // touch-read to confirm readability; ignore content.
    try {
      readFileSync(crashPath, "utf-8");
    } catch {
      /* ignore */
    }
  }

  return dir;
}


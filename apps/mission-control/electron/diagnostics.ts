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

const PEM_PRIVATE_KEY_RE =
  /-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----/g;
const BEARER_TOKEN_RE = /\bBearer\s+[^\s]+/gi;
const API_KEY_TOKEN_RE =
  /\b(?:sk-[A-Za-z0-9_-]{8,}|ghp_[A-Za-z0-9]{8,}|github_pat_[A-Za-z0-9_]{8,}|AKIA[0-9A-Z]{16}|xox[bp]-[A-Za-z0-9-]+)\b/g;
const WINDOWS_SID_RE = /\bS-1-5-[0-9-]+\b/g;
const WINDOWS_USER_DIR_RE = /[A-Za-z]:\\Users\\[^\\/:*?"<>|\r\n]+/gi;
const EMAIL_RE = /\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b/g;
const URL_QUERY_RE =
  /(https?:\/\/[^\s?#]+|(?<![\\A-Za-z0-9])\/[A-Za-z0-9._~:/@!$&'()*+,;=-]+)\?(?!<redacted>)[^\s#"'>)]+/gi;

const MAX_REDACTION_DEPTH = 12;

export function redactDiagnosticText(input: string): string {
  if (!input) return "";
  return input
    .replace(PEM_PRIVATE_KEY_RE, "[REDACTED_PRIVATE_KEY]")
    .replace(BEARER_TOKEN_RE, "Bearer [REDACTED_TOKEN]")
    .replace(API_KEY_TOKEN_RE, "[REDACTED_TOKEN]")
    .replace(WINDOWS_SID_RE, "[REDACTED_SID]")
    .replace(WINDOWS_USER_DIR_RE, "<USER_DIR>")
    .replace(EMAIL_RE, "[REDACTED_EMAIL]")
    .replace(URL_QUERY_RE, "$1?<redacted>");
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
    if (depth >= maxDepth) {
      return "[REDACTED_DEPTH_LIMIT]";
    }
    if (seen.has(current)) {
      return "[CIRCULAR]";
    }
    seen.add(current);

    if (current instanceof Error) {
      return {
        name: redactDiagnosticText(current.name),
        message: redactDiagnosticText(current.message),
        stack: redactDiagnosticText(current.stack ?? "")
          .split("\n")
          .slice(0, 40),
      };
    }

    if (Array.isArray(current)) {
      return current.map((item) => visit(item, depth + 1));
    }

    const out: Record<string, unknown> = {};
    for (const [key, entry] of Object.entries(current as Record<string, unknown>)) {
      out[key] = visit(entry, depth + 1);
    }
    return out;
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


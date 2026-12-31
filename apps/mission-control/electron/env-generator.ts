import { randomBytes } from "crypto";
import fs from "fs";

// Generates a working .env for the bundled installer stack from the
// checked-in .env.example template (bundled as an extraResource -- see
// package.json "build.extraResources"). Every CHANGE_ME_* placeholder is
// replaced with a freshly generated random value; secrets that must be
// identical everywhere they appear (e.g. the Postgres password embedded in
// three different connection strings) share one generated value via the
// secretFamily key below, while secrets that happen to share the same
// placeholder *text* in the template but are semantically independent
// (INTERNAL_SERVICE_API_KEY vs MCP_API_KEY) get distinct values.
//
// LLM provider keys (GEMINI_API_KEY / OPENAI_API_KEY / ANTHROPIC_API_KEY) are
// intentionally left blank here -- the first-run setup wizard fills in
// whichever the operator provides before the generated .env is written.

function randomHex(bytes: number): string {
  return randomBytes(bytes).toString("hex");
}

/**
 * Every generated secret is 32 bytes (64 hex chars) -- what the template asks
 * for (`openssl rand -hex 32`) and exactly what Mission Control's vault
 * requires of MISSION_CONTROL_ADMIN_KEY, its AES-256 key. 24-byte values made
 * the vault refuse to encrypt, so saved provider keys never persisted.
 */
const SECRET_BYTES = 32;

// Maps an env var name to a secretFamily id. Vars sharing a family get the
// exact same generated value (required for connection strings that embed a
// password also set as its own separate var); vars with a unique family id
// (even ones sharing template placeholder text) get an independent value.
const SECRET_FAMILY_BY_VAR: Record<string, string> = {
  REDIS_URL: "redis_password",
  REDIS_PASSWORD: "redis_password",
  QDRANT_API_KEY: "qdrant_api_key",
  DEPENDENCY_PROVISIONER_API_KEY: "dependency_provisioner_api_key",
  SANDBOX_RUNNER_API_KEY: "sandbox_runner_api_key",
  NEO4J_PASSWORD: "neo4j_password",
  POSTGRES_URL: "postgres_password",
  POSTGRES_PASSWORD: "postgres_password",
  MIGRATION_POSTGRES_URL: "postgres_password",
  LANGGRAPH_CHECKPOINTER_POSTGRES_URL: "postgres_password",
  GRAFANA_ADMIN_PASSWORD: "grafana_admin_password",
  MISSION_CONTROL_ADMIN_KEY: "mission_control_admin_key",
  MISSION_CONTROL_SESSION_SECRET: "mission_control_session_secret",
  VAULT_ADMIN_KEY: "vault_admin_key",
  ORCHESTRATOR_ADMIN_API_KEY: "orchestrator_admin_api_key",
  ORCHESTRATOR_READONLY_API_KEY: "orchestrator_readonly_api_key",
  // The gateway's accepted-key list and Mission Control's fallback caller
  // key (INTERNAL_SERVICE_API_KEY, used when no OPERATOR-API-KEY vault slot
  // is set yet) must be the SAME value, or a fresh install can't
  // authenticate its own first request.
  ORCHESTRATOR_API_KEYS: "operator_key",
  INTERNAL_SERVICE_API_KEY: "operator_key",
  POD_A_SERVICE_API_KEY: "pod_a_service_api_key",
  POD_B_SERVICE_API_KEY: "pod_b_service_api_key",
  POD_C_SERVICE_API_KEY: "pod_c_service_api_key",
  POD_D_SERVICE_API_KEY: "pod_d_service_api_key",
  AUDIT_SERVICE_API_KEY: "audit_service_api_key",
  MCP_API_KEY: "mcp_api_key",
  APPROVAL_HMAC_SECRET: "approval_hmac_secret",
  RATE_LIMIT_HMAC_KEY: "rate_limit_hmac_key",
};

export type LlmProviderKeys = {
  gemini?: string;
  openai?: string;
  anthropic?: string;
};

function assertSafeEnvValue(name: string, value: string): string {
  if (/[\r\n\0]/.test(value)) {
    throw new Error(`refusing to write env entry ${name}: contains disallowed control character`);
  }
  return value;
}

/** Reads the bundled .env.example, substitutes every CHANGE_ME_* placeholder
 * with a generated (or, for LLM keys, operator-supplied) value, and writes
 * the result to outputEnvPath. Desktop startup adds private TLS
 * mount paths to the user environment with upsertEnvValues. */
export function generateEnvFile(options: {
  templatePath: string;
  outputEnvPath: string;
  llmKeys: LlmProviderKeys;
}): void {
  for (const [field, value] of [
    ["GEMINI_API_KEY", options.llmKeys.gemini],
    ["OPENAI_API_KEY", options.llmKeys.openai],
    ["ANTHROPIC_API_KEY", options.llmKeys.anthropic],
  ] as const) {
    if (value !== undefined) {
      assertSafeEnvValue(field, value);
    }
  }
  const template = fs.readFileSync(options.templatePath, "utf-8");
  const secretValues = new Map<string, string>();

  const lines = template.split("\n").map((line) => {
    const eqIndex = line.indexOf("=");
    if (eqIndex === -1 || line.trim().startsWith("#")) {
      return line;
    }
    const key = line.slice(0, eqIndex).trim();

    if (line.includes("CHANGE_ME")) {
      const family = SECRET_FAMILY_BY_VAR[key];
      if (!family) {
        // Unrecognized CHANGE_ME var -- generate a unique value keyed by
        // the var name itself rather than silently leaving a placeholder.
        const value = secretValues.get(key) ?? randomHex(SECRET_BYTES);
        secretValues.set(key, value);
        // Bounded to letters/digits/underscore/plus so this stops at the
      // placeholder token itself instead of greedily consuming the rest of
      // a connection-string line (e.g. REDIS_URL's trailing @redis:6380/0).
      return line.replace(/CHANGE_ME[A-Za-z0-9_+]*/, value);
      }
      let value = secretValues.get(family);
      if (!value) {
        value = randomHex(SECRET_BYTES);
        secretValues.set(family, value);
      }
      // Bounded to letters/digits/underscore/plus so this stops at the
      // placeholder token itself instead of greedily consuming the rest of
      // a connection-string line (e.g. REDIS_URL's trailing @redis:6380/0).
      return line.replace(/CHANGE_ME[A-Za-z0-9_+]*/, value);
    }

    if (key === "GEMINI_API_KEY" && options.llmKeys.gemini) {
      return `GEMINI_API_KEY=${assertSafeEnvValue("GEMINI_API_KEY", options.llmKeys.gemini)}`;
    }
    if (key === "OPENAI_API_KEY" && options.llmKeys.openai) {
      return `OPENAI_API_KEY=${assertSafeEnvValue("OPENAI_API_KEY", options.llmKeys.openai)}`;
    }
    if (key === "ANTHROPIC_API_KEY" && options.llmKeys.anthropic) {
      return `ANTHROPIC_API_KEY=${assertSafeEnvValue("ANTHROPIC_API_KEY", options.llmKeys.anthropic)}`;
    }
    if (key === "LLM_PROVIDER") {
      const provider = options.llmKeys.gemini
        ? "gemini"
        : options.llmKeys.openai
          ? "openai"
          : options.llmKeys.anthropic
            ? "anthropic"
            : "gemini";
      return `LLM_PROVIDER=${provider}`;
    }

    return line;
  });

  fs.writeFileSync(options.outputEnvPath, lines.join("\n"), { mode: 0o600 });
}

/**
 * Sets KEY=value lines in an existing .env, replacing a key where it appears
 * and appending it where it does not. Every other line -- including the
 * generated secrets -- is left byte-for-byte alone.
 *
 * Used on every start for values that must track the installed app rather
 * than the moment of first install: the image tag (an upgraded app must run
 * the images released with it) and host paths. Values must be single-line;
 * anything else is refused rather than written into a file compose parses.
 */
export function upsertEnvValues(envPath: string, values: Record<string, string>): void {
  for (const [key, value] of Object.entries(values)) {
    if (!/^[A-Z][A-Z0-9_]*$/.test(key) || /[\r\n\0]/.test(value)) {
      throw new Error(`refusing to write env entry ${key}`);
    }
  }
  const original = fs.existsSync(envPath) ? fs.readFileSync(envPath, "utf-8") : "";
  const newline = original.includes("\r\n") ? "\r\n" : "\n";
  const pending = new Map(Object.entries(values));
  const lines = original.length ? original.split(/\r?\n/) : [];
  const updated = lines.map((line) => {
    const eq = line.indexOf("=");
    if (eq === -1 || line.trimStart().startsWith("#")) return line;
    const key = line.slice(0, eq).trim();
    if (!pending.has(key)) return line;
    const value = pending.get(key) as string;
    pending.delete(key);
    return `${key}=${value}`;
  });
  while (updated.length && updated[updated.length - 1] === "") updated.pop();
  for (const [key, value] of pending) updated.push(`${key}=${value}`);
  fs.writeFileSync(envPath, updated.join(newline) + newline, { mode: 0o600 });
}

/** Secret keys that must be non-empty on existing installs after upgrades. */
export const BACKFILL_SECRET_KEYS = [
  "QDRANT_API_KEY",
  "DEPENDENCY_PROVISIONER_API_KEY",
  "SANDBOX_RUNNER_API_KEY",
] as const;

/**
 * Generates and persists missing or blank required secret keys in an existing
 * .env file without ever overwriting an existing non-empty value.
 *
 * Used at startup so upgraded installs that predate QDRANT_API_KEY (blank
 * triggers Qdrant v1.12 401 auth errors) or DEPENDENCY_PROVISIONER_API_KEY
 * (missing triggers HTTP 503 on /internal/provision) self-heal cleanly.
 */
export function backfillMissingEnvSecrets(
  envPath: string,
  keys: readonly string[] = BACKFILL_SECRET_KEYS,
): string[] {
  if (!fs.existsSync(envPath)) return [];
  const existing = new Map<string, string>();
  for (const line of fs.readFileSync(envPath, "utf-8").split(/\r?\n/)) {
    const eq = line.indexOf("=");
    if (eq === -1 || line.trimStart().startsWith("#")) continue;
    const key = line.slice(0, eq).trim();
    existing.set(key, line.slice(eq + 1).trim());
  }
  const updates: Record<string, string> = {};
  for (const key of keys) {
    const current = existing.get(key) ?? "";
    if (!current || current.toUpperCase().startsWith("CHANGE_ME")) {
      updates[key] = randomHex(SECRET_BYTES);
    }
  }
  const updatedKeys = Object.keys(updates);
  if (updatedKeys.length > 0) {
    upsertEnvValues(envPath, updates);
  }
  return updatedKeys;
}

/** Model-selection keys that ship with each release. */
export const RELEASE_MODEL_KEYS = [
  "GEMINI_MODEL",
  "OPENAI_MODEL",
  "ANTHROPIC_MODEL",
  "GEMINI_TIMEOUT_SECONDS",
] as const;

/**
 * Reads the release's default model ids from the bundled .env.example so an
 * upgraded app can push them into an existing backend.env. Without this the
 * models chosen on first install stay pinned forever: a model upgrade never
 * reached installed users (found 2026-11-13 -- the stack still ran
 * gemini-3.8-flash after the move to gemini-4-argon). Operator choices are
 * made in the Settings vault, not in this file.
 */
export function releaseModelDefaults(templatePath: string): Record<string, string> {
  const out: Record<string, string> = {};
  for (const line of fs.readFileSync(templatePath, "utf-8").split(/\r?\n/)) {
    const eq = line.indexOf("=");
    if (eq === -1 || line.trimStart().startsWith("#")) continue;
    const key = line.slice(0, eq).trim();
    const value = line.slice(eq + 1).trim();
    if ((RELEASE_MODEL_KEYS as readonly string[]).includes(key) && /^[A-Za-z0-9._-]+$/.test(value)) {
      out[key] = value;
    }
  }
  return out;
}

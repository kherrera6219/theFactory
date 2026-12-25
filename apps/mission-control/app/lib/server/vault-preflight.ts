import "server-only";

import {
  CURRENT_ANTHROPIC_MODEL,
  CURRENT_GEMINI_MODEL,
  normalizeModel,
  normalizeProvider,
} from "./vault-shared";

export function testSecret(provider: string, secret: string): { valid: boolean; reason: string } {
  const normalizedProvider = normalizeProvider(provider);
  const candidate = secret.trim();
  if (candidate.length < 8) {
    return { valid: false, reason: "Secret appears too short." };
  }
  if (normalizedProvider === "openai") {
    return candidate.startsWith("sk-") && !candidate.startsWith("sk-ant-")
      ? { valid: true, reason: "OpenAI key format looks valid." }
      : { valid: false, reason: "OpenAI keys usually start with sk-." };
  }
  if (normalizedProvider === "anthropic") {
    return candidate.startsWith("sk-ant-")
      ? { valid: true, reason: "Anthropic key format looks valid." }
      : { valid: false, reason: "Anthropic keys usually start with sk-ant-." };
  }
  if (normalizedProvider === "gemini") {
    return candidate.length >= 20 && !candidate.startsWith("sk-")
      ? { valid: true, reason: "Gemini key format looks valid." }
      : { valid: false, reason: "Gemini key appears too short." };
  }
  if (normalizedProvider === "github") {
    return candidate.startsWith("ghp_") || candidate.startsWith("github_pat_")
      ? { valid: true, reason: "GitHub token format looks valid." }
      : { valid: false, reason: "GitHub PAT usually starts with ghp_ or github_pat_." };
  }

  return { valid: true, reason: "Operator key stored." };
}

// Base URLs/headers mirror services/orchestrator/orchestrator/llm_delegation/config.py
// exactly, so a preflight pass/fail reflects what the real mission pipeline will see.
const OPENAI_BASE_URL = (process.env.OPENAI_BASE_URL?.trim() || "https://api.openai.com/v1").replace(/\/+$/, "");
const ANTHROPIC_BASE_URL = (process.env.ANTHROPIC_BASE_URL?.trim() || "https://api.anthropic.com/v1").replace(/\/+$/, "");
const ANTHROPIC_VERSION = process.env.ANTHROPIC_VERSION?.trim() || "2023-06-01";
const GEMINI_BASE_URL = (process.env.GEMINI_BASE_URL?.trim() || "https://generativelanguage.googleapis.com/v1beta").replace(/\/+$/, "");
const PREFLIGHT_TIMEOUT_MS = 8_000;

export type ProviderPreflightResult = {
  unavailable?: boolean;
  valid: boolean;
  reason: string;
  live_checked: boolean;
};

async function fetchWithTimeout(input: string, init: RequestInit): Promise<Response> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), PREFLIGHT_TIMEOUT_MS);
  try {
    return await fetch(input, { ...init, signal: controller.signal });
  } finally {
    clearTimeout(timer);
  }
}

/** Real, minimal outbound call per provider — used by the Settings "Test
 * Connection" action so operators see the actual live provider status
 * rather than just a key-format guess. */
export async function preflightProviderCall(
  provider: string,
  secret: string,
  model?: string,
): Promise<ProviderPreflightResult> {
  const normalizedProvider = normalizeProvider(provider);
  const resolvedModel = normalizeModel(model, normalizedProvider);
  const candidate = secret.trim();

  try {
    if (normalizedProvider === "openai") {
      const response = await fetchWithTimeout(`${OPENAI_BASE_URL}/models`, {
        method: "GET",
        headers: { Authorization: `Bearer ${candidate}` },
      });
      if (response.ok) {
        return { valid: true, reason: "OpenAI accepted the key (models list call succeeded).", live_checked: true };
      }
      if (response.status === 429 || response.status >= 500) {
        return {
          valid: false,
          unavailable: true,
          live_checked: false,
          reason: `Provider unavailable (HTTP ${response.status}). Retry later.`,
        };
      }
      return {
        valid: false,
        reason: `OpenAI rejected the key (HTTP ${response.status}).`,
        live_checked: true,
      };
    }

    if (normalizedProvider === "anthropic") {
      const response = await fetchWithTimeout(`${ANTHROPIC_BASE_URL}/messages`, {
        method: "POST",
        headers: {
          "x-api-key": candidate,
          "anthropic-version": ANTHROPIC_VERSION,
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          model: resolvedModel || CURRENT_ANTHROPIC_MODEL,
          max_tokens: 1,
          messages: [{ role: "user", content: "ping" }],
        }),
      });
      if (response.ok) {
        return { valid: true, reason: "Anthropic accepted the key (minimal message call succeeded).", live_checked: true };
      }
      if (response.status === 429 || response.status >= 500) {
        return {
          valid: false,
          unavailable: true,
          live_checked: false,
          reason: `Provider unavailable (HTTP ${response.status}). Retry later.`,
        };
      }
      return {
        valid: false,
        reason: `Anthropic rejected the key or model (HTTP ${response.status}).`,
        live_checked: true,
      };
    }

    if (normalizedProvider === "gemini") {
      const candidateModel = resolvedModel || CURRENT_GEMINI_MODEL;
      const geminiModel = candidateModel === "gemini-4-tiered" ? "gemini-4-hydrogen" : candidateModel;

      const response = await fetchWithTimeout(
        `${GEMINI_BASE_URL}/models/${geminiModel}:generateContent`,
        {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "x-goog-api-key": candidate,
          },
          body: JSON.stringify({
            contents: [{ parts: [{ text: "ping" }] }],
            generationConfig: { maxOutputTokens: 1 },
          }),
        },
      );
      if (response.ok) {
        return { valid: true, reason: "Gemini accepted the key (minimal generateContent call succeeded).", live_checked: true };
      }
      if (response.status === 429 || response.status >= 500) {
        return {
          valid: false,
          unavailable: true,
          live_checked: false,
          reason: `Provider unavailable (HTTP ${response.status}). Retry later.`,
        };
      }
      return {
        valid: false,
        reason: `Gemini rejected the key or model (HTTP ${response.status}).`,
        live_checked: true,
      };
    }

    // No live call defined for this provider (github PAT, operator key) —
    // format validity is the best available signal.
    const formatResult = testSecret(provider, secret);
    return { ...formatResult, live_checked: false };
  } catch (error) {
    const rawMessage = error instanceof Error ? error.message : "network error";
    const trimmedSecret = secret.trim();
    const redactedMessage = (
      trimmedSecret
        ? rawMessage
            .replaceAll(trimmedSecret, "[REDACTED]")
            .replaceAll(encodeURIComponent(trimmedSecret), "[REDACTED]")
        : rawMessage
    ).replace(/([?&]key=)[^&\s]+/gi, "$1[REDACTED]");
    return {
      valid: false,
      unavailable: true,
      reason: `Unable to reach ${normalizedProvider} to verify the key: ${redactedMessage}.`,
      live_checked: false,
    };
  }
}

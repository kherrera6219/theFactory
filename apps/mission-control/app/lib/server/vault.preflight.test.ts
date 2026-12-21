import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const originalFetch = global.fetch;
// These vault.ts module-level constants are captured once at import time
// from process.env, so they must be cleared *before* the dynamic import in
// each test -- otherwise whatever the host shell/.env happens to have set
// for these override vars would leak in and make the expected URLs wrong.
const OVERRIDE_VARS = ["OPENAI_BASE_URL", "ANTHROPIC_BASE_URL", "ANTHROPIC_VERSION", "GEMINI_BASE_URL"] as const;
const originalOverrides = Object.fromEntries(OVERRIDE_VARS.map((name) => [name, process.env[name]]));

async function loadPreflight() {
  vi.resetModules();
  const module = await import("./vault");
  return module.preflightProviderCall;
}

beforeEach(() => {
  for (const name of OVERRIDE_VARS) {
    delete process.env[name];
  }
});

afterEach(() => {
  global.fetch = originalFetch;
  vi.restoreAllMocks();
  for (const name of OVERRIDE_VARS) {
    const value = originalOverrides[name];
    if (value === undefined) {
      delete process.env[name];
    } else {
      process.env[name] = value;
    }
  }
});

describe("preflightProviderCall", () => {
  it("does not treat test-looking key text as provider approval", async () => {
    const preflight = await loadPreflight();
    const request = vi.fn().mockResolvedValue({ ok: false, status: 401 });
    global.fetch = request as unknown as typeof fetch;
    const result = await preflight("openai", "sk-dummy-fixture");
    expect(request).toHaveBeenCalledOnce();
    expect(result).toMatchObject({ valid: false, live_checked: true });
  });

  it("rejects mismatched provider formats", async () => {
    const { testSecret } = await import("./vault");
    expect(testSecret("openai", "AIzaExampleOnly123456789").valid).toBe(false);
    expect(testSecret("anthropic", "AIzaExampleOnly123456789").valid).toBe(false);
    expect(testSecret("openai", "sk-ant-example").valid).toBe(false);
    expect(testSecret("gemini", "sk-ant-example123456789").valid).toBe(false);
  });

  it("reports OpenAI valid when the models list call succeeds", async () => {
    const preflightProviderCall = await loadPreflight();
    const fetchMock = vi.fn().mockResolvedValue({ ok: true, status: 200 });
    global.fetch = fetchMock as unknown as typeof fetch;

    const result = await preflightProviderCall("openai", "sk-test-key-123456");

    expect(result).toEqual({
      valid: true,
      reason: "OpenAI accepted the key (models list call succeeded).",
      live_checked: true,
    });
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("https://api.openai.com/v1/models");
    expect(init.method).toBe("GET");
    expect(init.headers.Authorization).toBe("Bearer sk-test-key-123456");
  });

  it.each([429, 503])("does not report provider HTTP %s as an invalid credential", async (status) => {
    const preflight = await loadPreflight();
    global.fetch = vi.fn().mockResolvedValue({ ok: false, status }) as unknown as typeof fetch;
    expect(await preflight("openai", "sk-example")).toMatchObject({
      valid: false, unavailable: true, live_checked: false,
    });
  });

  it("reports OpenAI invalid on a 401 response", async () => {
    const preflightProviderCall = await loadPreflight();
    global.fetch = vi.fn().mockResolvedValue({ ok: false, status: 401 }) as unknown as typeof fetch;

    const result = await preflightProviderCall("openai", "sk-bad-key");

    expect(result.valid).toBe(false);
    expect(result.reason).toContain("HTTP 401");
    expect(result.live_checked).toBe(true);
  });

  it("sends the correct Anthropic request shape and reports success", async () => {
    const preflightProviderCall = await loadPreflight();
    const fetchMock = vi.fn().mockResolvedValue({ ok: true, status: 200 });
    global.fetch = fetchMock as unknown as typeof fetch;

    const result = await preflightProviderCall("anthropic", "sk-ant-test-123456", "claude-ops-5.5");

    expect(result.valid).toBe(true);
    expect(result.live_checked).toBe(true);
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("https://api.anthropic.com/v1/messages");
    expect(init.headers["x-api-key"]).toBe("sk-ant-test-123456");
    expect(init.headers["anthropic-version"]).toBe("2023-06-01");
    const body = JSON.parse(init.body as string);
    expect(body.model).toBe("claude-opus-5-5");
    expect(body.max_tokens).toBe(1);
  });

  it("sends the correct Gemini request shape and reports success", async () => {
    const preflightProviderCall = await loadPreflight();
    const fetchMock = vi.fn().mockResolvedValue({ ok: true, status: 200 });
    global.fetch = fetchMock as unknown as typeof fetch;

    const result = await preflightProviderCall("gemini", "AIzaTestKey-test-123456", "gemini-4-neon");

    expect(result.valid).toBe(true);
    expect(result.live_checked).toBe(true);
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe(
      "https://generativelanguage.googleapis.com/v1beta/models/gemini-4-neon:generateContent",
    );
    expect((init.headers as Record<string, string>)["x-goog-api-key"]).toBe("AIzaTestKey-test-123456");
    const body = JSON.parse(init.body as string);
    expect(body.generationConfig.maxOutputTokens).toBe(1);
  });

  it("preflights a superseded Gemini revision against the current model", async () => {
    const preflightProviderCall = await loadPreflight();
    const fetchMock = vi.fn().mockResolvedValue({ ok: true, status: 200 });
    global.fetch = fetchMock as unknown as typeof fetch;

    await preflightProviderCall("gemini", "AIzaTestKey-test-123456", "gemini-4-argon");

    // Superseded/tiered pins preflight against concrete gemini-4-hydrogen.
    const [url] = fetchMock.mock.calls[0];
    expect(url).toContain("gemini-4-hydrogen:generateContent");
    expect(url).not.toContain("gemini-4-argon");
  });

  it("returns a network-error result without throwing when fetch rejects", async () => {
    const preflightProviderCall = await loadPreflight();
    global.fetch = vi.fn().mockRejectedValue(new Error("getaddrinfo ENOTFOUND")) as unknown as typeof fetch;

    const result = await preflightProviderCall("openai", "sk-test-key-123456");

    expect(result.valid).toBe(false);
    expect(result.live_checked).toBe(false);
    expect(result.reason).toContain("Unable to reach openai");
  });

  it("falls back to format-only validity for providers with no live call defined", async () => {
    const preflightProviderCall = await loadPreflight();
    const fetchMock = vi.fn();
    global.fetch = fetchMock as unknown as typeof fetch;

    const result = await preflightProviderCall("github", "ghp_abcdefghijklmnop");

    expect(fetchMock).not.toHaveBeenCalled();
    expect(result.valid).toBe(true);
    expect(result.live_checked).toBe(false);
  });

  it("redacts API keys if an error message echoes URL or secret", async () => {
    const preflightProviderCall = await loadPreflight();
    const secret = "AIzaSecretValue-987654";
    global.fetch = vi.fn().mockRejectedValue(
      new Error(`request to https://example.test?key=${secret} failed with ${secret}`),
    ) as unknown as typeof fetch;

    const result = await preflightProviderCall("gemini", secret, "gemini-4-argon");

    expect(result.valid).toBe(false);
    expect(result.reason).not.toContain(secret);
    expect(result.reason).toContain("[REDACTED]");
  });
});

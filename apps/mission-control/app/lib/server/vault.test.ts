import { existsSync, readFileSync, rmSync, statSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

type VaultModule = typeof import("./vault");

async function importVaultModule(): Promise<VaultModule> {
  vi.resetModules();
  return import("./vault");
}

describe("vault backend", () => {
  beforeEach(() => {
    delete process.env.VAULT_ADDR;
    delete process.env.VAULT_TOKEN;
    delete process.env.VAULT_ROLE_ID;
    delete process.env.VAULT_SECRET_ID;
    delete process.env.VAULT_NAMESPACE;
    delete process.env.VAULT_KV_MOUNT;
    delete process.env.VAULT_KV_PREFIX;
    delete process.env.VAULT_SLOT_TTL_SECONDS;
    delete process.env.VAULT_SLOT_TTL_DAYS;
    delete process.env.VAULT_SLOT_ROTATION_WARNING_SECONDS;
    delete process.env.VAULT_SLOT_ROTATION_WARNING_DAYS;
    delete process.env.VAULT_ENFORCE_SLOT_TTL;
    delete process.env.MISSION_CONTROL_ADMIN_KEY;
    delete process.env.VAULT_DATA_PATH;
    delete process.env.ENVIRONMENT;
    delete process.env.APP_ENV;
    delete process.env.FACTORY_ENV;
    delete process.env.NEXT_PUBLIC_RUNTIME_ENV;
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("reads updates and clears across separately loaded route modules", async () => {
    const file = join(tmpdir(), `factory-test-${crypto.randomUUID()}.json`);
    vi.stubEnv("MISSION_CONTROL_ADMIN_KEY", "a".repeat(64));
    vi.stubEnv("VAULT_DATA_PATH", file);
    try {
      const reader = await importVaultModule();
      const writer = await importVaultModule();
      const slot = "AGENT-01-PM-API-KEY";
      expect(await reader.getVaultSecret(slot)).toBeNull();
      await writer.upsertVaultSlot(slot, "openai", "sk-example-only");
      expect(await reader.getVaultSecret(slot)).toBe("sk-example-only");
      await writer.deleteVaultSlot(slot);
      expect(await reader.getVaultSecret(slot)).toBeNull();
    } finally {
      vi.unstubAllEnvs();
      rmSync(file, { force: true });
    }
  });

  it("falls back to in-memory storage when Vault is not configured", async () => {
    const vault = await importVaultModule();

    const saved = await vault.upsertVaultSlot("agent-01-pm-api-key", "anthropic", "sk-ant-test-123456");
    expect(saved.backend).toBe("memory");

    const secret = await vault.getVaultSecret("AGENT-01-PM-API-KEY");
    const slots = await vault.listVaultSlots();

    expect(secret).toBe("sk-ant-test-123456");
    expect(slots[0]).toMatchObject({
      slot_id: "AGENT-01-PM-API-KEY",
      provider: "anthropic",
      model: "claude-opus-5-5",
      backend: "memory",
      status: "set",
      rotation_due: false,
    });
  });

  it("preserves knowledge embedding model metadata", async () => {
    const vault = await importVaultModule();

    await vault.upsertVaultSlot(
      "knowledge-embedding-api-key",
      "gemini",
      "AIza-test-123456",
      "gemini-embedding-2",
    );

    const [slot] = await vault.listVaultSlots();

    expect(slot).toMatchObject({
      slot_id: "KNOWLEDGE-EMBEDDING-API-KEY",
      provider: "gemini",
      model: "gemini-embedding-2",
      status: "set",
    });

    await vault.upsertVaultSlot(
      "knowledge-embedding-api-key",
      "gemini",
      "AIza-test-123456",
      "gemini-embedding-001",
    );
    const [legacySlot] = await vault.listVaultSlots();
    expect(legacySlot.model).toBe("gemini-embedding-001");
  });

  it("returns null when no ACTIVE-LLM-ROUTE slot is configured", async () => {
    const vault = await importVaultModule();

    expect(await vault.getActiveLlmRoute()).toBeNull();
  });

  it("returns the operator's configured primary provider/model and normalizes aliases", async () => {
    const vault = await importVaultModule();

    await vault.upsertVaultSlot("active-llm-route", "anthropic", "active-route", "claude-ops-5.5");

    expect(await vault.getActiveLlmRoute()).toEqual({
      provider: "anthropic",
      model: "claude-opus-5-5",
    });
  });

  it("supports the 12-model 4-tier catalog and tiered presets without emitting preset sentinels in agent_routes_json", async () => {
    const vault = await importVaultModule();

    await vault.upsertVaultSlot("active-llm-route", "openai", "active-route", "openai-tiered");
    expect(await vault.getActiveLlmRoute()).toEqual({
      provider: "openai",
      model: "openai-tiered",
    });

    await vault.upsertVaultSlot("AGENT-15-JAVASCRIPT-API-KEY", "gemini", "AIza-test-123456", "gemini-helium");
    await vault.upsertVaultSlot("AGENT-14-PYTHON-API-KEY", "anthropic", "sk-ant-test-123456", "claude-tiered");
    await vault.upsertVaultSlot("AGENT-22-RUST-API-KEY", "openai", "sk-oai-test-123456", "gpt-6.3-astra");

    const ctx = await vault.getMissionVaultContext();
    const parsedRoutes = JSON.parse(ctx.agent_routes_json ?? "{}");
    expect(parsedRoutes["AGENT-15-JAVASCRIPT"]).toEqual({ provider: "gemini", model: "gemini-4-helium" });
    expect(parsedRoutes["AGENT-22-RUST"]).toEqual({ provider: "openai", model: "gpt-6.3-astra" });
    expect(parsedRoutes["AGENT-14-PYTHON"]).toBeUndefined();
  });

  it("enforces TTL expiry for in-memory secrets", async () => {
    process.env.VAULT_SLOT_TTL_SECONDS = "3600";
    process.env.VAULT_SLOT_ROTATION_WARNING_SECONDS = "600";

    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-03-09T00:00:00.000Z"));
    const vault = await importVaultModule();

    await vault.upsertVaultSlot("operator-api-key", "operator", "operator-secret-123456");
    vi.setSystemTime(new Date("2026-03-09T01:01:00.000Z"));

    const secret = await vault.getVaultSecret("OPERATOR-API-KEY");
    const slots = await vault.listVaultSlots();

    expect(secret).toBeNull();
    expect(slots[0]).toMatchObject({
      slot_id: "OPERATOR-API-KEY",
      status: "expired",
      rotation_due: true,
    });
  });

  it("encrypts secrets at rest and persists to file when MISSION_CONTROL_ADMIN_KEY is configured", async () => {
    // 64 hex chars = 32 bytes for AES-256-GCM
    const tempFile = join(tmpdir(), `vault-test-${Date.now()}.json`);
    process.env.MISSION_CONTROL_ADMIN_KEY = "a".repeat(64);
    process.env.VAULT_DATA_PATH = tempFile;

    try {
      const vault = await importVaultModule();

      const saved = await vault.upsertVaultSlot("agent-01-pm-api-key", "anthropic", "sk-ant-test-123456");
      expect(saved.backend).toBe("local-encrypted");

      // Secret is readable from the in-memory cache
      const secret = await vault.getVaultSecret("AGENT-01-PM-API-KEY");
      expect(secret).toBe("sk-ant-test-123456");

      // File was written — secret must not appear in plaintext on disk
      expect(existsSync(tempFile)).toBe(true);
      if (process.platform !== "win32") {
        expect(statSync(tempFile).mode & 0o777).toBe(0o600);
      }
      const raw = readFileSync(tempFile, "utf8");
      expect(raw).not.toContain("sk-ant-test-123456");

      const parsed = JSON.parse(raw) as {
        version: number;
        entries: Record<string, { secret: { iv: string; authTag: string; ciphertext: string } }>;
      };
      expect(parsed.version).toBe(1);
      const storedEntry = parsed.entries["AGENT-01-PM-API-KEY"];
      expect(storedEntry.secret).toHaveProperty("iv");
      expect(storedEntry.secret).toHaveProperty("authTag");
      expect(storedEntry.secret).toHaveProperty("ciphertext");
    } finally {
      if (existsSync(tempFile)) rmSync(tempFile);
    }
  });

  it("normalizes legacy gemini-3.8-flash and gemini-4-argon models when reading local encrypted vault", async () => {
    const tempFile = join(tmpdir(), `vault-migrate-test-${Date.now()}.json`);
    process.env.MISSION_CONTROL_ADMIN_KEY = "b".repeat(64);
    process.env.VAULT_DATA_PATH = tempFile;

    try {
      const vault = await importVaultModule();
      await vault.upsertVaultSlot("agent-01-pm-api-key", "gemini", "AIza-test-123456", "gemini-4-tiered");
      await vault.upsertVaultSlot("active-llm-route", "gemini", "active-route", "gemini-4-tiered");

      // Simulate legacy on-disk model names saved by earlier releases.
      const disk = JSON.parse(readFileSync(tempFile, "utf8")) as {
        version: number;
        entries: Record<string, { model?: string }>;
      };
      disk.entries["AGENT-01-PM-API-KEY"].model = "gemini-3.8-flash";
      disk.entries["ACTIVE-LLM-ROUTE"].model = "gemini-4-argon";
      const { writeFileSync } = await import("node:fs");
      writeFileSync(tempFile, JSON.stringify(disk, null, 2), "utf8");

      const reloaded = await importVaultModule();
      const slots = await reloaded.listVaultSlots();
      const agentSlot = slots.find((slot) => slot.slot_id === "AGENT-01-PM-API-KEY");
      const routeSlot = slots.find((slot) => slot.slot_id === "ACTIVE-LLM-ROUTE");

      expect(agentSlot?.model).toBe("gemini-4-tiered");
      expect(routeSlot?.model).toBe("gemini-4-tiered");
      expect(await reloaded.getActiveLlmRoute()).toEqual({
        provider: "gemini",
        model: "gemini-4-tiered",
      });
    } finally {
      if (existsSync(tempFile)) rmSync(tempFile);
    }
  });

  it("uses HashiCorp Vault KV when Vault env is configured", async () => {
    process.env.VAULT_ADDR = "http://vault:8200";
    process.env.VAULT_TOKEN = "root-token";

    const records = new Map<
      string,
      {
        provider: string;
        secret: string;
        created_at: string;
        updated_at: string;
        expires_at: string;
        ttl_seconds: number;
      }
    >();
    const fetchMock = vi.fn<typeof fetch>(async (input, init) => {
      const url = new URL(String(input));
      const method = init?.method ?? "GET";
      const slotId = decodeURIComponent(url.pathname.split("/").pop() ?? "");

      if (method === "POST" && url.pathname.includes("/data/")) {
        const payload = JSON.parse(String(init?.body ?? "{}")) as {
          data?: {
            provider?: string;
            secret?: string;
            created_at?: string;
            updated_at?: string;
            expires_at?: string;
            ttl_seconds?: number;
          };
        };
        records.set(slotId, {
          provider: String(payload.data?.provider ?? "operator"),
          secret: String(payload.data?.secret ?? ""),
          created_at: String(payload.data?.created_at ?? "2026-03-08T00:00:00.000Z"),
          updated_at: String(payload.data?.updated_at ?? "2026-03-08T00:00:00.000Z"),
          expires_at: String(payload.data?.expires_at ?? "2026-06-06T00:00:00.000Z"),
          ttl_seconds: Number(payload.data?.ttl_seconds ?? 7_776_000),
        });
        return new Response(JSON.stringify({ data: { version: 1 } }), { status: 200 });
      }

      if (method === "GET" && url.pathname.includes("/data/")) {
        const record = records.get(slotId);
        if (!record) {
          return new Response("{}", { status: 404 });
        }
        return new Response(
          JSON.stringify({
            data: {
              data: record,
            },
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }

      if (method === "LIST" && url.pathname.endsWith("/metadata/thefactory/mission-control")) {
        return new Response(
          JSON.stringify({
            data: {
              keys: Array.from(records.keys()),
            },
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }

      if (method === "DELETE" && url.pathname.includes("/metadata/")) {
        const existed = records.delete(slotId);
        return new Response(null, { status: existed ? 204 : 404 });
      }

      return new Response("{}", { status: 404 });
    });
    vi.stubGlobal("fetch", fetchMock);

    const vault = await importVaultModule();
    const saved = await vault.upsertVaultSlot("github-token", "github", "github_pat_test_123456");
    const secret = await vault.getVaultSecret("GITHUB-TOKEN");
    const slots = await vault.listVaultSlots();
    const removed = await vault.deleteVaultSlot("GITHUB-TOKEN");

    expect(saved.backend).toBe("hashicorp-vault");
    expect(secret).toBe("github_pat_test_123456");
    expect(slots[0]).toMatchObject({
      slot_id: "GITHUB-TOKEN",
      provider: "github",
      backend: "hashicorp-vault",
      status: "set",
      rotation_due: false,
    });
    expect(removed).toBe(true);
    expect(fetchMock).toHaveBeenCalled();
  });

  it("updates slot provider/model metadata without overwriting the saved secret", async () => {
    const tempFile = join(tmpdir(), `vault-meta-test-${Date.now()}.json`);
    process.env.MISSION_CONTROL_ADMIN_KEY = "c".repeat(64);
    process.env.VAULT_DATA_PATH = tempFile;

    try {
      const vault = await importVaultModule();
      await vault.upsertVaultSlot("agent-13-poda-audit-api-key", "gemini", "AIza-keep-me-99999", "gemini-4-hydrogen");

      const updated = await vault.updateVaultSlotMetadata("agent-13-poda-audit-api-key", "gemini", "gemini-4-carbon");
      expect(updated.provider).toBe("gemini");
      expect(updated.model).toBe("gemini-4-carbon");
      expect(await vault.getVaultSecret("AGENT-13-PODA-AUDIT-API-KEY")).toBe("AIza-keep-me-99999");

      await expect(
        vault.updateVaultSlotMetadata("missing-slot-api-key", "gemini", "gemini-4-carbon"),
      ).rejects.toThrow(/does not exist/i);
    } finally {
      if (existsSync(tempFile)) rmSync(tempFile);
    }
  });

  it("builds mission vault context from AGENT-*-API-KEY slots and excludes tiered sentinels from agent_routes_json", async () => {
    const vault = await importVaultModule();
    await vault.upsertVaultSlot("AGENT-13-PODA-AUDIT-API-KEY", "gemini", "AIza-agent-key-1", "gemini-4-carbon");
    await vault.upsertVaultSlot("AGENT-01-PM-API-KEY", "gemini", "AIza-agent-key-2", "gemini-4-tiered");
    await vault.upsertVaultSlot("AGENT-02-CEO-API-KEY", "anthropic", "sk-ant-agent-key-3", "claude-opus-5-5");

    const ctx = await vault.getMissionVaultContext();
    // listVaultSlots() sorts by slot_id, so AGENT-01-PM-API-KEY is selected first.
    expect(ctx.gemini_api_key).toBe("AIza-agent-key-2");
    expect(ctx.anthropic_api_key).toBe("sk-ant-agent-key-3");
    expect(ctx.openai_api_key).toBe("");

    const parsed = JSON.parse(ctx.agent_routes_json ?? "{}") as Record<string, { provider: string; model: string }>;
    expect(parsed).toEqual({
      "AGENT-13-PODA-AUDIT": { provider: "gemini", model: "gemini-4-carbon" },
      "AGENT-02-CEO": { provider: "anthropic", model: "claude-opus-5-5" },
    });
    expect(parsed).not.toHaveProperty("AGENT-01-PM");
  });

  it("rejects invalid slot IDs with traversal or forbidden characters", async () => {
    const vault = await importVaultModule();
    await expect(vault.getVaultSecret("../secret")).rejects.toBeInstanceOf(
      vault.VaultValidationError,
    );
    await expect(vault.upsertVaultSlot("BAD/SLOT", "openai", "sk-test-123456")).rejects.toBeInstanceOf(
      vault.VaultValidationError,
    );
    await expect(vault.deleteVaultSlot("..")).rejects.toBeInstanceOf(vault.VaultValidationError);
  });

  it("throws VaultCorruptError without overwriting a malformed vault.json", async () => {
    const { writeFileSync } = await import("node:fs");
    const tempFile = join(tmpdir(), `vault-corrupt-${Date.now()}.json`);
    process.env.MISSION_CONTROL_ADMIN_KEY = "d".repeat(64);
    process.env.VAULT_DATA_PATH = tempFile;
    writeFileSync(tempFile, "{not valid json", "utf8");
    const errSpy = vi.spyOn(console, "error").mockImplementation(() => undefined);

    try {
      const vault = await importVaultModule();
      await expect(vault.listVaultSlots()).rejects.toBeInstanceOf(vault.VaultCorruptError);
      await expect(
        vault.upsertVaultSlot("OPENAI-API-KEY", "openai", "sk-test-123456"),
      ).rejects.toBeInstanceOf(vault.VaultCorruptError);
      expect(readFileSync(tempFile, "utf8")).toBe("{not valid json");
      expect(errSpy).toHaveBeenCalled();
    } finally {
      if (existsSync(tempFile)) rmSync(tempFile);
    }
  });

  it("preserves raw encrypted entries that cannot be decrypted with the current key", async () => {
    const tempFile = join(tmpdir(), `vault-preserve-${Date.now()}.json`);
    const otherKey = "e".repeat(64);
    const currentKey = "f".repeat(64);
    process.env.VAULT_DATA_PATH = tempFile;
    const warnSpy = vi.spyOn(console, "warn").mockImplementation(() => undefined);

    try {
      process.env.MISSION_CONTROL_ADMIN_KEY = otherKey;
      const writerA = await importVaultModule();
      await writerA.upsertVaultSlot("LEGACY-KEY", "openai", "sk-legacy-123456");
      const originalRaw = JSON.parse(readFileSync(tempFile, "utf8")) as {
        entries: Record<string, unknown>;
      };
      const originalLegacy = originalRaw.entries["LEGACY-KEY"];

      process.env.MISSION_CONTROL_ADMIN_KEY = currentKey;
      const writerB = await importVaultModule();
      await writerB.upsertVaultSlot("NEW-KEY", "gemini", "AIza-new-123456");

      const updatedRaw = JSON.parse(readFileSync(tempFile, "utf8")) as {
        entries: Record<string, unknown>;
      };
      expect(updatedRaw.entries["LEGACY-KEY"]).toEqual(originalLegacy);
      expect(updatedRaw.entries["NEW-KEY"]).toBeDefined();
      expect(warnSpy).toHaveBeenCalled();
    } finally {
      if (existsSync(tempFile)) rmSync(tempFile);
    }
  });

  it("maps HashiCorp Vault timeouts and outages to typed errors", async () => {
    process.env.VAULT_ADDR = "http://vault:8200";
    process.env.VAULT_TOKEN = "root-token";

    vi.stubGlobal(
      "fetch",
      vi.fn<typeof fetch>().mockRejectedValueOnce(new DOMException("timed out", "TimeoutError")),
    );
    const vault = await importVaultModule();
    await expect(vault.listVaultSlots()).rejects.toBeInstanceOf(vault.VaultTimeoutError);

    vi.stubGlobal(
      "fetch",
      vi.fn<typeof fetch>().mockRejectedValueOnce(new Error("ECONNREFUSED")),
    );
    await expect(vault.listVaultSlots()).rejects.toBeInstanceOf(vault.VaultUnavailableError);

    vi.stubGlobal(
      "fetch",
      vi.fn<typeof fetch>().mockResolvedValueOnce(new Response("boom", { status: 503 })),
    );
    await expect(vault.deleteVaultSlot("GITHUB-TOKEN")).rejects.toBeInstanceOf(
      vault.VaultUnavailableError,
    );
  });

  it("checks HashiCorp Vault config permutations via hasHashicorpVaultConfig", async () => {
    const loadHc = async () => {
      vi.resetModules();
      return import("./vault-hashicorp");
    };

    expect((await loadHc()).hasHashicorpVaultConfig()).toBe(false);

    process.env.VAULT_ADDR = "http://vault:8200";
    expect((await loadHc()).hasHashicorpVaultConfig()).toBe(false);

    process.env.VAULT_ROLE_ID = "role-1";
    expect((await loadHc()).hasHashicorpVaultConfig()).toBe(false);

    process.env.VAULT_SECRET_ID = "secret-1";
    expect((await loadHc()).hasHashicorpVaultConfig()).toBe(true);

    delete process.env.VAULT_ROLE_ID;
    delete process.env.VAULT_SECRET_ID;
    process.env.VAULT_TOKEN = "tok-1";
    expect((await loadHc()).hasHashicorpVaultConfig()).toBe(true);
  });

  it("authenticates via AppRole, sends namespace + custom mount/prefix, caches token, and refreshes before expiry", async () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-12-25T00:00:00.000Z"));

    process.env.VAULT_ADDR = "http://vault:8200/";
    process.env.VAULT_ROLE_ID = "role-abc";
    process.env.VAULT_SECRET_ID = "secret-xyz";
    process.env.VAULT_NAMESPACE = "ns-prod";
    process.env.VAULT_KV_MOUNT = "kv2";
    process.env.VAULT_KV_PREFIX = "/custom/prefix/";

    let loginCount = 0;
    const fetchMock = vi.fn<typeof fetch>(async (input, init) => {
      const url = String(input);
      const headers = (init?.headers ?? {}) as Record<string, string>;

      if (url === "http://vault:8200/v1/auth/approle/login") {
        loginCount += 1;
        expect(headers["X-Vault-Namespace"]).toBe("ns-prod");
        expect(JSON.parse(String(init?.body))).toEqual({
          role_id: "role-abc",
          secret_id: "secret-xyz",
        });
        return new Response(
          JSON.stringify({ auth: { client_token: `tok-${loginCount}`, lease_duration: 120 } }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }

      expect(headers["X-Vault-Namespace"]).toBe("ns-prod");
      expect(url).toContain("/v1/kv2/");
      expect(url).toContain("/custom/prefix");

      if (init?.method === "POST") {
        expect(headers["Content-Type"]).toBe("application/json");
        return new Response(JSON.stringify({ data: { version: 1 } }), { status: 200 });
      }
      if (init?.method === "GET") {
        return new Response(
          JSON.stringify({
            data: {
              data: {
                provider: "openai",
                model: "gpt-6.3-astra",
                secret: "sk-live-secret-9999",
                created_at: "2026-12-20T00:00:00.000Z",
                updated_at: "2026-12-20T00:00:00.000Z",
                expires_at: "2027-03-20T00:00:00.000Z",
                ttl_seconds: 7_776_000,
              },
            },
          }),
          { status: 200 },
        );
      }
      return new Response("{}", { status: 404 });
    });
    vi.stubGlobal("fetch", fetchMock);

    const vault = await importVaultModule();
    await vault.upsertVaultSlot("OPENAI-API-KEY", "openai", "sk-live-secret-9999", "gpt-6.3-astra");
    expect(loginCount).toBe(1);

    // Cached token reused while >60s left on lease.
    expect(await vault.getVaultSecret("OPENAI-API-KEY")).toBe("sk-live-secret-9999");
    expect(loginCount).toBe(1);

    // Inside 60s renewal window -> re-login triggered.
    vi.setSystemTime(new Date("2026-12-25T00:01:05.000Z"));
    expect(await vault.getVaultSecret("OPENAI-API-KEY")).toBe("sk-live-secret-9999");
    expect(loginCount).toBe(2);
  });

  it("handles AppRole login failures and missing credentials", async () => {
    vi.resetModules();
    const unconfigured = await import("./vault-hashicorp");
    await expect(unconfigured.vaultListVaultSlots()).rejects.toThrow(
      /AppRole credentials are not configured/i,
    );

    process.env.VAULT_ADDR = "http://vault:8200";
    process.env.VAULT_ROLE_ID = "role-1";
    process.env.VAULT_SECRET_ID = "secret-1";

    vi.stubGlobal(
      "fetch",
      vi.fn<typeof fetch>().mockResolvedValueOnce(
        new Response(JSON.stringify({ auth: {} }), { status: 200 }),
      ),
    );
    const vault = await importVaultModule();
    await expect(vault.getVaultSecret("OPENAI-API-KEY")).rejects.toThrow(
      /did not return a client token/i,
    );
  });

  it("handles HashiCorp KV v2 edge cases: metadata update, missing/expired entries, trailing slash list keys, 4xx/5xx/non-JSON", async () => {
    process.env.VAULT_ADDR = "http://vault:8200";
    process.env.VAULT_TOKEN = "root-token";

    const store = new Map<string, Record<string, unknown>>();
    store.set("KEEP-SLOT", {
      provider: "gemini",
      model: "gemini-4-hydrogen",
      secret: "AIza-keep-1234",
      created_at: "2026-01-01T00:00:00.000Z",
      updated_at: "2026-01-02T00:00:00.000Z",
      expires_at: "2027-06-01T00:00:00.000Z",
      ttl_seconds: 86400,
    });
    store.set("EXPIRED-SLOT", {
      provider: "openai",
      secret: "sk-expired-1234",
      created_at: "2020-01-01T00:00:00.000Z",
      updated_at: "2020-01-01T00:00:00.000Z",
      expires_at: "2020-02-01T00:00:00.000Z",
    });
    store.set("EMPTY-SECRET-SLOT", { provider: "operator" });

    const fetchMock = vi.fn<typeof fetch>(async (input, init) => {
      const url = new URL(String(input));
      const method = init?.method ?? "GET";
      const key = decodeURIComponent(url.pathname.split("/").pop() ?? "");

      if (method === "LIST") {
        return new Response(
          JSON.stringify({
            data: { keys: ["KEEP-SLOT/", "EMPTY-SECRET-SLOT", "EXPIRED-SLOT"] },
          }),
          { status: 200 },
        );
      }
      if (method === "GET" && url.pathname.includes("/data/")) {
        const entry = store.get(key);
        if (!entry) return new Response("{}", { status: 404 });
        return new Response(JSON.stringify({ data: { data: entry } }), { status: 200 });
      }
      if (method === "POST" && url.pathname.includes("/data/")) {
        const body = JSON.parse(String(init?.body ?? "{}")) as { data: Record<string, unknown> };
        store.set(key, body.data);
        return new Response(JSON.stringify({ data: { version: 2 } }), { status: 200 });
      }
      if (method === "DELETE") {
        return new Response(null, { status: 404 });
      }
      return new Response("{}", { status: 404 });
    });
    vi.stubGlobal("fetch", fetchMock);

    const vault = await importVaultModule();

    // Upsert rejects empty secret.
    await expect(vault.upsertVaultSlot("OPENAI-API-KEY", "openai", "   ")).rejects.toThrow(
      /slot_id and secret are required/i,
    );

    // List strips trailing slashes, omits entries without secret, and sorts.
    const listed = await vault.listVaultSlots();
    expect(listed.map((s) => s.slot_id)).toEqual(["EXPIRED-SLOT", "KEEP-SLOT"]);

    // Expired/empty entries return null from getVaultSecret.
    expect(await vault.getVaultSecret("EXPIRED-SLOT")).toBeNull();
    expect(await vault.getVaultSecret("EMPTY-SECRET-SLOT")).toBeNull();

    // Metadata update preserves secret and created_at.
    const updated = await vault.updateVaultSlotMetadata("KEEP-SLOT", "gemini", "gemini-4-carbon");
    expect(updated.model).toBe("gemini-4-carbon");
    expect(await vault.getVaultSecret("KEEP-SLOT")).toBe("AIza-keep-1234");
    expect(store.get("KEEP-SLOT")?.created_at).toBe("2026-01-01T00:00:00.000Z");

    // Metadata update rejects expired or missing slot.
    await expect(
      vault.updateVaultSlotMetadata("EXPIRED-SLOT", "openai", "gpt-6.3-astra"),
    ).rejects.toThrow(/does not exist/i);
    await expect(
      vault.updateVaultSlotMetadata("MISSING-SLOT", "openai", "gpt-6.3-astra"),
    ).rejects.toThrow(/does not exist/i);

    // Delete returns false on 404.
    expect(await vault.deleteVaultSlot("MISSING-SLOT")).toBe(false);

    // LIST returning 404 or non-array keys yields empty list.
    fetchMock.mockResolvedValueOnce(new Response("{}", { status: 404 }));
    expect(await vault.listVaultSlots()).toEqual([]);
    fetchMock.mockResolvedValueOnce(new Response(JSON.stringify({ data: {} }), { status: 200 }));
    expect(await vault.listVaultSlots()).toEqual([]);

    // Non-JSON 200 response surfaces SyntaxError.
    fetchMock.mockResolvedValueOnce(new Response("not-json", { status: 200 }));
    await expect(vault.listVaultSlots()).rejects.toBeInstanceOf(SyntaxError);

    // 4xx errors on read and delete surface detail text or fallback status message.
    fetchMock.mockResolvedValueOnce(new Response("permission denied", { status: 403 }));
    await expect(vault.listVaultSlots()).rejects.toThrow("permission denied");
    fetchMock.mockResolvedValueOnce(new Response("", { status: 400 }));
    await expect(vault.listVaultSlots()).rejects.toThrow("Vault request failed with status 400.");

    fetchMock.mockRejectedValueOnce(new DOMException("timed out", "TimeoutError"));
    await expect(vault.deleteVaultSlot("KEEP-SLOT")).rejects.toBeInstanceOf(vault.VaultTimeoutError);
    fetchMock.mockRejectedValueOnce(new Error("socket hang up"));
    await expect(vault.deleteVaultSlot("KEEP-SLOT")).rejects.toBeInstanceOf(
      vault.VaultUnavailableError,
    );
    fetchMock.mockResolvedValueOnce(new Response("forbidden", { status: 403 }));
    await expect(vault.deleteVaultSlot("KEEP-SLOT")).rejects.toThrow("forbidden");
    fetchMock.mockResolvedValueOnce(new Response("", { status: 400 }));
    await expect(vault.deleteVaultSlot("KEEP-SLOT")).rejects.toThrow(
      "Vault delete failed with status 400.",
    );
  });

  it("fails closed with VaultUnavailableError in production when neither HashiCorp Vault nor a 64-hex key is configured", async () => {
    process.env.ENVIRONMENT = "production";
    process.env.MISSION_CONTROL_ADMIN_KEY = "not-a-64-hex-key";

    const vault = await importVaultModule();
    await expect(vault.listVaultSlots()).rejects.toBeInstanceOf(vault.VaultUnavailableError);
    await expect(
      vault.upsertVaultSlot("OPENAI-API-KEY", "openai", "sk-test-123456"),
    ).rejects.toBeInstanceOf(vault.VaultUnavailableError);
  });

  it("normalizes legacy gpt-6.1-terrea and gpt-5.6 to gpt-6.1-terra", async () => {
    const vault = await importVaultModule();
    const saved = await vault.upsertVaultSlot(
      "OPENAI-API-KEY",
      "openai",
      "sk-test-123456",
      "gpt-6.1-terrea",
    );
    expect(saved.model).toBe("gpt-6.1-terra");

    const migrated = await vault.upsertVaultSlot(
      "AGENT-01-PM-API-KEY",
      "openai",
      "sk-test-123456",
      "gpt-5.6",
    );
    expect(migrated.model).toBe("gpt-6.1-terra");
  });

  it("binds slotId as AES-GCM AAD and blocks ciphertext slot-swapping while reading legacy pre-AAD blobs", async () => {
    const { writeFileSync } = await import("node:fs");
    const { encryptSecret, decryptSecret } = await import("./vault-crypto");
    const key = "a".repeat(64);
    const tempFile = join(tmpdir(), `vault-aad-${Date.now()}.json`);
    process.env.MISSION_CONTROL_ADMIN_KEY = key;
    process.env.VAULT_DATA_PATH = tempFile;
    const warnSpy = vi.spyOn(console, "warn").mockImplementation(() => undefined);

    try {
      // Legacy pre-AAD ciphertext (no aadBound flag) still decrypts with slotId passed
      const legacyBlob = encryptSecret("sk-legacy-no-aad-9999", key);
      expect(legacyBlob.aadBound).toBeUndefined();
      expect(decryptSecret(legacyBlob, key, "OPENAI-API-KEY")).toBe("sk-legacy-no-aad-9999");

      // New AAD-bound ciphertext decrypts for matching slotId, throws on mismatched slotId
      const boundBlob = encryptSecret("sk-bound-secret-8888", key, "OPENAI-API-KEY");
      expect(boundBlob.aadBound).toBe(true);
      expect(decryptSecret(boundBlob, key, "OPENAI-API-KEY")).toBe("sk-bound-secret-8888");
      expect(() => decryptSecret(boundBlob, key, "ANTHROPIC-API-KEY")).toThrow();

      // Swapping an AAD-bound entry to another slot key in vault.json fails closed
      const vault = await importVaultModule();
      await vault.upsertVaultSlot("OPENAI-API-KEY", "openai", "sk-real-openai-12345");
      const disk = JSON.parse(readFileSync(tempFile, "utf8")) as {
        version: number;
        entries: Record<string, Record<string, unknown>>;
      };
      disk.entries["ANTHROPIC-API-KEY"] = {
        ...disk.entries["OPENAI-API-KEY"],
        slotId: "ANTHROPIC-API-KEY",
        provider: "anthropic",
      };
      writeFileSync(tempFile, JSON.stringify(disk, null, 2), "utf8");

      const reloaded = await importVaultModule();
      expect(await reloaded.getVaultSecret("OPENAI-API-KEY")).toBe("sk-real-openai-12345");
      expect(await reloaded.getVaultSecret("ANTHROPIC-API-KEY")).toBeNull();
      expect(warnSpy).toHaveBeenCalled();
    } finally {
      if (existsSync(tempFile)) rmSync(tempFile);
    }
  });

  it("deduplicates concurrent AppRole logins and retries once on 403 token revocation", async () => {
    process.env.VAULT_ADDR = "http://vault:8200";
    process.env.VAULT_ROLE_ID = "role-dedup";
    process.env.VAULT_SECRET_ID = "secret-dedup";

    let loginCalls = 0;
    let revokedFirstToken = false;
    const fetchMock = vi.fn<typeof fetch>(async (input, init) => {
      const url = String(input);
      const headers = (init?.headers ?? {}) as Record<string, string>;

      if (url.endsWith("/v1/auth/approle/login")) {
        loginCalls += 1;
        await new Promise((resolve) => setTimeout(resolve, 10));
        return new Response(
          JSON.stringify({ auth: { client_token: `approle-tok-${loginCalls}`, lease_duration: 600 } }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }

      // First GET after token-1 gets 403 -> triggers single refresh to approle-tok-2
      if (headers["X-Vault-Token"] === "approle-tok-1" && revokedFirstToken) {
        return new Response("permission denied (revoked)", { status: 403 });
      }

      return new Response(
        JSON.stringify({
          data: {
            data: {
              provider: "openai",
              secret: "sk-refreshed-123456",
              created_at: "2026-12-20T00:00:00.000Z",
              updated_at: "2026-12-20T00:00:00.000Z",
              expires_at: "2027-06-20T00:00:00.000Z",
              ttl_seconds: 86400,
            },
          },
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    });
    vi.stubGlobal("fetch", fetchMock);

    const vault = await importVaultModule();
    // Concurrent reads should share a single AppRole login
    const [s1, s2, s3] = await Promise.all([
      vault.getVaultSecret("OPENAI-API-KEY"),
      vault.getVaultSecret("OPENAI-API-KEY"),
      vault.getVaultSecret("OPENAI-API-KEY"),
    ]);
    expect([s1, s2, s3]).toEqual(["sk-refreshed-123456", "sk-refreshed-123456", "sk-refreshed-123456"]);
    expect(loginCalls).toBe(1);

    // Revoke token-1 -> single 403 refresh retry succeeds with approle-tok-2
    revokedFirstToken = true;
    expect(await vault.getVaultSecret("OPENAI-API-KEY")).toBe("sk-refreshed-123456");
    expect(loginCalls).toBe(2);
  });
});

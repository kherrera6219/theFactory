// @vitest-environment node
import net from "node:net";
import os from "node:os";
import path from "node:path";
import { afterEach, describe, expect, it, vi } from "vitest";

vi.mock("electron", () => ({
  app: {
    getPath: vi.fn(() => os.tmpdir()),
    getVersion: vi.fn(() => "0.0.0-test"),
    relaunch: vi.fn(),
    exit: vi.fn(),
  },
  dialog: {
    showMessageBoxSync: vi.fn(() => 1),
  },
}));

import {
  RUNTIME_MAX_FRAME_BYTES,
  RUNTIME_PIPE_PREFIX,
  RUNTIME_PROTOCOL_MAJOR,
  RUNTIME_PROTOCOL_MINOR,
  type RuntimeRequest,
  type RuntimeResponse,
} from "../app/lib/types/runtime.gen";
import {
  DIAGNOSTIC_BUNDLE_MAX_BYTES,
  DIAGNOSTIC_RETENTION_DAYS,
  redactDiagnosticPayload,
  redactDiagnosticText,
} from "./diagnostics";
import type { RuntimeProbeResult } from "./runtime-provider";
import {
  compareShadowProbe,
  decodeRuntimeFrame,
  defaultSupervisorPipeName,
  encodeRuntimeFrame,
  isRustSupervisorEnabled,
  RuntimeSupervisorError,
  sendSupervisorRequest,
  validateResponseVersion,
} from "./runtime-supervisor-client";

function sampleRequest(overrides: Partial<RuntimeRequest> = {}): RuntimeRequest {
  return {
    protocol_major: RUNTIME_PROTOCOL_MAJOR,
    protocol_minor: RUNTIME_PROTOCOL_MINOR,
    installation_id: "install-01",
    request_id: "req-001",
    deadline_ms: 5000,
    fencing_epoch: 1,
    verb: "probe",
    payload: {},
    ...overrides,
  } as RuntimeRequest;
}

function sampleResponse(overrides: Partial<RuntimeResponse> = {}): RuntimeResponse {
  return {
    protocol_major: RUNTIME_PROTOCOL_MAJOR,
    protocol_minor: RUNTIME_PROTOCOL_MINOR,
    request_id: "req-001",
    installation_id: "install-01",
    fencing_epoch: 1,
    status: "ok",
    state: "stopped",
    retryable: false,
    error_code: "none",
    diagnostics: [],
    probe_snapshot: {
      os_caption: "Microsoft Windows 11 Pro",
      arch: "x86_64",
      is_admin: false,
      whpx_available: true,
      hcs_status: "ready",
      hyperv_wmi_status: "ready",
      recommended_backend: "embedded-wsl2",
      free_ram_mb: 16384,
      free_disk_gb: 120,
      port_conflicts: [],
      excluded_port_ranges: [],
    },
    ...overrides,
  };
}

function sampleTsProbe(
  overrides: Partial<RuntimeProbeResult & { os_caption?: string; arch?: string }> = {},
): RuntimeProbeResult & { os_caption?: string; arch?: string } {
  return {
    kind: "embedded-wsl2",
    state: "ready",
    ready: true,
    version: "2.0.0",
    detail: "Ready",
    remediation: "",
    os_caption: "Microsoft Windows 11 Pro",
    arch: "x64",
    ...overrides,
  };
}

const activeServers: net.Server[] = [];
const activeSockets = new Set<net.Socket>();

function trackServer(server: net.Server): net.Server {
  server.on("connection", (sock) => {
    activeSockets.add(sock);
    sock.on("error", () => {});
    sock.once("close", () => activeSockets.delete(sock));
  });
  activeServers.push(server);
  return server;
}

afterEach(async () => {
  for (const sock of activeSockets) {
    sock.destroy();
  }
  activeSockets.clear();
  while (activeServers.length > 0) {
    const server = activeServers.pop();
    if (server) {
      await new Promise<void>((resolve) => server.close(() => resolve()));
    }
  }
});

describe("isRustSupervisorEnabled", () => {
  it("defaults to false and only enables when env flag is strictly '1'", () => {
    expect(isRustSupervisorEnabled({})).toBe(false);
    expect(isRustSupervisorEnabled({ THEFACTORY_USE_RUST_SUPERVISOR: "" })).toBe(false);
    expect(isRustSupervisorEnabled({ THEFACTORY_USE_RUST_SUPERVISOR: "0" })).toBe(false);
    expect(isRustSupervisorEnabled({ THEFACTORY_USE_RUST_SUPERVISOR: "true" })).toBe(false);
    expect(isRustSupervisorEnabled({ THEFACTORY_USE_RUST_SUPERVISOR: "1" })).toBe(true);
  });
});

describe("runtime IPC framing", () => {
  it("roundtrips request and response frames with 4-byte big-endian length prefix", () => {
    const req = sampleRequest();
    const encodedReq = encodeRuntimeFrame(req);
    const reqLen = encodedReq.readUInt32BE(0);
    expect(reqLen).toBe(encodedReq.byteLength - 4);
    expect(decodeRuntimeFrame<RuntimeRequest>(encodedReq)).toEqual(req);

    const resp = sampleResponse();
    const encodedResp = encodeRuntimeFrame(resp);
    expect(decodeRuntimeFrame<RuntimeResponse>(encodedResp)).toEqual(resp);
  });

  it("rejects oversized (> 1 MiB) frames on both encode and decode", () => {
    const hugeDiag = "x".repeat(RUNTIME_MAX_FRAME_BYTES + 16);
    const oversizedResp = sampleResponse({ diagnostics: [hugeDiag] });

    try {
      encodeRuntimeFrame(oversizedResp);
      expect.unreachable("encodeRuntimeFrame should reject oversized frame");
    } catch (error) {
      expect(error).toBeInstanceOf(RuntimeSupervisorError);
      expect((error as RuntimeSupervisorError).code).toBe("PAYLOAD_TOO_LARGE");
    }

    const fakeHeader = Buffer.alloc(4);
    fakeHeader.writeUInt32BE(RUNTIME_MAX_FRAME_BYTES + 1, 0);
    try {
      decodeRuntimeFrame(fakeHeader);
      expect.unreachable("decodeRuntimeFrame should reject oversized header");
    } catch (error) {
      expect(error).toBeInstanceOf(RuntimeSupervisorError);
      expect((error as RuntimeSupervisorError).code).toBe("PAYLOAD_TOO_LARGE");
    }
  });

  it("rejects short, zero-length, truncated, and trailing-byte frames", () => {
    expect(() => decodeRuntimeFrame(Buffer.from([0, 1]))).toThrow(RuntimeSupervisorError);

    const zero = Buffer.alloc(4);
    zero.writeUInt32BE(0, 0);
    expect(() => decodeRuntimeFrame(zero)).toThrow(RuntimeSupervisorError);

    const encoded = encodeRuntimeFrame(sampleResponse());
    expect(() => decodeRuntimeFrame(encoded.subarray(0, encoded.byteLength - 1))).toThrow(
      RuntimeSupervisorError,
    );
    expect(() => decodeRuntimeFrame(Buffer.concat([encoded, Buffer.from([0])]))).toThrow(
      RuntimeSupervisorError,
    );
  });
});

describe("validateResponseVersion", () => {
  it("accepts protocol_major === 1 and fails closed on unsupported or malformed responses", () => {
    const valid = sampleResponse();
    expect(validateResponseVersion(valid)).toBe(valid);

    for (const bad of [
      null,
      "not-an-object",
      [],
      {},
      { protocol_major: 0 },
      { protocol_major: 2 },
      { protocol_major: "1" },
    ]) {
      expect(() => validateResponseVersion(bad)).toThrow(RuntimeSupervisorError);
    }

    try {
      validateResponseVersion({ ...valid, protocol_major: 2 });
      expect.unreachable("should reject major 2");
    } catch (error) {
      expect((error as RuntimeSupervisorError).code).toBe("UNSUPPORTED_PROTOCOL_VERSION");
    }
  });
});

describe("defaultSupervisorPipeName", () => {
  it("returns the prefixed pipe path for valid install IDs", () => {
    expect(defaultSupervisorPipeName("default")).toBe(`${RUNTIME_PIPE_PREFIX}default`);
    expect(defaultSupervisorPipeName("inst_2027.01-a")).toBe(
      `${RUNTIME_PIPE_PREFIX}inst_2027.01-a`,
    );
  });

  it("rejects unsafe or invalid install IDs", () => {
    for (const badId of [
      "",
      " ",
      "-leading-dash",
      "../escape",
      "a\\b",
      "has space",
      "a".repeat(65),
    ]) {
      try {
        defaultSupervisorPipeName(badId);
        expect.unreachable(`should reject installId=${JSON.stringify(badId)}`);
      } catch (error) {
        expect(error).toBeInstanceOf(RuntimeSupervisorError);
        expect((error as RuntimeSupervisorError).code).toBe("INVALID_INSTALL_ID");
      }
    }
  });
});

describe("sendSupervisorRequest", () => {
  function testPipeName(suffix: string): string {
    const id = `tf-test-${process.pid}-${Date.now()}-${suffix}`;
    return process.platform === "win32"
      ? `\\\\.\\pipe\\${id}`
      : path.join(os.tmpdir(), `${id}.sock`);
  }

  it("exchanges one framed request/response over a local pipe", async () => {
    const pipeName = testPipeName("ok");
    const expected = sampleResponse({ request_id: "req-pipe-1" });
    const server = net.createServer((conn) => {
      conn.once("data", (rawBuf) => {
        const buf = Buffer.isBuffer(rawBuf) ? rawBuf : Buffer.from(rawBuf, "utf-8");
        const req = decodeRuntimeFrame<RuntimeRequest>(buf);
        expect(req.request_id).toBe("req-pipe-1");
        conn.write(encodeRuntimeFrame(expected));
      });
    });
    trackServer(server);
    await new Promise<void>((resolve) => server.listen(pipeName, resolve));

    const resp = await sendSupervisorRequest(
      pipeName,
      sampleRequest({ request_id: "req-pipe-1" }),
      2000,
    );
    expect(resp).toEqual(expected);
  });

  it("rejects oversized response headers and unsupported protocol major versions", async () => {
    const oversizedPipe = testPipeName("oversized");
    const oversizedServer = net.createServer((conn) => {
      conn.once("data", () => {
        const header = Buffer.alloc(4);
        header.writeUInt32BE(RUNTIME_MAX_FRAME_BYTES + 100, 0);
        conn.write(header);
      });
    });
    trackServer(oversizedServer);
    await new Promise<void>((resolve) => oversizedServer.listen(oversizedPipe, resolve));

    await expect(sendSupervisorRequest(oversizedPipe, sampleRequest(), 2000)).rejects.toMatchObject(
      { code: "PAYLOAD_TOO_LARGE" },
    );

    const badVerPipe = testPipeName("badver");
    const badVerServer = net.createServer((conn) => {
      conn.once("data", () => {
        const bad = { ...sampleResponse(), protocol_major: 99 } as unknown as RuntimeResponse;
        conn.write(encodeRuntimeFrame(bad));
      });
    });
    trackServer(badVerServer);
    await new Promise<void>((resolve) => badVerServer.listen(badVerPipe, resolve));

    await expect(sendSupervisorRequest(badVerPipe, sampleRequest(), 2000)).rejects.toMatchObject({
      code: "UNSUPPORTED_PROTOCOL_VERSION",
    });
  });

  it("times out cleanly when the supervisor does not respond", async () => {
    const pipeName = testPipeName("timeout");
    const server = net.createServer(() => {
      // Deliberately hold open without replying.
    });
    trackServer(server);
    await new Promise<void>((resolve) => server.listen(pipeName, resolve));

    await expect(sendSupervisorRequest(pipeName, sampleRequest(), 80)).rejects.toMatchObject({
      code: "TIMEOUT",
    });
  });
});

describe("compareShadowProbe", () => {
  it("reports matched=true when key parity fields align (including arch normalization)", () => {
    const result = compareShadowProbe(sampleTsProbe(), sampleResponse());
    expect(result).toEqual({ matched: true, diffs: [] });
  });

  it("reports diffs for backend, readiness, os_caption, arch, and missing snapshot", () => {
    const missing = compareShadowProbe(sampleTsProbe(), sampleResponse({ probe_snapshot: null }));
    expect(missing.matched).toBe(false);
    expect(missing.diffs.join(" ")).toContain("probe_snapshot");

    const mismatched = compareShadowProbe(
      sampleTsProbe({
        kind: "external-docker",
        ready: false,
        os_caption: "Microsoft Windows 10 Enterprise",
        arch: "arm64",
      }),
      sampleResponse(),
    );
    expect(mismatched.matched).toBe(false);
    expect(mismatched.diffs).toHaveLength(4);
    expect(mismatched.diffs.join(" ")).toContain("recommended_backend");
    expect(mismatched.diffs.join(" ")).toContain("whpx_available/ready");
    expect(mismatched.diffs.join(" ")).toContain("os_caption");
    expect(mismatched.diffs.join(" ")).toContain("arch");
  });
});

describe("diagnostics redaction (AUD-20)", () => {
  it("exports bundle size cap and retention constants", () => {
    expect(DIAGNOSTIC_BUNDLE_MAX_BYTES).toBe(50 * 1024 * 1024);
    expect(DIAGNOSTIC_RETENTION_DAYS).toBe(14);
  });

  it("scrubs secrets, PEM keys, SIDs, user profile paths, emails, and URL query strings", () => {
    const pem =
      "-----BEGIN RSA PRIVATE KEY-----\nMIIEowIBAAKCAQEAv3rY\nSUPERSECRETBODY\n-----END RSA PRIVATE KEY-----";
    const raw = [
      "openai=sk-1234567890abcdef",
      "gh=ghp_1234567890abcdef",
      "pat=github_pat_12345678_abcdefg",
      "aws=AKIAIOSFODNN7EXAMPLE",
      "slackb=xoxb-12345-67890-abc",
      "slackp=xoxp-12345-67890-xyz",
      "auth=Bearer eyJhbGciOiJIUzI1NiJ9.secret.sig",
      pem,
      "sid=S-1-5-21-3623811015-3361044348-30300820-1013",
      "path=C:\\Users\\alice.smith\\AppData\\Local\\theFactory\\config.json",
      "email=alice.smith@example.com",
      "url=https://api.example.com/v1/missions?api_key=topsecret&foo=bar",
      "rel=/api/local/preview?token=xyz999",
    ].join("\n");

    const redacted = redactDiagnosticText(raw);

    expect(redacted).not.toContain("sk-1234567890abcdef");
    expect(redacted).not.toContain("ghp_1234567890abcdef");
    expect(redacted).not.toContain("github_pat_12345678_abcdefg");
    expect(redacted).not.toContain("AKIAIOSFODNN7EXAMPLE");
    expect(redacted).not.toContain("xoxb-12345-67890-abc");
    expect(redacted).not.toContain("xoxp-12345-67890-xyz");
    expect(redacted).not.toContain("eyJhbGciOiJIUzI1NiJ9.secret.sig");
    expect(redacted).not.toContain("SUPERSECRETBODY");
    expect(redacted).not.toContain("BEGIN RSA PRIVATE KEY");
    expect(redacted).not.toContain("S-1-5-21-3623811015");
    expect(redacted).not.toContain("alice.smith");
    expect(redacted).not.toContain("api_key=topsecret");
    expect(redacted).not.toContain("token=xyz999");

    expect(redacted).toContain("<USER_DIR>\\AppData\\Local\\theFactory\\config.json");
    expect(redacted).toContain("https://api.example.com/v1/missions?<redacted>");
    expect(redacted).toContain("/api/local/preview?<redacted>");
    expect(redacted).toContain("Bearer [REDACTED_TOKEN]");
    expect(redacted).toContain("[REDACTED_PRIVATE_KEY]");
    expect(redacted).toContain("[REDACTED_SID]");
    expect(redacted).toContain("[REDACTED_EMAIL]");
  });

  it("recursively redacts payloads while safely handling cycles and deep nesting", () => {
    const payload: Record<string, unknown> = {
      msg: "Failed for bob@example.com with sk-abcdefgh1234",
      nested: [{ path: "D:\\Users\\bob\\secret.txt", sid: "S-1-5-18" }],
      ok: true,
      code: 500,
    };
    payload.self = payload;

    const redacted = redactDiagnosticPayload(payload) as Record<string, unknown>;
    expect(redacted.msg).not.toContain("bob@example.com");
    expect(redacted.msg).not.toContain("sk-abcdefgh1234");
    expect((redacted.nested as Array<Record<string, string>>)[0].path).toBe(
      "<USER_DIR>\\secret.txt",
    );
    expect((redacted.nested as Array<Record<string, string>>)[0].sid).toBe("[REDACTED_SID]");
    expect(redacted.self).toBe("[CIRCULAR]");
    expect(redacted.ok).toBe(true);
    expect(redacted.code).toBe(500);

    // Deep nesting terminates cleanly without throwing.
    let deep: Record<string, unknown> = { leaf: "sk-1234567890" };
    for (let i = 0; i < 20; i += 1) {
      deep = { child: deep };
    }
    expect(() => redactDiagnosticPayload(deep, 5)).not.toThrow();
    expect(JSON.stringify(redactDiagnosticPayload(deep, 5))).toContain("[REDACTED_DEPTH_LIMIT]");
  });
});

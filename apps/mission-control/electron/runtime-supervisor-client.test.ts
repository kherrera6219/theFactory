// @vitest-environment node
import { execFile } from "node:child_process";
import { EventEmitter } from "node:events";
import net from "node:net";
import os from "node:os";
import path from "node:path";
import { afterEach, describe, expect, it, vi } from "vitest";

vi.mock("node:child_process", async (importOriginal) => {
  const actual = await importOriginal<typeof import("node:child_process")>();
  const mockExecFile = vi.fn(actual.execFile);
  return {
    ...actual,
    execFile: mockExecFile,
    default: {
      ...actual,
      execFile: mockExecFile,
    },
  };
});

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
  runSupervisorProbeOnce,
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
      hcs_status: "available",
      hyperv_wmi_status: "skipped_native_whpx",
      recommended_backend: "whpx",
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

  it("rejects invalid UTF-8 sequences fatally (0xff 0xfe)", () => {
    const badUtf8 = Buffer.from([0xff, 0xfe, 0x7b, 0x7d]);
    const frame = Buffer.allocUnsafe(4 + badUtf8.byteLength);
    frame.writeUInt32BE(badUtf8.byteLength, 0);
    badUtf8.copy(frame, 4);

    try {
      decodeRuntimeFrame(frame);
      expect.unreachable("decodeRuntimeFrame should reject invalid UTF-8");
    } catch (error) {
      expect(error).toBeInstanceOf(RuntimeSupervisorError);
      expect((error as RuntimeSupervisorError).code).toBe("INVALID_FRAME");
    }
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
      { ...valid, status: undefined },
      { ...valid, state: undefined },
      { ...valid, error_code: undefined },
      { ...valid, retryable: "false" },
      { ...valid, diagnostics: "not-an-array" },
      { ...valid, fencing_epoch: -1 },
    ]) {
      expect(() => validateResponseVersion(bad)).toThrow(RuntimeSupervisorError);
    }

    try {
      validateResponseVersion({ ...valid, protocol_major: 2 });
      expect.unreachable("should reject major 2");
    } catch (error) {
      expect((error as RuntimeSupervisorError).code).toBe("UNSUPPORTED_PROTOCOL_VERSION");
    }

    try {
      validateResponseVersion(
        { ...valid, status: undefined },
      );
      expect.unreachable("should reject missing status");
    } catch (error) {
      expect((error as RuntimeSupervisorError).code).toBe("INVALID_RESPONSE");
    }

    try {
      validateResponseVersion(valid, {
        request_id: "different-req",
        installation_id: valid.installation_id,
      });
      expect.unreachable("should reject request_id mismatch");
    } catch (error) {
      expect((error as RuntimeSupervisorError).code).toBe("INVALID_RESPONSE");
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

  it("handles coalesced progress+ok frames and split-chunk progress+ok frames", async () => {
    const progressFrame = sampleResponse({
      request_id: "req-prog-1",
      status: "progress",
      state: "probing",
      progress: { step: "whpx", fraction: 0.5, detail: "Checking WHPX" },
    });
    const okFrame = sampleResponse({
      request_id: "req-prog-1",
      status: "ok",
      state: "stopped",
    });
    const combined = Buffer.concat([encodeRuntimeFrame(progressFrame), encodeRuntimeFrame(okFrame)]);

    // Case 1: coalesced single write.
    const coalescedPipe = testPipeName("coalesced");
    const coalescedServer = net.createServer((conn) => {
      conn.once("data", () => {
        conn.write(combined);
      });
    });
    trackServer(coalescedServer);
    await new Promise<void>((resolve) => coalescedServer.listen(coalescedPipe, resolve));

    const coalescedProgress: RuntimeResponse[] = [];
    const coalescedResp = await sendSupervisorRequest(
      coalescedPipe,
      sampleRequest({ request_id: "req-prog-1" }),
      2000,
      { onProgress: (p) => coalescedProgress.push(p) },
    );
    expect(coalescedProgress).toEqual([progressFrame]);
    expect(coalescedResp).toEqual(okFrame);

    // Case 2: split across header bytes and mid-body bytes.
    const splitPipe = testPipeName("split-multi");
    const splitServer = net.createServer((conn) => {
      conn.once("data", () => {
        const cuts = [0, 2, 4, 15, encodeRuntimeFrame(progressFrame).byteLength + 1, combined.byteLength];
        for (let i = 0; i < cuts.length - 1; i += 1) {
          const part = combined.subarray(cuts[i], cuts[i + 1]);
          setTimeout(() => {
            if (!conn.destroyed) conn.write(part);
          }, i * 5);
        }
      });
    });
    trackServer(splitServer);
    await new Promise<void>((resolve) => splitServer.listen(splitPipe, resolve));

    const splitProgress: RuntimeResponse[] = [];
    const splitResp = await sendSupervisorRequest(
      splitPipe,
      sampleRequest({ request_id: "req-prog-1" }),
      2000,
      { onProgress: (p) => splitProgress.push(p) },
    );
    expect(splitProgress).toEqual([progressFrame]);
    expect(splitResp).toEqual(okFrame);
  });

  it("handles split headers and split multi-byte UTF-8 sequences cleanly", async () => {
    const expected = sampleResponse({
      request_id: "req-utf8",
      diagnostics: ["café résumé — naïve 🚀"],
    });
    const frame = encodeRuntimeFrame(expected);
    const euroByteIdx = frame.indexOf(Buffer.from("café", "utf-8")) + 3; // split inside 2-byte 'é'

    const pipeName = testPipeName("split-utf8");
    const server = net.createServer((conn) => {
      conn.once("data", () => {
        const slices = [
          frame.subarray(0, 1),
          frame.subarray(1, 3),
          frame.subarray(3, 4),
          frame.subarray(4, euroByteIdx + 1),
          frame.subarray(euroByteIdx + 1),
        ];
        slices.forEach((slice, idx) => {
          setTimeout(() => {
            if (!conn.destroyed) conn.write(slice);
          }, idx * 5);
        });
      });
    });
    trackServer(server);
    await new Promise<void>((resolve) => server.listen(pipeName, resolve));

    const resp = await sendSupervisorRequest(
      pipeName,
      sampleRequest({ request_id: "req-utf8" }),
      2000,
    );
    expect(resp).toEqual(expected);
  });

  it("accepts valid coalesced multi-frame chunks > 1 MiB, enforces per-frame size cap, caps progress frames, and runs onProgress outside decode try/catch", async () => {
    // 1. Two valid coalesced frames totaling > 1 MiB + 4 succeed cleanly.
    const bigPad = "p".repeat(600 * 1024);
    const bigProgress = sampleResponse({
      request_id: "req-big-coalesced",
      status: "progress",
      state: "probing",
      diagnostics: [bigPad],
    });
    const bigOk = sampleResponse({
      request_id: "req-big-coalesced",
      status: "ok",
      state: "stopped",
      diagnostics: [bigPad],
    });
    const bigCombined = Buffer.concat([encodeRuntimeFrame(bigProgress), encodeRuntimeFrame(bigOk)]);
    expect(bigCombined.byteLength).toBeGreaterThan(RUNTIME_MAX_FRAME_BYTES + 4);

    const fakeSocket1 = new EventEmitter() as EventEmitter & {
      destroyed: boolean;
      write: ReturnType<typeof vi.fn>;
      destroy: ReturnType<typeof vi.fn>;
    };
    fakeSocket1.destroyed = false;
    fakeSocket1.write = vi.fn();
    fakeSocket1.destroy = vi.fn(() => {
      fakeSocket1.destroyed = true;
    });
    const connectSpy1 = vi
      .spyOn(net, "createConnection")
      .mockReturnValueOnce(fakeSocket1 as unknown as net.Socket);
    try {
      const seenProgress: RuntimeResponse[] = [];
      const promise = sendSupervisorRequest(
        testPipeName("coalesced-big"),
        sampleRequest({ request_id: "req-big-coalesced" }),
        2000,
        { onProgress: (p) => seenProgress.push(p) },
      );
      fakeSocket1.emit("connect");
      fakeSocket1.emit("data", bigCombined);
      const resp = await promise;
      expect(seenProgress).toHaveLength(1);
      expect(resp).toEqual(bigOk);
    } finally {
      connectSpy1.mockRestore();
    }

    // 2. Oversized single frame (> RUNTIME_MAX_FRAME_BYTES) fails immediately with PAYLOAD_TOO_LARGE.
    const fakeSocket2 = new EventEmitter() as EventEmitter & {
      destroyed: boolean;
      write: ReturnType<typeof vi.fn>;
      destroy: ReturnType<typeof vi.fn>;
    };
    fakeSocket2.destroyed = false;
    fakeSocket2.write = vi.fn();
    fakeSocket2.destroy = vi.fn(() => {
      fakeSocket2.destroyed = true;
    });
    const connectSpy2 = vi
      .spyOn(net, "createConnection")
      .mockReturnValueOnce(fakeSocket2 as unknown as net.Socket);
    try {
      const promise = sendSupervisorRequest(testPipeName("single-oversized"), sampleRequest(), 2000);
      fakeSocket2.emit("connect");
      const hugeChunk = Buffer.alloc(4);
      hugeChunk.writeUInt32BE(RUNTIME_MAX_FRAME_BYTES + 1, 0);
      fakeSocket2.emit("data", hugeChunk);
      await expect(promise).rejects.toMatchObject({ code: "PAYLOAD_TOO_LARGE" });
      expect(fakeSocket2.destroy).toHaveBeenCalledTimes(1);
    } finally {
      connectSpy2.mockRestore();
    }

    // 3. Exceeding progress-frame count cap (1024) fails with PAYLOAD_TOO_LARGE.
    const singleProg = encodeRuntimeFrame(
      sampleResponse({ request_id: "req-prog-cap", status: "progress", state: "probing" }),
    );
    const flood = Buffer.concat(Array.from({ length: 1025 }, () => singleProg));
    const fakeSocket3 = new EventEmitter() as EventEmitter & {
      destroyed: boolean;
      write: ReturnType<typeof vi.fn>;
      destroy: ReturnType<typeof vi.fn>;
    };
    fakeSocket3.destroyed = false;
    fakeSocket3.write = vi.fn();
    fakeSocket3.destroy = vi.fn(() => {
      fakeSocket3.destroyed = true;
    });
    const connectSpy3 = vi
      .spyOn(net, "createConnection")
      .mockReturnValueOnce(fakeSocket3 as unknown as net.Socket);
    try {
      const promise = sendSupervisorRequest(
        testPipeName("prog-cap"),
        sampleRequest({ request_id: "req-prog-cap" }),
        2000,
      );
      fakeSocket3.emit("connect");
      fakeSocket3.emit("data", flood);
      await expect(promise).rejects.toMatchObject({ code: "PAYLOAD_TOO_LARGE" });
      expect(fakeSocket3.destroy).toHaveBeenCalledTimes(1);
    } finally {
      connectSpy3.mockRestore();
    }
  });

  it("rejects mismatched request_id, missing status, and invalid UTF-8 over the pipe", async () => {
    const wrongIdPipe = testPipeName("wrong-id");
    const wrongIdServer = net.createServer((conn) => {
      conn.once("data", () => {
        conn.write(encodeRuntimeFrame(sampleResponse({ request_id: "wrong-req-id" })));
      });
    });
    trackServer(wrongIdServer);
    await new Promise<void>((resolve) => wrongIdServer.listen(wrongIdPipe, resolve));
    await expect(
      sendSupervisorRequest(wrongIdPipe, sampleRequest({ request_id: "expected-req-id" }), 2000),
    ).rejects.toMatchObject({ code: "INVALID_RESPONSE" });

    const missingStatusPipe = testPipeName("no-status");
    const missingStatusServer = net.createServer((conn) => {
      conn.once("data", () => {
        const bad = { ...sampleResponse() } as Record<string, unknown>;
        delete bad.status;
        conn.write(encodeRuntimeFrame(bad as unknown as RuntimeResponse));
      });
    });
    trackServer(missingStatusServer);
    await new Promise<void>((resolve) => missingStatusServer.listen(missingStatusPipe, resolve));
    await expect(
      sendSupervisorRequest(missingStatusPipe, sampleRequest(), 2000),
    ).rejects.toMatchObject({ code: "INVALID_RESPONSE" });

    const badUtf8Pipe = testPipeName("bad-utf8");
    const badUtf8Server = net.createServer((conn) => {
      conn.once("data", () => {
        const raw = Buffer.from([0x00, 0x00, 0x00, 0x02, 0xff, 0xfe]);
        conn.write(raw);
      });
    });
    trackServer(badUtf8Server);
    await new Promise<void>((resolve) => badUtf8Server.listen(badUtf8Pipe, resolve));
    await expect(
      sendSupervisorRequest(badUtf8Pipe, sampleRequest(), 2000),
    ).rejects.toMatchObject({ code: "INVALID_FRAME" });
  });

  it("keeps a no-op error listener attached during teardown so late socket errors do not crash", async () => {
    const fakeSocket = new EventEmitter() as EventEmitter & {
      destroyed: boolean;
      write: ReturnType<typeof vi.fn>;
      destroy: ReturnType<typeof vi.fn>;
    };
    fakeSocket.destroyed = false;
    fakeSocket.write = vi.fn();
    fakeSocket.destroy = vi.fn(() => {
      fakeSocket.destroyed = true;
      // Simulate late EPIPE/ECONNRESET emitted inside/after destroy().
      fakeSocket.emit("error", Object.assign(new Error("late EPIPE"), { code: "EPIPE" }));
    });

    const connectSpy = vi
      .spyOn(net, "createConnection")
      .mockReturnValueOnce(fakeSocket as unknown as net.Socket);
    try {
      const req = sampleRequest({ request_id: "req-teardown" });
      const promise = sendSupervisorRequest(testPipeName("teardown"), req, 2000);
      fakeSocket.emit("connect");
      fakeSocket.emit("data", encodeRuntimeFrame(sampleResponse({ request_id: "req-teardown" })));
      const resp = await promise;
      expect(resp.request_id).toBe("req-teardown");
      expect(fakeSocket.destroy).toHaveBeenCalledTimes(1);
      // Verify late errors after destroy also remain safely handled.
      expect(() =>
        fakeSocket.emit("error", Object.assign(new Error("late ECONNRESET"), { code: "ECONNRESET" })),
      ).not.toThrow();
    } finally {
      connectSpy.mockRestore();
    }
  });

  it("rejects remote UNC pipe names on win32 to prevent NTLM/SMB leaks", async () => {
    if (process.platform !== "win32") return;
    await expect(
      sendSupervisorRequest("\\\\attacker\\pipe\\foo", sampleRequest(), 1000),
    ).rejects.toMatchObject({ code: "CONNECTION_ERROR" });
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

describe("runSupervisorProbeOnce", () => {
  afterEach(() => {
    vi.mocked(execFile).mockReset();
  });

  it("returns validated probe response JSON on success", async () => {
    const expected = sampleResponse();
    vi.mocked(execFile).mockImplementationOnce(((_file, _args, _opts, cb) => {
      const callback = cb as (err: Error | null, stdout: string, stderr: string) => void;
      callback(null, JSON.stringify(expected), "");
      return {} as ReturnType<typeof execFile>;
    }) as typeof execFile);

    const res = await runSupervisorProbeOnce("C:\\bin\\supervisor.exe", 5000);
    expect(res).toEqual(expected);
  });

  it("maps SIGTERM kill to TIMEOUT and non-SIGTERM kill to PROBE_FAILED with redacted stderr", async () => {
    const secret = "sk-1234567890abcdef1234";
    vi.mocked(execFile).mockImplementationOnce(((_file, _args, _opts, cb) => {
      const callback = cb as (err: Error | null, stdout: string, stderr: string) => void;
      const err = Object.assign(new Error("timed out"), { killed: true, signal: "SIGTERM" });
      callback(err, "", `probe failed with ${secret}`);
      return {} as ReturnType<typeof execFile>;
    }) as typeof execFile);

    await expect(runSupervisorProbeOnce("C:\\bin\\supervisor.exe", 100)).rejects.toMatchObject({
      code: "TIMEOUT",
    });

    vi.mocked(execFile).mockImplementationOnce(((_file, _args, _opts, cb) => {
      const callback = cb as (err: Error | null, stdout: string, stderr: string) => void;
      const err = Object.assign(new Error("oom killed"), { killed: true, signal: "SIGKILL" });
      callback(err, "", `crash token=${secret} C:\\Users\\alice\\app`);
      return {} as ReturnType<typeof execFile>;
    }) as typeof execFile);

    try {
      await runSupervisorProbeOnce("C:\\bin\\supervisor.exe", 100);
      expect.unreachable("should reject with PROBE_FAILED");
    } catch (error) {
      expect(error).toBeInstanceOf(RuntimeSupervisorError);
      const supErr = error as RuntimeSupervisorError;
      expect(supErr.code).toBe("PROBE_FAILED");
      expect(supErr.message).not.toContain(secret);
      expect(supErr.message).not.toContain("alice");
      expect(supErr.message).toContain("[REDACTED_TOKEN]");
      expect(supErr.message).toContain("<USER_DIR>");
    }
  });
});

describe("compareShadowProbe", () => {
  it("reports matched=true when Rust whpx/hcs probe aligns semantically with TS probe", () => {
    expect(compareShadowProbe(sampleTsProbe(), sampleResponse())).toEqual({
      matched: true,
      diffs: [],
    });

    // Daemon stopped does NOT imply WHPX capability is absent.
    expect(
      compareShadowProbe(
        sampleTsProbe({ state: "daemon-stopped", ready: false }),
        sampleResponse(),
      ),
    ).toEqual({ matched: true, diffs: [] });

    // HCS-only fallback host aligns with embedded-wsl2 ready=true.
    const hcsResp = sampleResponse({
      probe_snapshot: {
        ...sampleResponse().probe_snapshot!,
        whpx_available: false,
        hcs_status: "available",
        recommended_backend: "hcs",
      },
    });
    expect(compareShadowProbe(sampleTsProbe(), hcsResp)).toEqual({ matched: true, diffs: [] });
  });

  it("reports diffs for backend capability, virtualization mismatch, os_caption, arch, and missing snapshot", () => {
    const missing = compareShadowProbe(sampleTsProbe(), sampleResponse({ probe_snapshot: null }));
    expect(missing.matched).toBe(false);
    expect(missing.diffs.join(" ")).toContain("probe_snapshot");

    const noneResp = sampleResponse({
      probe_snapshot: {
        ...sampleResponse().probe_snapshot!,
        whpx_available: false,
        hcs_status: "unavailable",
        recommended_backend: "none",
      },
    });
    const mismatched = compareShadowProbe(
      sampleTsProbe({
        kind: "embedded-wsl2",
        ready: true,
        os_caption: "Microsoft Windows 10 Enterprise",
        arch: "arm64",
      }),
      noneResp,
    );
    expect(mismatched.matched).toBe(false);
    expect(mismatched.diffs).toHaveLength(4);
    expect(mismatched.diffs.join(" ")).toContain("recommended_backend");
    expect(mismatched.diffs.join(" ")).toContain("whpx_available");
    expect(mismatched.diffs.join(" ")).toContain("os_caption");
    expect(mismatched.diffs.join(" ")).toContain("arch");

    // Virtualization-disabled TS state mismatches Rust whpx_available=true.
    const virtMismatch = compareShadowProbe(
      sampleTsProbe({ state: "virtualization-disabled", ready: false }),
      sampleResponse(),
    );
    expect(virtMismatch.matched).toBe(false);
    expect(virtMismatch.diffs.join(" ")).toContain("recommended_backend");
    expect(virtMismatch.diffs.join(" ")).toContain("whpx_available");

    // Legacy non-Rust recommended_backend string is rejected.
    const invalidBackend = compareShadowProbe(
      sampleTsProbe(),
      sampleResponse({
        probe_snapshot: {
          ...sampleResponse().probe_snapshot!,
          recommended_backend: "embedded-wsl2",
        },
      }),
    );
    expect(invalidBackend.matched).toBe(false);
    expect(invalidBackend.diffs.join(" ")).toContain("recommended_backend invalid");

    // Missing/non-string required snapshot fields must report diffs instead of throwing.
    const malformedSnapshot = compareShadowProbe(
      sampleTsProbe(),
      sampleResponse({
        probe_snapshot: {
          ...sampleResponse().probe_snapshot!,
          arch: undefined as unknown as string,
          os_caption: undefined as unknown as string,
          whpx_available: "yes" as unknown as boolean,
          recommended_backend: 123 as unknown as string,
        },
      }),
    );
    expect(malformedSnapshot.matched).toBe(false);
    expect(malformedSnapshot.diffs.join(" ")).toContain("arch missing");
    expect(malformedSnapshot.diffs.join(" ")).toContain("os_caption missing");
    expect(malformedSnapshot.diffs.join(" ")).toContain("whpx_available invalid");
    expect(malformedSnapshot.diffs.join(" ")).toContain("recommended_backend invalid");
  });
});

describe("diagnostics redaction (AUD-20)", () => {
  it("exports bundle size cap and retention constants", () => {
    expect(DIAGNOSTIC_BUNDLE_MAX_BYTES).toBe(50 * 1024 * 1024);
    expect(DIAGNOSTIC_RETENTION_DAYS).toBe(14);
  });

  it("scrubs secrets, PEM keys, SIDs, user profile paths, emails, and URL query strings", () => {
    const slackB = `${["xox", "b"].join("")}-12345-67890-abc`;
    const slackP = `${["xox", "p"].join("")}-12345-67890-xyz`;
    const slackA = `${["xox", "a"].join("")}-12345-67890-aaa`;
    const slackR = `${["xox", "r"].join("")}-12345-67890-rrr`;
    const slackS = `${["xox", "s"].join("")}-12345-67890-sss`;
    const fakeGoogleKey = `${["AI", "za"].join("")}${"SyA1234567890abcdefghijklmnopqr_123"}`;
    const fakeJwt = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.sig_secret_value123";
    const pem =
      "-----BEGIN RSA PRIVATE KEY-----\nMIIEowIBAAKCAQEAv3rY\nSUPERSECRETBODY\n-----END RSA PRIVATE KEY-----";
    const raw = [
      "openai=sk-1234567890abcdef",
      "prefixed=MY_KEY_sk-9999999999abcdef",
      "gh=ghp_1234567890abcdef",
      "gho=gho_1234567890abcdef",
      "ghu=ghu_1234567890abcdef",
      "ghs=ghs_1234567890abcdef",
      "ghr=ghr_1234567890abcdef",
      "pat=github_pat_12345678_abcdefg",
      "aws=AKIAIOSFODNN7EXAMPLE",
      "sts=ASIAIOSFODNN7EXAMPLE",
      `gcp=${fakeGoogleKey}`,
      `slackb=${slackB}`,
      `slackp=${slackP}`,
      `slacka=${slackA}`,
      `slackr=${slackR}`,
      `slacks=${slackS}`,
      "auth=Bearer eyJhbGciOiJIUzI1NiJ9.secret.sig",
      "basic=Basic dXNlcjpwYXNz",
      `jwt=${fakeJwt}`,
      pem,
      "sid=S-1-5-21-3623811015-3361044348-30300820-1013",
      "path=C:\\Users\\alice.smith\\AppData\\Local\\theFactory\\config.json",
      "fwd=C:/Users/bob.jones/secret.env",
      "unc=\\\\filesrv\\c$\\Users\\carol\\docs\\a.txt",
      "posix=/home/dave/.config/app.json",
      "email=alice.smith@example.com",
      "url=https://api.example.com/v1/missions?api_key=topsecret&foo=bar",
      "db=postgres://admin:superpass@127.0.0.1:5432/thefactory?sslmode=require",
      "cache=redis://:redissecret@127.0.0.1:6379/0",
      "httpsuser=https://user:pass123@example.com/private",
      "rel=/api/local/preview?token=xyz999",
    ].join("\n");

    const redacted = redactDiagnosticText(raw);

    for (const forbidden of [
      "sk-1234567890abcdef",
      "sk-9999999999abcdef",
      "ghp_1234567890abcdef",
      "gho_1234567890abcdef",
      "ghu_1234567890abcdef",
      "ghs_1234567890abcdef",
      "ghr_1234567890abcdef",
      "github_pat_12345678_abcdefg",
      "AKIAIOSFODNN7EXAMPLE",
      "ASIAIOSFODNN7EXAMPLE",
      fakeGoogleKey,
      slackB,
      slackP,
      slackA,
      slackR,
      slackS,
      "eyJhbGciOiJIUzI1NiJ9.secret.sig",
      "dXNlcjpwYXNz",
      fakeJwt,
      "SUPERSECRETBODY",
      "BEGIN RSA PRIVATE KEY",
      "S-1-5-21-3623811015",
      "alice.smith",
      "bob.jones",
      "carol",
      "/home/dave",
      "api_key=topsecret",
      "admin:superpass",
      "redissecret",
      "user:pass123",
      "token=xyz999",
    ]) {
      expect(redacted).not.toContain(forbidden);
    }

    expect(redacted).toContain("<USER_DIR>\\AppData\\Local\\theFactory\\config.json");
    expect(redacted).toContain("fwd=<USER_DIR>/secret.env");
    expect(redacted).toContain("unc=<USER_DIR>\\docs\\a.txt");
    expect(redacted).toContain("posix=<USER_DIR>/.config/app.json");
    expect(redacted).toContain("https://api.example.com/v1/missions?<redacted>");
    expect(redacted).toContain("postgres://[REDACTED_CREDENTIALS]@127.0.0.1:5432/thefactory?<redacted>");
    expect(redacted).toContain("redis://[REDACTED_CREDENTIALS]@127.0.0.1:6379/0");
    expect(redacted).toContain("https://[REDACTED_CREDENTIALS]@example.com/private");
    expect(redacted).toContain("/api/local/preview?<redacted>");
    expect(redacted).toContain("Bearer [REDACTED_TOKEN]");
    expect(redacted).toContain("Basic [REDACTED_TOKEN]");
    expect(redacted).toContain("[REDACTED_PRIVATE_KEY]");
    expect(redacted).toContain("[REDACTED_SID]");
    expect(redacted).toContain("[REDACTED_EMAIL]");

    // JSON bearer redaction must leave valid JSON intact.
    const jsonRaw = JSON.stringify({
      auth: "Bearer abc.def.ghi",
      winPath: "C:\\Users\\eve\\secret.json",
      ok: true,
    });
    const jsonRedacted = redactDiagnosticText(jsonRaw);
    const parsed = JSON.parse(jsonRedacted) as Record<string, unknown>;
    expect(parsed.auth).toBe("Bearer [REDACTED_TOKEN]");
    expect(parsed.winPath).toBe("<USER_DIR>\\secret.json");
    expect(parsed.ok).toBe(true);

    // Unterminated PEM block fails closed (redacts to EOF).
    const unterminated = "before\n-----BEGIN PRIVATE KEY-----\nLEAKED_TAIL_MATERIAL\nmore";
    const unterminatedRedacted = redactDiagnosticText(unterminated);
    expect(unterminatedRedacted).toBe("before\n[REDACTED_PRIVATE_KEY]");
    expect(unterminatedRedacted).not.toContain("LEAKED_TAIL_MATERIAL");

    // PGP PRIVATE KEY BLOCK is redacted cleanly (built dynamically).
    const pgpLabel = ["PGP", "PRIVATE", "KEY", "BLOCK"].join(" ");
    const pgpBlock = `-----BEGIN ${pgpLabel}-----\nSECRET_PGP_BODY\n-----END ${pgpLabel}-----`;
    const pgpRedacted = redactDiagnosticText(`prefix ${pgpBlock} suffix`);
    expect(pgpRedacted).toBe("prefix [REDACTED_PRIVATE_KEY] suffix");
    expect(pgpRedacted).not.toContain("SECRET_PGP_BODY");

    // Escaped quote inside JSON URL keeps JSON valid.
    const escapedQuoteJson = '{"k":"see https://a.b?x=1\\" more"}';
    const escapedQuoteRedacted = redactDiagnosticText(escapedQuoteJson);
    expect(escapedQuoteRedacted).not.toContain("x=1");
    expect(JSON.parse(escapedQuoteRedacted)).toEqual({
      k: 'see https://a.b?<redacted>" more',
    });

    // file:/// URL redacts query string BEFORE user dir placeholder replacement.
    const fileUrlRedacted = redactDiagnosticText("file:///C:/Users/alice?token=secret");
    expect(fileUrlRedacted).not.toContain("alice");
    expect(fileUrlRedacted).not.toContain("secret");
    expect(fileUrlRedacted).toBe("file:///<USER_DIR>?<redacted>");

    // JSON-escaped scheme:\/\/ and \/ relative paths plus non-leading-slash relative paths.
    const jsonEscapedUrl = redactDiagnosticText(
      '{"u":"https:\\/\\/user:pw@api.example.com\\/v1\\/items?token=s1","r":"\\/api\\/v1\\/x?token=s2","n":"api/v1/items?token=s3"}',
    );
    expect(jsonEscapedUrl).not.toContain("user:pw");
    expect(jsonEscapedUrl).not.toContain("token=s1");
    expect(jsonEscapedUrl).not.toContain("token=s2");
    expect(jsonEscapedUrl).not.toContain("token=s3");
    expect(JSON.parse(jsonEscapedUrl)).toEqual({
      u: "https://[REDACTED_CREDENTIALS]@api.example.com/v1/items?<redacted>",
      r: "/api/v1/x?<redacted>",
      n: "api/v1/items?<redacted>",
    });
  });

  it("completes in linear time (<50ms) on 50k-char adversarial ReDoS inputs", () => {
    const slashPayload = "/".repeat(50_000);
    const dotPayload = "a.b.".repeat(12_500);
    const pemPayload = "-----BEGIN PRIVATE KEY-----".repeat(2_000);

    for (const payload of [slashPayload, dotPayload, pemPayload]) {
      const start = performance.now();
      const out = redactDiagnosticText(payload);
      const elapsed = performance.now() - start;
      expect(elapsed).toBeLessThan(50);
      expect(out.length).toBeGreaterThan(0);
    }
  });

  it("recursively redacts payloads, keys, Error cause/code, built-ins, DAG siblings, and cycles", () => {
    const shared = { path: "D:\\Users\\shared\\file.txt" };
    const rootCause = new Error("root sk-1111222233334444");
    const errWithCause = Object.assign(new Error("outer bob@example.com", { cause: rootCause }), {
      code: "EACCES",
    });
    const payload: Record<string, unknown> = {
      msg: "Failed for bob@example.com with sk-abcdefgh1234",
      "secret_sk-1234567890": "value",
      nested: [{ path: "D:\\Users\\bob\\secret.txt", sid: "S-1-5-18" }],
      left: shared,
      right: shared,
      err: errWithCause,
      when: new Date("2027-01-02T03:04:05.000Z"),
      endpoint: new URL("https://admin:pw@example.com/api?key=abc"),
      pattern: /sk-1234567890/i,
      tags: new Set(["alice@example.com"]),
      kv: new Map([["sk-1234567890", "bob@example.com"]]),
      raw: Buffer.from("secret-bytes"),
      ok: true,
      code: 500,
    };
    payload.self = payload;

    const redacted = redactDiagnosticPayload(payload) as Record<string, unknown>;
    expect(redacted.msg).not.toContain("bob@example.com");
    expect(redacted.msg).not.toContain("sk-abcdefgh1234");
    expect(Object.keys(redacted)).not.toContain("secret_sk-1234567890");
    expect(Object.keys(redacted)).toContain("secret_[REDACTED_TOKEN]");
    expect((redacted.nested as Array<Record<string, string>>)[0].path).toBe(
      "<USER_DIR>\\secret.txt",
    );
    expect((redacted.nested as Array<Record<string, string>>)[0].sid).toBe("[REDACTED_SID]");
    // Shared DAG siblings must NOT be reported as [CIRCULAR].
    expect(redacted.left).toEqual({ path: "<USER_DIR>\\file.txt" });
    expect(redacted.right).toEqual({ path: "<USER_DIR>\\file.txt" });
    expect(redacted.self).toBe("[CIRCULAR]");

    const redactedErr = redacted.err as Record<string, unknown>;
    expect(redactedErr.code).toBe("EACCES");
    expect((redactedErr.cause as Record<string, unknown>).message).toBe("root [REDACTED_TOKEN]");

    expect(redacted.when).toBe("2027-01-02T03:04:05.000Z");
    expect(redacted.endpoint).toBe("https://[REDACTED_CREDENTIALS]@example.com/api?<redacted>");
    expect(redacted.pattern).toBe("/[REDACTED_TOKEN]/i");
    expect(redacted.tags).toEqual(["[REDACTED_EMAIL]"]);
    expect(redacted.kv).toEqual([["[REDACTED_TOKEN]", "[REDACTED_EMAIL]"]]);
    expect(redacted.raw).toBe("[BUFFER:12 bytes]");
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

import { execFile } from "node:child_process";
import net from "node:net";

import {
  RUNTIME_MAX_FRAME_BYTES,
  RUNTIME_PIPE_PREFIX,
  RUNTIME_PROTOCOL_MAJOR,
  type RuntimeRequest,
  type RuntimeResponse,
} from "../app/lib/types/runtime.gen";
import type { RuntimeProbeResult } from "./runtime-provider";

const INSTALLATION_ID_RE = /^[a-zA-Z0-9][a-zA-Z0-9._-]{0,63}$/;
const FRAME_HEADER_BYTES = 4;

export type RuntimeSupervisorErrorCode =
  | "PAYLOAD_TOO_LARGE"
  | "INVALID_FRAME"
  | "UNSUPPORTED_PROTOCOL_VERSION"
  | "INVALID_INSTALL_ID"
  | "INVALID_REQUEST"
  | "INVALID_RESPONSE"
  | "TIMEOUT"
  | "CONNECTION_ERROR"
  | "PROBE_FAILED";

export class RuntimeSupervisorError extends Error {
  readonly code: RuntimeSupervisorErrorCode;

  constructor(code: RuntimeSupervisorErrorCode, message: string, options?: { cause?: unknown }) {
    super(message, options);
    this.name = "RuntimeSupervisorError";
    this.code = code;
  }
}

/**
 * Strangler-Fig feature gate for delegating container runtime operations to the
 * Rust supervisor service. Default OFF until shadow-mode parity is verified.
 */
export function isRustSupervisorEnabled(env: NodeJS.ProcessEnv = process.env): boolean {
  return env.THEFACTORY_USE_RUST_SUPERVISOR === "1";
}

export function defaultSupervisorPipeName(installId: string): string {
  if (typeof installId !== "string" || !INSTALLATION_ID_RE.test(installId)) {
    throw new RuntimeSupervisorError(
      "INVALID_INSTALL_ID",
      "Installation ID does not match the allowed runtime pipe pattern.",
    );
  }
  return `${RUNTIME_PIPE_PREFIX}${installId}`;
}

export function encodeRuntimeFrame(msg: RuntimeRequest | RuntimeResponse): Buffer {
  let serialized: string;
  try {
    serialized = JSON.stringify(msg);
  } catch (error) {
    throw new RuntimeSupervisorError(
      "INVALID_REQUEST",
      "Unable to serialize runtime IPC message.",
      { cause: error },
    );
  }
  if (typeof serialized !== "string") {
    throw new RuntimeSupervisorError(
      "INVALID_REQUEST",
      "Runtime IPC message did not serialize to JSON.",
    );
  }
  const body = Buffer.from(serialized, "utf-8");
  if (body.byteLength === 0) {
    throw new RuntimeSupervisorError("INVALID_FRAME", "Runtime IPC frame body cannot be empty.");
  }
  if (body.byteLength > RUNTIME_MAX_FRAME_BYTES) {
    throw new RuntimeSupervisorError(
      "PAYLOAD_TOO_LARGE",
      `Runtime IPC frame size ${body.byteLength} exceeds max ${RUNTIME_MAX_FRAME_BYTES} bytes.`,
    );
  }
  const frame = Buffer.allocUnsafe(FRAME_HEADER_BYTES + body.byteLength);
  frame.writeUInt32BE(body.byteLength, 0);
  body.copy(frame, FRAME_HEADER_BYTES);
  return frame;
}

export function decodeRuntimeFrame<T = RuntimeResponse>(buf: Buffer): T {
  if (!Buffer.isBuffer(buf) || buf.byteLength < FRAME_HEADER_BYTES) {
    throw new RuntimeSupervisorError(
      "INVALID_FRAME",
      "Runtime IPC frame is shorter than the 4-byte length prefix.",
    );
  }
  const declaredLength = buf.readUInt32BE(0);
  if (declaredLength === 0) {
    throw new RuntimeSupervisorError("INVALID_FRAME", "Runtime IPC frame length cannot be zero.");
  }
  if (declaredLength > RUNTIME_MAX_FRAME_BYTES) {
    throw new RuntimeSupervisorError(
      "PAYLOAD_TOO_LARGE",
      `Runtime IPC frame length ${declaredLength} exceeds max ${RUNTIME_MAX_FRAME_BYTES} bytes.`,
    );
  }
  const expectedTotal = FRAME_HEADER_BYTES + declaredLength;
  if (buf.byteLength < expectedTotal) {
    throw new RuntimeSupervisorError(
      "INVALID_FRAME",
      `Runtime IPC frame is truncated (expected ${expectedTotal} bytes, received ${buf.byteLength}).`,
    );
  }
  if (buf.byteLength > expectedTotal) {
    throw new RuntimeSupervisorError(
      "INVALID_FRAME",
      `Runtime IPC frame contains trailing bytes (expected ${expectedTotal} bytes, received ${buf.byteLength}).`,
    );
  }
  const bodyText = buf.subarray(FRAME_HEADER_BYTES, expectedTotal).toString("utf-8");
  let parsed: unknown;
  try {
    parsed = JSON.parse(bodyText);
  } catch (error) {
    throw new RuntimeSupervisorError("INVALID_FRAME", "Runtime IPC frame body is not valid JSON.", {
      cause: error,
    });
  }
  if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
    throw new RuntimeSupervisorError(
      "INVALID_RESPONSE",
      "Runtime IPC frame payload must be a JSON object.",
    );
  }
  return parsed as T;
}

export function validateResponseVersion(resp: unknown): RuntimeResponse {
  if (!resp || typeof resp !== "object" || Array.isArray(resp)) {
    throw new RuntimeSupervisorError(
      "INVALID_RESPONSE",
      "Runtime IPC response must be a JSON object.",
    );
  }
  const candidate = resp as Partial<RuntimeResponse>;
  if (candidate.protocol_major !== RUNTIME_PROTOCOL_MAJOR) {
    throw new RuntimeSupervisorError(
      "UNSUPPORTED_PROTOCOL_VERSION",
      `Unsupported runtime protocol major version: ${String(candidate.protocol_major)} (expected ${RUNTIME_PROTOCOL_MAJOR}).`,
    );
  }
  return resp as RuntimeResponse;
}

export async function sendSupervisorRequest(
  pipeName: string,
  request: RuntimeRequest,
  timeoutMs = 5_000,
): Promise<RuntimeResponse> {
  if (typeof pipeName !== "string" || pipeName.trim().length === 0 || pipeName.includes("\0")) {
    throw new RuntimeSupervisorError(
      "CONNECTION_ERROR",
      "Supervisor pipe name must be a non-empty string without null bytes.",
    );
  }
  if (!Number.isFinite(timeoutMs) || timeoutMs <= 0) {
    throw new RuntimeSupervisorError(
      "INVALID_REQUEST",
      "Supervisor request timeoutMs must be a positive finite number.",
    );
  }

  const outboundFrame = encodeRuntimeFrame(request);

  return new Promise<RuntimeResponse>((resolve, reject) => {
    let settled = false;
    let totalBytes = 0;
    let expectedLength: number | null = null;
    const chunks: Buffer[] = [];
    let socket: net.Socket | null = null;

    const finish = (outcome: { ok: true; value: RuntimeResponse } | { ok: false; error: RuntimeSupervisorError }) => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      if (socket && !socket.destroyed) {
        socket.removeAllListeners();
        socket.destroy();
      }
      if (outcome.ok) {
        resolve(outcome.value);
      } else {
        reject(outcome.error);
      }
    };

    const timer = setTimeout(() => {
      finish({
        ok: false,
        error: new RuntimeSupervisorError(
          "TIMEOUT",
          `Supervisor request timed out after ${timeoutMs}ms.`,
        ),
      });
    }, timeoutMs);

    try {
      socket = net.createConnection(pipeName);
    } catch (error) {
      finish({
        ok: false,
        error: new RuntimeSupervisorError(
          "CONNECTION_ERROR",
          "Failed to connect to runtime supervisor pipe.",
          { cause: error },
        ),
      });
      return;
    }

    socket.once("connect", () => {
      socket?.write(outboundFrame);
    });

    socket.on("data", (chunk: Buffer | string) => {
      const buf = Buffer.isBuffer(chunk) ? chunk : Buffer.from(chunk, "utf-8");
      chunks.push(buf);
      totalBytes += buf.byteLength;

      if (expectedLength === null && totalBytes >= FRAME_HEADER_BYTES) {
        const header = Buffer.concat(chunks, totalBytes).subarray(0, FRAME_HEADER_BYTES);
        const declared = header.readUInt32BE(0);
        if (declared === 0) {
          finish({
            ok: false,
            error: new RuntimeSupervisorError(
              "INVALID_FRAME",
              "Runtime IPC response frame length cannot be zero.",
            ),
          });
          return;
        }
        if (declared > RUNTIME_MAX_FRAME_BYTES) {
          finish({
            ok: false,
            error: new RuntimeSupervisorError(
              "PAYLOAD_TOO_LARGE",
              `Runtime IPC response frame length ${declared} exceeds max ${RUNTIME_MAX_FRAME_BYTES} bytes.`,
            ),
          });
          return;
        }
        expectedLength = declared;
      }

      if (expectedLength !== null && totalBytes >= FRAME_HEADER_BYTES + expectedLength) {
        const combined = Buffer.concat(chunks, totalBytes);
        try {
          const decoded = decodeRuntimeFrame<unknown>(combined);
          const validated = validateResponseVersion(decoded);
          finish({ ok: true, value: validated });
        } catch (error) {
          finish({
            ok: false,
            error:
              error instanceof RuntimeSupervisorError
                ? error
                : new RuntimeSupervisorError(
                    "INVALID_RESPONSE",
                    "Failed to decode runtime supervisor response.",
                    { cause: error },
                  ),
          });
        }
      }
    });

    socket.once("error", (error) => {
      finish({
        ok: false,
        error: new RuntimeSupervisorError(
          "CONNECTION_ERROR",
          `Runtime supervisor pipe error: ${error.message}`,
          { cause: error },
        ),
      });
    });

    socket.once("end", () => {
      if (!settled) {
        finish({
          ok: false,
          error: new RuntimeSupervisorError(
            "INVALID_FRAME",
            "Runtime supervisor closed the connection before sending a complete frame.",
          ),
        });
      }
    });

    socket.once("close", () => {
      if (!settled) {
        finish({
          ok: false,
          error: new RuntimeSupervisorError(
            "CONNECTION_ERROR",
            "Runtime supervisor connection closed before a response was received.",
          ),
        });
      }
    });
  });
}

export async function runSupervisorProbeOnce(
  supervisorExePath: string,
  timeoutMs = 10_000,
): Promise<RuntimeResponse> {
  if (
    typeof supervisorExePath !== "string" ||
    supervisorExePath.trim().length === 0 ||
    supervisorExePath.includes("\0")
  ) {
    throw new RuntimeSupervisorError(
      "INVALID_REQUEST",
      "Supervisor executable path must be a non-empty string without null bytes.",
    );
  }
  if (!Number.isFinite(timeoutMs) || timeoutMs <= 0) {
    throw new RuntimeSupervisorError(
      "INVALID_REQUEST",
      "Supervisor probe timeoutMs must be a positive finite number.",
    );
  }

  return new Promise<RuntimeResponse>((resolve, reject) => {
    execFile(
      supervisorExePath,
      ["--probe-json"],
      {
        timeout: timeoutMs,
        windowsHide: true,
        shell: false,
        maxBuffer: RUNTIME_MAX_FRAME_BYTES,
        encoding: "utf-8",
      },
      (error, stdout, stderr) => {
        if (error) {
          const isTimeout = Boolean((error as { killed?: boolean }).killed);
          reject(
            new RuntimeSupervisorError(
              isTimeout ? "TIMEOUT" : "PROBE_FAILED",
              `Supervisor probe failed: ${stderr?.trim() || error.message}`,
              { cause: error },
            ),
          );
          return;
        }
        const trimmed = stdout.trim();
        if (!trimmed) {
          reject(
            new RuntimeSupervisorError(
              "INVALID_RESPONSE",
              "Supervisor --probe-json produced empty output.",
            ),
          );
          return;
        }
        let parsed: unknown;
        try {
          parsed = JSON.parse(trimmed);
        } catch (parseError) {
          reject(
            new RuntimeSupervisorError(
              "INVALID_RESPONSE",
              "Supervisor --probe-json output is not valid JSON.",
              { cause: parseError },
            ),
          );
          return;
        }
        try {
          resolve(validateResponseVersion(parsed));
        } catch (versionError) {
          reject(versionError);
        }
      },
    );
  });
}

export type ShadowProbeInput = RuntimeProbeResult & {
  os_caption?: string;
  arch?: string;
};

export type ShadowProbeComparison = {
  matched: boolean;
  diffs: string[];
};

function normalizeArch(value: string): string {
  const lower = value.trim().toLowerCase();
  if (lower === "x86_64" || lower === "amd64") return "x64";
  if (lower === "aarch64") return "arm64";
  return lower;
}

/**
 * Strangler-Fig shadow-mode comparator between the legacy TypeScript probe
 * result and the Rust supervisor probe response. Requires 0 unexplained diffs.
 */
export function compareShadowProbe(
  tsProbe: ShadowProbeInput,
  rustResponse: RuntimeResponse,
): ShadowProbeComparison {
  const diffs: string[] = [];

  if (rustResponse.protocol_major !== RUNTIME_PROTOCOL_MAJOR) {
    diffs.push(
      `protocol_major mismatch: expected=${RUNTIME_PROTOCOL_MAJOR} rust=${String(rustResponse.protocol_major)}`,
    );
  }
  if (rustResponse.status !== "ok") {
    diffs.push(`status mismatch: expected=ok rust=${rustResponse.status}`);
  }

  const snapshot = rustResponse.probe_snapshot;
  if (!snapshot) {
    diffs.push("probe_snapshot missing in rust response");
    return { matched: false, diffs };
  }

  if (snapshot.recommended_backend !== tsProbe.kind) {
    diffs.push(
      `recommended_backend mismatch: ts=${tsProbe.kind} rust=${snapshot.recommended_backend}`,
    );
  }

  if (snapshot.whpx_available !== tsProbe.ready) {
    diffs.push(
      `whpx_available/ready mismatch: ts=${String(tsProbe.ready)} rust=${String(snapshot.whpx_available)}`,
    );
  }

  if (typeof tsProbe.os_caption === "string") {
    if (snapshot.os_caption !== tsProbe.os_caption) {
      diffs.push(`os_caption mismatch: ts=${tsProbe.os_caption} rust=${snapshot.os_caption}`);
    }
  } else if (!snapshot.os_caption || snapshot.os_caption.trim().length === 0) {
    diffs.push("os_caption missing in rust probe_snapshot");
  }

  if (typeof tsProbe.arch === "string") {
    if (normalizeArch(snapshot.arch) !== normalizeArch(tsProbe.arch)) {
      diffs.push(`arch mismatch: ts=${tsProbe.arch} rust=${snapshot.arch}`);
    }
  } else if (!snapshot.arch || snapshot.arch.trim().length === 0) {
    diffs.push("arch missing in rust probe_snapshot");
  }

  return {
    matched: diffs.length === 0,
    diffs,
  };
}

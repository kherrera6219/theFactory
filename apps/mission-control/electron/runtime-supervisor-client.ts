import { execFile } from "node:child_process";
import net from "node:net";

import {
  RUNTIME_MAX_FRAME_BYTES,
  RUNTIME_PIPE_PREFIX,
  RUNTIME_PROTOCOL_MAJOR,
  type RuntimeErrorCode,
  type RuntimeRequest,
  type RuntimeResponse,
  type RuntimeResponseStatus,
  type RuntimeState,
} from "../app/lib/types/runtime.gen";
import { redactDiagnosticText } from "./diagnostics";
import type { RuntimeProbeResult } from "./runtime-provider";

const INSTALLATION_ID_RE = /^[a-zA-Z0-9][a-zA-Z0-9._-]{0,63}$/;
const FRAME_HEADER_BYTES = 4;
const MAX_PROGRESS_FRAMES = 1024;
const WIN32_PIPE_PREFIX = "\\\\.\\pipe\\";
const UTF8_DECODER = new TextDecoder("utf-8", { fatal: true });

const VALID_RESPONSE_STATUSES = new Set<RuntimeResponseStatus>([
  "ok",
  "progress",
  "error",
  "rejected_version",
]);
const VALID_RUNTIME_STATES = new Set<RuntimeState>([
  "uninstalled",
  "stopped",
  "probing",
  "starting",
  "running",
  "degraded",
  "stopping",
  "repairing",
  "error",
]);
const VALID_ERROR_CODES = new Set<RuntimeErrorCode>([
  "none",
  "unsupported_protocol_version",
  "invalid_request",
  "payload_too_large",
  "unauthorized_caller",
  "ownership_lock_conflict",
  "stale_fencing_epoch",
  "virtualization_disabled",
  "policy_denied",
  "installation_mismatch",
  "port_conflict",
  "disk_exhausted",
  "digest_mismatch",
  "retry_budget_exhausted",
  "internal_error",
]);
const RUST_RECOMMENDED_BACKENDS = new Set(["whpx", "hcs", "none"]);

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

function decodeRuntimeBody<T = RuntimeResponse>(body: Buffer): T {
  let bodyText: string;
  try {
    bodyText = UTF8_DECODER.decode(body);
  } catch (error) {
    throw new RuntimeSupervisorError(
      "INVALID_FRAME",
      "Runtime IPC frame body is not valid UTF-8.",
      { cause: error },
    );
  }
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
  return decodeRuntimeBody<T>(buf.subarray(FRAME_HEADER_BYTES, expectedTotal));
}

export function validateResponseVersion(
  resp: unknown,
  expectedCorrelation?: { request_id: string; installation_id: string },
): RuntimeResponse {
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
  if (
    typeof candidate.request_id !== "string" ||
    candidate.request_id.length === 0 ||
    typeof candidate.installation_id !== "string" ||
    candidate.installation_id.length === 0
  ) {
    throw new RuntimeSupervisorError(
      "INVALID_RESPONSE",
      "Runtime IPC response is missing required request_id or installation_id.",
    );
  }
  if (
    typeof candidate.fencing_epoch !== "number" ||
    !Number.isInteger(candidate.fencing_epoch) ||
    candidate.fencing_epoch < 0
  ) {
    throw new RuntimeSupervisorError(
      "INVALID_RESPONSE",
      "Runtime IPC response has invalid or missing fencing_epoch.",
    );
  }
  if (
    typeof candidate.status !== "string" ||
    !VALID_RESPONSE_STATUSES.has(candidate.status as RuntimeResponseStatus)
  ) {
    throw new RuntimeSupervisorError(
      "INVALID_RESPONSE",
      `Runtime IPC response has invalid or missing status: ${String(candidate.status)}.`,
    );
  }
  if (
    typeof candidate.state !== "string" ||
    !VALID_RUNTIME_STATES.has(candidate.state as RuntimeState)
  ) {
    throw new RuntimeSupervisorError(
      "INVALID_RESPONSE",
      `Runtime IPC response has invalid or missing state: ${String(candidate.state)}.`,
    );
  }
  if (
    typeof candidate.error_code !== "string" ||
    !VALID_ERROR_CODES.has(candidate.error_code as RuntimeErrorCode)
  ) {
    throw new RuntimeSupervisorError(
      "INVALID_RESPONSE",
      `Runtime IPC response has invalid or missing error_code: ${String(candidate.error_code)}.`,
    );
  }
  if (typeof candidate.retryable !== "boolean") {
    throw new RuntimeSupervisorError(
      "INVALID_RESPONSE",
      "Runtime IPC response is missing boolean retryable field.",
    );
  }
  if (
    !Array.isArray(candidate.diagnostics) ||
    !candidate.diagnostics.every((entry) => typeof entry === "string")
  ) {
    throw new RuntimeSupervisorError(
      "INVALID_RESPONSE",
      "Runtime IPC response diagnostics must be an array of strings.",
    );
  }
  if (expectedCorrelation) {
    if (candidate.request_id !== expectedCorrelation.request_id) {
      throw new RuntimeSupervisorError(
        "INVALID_RESPONSE",
        `Runtime IPC response request_id mismatch (expected ${expectedCorrelation.request_id}, received ${candidate.request_id}).`,
      );
    }
    if (candidate.installation_id !== expectedCorrelation.installation_id) {
      throw new RuntimeSupervisorError(
        "INVALID_RESPONSE",
        `Runtime IPC response installation_id mismatch (expected ${expectedCorrelation.installation_id}, received ${candidate.installation_id}).`,
      );
    }
  }
  return resp as RuntimeResponse;
}

export interface SendSupervisorRequestOptions {
  onProgress?: (response: RuntimeResponse) => void;
}

export async function sendSupervisorRequest(
  pipeName: string,
  request: RuntimeRequest,
  timeoutMs = 5_000,
  options?: SendSupervisorRequestOptions,
): Promise<RuntimeResponse> {
  if (typeof pipeName !== "string" || pipeName.trim().length === 0 || pipeName.includes("\0")) {
    throw new RuntimeSupervisorError(
      "CONNECTION_ERROR",
      "Supervisor pipe name must be a non-empty string without null bytes.",
    );
  }
  if (process.platform === "win32" && !pipeName.startsWith(WIN32_PIPE_PREFIX)) {
    throw new RuntimeSupervisorError(
      "CONNECTION_ERROR",
      "Supervisor pipe name on Windows must start with \\\\.\\pipe\\.",
    );
  }
  if (!Number.isFinite(timeoutMs) || timeoutMs <= 0) {
    throw new RuntimeSupervisorError(
      "INVALID_REQUEST",
      "Supervisor request timeoutMs must be a positive finite number.",
    );
  }

  const outboundFrame = encodeRuntimeFrame(request);
  const expectedCorrelation = {
    request_id: request.request_id,
    installation_id: request.installation_id,
  };

  return new Promise<RuntimeResponse>((resolve, reject) => {
    let settled = false;
    const headerBuf = Buffer.allocUnsafe(FRAME_HEADER_BYTES);
    let headerFilled = 0;
    let expectedLength: number | null = null;
    let bodyBuf: Buffer | null = null;
    let bodyFilled = 0;
    let progressFrameCount = 0;
    let socket: net.Socket | null = null;

    const finish = (
      outcome: { ok: true; value: RuntimeResponse } | { ok: false; error: RuntimeSupervisorError },
    ) => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      if (socket) {
        socket.removeAllListeners("data");
        socket.removeAllListeners("connect");
        socket.removeAllListeners("end");
        socket.removeAllListeners("close");
        socket.removeAllListeners("error");
        // Keep a no-op error handler attached so late teardown errors
        // (EPIPE/ECONNRESET/ERR_STREAM_DESTROYED) never crash the main process.
        socket.on("error", () => {});
        if (!socket.destroyed) {
          socket.destroy();
        }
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
      if (settled) return;
      const buf = Buffer.isBuffer(chunk) ? chunk : Buffer.from(chunk, "utf-8");

      let offset = 0;
      while (offset < buf.byteLength && !settled) {
        if (expectedLength === null) {
          const need = FRAME_HEADER_BYTES - headerFilled;
          const take = Math.min(need, buf.byteLength - offset);
          buf.copy(headerBuf, headerFilled, offset, offset + take);
          headerFilled += take;
          offset += take;

          if (headerFilled < FRAME_HEADER_BYTES) {
            break;
          }

          const declared = headerBuf.readUInt32BE(0);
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
          bodyBuf = Buffer.allocUnsafe(declared);
          bodyFilled = 0;
        }

        if (expectedLength !== null && bodyBuf !== null) {
          const need = expectedLength - bodyFilled;
          const take = Math.min(need, buf.byteLength - offset);
          if (take > 0) {
            buf.copy(bodyBuf, bodyFilled, offset, offset + take);
            bodyFilled += take;
            offset += take;
          }

          if (bodyFilled < expectedLength) {
            break;
          }

          const completeBody = bodyBuf.subarray(0, expectedLength);
          headerFilled = 0;
          expectedLength = null;
          bodyBuf = null;
          bodyFilled = 0;

          let validated: RuntimeResponse;
          try {
            const decoded = decodeRuntimeBody<unknown>(completeBody);
            validated = validateResponseVersion(decoded, expectedCorrelation);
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
            return;
          }

          if (validated.status === "progress") {
            progressFrameCount += 1;
            if (progressFrameCount > MAX_PROGRESS_FRAMES) {
              finish({
                ok: false,
                error: new RuntimeSupervisorError(
                  "PAYLOAD_TOO_LARGE",
                  `Runtime IPC progress frame count exceeded max ${MAX_PROGRESS_FRAMES}.`,
                ),
              });
              return;
            }
            options?.onProgress?.(validated);
            continue;
          }
          finish({ ok: true, value: validated });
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
          const errInfo = error as { killed?: boolean; signal?: NodeJS.Signals | null };
          const isTimeout = errInfo.killed === true && errInfo.signal === "SIGTERM";
          const rawDetail = stderr?.trim() || error.message;
          const safeDetail = redactDiagnosticText(rawDetail);
          reject(
            new RuntimeSupervisorError(
              isTimeout ? "TIMEOUT" : "PROBE_FAILED",
              `Supervisor probe failed: ${safeDetail}`,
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
  whpx_available?: boolean;
  recommended_backend?: string;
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
  if (!snapshot || typeof snapshot !== "object" || Array.isArray(snapshot)) {
    diffs.push("probe_snapshot missing in rust response");
    return { matched: false, diffs };
  }

  // Rust collect_probe_snapshot emits host virtualization recommendation:
  // "whpx" | "hcs" | "none" (NOT the TS configured backend kind).
  if (
    typeof snapshot.recommended_backend !== "string" ||
    !RUST_RECOMMENDED_BACKENDS.has(snapshot.recommended_backend)
  ) {
    diffs.push(
      `recommended_backend invalid: rust=${String(snapshot.recommended_backend)} (expected whpx|hcs|none)`,
    );
  } else if (typeof tsProbe.recommended_backend === "string") {
    if (snapshot.recommended_backend !== tsProbe.recommended_backend) {
      diffs.push(
        `recommended_backend mismatch: ts=${tsProbe.recommended_backend} rust=${snapshot.recommended_backend}`,
      );
    }
  } else if (tsProbe.kind === "embedded-wsl2") {
    const rustHasVirt =
      snapshot.recommended_backend === "whpx" || snapshot.recommended_backend === "hcs";
    if (tsProbe.ready && !rustHasVirt) {
      diffs.push(
        `recommended_backend mismatch: ts=${tsProbe.kind} (ready=true) rust=${snapshot.recommended_backend}`,
      );
    } else if (tsProbe.state === "virtualization-disabled" && rustHasVirt) {
      diffs.push(
        `recommended_backend mismatch: ts_state=${tsProbe.state} rust=${snapshot.recommended_backend}`,
      );
    }
  }

  // Compare host virtualization capability separately from daemon readiness
  // (e.g. daemon-stopped / cli-missing / distro-missing do not imply no WHPX).
  if (typeof snapshot.whpx_available !== "boolean") {
    diffs.push(
      `whpx_available invalid: rust=${String(snapshot.whpx_available)} (expected boolean)`,
    );
  } else if (typeof tsProbe.whpx_available === "boolean") {
    if (snapshot.whpx_available !== tsProbe.whpx_available) {
      diffs.push(
        `whpx_available mismatch: ts=${String(tsProbe.whpx_available)} rust=${String(snapshot.whpx_available)}`,
      );
    }
  } else if (tsProbe.state === "virtualization-disabled") {
    if (snapshot.whpx_available) {
      diffs.push(`whpx_available mismatch: ts_state=${tsProbe.state} rust=true`);
    }
  } else if (
    tsProbe.kind === "embedded-wsl2" &&
    tsProbe.ready &&
    !snapshot.whpx_available &&
    snapshot.hcs_status !== "available"
  ) {
    diffs.push(
      `whpx_available/hcs capability mismatch: ts=ready rust whpx_available=false hcs_status=${String(snapshot.hcs_status)}`,
    );
  }

  if (typeof snapshot.os_caption !== "string" || snapshot.os_caption.trim().length === 0) {
    diffs.push("os_caption missing in rust probe_snapshot");
  } else if (typeof tsProbe.os_caption === "string" && snapshot.os_caption !== tsProbe.os_caption) {
    diffs.push(`os_caption mismatch: ts=${tsProbe.os_caption} rust=${snapshot.os_caption}`);
  }

  if (typeof snapshot.arch !== "string" || snapshot.arch.trim().length === 0) {
    diffs.push("arch missing in rust probe_snapshot");
  } else if (
    typeof tsProbe.arch === "string" &&
    normalizeArch(snapshot.arch) !== normalizeArch(tsProbe.arch)
  ) {
    diffs.push(`arch mismatch: ts=${tsProbe.arch} rust=${snapshot.arch}`);
  }

  return {
    matched: diffs.length === 0,
    diffs,
  };
}

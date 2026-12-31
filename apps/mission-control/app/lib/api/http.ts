import type { LiveStateStreamEvent } from "../types";
import type { ErrorResponseBody, FactoryErrorPayload } from "../types/api";

const DEFAULT_TIMEOUT_MS = 10_000;

// Browser and Electron both go through the Next.js /api/gateway proxy so the
// session cookie can inject x-api-key. Talking to :8100 directly 401s because
// the renderer has no operator key. Override only via NEXT_PUBLIC_API_PROXY_BASE_URL.
const getMissionApiBase = () => {
  if (typeof process !== "undefined" && process.env.NEXT_PUBLIC_API_PROXY_BASE_URL) {
    return process.env.NEXT_PUBLIC_API_PROXY_BASE_URL;
  }
  return "/api/gateway";
};

const missionApiBase = getMissionApiBase();

export class ApiError extends Error {
  statusCode: number;
  // Populated when the backend sends a Local-First standard error payload
  // ({ user_message, recovery_action, error_code }). Absent for plain errors.
  errorCode?: string;
  recoveryAction?: string;
  correlationId?: string;

  constructor(
    message: string,
    statusCode: number,
    extra?: { errorCode?: string; recoveryAction?: string; correlationId?: string },
  ) {
    super(message);
    this.statusCode = statusCode;
    this.errorCode = extra?.errorCode;
    this.recoveryAction = extra?.recoveryAction;
    this.correlationId = extra?.correlationId;
  }
}

type ParsedError = {
  message: string;
  errorCode?: string;
  recoveryAction?: string;
  correlationId?: string;
};

function normalizeApiErrorMessage(message: string): ParsedError {
  const normalized = message.trim();
  const lower = normalized.toLowerCase();

  if (lower.includes("x-api-key") || lower.includes("api key")) {
    return {
      message: "Mission Control is not authorized to read live runtime data.",
      recoveryAction:
        "Restart the local runtime stack and confirm INTERNAL_SERVICE_API_KEY is configured consistently for the gateway and orchestrator.",
      errorCode: "MISSION_CONTROL_API_KEY_REQUIRED",
    };
  }

  if (lower.includes("failed to fetch") || lower.includes("gateway is unavailable")) {
    return {
      message: "The local runtime gateway is not reachable.",
      recoveryAction:
        "Start the Docker runtime stack, verify http://localhost:8100/health, then retry.",
      errorCode: "LOCAL_RUNTIME_UNREACHABLE",
    };
  }

  if (lower.includes("orchestrator unavailable")) {
    return {
      message: "The orchestrator service is not reachable.",
      recoveryAction: "Wait for the runtime health checks to settle, then refresh this view.",
      errorCode: "ORCHESTRATOR_UNREACHABLE",
    };
  }

  return { message: normalized };
}

function withTimeout(timeoutMs: number): { signal: AbortSignal; cleanup: () => void } {
  const controller = new AbortController();
  const timeoutId = setTimeout(() => controller.abort(), timeoutMs);
  return {
    signal: controller.signal,
    cleanup: () => clearTimeout(timeoutId),
  };
}

export async function fetchWithTimeout(
  input: string,
  init?: RequestInit & { timeoutMs?: number },
): Promise<Response> {
  const { timeoutMs = DEFAULT_TIMEOUT_MS, ...requestInit } = init ?? {};
  const { signal, cleanup } = withTimeout(timeoutMs);
  try {
    return await fetch(input, {
      ...requestInit,
      cache: requestInit.cache ?? "no-store",
      signal: requestInit.signal ?? signal,
    });
  } finally {
    cleanup();
  }
}

function _extractFactoryUserPayload(detail: unknown): ParsedError | null {
  // Local-First standard user payload: { user_message, recovery_action, error_code }.
  if (detail && typeof detail === "object") {
    const candidate = detail as FactoryErrorPayload;
    if (typeof candidate.user_message === "string" && candidate.user_message.trim().length > 0) {
      return {
        message: candidate.user_message,
        errorCode: typeof candidate.error_code === "string" ? candidate.error_code : undefined,
        recoveryAction:
          typeof candidate.recovery_action === "string" ? candidate.recovery_action : undefined,
        correlationId:
          typeof candidate.correlation_id === "string" && candidate.correlation_id.trim().length > 0
            ? candidate.correlation_id.trim()
            : undefined,
      };
    }
  }
  return null;
}

function _extractFastApiValidationErrors(detail: unknown): ParsedError | null {
  if (!Array.isArray(detail)) {
    return null;
  }

  const messages = detail
    .map((item) => {
      if (!item || typeof item !== "object") {
        return "";
      }
      const candidate = item as { loc?: unknown; msg?: unknown };
      const path = Array.isArray(candidate.loc)
        ? candidate.loc.map((part) => String(part)).join(".")
        : "";
      const msg = typeof candidate.msg === "string" ? candidate.msg.trim() : "";
      if (!msg) {
        return "";
      }
      return path ? `${path}: ${msg}` : msg;
    })
    .filter(Boolean);

  if (messages.length === 0) {
    return null;
  }

  return {
    message: `Validation failed: ${messages.slice(0, 4).join("; ")}`,
    errorCode: "REQUEST_VALIDATION_FAILED",
    recoveryAction: "Review the highlighted request fields and retry.",
  };
}

async function parseError(response: Response): Promise<ParsedError> {
  const headerCorrelationId =
    response.headers?.get("x-correlation-id")?.trim() ||
    response.headers?.get("x-request-id")?.trim() ||
    undefined;
  const attachCorrelation = (parsed: ParsedError): ParsedError => {
    const correlationId = parsed.correlationId ?? headerCorrelationId;
    return correlationId ? { ...parsed, correlationId } : parsed;
  };

  try {
    const payload = (await response.json()) as ErrorResponseBody & {
      title?: unknown;
      type?: unknown;
      instance?: unknown;
    };
    const instanceCorrelationId =
      typeof payload.instance === "string" && payload.instance.trim().length > 0
        ? payload.instance.trim()
        : undefined;
    const withCorrelation = (parsed: ParsedError): ParsedError => {
      const correlationId = parsed.correlationId ?? headerCorrelationId ?? instanceCorrelationId;
      return correlationId ? { ...parsed, correlationId } : parsed;
    };

    // Structured FactoryError payload may arrive under `detail` or at the top level.
    const structured =
      _extractFactoryUserPayload(payload.detail) ?? _extractFactoryUserPayload(payload);
    if (structured) {
      return withCorrelation(structured);
    }
    const validation = _extractFastApiValidationErrors(payload.detail);
    if (validation) {
      return withCorrelation(validation);
    }
    if (typeof payload.detail === "string" && payload.detail.trim().length > 0) {
      return withCorrelation(normalizeApiErrorMessage(payload.detail));
    }
    if (
      payload.detail &&
      typeof payload.detail === "object" &&
      "message" in payload.detail &&
      typeof (payload.detail as { message?: unknown }).message === "string"
    ) {
      return withCorrelation(
        normalizeApiErrorMessage((payload.detail as { message: string }).message),
      );
    }
    // RFC 9457 Problem Details fallback when `detail` is omitted or non-string.
    const rfcTitle =
      typeof payload.title === "string" && payload.title.trim().length > 0
        ? payload.title.trim()
        : undefined;
    const rfcType =
      typeof payload.type === "string" &&
      payload.type.trim().length > 0 &&
      payload.type.trim() !== "about:blank"
        ? payload.type.trim()
        : undefined;
    if (rfcTitle) {
      const normalized = normalizeApiErrorMessage(rfcTitle);
      return withCorrelation({
        ...normalized,
        errorCode: normalized.errorCode ?? rfcType,
      });
    }
    if (instanceCorrelationId) {
      const fallback =
        response.status === 429
          ? {
              message: "Rate limit exceeded. Retry shortly.",
              recoveryAction: "Wait a few seconds and retry the request.",
              errorCode: "RATE_LIMIT_EXCEEDED",
            }
          : response.status >= 500
            ? {
                message: "Service is temporarily unavailable.",
                recoveryAction: "Check the local runtime stack health and try again.",
                errorCode: "UPSTREAM_SERVICE_ERROR",
              }
            : { message: `Request failed with status ${response.status}` };
      return withCorrelation({
        ...fallback,
        errorCode: fallback.errorCode ?? rfcType,
      });
    }
  } catch {
    // ignore non-JSON bodies
  }

  if (response.status === 429) {
    return attachCorrelation({
      message: "Rate limit exceeded. Retry shortly.",
      recoveryAction: "Wait a few seconds and retry the request.",
      errorCode: "RATE_LIMIT_EXCEEDED",
    });
  }
  if (response.status >= 500) {
    return attachCorrelation({
      message: "Service is temporarily unavailable.",
      recoveryAction: "Check the local runtime stack health and try again.",
      errorCode: "UPSTREAM_SERVICE_ERROR",
    });
  }
  return attachCorrelation({ message: `Request failed with status ${response.status}` });
}

function isAbortOrTimeoutError(error: unknown): boolean {
  if (!error || typeof error !== "object") {
    return false;
  }
  const candidate = error as { name?: unknown; message?: unknown };
  const marker = `${String(candidate.name ?? "")} ${String(candidate.message ?? "")}`.toLowerCase();
  return marker.includes("abort") || marker.includes("timeout") || marker.includes("timed out");
}

function isNetworkFetchError(error: unknown): boolean {
  if (!error || typeof error !== "object") {
    return false;
  }
  const candidate = error as { name?: unknown; message?: unknown };
  const marker = `${String(candidate.name ?? "")} ${String(candidate.message ?? "")}`.toLowerCase();
  return (
    marker.includes("failed to fetch") ||
    marker.includes("networkerror") ||
    marker.includes("load failed") ||
    marker.includes("fetch failed") ||
    marker.includes("econnrefused")
  );
}

function combineAbortSignals(
  timeoutSignal: AbortSignal,
  callerSignal?: AbortSignal,
): { signal: AbortSignal; cleanup: () => void } {
  if (!callerSignal) {
    return { signal: timeoutSignal, cleanup: () => {} };
  }
  if (typeof AbortSignal.any === "function") {
    return {
      signal: AbortSignal.any([timeoutSignal, callerSignal]),
      cleanup: () => {},
    };
  }
  const controller = new AbortController();
  const onAbort = () => controller.abort();
  if (timeoutSignal.aborted || callerSignal.aborted) {
    controller.abort();
    return { signal: controller.signal, cleanup: () => {} };
  }
  timeoutSignal.addEventListener("abort", onAbort, { once: true });
  callerSignal.addEventListener("abort", onAbort, { once: true });
  return {
    signal: controller.signal,
    cleanup: () => {
      timeoutSignal.removeEventListener("abort", onAbort);
      callerSignal.removeEventListener("abort", onAbort);
    },
  };
}

export async function fetchJson<T>(input: string, init?: RequestInit & { timeoutMs?: number }): Promise<T> {
  const { timeoutMs = DEFAULT_TIMEOUT_MS, ...requestInit } = init ?? {};
  const { signal: timeoutSignal, cleanup } = withTimeout(timeoutMs);
  const { signal, cleanup: cleanupCombined } = combineAbortSignals(
    timeoutSignal,
    requestInit.signal ?? undefined,
  );
  try {
    const response = await fetch(input, {
      ...requestInit,
      cache: "no-store",
      signal,
      headers: {
        "Content-Type": "application/json",
        ...(requestInit.headers ?? {}),
      },
    });

    if (!response.ok) {
      const parsed = await parseError(response);
      throw new ApiError(parsed.message, response.status, {
        errorCode: parsed.errorCode,
        recoveryAction: parsed.recoveryAction,
        correlationId: parsed.correlationId,
      });
    }
    return (await response.json()) as T;
  } catch (error) {
    if (error instanceof ApiError) {
      throw error;
    }
    if (isAbortOrTimeoutError(error)) {
      throw new ApiError("The local runtime took too long to respond.", 408, {
        errorCode: "LOCAL_RUNTIME_REQUEST_TIMEOUT",
        recoveryAction: "Wait for the runtime to finish warming up, then retry the request.",
      });
    }
    if (isNetworkFetchError(error)) {
      throw new ApiError("The local runtime gateway is not reachable.", 503, {
        errorCode: "LOCAL_RUNTIME_UNREACHABLE",
        recoveryAction: "Start the Docker runtime stack, verify http://localhost:8100/health, then retry.",
      });
    }
    throw error;
  } finally {
    cleanupCombined();
    cleanup();
  }
}

export async function fetchFormData<T>(
  input: string,
  formData: FormData,
  init?: Omit<RequestInit, "body" | "headers"> & { timeoutMs?: number; headers?: HeadersInit },
): Promise<T> {
  const { timeoutMs = DEFAULT_TIMEOUT_MS, ...requestInit } = init ?? {};
  const { signal, cleanup } = withTimeout(timeoutMs);
  try {
    const response = await fetch(input, {
      ...requestInit,
      method: requestInit.method ?? "POST",
      cache: "no-store",
      signal: requestInit.signal ?? signal,
      headers: requestInit.headers,
      body: formData,
    });

    if (!response.ok) {
      const parsed = await parseError(response);
      throw new ApiError(parsed.message, response.status, {
        errorCode: parsed.errorCode,
        recoveryAction: parsed.recoveryAction,
        correlationId: parsed.correlationId,
      });
    }
    return (await response.json()) as T;
  } catch (error) {
    if (error instanceof ApiError) {
      throw error;
    }
    if (isAbortOrTimeoutError(error)) {
      throw new ApiError("The local runtime took too long to respond.", 408, {
        errorCode: "LOCAL_RUNTIME_REQUEST_TIMEOUT",
        recoveryAction: "Wait for the runtime to finish warming up, then retry the request.",
      });
    }
    if (isNetworkFetchError(error)) {
      throw new ApiError("The local runtime gateway is not reachable.", 503, {
        errorCode: "LOCAL_RUNTIME_UNREACHABLE",
        recoveryAction: "Start the Docker runtime stack, verify http://localhost:8100/health, then retry.",
      });
    }
    throw error;
  } finally {
    cleanup();
  }
}

/**
 * Structured, secret-free view of an error for user-facing display, following the
 * Local-First Error Handling Standard §4 (Something went wrong / What happened /
 * What you can do / Error code). Works for ApiError (with or without structured
 * fields) and any other Error or string.
 */
export type DisplayError = {
  whatHappened: string;
  whatYouCanDo: string;
  errorCode?: string;
  correlationId?: string;
};

export function toDisplayError(err: unknown): DisplayError {
  if (err instanceof ApiError) {
    return {
      whatHappened: err.message,
      whatYouCanDo: err.recoveryAction ?? "Try again. If the problem persists, retry shortly.",
      errorCode: err.errorCode,
      ...(err.correlationId ? { correlationId: err.correlationId } : {}),
    };
  }
  if (err instanceof Error) {
    return {
      whatHappened: err.message || "An unexpected error occurred.",
      whatYouCanDo: "Try again. If the problem persists, retry shortly.",
    };
  }
  return {
    whatHappened: typeof err === "string" && err ? err : "An unexpected error occurred.",
    whatYouCanDo: "Try again. If the problem persists, retry shortly.",
  };
}

export function missionApiUrl(path: string): string {
  const base = missionApiBase.endsWith("/") ? missionApiBase.slice(0, -1) : missionApiBase;
  const cleanPath = path.startsWith("/") ? path : `/${path}`;
  // Collapse /v1/v1 when a custom base already ends with /v1.
  if (base.endsWith("/v1") && cleanPath.startsWith("/v1/")) {
    return `${base}${cleanPath.slice(3)}`;
  }
  return `${base}${cleanPath}`;
}

export function missionStateStreamUrl(params?: {
  missionId?: string;
  includeAgentEvents?: boolean;
}): string {
  const searchParams = new URLSearchParams();
  if (params?.missionId) {
    searchParams.set("mission_id", params.missionId);
  }
  if (params?.includeAgentEvents === false) {
    searchParams.set("include_agent_events", "false");
  }
  const query = searchParams.toString();
  const base = missionApiUrl("/v1/stream/state");
  return query ? `${base}?${query}` : base;
}

export function parseLiveStateStreamMessage(raw: string): LiveStateStreamEvent | null {
  try {
    const parsed = JSON.parse(raw) as LiveStateStreamEvent;
    if (!parsed || typeof parsed !== "object") return null;
    if (typeof parsed.event_type !== "string" || typeof parsed.stream_id !== "string") return null;
    return parsed;
  } catch {
    return null;
  }
}

export function buildIdempotencyKey(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return `mission-control-${crypto.randomUUID()}`;
  }
  return `mission-control-${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

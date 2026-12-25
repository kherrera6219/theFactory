import { NextResponse } from "next/server";

export const DEFAULT_UPSTREAM_TIMEOUT_MS = 15_000;
export const HEAVY_UPSTREAM_TIMEOUT_MS = 60_000;

export type UpstreamFetchInit = RequestInit & {
  timeoutMs?: number;
};

const TIMEOUT_ERROR_NAMES = new Set([
  "UpstreamTimeoutError",
  "TimeoutError",
  "AbortError",
]);

const TIMEOUT_ERROR_CODES = new Set([
  "ETIMEDOUT",
  "ABORT_ERR",
  "UND_ERR_CONNECT_TIMEOUT",
  "UND_ERR_HEADERS_TIMEOUT",
  "UND_ERR_BODY_TIMEOUT",
]);

export class UpstreamTimeoutError extends Error {
  readonly timeoutMs: number;

  constructor(timeoutMs: number) {
    super(`Upstream request timed out after ${timeoutMs}ms.`);
    this.name = "UpstreamTimeoutError";
    this.timeoutMs = timeoutMs;
  }
}

export async function fetchUpstreamWithTimeout(
  url: string,
  init: UpstreamFetchInit = {},
): Promise<Response> {
  const {
    timeoutMs = DEFAULT_UPSTREAM_TIMEOUT_MS,
    signal: externalSignal,
    ...fetchInit
  } = init;

  const effectiveTimeoutMs =
    typeof timeoutMs === "number" && Number.isFinite(timeoutMs) && timeoutMs > 0
      ? timeoutMs
      : DEFAULT_UPSTREAM_TIMEOUT_MS;

  const controller = new AbortController();
  let timedOut = false;

  const onExternalAbort = () => {
    controller.abort(externalSignal?.reason);
  };

  if (externalSignal) {
    if (externalSignal.aborted) {
      controller.abort(externalSignal.reason);
    } else {
      externalSignal.addEventListener("abort", onExternalAbort, { once: true });
    }
  }

  const timer = setTimeout(() => {
    timedOut = true;
    controller.abort(new UpstreamTimeoutError(effectiveTimeoutMs));
  }, effectiveTimeoutMs);

  try {
    return await fetch(url, {
      ...fetchInit,
      signal: controller.signal,
    });
  } catch (error) {
    if (timedOut) {
      throw new UpstreamTimeoutError(effectiveTimeoutMs);
    }
    throw error;
  } finally {
    clearTimeout(timer);
    if (externalSignal) {
      externalSignal.removeEventListener("abort", onExternalAbort);
    }
  }
}

function isTimeoutErrorInternal(error: unknown, depth: number): boolean {
  if (!error || depth > 4) {
    return false;
  }
  if (error instanceof UpstreamTimeoutError) {
    return true;
  }
  if (typeof error === "object") {
    const candidate = error as {
      name?: unknown;
      code?: unknown;
      message?: unknown;
      cause?: unknown;
    };
    if (typeof candidate.name === "string" && TIMEOUT_ERROR_NAMES.has(candidate.name)) {
      return true;
    }
    if (typeof candidate.code === "string" && TIMEOUT_ERROR_CODES.has(candidate.code)) {
      return true;
    }
    if (
      typeof candidate.message === "string" &&
      /\b(timed?\s*out|timeout)\b/i.test(candidate.message)
    ) {
      return true;
    }
    if (candidate.cause && candidate.cause !== error) {
      return isTimeoutErrorInternal(candidate.cause, depth + 1);
    }
  }
  return false;
}

export function isUpstreamTimeoutError(error: unknown): boolean {
  return isTimeoutErrorInternal(error, 0);
}

export function upstreamErrorResponse(
  error: unknown,
  fallbackMessage: string,
): NextResponse {
  if (isUpstreamTimeoutError(error)) {
    return NextResponse.json(
      { detail: "Upstream service timed out." },
      { status: 504 },
    );
  }
  const safeMessage =
    typeof fallbackMessage === "string" && fallbackMessage.trim()
      ? fallbackMessage.trim()
      : "Upstream service unavailable.";
  return NextResponse.json({ detail: safeMessage }, { status: 502 });
}

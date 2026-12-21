"use client";

import { toDisplayError } from "../lib/api-client";
import { sanitizeErrorForDisplay } from "../lib/security";

type ShellErrorProps = {
  error: Error & { digest?: string };
  reset: () => void;
};

export default function ShellError({ error, reset }: ShellErrorProps) {
  const display = toDisplayError(error);
  const message = sanitizeErrorForDisplay(
    display.whatHappened,
    "An unexpected error occurred while rendering this page.",
  );
  const referenceId = display.correlationId ?? error.digest;

  return (
    <div className="page shell-page">
      <section className="panel">
        <h1>Workspace Error</h1>
        <p className="error-box">
          <strong>What happened:</strong> {message}
        </p>
        <p className="help-text">
          <strong>What you can do:</strong> {display.whatYouCanDo} Review service health and retry.
          If the issue persists, capture logs from the local stack.
        </p>
        {display.errorCode ? (
          <p className="help-text">
            <strong>Error code:</strong> <code>{display.errorCode}</code>
          </p>
        ) : null}
        {referenceId ? (
          <p className="help-text">
            <strong>Reference ID:</strong> <code>{referenceId}</code>
          </p>
        ) : null}
        <div className="toolbar">
          <button type="button" onClick={reset}>
            Retry Page
          </button>
          <button
            type="button"
            onClick={() => {
              if (typeof window !== "undefined") {
                window.location.reload();
              }
            }}
          >
            Reload Page
          </button>
        </div>
      </section>
    </div>
  );
}

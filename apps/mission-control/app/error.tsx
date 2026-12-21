"use client";

import { toDisplayError } from "./lib/api-client";
import { sanitizeErrorForDisplay } from "./lib/security";

type RootErrorProps = {
  error: Error & { digest?: string };
  reset: () => void;
};

export default function RootError({ error, reset }: RootErrorProps) {
  const display = toDisplayError(error);
  const message = sanitizeErrorForDisplay(
    display.whatHappened,
    "Unexpected application failure.",
  );
  const referenceId = display.correlationId ?? error.digest;

  return (
    <div className="page shell-page">
      <section className="panel">
        <h1>Application Error</h1>
        <p className="error-box">
          <strong>What happened:</strong> {message}
        </p>
        <p className="help-text">
          <strong>What you can do:</strong> {display.whatYouCanDo}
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
            Retry Application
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

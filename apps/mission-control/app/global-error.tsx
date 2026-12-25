"use client";

import "./generated-tokens.css";
import "./styles/tokens-reset.css";
import "./styles/panel-components.css";
import { toDisplayError } from "./lib/api/http";
import { sanitizeErrorForDisplay } from "./lib/security";

type GlobalErrorProps = {
  error: Error & { digest?: string };
  reset: () => void;
};

export default function GlobalError({ error, reset }: GlobalErrorProps) {
  const display = toDisplayError(error);
  const whatHappened = sanitizeErrorForDisplay(
    display.whatHappened,
    "Unexpected application failure.",
  );
  const referenceId = display.correlationId ?? error?.digest;

  return (
    <html lang="en">
      <body className="global-error-body">
        <section className="global-error-card">
          <h1 className="global-error-title">Application Error</h1>
          <p className="global-error-summary">
            <strong>What happened:</strong> {whatHappened}
          </p>
          <p className="global-error-action">
            <strong>What you can do:</strong> {display.whatYouCanDo}
          </p>
          {display.errorCode ? (
            <p className="global-error-meta">
              <strong>Error code:</strong> <code>{display.errorCode}</code>
            </p>
          ) : null}
          {referenceId ? (
            <p className="global-error-meta">
              <strong>Reference ID:</strong> <code>{referenceId}</code>
            </p>
          ) : null}
          <div className="global-error-buttons">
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
              Reload Window
            </button>
          </div>
        </section>
      </body>
    </html>
  );
}

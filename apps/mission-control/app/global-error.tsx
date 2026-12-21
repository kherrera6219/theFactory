"use client";

import { toDisplayError } from "./lib/api-client";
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
  const referenceId = display.correlationId ?? error.digest;

  return (
    <html lang="en">
      <body
        style={{
          margin: 0,
          minHeight: "100vh",
          display: "grid",
          placeItems: "center",
          background: "#0d1117",
          color: "#e6edf3",
          fontFamily: "system-ui, -apple-system, Segoe UI, sans-serif",
          padding: "24px",
        }}
      >
        <section
          style={{
            maxWidth: "560px",
            width: "100%",
            background: "#161b22",
            border: "1px solid #30363d",
            borderRadius: "10px",
            padding: "24px",
          }}
        >
          <h1 style={{ marginTop: 0, fontSize: "1.35rem" }}>Application Error</h1>
          <p style={{ color: "#f85149" }}>
            <strong>What happened:</strong> {whatHappened}
          </p>
          <p style={{ color: "#c9d1d9" }}>
            <strong>What you can do:</strong> {display.whatYouCanDo}
          </p>
          {display.errorCode ? (
            <p style={{ color: "#8b949e", fontSize: "0.9rem" }}>
              <strong>Error code:</strong> <code>{display.errorCode}</code>
            </p>
          ) : null}
          {referenceId ? (
            <p style={{ color: "#8b949e", fontSize: "0.9rem" }}>
              <strong>Reference ID:</strong> <code>{referenceId}</code>
            </p>
          ) : null}
          <div style={{ display: "flex", gap: "10px", marginTop: "16px" }}>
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

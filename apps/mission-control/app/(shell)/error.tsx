"use client";

import { ErrorRecoveryCard } from "../components/error-recovery-card";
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
      <ErrorRecoveryCard
        title="Workspace Error"
        message={message}
        whatYouCanDo={`${display.whatYouCanDo} Review service health and retry. If the issue persists, capture logs from the local stack.`}
        errorCode={display.errorCode}
        referenceId={referenceId}
        onRetry={reset}
        onReload={() => {
          if (typeof window !== "undefined") {
            window.location.reload();
          }
        }}
        retryLabel="Retry Page"
        reloadLabel="Reload Page"
      />
    </div>
  );
}
